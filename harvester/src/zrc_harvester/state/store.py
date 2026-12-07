"""SQLite WAL state store for ZRC Harvester v1.0 (2-phase commits, NIM leases, events, vectors)."""

from __future__ import annotations

import json
import sqlite3
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

import numpy as np


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def utc_today() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS nim_requests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts_epoch REAL NOT NULL,
    day_utc TEXT NOT NULL,
    role TEXT NOT NULL,
    model TEXT NOT NULL,
    status_code INTEGER NOT NULL,
    latency_ms INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_nim_requests_ts ON nim_requests(ts_epoch);
CREATE INDEX IF NOT EXISTS idx_nim_requests_day ON nim_requests(day_utc);

CREATE TABLE IF NOT EXISTS nim_leases (
    lease_id TEXT PRIMARY KEY,
    pid INTEGER NOT NULL,
    role TEXT NOT NULL,
    acquired_at REAL NOT NULL,
    expires_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS circuit_state (
    service TEXT PRIMARY KEY,
    consecutive_failures INTEGER NOT NULL DEFAULT 0,
    opened_until REAL NOT NULL DEFAULT 0,
    last_error TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS source_budget (
    source TEXT NOT NULL,
    day_utc TEXT NOT NULL,
    spent_usd REAL NOT NULL DEFAULT 0.0,
    calls INTEGER NOT NULL DEFAULT 0,
    last_success_at TEXT,
    last_status TEXT NOT NULL DEFAULT 'idle',
    last_error TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (source, day_utc)
);

CREATE TABLE IF NOT EXISTS items (
    item_id TEXT PRIMARY KEY,
    canonical_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    modality TEXT NOT NULL,
    source TEXT NOT NULL,
    state TEXT NOT NULL DEFAULT 'DISCOVERED',
    title TEXT NOT NULL,
    canonical_url TEXT NOT NULL,
    published_date TEXT,
    file_sha256 TEXT,
    content_sha256 TEXT,
    work_cluster_id TEXT,
    supersedes_item_id TEXT,
    slot_utc TEXT,
    local_path TEXT,
    rerank_prob REAL,
    final_score REAL,
    meta_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_items_canonical_id ON items(canonical_id);
CREATE INDEX IF NOT EXISTS idx_items_file_sha ON items(file_sha256);
CREATE INDEX IF NOT EXISTS idx_items_content_sha ON items(content_sha256);
CREATE INDEX IF NOT EXISTS idx_items_state ON items(state);
CREATE INDEX IF NOT EXISTS idx_items_slot ON items(slot_utc);
CREATE INDEX IF NOT EXISTS idx_items_cluster ON items(work_cluster_id);

CREATE TABLE IF NOT EXISTS vectors (
    item_id TEXT NOT NULL,
    model_id TEXT NOT NULL,
    dim INTEGER NOT NULL,
    modality TEXT NOT NULL,
    vec_blob BLOB NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY (item_id, model_id, dim)
);
CREATE INDEX IF NOT EXISTS idx_vectors_namespace ON vectors(model_id, dim, modality);

CREATE TABLE IF NOT EXISTS runs (
    run_ulid TEXT PRIMARY KEY,
    topic_slug TEXT NOT NULL,
    slot_utc TEXT NOT NULL,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    status TEXT NOT NULL,
    degraded_mode INTEGER NOT NULL DEFAULT 0,
    discovered_count INTEGER NOT NULL DEFAULT 0,
    accepted_count INTEGER NOT NULL DEFAULT 0,
    dedup_dropped_count INTEGER NOT NULL DEFAULT 0,
    nim_calls INTEGER NOT NULL DEFAULT 0,
    error_summary TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_runs_started ON runs(started_at DESC);

CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts_utc TEXT NOT NULL,
    level TEXT NOT NULL,
    category TEXT NOT NULL,
    source TEXT NOT NULL,
    message TEXT NOT NULL,
    detail_json TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS idx_events_id ON events(id DESC);

CREATE TABLE IF NOT EXISTS watermarks (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
"""


class HarvesterStore:
    """SQLite WAL state store with safe read-only mode for the Mission Control UI."""

    def __init__(self, db_path: Path, read_only: bool = False) -> None:
        self.db_path = db_path
        self.read_only = read_only
        if not read_only:
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
            self._init_schema()

    def _connect_raw(self) -> sqlite3.Connection:
        if self.read_only:
            uri = f"file:{self.db_path.as_posix()}?mode=ro"
            conn = sqlite3.connect(uri, uri=True, timeout=5.0, check_same_thread=False)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA query_only=ON")
            return conn
        conn = sqlite3.connect(str(self.db_path), timeout=15.0, isolation_level=None, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
        conn.execute("PRAGMA busy_timeout=15000")
        conn.execute("PRAGMA foreign_keys=ON")
        return conn

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        conn = self._connect_raw()
        try:
            yield conn
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self.connect() as conn:
            conn.executescript(SCHEMA_SQL)

    def checkpoint(self) -> None:
        if self.read_only:
            return
        with self.connect() as conn:
            conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")

    # --- Event & Error Timeline ---

    def log_event(
        self,
        level: str,
        category: str,
        source: str,
        message: str,
        detail: dict[str, Any] | None = None,
    ) -> None:
        if self.read_only:
            return
        with self.connect() as conn:
            conn.execute(
                "INSERT INTO events (ts_utc, level, category, source, message, detail_json) VALUES (?, ?, ?, ?, ?, ?)",
                (utc_now_iso(), level.upper(), category, source, message, json.dumps(detail or {})),
            )

    def get_recent_events(self, limit: int = 80, level: str | None = None) -> list[dict[str, Any]]:
        with self.connect() as conn:
            if level and level.upper() in ("ERROR", "WARNING", "INFO"):
                rows = conn.execute(
                    "SELECT * FROM events WHERE level = ? ORDER BY id DESC LIMIT ?",
                    (level.upper(), limit),
                ).fetchall()
            else:
                rows = conn.execute("SELECT * FROM events ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            try:
                d["detail"] = json.loads(d.pop("detail_json") or "{}")
            except json.JSONDecodeError:
                d["detail"] = {}
            out.append(d)
        return out

    # --- Watermarks ---

    def get_watermark(self, key: str) -> str | None:
        with self.connect() as conn:
            row = conn.execute("SELECT value FROM watermarks WHERE key = ?", (key,)).fetchone()
            return str(row["value"]) if row else None

    def set_watermark(self, key: str, value: str) -> None:
        if self.read_only:
            return
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO watermarks (key, value, updated_at) VALUES (?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at
                """,
                (key, value, utc_now_iso()),
            )

    # --- Source Budget & Health ---

    def record_source_activity(
        self,
        source: str,
        calls_delta: int = 1,
        spent_usd_delta: float = 0.0,
        status: str = "ok",
        error: str = "",
    ) -> None:
        if self.read_only:
            return
        day = utc_today()
        now = utc_now_iso()
        last_ok = now if status == "ok" else None
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO source_budget (source, day_utc, spent_usd, calls, last_success_at, last_status, last_error)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(source, day_utc) DO UPDATE SET
                    spent_usd = spent_usd + excluded.spent_usd,
                    calls = calls + excluded.calls,
                    last_success_at = COALESCE(excluded.last_success_at, source_budget.last_success_at),
                    last_status = excluded.last_status,
                    last_error = excluded.last_error
                """,
                (source, day, spent_usd_delta, calls_delta, last_ok, status, error[:500]),
            )

    def get_source_spend_today(self, source: str) -> float:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT spent_usd FROM source_budget WHERE source = ? AND day_utc = ?",
                (source, utc_today()),
            ).fetchone()
            return float(row["spent_usd"]) if row else 0.0

    def get_all_source_health(self) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT source, day_utc, spent_usd, calls, last_success_at, last_status, last_error
                FROM source_budget
                WHERE day_utc = ?
                ORDER BY source ASC
                """,
                (utc_today(),),
            ).fetchall()
            return [dict(r) for r in rows]

    # --- Runs ---

    def start_run(self, run_ulid: str, topic_slug: str, slot_utc: str) -> None:
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO runs (run_ulid, topic_slug, slot_utc, started_at, status)
                VALUES (?, ?, ?, ?, 'RUNNING')
                """,
                (run_ulid, topic_slug, slot_utc, utc_now_iso()),
            )

    def finish_run(
        self,
        run_ulid: str,
        status: str,
        degraded_mode: bool,
        discovered: int,
        accepted: int,
        dedup_dropped: int,
        nim_calls: int,
        error_summary: str = "",
    ) -> None:
        with self.connect() as conn:
            conn.execute(
                """
                UPDATE runs
                SET finished_at = ?, status = ?, degraded_mode = ?,
                    discovered_count = ?, accepted_count = ?, dedup_dropped_count = ?,
                    nim_calls = ?, error_summary = ?
                WHERE run_ulid = ?
                """,
                (
                    utc_now_iso(),
                    status,
                    1 if degraded_mode else 0,
                    discovered,
                    accepted,
                    dedup_dropped,
                    nim_calls,
                    error_summary[:1000],
                    run_ulid,
                ),
            )

    def get_recent_runs(self, limit: int = 30) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute("SELECT * FROM runs ORDER BY started_at DESC LIMIT ?", (limit,)).fetchall()
            return [dict(r) for r in rows]

    # --- Items (2-phase state machine) ---

    def upsert_item(self, item: dict[str, Any]) -> None:
        now = utc_now_iso()
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO items (
                    item_id, canonical_id, kind, modality, source, state, title,
                    canonical_url, published_date, file_sha256, content_sha256,
                    work_cluster_id, supersedes_item_id, slot_utc, local_path,
                    rerank_prob, final_score, meta_json, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(item_id) DO UPDATE SET
                    state = excluded.state,
                    file_sha256 = COALESCE(excluded.file_sha256, items.file_sha256),
                    content_sha256 = COALESCE(excluded.content_sha256, items.content_sha256),
                    work_cluster_id = COALESCE(excluded.work_cluster_id, items.work_cluster_id),
                    supersedes_item_id = COALESCE(excluded.supersedes_item_id, items.supersedes_item_id),
                    slot_utc = COALESCE(excluded.slot_utc, items.slot_utc),
                    local_path = COALESCE(excluded.local_path, items.local_path),
                    rerank_prob = COALESCE(excluded.rerank_prob, items.rerank_prob),
                    final_score = COALESCE(excluded.final_score, items.final_score),
                    meta_json = excluded.meta_json,
                    updated_at = excluded.updated_at
                """,
                (
                    item["item_id"],
                    item["canonical_id"],
                    item["kind"],
                    item["modality"],
                    item["source"],
                    item.get("state", "DISCOVERED"),
                    item["title"],
                    item["canonical_url"],
                    item.get("published_date"),
                    item.get("file_sha256"),
                    item.get("content_sha256"),
                    item.get("work_cluster_id"),
                    item.get("supersedes_item_id"),
                    item.get("slot_utc"),
                    item.get("local_path"),
                    item.get("rerank_prob"),
                    item.get("final_score"),
                    json.dumps(item.get("meta", {})),
                    now,
                    now,
                ),
            )

    def set_item_state(self, item_id: str, state: str, slot_utc: str | None = None, local_path: str | None = None) -> None:
        with self.connect() as conn:
            conn.execute(
                """
                UPDATE items
                SET state = ?,
                    slot_utc = COALESCE(?, slot_utc),
                    local_path = COALESCE(?, local_path),
                    updated_at = ?
                WHERE item_id = ?
                """,
                (state, slot_utc, local_path, utc_now_iso(), item_id),
            )

    def find_committed_by_canonical(self, canonical_id: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute(
                """
                SELECT * FROM items
                WHERE canonical_id = ? AND state IN ('COMMITTED', 'PROMOTED')
                LIMIT 1
                """,
                (canonical_id,),
            ).fetchone()
            return dict(row) if row else None

    def find_committed_by_sha(self, file_sha256: str | None = None, content_sha256: str | None = None) -> dict[str, Any] | None:
        with self.connect() as conn:
            if file_sha256:
                row = conn.execute(
                    "SELECT * FROM items WHERE file_sha256 = ? AND state IN ('COMMITTED', 'PROMOTED') LIMIT 1",
                    (file_sha256,),
                ).fetchone()
                if row:
                    return dict(row)
            if content_sha256:
                row = conn.execute(
                    "SELECT * FROM items WHERE content_sha256 = ? AND state IN ('COMMITTED', 'PROMOTED') LIMIT 1",
                    (content_sha256,),
                ).fetchone()
                if row:
                    return dict(row)
            return None

    def find_committed_arxiv_versions(self, base_arxiv_id: str) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM items
                WHERE canonical_id LIKE ? AND state IN ('COMMITTED', 'PROMOTED')
                """,
                (f"arxiv:{base_arxiv_id}%",),
            ).fetchall()
            return [dict(r) for r in rows]

    # --- Namespaced Embeddings ---

    def save_vector(self, item_id: str, model_id: str, modality: str, vec: np.ndarray) -> None:
        if self.read_only:
            return
        arr = np.asarray(vec, dtype=np.float32)
        norm = float(np.linalg.norm(arr))
        if norm > 0:
            arr = arr / norm
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO vectors (item_id, model_id, dim, modality, vec_blob, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(item_id, model_id, dim) DO UPDATE SET
                    vec_blob = excluded.vec_blob, created_at = excluded.created_at
                """,
                (item_id, model_id, int(arr.shape[0]), modality, arr.tobytes(), utc_now_iso()),
            )

    def load_vectors(self, model_id: str, dim: int, limit: int = 2000) -> list[tuple[str, str, np.ndarray]]:
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT v.item_id, v.modality, v.vec_blob
                FROM vectors v
                JOIN items i ON i.item_id = v.item_id
                WHERE v.model_id = ? AND v.dim = ? AND i.state IN ('COMMITTED', 'PROMOTED')
                ORDER BY v.created_at DESC
                LIMIT ?
                """,
                (model_id, dim, limit),
            ).fetchall()
        out: list[tuple[str, str, np.ndarray]] = []
        for r in rows:
            arr = np.frombuffer(r["vec_blob"], dtype=np.float32)
            out.append((str(r["item_id"]), str(r["modality"]), arr))
        return out

    # --- Telemetry Snapshots for Mission Control UI ---

    def get_nim_telemetry(self) -> dict[str, Any]:
        now = time.time()
        day = utc_today()
        with self.connect() as conn:
            rpm_row = conn.execute(
                "SELECT COUNT(*) AS c FROM nim_requests WHERE ts_epoch >= ?",
                (now - 60.0,),
            ).fetchone()
            daily_row = conn.execute(
                "SELECT COUNT(*) AS c FROM nim_requests WHERE day_utc = ?",
                (day,),
            ).fetchone()
            active_leases = conn.execute(
                "SELECT COUNT(*) AS c FROM nim_leases WHERE expires_at > ?",
                (now,),
            ).fetchone()
            circuit = conn.execute(
                "SELECT * FROM circuit_state WHERE service = 'nvidia_nim'",
            ).fetchone()
        circuit_open = bool(circuit and float(circuit["opened_until"]) > now)
        return {
            "rpm_last_60s": int(rpm_row["c"]) if rpm_row else 0,
            "daily_calls": int(daily_row["c"]) if daily_row else 0,
            "active_leases": int(active_leases["c"]) if active_leases else 0,
            "circuit_open": circuit_open,
            "circuit_opened_until": float(circuit["opened_until"]) if circuit else 0.0,
            "circuit_failures": int(circuit["consecutive_failures"]) if circuit else 0,
            "circuit_last_error": str(circuit["last_error"]) if circuit else "",
        }

    def get_item_counts(self) -> dict[str, int]:
        with self.connect() as conn:
            rows = conn.execute("SELECT state, COUNT(*) AS c FROM items GROUP BY state").fetchall()
            counts = {str(r["state"]): int(r["c"]) for r in rows}
            unpromoted_slots = conn.execute(
                "SELECT COUNT(DISTINCT slot_utc) AS c FROM items WHERE state = 'COMMITTED' AND slot_utc IS NOT NULL"
            ).fetchone()
            counts["unpromoted_slots"] = int(unpromoted_slots["c"]) if unpromoted_slots else 0
            return counts
