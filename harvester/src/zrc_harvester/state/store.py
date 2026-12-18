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
    topic_slug TEXT NOT NULL DEFAULT '',
    item_id TEXT NOT NULL,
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
    updated_at TEXT NOT NULL,
    PRIMARY KEY (topic_slug, item_id)
);
CREATE INDEX IF NOT EXISTS idx_items_canonical_id ON items(canonical_id);
CREATE INDEX IF NOT EXISTS idx_items_file_sha ON items(file_sha256);
CREATE INDEX IF NOT EXISTS idx_items_content_sha ON items(content_sha256);
CREATE INDEX IF NOT EXISTS idx_items_state ON items(state);
CREATE INDEX IF NOT EXISTS idx_items_slot ON items(slot_utc);
CREATE INDEX IF NOT EXISTS idx_items_cluster ON items(work_cluster_id);

CREATE TABLE IF NOT EXISTS vectors (
    topic_slug TEXT NOT NULL DEFAULT '',
    item_id TEXT NOT NULL,
    model_id TEXT NOT NULL,
    dim INTEGER NOT NULL,
    modality TEXT NOT NULL,
    vec_blob BLOB NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY (topic_slug, item_id, model_id, dim)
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

CREATE TABLE IF NOT EXISTS crawl_cursors (
    topic_slug TEXT NOT NULL,
    source TEXT NOT NULL,
    query_key TEXT NOT NULL,
    query_raw TEXT NOT NULL,
    direction TEXT NOT NULL,
    head_watermark_ts TEXT,
    last_polled_at REAL NOT NULL DEFAULT 0.0,
    cursor_type TEXT NOT NULL DEFAULT 'none',
    cursor_json TEXT NOT NULL DEFAULT '{}',
    oldest_seen_date TEXT,
    items_yielded_total INTEGER NOT NULL DEFAULT 0,
    consecutive_empty_pages INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'ACTIVE',
    cooldown_until REAL NOT NULL DEFAULT 0.0,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (topic_slug, source, query_key, direction)
);
CREATE INDEX IF NOT EXISTS idx_crawl_cursors_topic ON crawl_cursors(topic_slug, direction, status);

CREATE TABLE IF NOT EXISTS seen_candidates (
    topic_slug TEXT NOT NULL,
    plan_hash TEXT NOT NULL,
    canonical_id TEXT NOT NULL,
    source TEXT NOT NULL,
    verdict TEXT NOT NULL,
    rerank_prob REAL,
    seen_at TEXT NOT NULL,
    PRIMARY KEY (topic_slug, plan_hash, canonical_id)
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
            # Zero-loss in-place Schema v1 -> v2 migration: compound PRIMARY KEY (topic_slug, item_id)
            item_info = {r["name"]: dict(r) for r in conn.execute("PRAGMA table_info(items)").fetchall()}
            if "topic_slug" not in item_info:
                conn.execute("ALTER TABLE items ADD COLUMN topic_slug TEXT NOT NULL DEFAULT ''")
                item_info = {r["name"]: dict(r) for r in conn.execute("PRAGMA table_info(items)").fetchall()}

            needs_items_v2 = int(item_info.get("topic_slug", {}).get("pk") or 0) == 0
            vec_info = {r["name"]: dict(r) for r in conn.execute("PRAGMA table_info(vectors)").fetchall()}
            needs_vecs_v2 = ("topic_slug" not in vec_info) or int(vec_info.get("topic_slug", {}).get("pk") or 0) == 0

            if needs_items_v2 or needs_vecs_v2:
                wm_row = conn.execute("SELECT value FROM watermarks WHERE key = 'active_topic'").fetchone()
                default_slug = str(wm_row["value"]).strip() if (wm_row and wm_row["value"]) else "path-tracing-neural-rendering"
                conn.execute("BEGIN IMMEDIATE")
                try:
                    if needs_items_v2:
                        conn.execute(
                            """
                            CREATE TABLE items_v2 (
                                topic_slug TEXT NOT NULL DEFAULT '',
                                item_id TEXT NOT NULL,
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
                                updated_at TEXT NOT NULL,
                                PRIMARY KEY (topic_slug, item_id)
                            )
                            """
                        )
                        conn.execute(
                            """
                            INSERT OR REPLACE INTO items_v2 (
                                topic_slug, item_id, canonical_id, kind, modality, source, state, title,
                                canonical_url, published_date, file_sha256, content_sha256,
                                work_cluster_id, supersedes_item_id, slot_utc, local_path,
                                rerank_prob, final_score, meta_json, created_at, updated_at
                            )
                            SELECT
                                CASE WHEN COALESCE(topic_slug, '') = '' THEN ? ELSE topic_slug END,
                                item_id, canonical_id, kind, modality, source, state, title,
                                canonical_url, published_date, file_sha256, content_sha256,
                                work_cluster_id, supersedes_item_id, slot_utc, local_path,
                                rerank_prob, final_score, meta_json, created_at, updated_at
                            FROM items
                            """,
                            (default_slug,),
                        )
                        conn.execute("DROP TABLE items")
                        conn.execute("ALTER TABLE items_v2 RENAME TO items")

                    if needs_vecs_v2:
                        conn.execute(
                            """
                            CREATE TABLE vectors_v2 (
                                topic_slug TEXT NOT NULL DEFAULT '',
                                item_id TEXT NOT NULL,
                                model_id TEXT NOT NULL,
                                dim INTEGER NOT NULL,
                                modality TEXT NOT NULL,
                                vec_blob BLOB NOT NULL,
                                created_at TEXT NOT NULL,
                                PRIMARY KEY (topic_slug, item_id, model_id, dim)
                            )
                            """
                        )
                        if "topic_slug" in vec_info:
                            conn.execute(
                                """
                                INSERT OR REPLACE INTO vectors_v2 (topic_slug, item_id, model_id, dim, modality, vec_blob, created_at)
                                SELECT
                                    CASE WHEN COALESCE(v.topic_slug, '') = '' THEN COALESCE(i.topic_slug, ?) ELSE v.topic_slug END,
                                    v.item_id, v.model_id, v.dim, v.modality, v.vec_blob, v.created_at
                                FROM vectors v
                                LEFT JOIN items i ON i.item_id = v.item_id
                                """,
                                (default_slug,),
                            )
                        else:
                            conn.execute(
                                """
                                INSERT OR REPLACE INTO vectors_v2 (topic_slug, item_id, model_id, dim, modality, vec_blob, created_at)
                                SELECT
                                    COALESCE(i.topic_slug, ?),
                                    v.item_id, v.model_id, v.dim, v.modality, v.vec_blob, v.created_at
                                FROM vectors v
                                LEFT JOIN items i ON i.item_id = v.item_id
                                """,
                                (default_slug,),
                            )
                        conn.execute("DROP TABLE vectors")
                        conn.execute("ALTER TABLE vectors_v2 RENAME TO vectors")

                    # Mirror legacy last_promoted_slot into topic-scoped watermark if missing
                    legacy_wm = conn.execute("SELECT value FROM watermarks WHERE key = 'last_promoted_slot'").fetchone()
                    if legacy_wm and legacy_wm["value"]:
                        conn.execute(
                            "INSERT OR IGNORE INTO watermarks (key, value, updated_at) VALUES (?, ?, ?)",
                            (f"last_promoted_slot:{default_slug}", legacy_wm["value"], utc_now_iso()),
                        )
                    conn.execute("COMMIT")
                except Exception:
                    conn.execute("ROLLBACK")
                    raise

            conn.execute("CREATE INDEX IF NOT EXISTS idx_items_topic_state ON items(topic_slug, state, updated_at DESC)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_items_topic_canon ON items(topic_slug, canonical_id)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_items_canonical_id ON items(canonical_id)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_items_file_sha ON items(file_sha256)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_items_content_sha ON items(content_sha256)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_items_state ON items(state)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_items_slot ON items(slot_utc)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_items_cluster ON items(work_cluster_id)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_vectors_topic_ns ON vectors(topic_slug, model_id, dim, modality)")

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

    # --- Dual-Direction Crawl Cursors & Seen Candidates ---

    def get_or_create_cursor(
        self,
        topic_slug: str,
        source: str,
        query_key: str,
        query_raw: str,
        direction: str,
        cursor_type: str = "none",
        initial_cursor: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        with self.connect() as conn:
            row = conn.execute(
                """
                SELECT * FROM crawl_cursors
                WHERE topic_slug = ? AND source = ? AND query_key = ? AND direction = ?
                """,
                (topic_slug, source, query_key, direction),
            ).fetchone()
            if row:
                d = dict(row)
                d["cursor"] = json.loads(d.pop("cursor_json") or "{}")
                return d
            if self.read_only:
                return {
                    "topic_slug": topic_slug,
                    "source": source,
                    "query_key": query_key,
                    "query_raw": query_raw,
                    "direction": direction,
                    "head_watermark_ts": None,
                    "last_polled_at": 0.0,
                    "cursor_type": cursor_type,
                    "cursor": initial_cursor or {},
                    "oldest_seen_date": None,
                    "items_yielded_total": 0,
                    "consecutive_empty_pages": 0,
                    "status": "ACTIVE",
                    "cooldown_until": 0.0,
                    "updated_at": utc_now_iso(),
                }
            now_iso = utc_now_iso()
            conn.execute(
                """
                INSERT INTO crawl_cursors (
                    topic_slug, source, query_key, query_raw, direction, cursor_type,
                    cursor_json, status, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, 'ACTIVE', ?)
                """,
                (topic_slug, source, query_key, query_raw, direction, cursor_type, json.dumps(initial_cursor or {}), now_iso),
            )
            return {
                "topic_slug": topic_slug,
                "source": source,
                "query_key": query_key,
                "query_raw": query_raw,
                "direction": direction,
                "head_watermark_ts": None,
                "last_polled_at": 0.0,
                "cursor_type": cursor_type,
                "cursor": initial_cursor or {},
                "oldest_seen_date": None,
                "items_yielded_total": 0,
                "consecutive_empty_pages": 0,
                "status": "ACTIVE",
                "cooldown_until": 0.0,
                "updated_at": now_iso,
            }

    def update_cursor(
        self,
        topic_slug: str,
        source: str,
        query_key: str,
        direction: str,
        *,
        cursor: dict[str, Any] | None = None,
        head_watermark_ts: str | None = None,
        oldest_seen_date: str | None = None,
        items_delta: int = 0,
        empty_page: bool | None = None,
        status: str | None = None,
        cooldown_until: float | None = None,
        polled_now: bool = True,
    ) -> None:
        if self.read_only:
            return
        now = time.time()
        now_iso = utc_now_iso()
        with self.connect() as conn:
            row = conn.execute(
                """
                SELECT * FROM crawl_cursors
                WHERE topic_slug = ? AND source = ? AND query_key = ? AND direction = ?
                """,
                (topic_slug, source, query_key, direction),
            ).fetchone()
            if not row:
                return
            prev_oldest = row["oldest_seen_date"]
            new_oldest = prev_oldest
            if oldest_seen_date:
                new_oldest = min(prev_oldest, oldest_seen_date) if prev_oldest else oldest_seen_date
            prev_head = row["head_watermark_ts"]
            new_head = prev_head
            if head_watermark_ts:
                new_head = max(prev_head, head_watermark_ts) if prev_head else head_watermark_ts
            empty_cnt = int(row["consecutive_empty_pages"])
            if empty_page is True:
                empty_cnt += 1
            elif empty_page is False:
                empty_cnt = 0
            conn.execute(
                """
                UPDATE crawl_cursors
                SET cursor_json = COALESCE(?, cursor_json),
                    head_watermark_ts = ?,
                    oldest_seen_date = ?,
                    items_yielded_total = items_yielded_total + ?,
                    consecutive_empty_pages = ?,
                    status = COALESCE(?, status),
                    cooldown_until = COALESCE(?, cooldown_until),
                    last_polled_at = ?,
                    updated_at = ?
                WHERE topic_slug = ? AND source = ? AND query_key = ? AND direction = ?
                """,
                (
                    json.dumps(cursor) if cursor is not None else None,
                    new_head,
                    new_oldest,
                    items_delta,
                    empty_cnt,
                    status,
                    cooldown_until,
                    now if polled_now else float(row["last_polled_at"]),
                    now_iso,
                    topic_slug,
                    source,
                    query_key,
                    direction,
                ),
            )

    def list_cursors(self, topic_slug: str | None = None, direction: str | None = None) -> list[dict[str, Any]]:
        clauses = []
        params: list[Any] = []
        if topic_slug:
            clauses.append("topic_slug = ?")
            params.append(topic_slug)
        if direction:
            clauses.append("direction = ?")
            params.append(direction)
        where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        with self.connect() as conn:
            rows = conn.execute(
                f"SELECT * FROM crawl_cursors {where} ORDER BY source ASC, direction ASC, last_polled_at ASC",
                params,
            ).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["cursor"] = json.loads(d.pop("cursor_json") or "{}")
            out.append(d)
        return out

    def reset_cursors(self, topic_slug: str, source: str | None = None) -> int:
        if self.read_only:
            return 0
        with self.connect() as conn:
            if source:
                cur = conn.execute(
                    "DELETE FROM crawl_cursors WHERE topic_slug = ? AND source = ?",
                    (topic_slug, source),
                )
            else:
                cur = conn.execute("DELETE FROM crawl_cursors WHERE topic_slug = ?", (topic_slug,))
            return cur.rowcount

    def retire_stale_cursors(self, topic_slug: str, active_query_keys: set[str]) -> None:
        if self.read_only or not active_query_keys:
            return
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT source, query_key, direction FROM crawl_cursors WHERE topic_slug = ? AND status = 'ACTIVE'",
                (topic_slug,),
            ).fetchall()
            for r in rows:
                if r["query_key"] not in active_query_keys:
                    conn.execute(
                        """
                        UPDATE crawl_cursors SET status = 'RETIRED', updated_at = ?
                        WHERE topic_slug = ? AND source = ? AND query_key = ? AND direction = ?
                        """,
                        (utc_now_iso(), topic_slug, r["source"], r["query_key"], r["direction"]),
                    )

    STUB_SOURCES: frozenset[str] = frozenset({"hacker_news", "lobsters", "blogs_rss"})

    def is_seen_rejected(
        self,
        topic_slug: str,
        plan_hash: str,
        canonical_id: str,
        incoming_source: str | None = None,
    ) -> bool:
        """
        Return True if canonical_id was previously rejected, EXCEPT when the previous rejection
        came from a 1-line stub aggregator (hacker_news/lobsters/blogs_rss) and the incoming
        candidate is from a metadata-rich primary source (github/youtube_search/arxiv/etc.).
        """
        with self.connect() as conn:
            row = conn.execute(
                """
                SELECT source, verdict FROM seen_candidates
                WHERE topic_slug = ? AND plan_hash = ? AND canonical_id = ?
                  AND verdict IN ('REJECTED_FLOOR', 'TRIAGE_DROP')
                LIMIT 1
                """,
                (topic_slug, plan_hash, canonical_id),
            ).fetchone()
            if row is None:
                return False
            prev_src = str(row["source"] or "")
            if incoming_source and prev_src in self.STUB_SOURCES and incoming_source not in self.STUB_SOURCES:
                # Never allow a 1-line HN stub rejection to poison a full GitHub repo / YouTube talk / paper
                return False
            return True

    def mark_seen_candidate(
        self,
        topic_slug: str,
        plan_hash: str,
        canonical_id: str,
        source: str,
        verdict: str,
        rerank_prob: float | None = None,
    ) -> None:
        if self.read_only:
            return
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO seen_candidates (topic_slug, plan_hash, canonical_id, source, verdict, rerank_prob, seen_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(topic_slug, plan_hash, canonical_id) DO UPDATE SET
                    verdict = excluded.verdict, rerank_prob = excluded.rerank_prob, seen_at = excluded.seen_at
                """,
                (topic_slug, plan_hash, canonical_id, source, verdict, rerank_prob, utc_now_iso()),
            )

    def get_source_calls_today(self, source: str) -> int:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT calls FROM source_budget WHERE source = ? AND day_utc = ?",
                (source, utc_today()),
            ).fetchone()
            return int(row["calls"]) if row else 0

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

    def get_recent_runs(self, limit: int = 30, topic_slug: str | None = None) -> list[dict[str, Any]]:
        with self.connect() as conn:
            if topic_slug:
                rows = conn.execute(
                    "SELECT * FROM runs WHERE topic_slug = ? ORDER BY started_at DESC LIMIT ?",
                    (topic_slug, limit),
                ).fetchall()
            else:
                rows = conn.execute("SELECT * FROM runs ORDER BY started_at DESC LIMIT ?", (limit,)).fetchall()
            return [dict(r) for r in rows]

    def get_promoted_watermark(self, topic_slug: str | None = None) -> str | None:
        if topic_slug:
            scoped = self.get_watermark(f"last_promoted_slot:{topic_slug}")
            if scoped:
                return scoped
            # Legacy fallback only for the default topic before first scoped promotion
            if topic_slug == "path-tracing-neural-rendering":
                return self.get_watermark("last_promoted_slot")
            return None
        return self.get_watermark("last_promoted_slot")

    def set_promoted_watermark(self, slot_utc: str, topic_slug: str | None = None) -> None:
        if topic_slug:
            key = f"last_promoted_slot:{topic_slug}"
            cur = self.get_watermark(key)
            if not cur or slot_utc > cur:
                self.set_watermark(key, slot_utc)
        cur_global = self.get_watermark("last_promoted_slot")
        if not cur_global or slot_utc > cur_global:
            self.set_watermark("last_promoted_slot", slot_utc)

    # --- Items (2-phase state machine, strictly topic-scoped via PK(topic_slug, item_id)) ---

    def upsert_item(self, item: dict[str, Any], topic_slug: str | None = None) -> None:
        now = utc_now_iso()
        slug = (
            topic_slug
            if topic_slug is not None
            else str(item.get("topic_slug") or (item.get("meta") or {}).get("topic_slug") or "")
        )
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO items (
                    topic_slug, item_id, canonical_id, kind, modality, source, state, title,
                    canonical_url, published_date, file_sha256, content_sha256,
                    work_cluster_id, supersedes_item_id, slot_utc, local_path,
                    rerank_prob, final_score, meta_json, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(topic_slug, item_id) DO UPDATE SET
                    kind = excluded.kind,
                    state = excluded.state,
                    published_date = COALESCE(NULLIF(excluded.published_date, ''), items.published_date),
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
                    slug,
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

    def set_item_state(
        self,
        item_id: str,
        state: str,
        slot_utc: str | None = None,
        local_path: str | None = None,
        topic_slug: str | None = None,
    ) -> None:
        with self.connect() as conn:
            if topic_slug is not None:
                conn.execute(
                    """
                    UPDATE items
                    SET state = ?,
                        slot_utc = COALESCE(?, slot_utc),
                        local_path = COALESCE(?, local_path),
                        updated_at = ?
                    WHERE topic_slug = ? AND item_id = ?
                    """,
                    (state, slot_utc, local_path, utc_now_iso(), topic_slug, item_id),
                )
            else:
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

    def find_committed_by_canonical(self, canonical_id: str, topic_slug: str | None = None) -> dict[str, Any] | None:
        with self.connect() as conn:
            if topic_slug:
                row = conn.execute(
                    """
                    SELECT * FROM items
                    WHERE topic_slug = ? AND canonical_id = ? AND state IN ('COMMITTED', 'PROMOTED')
                    LIMIT 1
                    """,
                    (topic_slug, canonical_id),
                ).fetchone()
            else:
                row = conn.execute(
                    """
                    SELECT * FROM items
                    WHERE canonical_id = ? AND state IN ('COMMITTED', 'PROMOTED')
                    LIMIT 1
                    """,
                    (canonical_id,),
                ).fetchone()
            return dict(row) if row else None

    def find_committed_by_sha(
        self, file_sha256: str | None = None, content_sha256: str | None = None, topic_slug: str | None = None
    ) -> dict[str, Any] | None:
        with self.connect() as conn:
            t_clause = "AND topic_slug = ?" if topic_slug else ""
            t_params = (topic_slug,) if topic_slug else ()
            if file_sha256:
                row = conn.execute(
                    f"SELECT * FROM items WHERE file_sha256 = ? {t_clause} AND state IN ('COMMITTED', 'PROMOTED') LIMIT 1",
                    (file_sha256, *t_params),
                ).fetchone()
                if row:
                    return dict(row)
            if content_sha256:
                row = conn.execute(
                    f"SELECT * FROM items WHERE content_sha256 = ? {t_clause} AND state IN ('COMMITTED', 'PROMOTED') LIMIT 1",
                    (content_sha256, *t_params),
                ).fetchone()
                if row:
                    return dict(row)
            return None

    def find_committed_arxiv_versions(self, base_arxiv_id: str, topic_slug: str | None = None) -> list[dict[str, Any]]:
        with self.connect() as conn:
            if topic_slug:
                rows = conn.execute(
                    """
                    SELECT * FROM items
                    WHERE topic_slug = ? AND canonical_id LIKE ? AND state IN ('COMMITTED', 'PROMOTED')
                    """,
                    (topic_slug, f"arxiv:{base_arxiv_id}%"),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT * FROM items
                    WHERE canonical_id LIKE ? AND state IN ('COMMITTED', 'PROMOTED')
                    """,
                    (f"arxiv:{base_arxiv_id}%",),
                ).fetchall()
            return [dict(r) for r in rows]

    def find_committed_by_normalized_title(
        self, title: str, *, modality: str = "paper", topic_slug: str | None = None
    ) -> dict[str, Any] | None:
        """Exact normalized-title lookup for cross-source paper deduplication (arXiv vs OpenAlex vs OpenReview)."""
        import re as _re

        target = _re.sub(r"[^a-z0-9]+", " ", (title or "").lower()).strip()
        if len(target) < 25:
            return None
        with self.connect() as conn:
            if topic_slug:
                rows = conn.execute(
                    """
                    SELECT item_id, canonical_id, title, work_cluster_id, source
                    FROM items
                    WHERE topic_slug = ? AND modality = ? AND state IN ('COMMITTED', 'PROMOTED')
                    """,
                    (topic_slug, modality),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT item_id, canonical_id, title, work_cluster_id, source
                    FROM items
                    WHERE modality = ? AND state IN ('COMMITTED', 'PROMOTED')
                    """,
                    (modality,),
                ).fetchall()
            for r in rows:
                norm = _re.sub(r"[^a-z0-9]+", " ", (r["title"] or "").lower()).strip()
                if norm == target:
                    return dict(r)
            return None

    def load_committed_github_readme_shingles(self, topic_slug: str | None = None) -> list[dict[str, Any]]:
        """Load cached README 5-gram shingles for committed GitHub repos (used for >=0.92 verbatim clone detection)."""
        out: list[dict[str, Any]] = []
        with self.connect() as conn:
            if topic_slug:
                rows = conn.execute(
                    """
                    SELECT item_id, title, work_cluster_id, meta_json
                    FROM items
                    WHERE topic_slug = ? AND source = 'github' AND state IN ('COMMITTED', 'PROMOTED')
                    """,
                    (topic_slug,),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT item_id, title, work_cluster_id, meta_json
                    FROM items
                    WHERE source = 'github' AND state IN ('COMMITTED', 'PROMOTED')
                    """
                ).fetchall()
            for r in rows:
                try:
                    meta = json.loads(r["meta_json"] or "{}")
                except json.JSONDecodeError:
                    continue
                sh = meta.get("readme_shingles")
                if isinstance(sh, list) and len(sh) >= 15:
                    out.append(
                        {
                            "item_id": r["item_id"],
                            "title": r["title"],
                            "work_cluster_id": r["work_cluster_id"],
                            "shingles": sh,
                        }
                    )
        return out

    def count_queued_items_by_pillar(self, topic_slug: str | None = None) -> dict[str, int]:
        """Count QUEUED items grouped by pillar tag so a busy pillar (e.g. 3DGS) never freezes rare pillars."""
        counts: dict[str, int] = {}
        with self.connect() as conn:
            if topic_slug:
                rows = conn.execute(
                    "SELECT meta_json FROM items WHERE state = 'QUEUED' AND (topic_slug = ? OR topic_slug = '')",
                    (topic_slug,),
                ).fetchall()
            else:
                rows = conn.execute("SELECT meta_json FROM items WHERE state = 'QUEUED'").fetchall()
            for r in rows:
                try:
                    meta = json.loads(r["meta_json"] or "{}")
                except json.JSONDecodeError:
                    meta = {}
                pillar = str(meta.get("pillar") or "general").strip().lower() or "general"
                counts[pillar] = counts.get(pillar, 0) + 1
        return counts

    # --- Durable Producer-Consumer Queue (ZERO dropped #11+ items + Crash Recovery) ---

    def enqueue_item(self, candidate: dict[str, Any], topic_slug: str = "") -> bool:
        """Persist a relevant candidate into SQLite as QUEUED (strictly scoped to topic_slug)."""
        if self.read_only:
            return False
        now = utc_now_iso()
        slug = topic_slug or str(candidate.get("topic_slug") or "")
        payload = {k: v for k, v in candidate.items() if not k.startswith("_")}
        if slug:
            payload["topic_slug"] = slug
        with self.connect() as conn:
            existing = conn.execute(
                "SELECT state FROM items WHERE topic_slug = ? AND item_id = ?", (slug, candidate["item_id"])
            ).fetchone()
            if existing and existing["state"] in ("COMMITTED", "PROMOTED", "RUNNING"):
                return False
            conn.execute(
                """
                INSERT INTO items (
                    topic_slug, item_id, canonical_id, kind, modality, source, state, title,
                    canonical_url, published_date, file_sha256, content_sha256,
                    work_cluster_id, supersedes_item_id, rerank_prob, final_score,
                    meta_json, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, 'QUEUED', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(topic_slug, item_id) DO UPDATE SET
                    state = 'QUEUED',
                    work_cluster_id = COALESCE(excluded.work_cluster_id, items.work_cluster_id),
                    rerank_prob = COALESCE(excluded.rerank_prob, items.rerank_prob),
                    final_score = COALESCE(excluded.final_score, items.final_score),
                    meta_json = excluded.meta_json,
                    updated_at = excluded.updated_at
                """,
                (
                    slug,
                    candidate["item_id"],
                    candidate["canonical_id"],
                    candidate["kind"],
                    candidate["modality"],
                    candidate["source"],
                    candidate["title"],
                    candidate["canonical_url"],
                    candidate.get("published_date"),
                    candidate.get("file_sha256"),
                    candidate.get("content_sha256"),
                    candidate.get("work_cluster_id"),
                    candidate.get("supersedes_item_id"),
                    candidate.get("rerank_prob"),
                    candidate.get("final_score"),
                    json.dumps(payload),
                    now,
                    now,
                ),
            )
            return True

    def count_queued_items(self, topic_slug: str | None = None) -> int:
        with self.connect() as conn:
            if topic_slug:
                row = conn.execute(
                    "SELECT COUNT(*) AS c FROM items WHERE state = 'QUEUED' AND (topic_slug = ? OR topic_slug = '')",
                    (topic_slug,),
                ).fetchone()
            else:
                row = conn.execute("SELECT COUNT(*) AS c FROM items WHERE state = 'QUEUED'").fetchone()
            return int(row["c"]) if row else 0

    def reap_stale_running_items(self, stale_seconds: int = 600) -> int:
        """Crash recovery: reset orphaned RUNNING items (from network/power loss) back to QUEUED."""
        if self.read_only:
            return 0
        from datetime import timedelta

        cutoff = (datetime.now(timezone.utc) - timedelta(seconds=stale_seconds)).strftime("%Y-%m-%dT%H:%M:%SZ")
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                cur = conn.execute(
                    """
                    UPDATE items
                    SET state = 'QUEUED', updated_at = ?
                    WHERE state = 'RUNNING' AND updated_at <= ?
                    """,
                    (utc_now_iso(), cutoff),
                )
                reaped = cur.rowcount
                conn.execute("COMMIT")
                return reaped
            except Exception:
                conn.execute("ROLLBACK")
                raise

    def claim_queued_items(self, limit: int = 15, topic_slug: str | None = None) -> list[dict[str, Any]]:
        """
        Atomically claim top-scoring QUEUED items with modality stratification so papers never
        starve videos, code repos, or web discussions.
        """
        if self.read_only or limit <= 0:
            return []
        now = utc_now_iso()
        topic_clause = "AND (topic_slug = ? OR topic_slug = '')" if topic_slug else ""
        topic_params: tuple[Any, ...] = (topic_slug,) if topic_slug else ()

        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                selected_rows: list[sqlite3.Row] = []
                picked_ids: set[tuple[str, str]] = set()

                def _pillar_of(row: sqlite3.Row) -> str:
                    try:
                        m = json.loads(row["meta_json"] or "{}")
                    except json.JSONDecodeError:
                        return "general"
                    return str(m.get("pillar") or "general").strip().lower() or "general"

                def _pick_round_robin(pool_rows: list[sqlite3.Row], cap: int) -> None:
                    """Deficit Round-Robin across topic pillars so high-volume pillars (e.g. 3DGS) never starve rare ones."""
                    if cap <= 0 or not pool_rows:
                        return
                    by_pillar: dict[str, list[sqlite3.Row]] = {}
                    for r in pool_rows:
                        rk = (r["topic_slug"], r["item_id"])
                        if rk in picked_ids:
                            continue
                        p = _pillar_of(r)
                        by_pillar.setdefault(p, []).append(r)
                    if not by_pillar:
                        return
                    # Order pillars by their highest-scoring available item first, then round-robin 1 per pillar
                    pillar_order = sorted(
                        by_pillar.keys(),
                        key=lambda p: (float(by_pillar[p][0]["final_score"] or 0.0), p),
                        reverse=True,
                    )
                    taken = 0
                    while taken < cap and len(selected_rows) < limit:
                        progressed = False
                        for p in pillar_order:
                            bucket = by_pillar[p]
                            while bucket:
                                cand_row = bucket.pop(0)
                                rk = (cand_row["topic_slug"], cand_row["item_id"])
                                if rk in picked_ids:
                                    continue
                                selected_rows.append(cand_row)
                                picked_ids.add(rk)
                                taken += 1
                                progressed = True
                                break
                            if taken >= cap or len(selected_rows) >= limit:
                                break
                        if not progressed:
                            break

                # Reserve balanced modality quotas first (Videos <= 4, Code <= 3, Web <= 2) when limit >= 6,
                # round-robining across pillars within each modality!
                if limit >= 6:
                    quotas = (("video", min(4, limit // 3)), ("code", min(3, limit // 4)), ("web", min(2, limit // 5)))
                    for mod, q_cap in quotas:
                        if q_cap <= 0 or len(selected_rows) >= limit:
                            continue
                        rows_mod = conn.execute(
                            f"""
                            SELECT topic_slug, item_id, meta_json, work_cluster_id, rerank_prob, final_score
                            FROM items
                            WHERE state = 'QUEUED' AND modality = ? {topic_clause}
                            ORDER BY final_score DESC, created_at ASC
                            LIMIT ?
                            """,
                            (mod, *topic_params, max(q_cap * 8, 40)),
                        ).fetchall()
                        _pick_round_robin(rows_mod, q_cap)

                # Fill remaining slots via Per-Pillar Deficit Round-Robin across all modalities
                rem = limit - len(selected_rows)
                if rem > 0:
                    rows_all = conn.execute(
                        f"""
                        SELECT topic_slug, item_id, meta_json, work_cluster_id, rerank_prob, final_score
                        FROM items
                        WHERE state = 'QUEUED' {topic_clause}
                        ORDER BY final_score DESC, created_at ASC
                        LIMIT ?
                        """,
                        (*topic_params, max((limit + len(picked_ids)) * 8, 120)),
                    ).fetchall()
                    _pick_round_robin(rows_all, rem)

                claimed: list[dict[str, Any]] = []
                for r in selected_rows:
                    conn.execute(
                        "UPDATE items SET state = 'RUNNING', updated_at = ? WHERE topic_slug = ? AND item_id = ?",
                        (now, r["topic_slug"], r["item_id"]),
                    )
                    try:
                        cand = json.loads(r["meta_json"] or "{}")
                    except json.JSONDecodeError:
                        cand = {}
                    cand["item_id"] = r["item_id"]
                    cand["topic_slug"] = r["topic_slug"]
                    if r["work_cluster_id"]:
                        cand["work_cluster_id"] = r["work_cluster_id"]
                    if r["rerank_prob"] is not None:
                        cand["rerank_prob"] = float(r["rerank_prob"])
                    if r["final_score"] is not None:
                        cand["final_score"] = float(r["final_score"])
                    claimed.append(cand)
                conn.execute("COMMIT")
                return claimed
            except Exception:
                conn.execute("ROLLBACK")
                raise

    # --- Namespaced Embeddings (Topic-Scoped) ---

    def save_vector(
        self, item_id: str, model_id: str, modality: str, vec: np.ndarray, topic_slug: str = ""
    ) -> None:
        if self.read_only:
            return
        arr = np.asarray(vec, dtype=np.float32)
        norm = float(np.linalg.norm(arr))
        if norm > 0:
            arr = arr / norm
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO vectors (topic_slug, item_id, model_id, dim, modality, vec_blob, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(topic_slug, item_id, model_id, dim) DO UPDATE SET
                    vec_blob = excluded.vec_blob, created_at = excluded.created_at
                """,
                (topic_slug, item_id, model_id, int(arr.shape[0]), modality, arr.tobytes(), utc_now_iso()),
            )

    def load_vectors(
        self, model_id: str, dim: int, limit: int = 2000, topic_slug: str | None = None
    ) -> list[tuple[str, str, np.ndarray]]:
        with self.connect() as conn:
            if topic_slug is not None:
                rows = conn.execute(
                    """
                    SELECT v.item_id, v.modality, v.vec_blob
                    FROM vectors v
                    JOIN items i ON i.topic_slug = v.topic_slug AND i.item_id = v.item_id
                    WHERE v.topic_slug = ? AND v.model_id = ? AND v.dim = ? AND i.state IN ('COMMITTED', 'PROMOTED')
                    ORDER BY v.created_at DESC
                    LIMIT ?
                    """,
                    (topic_slug, model_id, dim, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT v.item_id, v.modality, v.vec_blob
                    FROM vectors v
                    JOIN items i ON i.topic_slug = v.topic_slug AND i.item_id = v.item_id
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

    def get_item_counts(self, topic_slug: str | None = None) -> dict[str, int]:
        with self.connect() as conn:
            if topic_slug:
                rows = conn.execute(
                    "SELECT state, COUNT(*) AS c FROM items WHERE topic_slug = ? GROUP BY state",
                    (topic_slug,),
                ).fetchall()
                unpromoted_slots = conn.execute(
                    "SELECT COUNT(DISTINCT slot_utc) AS c FROM items WHERE topic_slug = ? AND state = 'COMMITTED' AND slot_utc IS NOT NULL",
                    (topic_slug,),
                ).fetchone()
            else:
                rows = conn.execute("SELECT state, COUNT(*) AS c FROM items GROUP BY state").fetchall()
                unpromoted_slots = conn.execute(
                    "SELECT COUNT(DISTINCT slot_utc) AS c FROM items WHERE state = 'COMMITTED' AND slot_utc IS NOT NULL"
                ).fetchone()
            counts = {str(r["state"]): int(r["c"]) for r in rows}
            counts["unpromoted_slots"] = int(unpromoted_slots["c"]) if unpromoted_slots else 0
            return counts
