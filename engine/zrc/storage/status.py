"""Deterministic live session-status aggregator reading directly from ZRC & Harvester stores."""

from __future__ import annotations

import json
import sqlite3
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from zrc.config import ZRCPaths, get_active_project
from zrc.storage.db import ZRCIndexDB
from zrc.storage.receipts import list_receipts


def _iso_utc_from_epoch(ts: float) -> str:
    return datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _extract_report_title(path: Path) -> str:
    if path.suffix.lower() not in {".md", ".txt"}:
        return path.stem
    try:
        with path.open("r", encoding="utf-8", errors="replace") as fh:
            headings: list[str] = []
            for _ in range(12):
                line = fh.readline()
                if not line:
                    break
                s = line.strip()
                if s.startswith("#"):
                    clean = s.lstrip("#").strip()
                    if clean:
                        headings.append(clean)
                        if len(headings) == 2 or not s.startswith("# "):
                            break
            if headings:
                return " — ".join(headings)[:140]
    except OSError:
        pass
    return path.stem


def _recent_files(paths: ZRCPaths, rel_dirs: tuple[str, ...], limit: int) -> list[dict[str, Any]]:
    candidates: list[tuple[float, Path]] = []
    for rel in rel_dirs:
        base = paths.vault / rel
        if not base.is_dir():
            continue
        for p in base.rglob("*"):
            if p.is_file() and p.suffix.lower() in {".md", ".pdf", ".txt"}:
                candidates.append((p.stat().st_mtime, p))
    candidates.sort(key=lambda item: item[0], reverse=True)
    out: list[dict[str, Any]] = []
    for mtime, p in candidates[:limit]:
        try:
            display_path = str(p.relative_to(paths.root)).replace("\\", "/")
        except ValueError:
            display_path = str(p).replace("\\", "/")
        out.append(
            {
                "path": display_path,
                "title": _extract_report_title(p),
                "size_kb": round(p.stat().st_size / 1024, 1),
                "modified_utc": _iso_utc_from_epoch(mtime),
            }
        )
    return out


def _recent_hep_events(paths: ZRCPaths, limit: int) -> list[dict[str, Any]]:
    if not paths.hep_events.is_dir():
        return []
    files = sorted(paths.hep_events.glob("*.json"), reverse=True)[:limit]
    events: list[dict[str, Any]] = []
    for p in files:
        try:
            raw = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        events.append(
            {
                "event_ulid": raw.get("event_ulid"),
                "hypothesis_id": raw.get("hypothesis_id"),
                "verdict": raw.get("verdict"),
                "timestamp_utc": raw.get("timestamp_utc"),
                "note": raw.get("note", ""),
            }
        )
    return events


def _summarize_hypotheses_md(path: Path, limit: int) -> list[dict[str, str]]:
    if not path.is_file():
        return []
    rows: list[dict[str, str]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if not s.startswith("|") or s.startswith("| Hypothesis ID") or s.startswith("| :---"):
            continue
        cols = [c.strip().strip("`") for c in s.strip("|").split("|")]
        if len(cols) >= 6:
            rows.append(
                {
                    "id": cols[0],
                    "description": cols[2],
                    "status": cols[4],
                    "latest_receipt": cols[5],
                }
            )
    return rows[-limit:]


def _compact_receipts(paths: ZRCPaths, limit: int, *, include_raw: bool = False) -> list[dict[str, Any]]:
    receipts = list_receipts(paths)[-limit:]
    out: list[dict[str, Any]] = []
    for r in reversed(receipts):
        if include_raw:
            out.append(r)
            continue
        out.append(
            {
                "run_ulid": r.get("run_ulid"),
                "hypothesis_id": r.get("hypothesis_id"),
                "domain_id": r.get("domain_id"),
                "verdict": (r.get("predicate") or {}).get("verdict") or r.get("verdict"),
                "timestamp_utc": r.get("timestamp_utc"),
                "metrics": r.get("metrics") or {},
            }
        )
    return out


def _harvester_snapshot(root: Path, topic_slug: Optional[str]) -> dict[str, Any]:
    db_path = root / ".harvester" / "harvester_state.db"
    if not db_path.is_file():
        return {"available": False}
    conn: Optional[sqlite3.Connection] = None
    try:
        conn = sqlite3.connect(f"file:{db_path.as_posix()}?mode=ro", uri=True, timeout=2.0)
        conn.row_factory = sqlite3.Row
        if topic_slug:
            run_row = conn.execute(
                """
                SELECT run_ulid, topic_slug, slot_utc, status, started_at, finished_at,
                       discovered_count, accepted_count, dedup_dropped_count
                FROM runs WHERE topic_slug = ? ORDER BY started_at DESC LIMIT 1
                """,
                (topic_slug,),
            ).fetchone()
            state_rows = conn.execute(
                "SELECT state, COUNT(*) AS cnt FROM items WHERE topic_slug = ? GROUP BY state",
                (topic_slug,),
            ).fetchall()
        else:
            run_row = conn.execute(
                """
                SELECT run_ulid, topic_slug, slot_utc, status, started_at, finished_at,
                       discovered_count, accepted_count, dedup_dropped_count
                FROM runs ORDER BY started_at DESC LIMIT 1
                """
            ).fetchone()
            state_rows = conn.execute(
                "SELECT state, COUNT(*) AS cnt FROM items GROUP BY state"
            ).fetchall()
        return {
            "available": True,
            "topic_slug": topic_slug or "all",
            "latest_run": dict(run_row) if run_row else None,
            "item_state_counts": {str(r["state"]): int(r["cnt"]) for r in state_rows},
        }
    except sqlite3.Error as exc:
        return {"available": False, "error": str(exc)}
    finally:
        if conn is not None:
            conn.close()


def _git_snapshot(root: Path, limit: int) -> dict[str, Any]:
    if not (root / ".git").exists():
        return {"available": False}
    try:
        st = subprocess.run(
            ["git", "status", "-s"],
            cwd=root,
            capture_output=True,
            text=True,
            timeout=2.0,
        )
        lg = subprocess.run(
            ["git", "log", f"-n{limit}", "--format=%h|%cs|%s"],
            cwd=root,
            capture_output=True,
            text=True,
            timeout=2.0,
        )
        changed = [line for line in st.stdout.splitlines() if line.strip()] if st.returncode == 0 else []
        commits = []
        if lg.returncode == 0:
            for line in lg.stdout.splitlines():
                parts = line.split("|", 2)
                if len(parts) == 3:
                    commits.append({"hash": parts[0], "date": parts[1], "subject": parts[2]})
        return {
            "available": True,
            "dirty_count": len(changed),
            "dirty_preview": changed[:15],
            "recent_commits": commits,
        }
    except (OSError, subprocess.SubprocessError) as exc:
        return {"available": False, "error": str(exc)}


def _memory_file_stats(paths: ZRCPaths) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for label, p in (
        ("anchor_spec", paths.anchor_spec),
        ("hypotheses", paths.hypotheses_md),
        ("lessons", paths.lessons),
        ("dead_ends", paths.dead_ends),
    ):
        if p.is_file():
            text = p.read_text(encoding="utf-8")
            bullet_count = sum(1 for ln in text.splitlines() if ln.lstrip().startswith("- "))
            out[label] = {
                "exists": True,
                "bytes": len(text.encode("utf-8")),
                "bullets": bullet_count,
            }
        else:
            out[label] = {"exists": False}
    return out


def collect_project_status(
    paths: ZRCPaths,
    db: ZRCIndexDB,
    *,
    limit: int = 5,
    include_raw_receipts: bool = False,
) -> dict[str, Any]:
    """
    Aggregate live project state directly from ZRC SQLite, vault artifacts, receipts, Harvester, and Git.
    Single source of truth with zero redundant summary cache files.
    """
    lim = max(1, int(limit))
    slug = paths.project_slug or "legacy"
    return {
        "project": slug,
        "active_project": get_active_project(paths.root) or slug,
        "root": str(paths.root),
        "vault_dir": str(paths.vault),
        "index_stats": db.stats(),
        "recent_sources": db.recent_sources(limit=lim),
        "recent_reports": _recent_files(paths, ("reports", "drafts"), limit=lim),
        "hypotheses": _summarize_hypotheses_md(paths.hypotheses_md, limit=lim),
        "recent_hep_events": _recent_hep_events(paths, limit=lim),
        "recent_receipts": _compact_receipts(paths, limit=lim, include_raw=include_raw_receipts),
        "harvester": _harvester_snapshot(paths.root, paths.project_slug),
        "memory_files": _memory_file_stats(paths),
        "git": _git_snapshot(paths.root, limit=min(lim, 5)),
    }
