"""CPU-only PDF ingestion via PyMuPDF/pymupdf4llm with TOC extraction and display-math zoom flags."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Optional

import pymupdf as fitz  # PyMuPDF

from zrc.config import ZRCPaths
from zrc.storage.blobs import sha256_file, store_blob, update_sources_lock, utc_now_iso
from zrc.storage.db import ZRCIndexDB
from zrc.storage.hygiene import ContentHygieneError, validate_pdf_file


MATH_HINT_RE = re.compile(
    r"(?:∫|∑|∏|√|∂|∇|∞|≈|≤|≥|∈|∀|∃|λ|ω|θ|φ|σ|μ|π|BRDF|BSDF|PDF|relMSE|Eq\.|Equation\s*\(?\d)",
    re.IGNORECASE,
)


def _slugify(text: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", text.strip().lower()).strip("-")
    return slug[:48] or "doc"


def ingest_pdf(
    paths: ZRCPaths,
    db: ZRCIndexDB,
    pdf_path: Path,
    title: Optional[str] = None,
    source_id: Optional[str] = None,
    origin_override: Optional[str] = None,
) -> dict[str, Any]:
    """
    Ingest a local PDF on CPU:
    - Validates %PDF- magic bytes, minimum size, and PyMuPDF parseability BEFORE storing any blob
    - Content-addresses PDF into .zrc/blobs/pdfs/
    - Extracts per-page markdown/text and native PDF TOC bookmarks
    - Flags pages containing likely display equations or figures with
      NEEDS_VISUAL_ZOOM_FOR_DISPLAY_MATH (because pymupdf4llm scores 0.29/10 on display math).
    """
    pdf_path = pdf_path.resolve()
    validate_pdf_file(pdf_path)

    # Pre-validate structure with PyMuPDF before copying anything into .zrc/blobs/pdfs/
    try:
        probe = fitz.open(str(pdf_path))
        try:
            if len(probe) < 1:
                raise ContentHygieneError(
                    f"PDF has 0 pages: {pdf_path.name}", code="EMPTY_PDF"
                )
        finally:
            probe.close()
    except ContentHygieneError:
        raise
    except Exception as exc:
        raise ContentHygieneError(
            f"Corrupt or unreadable PDF ({pdf_path.name}): {exc}",
            code="UNREADABLE_PDF",
        ) from exc

    digest, blob_path = store_blob(paths, pdf_path, subdir="pdfs")
    doc_title = title or pdf_path.stem
    sid = source_id or f"pdf:{_slugify(doc_title)}-{digest[:8]}"

    doc = fitz.open(str(blob_path))
    try:
        raw_toc = doc.get_toc() or []
        toc = [
            {"level": int(lvl), "title": str(t).strip(), "location": f"page:{int(pg)}"}
            for lvl, t, pg in raw_toc
        ]

        # Try pymupdf4llm per-page chunks if available, falling back cleanly to fitz text
        page_texts: list[str] = []
        try:
            import pymupdf4llm  # type: ignore

            md_pages = pymupdf4llm.to_markdown(str(blob_path), page_chunks=True)
            if isinstance(md_pages, list) and len(md_pages) == len(doc):
                page_texts = [str(item.get("text", "")) for item in md_pages]
        except Exception:
            page_texts = []

        if not page_texts:
            page_texts = [page.get_text("text") for page in doc]

        chunks: list[dict[str, Any]] = []
        flagged_pages = 0
        for idx, page in enumerate(doc):
            page_num = idx + 1
            text = (page_texts[idx] or "").strip()
            flags: list[str] = []
            has_images = len(page.get_images(full=False)) > 0
            has_drawings = len(page.get_drawings()) > 15
            has_math_hint = bool(MATH_HINT_RE.search(text))
            if has_math_hint or has_images or has_drawings:
                flags.append("NEEDS_VISUAL_ZOOM_FOR_DISPLAY_MATH")
                flagged_pages += 1

            heading = f"Page {page_num}"
            for node in toc:
                if node["location"] == f"page:{page_num}":
                    heading = node["title"]
                    break

            chunks.append(
                {
                    "location": f"page:{page_num}",
                    "heading": heading,
                    "content": text or f"[Visual-only page {page_num}; inspect via zrc zoom]",
                    "flags": flags,
                }
            )
        page_count = len(doc)
    finally:
        doc.close()

    rel_blob = str(blob_path.relative_to(paths.root)).replace("\\", "/")
    n_chunks = db.upsert_source(
        source_id=sid,
        kind="pdf",
        title=doc_title,
        sha256=digest,
        blob_path=rel_blob,
        ingested_at=utc_now_iso(),
        chunks=chunks,
        toc=toc,
        metadata={"page_count": page_count, "flagged_zoom_pages": flagged_pages},
    )
    update_sources_lock(
        paths,
        source_id=sid,
        kind="pdf",
        title=doc_title,
        sha256=digest,
        origin=origin_override or str(pdf_path),
        rel_blob=rel_blob,
    )
    return {
        "source_id": sid,
        "kind": "pdf",
        "title": doc_title,
        "pages": page_count,
        "chunks": n_chunks,
        "flagged_zoom_pages": flagged_pages,
        "sha256": digest,
    }
