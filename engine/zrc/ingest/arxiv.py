"""Priority-1 arXiv raw LaTeX source ingestion (100% lossless equations, zero OCR error)."""

from __future__ import annotations

import gzip
import io
import re
import tarfile
from pathlib import Path
from typing import Any, Optional

import httpx

from zrc.config import ZRCPaths
from zrc.storage.blobs import sha256_bytes, update_sources_lock, utc_now_iso
from zrc.storage.db import ZRCIndexDB


SECTION_RE = re.compile(r"\\(?:sub)*section\*?\{([^}]+)\}")


def _extract_tex_from_bytes(raw: bytes) -> list[tuple[str, str]]:
    """Extract (filename, content) pairs from arXiv source archive (tar.gz, gzip, or plain .tex)."""
    tex_files: list[tuple[str, str]] = []
    try:
        with tarfile.open(fileobj=io.BytesIO(raw), mode="r:*") as tf:
            for member in tf.getmembers():
                if member.isfile() and member.name.lower().endswith(".tex"):
                    f = tf.extractfile(member)
                    if f is not None:
                        text = f.read().decode("utf-8", errors="replace")
                        tex_files.append((member.name, text))
        if tex_files:
            return tex_files
    except tarfile.TarError:
        pass

    try:
        decompressed = gzip.decompress(raw).decode("utf-8", errors="replace")
        if "\\documentclass" in decompressed or "\\begin{document}" in decompressed:
            return [("main.tex", decompressed)]
    except OSError:
        pass

    plain = raw.decode("utf-8", errors="replace")
    if "\\section" in plain or "\\begin{" in plain:
        return [("main.tex", plain)]
    return []


def _split_tex_sections(tex_files: list[tuple[str, str]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    chunks: list[dict[str, Any]] = []
    toc: list[dict[str, Any]] = []
    for fname, raw_tex in tex_files:
        # Strip LaTeX full-line comments while preserving escaped \%
        lines = [ln for ln in raw_tex.splitlines() if not ln.lstrip().startswith("%")]
        body = "\n".join(lines)
        matches = list(SECTION_RE.finditer(body))
        if not matches:
            if body.strip():
                chunks.append(
                    {
                        "location": f"{fname}:1",
                        "heading": fname,
                        "content": body.strip(),
                        "flags": ["ARXIV_RAW_LATEX"],
                    }
                )
            continue

        for idx, m in enumerate(matches):
            title = m.group(1).strip()
            start = m.start()
            end = matches[idx + 1].start() if idx + 1 < len(matches) else len(body)
            sec_text = body[start:end].strip()
            level = 2 if "\\subsection" in m.group(0) else 1
            loc = f"{fname}:sec-{idx + 1}"
            toc.append({"level": level, "title": title, "location": loc})
            chunks.append(
                {
                    "location": loc,
                    "heading": title,
                    "content": sec_text,
                    "flags": ["ARXIV_RAW_LATEX"],
                }
            )
    return chunks, toc


def ingest_arxiv(
    paths: ZRCPaths,
    db: ZRCIndexDB,
    arxiv_id: str,
    title: Optional[str] = None,
    local_source_file: Optional[Path] = None,
) -> dict[str, Any]:
    """Ingest an arXiv paper from raw LaTeX source (online or local .tar.gz/.tex)."""
    clean_id = arxiv_id.strip().replace("arXiv:", "").replace("/", "_")
    source_id = f"arxiv:{clean_id}"

    if local_source_file is not None:
        raw = local_source_file.read_bytes()
        origin = str(local_source_file.resolve())
    else:
        url = f"https://arxiv.org/e-print/{arxiv_id.strip()}"
        with httpx.Client(timeout=30.0, follow_redirects=True) as client:
            resp = client.get(url, headers={"User-Agent": "ZRC/1.0 (+research-harness)"})
            resp.raise_for_status()
            raw = resp.content
        origin = url

    digest = sha256_bytes(raw)
    blob_dir = paths.blobs / "arxiv"
    blob_dir.mkdir(parents=True, exist_ok=True)
    blob_path = blob_dir / f"{clean_id}_{digest[:12]}.src"
    if not blob_path.exists():
        blob_path.write_bytes(raw)

    tex_files = _extract_tex_from_bytes(raw)
    if not tex_files:
        raise ValueError(
            f"No LaTeX source found for {arxiv_id}. Fall back to `zrc ingest pdf` + `zrc zoom`."
        )

    chunks, toc = _split_tex_sections(tex_files)
    inferred_title = title or f"arXiv {arxiv_id}"
    for _, content in tex_files:
        m = re.search(r"\\title\{([^}]+)\}", content)
        if m and not title:
            inferred_title = re.sub(r"\s+", " ", m.group(1)).strip()
            break

    rel_blob = str(blob_path.relative_to(paths.root)).replace("\\", "/")
    n_chunks = db.upsert_source(
        source_id=source_id,
        kind="arxiv_latex",
        title=inferred_title,
        sha256=digest,
        blob_path=rel_blob,
        ingested_at=utc_now_iso(),
        chunks=chunks,
        toc=toc,
        metadata={"arxiv_id": arxiv_id, "tex_files": [f for f, _ in tex_files]},
    )
    update_sources_lock(
        paths,
        source_id=source_id,
        kind="arxiv_latex",
        title=inferred_title,
        sha256=digest,
        origin=origin,
        rel_blob=rel_blob,
    )
    return {
        "source_id": source_id,
        "kind": "arxiv_latex",
        "title": inferred_title,
        "chunks": n_chunks,
        "toc_nodes": len(toc),
        "sha256": digest,
    }
