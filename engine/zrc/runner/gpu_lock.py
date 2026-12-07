"""Cross-platform exclusive GPU mutex and workspace lease lock (Windows + Linux via filelock)."""

from __future__ import annotations

import json
import os
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from filelock import FileLock

from zrc.config import ZRCPaths
from zrc.storage.blobs import utc_now_iso


@contextmanager
def acquire_gpu_lock(paths: ZRCPaths, device_id: str = "0", timeout_s: float = 120.0) -> Iterator[Path]:
    """Acquire an exclusive cross-platform lock for a compute device to prevent benchmark interference."""
    paths.runtime.mkdir(parents=True, exist_ok=True)
    lock_path = paths.runtime / f"gpu_{device_id}.lock"
    meta_path = paths.runtime / f"gpu_{device_id}.meta.json"
    lock = FileLock(str(lock_path), timeout=timeout_s)
    with lock:
        meta_path.write_text(
            json.dumps(
                {"pid": os.getpid(), "device_id": device_id, "acquired_at": utc_now_iso()},
                ensure_ascii=True,
            ),
            encoding="utf-8",
        )
        try:
            yield lock_path
        finally:
            meta_path.unlink(missing_ok=True)


@contextmanager
def acquire_workspace_lease(
    paths: ZRCPaths,
    mode: str = "interactive",
    timeout_s: float = 30.0,
) -> Iterator[Path]:
    """Prevent split-brain writes between interactive sessions and overnight `zrc loop` runs."""
    paths.runtime.mkdir(parents=True, exist_ok=True)
    lock_path = paths.runtime / "lease.lock"
    meta_path = paths.runtime / "lease.meta.json"
    lock = FileLock(str(lock_path), timeout=timeout_s)
    with lock:
        meta_path.write_text(
            json.dumps(
                {"pid": os.getpid(), "mode": mode, "acquired_at": utc_now_iso()},
                ensure_ascii=True,
            ),
            encoding="utf-8",
        )
        try:
            yield lock_path
        finally:
            meta_path.unlink(missing_ok=True)
