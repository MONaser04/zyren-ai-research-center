"""
PowerPoint (.pptx) ingestion with raw-XML OMML math extraction (a14:m / m:oMath / mc:AlternateContent).

Mitigates docling#4603 & python-pptx#947 where python-pptx silently drops native PowerPoint equations.
Optionally renders a companion PDF via LibreOffice (`soffice --headless`) for visual zoom if installed.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any, Optional

from pptx import Presentation

from zrc.config import ZRCPaths
from zrc.storage.blobs import store_blob, update_sources_lock, utc_now_iso
from zrc.storage.db import ZRCIndexDB


OMML_NS = "http://schemas.openxmlformats.org/officeDocument/2006/math"
A14_NS = "http://schemas.microsoft.com/office/drawing/2010/main"
MC_NS = "http://schemas.openxmlformats.org/markup-compatibility/2006"


def _slugify(text: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", text.strip().lower()).strip("-")
    return slug[:48] or "deck"


def _extract_omml_equations_from_slide_xml(xml_bytes: bytes) -> tuple[list[str], bool]:
    """
    Parse raw slide XML to recover native PowerPoint OMML equations (m:oMath / a14:m)
    including those nested inside mc:AlternateContent blocks.
    """
    root = ET.fromstring(xml_bytes)
    equations: list[str] = []
    has_alt_content = False

    for elem in root.iter():
        tag = elem.tag
        if tag.endswith("}AlternateContent") or tag == "AlternateContent":
            has_alt_content = True
        if tag in (f"{{{OMML_NS}}}oMath", f"{{{OMML_NS}}}oMathPara") or tag.endswith("}oMath"):
            # Collect all math text runs (<m:t>) in document order
            tokens: list[str] = []
            for sub in elem.iter():
                if sub.tag == f"{{{OMML_NS}}}t" or sub.tag.endswith("}t"):
                    if sub.text:
                        tokens.append(sub.text)
            eq_str = "".join(tokens).strip()
            if eq_str and eq_str not in equations:
                equations.append(eq_str)
        elif tag == f"{{{A14_NS}}}m":
            tokens = [
                sub.text
                for sub in elem.iter()
                if (sub.tag == f"{{{OMML_NS}}}t" or sub.tag.endswith("}t")) and sub.text
            ]
            eq_str = "".join(tokens).strip()
            if eq_str and eq_str not in equations:
                equations.append(eq_str)

    return equations, has_alt_content


def _try_render_pptx_to_pdf(pptx_blob: Path, out_dir: Path) -> Optional[Path]:
    """If LibreOffice (`soffice`) is installed, render a companion PDF for `zrc zoom`."""
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if not soffice:
        return None
    out_dir.mkdir(parents=True, exist_ok=True)
    expected = out_dir / f"{pptx_blob.stem}.pdf"
    if expected.exists():
        return expected
    try:
        subprocess.run(
            [soffice, "--headless", "--convert-to", "pdf", "--outdir", str(out_dir), str(pptx_blob)],
            capture_output=True,
            timeout=90,
            check=True,
        )
        return expected if expected.exists() else None
    except Exception:
        return None


def ingest_pptx(
    paths: ZRCPaths,
    db: ZRCIndexDB,
    pptx_path: Path,
    title: Optional[str] = None,
    source_id: Optional[str] = None,
) -> dict[str, Any]:
    """Ingest a PowerPoint deck preserving slide text, speaker notes, and raw OMML math equations."""
    pptx_path = pptx_path.resolve()
    if not pptx_path.exists():
        raise FileNotFoundError(f"PPTX not found: {pptx_path}")

    digest, blob_path = store_blob(paths, pptx_path, subdir="pptx")
    deck_title = title or pptx_path.stem
    sid = source_id or f"pptx:{_slugify(deck_title)}-{digest[:8]}"

    prs = Presentation(str(blob_path))

    # Load raw slide XML directly from the zip container so OMML equations are never silently dropped
    raw_slides: dict[int, bytes] = {}
    with zipfile.ZipFile(blob_path, "r") as zf:
        for name in zf.namelist():
            m = re.fullmatch(r"ppt/slides/slide(\d+)\.xml", name)
            if m:
                raw_slides[int(m.group(1))] = zf.read(name)

    chunks: list[dict[str, Any]] = []
    toc: list[dict[str, Any]] = []
    total_equations = 0
    flagged_slides = 0

    for idx, slide in enumerate(prs.slides, start=1):
        text_parts: list[str] = []
        slide_heading = f"Slide {idx}"
        has_figure = False

        if slide.shapes.title and slide.shapes.title.text.strip():
            slide_heading = slide.shapes.title.text.strip()

        for shape in slide.shapes:
            if shape.has_text_frame:
                txt = shape.text_frame.text.strip()
                if txt:
                    text_parts.append(txt)
            if shape.has_table:
                rows = [
                    " | ".join(cell.text.strip().replace("\n", " ") for cell in row.cells)
                    for row in shape.table.rows
                ]
                if rows:
                    text_parts.append("[TABLE]\n" + "\n".join(rows))
            # Picture or chart shape
            if shape.shape_type in (13, 3):  # PICTURE=13, CHART=3
                has_figure = True

        notes_text = ""
        try:
            if slide.has_notes_slide and slide.notes_slide.notes_text_frame:
                notes_text = slide.notes_slide.notes_text_frame.text.strip()
        except Exception:
            notes_text = ""

        xml_bytes = raw_slides.get(idx, b"")
        equations, has_alt = (
            _extract_omml_equations_from_slide_xml(xml_bytes) if xml_bytes else ([], False)
        )
        total_equations += len(equations)

        flags: list[str] = []
        if equations or has_figure or has_alt:
            flags.append("HAS_MATH_OR_FIGURE")
            flagged_slides += 1
        if equations:
            flags.append("OMML_EXTRACTED")

        body_blocks = list(text_parts)
        if equations:
            body_blocks.append("[OMML_EQUATIONS]\n" + "\n".join(f"- {eq}" for eq in equations))
        if notes_text:
            body_blocks.append("[SPEAKER_NOTES]\n" + notes_text)

        loc = f"slide:{idx}"
        toc.append({"level": 1, "title": slide_heading, "location": loc})
        chunks.append(
            {
                "location": loc,
                "heading": slide_heading,
                "content": "\n\n".join(body_blocks) or f"[Visual slide {idx}]",
                "flags": flags,
            }
        )

    companion_pdf = _try_render_pptx_to_pdf(blob_path, paths.blobs / "pptx_pdf")
    rel_companion = (
        str(companion_pdf.relative_to(paths.root)).replace("\\", "/") if companion_pdf else None
    )

    rel_blob = str(blob_path.relative_to(paths.root)).replace("\\", "/")
    n_chunks = db.upsert_source(
        source_id=sid,
        kind="pptx",
        title=deck_title,
        sha256=digest,
        blob_path=rel_blob,
        ingested_at=utc_now_iso(),
        chunks=chunks,
        toc=toc,
        metadata={
            "slide_count": len(prs.slides),
            "omml_equations_extracted": total_equations,
            "flagged_math_or_figure_slides": flagged_slides,
            "companion_pdf": rel_companion,
        },
    )
    update_sources_lock(
        paths,
        source_id=sid,
        kind="pptx",
        title=deck_title,
        sha256=digest,
        origin=str(pptx_path),
        rel_blob=rel_blob,
    )
    return {
        "source_id": sid,
        "kind": "pptx",
        "title": deck_title,
        "slides": len(prs.slides),
        "chunks": n_chunks,
        "omml_equations_extracted": total_equations,
        "flagged_slides": flagged_slides,
        "companion_pdf": rel_companion,
        "sha256": digest,
    }
