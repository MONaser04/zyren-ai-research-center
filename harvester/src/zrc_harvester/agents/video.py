"""Agent 2 — Video & Talks Specialist (YouTube RSS -> Data API v3 playlistItems fallback + yt-dlp + Regex)."""

from __future__ import annotations

import asyncio
import os
import random
import re
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

import certifi
import httpx

from zrc_harvester.config import TopicConfig, get_secret
from zrc_harvester.state.dedup import extract_canonical_identity
from zrc_harvester.state.store import HarvesterStore


_YT_ATOM_NS = {
    "a": "http://www.w3.org/2005/Atom",
    "yt": "http://www.youtube.com/xml/schemas/2015",
    "media": "http://search.yahoo.com/mrss/",
}
_LINK_REGEX = re.compile(
    r"https?://(?:arxiv\.org/(?:abs|pdf)/\d{4}\.\d{4,5}(?:v\d+)?|github\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+|doi\.org/10\.\d{4,9}/[^\s\)\]>\"']+)",
    re.IGNORECASE,
)


def extract_hidden_links_regex(text: str) -> list[str]:
    """Deterministic zero-NIM-RPM extraction of arXiv, DOI, and GitHub links from video text."""
    return sorted({m.group(0).rstrip(".,;:") for m in _LINK_REGEX.finditer(text or "")})


def detect_js_runtime() -> tuple[str | None, list[str]]:
    """
    Detect yt-dlp-ejs JS runtime:
    - Deno >= 2.3.0 is enabled by default in yt-dlp.
    - Node >= 22 is NOT enabled by default and MUST be passed explicitly via `--js-runtimes node`.
    """
    if shutil.which("deno"):
        return "deno", []
    if shutil.which("node"):
        return "node", ["--js-runtimes", "node"]
    return None, []


def _parse_vtt_to_timestamped_md(vtt_text: str) -> str:
    lines = vtt_text.splitlines()
    blocks: list[str] = []
    cur_ts = ""
    buf: list[str] = []
    seen_line = ""
    ts_re = re.compile(r"^(\d{2}:\d{2}:\d{2})\.\d+\s*-->")

    for raw in lines:
        line = raw.strip()
        if not line or line.startswith(("WEBVTT", "Kind:", "Language:", "NOTE")):
            continue
        m = ts_re.match(line)
        if m:
            if cur_ts and buf:
                blocks.append(f"[{cur_ts}] " + " ".join(buf))
                buf = []
            cur_ts = m.group(1)
            continue
        # Strip inline VTT tags (<00:00:01.000><c>...</c>)
        clean = re.sub(r"<[^>]+>", "", line).strip()
        if clean and clean != seen_line:
            buf.append(clean)
            seen_line = clean

    if cur_ts and buf:
        blocks.append(f"[{cur_ts}] " + " ".join(buf))
    return "\n".join(blocks)


class VideoAgent:
    """Resilient YouTube channel discovery + Top-K jittered caption capture + zero-RPM link extraction."""

    def __init__(self, store: HarvesterStore, topic: TopicConfig) -> None:
        self.store = store
        self.topic = topic

    async def discover(self, max_per_channel: int = 8) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        if not self.topic.seed_youtube_channels:
            return items

        async with httpx.AsyncClient(timeout=25.0, headers={"User-Agent": "ZRC-Harvester/1.0"}) as client:
            for ch in self.topic.seed_youtube_channels:
                ch_items = await self._fetch_channel_rss_with_fallback(client, ch.channel_id, ch.name, max_per_channel)
                items.extend(ch_items)
        return items

    async def _fetch_channel_rss_with_fallback(
        self,
        client: httpx.AsyncClient,
        channel_id: str,
        channel_name: str,
        limit: int,
    ) -> list[dict[str, Any]]:
        rss_url = f"https://www.youtube.com/feeds/videos.xml?channel_id={channel_id}"
        try:
            resp = await client.get(rss_url)
            if resp.status_code == 200:
                self.store.record_source_activity("youtube_rss", calls_delta=1, status="ok")
                return self._parse_rss_xml(resp.text, channel_name, limit)
            # Treat 404/5xx as transient 2026 YouTube RSS outage -> fall back to playlistItems.list (1 quota unit)
            self.store.log_event(
                "WARNING",
                "source_fallback",
                "youtube_rss",
                f"YouTube RSS returned HTTP {resp.status_code} for {channel_name}; falling back to Data API v3 playlistItems.list",
                {"channel_id": channel_id, "status_code": resp.status_code},
            )
            self.store.record_source_activity(
                "youtube_rss", calls_delta=1, status="fallback", error=f"HTTP {resp.status_code}"
            )
            return await self._fetch_playlist_items_api(client, channel_id, channel_name, limit)
        except Exception as exc:
            self.store.record_source_activity("youtube_rss", calls_delta=1, status="error", error=str(exc))
            return await self._fetch_playlist_items_api(client, channel_id, channel_name, limit)

    def _parse_rss_xml(self, xml_text: str, channel_name: str, limit: int) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        root = ET.fromstring(xml_text)
        for entry in root.findall("a:entry", _YT_ATOM_NS)[:limit]:
            vid = (entry.findtext("yt:videoId", "", _YT_ATOM_NS) or "").strip()
            title = (entry.findtext("a:title", "", _YT_ATOM_NS) or "").strip()
            published = (entry.findtext("a:published", "", _YT_ATOM_NS) or "")[:10]
            group = entry.find("media:group", _YT_ATOM_NS)
            desc = (group.findtext("media:description", "", _YT_ATOM_NS) if group is not None else "") or ""
            views = 0.0
            if group is not None:
                comm = group.find("media:community", _YT_ATOM_NS)
                if comm is not None:
                    stats = comm.find("media:statistics", _YT_ATOM_NS)
                    if stats is not None and stats.attrib.get("views", "").isdigit():
                        views = float(stats.attrib["views"])
            if not vid or not title:
                continue
            url = f"https://www.youtube.com/watch?v={vid}"
            canon_id, _, _ = extract_canonical_identity(url, youtube_id=vid)
            out.append(
                {
                    "item_id": canon_id,
                    "canonical_id": canon_id,
                    "arxiv_base_id": None,
                    "arxiv_version": None,
                    "kind": "video_transcript",
                    "modality": "video",
                    "source": "youtube_rss",
                    "title": title,
                    "abstract": desc[:2000],
                    "channel": channel_name,
                    "video_id": vid,
                    "canonical_url": url,
                    "published_date": published,
                    "raw_impact": views,
                    "extracted_links": extract_hidden_links_regex(f"{title}\n{desc}"),
                }
            )
        return out

    async def _fetch_playlist_items_api(
        self,
        client: httpx.AsyncClient,
        channel_id: str,
        channel_name: str,
        limit: int,
    ) -> list[dict[str, Any]]:
        api_key = get_secret("YOUTUBE_API_KEY")
        if not api_key or not channel_id.startswith("UC"):
            return []
        uploads_playlist = "UU" + channel_id[2:]
        try:
            resp = await client.get(
                "https://www.googleapis.com/youtube/v3/playlistItems",
                params={
                    "part": "snippet",
                    "playlistId": uploads_playlist,
                    "maxResults": min(50, limit),
                    "key": api_key,
                },
            )
            resp.raise_for_status()
            self.store.record_source_activity("youtube_data_api", calls_delta=1, status="ok")
            out: list[dict[str, Any]] = []
            for row in resp.json().get("items", []):
                sn = row.get("snippet") or {}
                vid = (sn.get("resourceId") or {}).get("videoId")
                title = (sn.get("title") or "").strip()
                desc = (sn.get("description") or "").strip()
                published = (sn.get("publishedAt") or "")[:10]
                if not vid or not title:
                    continue
                url = f"https://www.youtube.com/watch?v={vid}"
                canon_id, _, _ = extract_canonical_identity(url, youtube_id=vid)
                out.append(
                    {
                        "item_id": canon_id,
                        "canonical_id": canon_id,
                        "arxiv_base_id": None,
                        "arxiv_version": None,
                        "kind": "video_transcript",
                        "modality": "video",
                        "source": "youtube_data_api",
                        "title": title,
                        "abstract": desc[:2000],
                        "channel": channel_name,
                        "video_id": vid,
                        "canonical_url": url,
                        "published_date": published,
                        "raw_impact": 0.0,
                        "extracted_links": extract_hidden_links_regex(f"{title}\n{desc}"),
                    }
                )
            return out
        except Exception as exc:
            self.store.record_source_activity("youtube_data_api", calls_delta=1, status="error", error=str(exc))
            return []

    async def capture_caption_markdown(
        self, candidate: dict[str, Any], *, fetch_captions: bool = True, jitter: bool = True
    ) -> str:
        """
        Render structured video Markdown.
        When fetch_captions=False (e.g., skip_captions=True or hourly/daily cap hit), NEVER runs yt-dlp!
        """
        vid = candidate.get("video_id") or ""
        url = candidate["canonical_url"]
        transcript_md = ""
        runtime, extra_flags = detect_js_runtime()

        if fetch_captions and vid and runtime:
            if jitter:
                await asyncio.sleep(random.uniform(8.0, 14.0))
            with tempfile.TemporaryDirectory(prefix="zrc_yt_") as tmpdir:
                out_tpl = str(Path(tmpdir) / "%(id)s.%(ext)s")
                cmd = [
                    "yt-dlp",
                    "--skip-download",
                    "--write-sub",
                    "--write-auto-sub",
                    "--sub-langs",
                    self.topic.limits.yt_sub_langs,
                    "--sleep-subtitles",
                    str(self.topic.limits.yt_sleep_subtitles_s),
                    "--sub-format",
                    "vtt",
                    "--no-warnings",
                    "--quiet",
                    *extra_flags,
                    "-o",
                    out_tpl,
                    url,
                ]
                try:
                    env = dict(os.environ)
                    env["SSL_CERT_FILE"] = certifi.where()
                    proc = await asyncio.to_thread(
                        subprocess.run,
                        cmd,
                        capture_output=True,
                        text=True,
                        timeout=60,
                        check=False,
                        env=env,
                    )
                    if proc.returncode == 0:
                        vtt_files = list(Path(tmpdir).glob("*.vtt"))
                        if vtt_files:
                            raw_vtt = vtt_files[0].read_text(encoding="utf-8", errors="replace")
                            transcript_md = _parse_vtt_to_timestamped_md(raw_vtt)
                except Exception as exc:
                    self.store.log_event(
                        "WARNING", "caption_error", "yt-dlp", f"Caption capture failed for {vid}: {exc}"
                    )

        links = extract_hidden_links_regex(f"{candidate.get('abstract', '')}\n{transcript_md}")
        candidate["extracted_links"] = sorted(set(candidate.get("extracted_links", [])) | set(links))
        links_md = "\n".join(f"- {u}" for u in candidate["extracted_links"]) or "- None detected"
        return (
            f"---\n"
            f"item_id: \"{candidate['item_id']}\"\n"
            f"kind: \"video_transcript\"\n"
            f"title: \"{candidate['title'].replace('\"', '')}\"\n"
            f"channel: \"{candidate.get('channel', 'Unknown')}\"\n"
            f"published_date: \"{candidate.get('published_date', '')}\"\n"
            f"canonical_url: \"{url}\"\n"
            f"---\n\n"
            f"# {candidate['title']}\n\n"
            f"## Extracted Research Links (Zero-RPM Regex)\n{links_md}\n\n"
            f"## Description\n{candidate.get('abstract', '').strip()}\n\n"
            f"## Timestamped Transcript\n{transcript_md or '[Transcript unavailable; description & links preserved.]'}\n"
        )
