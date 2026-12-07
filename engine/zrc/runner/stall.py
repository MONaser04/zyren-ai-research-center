"""Session- and worker-scoped stall detector injecting [STALL_BREAKER] at context tail only."""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Optional

from filelock import FileLock

from zrc.config import ZRCPaths


def normalize_error_signature(error_text: str) -> str:
    """Normalize volatile tokens (paths, timestamps, hex addresses, line numbers) into a stable hash."""
    cleaned = error_text.strip().lower()
    cleaned = re.sub(r"0x[0-9a-f]+", "0xADDR", cleaned)
    cleaned = re.sub(r"\b\d{4}-\d{2}-\d{2}[t ]\d{2}:\d{2}:\d{2}z?\b", "TS", cleaned)
    cleaned = re.sub(r"\b\d+\.\d+\b", "FLOAT", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned)[:512]
    return hashlib.sha256(cleaned.encode("utf-8")).hexdigest()[:16]


def record_outcome_and_check_stall(
    paths: ZRCPaths,
    session_id: str,
    worker_id: str,
    succeeded: bool,
    error_text: str = "",
    threshold: int = 3,
) -> Optional[str]:
    """
    Track consecutive identical error signatures per (session_id, worker_id).
    Never mutates system prompt prefix; returns a [STALL_BREAKER] string to append to tool output tail.
    """
    stalls_dir = paths.runtime / "stalls"
    stalls_dir.mkdir(parents=True, exist_ok=True)
    safe_key = re.sub(r"[^a-zA-Z0-9_-]", "_", f"{session_id}__{worker_id}")[:80]
    state_file = stalls_dir / f"{safe_key}.json"
    lock_file = stalls_dir / f"{safe_key}.lock"

    with FileLock(str(lock_file), timeout=10.0):
        if succeeded:
            state_file.write_text(
                json.dumps({"last_sig": None, "count": 0}, ensure_ascii=True),
                encoding="utf-8",
            )
            return None

        sig = normalize_error_signature(error_text or "unknown_failure")
        if state_file.exists():
            prev = json.loads(state_file.read_text(encoding="utf-8"))
        else:
            prev = {"last_sig": None, "count": 0}

        count = (int(prev.get("count", 0)) + 1) if prev.get("last_sig") == sig else 1
        state_file.write_text(
            json.dumps({"last_sig": sig, "count": count}, ensure_ascii=True),
            encoding="utf-8",
        )

        if count >= threshold:
            return (
                f"[STALL_BREAKER] Identical failure signature '{sig}' repeated {count} consecutive times "
                f"for session={session_id}, worker={worker_id}. STOP retrying the same patch: "
                "inspect the 4-panel contact sheet or raw trace, log the dead end in vault/DEAD_ENDS.md, "
                "and switch to a fundamentally different hypothesis or escalate to the planner."
            )
    return None
