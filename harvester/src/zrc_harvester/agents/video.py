"""Agent 2 — Universal Video & Talks Specialist (YouTube Search + oEmbed Cross-Modal + media.ccc.de + PeerTube + RSS)."""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.parse
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

import certifi
import httpx

from zrc_harvester.config import TopicConfig, get_secret
from zrc_harvester.gateway.pacer import (
    DomainPacerRegistry,
    clear_yt_caption_strikes,
    clear_yt_cooldown_strikes,
    is_yt_ban_stderr,
    is_yt_caption_cooldown_active,
    is_yt_search_cooldown_active,
    is_yt_subtitle_only_429,
    trip_yt_caption_cooldown,
    trip_yt_search_cooldown,
)
from zrc_harvester.gateway.security import canonicalize_url
from zrc_harvester.state.dedup import extract_canonical_identity
from zrc_harvester.state.store import HarvesterStore


_USER_AGENT = "ZRC-Harvester/1.3 (+https://github.com/MONaser04/zyren-ai-research-center)"
_YT_ATOM_NS = {
    "a": "http://www.w3.org/2005/Atom",
    "yt": "http://www.youtube.com/xml/schemas/2015",
    "media": "http://search.yahoo.com/mrss/",
}
_LINK_REGEX = re.compile(
    r"https?://(?:arxiv\.org/(?:abs|pdf)/\d{4}\.\d{4,5}(?:v\d+)?|github\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+|doi\.org/10\.\d{4,9}/[^\s\)\]>\"']+)",
    re.IGNORECASE,
)
_YT_VIDEO_URL_RE = re.compile(
    r"https?://(?:www\.)?(?:youtube\.com/(?:watch\?(?:[^\s\)\]>\"']*?&)?v=|live/|embed/)|youtu\.be/)([A-Za-z0-9_-]{11})",
    re.IGNORECASE,
)


def _qkey(text: str) -> str:
    return hashlib.sha256(text.strip().lower().encode("utf-8")).hexdigest()[:16]


def extract_hidden_links_regex(text: str) -> list[str]:
    """Deterministic zero-NIM-RPM extraction of arXiv, DOI, and GitHub links from video text."""
    return sorted({m.group(0).rstrip(".,;:") for m in _LINK_REGEX.finditer(text or "")})


def extract_youtube_video_ids(urls: list[str]) -> list[tuple[str, str]]:
    """Extract unique (video_id, canonical_watch_url) pairs while rejecting Shorts, channels, and playlists."""
    seen: set[str] = set()
    out: list[tuple[str, str]] = []
    for raw in urls or []:
        low = raw.lower()
        if any(bad in low for bad in ("/shorts/", "/playlist?", "/@", "/channel/", "/c/")):
            continue
        m = _YT_VIDEO_URL_RE.search(raw)
        if m:
            vid = m.group(1)
            if vid not in seen:
                seen.add(vid)
                out.append((vid, f"https://www.youtube.com/watch?v={vid}"))
    return out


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


def _yt_dlp_base_cmd_and_env() -> tuple[list[str], dict[str, str]]:
    """
    Build yt-dlp invocation with full TLS verification:
    - When host sets SSL_CERT_FILE (e.g. corporate/system CA bundle), pass `--compat-options no-certifi`
      so yt-dlp loads the system CA store with full CERT_REQUIRED verification.
    - Otherwise bind certifi CA bundle cleanly.
    """
    _, js_flags = detect_js_runtime()
    env = dict(os.environ)
    cmd = [sys.executable, "-m", "yt_dlp"]
    sys_ca = env.get("SSL_CERT_FILE")
    if sys_ca and os.path.isfile(sys_ca):
        cmd.extend(["--compat-options", "no-certifi"])
    else:
        env["SSL_CERT_FILE"] = certifi.where()
        env["REQUESTS_CA_BUNDLE"] = certifi.where()
    cmd.extend(js_flags)
    return cmd, env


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
        clean = re.sub(r"<[^>]+>", "", line).strip()
        if clean and clean != seen_line:
            buf.append(clean)
            seen_line = clean

    if cur_ts and buf:
        blocks.append(f"[{cur_ts}] " + " ".join(buf))
    return "\n".join(blocks)


class VideoAgent:
    """Universal topic-driven video harvester: YouTube Search, oEmbed cross-modal talks, media.ccc.de, PeerTube & RSS."""

    def __init__(
        self,
        store: HarvesterStore,
        topic: TopicConfig,
        pacer: DomainPacerRegistry | None = None,
    ) -> None:
        self.store = store
        self.topic = topic
        self.pacer = pacer or DomainPacerRegistry()

    # --- Layer 1: Topic-Driven YouTube Search (Ban-Safe Flat-Playlist + Optional Data API v3) ---

    async def poll_youtube_search_forward(
        self, client: httpx.AsyncClient, query: str, limit: int = 10
    ) -> list[dict[str, Any]]:
        """Forward Watch: newest technical videos for ANY user topic (cadence-gated, daily-capped)."""
        qk = _qkey(query)
        cur = self.store.get_or_create_cursor(self.topic.slug, "youtube_search", qk, query, "forward", "none")
        now = time.time()
        if now < float(cur["cooldown_until"]) or is_yt_search_cooldown_active(self.store):
            return []
        if self.store.get_source_calls_today("youtube_search") >= self.topic.limits.max_yt_search_calls_per_day:
            return []

        items = await self._search_youtube_api_or_ytdlp(client, query, limit=limit, sort_by_date=True, direction="forward")
        newest = max((i["published_date"] for i in items if i.get("published_date")), default=None)
        self.store.update_cursor(
            self.topic.slug,
            "youtube_search",
            qk,
            "forward",
            head_watermark_ts=newest,
            items_delta=len(items),
            empty_page=(len(items) == 0),
        )
        return items

    async def drill_youtube_search_backward(
        self, client: httpx.AsyncClient, query: str, limit: int = 50
    ) -> list[dict[str, Any]]:
        """
        Universal Multi-Pass YouTube Discovery across the ENTIRE platform (zero channel hardcoding):
        - Pass 0: `ytsearch50:<query>` (top platform-wide relevance — captures flagship industry & research talks)
        - Pass 1: `ytsearch40:<query> lecture OR course OR talk` (academic lectures & university courses)
        - Pass 2: `ytsearch40:<query> tutorial OR conference OR deep dive` (developer talks & conference sessions)
        Advances one pass per drill cycle until all 3 passes complete.
        """
        qk = _qkey(query)
        init_state = {"pass_idx": 0}
        cur = self.store.get_or_create_cursor(
            self.topic.slug, "youtube_search", qk, query, "backward", "multi_pass", init_state
        )
        now = time.time()
        if cur["status"] != "ACTIVE" or now < float(cur["cooldown_until"]) or is_yt_search_cooldown_active(self.store):
            return []
        if self.store.get_source_calls_today("youtube_search") >= self.topic.limits.max_yt_search_calls_per_day:
            return []

        state = dict(cur["cursor"] or init_state)
        pass_idx = int(state.get("pass_idx", 0))
        passes = [
            (query, max(45, limit)),
            (f"{query} lecture OR talk", 35),
            (f"{query} conference OR tutorial", 35),
        ]
        if pass_idx >= len(passes):
            self.store.update_cursor(self.topic.slug, "youtube_search", qk, "backward", status="EXHAUSTED")
            return []

        pass_q, pass_limit = passes[pass_idx]
        items = await self._search_youtube_api_or_ytdlp(
            client, pass_q, limit=pass_limit, sort_by_date=False, direction="backward"
        )
        if is_yt_search_cooldown_active(self.store):
            self.store.update_cursor(
                self.topic.slug, "youtube_search", qk, "backward", cooldown_until=now + 7200.0
            )
            return []
        next_pass = pass_idx + 1
        new_status = "EXHAUSTED" if next_pass >= len(passes) else "ACTIVE"
        self.store.update_cursor(
            self.topic.slug,
            "youtube_search",
            qk,
            "backward",
            cursor={"pass_idx": next_pass, "completed": new_status == "EXHAUSTED"},
            items_delta=len(items),
            empty_page=(len(items) == 0),
            status=new_status,
        )
        return items

    async def _search_youtube_api_or_ytdlp(
        self,
        client: httpx.AsyncClient,
        query: str,
        *,
        limit: int,
        sort_by_date: bool,
        direction: str,
    ) -> list[dict[str, Any]]:
        api_key = get_secret("YOUTUBE_API_KEY")
        if api_key and self.store.get_source_calls_today("youtube_data_api_search") < 10:
            api_items = await self._search_youtube_data_api(
                client, api_key, query, limit=limit, sort_by_date=sort_by_date, direction=direction
            )
            if api_items:
                return api_items
        return await self._search_youtube_ytdlp_flat(query, limit=limit, sort_by_date=sort_by_date, direction=direction)

    async def _search_youtube_data_api(
        self,
        client: httpx.AsyncClient,
        api_key: str,
        query: str,
        *,
        limit: int,
        sort_by_date: bool,
        direction: str,
    ) -> list[dict[str, Any]]:
        try:
            resp = await client.get(
                "https://www.googleapis.com/youtube/v3/search",
                params={
                    "part": "snippet",
                    "type": "video",
                    "q": query,
                    "order": "date" if sort_by_date else "relevance",
                    "maxResults": min(50, limit),
                    "key": api_key,
                },
            )
            if resp.status_code in (403, 429):
                self.store.record_source_activity("youtube_data_api_search", calls_delta=1, status="rate_limited", error=f"HTTP {resp.status_code}")
                return []
            resp.raise_for_status()
            self.store.record_source_activity("youtube_data_api_search", calls_delta=1, status="ok")
            self.store.record_source_activity("youtube_search", calls_delta=1, status="ok")
            out: list[dict[str, Any]] = []
            for row in resp.json().get("items", []):
                vid = (row.get("id") or {}).get("videoId")
                sn = row.get("snippet") or {}
                title = (sn.get("title") or "").strip()
                desc = (sn.get("description") or "").strip()
                ch = (sn.get("channelTitle") or "YouTube").strip()
                pub = (sn.get("publishedAt") or "")[:10]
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
                        "source": "youtube_search",
                        "direction": direction,
                        "title": title,
                        "abstract": f"YouTube Video | Channel: {ch}\n{desc[:1500]}",
                        "channel": ch,
                        "video_id": vid,
                        "canonical_url": url,
                        "published_date": pub or None,
                        "raw_impact": 50.0,
                        "extracted_links": extract_hidden_links_regex(f"{title}\n{desc}"),
                    }
                )
            return out
        except Exception as exc:
            self.store.record_source_activity("youtube_data_api_search", calls_delta=1, status="error", error=str(exc))
            return []

    async def _search_youtube_ytdlp_flat(
        self, query: str, *, limit: int, sort_by_date: bool, direction: str
    ) -> list[dict[str, Any]]:
        """Zero-key, flat-playlist YouTube search with strict duration noise filter & shared anti-ban breaker."""
        await self.pacer.wait("youtube_search")
        base_cmd, env = _yt_dlp_base_cmd_and_env()
        if sort_by_date:
            encoded = urllib.parse.quote_plus(query)
            target = f"https://www.youtube.com/results?search_query={encoded}&sp=CAI%3D"
            extra = ["--playlist-end", str(limit)]
        else:
            target = f"ytsearch{limit}:{query}"
            extra = []

        cmd = [
            *base_cmd,
            "--flat-playlist",
            "--dump-single-json",
            "--skip-download",
            "--no-warnings",
            "--quiet",
            "--ignore-errors",
            "--sleep-requests",
            "2",
            *extra,
            target,
        ]
        try:
            proc = await asyncio.to_thread(
                subprocess.run,
                cmd,
                capture_output=True,
                text=True,
                timeout=45,
                check=False,
                env=env,
            )
            if is_yt_ban_stderr(proc.stderr):
                trip_yt_search_cooldown(self.store, proc.stderr.strip())
                self.store.record_source_activity("youtube_search", calls_delta=1, status="rate_limited", error=proc.stderr.strip()[:200])
                return []
            if proc.returncode != 0 or not proc.stdout.strip():
                err = (proc.stderr or f"exit={proc.returncode}").strip()[:200]
                self.store.record_source_activity("youtube_search", calls_delta=1, status="error", error=err)
                return []

            clear_yt_cooldown_strikes(self.store)
            self.store.record_source_activity("youtube_search", calls_delta=1, status="ok")
            data = json.loads(proc.stdout)
            entries = data.get("entries") or []
            out: list[dict[str, Any]] = []
            for e in entries:
                if not isinstance(e, dict):
                    continue
                vid = (e.get("id") or "").strip()
                title = (e.get("title") or "").strip()
                if not vid or len(vid) != 11 or not title:
                    continue
                if e.get("live_status") in ("is_live", "is_upcoming"):
                    continue
                dur = e.get("duration")
                if isinstance(dur, (int, float)) and (dur < 180 or dur > 10800):
                    # Filter Shorts/clips (<3m) and raw multi-hour livestreams (>3h)
                    continue
                if re.search(
                    r"\b(?:gameplay|playthrough|walkthrough|let'?s play|fps test|ultra settings|"
                    r"can rtx\s*\d+|benchmark.*fps|mod showcase|official trailer|game trailer)\b",
                    title,
                    re.IGNORECASE,
                ):
                    continue
                ch = (e.get("channel") or e.get("uploader") or "YouTube").strip()
                views = float(e.get("view_count") or 0.0)
                dur_min = round(float(dur) / 60.0, 1) if isinstance(dur, (int, float)) and dur > 0 else None
                desc_snip = (e.get("description") or "").strip()[:800]
                up_raw = str(e.get("upload_date") or "")
                pub_date = f"{up_raw[:4]}-{up_raw[4:6]}-{up_raw[6:8]}" if len(up_raw) == 8 and up_raw.isdigit() else None
                meta_line = f"YouTube Technical Video | Channel: {ch}"
                if dur_min is not None:
                    meta_line += f" | Duration: {dur_min} min"
                if views > 0:
                    meta_line += f" | Views: {int(views):,}"
                abstract = f"{meta_line}\n{desc_snip}".strip()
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
                        "source": "youtube_search",
                        "direction": direction,
                        "title": title,
                        "abstract": abstract,
                        "channel": ch,
                        "video_id": vid,
                        "canonical_url": url,
                        "published_date": pub_date,
                        "raw_impact": views,
                        "extracted_links": extract_hidden_links_regex(f"{title}\n{desc_snip}"),
                    }
                )
            return out
        except Exception as exc:
            self.store.record_source_activity("youtube_search", calls_delta=1, status="error", error=str(exc))
            self.store.log_event("WARNING", "source_error", "youtube_search", f"yt-dlp search failed: {exc}")
            return []

    # --- Layer 2: Cross-Modal Video Promotion (Free YouTube oEmbed — Zero Ban Risk) ---

    async def resolve_cross_modal_youtube_links(
        self, client: httpx.AsyncClient, parent_items: list[dict[str, Any]], max_per_parent: int = 2
    ) -> list[dict[str, Any]]:
        """
        Promote individual YouTube demo/talk links embedded inside accepted papers & GitHub READMEs
        using YouTube's official free zero-key oEmbed endpoint.
        """
        promoted: list[dict[str, Any]] = []
        seen_vids: set[str] = set()
        for parent in parent_items:
            if parent.get("modality") == "video":
                continue
            links = parent.get("extracted_links") or []
            yt_pairs = extract_youtube_video_ids(links)[:max_per_parent]
            for vid, watch_url in yt_pairs:
                if vid in seen_vids:
                    continue
                seen_vids.add(vid)
                canon_id, _, _ = extract_canonical_identity(watch_url, youtube_id=vid)
                if self.store.find_committed_by_canonical(canon_id):
                    continue
                await self.pacer.wait("youtube_oembed")
                title = f"Talk/Demo linked from {parent.get('title', 'Research Item')}"
                channel = "YouTube"
                try:
                    resp = await client.get(
                        "https://www.youtube.com/oembed",
                        params={"url": watch_url, "format": "json"},
                        timeout=12.0,
                    )
                    if resp.status_code == 200:
                        oem = resp.json()
                        title = (oem.get("title") or title).strip()
                        channel = (oem.get("author_name") or channel).strip()
                        self.store.record_source_activity("youtube_oembed", calls_delta=1, status="ok")
                except Exception:
                    pass

                promoted.append(
                    {
                        "item_id": canon_id,
                        "canonical_id": canon_id,
                        "arxiv_base_id": None,
                        "arxiv_version": None,
                        "kind": "video_transcript",
                        "modality": "video",
                        "source": "cross_modal_video",
                        "direction": parent.get("direction", "forward"),
                        "pillar": parent.get("pillar"),
                        "work_cluster_id": parent.get("work_cluster_id"),
                        "title": title,
                        # Keep video metadata strictly truthful — NEVER inject parent paper/repo text as the video's abstract
                        # or forge rerank_prob >= 0.70, so unrelated linked videos cannot hijack parent summaries.
                        "abstract": f"YouTube Technical Video | Channel: {channel}\nTitle: {title}",
                        "parent_reference": f"{parent.get('source', 'research')}: {parent.get('title', '')[:140]}",
                        "channel": channel,
                        "video_id": vid,
                        "canonical_url": watch_url,
                        "published_date": parent.get("published_date"),
                        "raw_impact": 0.0,
                        "needs_rerank": True,
                        "extracted_links": [parent.get("canonical_url", "")],
                    }
                )
        return promoted

    # --- Layer 3: Non-YouTube Free Conference Talk APIs (media.ccc.de + Federated PeerTube) ---

    async def poll_media_ccc_forward(self, client: httpx.AsyncClient, query: str) -> list[dict[str, Any]]:
        qk = _qkey(query)
        cur = self.store.get_or_create_cursor(self.topic.slug, "media_ccc", qk, query, "forward", "none")
        if time.time() < float(cur["cooldown_until"]):
            return []
        items = await self._execute_media_ccc(client, query, page=1, direction="forward")
        newest = max((i["published_date"] for i in items if i.get("published_date")), default=None)
        self.store.update_cursor(
            self.topic.slug, "media_ccc", qk, "forward",
            head_watermark_ts=newest, items_delta=len(items), empty_page=(len(items) == 0),
        )
        return items

    async def drill_media_ccc_backward(self, client: httpx.AsyncClient, query: str) -> list[dict[str, Any]]:
        qk = _qkey(query)
        init_state = {"page": 1}
        cur = self.store.get_or_create_cursor(self.topic.slug, "media_ccc", qk, query, "backward", "page_num", init_state)
        now = time.time()
        if cur["status"] != "ACTIVE" or now < float(cur["cooldown_until"]):
            return []
        page = max(1, int((cur["cursor"] or init_state).get("page", 1)))
        items = await self._execute_media_ccc(client, query, page=page, direction="backward")
        empty = len(items) == 0
        oldest = min((i["published_date"] for i in items if i.get("published_date")), default=None)
        new_status = "EXHAUSTED" if (empty or page >= 3) else "ACTIVE"
        self.store.update_cursor(
            self.topic.slug, "media_ccc", qk, "backward",
            cursor={"page": page + 1}, oldest_seen_date=oldest, items_delta=len(items), empty_page=empty, status=new_status,
        )
        return items

    async def _execute_media_ccc(
        self, client: httpx.AsyncClient, query: str, *, page: int, direction: str
    ) -> list[dict[str, Any]]:
        await self.pacer.wait("media_ccc")
        try:
            resp = await client.get(
                "https://api.media.ccc.de/public/events/search",
                params={"q": query, "page": page},
            )
            if resp.status_code in (429, 503):
                self.store.record_source_activity("media_ccc", calls_delta=1, status="rate_limited", error=f"HTTP {resp.status_code}")
                return []
            resp.raise_for_status()
            self.store.record_source_activity("media_ccc", calls_delta=1, status="ok")
            out: list[dict[str, Any]] = []
            for ev in (resp.json().get("events") or [])[:15]:
                title = (ev.get("title") or "").strip()
                link = (ev.get("frontend_link") or "").strip()
                dur = ev.get("length") or 0
                if not title or not link or (isinstance(dur, (int, float)) and dur < 180):
                    continue
                desc = (ev.get("description") or ev.get("subtitle") or "").strip()
                persons = ", ".join(ev.get("persons") or [])
                pub = (ev.get("release_date") or ev.get("date") or "")[:10]
                canon_id, _, _ = extract_canonical_identity(link)
                out.append(
                    {
                        "item_id": canon_id,
                        "canonical_id": canon_id,
                        "arxiv_base_id": None,
                        "arxiv_version": None,
                        "kind": "video_transcript",
                        "modality": "video",
                        "source": "media_ccc",
                        "direction": direction,
                        "title": title,
                        "abstract": f"Conference Talk (media.ccc.de) | Speakers: {persons or 'Unknown'} | Duration: {round(dur/60, 1)}m\n{desc[:1500]}",
                        "channel": persons or "media.ccc.de",
                        "video_id": "",
                        "canonical_url": canonicalize_url(link),
                        "published_date": pub or None,
                        "raw_impact": float(ev.get("view_count") or 0.0),
                        "extracted_links": extract_hidden_links_regex(desc),
                    }
                )
            return out
        except Exception as exc:
            self.store.record_source_activity("media_ccc", calls_delta=1, status="error", error=str(exc))
            return []

    async def poll_peertube_forward(self, client: httpx.AsyncClient, query: str, limit: int = 12) -> list[dict[str, Any]]:
        qk = _qkey(query)
        cur = self.store.get_or_create_cursor(self.topic.slug, "peertube", qk, query, "forward", "none")
        if time.time() < float(cur["cooldown_until"]):
            return []
        items = await self._execute_peertube(client, query, start=0, count=limit, direction="forward")
        newest = max((i["published_date"] for i in items if i.get("published_date")), default=None)
        self.store.update_cursor(
            self.topic.slug, "peertube", qk, "forward",
            head_watermark_ts=newest, items_delta=len(items), empty_page=(len(items) == 0),
        )
        return items

    async def _execute_peertube(
        self, client: httpx.AsyncClient, query: str, *, start: int, count: int, direction: str
    ) -> list[dict[str, Any]]:
        await self.pacer.wait("peertube")
        try:
            resp = await client.get(
                "https://sepiasearch.org/api/v1/search/videos",
                params={
                    "search": query,
                    "count": count,
                    "start": start,
                    "sort": "-match",
                    "nsfw": "false",
                    "languageOneOf[]": "en",
                },
            )
            if resp.status_code in (429, 503):
                self.store.record_source_activity("peertube", calls_delta=1, status="rate_limited", error=f"HTTP {resp.status_code}")
                return []
            resp.raise_for_status()
            self.store.record_source_activity("peertube", calls_delta=1, status="ok")
            out: list[dict[str, Any]] = []
            for v in resp.json().get("data") or []:
                title = (v.get("name") or "").strip()
                url = (v.get("url") or "").strip()
                dur = v.get("duration") or 0
                if not title or not url or (isinstance(dur, (int, float)) and (dur < 180 or dur > 10800)):
                    continue
                desc = (v.get("description") or "").strip()
                ch = ((v.get("channel") or {}).get("displayName") or "PeerTube").strip()
                pub = (v.get("originallyPublishedAt") or v.get("publishedAt") or "")[:10]
                canon_id, _, _ = extract_canonical_identity(url)
                out.append(
                    {
                        "item_id": canon_id,
                        "canonical_id": canon_id,
                        "arxiv_base_id": None,
                        "arxiv_version": None,
                        "kind": "video_transcript",
                        "modality": "video",
                        "source": "peertube",
                        "direction": direction,
                        "title": title,
                        "abstract": f"Federated PeerTube Talk | Channel: {ch} | Duration: {round(dur/60, 1)}m\n{desc[:1500]}",
                        "channel": ch,
                        "video_id": "",
                        "canonical_url": canonicalize_url(url),
                        "published_date": pub or None,
                        "raw_impact": float(v.get("views") or 0.0),
                        "extracted_links": extract_hidden_links_regex(desc),
                    }
                )
            return out
        except Exception as exc:
            self.store.record_source_activity("peertube", calls_delta=1, status="error", error=str(exc))
            return []

    # --- Layer 4: Seed YouTube RSS Channels + Data API v3 playlistItems Fallback ---

    async def discover(self, max_per_channel: int = 15) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        if not self.topic.seed_youtube_channels:
            return items

        async with httpx.AsyncClient(timeout=25.0, headers={"User-Agent": _USER_AGENT}) as client:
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

    # --- Top-K Jittered Caption & Metadata Capture (Shared Anti-Ban Circuit Breaker) ---

    async def capture_caption_markdown(
        self, candidate: dict[str, Any], *, fetch_captions: bool = True, jitter: bool = True
    ) -> str:
        """
        Render structured video Markdown.
        When fetch_captions=False or YouTube cooldown is active or non-YouTube source, NEVER invokes yt-dlp!
        """
        vid = candidate.get("video_id") or ""
        url = candidate["canonical_url"]
        transcript_md = ""
        runtime, _ = detect_js_runtime()

        if fetch_captions and vid and runtime and not is_yt_caption_cooldown_active(self.store):
            if jitter:
                await asyncio.sleep(random.uniform(8.0, 14.0))
            base_cmd, env = _yt_dlp_base_cmd_and_env()
            with tempfile.TemporaryDirectory(prefix="zrc_yt_") as tmpdir:
                out_tpl = str(Path(tmpdir) / "%(id)s.%(ext)s")
                cmd = [
                    *base_cmd,
                    "--skip-download",
                    "--write-sub",
                    "--write-auto-sub",
                    "--write-info-json",
                    "--sub-langs",
                    self.topic.limits.yt_sub_langs,
                    "--sleep-subtitles",
                    str(self.topic.limits.yt_sleep_subtitles_s),
                    "--sub-format",
                    "vtt",
                    "--no-warnings",
                    "--quiet",
                    "-o",
                    out_tpl,
                    url,
                ]
                try:
                    proc = await asyncio.to_thread(
                        subprocess.run,
                        cmd,
                        capture_output=True,
                        text=True,
                        timeout=60,
                        check=False,
                        env=env,
                    )
                    if is_yt_subtitle_only_429(proc.stderr):
                        # Subtitle 429 pauses ONLY captions for 1h — NEVER freezes YouTube video discovery!
                        trip_yt_caption_cooldown(self.store, proc.stderr.strip())
                    elif is_yt_ban_stderr(proc.stderr):
                        trip_yt_search_cooldown(self.store, proc.stderr.strip())
                    # Always read .info.json & .vtt if written (even if subtitle fetch partially warned)
                    info_files = list(Path(tmpdir).glob("*.info.json"))
                    if info_files:
                        try:
                            info = json.loads(info_files[0].read_text(encoding="utf-8", errors="replace"))
                            up = str(info.get("upload_date") or "")
                            if len(up) == 8 and up.isdigit() and not candidate.get("published_date"):
                                candidate["published_date"] = f"{up[:4]}-{up[4:6]}-{up[6:8]}"
                            full_desc = (info.get("description") or "").strip()
                            if len(full_desc) > len(candidate.get("abstract") or ""):
                                candidate["abstract"] = full_desc[:2500]
                        except Exception:
                            pass
                    vtt_files = list(Path(tmpdir).glob("*.vtt"))
                    if vtt_files:
                        clear_yt_caption_strikes(self.store)
                        raw_vtt = vtt_files[0].read_text(encoding="utf-8", errors="replace")
                        transcript_md = _parse_vtt_to_timestamped_md(raw_vtt)
                except Exception as exc:
                    self.store.log_event(
                        "WARNING", "caption_error", "yt-dlp", f"Caption capture failed for {vid}: {exc}"
                    )

        # Lightweight exact publishDate enrichment when flat-playlist/caption-skip left published_date empty
        if vid and not candidate.get("published_date"):
            try:
                await self.pacer.wait("youtube_oembed")
                async with httpx.AsyncClient(headers={"User-Agent": "Mozilla/5.0"}, timeout=10.0) as c:
                    r = await c.get(f"https://www.youtube.com/watch?v={vid}")
                    if r.status_code == 200:
                        dm = re.search(r'"publishDate"\s*:\s*"(\d{4}-\d{2}-\d{2})', r.text) or re.search(
                            r'itemprop="datePublished"\s+content="(\d{4}-\d{2}-\d{2})', r.text
                        )
                        if dm:
                            candidate["published_date"] = dm.group(1)
            except Exception:
                pass

        links = extract_hidden_links_regex(f"{candidate.get('abstract', '')}\n{transcript_md}")
        candidate["extracted_links"] = sorted(set(candidate.get("extracted_links", [])) | set(links))
        links_md = "\n".join(f"- {u}" for u in candidate["extracted_links"]) or "- None detected"
        return (
            f"---\n"
            f"item_id: \"{candidate['item_id']}\"\n"
            f"kind: \"video_transcript\"\n"
            f"source: \"{candidate.get('source', 'youtube')}\"\n"
            f"title: \"{candidate['title'].replace('\"', '')}\"\n"
            f"channel: \"{candidate.get('channel', 'Unknown')}\"\n"
            f"published_date: \"{candidate.get('published_date', '') or ''}\"\n"
            f"canonical_url: \"{url}\"\n"
            f"---\n\n"
            f"# {candidate['title']}\n\n"
            f"## Extracted Research Links (Zero-RPM Regex)\n{links_md}\n\n"
            f"## Description\n{candidate.get('abstract', '').strip()}\n\n"
            f"## Timestamped Transcript\n{transcript_md or '[Transcript unavailable; description & links preserved.]'}\n"
        )
