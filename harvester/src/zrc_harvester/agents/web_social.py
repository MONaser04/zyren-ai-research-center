"""Agent 3 — Web, Code & Community Specialist (Dual-Direction Forward Watch + Backward Drill)."""

from __future__ import annotations

import asyncio
import hashlib
import re
import time
from datetime import date, datetime, timedelta, timezone
from typing import Any

import feedparser
import httpx
import trafilatura

from zrc_harvester.config import TopicConfig, get_secret
from zrc_harvester.gateway.security import canonicalize_url, validate_outbound_url
from zrc_harvester.state.dedup import extract_canonical_identity
from zrc_harvester.state.store import HarvesterStore


_USER_AGENT = "ZRC-Harvester/1.0 (+https://github.com/zyren-research-center)"


def _qkey(text: str) -> str:
    return hashlib.sha256(text.strip().lower().encode("utf-8")).hexdigest()[:16]


def _parse_date(s: str | None, fallback: date) -> date:
    if not s:
        return fallback
    try:
        return date.fromisoformat(s[:10])
    except ValueError:
        return fallback


class WebSocialAgent:
    """Harvests GitHub repos (created: date-slice drill), HN Algolia (created_at_i< drill), Bluesky, and blogs."""

    def __init__(self, store: HarvesterStore, topic: TopicConfig) -> None:
        self.store = store
        self.topic = topic

    async def discover(self, queries: list[str], max_per_source: int = 20) -> list[dict[str, Any]]:
        """Forward discovery across GitHub, HN, Bluesky, and blogs."""
        results: list[dict[str, Any]] = []
        async with httpx.AsyncClient(headers={"User-Agent": _USER_AGENT}, timeout=25.0) as client:
            for q in queries[:2]:
                results.extend(await self.poll_github_forward(client, q, limit=min(15, max_per_source)))
                results.extend(await self.poll_hn_forward(client, q, limit=min(15, max_per_source)))
            results.extend(await self.poll_blog_feeds(client, limit=min(10, max_per_source)))
        return results

    # --- GitHub Forward Watch & Immutable `created:` Date-Slice Backward Drill ---

    def _github_headers(self) -> dict[str, str]:
        headers = {"Accept": "application/vnd.github+json", "User-Agent": _USER_AGENT}
        token = get_secret("GITHUB_TOKEN")
        if token:
            headers["Authorization"] = f"Bearer {token}"
        return headers

    async def poll_github_forward(self, client: httpx.AsyncClient, query: str, limit: int = 15) -> list[dict[str, Any]]:
        qk = _qkey(query)
        cur = self.store.get_or_create_cursor(self.topic.slug, "github", qk, query, "forward", "none")
        if time.time() < float(cur["cooldown_until"]):
            return []
        items, _, cooldown_s = await self._execute_github_search(
            client, q=query, sort="updated", per_page=limit, page=1, direction="forward"
        )
        if cooldown_s:
            self.store.update_cursor(self.topic.slug, "github", qk, "forward", cooldown_until=time.time() + cooldown_s)
            return []
        newest = max((i["published_date"] for i in items if i.get("published_date")), default=None)
        self.store.update_cursor(
            self.topic.slug, "github", qk, "forward",
            head_watermark_ts=newest, items_delta=len(items), empty_page=(len(items) == 0),
        )
        return items

    async def drill_github_backward(self, client: httpx.AsyncClient, query: str, per_page: int = 30) -> list[dict[str, Any]]:
        """Immutable `created:W_start..W_end` date-slice drill bypassing GitHub's 1,000-result Search cap."""
        qk = _qkey(query)
        today = datetime.now(timezone.utc).date()
        floor_d = _parse_date(self.topic.limits.backfill_floor_date, date(2018, 1, 1))
        init_state = {"window_end": today.isoformat(), "window_days": 120, "page": 1}
        cur = self.store.get_or_create_cursor(self.topic.slug, "github", qk, query, "backward", "date_window", init_state)
        now = time.time()
        if cur["status"] != "ACTIVE" or now < float(cur["cooldown_until"]):
            return []

        state = dict(cur["cursor"] or init_state)
        w_end = _parse_date(state.get("window_end"), today)
        w_days = max(14, min(365, int(state.get("window_days", 120))))
        page = max(1, int(state.get("page", 1)))
        if w_end < floor_d:
            self.store.update_cursor(self.topic.slug, "github", qk, "backward", status="EXHAUSTED")
            return []

        w_start = max(floor_d, w_end - timedelta(days=w_days))
        sliced_q = f"{query} created:{w_start.isoformat()}..{w_end.isoformat()}"
        items, total_count, cooldown_s = await self._execute_github_search(
            client, q=sliced_q, sort="stars", per_page=per_page, page=page, direction="backward"
        )
        if cooldown_s:
            self.store.update_cursor(self.topic.slug, "github", qk, "backward", cooldown_until=now + cooldown_s)
            return []

        if total_count > 900 and w_days > 14:
            new_state = {"window_end": w_end.isoformat(), "window_days": max(14, w_days // 2), "page": 1}
        elif len(items) == 0 or (page * per_page) >= min(total_count, 900) or page >= 3:
            next_end = w_start - timedelta(days=1)
            next_days = min(365, w_days * 2) if total_count < 20 else w_days
            new_state = {"window_end": next_end.isoformat(), "window_days": next_days, "page": 1}
        else:
            new_state = {"window_end": w_end.isoformat(), "window_days": w_days, "page": page + 1}

        oldest_dt = min((i["published_date"] for i in items if i.get("published_date")), default=w_start.isoformat())
        empty = len(items) == 0
        empty_cnt = int(cur["consecutive_empty_pages"]) + 1 if empty else 0
        next_end_d = _parse_date(new_state["window_end"], floor_d)
        new_status = "EXHAUSTED" if (next_end_d < floor_d or empty_cnt >= self.topic.limits.dry_well_empty_pages) else "ACTIVE"
        self.store.update_cursor(
            self.topic.slug, "github", qk, "backward",
            cursor=new_state, oldest_seen_date=oldest_dt, items_delta=len(items), empty_page=empty, status=new_status,
        )
        return items

    async def _execute_github_search(
        self,
        client: httpx.AsyncClient,
        *,
        q: str,
        sort: str,
        per_page: int,
        page: int,
        direction: str,
    ) -> tuple[list[dict[str, Any]], int, float | None]:
        headers = self._github_headers()
        if "Authorization" not in headers:
            await asyncio.sleep(1.5)
        try:
            resp = await client.get(
                "https://api.github.com/search/repositories",
                headers=headers,
                params={"q": q, "sort": sort, "order": "desc", "per_page": per_page, "page": page},
            )
            if resp.status_code in (403, 429):
                retry_after = resp.headers.get("Retry-After")
                reset_hdr = resp.headers.get("X-RateLimit-Reset")
                wait_s = 65.0
                if retry_after and retry_after.isdigit():
                    wait_s = float(retry_after) + 2.0
                elif reset_hdr and reset_hdr.isdigit():
                    wait_s = max(10.0, float(reset_hdr) - time.time() + 5.0)
                msg = f"GitHub Search API rate limit (HTTP {resp.status_code}; Search cap is 30 req/min auth, 10 unauth); cooling down {int(wait_s)}s."
                self.store.record_source_activity("github", calls_delta=1, status="rate_limited", error=msg)
                self.store.log_event("WARNING", "rate_limit", "github", msg)
                return [], 0, min(wait_s, 600.0)
            resp.raise_for_status()
            self.store.record_source_activity("github", calls_delta=1, status="ok")
            payload = resp.json()
            total_count = int(payload.get("total_count") or 0)
            items: list[dict[str, Any]] = []
            for repo in payload.get("items", []):
                full_name = repo.get("full_name") or ""
                html_url = repo.get("html_url") or ""
                if not full_name or not html_url:
                    continue
                canon_id, _, _ = extract_canonical_identity(html_url, github_repo=full_name)
                desc = (repo.get("description") or "").strip()
                topics = ", ".join(repo.get("topics") or [])
                items.append(
                    {
                        "item_id": canon_id,
                        "canonical_id": canon_id,
                        "arxiv_base_id": None,
                        "arxiv_version": None,
                        "kind": "github_repo",
                        "modality": "code",
                        "source": "github",
                        "direction": direction,
                        "title": f"{full_name}: {desc[:120]}" if desc else full_name,
                        "repo_full_name": full_name,
                        "default_branch": repo.get("default_branch", "main"),
                        "abstract": f"{desc}\nTopics: {topics}\nLanguage: {repo.get('language') or 'Unknown'}",
                        "canonical_url": canonicalize_url(html_url),
                        "published_date": (repo.get("created_at") or repo.get("pushed_at") or "")[:10],
                        "raw_impact": float(repo.get("stargazers_count") or 0),
                        "stars": int(repo.get("stargazers_count") or 0),
                        "extracted_links": [html_url],
                    }
                )
            # Honor proactive low-remaining cooldown
            rem = resp.headers.get("X-RateLimit-Remaining")
            cooldown_out = 60.0 if (rem and rem.isdigit() and int(rem) <= 2) else None
            return items, total_count, cooldown_out
        except Exception as exc:
            self.store.record_source_activity("github", calls_delta=1, status="error", error=str(exc))
            self.store.log_event("WARNING", "source_error", "github", f"GitHub search failed: {exc}")
            return [], 0, 60.0

    # --- Hacker News Algolia Forward Watch & Infinite `created_at_i<` Backward Drill ---

    async def poll_hn_forward(self, client: httpx.AsyncClient, query: str, limit: int = 20) -> list[dict[str, Any]]:
        qk = _qkey(query)
        cur = self.store.get_or_create_cursor(self.topic.slug, "hacker_news", qk, query, "forward", "none")
        if time.time() < float(cur["cooldown_until"]):
            return []
        items, _ = await self._execute_hn(client, query, numeric_filters=None, limit=limit, direction="forward")
        newest = max((i["published_date"] for i in items if i.get("published_date")), default=None)
        self.store.update_cursor(
            self.topic.slug, "hacker_news", qk, "forward",
            head_watermark_ts=newest, items_delta=len(items), empty_page=(len(items) == 0),
        )
        return items

    async def drill_hn_backward(self, client: httpx.AsyncClient, query: str, limit: int = 40) -> list[dict[str, Any]]:
        """Epoch keyset cursor (`created_at_i<max_epoch`) bypassing Algolia's 1,000-hit page ceiling."""
        qk = _qkey(query)
        floor_d = _parse_date(self.topic.limits.backfill_floor_date, date(2018, 1, 1))
        floor_epoch = int(datetime(floor_d.year, floor_d.month, floor_d.day, tzinfo=timezone.utc).timestamp())
        init_state = {"max_epoch": int(time.time())}
        cur = self.store.get_or_create_cursor(self.topic.slug, "hacker_news", qk, query, "backward", "epoch_lt", init_state)
        now = time.time()
        if cur["status"] != "ACTIVE" or now < float(cur["cooldown_until"]):
            return []

        max_epoch = int((cur["cursor"] or init_state).get("max_epoch", int(now)))
        if max_epoch <= floor_epoch:
            self.store.update_cursor(self.topic.slug, "hacker_news", qk, "backward", status="EXHAUSTED")
            return []

        items, min_epoch = await self._execute_hn(
            client, query, numeric_filters=f"created_at_i<{max_epoch},created_at_i>={floor_epoch}", limit=limit, direction="backward"
        )
        empty = len(items) == 0 or min_epoch is None
        next_epoch = (min_epoch - 1) if min_epoch else floor_epoch
        oldest_dt = datetime.fromtimestamp(next_epoch, tz=timezone.utc).strftime("%Y-%m-%d") if min_epoch else None
        empty_cnt = int(cur["consecutive_empty_pages"]) + 1 if empty else 0
        new_status = "EXHAUSTED" if (empty or next_epoch <= floor_epoch or empty_cnt >= self.topic.limits.dry_well_empty_pages) else "ACTIVE"
        self.store.update_cursor(
            self.topic.slug, "hacker_news", qk, "backward",
            cursor={"max_epoch": next_epoch},
            oldest_seen_date=oldest_dt,
            items_delta=len(items),
            empty_page=empty,
            status=new_status,
        )
        return items

    async def _execute_hn(
        self, client: httpx.AsyncClient, query: str, *, numeric_filters: str | None, limit: int, direction: str
    ) -> tuple[list[dict[str, Any]], int | None]:
        params: dict[str, Any] = {"query": query, "tags": "story", "hitsPerPage": limit}
        if numeric_filters:
            params["numericFilters"] = numeric_filters
        try:
            resp = await client.get("https://hn.algolia.com/api/v1/search_by_date", params=params)
            resp.raise_for_status()
            self.store.record_source_activity("hacker_news", calls_delta=1, status="ok")
            items: list[dict[str, Any]] = []
            min_epoch: int | None = None
            for hit in resp.json().get("hits", []):
                title = (hit.get("title") or "").strip()
                url = (hit.get("url") or "").strip() or f"https://news.ycombinator.com/item?id={hit.get('objectID')}"
                if not title:
                    continue
                ep = hit.get("created_at_i")
                if isinstance(ep, int):
                    min_epoch = ep if min_epoch is None else min(min_epoch, ep)
                canon_id, base_id, ver = extract_canonical_identity(url)
                points = float(hit.get("points") or 0)
                comments = float(hit.get("num_comments") or 0)
                items.append(
                    {
                        "item_id": canon_id,
                        "canonical_id": canon_id,
                        "arxiv_base_id": base_id,
                        "arxiv_version": ver,
                        "kind": "web_article",
                        "modality": "web",
                        "source": "hacker_news",
                        "direction": direction,
                        "title": title,
                        "abstract": f"Hacker News discussion ({int(points)} points, {int(comments)} comments). URL: {url}",
                        "canonical_url": canonicalize_url(url),
                        "published_date": (hit.get("created_at") or "")[:10],
                        "raw_impact": points + 0.5 * comments,
                        "extracted_links": [url],
                    }
                )
            return items, min_epoch
        except Exception as exc:
            self.store.record_source_activity("hacker_news", calls_delta=1, status="error", error=str(exc))
            self.store.log_event("WARNING", "source_error", "hacker_news", f"HN query failed: {exc}")
            return [], None

    async def poll_blog_feeds(self, client: httpx.AsyncClient, limit: int = 10) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        for feed_url in self.topic.seed_blog_feeds:
            try:
                validate_outbound_url(feed_url, resolve_dns=True)
                resp = await client.get(feed_url, follow_redirects=True)
                resp.raise_for_status()
                parsed = feedparser.parse(resp.text)
                self.store.record_source_activity("blogs_rss", calls_delta=1, status="ok")
                for entry in parsed.entries[:limit]:
                    title = (getattr(entry, "title", "") or "").strip()
                    link = (getattr(entry, "link", "") or "").strip()
                    summary = re.sub(r"<[^>]+>", " ", (getattr(entry, "summary", "") or "")).strip()
                    if not title or not link:
                        continue
                    canon_id, base_id, ver = extract_canonical_identity(link)
                    items.append(
                        {
                            "item_id": canon_id,
                            "canonical_id": canon_id,
                            "arxiv_base_id": base_id,
                            "arxiv_version": ver,
                            "kind": "web_article",
                            "modality": "web",
                            "source": "blogs_rss",
                            "direction": "forward",
                            "title": title,
                            "abstract": summary[:1500],
                            "canonical_url": canonicalize_url(link),
                            "published_date": (getattr(entry, "published", "") or "")[:10],
                            "raw_impact": 5.0,
                            "extracted_links": [link],
                        }
                    )
            except Exception as exc:
                self.store.record_source_activity("blogs_rss", calls_delta=1, status="error", error=str(exc))
        return items

    # Legacy alias
    async def _fetch_github(self, client: httpx.AsyncClient, queries: list[str], limit: int) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for q in queries:
            out.extend(await self.poll_github_forward(client, q, limit=limit))
        return out

    async def fetch_repo_readme_markdown(self, candidate: dict[str, Any], client: httpx.AsyncClient | None = None) -> str:
        full_name = candidate.get("repo_full_name") or ""
        branch = candidate.get("default_branch", "main")
        readme_body = ""
        if full_name:
            own = client is None
            c = client or httpx.AsyncClient(headers={"User-Agent": _USER_AGENT}, timeout=20.0)
            try:
                for fname in ("README.md", "readme.md", "README.rst"):
                    url = f"https://raw.githubusercontent.com/{full_name}/{branch}/{fname}"
                    try:
                        validate_outbound_url(url, resolve_dns=True)
                        resp = await c.get(url)
                        if resp.status_code == 200 and resp.text.strip():
                            readme_body = resp.text[:25000]
                            break
                    except Exception:
                        continue
            finally:
                if own:
                    await c.aclose()
        return (
            f"---\n"
            f"item_id: \"{candidate['item_id']}\"\n"
            f"kind: \"github_repo\"\n"
            f"repo: \"{full_name}\"\n"
            f"stars: {candidate.get('stars', 0)}\n"
            f"canonical_url: \"{candidate['canonical_url']}\"\n"
            f"published_date: \"{candidate.get('published_date', '')}\"\n"
            f"---\n\n"
            f"# {candidate['title']}\n\n"
            f"{readme_body or candidate.get('abstract', '')}\n"
        )

    async def fetch_article_markdown(self, candidate: dict[str, Any], client: httpx.AsyncClient | None = None) -> str:
        url = candidate["canonical_url"]
        extracted = ""
        try:
            validate_outbound_url(url, resolve_dns=True)
            own = client is None
            c = client or httpx.AsyncClient(headers={"User-Agent": _USER_AGENT}, timeout=20.0, follow_redirects=True)
            try:
                resp = await c.get(url)
                if resp.status_code == 200 and "text/html" in (resp.headers.get("content-type") or "").lower():
                    extracted = trafilatura.extract(resp.text, include_links=True, output_format="markdown") or ""
            finally:
                if own:
                    await c.aclose()
        except Exception:
            pass
        return (
            f"---\n"
            f"item_id: \"{candidate['item_id']}\"\n"
            f"kind: \"{candidate['kind']}\"\n"
            f"source: \"{candidate['source']}\"\n"
            f"canonical_url: \"{url}\"\n"
            f"published_date: \"{candidate.get('published_date', '')}\"\n"
            f"---\n\n"
            f"# {candidate['title']}\n\n"
            f"{extracted[:25000] or candidate.get('abstract', '')}\n"
        )
