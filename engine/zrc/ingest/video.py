"""Zero-VRAM lecture video ingestion: .srt/.vtt transcript indexing + lazy ffmpeg frame zoom."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Optional

from zrc.config import ZRCPaths
from zrc.storage.blobs import store_blob, update_sources_lock, utc_now_iso
from zrc.storage.db import ZRCIndexDB


TS_LINE_RE = re.compile(
    r"(?P<start>(?:\d{2}:)?\d{2}:\d{2}[.,]\d{3})\s*-->\s*(?P<end>(?:\d{2}:)?\d{2}:\d{2}[.,]\d{3})"
)


def _slugify(text: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", text.strip().lower()).strip("-")
    return slug[:48] or "video"


def _ts_to_seconds(ts: str) -> float:
    ts = ts.replace(",", ".").strip()
    parts = ts.split(":")
    if len(parts) == 2:
        h, m, s = 0, int(parts[0]), float(parts[1])
    else:
        h, m, s = int(parts[0]), int(parts[1]), float(parts[2])
    return h * 3600 + m * 60 + s


def _seconds_to_hhmmss(sec: float) -> str:
    total = max(0, int(round(sec)))
    h = total // 3600
    m = (total % 3600) // 60
    s = total % 60
    return f"{h:02d}:{m:02d}:{s:02d}"


def parse_subtitles(subtitle_text: str, window_seconds: float = 45.0) -> list[dict[str, Any]]:
    """Parse .srt or .vtt text and group cues into ~window_seconds searchable chunks."""
    cues: list[tuple[float, float, str]] = []
    lines = subtitle_text.splitlines()
    i = 0
    while i < len(lines):
        m = TS_LINE_RE.search(lines[i])
        if m:
            start_s = _ts_to_seconds(m.group("start"))
            end_s = _ts_to_seconds(m.group("end"))
            i += 1
            cue_lines: list[str] = []
            while i < len(lines) and lines[i].strip() != "":
                cleaned = re.sub(r"<[^>]+>", "", lines[i]).strip()
                if cleaned:
                    cue_lines.append(cleaned)
                i += 1
            if cue_lines:
                cues.append((start_s, end_s, " ".join(cue_lines)))
        else:
            i += 1

    if not cues:
        return []

    chunks: list[dict[str, Any]] = []
    win_start = cues[0][0]
    win_end = cues[0][1]
    buf: list[str] = []
    for start_s, end_s, txt in cues:
        if buf and (start_s - win_start) >= window_seconds:
            loc = f"ts:{_seconds_to_hhmmss(win_start)}-{_seconds_to_hhmmss(win_end)}"
            chunks.append(
                {
                    "location": loc,
                    "heading": f"Segment {_seconds_to_hhmmss(win_start)}",
                    "content": " ".join(buf),
                    "flags": ["VIDEO_TRANSCRIPT", "ZOOM_VIA_FFMPEG"],
                }
            )
            win_start = start_s
            buf = []
        win_end = end_s
        buf.append(txt)

    if buf:
        loc = f"ts:{_seconds_to_hhmmss(win_start)}-{_seconds_to_hhmmss(win_end)}"
        chunks.append(
            {
                "location": loc,
                "heading": f"Segment {_seconds_to_hhmmss(win_start)}",
                "content": " ".join(buf),
                "flags": ["VIDEO_TRANSCRIPT", "ZOOM_VIA_FFMPEG"],
            }
        )
    return chunks


def _try_cpu_whisper_transcribe(video_path: Path) -> Optional[list[dict[str, Any]]]:
    """Optional one-time CPU batch transcription via faster-whisper if installed."""
    try:
        from faster_whisper import WhisperModel  # type: ignore
    except ImportError:
        return None
    model = WhisperModel("base.en", device="cpu", compute_type="int8")
    segments, _ = model.transcribe(str(video_path))
    chunks: list[dict[str, Any]] = []
    for seg in segments:
        loc = f"ts:{_seconds_to_hhmmss(seg.start)}-{_seconds_to_hhmmss(seg.end)}"
        chunks.append(
            {
                "location": loc,
                "heading": f"Segment {_seconds_to_hhmmss(seg.start)}",
                "content": seg.text.strip(),
                "flags": ["VIDEO_TRANSCRIPT_CPU_WHISPER", "ZOOM_VIA_FFMPEG"],
            }
        )
    return chunks


def ingest_video(
    paths: ZRCPaths,
    db: ZRCIndexDB,
    video_path: Path,
    transcript_path: Optional[Path] = None,
    title: Optional[str] = None,
    source_id: Optional[str] = None,
) -> dict[str, Any]:
    """Ingest a lecture video into SQLite FTS5 using .srt/.vtt (or optional CPU faster-whisper)."""
    video_path = video_path.resolve()
    if not video_path.exists():
        raise FileNotFoundError(f"Video not found: {video_path}")

    digest, blob_path = store_blob(paths, video_path, subdir="videos")
    vid_title = title or video_path.stem
    sid = source_id or f"video:{_slugify(vid_title)}-{digest[:8]}"

    chunks: list[dict[str, Any]] = []
    if transcript_path is not None:
        tpath = transcript_path.resolve()
        if not tpath.exists():
            raise FileNotFoundError(f"Transcript not found: {tpath}")
        chunks = parse_subtitles(tpath.read_text(encoding="utf-8", errors="replace"))
    else:
        # Auto-detect sibling .srt / .vtt
        for ext in (".srt", ".vtt"):
            sib = video_path.with_suffix(ext)
            if sib.exists():
                chunks = parse_subtitles(sib.read_text(encoding="utf-8", errors="replace"))
                break
        if not chunks:
            whisper_chunks = _try_cpu_whisper_transcribe(blob_path)
            if whisper_chunks:
                chunks = whisper_chunks
            else:
                chunks = [
                    {
                        "location": "ts:00:00:00-00:00:01",
                        "heading": vid_title,
                        "content": (
                            f"Video ingested without transcript: {vid_title}. "
                            "Provide --transcript <.srt/.vtt> or install faster-whisper (CPU) "
                            "for full-text search; use `zrc zoom <source_id> 00:00:10` for frames."
                        ),
                        "flags": ["NO_TRANSCRIPT", "ZOOM_VIA_FFMPEG"],
                    }
                ]

    toc = [{"level": 1, "title": c["heading"], "location": c["location"]} for c in chunks]
    rel_blob = str(blob_path.relative_to(paths.root)).replace("\\", "/")
    n_chunks = db.upsert_source(
        source_id=sid,
        kind="video",
        title=vid_title,
        sha256=digest,
        blob_path=rel_blob,
        ingested_at=utc_now_iso(),
        chunks=chunks,
        toc=toc,
        metadata={"has_transcript": "NO_TRANSCRIPT" not in chunks[0].get("flags", [])},
    )
    update_sources_lock(
        paths,
        source_id=sid,
        kind="video",
        title=vid_title,
        sha256=digest,
        origin=str(video_path),
        rel_blob=rel_blob,
    )
    return {
        "source_id": sid,
        "kind": "video",
        "title": vid_title,
        "chunks": n_chunks,
        "sha256": digest,
    }
