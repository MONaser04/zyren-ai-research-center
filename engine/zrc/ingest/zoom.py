"""Model-agnostic lazy visual zoom (<25-150ms CPU WebP render, <=1024px, 500MB LRU cache)."""

from __future__ import annotations

import base64
import hashlib
import os
import re
import shutil
import subprocess
import uuid
from pathlib import Path
from typing import Any, Optional

import pymupdf as fitz
import httpx
from PIL import Image

from zrc.config import BudgetConfig, ZRCPaths
from zrc.storage.blobs import enforce_lru_cache, touch_cache_file
from zrc.storage.db import ZRCIndexDB


def _canonicalize_target(kind: str, target: str) -> tuple[str, int | str]:
    """
    Canonicalize zoom target BEFORE cache-key hashing so equivalent spellings
    (e.g., '5', 'page:5', 'PAGE:05', ' 5 ', 'p5') always map to ONE cache key.
    """
    raw = str(target).strip()
    if kind == "pdf":
        cleaned = re.sub(r"^(?:page\s*[:#-]?\s*|p\.?\s*[:#-]?\s*)", "", raw, flags=re.IGNORECASE).strip()
        if not cleaned.isdigit():
            raise ValueError(f"Invalid PDF page target: {target!r}")
        page_num = int(cleaned)
        if page_num < 1:
            raise ValueError(f"PDF page must be >= 1, got {page_num}")
        return f"page:{page_num}", page_num
    if kind == "pptx":
        cleaned = re.sub(
            r"^(?:slide\s*[:#-]?\s*|page\s*[:#-]?\s*|s\.?\s*[:#-]?\s*)", "", raw, flags=re.IGNORECASE
        ).strip()
        if not cleaned.isdigit():
            raise ValueError(f"Invalid PPTX slide target: {target!r}")
        slide_num = int(cleaned)
        if slide_num < 1:
            raise ValueError(f"PPTX slide must be >= 1, got {slide_num}")
        return f"slide:{slide_num}", slide_num
    if kind == "video":
        ts = re.sub(r"^ts\s*:\s*", "", raw, flags=re.IGNORECASE).split("-")[0].strip()
        if not ts:
            raise ValueError(f"Invalid video timestamp target: {target!r}")
        # Normalize HH:MM:SS / MM:SS / numeric seconds into canonical HH:MM:SS(.mmm) when numeric
        if re.fullmatch(r"\d+(?:\.\d+)?", ts):
            total_s = float(ts)
            hrs = int(total_s // 3600)
            mins = int((total_s % 3600) // 60)
            secs = total_s % 60
            ts_canon = f"{hrs:02d}:{mins:02d}:{secs:06.3f}" if (secs % 1) else f"{hrs:02d}:{mins:02d}:{int(secs):02d}"
        elif re.fullmatch(r"\d{1,2}:\d{2}(?::\d{2})?(?:\.\d+)?", ts):
            parts = ts.split(":")
            if len(parts) == 2:
                ts_canon = f"00:{int(parts[0]):02d}:{parts[1]}"
            else:
                ts_canon = f"{int(parts[0]):02d}:{int(parts[1]):02d}:{parts[2]}"
        else:
            ts_canon = ts
        return f"ts:{ts_canon}", ts_canon
    raise ValueError(f"Visual zoom is not applicable to source kind '{kind}'")


def _canonicalize_bbox(
    bbox: Optional[tuple[float, float, float, float]],
) -> tuple[Optional[tuple[float, float, float, float]], str]:
    """
    Canonicalize normalized crop bbox so None and full-page (0, 0, 1, 1) share
    one cache key, and float representation noise never creates duplicate renders.
    """
    if bbox is None:
        return None, "full"
    x1, y1, x2, y2 = (float(bbox[0]), float(bbox[1]), float(bbox[2]), float(bbox[3]))
    if not (0.0 <= x1 < x2 <= 1.0 and 0.0 <= y1 < y2 <= 1.0):
        raise ValueError(f"Invalid normalized bbox (expected 0<=x1<x2<=1, 0<=y1<y2<=1): {bbox!r}")
    if x1 <= 1e-6 and y1 <= 1e-6 and x2 >= 1.0 - 1e-6 and y2 >= 1.0 - 1e-6:
        return None, "full"
    norm = (round(x1, 4), round(y1, 4), round(x2, 4), round(y2, 4))
    return norm, f"{norm[0]:.4f},{norm[1]:.4f},{norm[2]:.4f},{norm[3]:.4f}"


def _resize_and_save_webp(img: Image.Image, dest: Path, max_dim: int, quality: int) -> Path:
    img = img.convert("RGB")
    w, h = img.size
    if max(w, h) > max_dim:
        scale = max_dim / float(max(w, h))
        img = img.resize((max(1, int(w * scale)), max(1, int(h * scale))), Image.Resampling.LANCZOS)
    dest.parent.mkdir(parents=True, exist_ok=True)
    # Atomic write prevents torn/corrupted WebP reads when parallel /boost workers zoom the same page
    tmp_dest = dest.with_name(f".{dest.stem}.{os.getpid()}.{uuid.uuid4().hex[:8]}.tmp.webp")
    try:
        img.save(str(tmp_dest), format="WEBP", quality=quality, method=4)
        os.replace(tmp_dest, dest)
    finally:
        tmp_dest.unlink(missing_ok=True)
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
    canon_target, parsed_val = _canonicalize_target(kind, target)
    norm_bbox, canon_bbox_key = _canonicalize_bbox(bbox)
    max_dim = budget.storage.zoom_max_dimension_px
    quality = budget.storage.zoom_webp_quality

    key_raw = f"{source_id}|{canon_target}|{canon_bbox_key}|{src['sha256']}|{max_dim}|{quality}"
    cache_key = hashlib.sha256(key_raw.encode("utf-8")).hexdigest()[:12]
    safe_src = re.sub(r"[^A-Za-z0-9_-]+", "_", source_id.split(":", 1)[-1]).strip("_")[:40] or "src"
    safe_tgt = re.sub(r"[^A-Za-z0-9_-]+", "", canon_target.replace(":", "-"))[:24]
    out_webp = paths.zoom_cache / f"{safe_src}__{safe_tgt}__{cache_key}.webp"

    if out_webp.exists():
        touch_cache_file(out_webp)
        cache_hit = True
    else:
        cache_hit = False
        if kind == "pdf":
            _render_pdf_page_webp(blob_path, int(parsed_val), out_webp, max_dim, quality, bbox=norm_bbox)
        elif kind == "pptx":
            comp_pdf = src.get("metadata", {}).get("companion_pdf")
            if not comp_pdf:
                raise RuntimeError(
                    "PPTX visual zoom requires LibreOffice (`soffice`) during ingest. "
                    "OMML math text is already indexed in SQLite; install LibreOffice for slide PNG zoom."
                )
            _render_pdf_page_webp(paths.root / comp_pdf, int(parsed_val), out_webp, max_dim, quality, bbox=norm_bbox)
        elif kind == "video":
            _render_video_frame_webp(blob_path, str(parsed_val), out_webp, max_dim, quality)
        else:
            raise ValueError(f"Visual zoom is not applicable to source kind '{kind}'")

        enforce_lru_cache(paths.zoom_cache, max_mb=budget.storage.zoom_lru_cache_mb)

    result: dict[str, Any] = {
        "source_id": source_id,
        "kind": kind,
        "target": target,
        "canonical_target": canon_target,
        "image_path": str(out_webp),
        "cache_hit": cache_hit,
        "size_bytes": out_webp.stat().st_size,
    }
    if extract_question:
        result["extracted_text"] = _extract_visual_stateless(out_webp, extract_question)
    return result
