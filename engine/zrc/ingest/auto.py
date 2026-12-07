"""
Unified auto-ingestion for a single file OR an entire recursive folder (`zrc ingest auto <path>`).

Uses smart 3-tier deduplication (NEVER filename/title-based):
1. Exact file SHA-256 -> skips renamed identical copies.
2. Normalized text content SHA-256 -> skips re-saved / metadata-edited copies.
3. Different content with same title/filename -> ingests both cleanly with unique hash-suffixed IDs.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any

from zrc.config import ZRCPaths
from zrc.ingest.arxiv import ingest_arxiv
from zrc.ingest.pdf import ingest_pdf
from zrc.ingest.pptx import ingest_pptx
from zrc.ingest.video import ingest_video
from zrc.ingest.web import ingest_web
from zrc.storage.blobs import sha256_file, store_blob, update_sources_lock, utc_now_iso
from zrc.storage.db import ZRCIndexDB, compute_normalized_content_hash
from zrc.storage.hygiene import (
    ContentHygieneError,
    chunk_text_bounded,
    detect_magic_format,
    validate_and_sanitize_text,
)


VIDEO_EXTS = {".mp4", ".mkv", ".webm", ".mov", ".avi"}
TEXT_EXTS = {".md", ".txt", ".rst", ".csv", ".tsv", ".json", ".yaml", ".yml", ".py", ".slang", ".cu", ".cpp", ".h"}
HTML_EXTS = {".html", ".htm"}
SKIP_DIR_NAMES = {".git", ".venv", "__pycache__", ".zrc", "node_modules", "drafts", "quarantine"}
OMML_NS = "http://schemas.openxmlformats.org/officeDocument/2006/math"
W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


def _ingest_docx_file(paths: ZRCPaths, db: ZRCIndexDB, file_path: Path, force: bool = False) -> dict[str, Any]:
    """Extract Word (.docx) paragraphs AND native OMML equations (m:oMath) on CPU with zero extra deps."""
    file_sha = sha256_file(file_path)
    if not force:
        dup = db.find_duplicate(file_sha256=file_sha)
        if dup:
            return {
                "status": "SKIPPED_DUPLICATE",
                "match_type": dup["match_type"],
                "existing_source_id": dup["source_id"],
                "existing_title": dup["title"],
                "path": str(file_path),
            }

    paragraphs: list[str] = []
    equations: list[str] = []
    with zipfile.ZipFile(file_path, "r") as zf:
        if "word/document.xml" in zf.namelist():
            root = ET.fromstring(zf.read("word/document.xml"))
            for p in root.iter(f"{{{W_NS}}}p"):
                parts: list[str] = []
                for el in p.iter():
                    if el.tag == f"{{{W_NS}}}t" and el.text:
                        parts.append(el.text)
                    elif el.tag == f"{{{OMML_NS}}}t" and el.text:
                        parts.append(el.text)
                line = "".join(parts).strip()
                if line:
                    paragraphs.append(line)
            for om in root.iter(f"{{{OMML_NS}}}oMath"):
                eq = "".join(el.text for el in om.iter(f"{{{OMML_NS}}}t") if el.text).strip()
                if eq and eq not in equations:
                    equations.append(eq)

    full_text = "\n\n".join(paragraphs)
    if equations:
        full_text += "\n\n[OMML_EQUATIONS]\n" + "\n".join(f"- {eq}" for eq in equations)
    content_sha = compute_normalized_content_hash(full_text)
    if not force:
        dup = db.find_duplicate(file_sha256=file_sha, content_sha256=content_sha)
        if dup:
            return {
                "status": "SKIPPED_DUPLICATE",
                "match_type": dup["match_type"],
                "existing_source_id": dup["source_id"],
                "existing_title": dup["title"],
                "path": str(file_path),
            }

    digest, blob_path = store_blob(paths, file_path, subdir="docx")
    title = file_path.stem
    sid = f"docx:{_slugify(title)}-{digest[:8]}"
    rel_blob = str(blob_path.relative_to(paths.root)).replace("\\", "/")
    flags = ["DOCX_DOCUMENT"] + (["OMML_EXTRACTED"] if equations else [])
    chunks = [
        {
            "location": "doc:1",
            "heading": title,
            "content": full_text or f"[Empty DOCX: {title}]",
            "flags": flags,
        }
    ]
    n_chunks = db.upsert_source(
        source_id=sid,
        kind="docx",
        title=title,
        sha256=digest,
        content_sha256=content_sha,
        blob_path=rel_blob,
        ingested_at=utc_now_iso(),
        chunks=chunks,
        toc=[{"level": 1, "title": title, "location": "doc:1"}],
        metadata={"omml_equations_extracted": len(equations)},
    )
    update_sources_lock(
        paths,
        source_id=sid,
        kind="docx",
        title=title,
        sha256=digest,
        origin=str(file_path.resolve()),
        rel_blob=rel_blob,
    )
    return {
        "status": "INGESTED",
        "source_id": sid,
        "kind": "docx",
        "title": title,
        "chunks": n_chunks,
        "omml_equations_extracted": len(equations),
        "sha256": digest,
    }


def _ingest_url_shortcut(paths: ZRCPaths, db: ZRCIndexDB, file_path: Path, force: bool = False) -> dict[str, Any]:
    """Read a Windows .url shortcut and archive the target web page."""
    raw = file_path.read_text(encoding="utf-8", errors="replace")
    m = re.search(r"URL\s*=\s*(\S+)", raw, re.IGNORECASE)
    if not m:
        return {"status": "SKIPPED_UNSUPPORTED", "path": str(file_path), "ext": ".url"}
    return ingest_web(paths, db, url=m.group(1).strip(), title=file_path.stem, force=force)


def _slugify(text: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", text.strip().lower()).strip("-")
    return slug[:48] or "note"


def _ingest_text_file(paths: ZRCPaths, db: ZRCIndexDB, file_path: Path, force: bool = False) -> dict[str, Any]:
    with file_path.open("rb") as f:
        head = f.read(4096)
    magic = detect_magic_format(head)
    if magic is not None:
        raise ContentHygieneError(
            f"Refusing binary file ({magic}) disguised with text extension: {file_path.name}",
            code="REJECTED_DISGUISED_BINARY",
        )
    if b"\x00" in head:
        raise ContentHygieneError(
            f"Null bytes detected in text file: {file_path.name}",
            code="NULL_BYTES_IN_TEXT",
        )

    raw_text = file_path.read_text(encoding="utf-8", errors="replace")
    sanitized = validate_and_sanitize_text(raw_text, kind="note", allow_large=True)
    raw_text = sanitized.text

    file_sha = sha256_file(file_path)
    content_sha = compute_normalized_content_hash(raw_text)
    if not force:
        dup = db.find_duplicate(file_sha256=file_sha, content_sha256=content_sha)
        if dup:
            return {
                "status": "SKIPPED_DUPLICATE",
                "match_type": dup["match_type"],
                "existing_source_id": dup["source_id"],
                "existing_title": dup["title"],
                "path": str(file_path),
            }

    digest, blob_path = store_blob(paths, file_path, subdir="notes")
    title = file_path.stem
    sid = f"note:{_slugify(title)}-{digest[:8]}"
    rel_blob = str(blob_path.relative_to(paths.root)).replace("\\", "/")
    base_flags = ["TEXT_NOTE", *sanitized.extra_flags]
    if len(raw_text) <= 8_000:
        chunks = [
            {
                "location": "line:1",
                "heading": title,
                "content": raw_text,
                "flags": base_flags,
            }
        ]
    else:
        chunks = chunk_text_bounded(
            raw_text,
            max_chars=8_000,
            location_prefix="sec",
            heading_prefix=title,
            base_flags=base_flags,
        )
    n_chunks = db.upsert_source(
        source_id=sid,
        kind="note",
        title=title,
        sha256=digest,
        content_sha256=content_sha,
        blob_path=rel_blob,
        ingested_at=utc_now_iso(),
        chunks=chunks,
        toc=[{"level": 1, "title": c["heading"], "location": c["location"]} for c in chunks[:20]],
    )
    update_sources_lock(
        paths,
        source_id=sid,
        kind="note",
        title=title,
        sha256=digest,
        origin=str(file_path.resolve()),
        rel_blob=rel_blob,
    )
    return {
        "status": "INGESTED",
        "source_id": sid,
        "kind": "note",
        "title": title,
        "chunks": n_chunks,
        "sha256": digest,
    }


def _ingest_single_file(
    paths: ZRCPaths,
    db: ZRCIndexDB,
    file_path: Path,
    force: bool = False,
) -> dict[str, Any]:
    file_path = file_path.resolve()
    ext = file_path.suffix.lower()

    # Fast Tier-1 exact byte dedup before heavy parsing
    file_sha = sha256_file(file_path)
    if not force:
        dup = db.find_duplicate(file_sha256=file_sha)
        if dup:
            return {
                "status": "SKIPPED_DUPLICATE",
                "match_type": dup["match_type"],
                "existing_source_id": dup["source_id"],
                "existing_title": dup["title"],
                "path": str(file_path),
            }

    if ext == ".pdf":
        info = ingest_pdf(paths, db, file_path)
    elif ext == ".pptx":
        info = ingest_pptx(paths, db, file_path)
    elif ext == ".docx":
        return _ingest_docx_file(paths, db, file_path, force=force)
    elif ext == ".url":
        return _ingest_url_shortcut(paths, db, file_path, force=force)
    elif ext in VIDEO_EXTS:
        info = ingest_video(paths, db, file_path)
    elif ext in HTML_EXTS:
        raw_html = file_path.read_text(encoding="utf-8", errors="replace")
        return ingest_web(
            paths,
            db,
            url=f"file://{file_path.as_posix()}",
            title=file_path.stem,
            raw_html=raw_html,
            force=force,
        )
    elif ext in TEXT_EXTS:
        return _ingest_text_file(paths, db, file_path, force=force)
    elif ext == ".tex" or file_path.name.lower().endswith(".tar.gz"):
        arxiv_stem = file_path.name[:-7] if file_path.name.lower().endswith(".tar.gz") else file_path.stem
        info = ingest_arxiv(paths, db, arxiv_id=arxiv_stem, local_source_file=file_path)
    else:
        return {"status": "SKIPPED_UNSUPPORTED", "path": str(file_path), "ext": ext}

    # Tier-2 normalized content dedup check: if content matches an earlier DIFFERENT-SHA source, deduplicate cleanly
    if not force and "source_id" in info:
        src = db.get_source(info["source_id"])
        if src and src.get("content_sha256"):
            with db.connect() as conn:
                earlier = conn.execute(
                    """
                    SELECT source_id, title FROM sources
                    WHERE content_sha256 = ? AND source_id != ?
                    ORDER BY ingested_at ASC LIMIT 1
                    """,
                    (src["content_sha256"], info["source_id"]),
                ).fetchone()
                if earlier:
                    conn.execute("DELETE FROM sources WHERE source_id = ?", (info["source_id"],))
                    return {
                        "status": "SKIPPED_DUPLICATE",
                        "match_type": "normalized_content_sha256",
                        "existing_source_id": earlier["source_id"],
                        "existing_title": earlier["title"],
                        "path": str(file_path),
                    }

    return {"status": "INGESTED", **info}


def ingest_auto(
    paths: ZRCPaths,
    db: ZRCIndexDB,
    target_path: Path,
    force: bool = False,
) -> dict[str, Any]:
    """Ingest either a single file or every supported file inside a folder recursively."""
    target_path = target_path.resolve()
    if not target_path.exists():
        raise FileNotFoundError(f"Path not found: {target_path}")

    if target_path.is_file():
        res = _ingest_single_file(paths, db, target_path, force=force)
        return {
            "target": str(target_path),
            "mode": "file",
            "ingested": 1 if res.get("status") == "INGESTED" else 0,
            "skipped_duplicates": 1 if res.get("status") == "SKIPPED_DUPLICATE" else 0,
            "skipped_unsupported": 1 if res.get("status") == "SKIPPED_UNSUPPORTED" else 0,
            "errors": 0,
            "items": [res],
        }

    items: list[dict[str, Any]] = []
    ingested = 0
    dups = 0
    unsupported = 0
    errors = 0

    for p in sorted(target_path.rglob("*")):
        if not p.is_file():
            continue
        rel_parts = p.relative_to(target_path).parts
        if any(part in SKIP_DIR_NAMES for part in rel_parts):
            continue
        # Skip standalone subtitle files when a sibling video exists (video.py consumes them)
        if p.suffix.lower() in {".srt", ".vtt"} and any(
            p.with_suffix(vext).exists() for vext in VIDEO_EXTS
        ):
            continue
        try:
            res = _ingest_single_file(paths, db, p, force=force)
        except Exception as exc:
            res = {"status": "ERROR", "path": str(p), "error": str(exc)}
            errors += 1
        else:
            st = res.get("status")
            if st == "INGESTED":
                ingested += 1
            elif st == "SKIPPED_DUPLICATE":
                dups += 1
            elif st == "SKIPPED_UNSUPPORTED":
                unsupported += 1
        items.append(res)

    return {
        "target": str(target_path),
        "mode": "folder",
        "ingested": ingested,
        "skipped_duplicates": dups,
        "skipped_unsupported": unsupported,
        "errors": errors,
        "items": items,
    }
