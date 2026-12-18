"""FastAPI + SSE Local Mission Control Server (127.0.0.1, read-only SQLite WAL, CSRF-protected controls)."""

from __future__ import annotations

import asyncio
import importlib.util
import json
import re
import secrets
import shutil
import subprocess
import sys
import time
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import yaml
from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sse_starlette.sse import EventSourceResponse

from zrc_harvester.agents.video import detect_js_runtime
from zrc_harvester.bridge.promote import ensure_zrc_project
from zrc_harvester.config import HarvesterPaths, has_secret, list_topics, load_env_safely, load_models_config
from zrc_harvester.gateway.security import get_disk_usage_gb
from zrc_harvester.state.store import HarvesterStore


class TopicUpdateRequest(BaseModel):
    slug: str = Field(min_length=2, max_length=64)
    prompt: str = Field(min_length=10, max_length=4000)
    backfill_floor_date: str | None = Field(default=None, max_length=16)


class TopicSwitchRequest(BaseModel):
    slug: str = Field(min_length=2, max_length=64)


class FloorDateUpdateRequest(BaseModel):
    floor_date: str = Field(min_length=4, max_length=16)  # Accepts "2010" or "2010-01-01"


class ContinuousStartRequest(BaseModel):
    mode: str = Field(default="dual", pattern="^(dual|forward|backward)$")
    interval_minutes: int = Field(default=0, ge=0, le=180)  # 0 = Continuous Stream (no idle sleep while queue/cursors active)
    duration_hours: int = Field(default=24, ge=0, le=168)  # 0 = Unlimited until manually stopped
    drill_pages: int = Field(default=4, ge=1, le=8)


class LimitsUpdateRequest(BaseModel):
    max_rpm: int = Field(default=30, ge=1, le=38)
    max_daily_nim_calls: int = Field(default=0, ge=0, le=100000)  # 0 = Unlimited


class SSEBroker:
    """Single-poller -> multi-tab Pub/Sub broadcaster (zero extra DB queries per connected browser tab)."""

    def __init__(self) -> None:
        self._subs: set[asyncio.Queue[dict[str, Any]]] = set()

    def subscribe(self) -> asyncio.Queue[dict[str, Any]]:
        q: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=16)
        self._subs.add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue[dict[str, Any]]) -> None:
        self._subs.discard(q)

    async def broadcast(self, payload: dict[str, Any]) -> None:
        for q in list(self._subs):
            if q.full():
                try:
                    q.get_nowait()
                except asyncio.QueueEmpty:
                    pass
            try:
                q.put_nowait(payload)
            except asyncio.QueueFull:
                pass


_SCHEDULE_CACHE: dict[str, Any] = {"ts": 0.0, "data": {"installed": False, "enabled": False, "status": "Unknown", "next_run": "—"}}


def _query_windows_schedule(force: bool = False) -> dict[str, Any]:
    now = time.time()
    if not force and (now - _SCHEDULE_CACHE["ts"]) < 15.0:
        return dict(_SCHEDULE_CACHE["data"])
    try:
        proc = subprocess.run(
            ["schtasks", "/Query", "/TN", "ZRC-Harvester-Hourly", "/FO", "LIST"],
            capture_output=True,
            text=True,
            timeout=4,
            check=False,
        )
        if proc.returncode != 0:
            data = {"installed": False, "enabled": False, "status": "Not Scheduled", "next_run": "—"}
        else:
            status = "Unknown"
            next_run = "—"
            for line in proc.stdout.splitlines():
                if ":" not in line:
                    continue
                k, v = line.split(":", 1)
                kl = k.strip().lower()
                vv = v.strip()
                if kl == "status":
                    status = vv
                elif kl == "next run time":
                    next_run = vv
            enabled = status.lower() not in ("disabled", "not scheduled")
            data = {"installed": True, "enabled": enabled, "status": status, "next_run": next_run}
    except Exception:
        data = {"installed": False, "enabled": False, "status": "Unavailable", "next_run": "—"}
    _SCHEDULE_CACHE["ts"] = now
    _SCHEDULE_CACHE["data"] = data
    return dict(data)


def _load_recent_items(
    paths: HarvesterPaths,
    ro_store: HarvesterStore | None,
    watermark: str | None,
    *,
    topic_slug: str | None = None,
) -> list[dict[str, Any]]:
    """Return harvested items with clean human metadata, summaries, and ZRC sync status (topic-isolated by default)."""
    items_out: list[dict[str, Any]] = []
    if ro_store is not None:
        try:
            with ro_store.connect() as conn:
                if topic_slug:
                    rows = conn.execute(
                        """
                        SELECT topic_slug, item_id, kind, modality, source, state, title, canonical_url,
                               published_date, work_cluster_id, slot_utc, rerank_prob, final_score,
                               meta_json, updated_at
                        FROM items
                        WHERE topic_slug = ? AND state IN ('COMMITTED', 'PROMOTED')
                        ORDER BY updated_at DESC, final_score DESC
                        LIMIT 50000
                        """,
                        (topic_slug,),
                    ).fetchall()
                else:
                    rows = conn.execute(
                        """
                        SELECT topic_slug, item_id, kind, modality, source, state, title, canonical_url,
                               published_date, work_cluster_id, slot_utc, rerank_prob, final_score,
                               meta_json, updated_at
                        FROM items
                        WHERE state IN ('COMMITTED', 'PROMOTED')
                        ORDER BY updated_at DESC, final_score DESC
                        LIMIT 50000
                        """
                    ).fetchall()
            for r in rows:
                d = dict(r)
                try:
                    meta = json.loads(d.pop("meta_json") or "{}")
                except json.JSONDecodeError:
                    meta = {}
                d["summary"] = meta.get("triage_summary") or ""
                d["scope_tier"] = str(meta.get("scope_tier") or "CORE").upper()
                d["pillar"] = str(meta.get("pillar") or "general")
                d["scores"] = meta.get("scores") or {
                    "final": d.get("final_score") or 0.0,
                    "rerank_prob": d.get("rerank_prob") or 0.0,
                }
                d["extracted_links"] = meta.get("extracted_links") or []
                d["in_zrc"] = d["state"] == "PROMOTED"
                items_out.append(d)
        except Exception:
            pass
    return items_out


def _load_pending_items(
    ro_store: HarvesterStore | None,
    watermark: str | None,
    *,
    topic_slug: str | None = None,
) -> list[dict[str, Any]]:
    """Return all items not yet synced into ZRC (RUNNING, unpromoted COMMITTED, and QUEUED), scoped by topic."""
    pending_out: list[dict[str, Any]] = []
    if ro_store is None:
        return pending_out
    try:
        with ro_store.connect() as conn:
            if topic_slug:
                rows = conn.execute(
                    """
                    SELECT topic_slug, item_id, kind, modality, source, state, title, canonical_url,
                           published_date, work_cluster_id, slot_utc, rerank_prob, final_score,
                           meta_json, updated_at
                    FROM items
                    WHERE topic_slug = ? AND state IN ('RUNNING', 'QUEUED', 'COMMITTED')
                    ORDER BY
                        CASE state WHEN 'RUNNING' THEN 0 WHEN 'COMMITTED' THEN 1 ELSE 2 END,
                        final_score DESC,
                        updated_at DESC
                    LIMIT 5000
                    """,
                    (topic_slug,),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT topic_slug, item_id, kind, modality, source, state, title, canonical_url,
                           published_date, work_cluster_id, slot_utc, rerank_prob, final_score,
                           meta_json, updated_at
                    FROM items
                    WHERE state IN ('RUNNING', 'QUEUED', 'COMMITTED')
                    ORDER BY
                        CASE state WHEN 'RUNNING' THEN 0 WHEN 'COMMITTED' THEN 1 ELSE 2 END,
                        final_score DESC,
                        updated_at DESC
                    LIMIT 5000
                    """
                ).fetchall()
        for r in rows:
            d = dict(r)
            in_zrc = d["state"] == "PROMOTED"
            if in_zrc:
                continue
            try:
                meta = json.loads(d.pop("meta_json") or "{}")
            except json.JSONDecodeError:
                meta = {}
            d["summary"] = meta.get("triage_summary") or meta.get("abstract", "")[:260] or ""
            d["scope_tier"] = str(meta.get("scope_tier") or "CORE").upper()
            d["pillar"] = str(meta.get("pillar") or "general")
            d["scores"] = meta.get("scores") or {
                "final": d.get("final_score") or 0.0,
                "rerank_prob": d.get("rerank_prob") or 0.0,
            }
            d["extracted_links"] = meta.get("extracted_links") or []
            d["in_zrc"] = False
            pending_out.append(d)
    except Exception:
        pass
    return pending_out


def _collect_snapshot(paths: HarvesterPaths, zrc_root: Path, *, scope: str = "topic") -> dict[str, Any]:
    """Read-only snapshot of live SQLite WAL state, alerts, batches, items, and schedule (topic-isolated by default)."""
    load_env_safely(paths)
    models_cfg = load_models_config(paths)
    topics = list_topics(paths)
    harvest_gb, free_gb = get_disk_usage_gb(paths.harvest_dir)
    wal_path = paths.db_path.with_suffix(".db-wal")
    wal_kb = round(wal_path.stat().st_size / 1024.0, 1) if wal_path.is_file() else 0.0
    js_rt, _ = detect_js_runtime()
    schedule = _query_windows_schedule()

    ro_store: HarvesterStore | None = None
    if paths.db_path.is_file():
        ro_store = HarvesterStore(paths.db_path, read_only=True)
        active_topic = ro_store.get_watermark("active_topic") or (topics[0].slug if topics else "path-tracing-neural-rendering")
        scope_slug = None if scope == "all" else active_topic
        nim = ro_store.get_nim_telemetry()
        sources = ro_store.get_all_source_health()
        counts = ro_store.get_item_counts(topic_slug=scope_slug)
        runs = ro_store.get_recent_runs(limit=20, topic_slug=scope_slug)
        events = ro_store.get_recent_events(limit=60)
        watermark = ro_store.get_promoted_watermark(active_topic)
    else:
        nim = {
            "rpm_last_60s": 0,
            "daily_calls": 0,
            "active_leases": 0,
            "circuit_open": False,
            "circuit_opened_until": 0.0,
            "circuit_failures": 0,
            "circuit_last_error": "",
        }
        sources = []
        counts = {"unpromoted_slots": 0}
        runs = []
        events = []
        watermark = None
        active_topic = topics[0].slug if topics else "path-tracing-neural-rendering"
        scope_slug = None if scope == "all" else active_topic

    recent_items = _load_recent_items(paths, ro_store, watermark, topic_slug=scope_slug)
    pending_items = _load_pending_items(ro_store, watermark, topic_slug=scope_slug)

    topics_summary: list[dict[str, Any]] = []
    for t in topics:
        t_counts = ro_store.get_item_counts(topic_slug=t.slug) if ro_store is not None else {}
        topics_summary.append(
            {
                "slug": t.slug,
                "promoted": int(t_counts.get("PROMOTED", 0)) + int(t_counts.get("COMMITTED", 0)),
                "queued": int(t_counts.get("QUEUED", 0)) + int(t_counts.get("RUNNING", 0)),
                "floor_date": t.limits.backfill_floor_date,
                "active": t.slug == active_topic,
            }
        )

    # Summarize Dual-Direction Backward Drill depth per source for the UI
    # STRICT SEPARATION: Only true chronological sources (`date_window`, `epoch_lt`,
    # or date-desc `keyset_token`: arxiv, github, hacker_news, openalex)
    # contribute to the chronological drill date frontier. Relevance/index sources
    # (crossref cursor, openreview, youtube_search, media_ccc, stackexchange) NEVER spoof drill dates.
    CHRONO_SOURCES = {"arxiv", "github", "hacker_news", "openalex"}
    active_topic_obj = next((t for t in topics if t.slug == active_topic), None)
    floor_date = getattr(getattr(active_topic_obj, "limits", None), "backfill_floor_date", None) or "2018-01-01"

    def _cursor_json_dict(c: dict[str, Any]) -> dict[str, Any]:
        if isinstance(c.get("cursor"), dict):
            return c["cursor"]
        try:
            return json.loads(c.get("cursor_json") or "{}")
        except json.JSONDecodeError:
            return {}

    def _cursor_chrono_date(c: dict[str, Any]) -> str | None:
        """Extract the true chronological drill frontier date directly from cursor state."""
        src = str(c.get("source") or "")
        if src not in CHRONO_SOURCES:
            return None
        ctype = str(c.get("cursor_type") or "")
        cjson = _cursor_json_dict(c)
        if ctype == "date_window" and cjson.get("window_end"):
            we = str(cjson["window_end"])[:10]
            return floor_date if we < floor_date else we
        if ctype == "epoch_lt" and cjson.get("max_epoch") is not None:
            try:
                ep = int(cjson["max_epoch"])
                dt = datetime.fromtimestamp(ep, tz=timezone.utc).strftime("%Y-%m-%d")
                return floor_date if dt < floor_date else dt
            except Exception:
                pass
        # For date-sorted keyset sources (openalex publication_date:desc, crossref published:desc)
        od = c.get("oldest_seen_date")
        if od:
            od_s = str(od)[:10]
            return floor_date if od_s < floor_date else od_s
        return None

    def _date_progress_pct(date_str: str | None, floor_str: str) -> int:
        if not date_str:
            return 0
        try:
            today_d = datetime.now(timezone.utc).date()
            floor_d = datetime.strptime(floor_str[:10], "%Y-%m-%d").date()
            cur_d = datetime.strptime(date_str[:10], "%Y-%m-%d").date()
            span = max(1, (today_d - floor_d).days)
            prog = (today_d - cur_d).days
            return max(0, min(100, int(round((prog / span) * 100))))
        except Exception:
            return 0

    def _pct_to_date(pct: float, floor_str: str) -> str:
        """Map a 0..100 chronological progress percentage back to its corresponding YYYY-MM-DD date."""
        try:
            today_d = datetime.now(timezone.utc).date()
            floor_d = datetime.strptime(floor_str[:10], "%Y-%m-%d").date()
            span = max(1, (today_d - floor_d).days)
            days_back = int(round((max(0.0, min(100.0, pct)) / 100.0) * span))
            return (today_d - timedelta(days=days_back)).strftime("%Y-%m-%d")
        except Exception:
            return floor_str

    def _cursor_query_pct(c: dict[str, Any], is_chrono: bool, cd: str | None) -> int:
        """Compute true 0..100 progress for one individual query cursor."""
        if c.get("status") == "EXHAUSTED":
            return 100
        if is_chrono:
            return _date_progress_pct(cd, floor_date)
        src = str(c.get("source") or "")
        cjson = _cursor_json_dict(c)
        if src == "openreview":
            off = max(0, int(cjson.get("offset") or 0))
            return min(99, int(round((off / 150.0) * 100)))
        if src == "youtube_search":
            pidx = max(0, int(cjson.get("pass_idx") or 0))
            return min(99, int(round((pidx / 3.0) * 100)))
        if src == "stackexchange":
            pg = max(0, int(cjson.get("page") or 0))
            return min(99, int(round((max(0, pg - 1) / 5.0) * 100)))
        return 50 if float(c.get("last_polled_at") or 0.0) > 0 else 0

    def _short_query_label(raw_q: str | None) -> str:
        txt = (raw_q or "").strip()
        if "|" in txt:
            txt = txt.split("|", 1)[1].strip()
        txt = re.sub(r"\s+OR\s+.*", "", txt, flags=re.IGNORECASE).strip()
        return txt[:32] + ("…" if len(txt) > 32 else "")

    drill_progress: list[dict[str, Any]] = []
    live_chrono_pick: tuple[float, str, str, str] | None = None  # (last_polled_at, source, date, query)
    all_chrono_q_pcts: list[int] = []
    if ro_store is not None:
        raw_bwd = ro_store.list_cursors(active_topic, direction="backward")
        by_src: dict[str, dict[str, Any]] = {}
        now_ep = time.time()
        for c in raw_bwd:
            if c.get("status") == "RETIRED":
                continue
            src = c["source"]
            is_chrono = src in CHRONO_SOURCES
            entry = by_src.setdefault(
                src,
                {
                    "source": src,
                    "traversal_mode": "chronological" if is_chrono else "relevance",
                    "oldest_date": None,
                    "active_cursor_date": None,
                    "last_polled_date": None,
                    "last_polled_query": None,
                    "last_polled_at": 0.0,
                    "avg_date": None,
                    "floor_date": floor_date,
                    "items_scanned": 0,
                    "active_queries": 0,
                    "exhausted_queries": 0,
                    "total_queries": 0,
                    "percent": 0,
                    "status": "ACTIVE",
                    "_q_pcts": [],
                },
            )
            entry["items_scanned"] += int(c.get("items_yielded_total") or 0)
            entry["total_queries"] += 1
            cd = _cursor_chrono_date(c) if is_chrono else None
            q_pct = _cursor_query_pct(c, is_chrono, cd)
            entry["_q_pcts"].append(q_pct)
            if is_chrono:
                all_chrono_q_pcts.append(q_pct)
            if cd:
                entry["oldest_date"] = min(entry["oldest_date"], cd) if entry["oldest_date"] else cd
            lp = float(c.get("last_polled_at") or 0.0)
            q_lbl = _short_query_label(c.get("query_raw"))
            if lp > 0 and lp >= float(entry["last_polled_at"]):
                entry["last_polled_at"] = lp
                entry["last_polled_query"] = q_lbl
                if cd:
                    entry["last_polled_date"] = cd
            if is_chrono and lp > 0 and cd and c.get("status") == "ACTIVE":
                if live_chrono_pick is None or lp > live_chrono_pick[0]:
                    live_chrono_pick = (lp, src, cd, q_lbl)
            if c["status"] == "ACTIVE":
                entry["active_queries"] += 1
                if cd:
                    # Slowest active chronological frontier (newest date still being dug)
                    entry["active_cursor_date"] = (
                        max(entry["active_cursor_date"], cd) if entry["active_cursor_date"] else cd
                    )
                if now_ep < float(c.get("cooldown_until") or 0.0):
                    entry["status"] = "COOLDOWN"
            elif c["status"] == "EXHAUSTED":
                entry["exhausted_queries"] += 1
        for src, entry in sorted(by_src.items()):
            q_pcts = entry.pop("_q_pcts", [])
            if entry["active_queries"] == 0 and entry["exhausted_queries"] > 0:
                entry["status"] = "EXHAUSTED"
                entry["percent"] = 100
                if entry["traversal_mode"] == "chronological":
                    entry["avg_date"] = floor_date
            else:
                avg_pct = (sum(q_pcts) / len(q_pcts)) if q_pcts else 0.0
                entry["percent"] = int(round(avg_pct))
                if entry["traversal_mode"] == "chronological" and (entry["oldest_date"] or entry["last_polled_date"]):
                    entry["avg_date"] = _pct_to_date(avg_pct, floor_date)
            drill_progress.append(entry)

    total_sources_d = len(drill_progress)
    chrono_drills = [d for d in drill_progress if d["traversal_mode"] == "chronological"]
    exhausted_sources_d = sum(1 for d in drill_progress if d["status"] == "EXHAUSTED")
    active_sources_d = sum(1 for d in drill_progress if d["status"] == "ACTIVE")
    cooldown_sources_d = sum(1 for d in drill_progress if d["status"] == "COOLDOWN")
    total_queries_d = sum(int(d["total_queries"]) for d in drill_progress)
    done_queries_d = sum(int(d["exhausted_queries"]) for d in drill_progress)
    total_scanned_d = sum(int(d["items_scanned"]) for d in drill_progress)
    all_exhausted = total_sources_d > 0 and exhausted_sources_d == total_sources_d
    # Live chronological date: prefer the cursor MOST RECENTLY drilled so the user sees live movement every cycle!
    oldest_chrono_dates = [d["oldest_date"] for d in chrono_drills if d["oldest_date"]]
    oldest_reached_date = min(oldest_chrono_dates) if oldest_chrono_dates else None
    avg_chrono_pct = (sum(all_chrono_q_pcts) / len(all_chrono_q_pcts)) if all_chrono_q_pcts else 0.0
    avg_chrono_date = _pct_to_date(avg_chrono_pct, floor_date) if all_chrono_q_pcts else None
    live_source = live_chrono_pick[1] if live_chrono_pick else None
    live_date = live_chrono_pick[2] if live_chrono_pick else None
    live_query = live_chrono_pick[3] if live_chrono_pick else None
    current_digging_date = live_date or oldest_reached_date or avg_chrono_date
    overall_drill_pct = (
        100
        if all_exhausted
        else (int(round(sum(int(d["percent"]) for d in drill_progress) / total_sources_d)) if total_sources_d else 0)
    )
    if total_sources_d == 0:
        drill_status_label = f"Not Started (Target: Today → {floor_date})"
        wait_reason = "Start a Dual or Dig History cycle to begin excavating backwards through history."
    elif all_exhausted:
        drill_status_label = f"Chronological Dig Complete — Reached {floor_date} (100%)"
        wait_reason = (
            f"All {len(chrono_drills)} chronological sources reached {floor_date} & all {exhausted_sources_d}/{total_sources_d} sources finished "
            f"({total_scanned_d:,} scanned). Pausing 15m between quiet checks for brand-new releases to avoid API rate limits."
        )
    elif active_sources_d == 0 and cooldown_sources_d > 0:
        drill_status_label = f"Digging History (Avg: {avg_chrono_date or 'In Progress'} · Deepest: {oldest_reached_date or 'Today'} → {floor_date} · {overall_drill_pct}%)"
        wait_reason = (
            f"{cooldown_sources_d}/{total_sources_d} historical sources are in polite API cooldown — "
            "digging will resume automatically as soon as cooldown expires."
        )
    else:
        live_tag = f"{live_source.upper()} @ {live_date}" if (live_source and live_date) else (current_digging_date or "Today")
        deep_tag = f" · Deepest: {oldest_reached_date}" if oldest_reached_date else ""
        avg_tag = f" · Avg: {avg_chrono_date}" if avg_chrono_date else ""
        drill_status_label = f"Live: {live_tag}{deep_tag}{avg_tag} ({overall_drill_pct}%)"
        q_hint = f' ("{live_query}")' if live_query else ""
        wait_reason = (
            f"Last drilled {live_source or 'history'}{q_hint} at {current_digging_date or 'Today'} → Target {floor_date} "
            f"({active_sources_d} active, {exhausted_sources_d}/{total_sources_d} finished · {total_scanned_d:,} scanned)."
        )

    drill_summary = {
        "floor_date": floor_date,
        "total_sources": total_sources_d,
        "chrono_sources": len(chrono_drills),
        "exhausted_sources": exhausted_sources_d,
        "active_sources": active_sources_d,
        "cooldown_sources": cooldown_sources_d,
        "total_queries": total_queries_d,
        "done_queries": done_queries_d,
        "total_scanned": total_scanned_d,
        "current_digging_date": current_digging_date,
        "live_source": live_source,
        "live_query": live_query,
        "avg_chrono_date": avg_chrono_date,
        "oldest_reached_date": oldest_reached_date,
        "percent_complete": overall_drill_pct,
        "all_exhausted": all_exhausted,
        "status_label": drill_status_label,
        "wait_reason": wait_reason,
    }

    # Compute instant health banner & silent-failure alerts
    alerts: list[dict[str, str]] = []
    if not has_secret("NVIDIA_API_KEY"):
        alerts.append(
            {
                "severity": "error",
                "title": "NVIDIA_API_KEY Missing",
                "detail": "Add NVIDIA_API_KEY to .env to activate Nemotron 3.5 planning, reranking, and embeddings.",
            }
        )
    if nim["circuit_open"]:
        alerts.append(
            {
                "severity": "error",
                "title": "NVIDIA NIM Circuit Breaker OPEN",
                "detail": nim["circuit_last_error"] or "Degraded BM25 + local embedding fallback active.",
            }
        )
    if not has_secret("OPENALEX_API_KEY"):
        alerts.append(
            {
                "severity": "warning",
                "title": "OPENALEX_API_KEY Not Configured",
                "detail": "OpenAlex is skipped until a free OpenAlex API key ($1.00/day free quota) is added to .env.",
            }
        )
    for src in sources:
        if src["source"] == "openalex" and src["spent_usd"] >= 0.85:
            alerts.append(
                {
                    "severity": "warning",
                    "title": "OpenAlex Daily Budget Near Cap",
                    "detail": f"Spent ${src['spent_usd']:.3f} / $0.90 daily safety ceiling (resets midnight UTC).",
                }
            )
        if src["last_status"] == "fallback":
            alerts.append(
                {
                    "severity": "warning",
                    "title": f"{src['source']} Auto-Fallback Active",
                    "detail": src["last_error"] or "Switched automatically to backup API.",
                }
            )
        if src["last_status"] == "error":
            alerts.append(
                {
                    "severity": "warning",
                    "title": f"Source Error: {src['source']}",
                    "detail": src["last_error"] or "Check Activity & Error Timeline.",
                }
            )
    if js_rt is None:
        alerts.append(
            {
                "severity": "warning",
                "title": "yt-dlp JS Runtime Missing",
                "detail": "Install Deno >= 2.3.0 or Node >= 22 for YouTube caption extraction.",
            }
        )
    if free_gb < 15.0:
        alerts.append(
            {
                "severity": "error",
                "title": "Low Disk Space Guard",
                "detail": f"Only {free_gb:.1f} GB free (< 15 GB minimum). Binary downloads paused.",
            }
        )
    if runs:
        try:
            last_dt = datetime.strptime(runs[0]["started_at"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
            hrs = (datetime.now(timezone.utc) - last_dt).total_seconds() / 3600.0
            if hrs > 3.0:
                alerts.append(
                    {
                        "severity": "warning",
                        "title": "Stale Harvest Schedule",
                        "detail": f"Last run was {hrs:.1f} hours ago. Verify Windows Task Scheduler is enabled.",
                    }
                )
        except Exception:
            pass

    if any(a["severity"] == "error" for a in alerts):
        overall = "ERROR"
    elif alerts:
        overall = "DEGRADED"
    else:
        overall = "HEALTHY"

    batches: list[dict[str, Any]] = []
    if paths.harvest_dir.exists():
        cand_manifests: list[Path] = []
        if scope == "all":
            cand_manifests.extend(paths.harvest_dir.glob("*/*/*/MANIFEST.json"))
            cand_manifests.extend(paths.harvest_dir.glob("*/*/MANIFEST.json"))
        else:
            topic_dir = paths.harvest_dir / active_topic
            if topic_dir.exists():
                cand_manifests.extend(topic_dir.glob("*/*/MANIFEST.json"))
            cand_manifests.extend(paths.harvest_dir.glob("*/*/MANIFEST.json"))
        seen_mp: set[Path] = set()
        for mp in sorted(cand_manifests, key=lambda p: p.stat().st_mtime, reverse=True):
            if mp in seen_mp:
                continue
            seen_mp.add(mp)
            try:
                m = json.loads(mp.read_text(encoding="utf-8"))
                m_topic = str(m.get("topic_slug") or "")
                if scope != "all" and m_topic and m_topic != active_topic:
                    continue
                slot = m.get("slot_utc", f"{mp.parent.parent.name}/{mp.parent.name}")
                t_wm = ro_store.get_promoted_watermark(m_topic or active_topic) if ro_store is not None else watermark
                batches.append(
                    {
                        "slot_utc": slot,
                        "topic_slug": m_topic or active_topic,
                        "generated_at": m.get("generated_at", ""),
                        "nim_calls_used": m.get("nim_calls_used", 0),
                        "degraded_mode": m.get("degraded_mode", False),
                        "rerank_model": m.get("rerank_model", ""),
                        "embed_model": m.get("embed_model", ""),
                        "stats": m.get("stats", {}),
                        "promoted": bool(t_wm and slot <= t_wm),
                        "item_count": len(m.get("items", [])),
                    }
                )
                if len(batches) >= 30:
                    break
            except Exception:
                continue

    total_feed_items = int(counts.get("COMMITTED", 0)) + int(counts.get("PROMOTED", 0))
    return {
        "ts_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "overall_status": overall,
        "alerts": alerts,
        "scope": scope,
        "active_topic": active_topic,
        "topics_summary": topics_summary,
        "topics_detail": [
            {
                "slug": t.slug,
                "prompt": t.prompt.strip(),
                "backfill_floor_date": t.limits.backfill_floor_date,
            }
            for t in topics
        ],
        "schedule": schedule,
        "total_feed_items": max(total_feed_items, len(recent_items)),
        "recent_items": recent_items,
        "pending_items": pending_items,
        "drill_progress": drill_progress,
        "drill_summary": drill_summary,
        "nim": {
            **nim,
            "max_rpm": models_cfg.provider.max_rpm,
            "max_concurrent": models_cfg.provider.max_concurrent,
            "max_daily_calls": models_cfg.provider.max_daily_nim_calls,
            "models": {
                "planner": f"{models_cfg.roles.planner_llm.model} ({models_cfg.roles.planner_llm.reasoning_effort})",
                "triage": f"{models_cfg.roles.triage_llm.model} ({models_cfg.roles.triage_llm.reasoning_effort})",
                "reranker": f"{models_cfg.roles.reranker_model.model} -> {models_cfg.roles.reranker_model.fallback_model}",
                "embedding": f"{models_cfg.roles.embedding_model.model} -> {models_cfg.roles.embedding_model.fallback_model}",
            },
        },
        "secrets": {
            "NVIDIA_API_KEY": has_secret("NVIDIA_API_KEY"),
            "OPENALEX_API_KEY": has_secret("OPENALEX_API_KEY"),
            "GITHUB_TOKEN": has_secret("GITHUB_TOKEN"),
            "YOUTUBE_API_KEY": has_secret("YOUTUBE_API_KEY"),
            "HF_TOKEN": has_secret("HF_TOKEN"),
            "STACKEXCHANGE_KEY": has_secret("STACKEXCHANGE_KEY"),
            "TAVILY_API_KEY": has_secret("TAVILY_API_KEY"),
        },
        "runtime": {
            "js_runtime": js_rt or "MISSING",
            "yt_dlp": shutil.which("yt-dlp") is not None or importlib.util.find_spec("yt_dlp") is not None,
            "ffmpeg": shutil.which("ffmpeg") is not None,
            "zrc_root": str(zrc_root),
            "topics": [t.slug for t in topics],
        },
        "disk": {"harvest_gb": harvest_gb, "free_gb": free_gb, "max_harvest_gb": 30.0, "wal_kb": wal_kb},
        "counts": counts,
        "watermark": watermark,
        "sources": sources,
        "runs": runs,
        "events": events,
        "batches": batches,
    }


def create_app(paths: HarvesterPaths | None = None, zrc_root: Path | None = None) -> FastAPI:
    resolved_paths = paths or HarvesterPaths()
    resolved_paths.ensure_dirs()
    default_zrc = (
        resolved_paths.root
        if ((resolved_paths.root / "AGENTS.md").is_file() or (resolved_paths.root / ".zrc").is_dir())
        else (resolved_paths.root.parent / "zyren-research-center")
    )
    resolved_zrc = (zrc_root or default_zrc).resolve()
    csrf_token = secrets.token_urlsafe(24)
    broker = SSEBroker()
    action_state: dict[str, Any] = {"busy": False, "last_action": None, "started_epoch": 0.0, "last_output": ""}
    active_proc_ref: dict[str, asyncio.subprocess.Process | None] = {"proc": None}
    continuous_state: dict[str, Any] = {
        "active": False,
        "phase": "idle",  # idle | running_cycle | waiting_next_cycle
        "cycle_count": 0,
        "interval_minutes": 30,
        "duration_hours": 24,
        "started_epoch": 0.0,
        "ends_at_epoch": 0.0,
        "next_cycle_epoch": 0.0,
    }
    loop_task_ref: dict[str, asyncio.Task[None] | None] = {"task": None}

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        stop_evt = asyncio.Event()

        async def _poller() -> None:
            while not stop_evt.is_set():
                try:
                    snap = await asyncio.to_thread(_collect_snapshot, resolved_paths, resolved_zrc)
                    snap["action_state"] = dict(action_state)
                    snap["continuous_state"] = dict(continuous_state)
                    await broker.broadcast(snap)
                except Exception:
                    pass
                try:
                    await asyncio.wait_for(stop_evt.wait(), timeout=2.0)
                except asyncio.TimeoutError:
                    continue

        task = asyncio.create_task(_poller())
        try:
            yield
        finally:
            stop_evt.set()
            if loop_task_ref["task"] and not loop_task_ref["task"].done():
                loop_task_ref["task"].cancel()
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass

    app = FastAPI(title="ŽYREN Harvester v1.3 — Mission Control", lifespan=lifespan)
    app.state.csrf_token = csrf_token
    wake_event = asyncio.Event()
    static_dir = Path(__file__).parent / "static"

    def _normalize_floor_date(raw: str) -> str:
        s = (raw or "").strip()
        if re.fullmatch(r"\d{4}", s):
            s = f"{s}-01-01"
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):
            raise HTTPException(status_code=400, detail="Use a 4-digit year (e.g. 2010) or YYYY-MM-DD date.")
        try:
            dt = datetime.strptime(s, "%Y-%m-%d").date()
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=f"Invalid calendar date: {s}") from exc
        today_d = datetime.now(timezone.utc).date()
        if dt.year < 1970 or dt > today_d:
            raise HTTPException(status_code=400, detail=f"Target date must be between 1970-01-01 and {today_d.isoformat()}.")
        return dt.isoformat()

    def _resume_chrono_cursors_for_older_floor(rw: HarvesterStore, slug: str, old_floor: str, new_floor: str) -> int:
        """When extending floor_date earlier (e.g. 2018 -> 2010), resume exhausted chronological cursors without re-digging 2018..Today."""
        if new_floor >= old_floor:
            return 0
        resumed = 0
        chrono = ("arxiv", "github", "hacker_news", "openalex", "crossref")
        with rw.connect() as conn:
            rows = conn.execute(
                """
                SELECT source, query_key, cursor_type, cursor_json
                FROM crawl_cursors
                WHERE topic_slug = ? AND direction = 'backward' AND status = 'EXHAUSTED'
                  AND source IN ('arxiv', 'github', 'hacker_news', 'openalex', 'crossref')
                """,
                (slug,),
            ).fetchall()
            for r in rows:
                src = r["source"]
                qk = r["query_key"]
                cjson_raw = r["cursor_json"] or "{}"
                if src == "openalex":
                    # Start new keyset sweep anchored at the old floor so 2018..Today is NOT re-scanned
                    cjson_raw = json.dumps({"cursor": "*", "anchor_date": old_floor})
                conn.execute(
                    """
                    UPDATE crawl_cursors
                    SET status = 'ACTIVE',
                        cursor_json = ?,
                        consecutive_empty_pages = 0,
                        cooldown_until = 0
                    WHERE topic_slug = ? AND source = ? AND query_key = ? AND direction = 'backward'
                    """,
                    (cjson_raw, slug, src, qk),
                )
                resumed += 1
        return resumed
    app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")

    def _verify_csrf(x_zrc_csrf: str | None) -> None:
        if not x_zrc_csrf or not secrets.compare_digest(x_zrc_csrf, csrf_token):
            raise HTTPException(status_code=403, detail="Invalid or missing CSRF token")

    @app.get("/", response_class=HTMLResponse)
    async def index() -> HTMLResponse:
        html = (static_dir / "index.html").read_text(encoding="utf-8")
        html = html.replace("__CSRF_TOKEN__", csrf_token)
        return HTMLResponse(html)

    @app.get("/api/snapshot")
    async def api_snapshot(scope: str = "topic") -> JSONResponse:
        norm_scope = "all" if scope == "all" else "topic"
        snap = await asyncio.to_thread(_collect_snapshot, resolved_paths, resolved_zrc, scope=norm_scope)
        snap["action_state"] = dict(action_state)
        snap["continuous_state"] = dict(continuous_state)
        return JSONResponse(snap)

    @app.get("/api/batch/{day}/{hour}")
    async def api_batch_detail(day: str, hour: str, topic: str | None = None) -> JSONResponse:
        if any(c in (day + hour + (topic or "")) for c in ("..", "/", "\\")):
            raise HTTPException(status_code=400, detail="Invalid slot path")
        candidates: list[Path] = []
        if topic:
            candidates.append((resolved_paths.harvest_dir / topic / day / hour).resolve())
        elif resolved_paths.db_path.is_file():
            active = HarvesterStore(resolved_paths.db_path, read_only=True).get_watermark("active_topic")
            if active:
                candidates.append((resolved_paths.harvest_dir / active / day / hour).resolve())
        candidates.append((resolved_paths.harvest_dir / day / hour).resolve())
        slot_dir: Path | None = None
        for cand in candidates:
            if not str(cand).startswith(str(resolved_paths.harvest_dir.resolve())):
                raise HTTPException(status_code=400, detail="Invalid slot path")
            if (cand / "MANIFEST.json").is_file():
                slot_dir = cand
                break
        if slot_dir is None:
            raise HTTPException(status_code=404, detail="Batch manifest not found")
        mp = slot_dir / "MANIFEST.json"
        manifest = json.loads(mp.read_text(encoding="utf-8"))
        report_path = slot_dir / "HOUR_REPORT.md"
        report = report_path.read_text(encoding="utf-8") if report_path.is_file() else ""
        return JSONResponse({"manifest": manifest, "report_md": report})

    @app.get("/api/stream")
    async def api_stream(request: Request) -> EventSourceResponse:
        q = broker.subscribe()

        async def _gen():
            try:
                init_snap = await asyncio.to_thread(_collect_snapshot, resolved_paths, resolved_zrc)
                init_snap["action_state"] = dict(action_state)
                init_snap["continuous_state"] = dict(continuous_state)
                yield {"event": "snapshot", "data": json.dumps(init_snap)}
                while True:
                    if await request.is_disconnected():
                        break
                    try:
                        data = await asyncio.wait_for(q.get(), timeout=15.0)
                        yield {"event": "snapshot", "data": json.dumps(data)}
                    except asyncio.TimeoutError:
                        yield {"event": "ping", "data": "{}"}
            finally:
                broker.unsubscribe(q)

        return EventSourceResponse(_gen())

    async def _terminate_proc(proc: asyncio.subprocess.Process | None) -> None:
        if proc is None or proc.returncode is not None:
            return
        try:
            pid = proc.pid
            if sys.platform == "win32":
                await asyncio.to_thread(
                    subprocess.run, ["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, check=False
                )
            else:
                proc.kill()
            try:
                await asyncio.wait_for(proc.wait(), timeout=5.0)
            except Exception:
                pass
        except Exception:
            pass

    async def _dispatch_cli(action_name: str, cli_args: list[str], *, timeout_s: float = 1200.0) -> JSONResponse:
        if action_state["busy"]:
            raise HTTPException(status_code=409, detail="Another control action is currently running")
        action_state["busy"] = True
        action_state["last_action"] = action_name
        action_state["started_epoch"] = time.time()
        action_state["last_output"] = f"Running {action_name}..."
        proc: asyncio.subprocess.Process | None = None
        try:
            proc = await asyncio.create_subprocess_exec(
                sys.executable,
                "-m",
                "zrc_harvester.cli",
                "--root",
                str(resolved_paths.root),
                *cli_args,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            active_proc_ref["proc"] = proc
            try:
                stdout_b, stderr_b = await asyncio.wait_for(proc.communicate(), timeout=timeout_s)
            except asyncio.TimeoutError:
                await _terminate_proc(proc)
                msg = f"Action '{action_name}' exceeded {int(timeout_s)}s timeout and was cleanly terminated; continuing safely."
                action_state["last_output"] = msg
                try:
                    HarvesterStore(resolved_paths.db_path).log_event("WARNING", "cycle_timeout", "ui", msg)
                except Exception:
                    pass
                return JSONResponse({"status": "TIMEOUT", "returncode": -1, "output": msg})
            out_txt = (stdout_b or b"").decode("utf-8", errors="replace").strip()
            err_txt = (stderr_b or b"").decode("utf-8", errors="replace").strip()
            action_state["last_output"] = (out_txt or err_txt)[:4000]
            return JSONResponse(
                {
                    "status": "OK" if proc.returncode == 0 else "STOPPED" if proc.returncode in (-15, 1) and not active_proc_ref["proc"] else "ERROR",
                    "returncode": proc.returncode,
                    "output": action_state["last_output"],
                }
            )
        except asyncio.CancelledError:
            await _terminate_proc(proc)
            raise
        finally:
            active_proc_ref["proc"] = None
            action_state["busy"] = False

    @app.post("/api/actions/stop")
    async def action_stop(x_zrc_csrf: str | None = Header(default=None)) -> JSONResponse:
        _verify_csrf(x_zrc_csrf)
        stopped_parts: list[str] = []
        if loop_task_ref["task"] and not loop_task_ref["task"].done():
            loop_task_ref["task"].cancel()
            loop_task_ref["task"] = None
            stopped_parts.append("continuous loop")
        continuous_state["active"] = False
        continuous_state["phase"] = "idle"
        continuous_state["next_cycle_epoch"] = 0.0
        continuous_state["ends_at_epoch"] = 0.0

        proc = active_proc_ref.get("proc")
        if proc is not None and proc.returncode is None:
            try:
                pid = proc.pid
                active_proc_ref["proc"] = None
                if sys.platform == "win32":
                    await asyncio.to_thread(
                        subprocess.run, ["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, check=False
                    )
                else:
                    proc.terminate()
                stopped_parts.append("active harvest cycle")
            except Exception as exc:
                return JSONResponse({"status": "ERROR", "output": f"Could not stop process: {exc}"})
        if stopped_parts:
            msg = "Stopped: " + " & ".join(stopped_parts) + "."
            action_state["last_output"] = msg
            return JSONResponse({"status": "OK", "output": msg})
        return JSONResponse({"status": "OK", "output": "Harvester is already idle."})

    @app.post("/api/actions/start-continuous")
    async def action_start_continuous(
        body: ContinuousStartRequest, x_zrc_csrf: str | None = Header(default=None)
    ) -> JSONResponse:
        _verify_csrf(x_zrc_csrf)
        if continuous_state["active"] or action_state["busy"]:
            raise HTTPException(status_code=409, detail="Harvester is already running; click Stop first.")

        now = time.time()
        continuous_state.update(
            {
                "active": True,
                "mode": body.mode,
                "phase": "running_cycle",
                "cycle_count": 0,
                "interval_minutes": body.interval_minutes,
                "duration_hours": body.duration_hours,
                "started_epoch": now,
                "ends_at_epoch": (now + body.duration_hours * 3600.0) if body.duration_hours > 0 else 0.0,
                "next_cycle_epoch": 0.0,
            }
        )

        async def _continuous_runner() -> None:
            try:
                while continuous_state["active"]:
                    ends_at = continuous_state["ends_at_epoch"]
                    if ends_at > 0 and time.time() >= ends_at:
                        break
                    continuous_state["phase"] = "running_cycle"
                    continuous_state["cycle_count"] += 1
                    rw = HarvesterStore(resolved_paths.db_path)
                    active = rw.get_watermark("active_topic") or "path-tracing-neural-rendering"
                    try:
                        await _dispatch_cli(
                            f"{body.mode}_cycle_{continuous_state['cycle_count']}",
                            [
                                "run",
                                "--once",
                                "--mode",
                                body.mode,
                                "--drill-pages",
                                str(body.drill_pages),
                                "--auto-promote",
                                "--topic",
                                active,
                                "--zrc-root",
                                str(resolved_zrc),
                            ],
                        )
                    except asyncio.CancelledError:
                        raise
                    except Exception as exc:
                        err_msg = f"Continuous cycle #{continuous_state['cycle_count']} encountered {type(exc).__name__}: {exc}"
                        action_state["last_output"] = err_msg
                        try:
                            rw.log_event("ERROR", "continuous_cycle_error", "ui", err_msg)
                        except Exception:
                            pass
                        await asyncio.sleep(15.0)
                    if not continuous_state["active"]:
                        break
                    if ends_at > 0 and time.time() >= ends_at:
                        break
                    if body.interval_minutes == 0:
                        # Continuous Stream mode: only pause 5s while queue or active backward cursors have work!
                        rw_chk = HarvesterStore(resolved_paths.db_path)
                        has_queue = rw_chk.count_queued_items(topic_slug=active) > 0
                        now_ep = time.time()
                        has_bwd = any(
                            c["status"] == "ACTIVE" and now_ep >= float(c.get("cooldown_until") or 0.0)
                            for c in rw_chk.list_cursors(active, direction="backward")
                        )
                        sleep_s = 5.0 if (has_queue or (body.mode != "forward" and has_bwd)) else 900.0
                    else:
                        sleep_s = body.interval_minutes * 60.0
                    if ends_at > 0:
                        sleep_s = min(sleep_s, max(0.0, ends_at - time.time()))
                    if sleep_s <= 0:
                        break
                    continuous_state["phase"] = "waiting_next_cycle"
                    continuous_state["next_cycle_epoch"] = time.time() + sleep_s
                    wake_event.clear()
                    try:
                        await asyncio.wait_for(wake_event.wait(), timeout=sleep_s)
                    except asyncio.TimeoutError:
                        pass
            except asyncio.CancelledError:
                pass
            finally:
                continuous_state["active"] = False
                continuous_state["phase"] = "idle"
                continuous_state["next_cycle_epoch"] = 0.0

        loop_task_ref["task"] = asyncio.create_task(_continuous_runner())
        dur_txt = f"{body.duration_hours} hours" if body.duration_hours > 0 else "unlimited (until stopped)"
        return JSONResponse(
            {
                "status": "OK",
                "output": f"Started Continuous Mode immediately: every {body.interval_minutes} min for {dur_txt}. Cycle #1 running now.",
            }
        )

    @app.post("/api/settings/limits")
    async def save_limits(body: LimitsUpdateRequest, x_zrc_csrf: str | None = Header(default=None)) -> JSONResponse:
        _verify_csrf(x_zrc_csrf)
        data = yaml.safe_load(resolved_paths.models_yaml.read_text(encoding="utf-8")) or {}
        data.setdefault("provider", {})
        data["provider"]["max_rpm"] = body.max_rpm
        data["provider"]["max_daily_nim_calls"] = body.max_daily_nim_calls
        resolved_paths.models_yaml.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
        cap_txt = "Unlimited" if body.max_daily_nim_calls == 0 else f"{body.max_daily_nim_calls}/day"
        return JSONResponse(
            {
                "status": "OK",
                "max_rpm": body.max_rpm,
                "max_daily_nim_calls": body.max_daily_nim_calls,
                "output": f"Saved API limits: {body.max_rpm} RPM max, Daily Cap = {cap_txt}.",
            }
        )

    @app.post("/api/cursors/reset")
    async def reset_cursors_endpoint(
        source: str | None = None, x_zrc_csrf: str | None = Header(default=None)
    ) -> JSONResponse:
        _verify_csrf(x_zrc_csrf)
        rw = HarvesterStore(resolved_paths.db_path)
        active = rw.get_watermark("active_topic") or "path-tracing-neural-rendering"
        n = rw.reset_cursors(active, source=source)
        rw.log_event("INFO", "cursor_reset", source or "all", f"Reset {n} crawl cursors for topic '{active}'")
        return JSONResponse({"status": "OK", "deleted": n, "output": f"Reset {n} crawl cursors for '{active}'."})

    @app.post("/api/actions/run")
    async def action_run(x_zrc_csrf: str | None = Header(default=None)) -> JSONResponse:
        _verify_csrf(x_zrc_csrf)
        rw = HarvesterStore(resolved_paths.db_path)
        active = rw.get_watermark("active_topic") or "path-tracing-neural-rendering"
        return await _dispatch_cli(
            "run_once", ["run", "--once", "--auto-promote", "--topic", active, "--zrc-root", str(resolved_zrc)]
        )

    @app.post("/api/topics/floor-date")
    async def update_floor_date(
        body: FloorDateUpdateRequest, x_zrc_csrf: str | None = Header(default=None)
    ) -> JSONResponse:
        _verify_csrf(x_zrc_csrf)
        new_floor = _normalize_floor_date(body.floor_date)
        rw = HarvesterStore(resolved_paths.db_path)
        active = rw.get_watermark("active_topic") or "path-tracing-neural-rendering"
        topic_file = (resolved_paths.topics_dir / f"{active}.yaml").resolve()
        if not topic_file.is_file():
            raise HTTPException(status_code=404, detail=f"Topic file not found for '{active}'")

        data = yaml.safe_load(topic_file.read_text(encoding="utf-8")) or {}
        limits = data.setdefault("limits", {})
        old_floor = str(limits.get("backfill_floor_date") or "2018-01-01")[:10]
        limits["backfill_floor_date"] = new_floor
        topic_file.write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True), encoding="utf-8")

        resumed = _resume_chrono_cursors_for_older_floor(rw, active, old_floor, new_floor)
        if resumed > 0:
            wake_event.set()
            msg = (
                f"Historical dig target updated: {old_floor} → {new_floor}. "
                f"Resumed {resumed} chronological cursors from {old_floor} without re-digging newer years."
            )
        else:
            msg = f"Historical dig target updated for '{active}': {old_floor} → {new_floor}."
        rw.log_event("INFO", "floor_date_updated", "ui", msg)
        return JSONResponse(
            {
                "status": "OK",
                "topic": active,
                "old_floor_date": old_floor,
                "floor_date": new_floor,
                "resumed_cursors": resumed,
                "output": msg,
            }
        )

    @app.post("/api/topics/save")
    async def save_topic(body: TopicUpdateRequest, x_zrc_csrf: str | None = Header(default=None)) -> JSONResponse:
        _verify_csrf(x_zrc_csrf)
        clean_slug = re.sub(r"[^a-z0-9-]+", "-", body.slug.strip().lower()).strip("-")
        if len(clean_slug) < 2:
            raise HTTPException(status_code=400, detail="Topic slug must contain at least 2 letters or digits")

        topic_file = (resolved_paths.topics_dir / f"{clean_slug}.yaml").resolve()
        if not str(topic_file).startswith(str(resolved_paths.topics_dir.resolve())):
            raise HTTPException(status_code=400, detail="Invalid topic slug")

        if topic_file.is_file():
            data = yaml.safe_load(topic_file.read_text(encoding="utf-8")) or {}
        else:
            default_file = resolved_paths.topics_dir / "path-tracing-neural-rendering.yaml"
            data = yaml.safe_load(default_file.read_text(encoding="utf-8")) if default_file.is_file() else {}
            data["seed_youtube_channels"] = []
            data["seed_blog_feeds"] = []

        data["slug"] = clean_slug
        data["prompt"] = body.prompt.strip()
        old_floor = str((data.get("limits") or {}).get("backfill_floor_date") or "2018-01-01")[:10]
        new_floor = old_floor
        if body.backfill_floor_date and body.backfill_floor_date.strip():
            new_floor = _normalize_floor_date(body.backfill_floor_date)
            data.setdefault("limits", {})["backfill_floor_date"] = new_floor
        topic_file.parent.mkdir(parents=True, exist_ok=True)
        topic_file.write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True), encoding="utf-8")

        plan_file = resolved_paths.topics_dir / f"{clean_slug}.plan.yaml"
        if plan_file.is_file():
            plan_file.unlink()

        rw = HarvesterStore(resolved_paths.db_path)
        rw.set_watermark("active_topic", clean_slug)
        resumed = _resume_chrono_cursors_for_older_floor(rw, clean_slug, old_floor, new_floor)
        if resumed > 0:
            wake_event.set()
        rw.log_event(
            "INFO",
            "topic_updated",
            "ui",
            f"Saved and activated research topic '{clean_slug}' (floor={new_floor}, resumed={resumed})",
        )

        # Auto-provision & activate matching isolated ZRC v1.1 project DB & vault immediately
        zrc_ok, _ = await asyncio.to_thread(
            ensure_zrc_project,
            resolved_zrc,
            clean_slug,
            title=clean_slug.replace("-", " ").title(),
            activate=True,
        )

        uv_bin = shutil.which("uv") or "uv"
        venv_py = resolved_paths.root / ".venv" / "Scripts" / "python.exe"
        if venv_py.is_file():
            task_cmd = (
                f'"{venv_py}" -m zrc_harvester.cli --root "{resolved_paths.root}" '
                f'run --once --auto-promote --topic {clean_slug} --zrc-root "{resolved_zrc}"'
            )
        else:
            task_cmd = (
                f'"{uv_bin}" run --directory "{resolved_paths.root}" --package zrc-harvester '
                f'zrc-harvest run --once --auto-promote --topic {clean_slug} --zrc-root "{resolved_zrc}"'
            )
        sched = await asyncio.to_thread(
            subprocess.run,
            ["schtasks", "/Create", "/F", "/SC", "HOURLY", "/MO", "1", "/TN", "ZRC-Harvester-Hourly", "/TR", task_cmd],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        await asyncio.to_thread(_query_windows_schedule, True)
        zrc_msg = " Isolated ZRC project provisioned." if zrc_ok else ""
        return JSONResponse(
            {
                "status": "OK",
                "slug": clean_slug,
                "topic_file": str(topic_file),
                "schedule_updated": sched.returncode == 0,
                "zrc_project_ready": zrc_ok,
                "output": f"Topic '{clean_slug}' saved & activated.{zrc_msg} 24/7 hourly schedule updated.",
            }
        )

    @app.post("/api/topics/switch")
    async def switch_topic(body: TopicSwitchRequest, x_zrc_csrf: str | None = Header(default=None)) -> JSONResponse:
        _verify_csrf(x_zrc_csrf)
        clean_slug = re.sub(r"[^a-z0-9-]+", "-", body.slug.strip().lower()).strip("-")
        topic_file = (resolved_paths.topics_dir / f"{clean_slug}.yaml").resolve()
        if not str(topic_file).startswith(str(resolved_paths.topics_dir.resolve())) or not topic_file.is_file():
            raise HTTPException(status_code=404, detail=f"Topic '{clean_slug}' not found")

        stopped_active = False
        if loop_task_ref["task"] and not loop_task_ref["task"].done():
            loop_task_ref["task"].cancel()
            loop_task_ref["task"] = None
            stopped_active = True
        continuous_state["active"] = False
        continuous_state["phase"] = "idle"
        continuous_state["next_cycle_epoch"] = 0.0
        continuous_state["ends_at_epoch"] = 0.0
        proc = active_proc_ref.get("proc")
        if proc is not None and proc.returncode is None:
            active_proc_ref["proc"] = None
            await _terminate_proc(proc)
            stopped_active = True

        rw = HarvesterStore(resolved_paths.db_path)
        rw.set_watermark("active_topic", clean_slug)
        zrc_ok, _ = await asyncio.to_thread(
            ensure_zrc_project,
            resolved_zrc,
            clean_slug,
            title=clean_slug.replace("-", " ").title(),
            activate=True,
        )
        rw.log_event("INFO", "topic_switched", "ui", f"Switched active isolated topic to '{clean_slug}'")
        extra = " (paused previous active cycle safely)" if stopped_active else ""
        return JSONResponse(
            {
                "status": "OK",
                "slug": clean_slug,
                "stopped_active": stopped_active,
                "zrc_project_ready": zrc_ok,
                "output": f"Switched Mission Control to isolated topic '{clean_slug}'{extra}.",
            }
        )

    @app.post("/api/actions/promote")
    async def action_promote(x_zrc_csrf: str | None = Header(default=None)) -> JSONResponse:
        _verify_csrf(x_zrc_csrf)
        rw = HarvesterStore(resolved_paths.db_path)
        active = rw.get_watermark("active_topic") or "path-tracing-neural-rendering"
        return await _dispatch_cli(
            "promote",
            ["promote", "--since-watermark", "--topic", active, "--zrc-root", str(resolved_zrc)],
        )

    @app.post("/api/actions/doctor")
    async def action_doctor(x_zrc_csrf: str | None = Header(default=None)) -> JSONResponse:
        _verify_csrf(x_zrc_csrf)
        return await _dispatch_cli("doctor", ["doctor"])

    @app.post("/api/actions/schedule/{mode}")
    async def action_schedule(mode: str, x_zrc_csrf: str | None = Header(default=None)) -> JSONResponse:
        _verify_csrf(x_zrc_csrf)
        if mode not in ("pause", "resume"):
            raise HTTPException(status_code=400, detail="Mode must be pause or resume")
        flag = "/DISABLE" if mode == "pause" else "/ENABLE"
        proc = await asyncio.to_thread(
            subprocess.run,
            ["schtasks", "/Change", "/TN", "ZRC-Harvester-Hourly", flag],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        await asyncio.to_thread(_query_windows_schedule, True)
        msg = (proc.stdout or proc.stderr or "").strip()
        return JSONResponse({"status": "OK" if proc.returncode == 0 else "ERROR", "output": msg})

    return app
