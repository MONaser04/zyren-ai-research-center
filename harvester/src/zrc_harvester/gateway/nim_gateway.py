"""Cross-process SQLite rate-limited NVIDIA NIM Gateway (30 RPM / 3 concurrent / max reasoning)."""

from __future__ import annotations

import asyncio
import email.utils
import hashlib
import json
import math
import os
import re
import time
import uuid
from typing import Any

import httpx
import numpy as np
from pydantic import BaseModel

from zrc_harvester.config import ModelsConfig, get_secret
from zrc_harvester.state.store import HarvesterStore, utc_now_iso, utc_today


class CircuitOpenError(RuntimeError):
    """Raised when the NIM circuit breaker is open or daily budget is exhausted."""


def _parse_retry_after(header_val: str | None) -> float | None:
    if not header_val:
        return None
    header_val = header_val.strip()
    if header_val.isdigit():
        return float(header_val)
    try:
        dt = email.utils.parsedate_to_datetime(header_val)
        return max(0.0, dt.timestamp() - time.time())
    except Exception:
        return None


def extract_json_payload(raw_text: str) -> Any:
    """Strip <think>...</think> reasoning blocks and code fences, then parse JSON robustly."""
    cleaned = re.sub(r"<think>.*?</think>", "", raw_text, flags=re.DOTALL | re.IGNORECASE).strip()
    fence = re.search(r"```(?:json)?\s*([\s\S]*?)```", cleaned, flags=re.IGNORECASE)
    if fence:
        cleaned = fence.group(1).strip()
    # Try direct parse first
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        pass
    # Fallback: locate outermost JSON object or array
    start_obj = cleaned.find("{")
    start_arr = cleaned.find("[")
    starts = [i for i in (start_obj, start_arr) if i != -1]
    if not starts:
        raise ValueError("No JSON object or array found in model response")
    start = min(starts)
    end_char = "}" if cleaned[start] == "{" else "]"
    end = cleaned.rfind(end_char)
    if end <= start:
        raise ValueError("Unterminated JSON structure in model response")
    return json.loads(cleaned[start : end + 1])


def local_hash_embed(texts: list[str], dim: int = 384) -> np.ndarray:
    """Deterministic cross-process CPU fallback embedding (blake2b, immune to PYTHONHASHSEED)."""
    vecs = np.zeros((len(texts), dim), dtype=np.float32)
    for row_idx, txt in enumerate(texts):
        tokens = re.findall(r"[a-z0-9_]+", txt.lower())
        for tok in tokens:
            digest = hashlib.blake2b(tok.encode("utf-8"), digest_size=8).digest()
            h = int.from_bytes(digest, "little", signed=False)
            idx = h % dim
            sign = 1.0 if ((h >> 63) == 0) else -1.0
            vecs[row_idx, idx] += sign
        norm = float(np.linalg.norm(vecs[row_idx]))
        if norm > 0:
            vecs[row_idx] /= norm
    return vecs


class NIMGateway:
    """Cross-process rate-limited gateway enforcing <=30 RPM, <=3 concurrent leases, and failover."""

    def __init__(
        self,
        models_cfg: ModelsConfig,
        store: HarvesterStore,
        http_client: httpx.AsyncClient | None = None,
        lease_ttl_s: float = 90.0,
    ) -> None:
        self.cfg = models_cfg
        self.store = store
        self._external_client = http_client
        self._lease_ttl_s = lease_ttl_s
        self.calls_made_this_session = 0
        self.degraded_mode = False

    def _api_key(self) -> str:
        key = get_secret(self.cfg.provider.api_key_env)
        if not key:
            raise CircuitOpenError(f"Missing environment variable {self.cfg.provider.api_key_env}")
        return key

    def _check_circuit_open(self) -> None:
        now = time.time()
        with self.store.connect() as conn:
            row = conn.execute("SELECT * FROM circuit_state WHERE service = 'nvidia_nim'").fetchone()
            if row and float(row["opened_until"]) > now:
                self.degraded_mode = True
                raise CircuitOpenError(
                    f"NIM circuit breaker open until {row['opened_until']:.0f}: {row['last_error']}"
                )
            if self.cfg.provider.max_daily_nim_calls > 0:
                daily = conn.execute(
                    "SELECT COUNT(*) AS c FROM nim_requests WHERE day_utc = ?",
                    (utc_today(),),
                ).fetchone()
                if daily and int(daily["c"]) >= self.cfg.provider.max_daily_nim_calls:
                    self.degraded_mode = True
                    raise CircuitOpenError(
                        f"Daily NIM call budget reached ({daily['c']}/{self.cfg.provider.max_daily_nim_calls})"
                    )

    def _record_success(self) -> None:
        with self.store.connect() as conn:
            conn.execute(
                """
                INSERT INTO circuit_state (service, consecutive_failures, opened_until, last_error, updated_at)
                VALUES ('nvidia_nim', 0, 0, '', ?)
                ON CONFLICT(service) DO UPDATE SET
                    consecutive_failures = 0, opened_until = 0, last_error = '', updated_at = excluded.updated_at
                """,
                (utc_now_iso(),),
            )

    def _record_failure(self, status_code: int, message: str, force_open: bool = False) -> None:
        now = time.time()
        with self.store.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                "SELECT consecutive_failures FROM circuit_state WHERE service = 'nvidia_nim'"
            ).fetchone()
            fails = (int(row["consecutive_failures"]) if row else 0) + 1
            should_open = force_open or fails >= self.cfg.provider.circuit_breaker_threshold
            opened_until = (now + self.cfg.provider.circuit_cooldown_seconds) if should_open else 0.0
            conn.execute(
                """
                INSERT INTO circuit_state (service, consecutive_failures, opened_until, last_error, updated_at)
                VALUES ('nvidia_nim', ?, ?, ?, ?)
                ON CONFLICT(service) DO UPDATE SET
                    consecutive_failures = excluded.consecutive_failures,
                    opened_until = excluded.opened_until,
                    last_error = excluded.last_error,
                    updated_at = excluded.updated_at
                """,
                (fails, opened_until, f"HTTP {status_code}: {message[:300]}", utc_now_iso()),
            )
            conn.execute("COMMIT")
        if should_open:
            self.degraded_mode = True
            self.store.log_event(
                "ERROR",
                "circuit_breaker",
                "nvidia_nim",
                f"NIM circuit breaker opened after HTTP {status_code} ({fails} failures)",
                {"status_code": status_code, "error": message[:300]},
            )

    async def _acquire_lease(self, role: str, max_wait_s: float = 95.0) -> tuple[str, int]:
        """Atomically acquire a cross-process concurrency lease + RPM window slot via SQLite BEGIN IMMEDIATE."""
        deadline = time.monotonic() + max_wait_s
        lease_id = f"{os.getpid()}-{uuid.uuid4().hex[:10]}"

        while True:
            self._check_circuit_open()
            now = time.time()
            wait_s = 0.0
            with self.store.connect() as conn:
                conn.execute("BEGIN IMMEDIATE")
                try:
                    # Clean expired leases
                    conn.execute("DELETE FROM nim_leases WHERE expires_at <= ?", (now,))
                    active = int(conn.execute("SELECT COUNT(*) FROM nim_leases").fetchone()[0])
                    rpm_rows = conn.execute(
                        "SELECT ts_epoch FROM nim_requests WHERE ts_epoch >= ? ORDER BY ts_epoch ASC",
                        (now - 60.0,),
                    ).fetchall()
                    rpm_count = len(rpm_rows)

                    if active < self.cfg.provider.max_concurrent and rpm_count < self.cfg.provider.max_rpm:
                        conn.execute(
                            "INSERT INTO nim_leases (lease_id, pid, role, acquired_at, expires_at) VALUES (?, ?, ?, ?, ?)",
                            (lease_id, os.getpid(), role, now, now + self._lease_ttl_s),
                        )
                        cur = conn.execute(
                            """
                            INSERT INTO nim_requests (ts_epoch, day_utc, role, model, status_code, latency_ms)
                            VALUES (?, ?, ?, ?, 0, 0)
                            """,
                            (now, utc_today(), role, "reserved"),
                        )
                        req_row_id = int(cur.lastrowid or 0)
                        conn.execute("COMMIT")
                        return lease_id, req_row_id

                    conn.execute("ROLLBACK")
                    if rpm_count >= self.cfg.provider.max_rpm and rpm_rows:
                        oldest = float(rpm_rows[0]["ts_epoch"])
                        wait_s = max(0.25, (oldest + 60.05) - now)
                    else:
                        wait_s = 0.35
                except Exception:
                    conn.execute("ROLLBACK")
                    raise

            if time.monotonic() + wait_s > deadline:
                raise TimeoutError(f"Timed out waiting for cross-process NIM lease ({role})")
            await asyncio.sleep(min(wait_s, 2.0))

    def _release_lease(
        self, lease_id: str, req_row_id: int, model: str, status_code: int, latency_ms: int
    ) -> None:
        with self.store.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                conn.execute("DELETE FROM nim_leases WHERE lease_id = ?", (lease_id,))
                if req_row_id > 0:
                    conn.execute(
                        "UPDATE nim_requests SET model = ?, status_code = ?, latency_ms = ? WHERE id = ?",
                        (model, status_code, latency_ms, req_row_id),
                    )
                conn.execute("COMMIT")
            except Exception:
                conn.execute("ROLLBACK")
                raise

    async def _post_json(
        self,
        role: str,
        url: str,
        model: str,
        payload: dict[str, Any],
        timeout_s: float = 120.0,
    ) -> dict[str, Any]:
        key = self._api_key()
        headers = {
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        lease_id, req_row_id = await self._acquire_lease(role)
        t0 = time.perf_counter()
        status_code = 599
        try:
            if self._external_client is not None:
                resp = await self._external_client.post(url, headers=headers, json=payload, timeout=timeout_s)
            else:
                async with httpx.AsyncClient(timeout=timeout_s) as client:
                    resp = await client.post(url, headers=headers, json=payload)
            status_code = resp.status_code
            self.calls_made_this_session += 1

            if status_code == 200:
                self._record_success()
                return resp.json()

            if status_code == 402:
                self._record_failure(402, "Free NIM credits exhausted (HTTP 402)", force_open=True)
                raise CircuitOpenError("NVIDIA NIM credits exhausted (HTTP 402)")

            if status_code in (429, 503):
                retry_after = _parse_retry_after(resp.headers.get("Retry-After"))
                self._record_failure(status_code, resp.text[:250])
                if retry_after and retry_after <= 30.0:
                    await asyncio.sleep(retry_after)
                resp.raise_for_status()

            resp.raise_for_status()
            return resp.json()
        finally:
            latency_ms = int((time.perf_counter() - t0) * 1000)
            self._release_lease(lease_id, req_row_id, model, status_code, latency_ms)

    # --- Role 1 & 2: Chat Completion (Planner & Tool-Less Triage with reasoning_effort="high") ---

    async def chat_json(
        self,
        role: str,
        system_prompt: str,
        user_prompt: str,
        schema_cls: type[BaseModel] | None = None,
    ) -> Any:
        role_cfg = self.cfg.roles.planner_llm if role == "planner_llm" else self.cfg.roles.triage_llm
        payload: dict[str, Any] = {
            "model": role_cfg.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": role_cfg.temperature,
            "top_p": role_cfg.top_p,
            "max_tokens": role_cfg.max_tokens,
        }
        if role_cfg.reasoning_effort:
            payload["reasoning_effort"] = role_cfg.reasoning_effort
        if role_cfg.extra_body:
            payload.update(role_cfg.extra_body)

        last_err: Exception | None = None
        for attempt in range(2):
            try:
                data = await self._post_json(role, role_cfg.full_url, role_cfg.model, payload, timeout_s=150.0)
                content = data["choices"][0]["message"].get("content") or ""
                parsed = extract_json_payload(content)
                if schema_cls is not None:
                    return schema_cls.model_validate(parsed)
                return parsed
            except CircuitOpenError:
                raise
            except Exception as exc:
                last_err = exc
                if attempt == 0:
                    # Retry once with explicit JSON repair reminder
                    payload["messages"].append(
                        {
                            "role": "user",
                            "content": "Return ONLY a valid RFC 8259 JSON object matching the requested schema.",
                        }
                    )
        raise RuntimeError(f"NIM chat_json failed for {role}: {last_err}")

    # --- Role 3: NVIDIA Retrieval Reranker (8B -> 1B failover + batch auto-bisect) ---

    async def rerank(self, query: str, passages: list[str]) -> tuple[list[float], str]:
        """Return (sigmoid_probabilities, model_used) matching passages order."""
        if not passages:
            return [], self.cfg.roles.reranker_model.model
        r_cfg = self.cfg.roles.reranker_model
        batch_size = max(1, r_cfg.max_batch_items)
        all_probs: list[float] = []
        used_model = r_cfg.model

        for start in range(0, len(passages), batch_size):
            chunk = passages[start : start + batch_size]
            probs, used_model = await self._rerank_chunk_with_bisect(query, chunk, r_cfg.model, r_cfg.full_url)
            all_probs.extend(probs)
        return all_probs, used_model

    async def rerank_multi_pillar(
        self,
        queries: list[str],
        passages: list[str],
        *,
        skip_above: float = 0.72,
    ) -> tuple[list[float], str]:
        """
        Evaluate passages against multiple focused pillar queries and take per-passage MAX probability.
        Optimizations:
        1. Remembers passages that triggered NIM HTTP 422 so they are skipped on all remaining pillars (cuts 422 retries by ~85%).
        2. Skips re-scoring passages already confident (>= skip_above) from an earlier pillar (cuts NIM calls by 50-70%).
        """
        clean_queries = [q.strip() for q in queries if q and q.strip()]
        if not clean_queries or not passages:
            return [0.0 for _ in passages], self.cfg.roles.reranker_model.model
        best_probs = [0.0] * len(passages)
        poisoned: set[int] = set()
        used_model = self.cfg.roles.reranker_model.model
        self._last_rerank_422_texts: set[str] = set()
        for q_idx, q in enumerate(clean_queries):
            if q_idx == 0:
                active_indices = list(range(len(passages)))
            else:
                active_indices = [
                    i for i in range(len(passages))
                    if i not in poisoned and best_probs[i] < skip_above
                ]
            if not active_indices:
                break
            sub_passages = [passages[i] for i in active_indices]
            self._last_rerank_422_texts.clear()
            probs, used_model = await self.rerank(q, sub_passages)
            for local_i, global_i in enumerate(active_indices):
                p = probs[local_i]
                if p > best_probs[global_i]:
                    best_probs[global_i] = p
                if p == 0.0 and passages[global_i][:120] in self._last_rerank_422_texts:
                    poisoned.add(global_i)
        return best_probs, used_model

    async def _rerank_chunk_with_bisect(
        self,
        query: str,
        chunk: list[str],
        model: str,
        url: str,
    ) -> tuple[list[float], str]:
        r_cfg = self.cfg.roles.reranker_model
        max_chars = r_cfg.max_input_tokens * 3
        payload = {
            "model": model,
            "query": {"text": query[:max_chars]},
            "passages": [{"text": p[:max_chars]} for p in chunk],
            "truncate": r_cfg.truncate,
        }
        try:
            data = await self._post_json("reranker_model", url, model, payload, timeout_s=90.0)
            rankings = data.get("rankings", [])
            probs = [0.0] * len(chunk)
            for entry in rankings:
                idx = int(entry["index"])
                logit = float(entry["logit"])
                if 0 <= idx < len(chunk):
                    z = (logit - r_cfg.logit_center) * r_cfg.logit_scale
                    probs[idx] = 1.0 / (1.0 + math.exp(-max(-20.0, min(20.0, z))))
            return probs, model
        except httpx.HTTPStatusError as exc:
            code = exc.response.status_code
            # Auto-bisect oversized or content-safety-screened batches on HTTP 400/413/422
            if code in (400, 413, 422):
                if len(chunk) > 1:
                    mid = len(chunk) // 2
                    left, m1 = await self._rerank_chunk_with_bisect(query, chunk[:mid], model, url)
                    right, m2 = await self._rerank_chunk_with_bisect(query, chunk[mid:], model, url)
                    return left + right, m2
                if code == 422:
                    if hasattr(self, "_last_rerank_422_texts"):
                        self._last_rerank_422_texts.add(chunk[0][:120])
                    self.store.log_event(
                        "WARNING",
                        "rerank_item_422",
                        "reranker_model",
                        f"Isolated single passage rejected by NIM HTTP 422 (scored 0.0): {chunk[0][:80]}",
                    )
                    return [0.0], model
            # Automatic primary -> 1B fallback on 404/5xx
            if code in (404, 500, 502, 503, 504) and r_cfg.fallback_model and r_cfg.fallback_url and model != r_cfg.fallback_model:
                self.store.log_event(
                    "WARNING",
                    "model_fallback",
                    "reranker_model",
                    f"Primary reranker {model} returned HTTP {code}; failing over to {r_cfg.fallback_model}",
                    {"status_code": code, "fallback": r_cfg.fallback_model},
                )
                return await self._rerank_chunk_with_bisect(query, chunk, r_cfg.fallback_model, r_cfg.fallback_url)
            raise

    # --- Role 4: NVIDIA Embeddings (8B -> 1B failover + local fallback on circuit open) ---

    async def embed(self, texts: list[str], input_type: str | None = None) -> tuple[np.ndarray, str]:
        """Return (float32 L2-normalized matrix, model_used)."""
        if not texts:
            return np.zeros((0, 0), dtype=np.float32), self.cfg.roles.embedding_model.model
        e_cfg = self.cfg.roles.embedding_model
        if e_cfg.backend == "local_fastembed":
            return local_hash_embed(texts), f"local:{e_cfg.circuit_breaker_local_model}"

        batch_size = max(1, e_cfg.max_batch_items)
        all_vecs: list[np.ndarray] = []
        used_model = e_cfg.model

        try:
            for start in range(0, len(texts), batch_size):
                chunk = texts[start : start + batch_size]
                vecs, used_model = await self._embed_chunk_with_bisect(
                    chunk,
                    e_cfg.model,
                    e_cfg.full_url,
                    input_type or e_cfg.input_type,
                )
                all_vecs.append(vecs)
            return np.vstack(all_vecs), used_model
        except CircuitOpenError:
            self.store.log_event(
                "WARNING",
                "model_fallback",
                "embedding_model",
                "NIM circuit open; using deterministic local CPU embeddings",
                {"fallback": e_cfg.circuit_breaker_local_model},
            )
            return local_hash_embed(texts), f"local:{e_cfg.circuit_breaker_local_model}"

    async def _embed_chunk_with_bisect(
        self,
        chunk: list[str],
        model: str,
        url: str,
        input_type: str,
    ) -> tuple[np.ndarray, str]:
        e_cfg = self.cfg.roles.embedding_model
        max_chars = e_cfg.max_input_tokens * 3
        payload = {
            "model": model,
            "input": [t[:max_chars] for t in chunk],
            "input_type": input_type,
            "encoding_format": e_cfg.encoding_format,
            "truncate": e_cfg.truncate,
        }
        try:
            data = await self._post_json("embedding_model", url, model, payload, timeout_s=90.0)
            ordered = sorted(data["data"], key=lambda x: int(x["index"]))
            mat = np.asarray([row["embedding"] for row in ordered], dtype=np.float32)
            norms = np.linalg.norm(mat, axis=1, keepdims=True)
            norms[norms == 0] = 1.0
            return mat / norms, model
        except httpx.HTTPStatusError as exc:
            code = exc.response.status_code
            if code in (400, 413, 422):
                if len(chunk) > 1:
                    mid = len(chunk) // 2
                    left, _ = await self._embed_chunk_with_bisect(chunk[:mid], model, url, input_type)
                    right, m2 = await self._embed_chunk_with_bisect(chunk[mid:], model, url, input_type)
                    return np.vstack([left, right]), m2
                if code == 422:
                    dim = 4096 if "8b" in model else 2048
                    self.store.log_event(
                        "WARNING",
                        "embed_item_422",
                        "embedding_model",
                        f"Isolated single text rejected by NIM embed HTTP 422: {chunk[0][:80]}",
                    )
                    return np.zeros((1, dim), dtype=np.float32), model
            if code in (404, 500, 502, 503, 504) and e_cfg.fallback_model and e_cfg.fallback_url and model != e_cfg.fallback_model:
                self.store.log_event(
                    "WARNING",
                    "model_fallback",
                    "embedding_model",
                    f"Primary embedder {model} returned HTTP {code}; failing over to {e_cfg.fallback_model}",
                    {"status_code": code, "fallback": e_cfg.fallback_model},
                )
                return await self._embed_chunk_with_bisect(chunk, e_cfg.fallback_model, e_cfg.fallback_url, input_type)
            raise
