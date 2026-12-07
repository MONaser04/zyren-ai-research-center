"""Unified per-domain politeness pacer and shared yt-dlp anti-ban circuit breaker."""

from __future__ import annotations

import asyncio
import time

from zrc_harvester.state.store import HarvesterStore


DEFAULT_DOMAIN_GAPS_S: dict[str, float] = {
    "arxiv": 3.5,
    "openalex": 0.5,
    "crossref": 0.5,
    "openreview": 3.0,
    "hf_papers": 1.0,
    "hf_hub": 1.0,
    "github_auth": 2.5,
    "github_unauth": 6.5,
    "hacker_news": 0.5,
    "stackexchange": 1.0,
    "lobsters": 2.0,
    "youtube_search": 8.0,
    "youtube_oembed": 1.0,
    "media_ccc": 1.5,
    "peertube": 1.5,
    "tavily": 1.0,
}

_YT_BAN_MARKERS = (
    "429",
    "too many requests",
    "sign in to confirm",
    "not a bot",
    "http error 403",
)
_YT_BOT_WALL_MARKERS = (
    "sign in to confirm",
    "not a bot",
)
_YT_SUBTITLE_429_MARKER = "unable to download video subtitles"


class DomainPacerRegistry:
    """Enforces per-domain minimum spacing across concurrent discovery tasks."""

    def __init__(self, gaps_s: dict[str, float] | None = None) -> None:
        self._gaps: dict[str, float] = dict(DEFAULT_DOMAIN_GAPS_S)
        if gaps_s:
            self._gaps.update(gaps_s)
        self._locks: dict[str, asyncio.Lock] = {}
        self._last_ts: dict[str, float] = {}

    async def wait(self, domain: str, min_gap_s: float | None = None) -> None:
        gap = self._gaps.get(domain, 1.0) if min_gap_s is None else float(min_gap_s)
        lock = self._locks.setdefault(domain, asyncio.Lock())
        async with lock:
            now = time.monotonic()
            last = self._last_ts.get(domain, 0.0)
            rem = gap - (now - last)
            if rem > 0:
                await asyncio.sleep(rem)
            self._last_ts[domain] = time.monotonic()


def is_yt_ban_stderr(stderr_text: str) -> bool:
    low = (stderr_text or "").lower()
    return any(marker in low for marker in _YT_BAN_MARKERS)


def is_yt_bot_wall_stderr(stderr_text: str) -> bool:
    low = (stderr_text or "").lower()
    return any(marker in low for marker in _YT_BOT_WALL_MARKERS)


def is_yt_subtitle_only_429(stderr_text: str) -> bool:
    low = (stderr_text or "").lower()
    return _YT_SUBTITLE_429_MARKER in low and not is_yt_bot_wall_stderr(low)


def _is_wm_cooldown_active(store: HarvesterStore, key: str) -> bool:
    raw = store.get_watermark(key)
    if not raw:
        return False
    try:
        return time.time() < float(raw)
    except ValueError:
        return False


def is_yt_search_cooldown_active(store: HarvesterStore) -> bool:
    return _is_wm_cooldown_active(store, "yt_search_cooldown_until")


def is_yt_caption_cooldown_active(store: HarvesterStore) -> bool:
    return _is_wm_cooldown_active(store, "yt_caption_cooldown_until") or _is_wm_cooldown_active(
        store, "yt_search_cooldown_until"
    )


def is_yt_cooldown_active(store: HarvesterStore) -> bool:
    """Backward-compatible helper checking whether YouTube search cooldown is active."""
    return is_yt_search_cooldown_active(store)


def trip_yt_caption_cooldown(store: HarvesterStore, reason: str, *, base_seconds: float = 3600.0) -> float:
    """Pause ONLY YouTube caption downloads (1h -> 6h) without blocking flat-playlist video discovery!"""
    now = time.time()
    prev_raw = store.get_watermark("yt_caption_cooldown_strikes") or "0"
    try:
        strikes = int(prev_raw) + 1
    except ValueError:
        strikes = 1
    duration = base_seconds if strikes <= 1 else min(21600.0, base_seconds * 4.0)
    until = now + duration
    store.set_watermark("yt_caption_cooldown_until", str(until))
    store.set_watermark("yt_caption_cooldown_strikes", str(strikes))
    store.log_event(
        "WARNING",
        "yt_caption_cooldown",
        "yt_dlp_captions",
        f"YouTube subtitle 429 ({reason[:100]}); pausing caption downloads for {int(duration // 60)}m (video search stays ACTIVE).",
        {"cooldown_until": until, "strikes": strikes},
    )
    return until


def trip_yt_search_cooldown(store: HarvesterStore, reason: str, *, base_seconds: float = 7200.0) -> float:
    """Pause YouTube search + captions (2h -> 6h) only on genuine search 429 or bot challenge."""
    now = time.time()
    prev_raw = store.get_watermark("yt_dlp_cooldown_strikes") or "0"
    try:
        strikes = int(prev_raw) + 1
    except ValueError:
        strikes = 1
    duration = base_seconds if strikes <= 1 else min(21600.0, base_seconds * 3.0)
    until = now + duration
    store.set_watermark("yt_search_cooldown_until", str(until))
    store.set_watermark("yt_dlp_cooldown_strikes", str(strikes))
    store.log_event(
        "WARNING",
        "yt_circuit_open",
        "yt_dlp",
        f"YouTube search/bot limit detected ({reason[:120]}); pausing yt-dlp search for {int(duration // 3600)}h.",
        {"cooldown_until": until, "strikes": strikes},
    )
    return until


def trip_yt_cooldown(store: HarvesterStore, reason: str, *, base_seconds: float = 7200.0) -> float:
    """Alias for trip_yt_search_cooldown."""
    return trip_yt_search_cooldown(store, reason, base_seconds=base_seconds)


def clear_yt_cooldown_strikes(store: HarvesterStore) -> None:
    if (store.get_watermark("yt_dlp_cooldown_strikes") or "0") != "0":
        store.set_watermark("yt_dlp_cooldown_strikes", "0")


def clear_yt_caption_strikes(store: HarvesterStore) -> None:
    if (store.get_watermark("yt_caption_cooldown_strikes") or "0") != "0":
        store.set_watermark("yt_caption_cooldown_strikes", "0")
