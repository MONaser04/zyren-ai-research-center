"""Content-addressed .zrc/blobs/ storage, sources.lock.json manifest, and 500MB LRU cache."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from zrc.config import ZRCPaths


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def store_blob(paths: ZRCPaths, src_file: Path, subdir: str) -> tuple[str, Path]:
    """Copy a raw file into content-addressed .zrc/blobs/<subdir>/<sha256><ext>."""
    digest = sha256_file(src_file)
    dest_dir = paths.blobs / subdir
    dest_dir.mkdir(parents=True, exist_ok=True)
    ext = src_file.suffix.lower() or ".bin"
    dest = dest_dir / f"{digest}{ext}"
    if not dest.exists():
        shutil.copy2(src_file, dest)
    return digest, dest


def update_sources_lock(
    paths: ZRCPaths,
    source_id: str,
    kind: str,
    title: str,
    sha256: str,
    origin: str,
    rel_blob: str,
) -> None:
    """Update Git-tracked vault/sources.lock.json deterministically."""
    if paths.sources_lock.exists():
        data = json.loads(paths.sources_lock.read_text(encoding="utf-8"))
    else:
        data = {"schema_version": "zrc.sources.v1", "sources": {}}

    data.setdefault("sources", {})[source_id] = {
        "kind": kind,
        "title": title,
        "sha256": sha256,
        "origin": origin,
        "blob": rel_blob.replace("\\", "/"),
        "ingested_at": utc_now_iso(),
    }
    sorted_sources = dict(sorted(data["sources"].items()))
    data["sources"] = sorted_sources
    paths.sources_lock.write_text(
        json.dumps(data, indent=2, ensure_ascii=True) + "\n", encoding="utf-8"
    )


def remove_from_sources_lock(paths: ZRCPaths, source_id: str) -> bool:
    """Remove a purged source entry from Git-tracked vault/sources.lock.json deterministically."""
    if not paths.sources_lock.exists():
        return False
    data = json.loads(paths.sources_lock.read_text(encoding="utf-8"))
    sources = data.get("sources", {})
    if source_id not in sources:
        return False
    del sources[source_id]
    data["sources"] = dict(sorted(sources.items()))
    paths.sources_lock.write_text(
        json.dumps(data, indent=2, ensure_ascii=True) + "\n", encoding="utf-8"
    )
    return True


def enforce_lru_cache(cache_dir: Path, max_mb: int = 500) -> int:
    """Evict oldest-accessed files in cache_dir until total size <= max_mb. Returns evicted count."""
    if not cache_dir.exists():
        return 0
    max_bytes = max_mb * 1024 * 1024
    files: list[tuple[float, int, Path]] = []
    total = 0
    for p in cache_dir.rglob("*"):
        if p.is_file():
            st = p.stat()
            files.append((st.st_atime, st.st_size, p))
            total += st.st_size
    if total <= max_bytes:
        return 0
    files.sort(key=lambda item: item[0])  # oldest accessed first
    evicted = 0
    for _, size, p in files:
        if total <= max_bytes:
            break
        try:
            p.unlink(missing_ok=True)
            total -= size
            evicted += 1
        except OSError:
            continue
    return evicted


def touch_cache_file(path: Path) -> None:
    if path.exists():
        os.utime(path, None)
