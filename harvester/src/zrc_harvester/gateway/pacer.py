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


def is_yt_cooldown_active(store: HarvesterStore) -> bool:
    raw = store.get_watermark("yt_dlp_cooldown_until")
    if not raw:
        return False
    try:
        return time.time() < float(raw)
    except ValueError:
        return False


def trip_yt_cooldown(store: HarvesterStore, reason: str, *, base_seconds: float = 21600.0) -> float:
    """Trip shared 6h (24h on consecutive strike) cooldown across yt-dlp search AND caption fetches."""
    now = time.time()
    prev_strikes_raw = store.get_watermark("yt_dlp_cooldown_strikes") or "0"
    try:
        strikes = int(prev_strikes_raw) + 1
    except ValueError:
        strikes = 1
    duration = base_seconds if strikes <= 1 else min(86400.0, base_seconds * 4.0)
    until = now + duration
    store.set_watermark("yt_dlp_cooldown_until", str(until))
    store.set_watermark("yt_dlp_cooldown_strikes", str(strikes))
    store.log_event(
        "WARNING",
        "yt_circuit_open",
        "yt_dlp",
        f"YouTube bot/rate-limit detected ({reason[:120]}); pausing yt-dlp search & captions for {int(duration // 3600)}h.",
        {"cooldown_until": until, "strikes": strikes},
    )
    return until


def clear_yt_cooldown_strikes(store: HarvesterStore) -> None:
    if (store.get_watermark("yt_dlp_cooldown_strikes") or "0") != "0":
        store.set_watermark("yt_dlp_cooldown_strikes", "0")
