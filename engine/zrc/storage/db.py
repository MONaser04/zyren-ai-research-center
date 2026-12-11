"""SQLite WAL + FTS5 embedded hybrid knowledge index (CPU-only, zero daemons)."""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3


def compute_normalized_content_hash(text: str) -> str:
    """Canonical fingerprint ignoring whitespace, case, and minor punctuation differences."""
    norm = re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()
    if len(norm) < 20:
        return ""
    return hashlib.sha256(norm.encode("utf-8")).hexdigest()
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterator, Optional


@dataclass
class SearchHit:
    source_id: str
    kind: str
    title: str
    location: str
    snippet: str
    score: float
    flags: list[str]
    channel: str = "lexical"


SCHEMA_SQL = """
PRAGMA journal_mode = WAL;
PRAGMA synchronous = NORMAL;
PRAGMA busy_timeout = 15000;
PRAGMA temp_store = MEMORY;
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS sources (
    source_id TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    title TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    content_sha256 TEXT NOT NULL DEFAULT '',
    blob_path TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}',
    ingested_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS chunks (
    chunk_id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_id TEXT NOT NULL REFERENCES sources(source_id) ON DELETE CASCADE,
    kind TEXT NOT NULL,
    location TEXT NOT NULL,
    heading TEXT NOT NULL DEFAULT '',
    content TEXT NOT NULL,
    flags_json TEXT NOT NULL DEFAULT '[]'
);

CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(
    content,
    heading,
    location,
    source_id UNINDEXED,
    kind UNINDEXED,
    content='chunks',
    content_rowid='chunk_id',
    tokenize="unicode61 tokenchars '_-.'"
);

CREATE TRIGGER IF NOT EXISTS chunks_ai AFTER INSERT ON chunks BEGIN
    INSERT INTO chunks_fts(rowid, content, heading, location, source_id, kind)
    VALUES (new.chunk_id, new.content, new.heading, new.location, new.source_id, new.kind);
END;

CREATE TRIGGER IF NOT EXISTS chunks_ad AFTER DELETE ON chunks BEGIN
    INSERT INTO chunks_fts(chunks_fts, rowid, content, heading, location, source_id, kind)
    VALUES ('delete', old.chunk_id, old.content, old.heading, old.location, old.source_id, old.kind);
END;

CREATE TRIGGER IF NOT EXISTS chunks_au AFTER UPDATE ON chunks BEGIN
    INSERT INTO chunks_fts(chunks_fts, rowid, content, heading, location, source_id, kind)
    VALUES ('delete', old.chunk_id, old.content, old.heading, old.location, old.source_id, old.kind);
    INSERT INTO chunks_fts(rowid, content, heading, location, source_id, kind)
    VALUES (new.chunk_id, new.content, new.heading, new.location, new.source_id, new.kind);
END;

CREATE TABLE IF NOT EXISTS toc_nodes (
    node_id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_id TEXT NOT NULL REFERENCES sources(source_id) ON DELETE CASCADE,
    level INTEGER NOT NULL,
    title TEXT NOT NULL,
    location TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS semantic_embeddings (
    chunk_id INTEGER PRIMARY KEY REFERENCES chunks(chunk_id) ON DELETE CASCADE,
    model_name TEXT NOT NULL,
    dim INTEGER NOT NULL,
    vector_blob BLOB NOT NULL
);
"""


def _sanitize_fts_query(raw: str) -> str:
    """Convert a free-form natural query into a safe FTS5 OR-weighted query."""
    tokens = re.findall(r"[A-Za-z0-9_.\-]+", raw)
    cleaned = [t.strip(".-") for t in tokens if len(t.strip(".-")) >= 2]
    if not cleaned:
        return '""'
    # Quote each token so special chars like hyphens/dots don't break FTS5 syntax
    quoted = [f'"{t}"' for t in dict.fromkeys(cleaned)]
    return " OR ".join(quoted)


class ZRCIndexDB:
    """Single-file SQLite WAL + FTS5 index with safe multi-process read/write timeouts."""

    def __init__(self, db_path: Path, *, read_only: bool = False):
        self.db_path = db_path
        self._read_only = bool(read_only and db_path.is_file())
        if not self._read_only:
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
            self._init_schema()

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        if self._read_only:
            conn = sqlite3.connect(
                f"file:{self.db_path.as_posix()}?mode=ro", uri=True, timeout=15.0
            )
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA busy_timeout = 15000;")
            try:
                yield conn
            finally:
                conn.close()
            return

        conn = sqlite3.connect(str(self.db_path), timeout=15.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode = WAL;")
        conn.execute("PRAGMA busy_timeout = 15000;")
        conn.execute("PRAGMA foreign_keys = ON;")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self.connect() as conn:
            conn.executescript(SCHEMA_SQL)
            # Lightweight forward-compatible migration for existing DBs
            cols = {row["name"] for row in conn.execute("PRAGMA table_info(sources)").fetchall()}
            if "content_sha256" not in cols:
                conn.execute("ALTER TABLE sources ADD COLUMN content_sha256 TEXT NOT NULL DEFAULT ''")

    def find_duplicate(
        self,
        file_sha256: str,
        content_sha256: Optional[str] = None,
    ) -> Optional[dict[str, Any]]:
        """
        Smart 3-tier duplicate check (never relies on filename or title):
        1. Exact byte match (`sha256`) -> catches renamed identical files.
        2. Normalized text fingerprint (`content_sha256`) -> catches re-saved / metadata-edited copies.
        3. Different content with same title/filename -> returns None (both preserved safely).
        """
        with self.connect() as conn:
            row = conn.execute(
                "SELECT source_id, kind, title, sha256, content_sha256 FROM sources WHERE sha256 = ? LIMIT 1",
                (file_sha256,),
            ).fetchone()
            if row:
                return {"match_type": "exact_file_sha256", **dict(row)}
            if content_sha256:
                row2 = conn.execute(
                    "SELECT source_id, kind, title, sha256, content_sha256 FROM sources WHERE content_sha256 = ? AND content_sha256 != '' LIMIT 1",
                    (content_sha256,),
                ).fetchone()
                if row2:
                    return {"match_type": "normalized_content_sha256", **dict(row2)}
        return None

    def upsert_source(
        self,
        source_id: str,
        kind: str,
        title: str,
        sha256: str,
        blob_path: str,
        ingested_at: str,
        chunks: list[dict[str, Any]],
        toc: Optional[list[dict[str, Any]]] = None,
        metadata: Optional[dict[str, Any]] = None,
        content_sha256: str = "",
    ) -> int:
        """Atomically validate, sanitize, and replace a source, its chunks, FTS5 entries, and TOC tree."""
        from zrc.storage.hygiene import validate_chunks_for_index

        clean_chunks = validate_chunks_for_index(kind, chunks)
        if not content_sha256 and clean_chunks:
            content_sha256 = compute_normalized_content_hash(
                "\n".join(str(c.get("content", "")) for c in clean_chunks)
            )
        def _utf8_safe(val: Any) -> str:
            return str(val).encode("utf-8", errors="ignore").decode("utf-8")

        with self.connect() as conn:
            conn.execute("DELETE FROM sources WHERE source_id = ?", (source_id,))
            conn.execute(
                """
                INSERT INTO sources (source_id, kind, title, sha256, content_sha256, blob_path, metadata_json, ingested_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    source_id,
                    kind,
                    _utf8_safe(title),
                    sha256,
                    content_sha256,
                    blob_path,
                    json.dumps(metadata or {}, ensure_ascii=True),
                    ingested_at,
                ),
            )
            for ch in clean_chunks:
                conn.execute(
                    """
                    INSERT INTO chunks (source_id, kind, location, heading, content, flags_json)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        source_id,
                        kind,
                        _utf8_safe(ch.get("location", "")),
                        _utf8_safe(ch.get("heading", "")),
                        _utf8_safe(ch.get("content", "")),
                        json.dumps(ch.get("flags", []), ensure_ascii=True),
                    ),
                )
            for node in toc or []:
                conn.execute(
                    """
                    INSERT INTO toc_nodes (source_id, level, title, location)
                    VALUES (?, ?, ?, ?)
                    """,
                    (
                        source_id,
                        int(node.get("level", 1)),
                        _utf8_safe(node.get("title", "")),
                        _utf8_safe(node.get("location", "")),
                    ),
                )
        return len(clean_chunks)

    def delete_source(self, source_id: str) -> bool:
        """Atomically remove a source and cascade-delete its chunks, FTS5 entries, TOC, and embeddings."""
        with self.connect() as conn:
            cur = conn.execute("DELETE FROM sources WHERE source_id = ?", (source_id,))
            return cur.rowcount > 0

    def rebuild_fts(self) -> None:
        """Rebuild and optimize the SQLite FTS5 virtual table after purges or sanitization."""
        with self.connect() as conn:
            conn.execute("INSERT INTO chunks_fts(chunks_fts) VALUES('rebuild');")
            conn.execute("INSERT INTO chunks_fts(chunks_fts) VALUES('optimize');")

    def get_source(self, source_id: str) -> Optional[dict[str, Any]]:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM sources WHERE source_id = ?", (source_id,)
            ).fetchone()
            if not row:
                return None
            out = dict(row)
            out["metadata"] = json.loads(out.pop("metadata_json", "{}"))
            return out

    def list_sources(self) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT source_id, kind, title, sha256, blob_path, ingested_at FROM sources ORDER BY ingested_at DESC"
            ).fetchall()
            return [dict(r) for r in rows]

    def get_toc(self, source_id: str) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT level, title, location FROM toc_nodes WHERE source_id = ? ORDER BY node_id ASC",
                (source_id,),
            ).fetchall()
            return [dict(r) for r in rows]

    def search_lexical(
        self,
        query: str,
        limit: int = 8,
        kind: Optional[str] = None,
    ) -> list[SearchHit]:
        fts_q = _sanitize_fts_query(query)
        if fts_q == '""':
            return []

        sql = """
            SELECT
                c.source_id,
                c.kind,
                s.title,
                c.location,
                c.flags_json,
                snippet(chunks_fts, 0, '[', ']', ' ... ', 28) AS snip,
                bm25(chunks_fts) AS rank_score
            FROM chunks_fts
            JOIN chunks c ON c.chunk_id = chunks_fts.rowid
            JOIN sources s ON s.source_id = c.source_id
            WHERE chunks_fts MATCH ?
        """
        params: list[Any] = [fts_q]
        if kind:
            sql += " AND c.kind = ?"
            params.append(kind)
        sql += " ORDER BY rank_score ASC LIMIT ?"
        params.append(limit)

        with self.connect() as conn:
            rows = conn.execute(sql, params).fetchall()

        hits: list[SearchHit] = []
        for r in rows:
            hits.append(
                SearchHit(
                    source_id=r["source_id"],
                    kind=r["kind"],
                    title=r["title"],
                    location=r["location"],
                    snippet=r["snip"].replace("\n", " ").strip(),
                    score=round(-float(r["rank_score"]), 4),
                    flags=json.loads(r["flags_json"] or "[]"),
                    channel="lexical",
                )
            )
        return hits

    def search_semantic_optional(
        self,
        query: str,
        limit: int = 6,
        kind: Optional[str] = None,
    ) -> tuple[list[SearchHit], Optional[str]]:
        """
        Opt-in CPU semantic search (Phase 0B).
        Returns a SEPARATE ranked list (never blind RRF) so the frontier LLM acts
        as a zero-VRAM listwise reranker without incurring The Fusion Tax.
        Uses thread-pinned ONNX (intra_op=2) if fastembed is installed, or reports unavailability cleanly.
        """
        try:
            import numpy as np
            from fastembed import TextEmbedding  # type: ignore
        except ImportError:
            return [], (
                "Semantic extra not installed. Install with `uv sync --extra semantic` "
                "for opt-in CPU FastEmbed + sqlite-vec retrieval."
            )

        embedder = TextEmbedding(model_name="BAAI/bge-small-en-v1.5", threads=2)
        q_vec = next(embedder.embed([query]))
        q_norm = q_vec / (np.linalg.norm(q_vec) + 1e-12)

        with self.connect() as conn:
            sql = """
                SELECT c.chunk_id, c.source_id, c.kind, s.title, c.location, c.content, c.flags_json,
                       e.vector_blob
                FROM chunks c
                JOIN sources s ON s.source_id = c.source_id
                LEFT JOIN semantic_embeddings e ON e.chunk_id = c.chunk_id
            """
            params: list[Any] = []
            if kind:
                sql += " WHERE c.kind = ?"
                params.append(kind)
            rows = conn.execute(sql, params).fetchall()

            missing = [(r["chunk_id"], r["content"]) for r in rows if r["vector_blob"] is None]
            if missing:
                texts = [t[:2000] for _, t in missing]
                vecs = list(embedder.embed(texts))
                for (cid, _), v in zip(missing, vecs):
                    arr = np.asarray(v, dtype=np.float32)
                    # int8 scalar quantization to cut memory footprint ~4x
                    scale = float(np.max(np.abs(arr)) + 1e-12)
                    q8 = np.clip(np.round((arr / scale) * 127.0), -127, 127).astype(np.int8)
                    conn.execute(
                        """
                        INSERT OR REPLACE INTO semantic_embeddings (chunk_id, model_name, dim, vector_blob)
                        VALUES (?, ?, ?, ?)
                        """,
                        (cid, "BAAI/bge-small-en-v1.5", int(arr.size), q8.tobytes()),
                    )
                rows = conn.execute(sql, params).fetchall()

        scored: list[SearchHit] = []
        for r in rows:
            blob = r["vector_blob"]
            if not blob:
                continue
            vec = np.frombuffer(blob, dtype=np.int8).astype(np.float32)
            v_norm = vec / (np.linalg.norm(vec) + 1e-12)
            sim = float(np.dot(q_norm[: vec.size], v_norm))
            scored.append(
                SearchHit(
                    source_id=r["source_id"],
                    kind=r["kind"],
                    title=r["title"],
                    location=r["location"],
                    snippet=r["content"][:220].replace("\n", " ").strip(),
                    score=round(sim, 4),
                    flags=json.loads(r["flags_json"] or "[]"),
                    channel="semantic",
                )
            )
        scored.sort(key=lambda h: h.score, reverse=True)
        return scored[:limit], None

    def stats(self) -> dict[str, int]:
        with self.connect() as conn:
            s_cnt = conn.execute("SELECT COUNT(*) FROM sources").fetchone()[0]
            c_cnt = conn.execute("SELECT COUNT(*) FROM chunks").fetchone()[0]
            t_cnt = conn.execute("SELECT COUNT(*) FROM toc_nodes").fetchone()[0]
        return {"sources": int(s_cnt), "chunks": int(c_cnt), "toc_nodes": int(t_cnt)}

    def recent_sources(self, limit: int = 5) -> list[dict[str, Any]]:
        """Return the most recently ingested sources for deterministic session resume."""
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT source_id, kind, title, ingested_at
                FROM sources
                ORDER BY ingested_at DESC, rowid DESC
                LIMIT ?
                """,
                (max(1, int(limit)),),
            ).fetchall()
        return [dict(r) for r in rows]
