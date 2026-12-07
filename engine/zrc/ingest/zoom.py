"""Model-agnostic lazy visual zoom (<25-150ms CPU WebP render, <=1024px, 500MB LRU cache)."""

from __future__ import annotations

import base64
import hashlib
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any, Optional

import pymupdf as fitz
import httpx
from PIL import Image

from zrc.config import BudgetConfig, ZRCPaths
from zrc.storage.blobs import enforce_lru_cache, touch_cache_file
from zrc.storage.db import ZRCIndexDB


def _resize_and_save_webp(img: Image.Image, dest: Path, max_dim: int, quality: int) -> Path:
    img = img.convert("RGB")
    w, h = img.size
    if max(w, h) > max_dim:
        scale = max_dim / float(max(w, h))
        img = img.resize((max(1, int(w * scale)), max(1, int(h * scale))), Image.Resampling.LANCZOS)
    dest.parent.mkdir(parents=True, exist_ok=True)
    img.save(str(dest), format="WEBP", quality=quality, method=4)
    return dest


def _render_pdf_page_webp(
    pdf_path: Path,
    page_num: int,
    dest: Path,
    max_dim: int,
    quality: int,
    bbox: Optional[tuple[float, float, float, float]] = None,
) -> Path:
    doc = fitz.open(str(pdf_path))
    try:
        if page_num < 1 or page_num > len(doc):
            raise ValueError(f"Page {page_num} out of range (1..{len(doc)})")
        page = doc[page_num - 1]
        clip = None
        if bbox is not None:
            x1, y1, x2, y2 = bbox
            rect = page.rect
            clip = fitz.Rect(
                rect.x0 + rect.width * x1,
                rect.y0 + rect.height * y1,
                rect.x0 + rect.width * x2,
                rect.y0 + rect.height * y2,
            )
        pix = page.get_pixmap(dpi=180, clip=clip, alpha=False)
        img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
        return _resize_and_save_webp(img, dest, max_dim=max_dim, quality=quality)
    finally:
        doc.close()


def _render_video_frame_webp(
    video_path: Path,
    timestamp: str,
    dest: Path,
    max_dim: int,
    quality: int,
) -> Path:
    ffmpeg_bin = shutil.which("ffmpeg")
    if not ffmpeg_bin:
        raise RuntimeError("ffmpeg not found on PATH; required for lazy video frame extraction.")
    tmp_png = dest.with_suffix(".tmp.png")
    dest.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [
            ffmpeg_bin,
            "-y",
            "-ss",
            timestamp,
            "-i",
            str(video_path),
            "-frames:v",
            "1",
            "-q:v",
            "2",
            str(tmp_png),
        ],
        capture_output=True,
        check=True,
        timeout=30,
    )
    try:
        with Image.open(tmp_png) as img:
            return _resize_and_save_webp(img, dest, max_dim=max_dim, quality=quality)
    finally:
        tmp_png.unlink(missing_ok=True)


def _extract_visual_stateless(image_path: Path, question: str) -> str:
    """
    Optional stateless VLM query returning concise structured text/LaTeX (~200 tokens)
    so raw vision images never pollute the main conversation context.
    Supports any OpenAI-compatible vision endpoint via ZRC_VLM_API_URL + ZRC_VLM_API_KEY.
    """
    api_url = os.environ.get("ZRC_VLM_API_URL")
    api_key = os.environ.get("ZRC_VLM_API_KEY")
    model = os.environ.get("ZRC_VLM_MODEL", "gpt-4o-mini")
    if not api_url or not api_key:
        return (
            "[VISUAL_EXTRACT_UNCONFIGURED] Set ZRC_VLM_API_URL and ZRC_VLM_API_KEY for "
            f"stateless extraction, or inspect the rendered WebP directly via host vision: {image_path}"
        )
    b64 = base64.b64encode(image_path.read_bytes()).decode("ascii")
    payload = {
        "model": model,
        "messages": [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": f"Extract exact LaTeX/data concisely: {question}"},
                    {"type": "image_url", "image_url": {"url": f"data:image/webp;base64,{b64}"}},
                ],
            }
        ],
        "max_tokens": 400,
    }
    with httpx.Client(timeout=45.0) as client:
        resp = client.post(
            api_url,
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            json=payload,
        )
        resp.raise_for_status()
        data = resp.json()
    return data["choices"][0]["message"]["content"].strip()


def zoom_source(
    paths: ZRCPaths,
    db: ZRCIndexDB,
    budget: BudgetConfig,
    source_id: str,
    target: str,
    bbox: Optional[tuple[float, float, float, float]] = None,
    extract_question: Optional[str] = None,
) -> dict[str, Any]:
    """
    Lazily render a PDF page, PPTX companion slide, or video timestamp to compact WebP.
    Maintains a strict LRU cache cap (default 500 MB).
    """
    src = db.get_source(source_id)
    if not src:
        raise FileNotFoundError(f"Source not found in index: {source_id}")

    kind = src["kind"]
    blob_path = (paths.root / src["blob_path"]).resolve()
    key_raw = f"{source_id}|{target}|{bbox}|{src['sha256']}"
    cache_key = hashlib.sha256(key_raw.encode("utf-8")).hexdigest()[:20]
    out_webp = paths.zoom_cache / f"{cache_key}.webp"

    if out_webp.exists():
        touch_cache_file(out_webp)
        cache_hit = True
    else:
        cache_hit = False
        max_dim = budget.storage.zoom_max_dimension_px
        quality = budget.storage.zoom_webp_quality
        if kind == "pdf":
            page_num = int(str(target).replace("page:", ""))
            _render_pdf_page_webp(blob_path, page_num, out_webp, max_dim, quality, bbox=bbox)
        elif kind == "pptx":
            comp_pdf = src.get("metadata", {}).get("companion_pdf")
            if not comp_pdf:
                raise RuntimeError(
                    "PPTX visual zoom requires LibreOffice (`soffice`) during ingest. "
                    "OMML math text is already indexed in SQLite; install LibreOffice for slide PNG zoom."
                )
            slide_num = int(str(target).replace("slide:", ""))
            _render_pdf_page_webp(paths.root / comp_pdf, slide_num, out_webp, max_dim, quality, bbox=bbox)
        elif kind == "video":
            ts = str(target).replace("ts:", "").split("-")[0]
            _render_video_frame_webp(blob_path, ts, out_webp, max_dim, quality)
        else:
            raise ValueError(f"Visual zoom is not applicable to source kind '{kind}'")

        enforce_lru_cache(paths.zoom_cache, max_mb=budget.storage.zoom_lru_cache_mb)

    result: dict[str, Any] = {
        "source_id": source_id,
        "kind": kind,
        "target": target,
        "image_path": str(out_webp),
        "cache_hit": cache_hit,
        "size_bytes": out_webp.stat().st_size,
    }
    if extract_question:
        result["extracted_text"] = _extract_visual_stateless(out_webp, extract_question)
    return result
