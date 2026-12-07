"""Agent 3 — Web, Code & Community Specialist (GitHub, HN Algolia, Bluesky ATProto, Blogs)."""

from __future__ import annotations

import re
from typing import Any

import feedparser
import httpx
import trafilatura

from zrc_harvester.config import TopicConfig, get_secret
from zrc_harvester.gateway.security import canonicalize_url, validate_outbound_url
from zrc_harvester.state.dedup import extract_canonical_identity
from zrc_harvester.state.store import HarvesterStore


_USER_AGENT = "ZRC-Harvester/1.0 (+https://github.com/zyren-research-center)"


class WebSocialAgent:
    """Harvests GitHub repos (README + metadata), Hacker News, Bluesky, and technical blog feeds."""

    def __init__(self, store: HarvesterStore, topic: TopicConfig) -> None:
        self.store = store
        self.topic = topic

    async def discover(self, queries: list[str], max_per_source: int = 20) -> list[dict[str, Any]]:
        results: list[dict[str, Any]] = []
        async with httpx.AsyncClient(headers={"User-Agent": _USER_AGENT}, timeout=25.0) as client:
            gh = await self._fetch_github(client, queries[:2], limit=min(15, max_per_source))
            hn = await self._fetch_hacker_news(client, queries[:2], limit=min(15, max_per_source))
            bsky = await self._fetch_bluesky(client, queries[:2], limit=min(15, max_per_source))
            blogs = await self._fetch_blog_feeds(client, limit=min(10, max_per_source))
            results.extend(gh)
            results.extend(hn)
            results.extend(bsky)
            results.extend(blogs)
        return results

    async def _fetch_github(self, client: httpx.AsyncClient, queries: list[str], limit: int) -> list[dict[str, Any]]:
        import asyncio

        items: list[dict[str, Any]] = []
        headers = {"Accept": "application/vnd.github+json", "User-Agent": _USER_AGENT}
        token = get_secret("GITHUB_TOKEN")
        if token:
            headers["Authorization"] = f"Bearer {token}"
        per_q = max(5, limit // max(1, len(queries)))

        for idx, q in enumerate(queries):
            if idx > 0 and not token:
                await asyncio.sleep(1.5)  # Polite gap for unauthenticated GitHub search
            try:
                resp = await client.get(
                    "https://api.github.com/search/repositories",
                    headers=headers,
                    params={"q": q, "sort": "updated", "order": "desc", "per_page": per_q},
                )
                if resp.status_code == 403 and resp.headers.get("X-RateLimit-Remaining") == "0":
                    msg = (
                        "GitHub unauthenticated rate limit reached; auto-resets shortly. "
                        "Add a free GITHUB_TOKEN in .env for 5,000 req/hr."
                    )
                    self.store.record_source_activity("github", calls_delta=1, status="rate_limited", error=msg)
                    self.store.log_event("WARNING", "rate_limit", "github", msg)
                    break
                resp.raise_for_status()
                self.store.record_source_activity("github", calls_delta=1, status="ok")
                for repo in resp.json().get("items", []):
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
                            "title": f"{full_name}: {desc[:120]}" if desc else full_name,
                            "repo_full_name": full_name,
                            "default_branch": repo.get("default_branch", "main"),
                            "abstract": f"{desc}\nTopics: {topics}\nLanguage: {repo.get('language') or 'Unknown'}",
                            "canonical_url": canonicalize_url(html_url),
                            "published_date": (repo.get("pushed_at") or repo.get("updated_at") or "")[:10],
                            "raw_impact": float(repo.get("stargazers_count") or 0),
                            "stars": int(repo.get("stargazers_count") or 0),
                            "extracted_links": [html_url],
                        }
                    )
            except Exception as exc:
                self.store.record_source_activity("github", calls_delta=1, status="error", error=str(exc))
                self.store.log_event("WARNING", "source_error", "github", f"GitHub search failed: {exc}")
        return items

    async def _fetch_hacker_news(self, client: httpx.AsyncClient, queries: list[str], limit: int) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        per_q = max(5, limit // max(1, len(queries)))
        for q in queries:
            try:
                resp = await client.get(
                    "https://hn.algolia.com/api/v1/search_by_date",
                    params={"query": q, "tags": "story", "hitsPerPage": per_q},
                )
                resp.raise_for_status()
                self.store.record_source_activity("hacker_news", calls_delta=1, status="ok")
                for hit in resp.json().get("hits", []):
                    title = (hit.get("title") or "").strip()
                    url = (hit.get("url") or "").strip() or f"https://news.ycombinator.com/item?id={hit.get('objectID')}"
                    if not title:
                        continue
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
                            "title": title,
                            "abstract": f"Hacker News discussion ({int(points)} points, {int(comments)} comments). URL: {url}",
                            "canonical_url": canonicalize_url(url),
                            "published_date": (hit.get("created_at") or "")[:10],
                            "raw_impact": points + 0.5 * comments,
                            "extracted_links": [url],
                        }
                    )
            except Exception as exc:
                self.store.record_source_activity("hacker_news", calls_delta=1, status="error", error=str(exc))
                self.store.log_event("WARNING", "source_error", "hacker_news", f"HN query failed: {exc}")
        return items

    async def _fetch_bluesky(self, client: httpx.AsyncClient, queries: list[str], limit: int) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        per_q = max(5, limit // max(1, len(queries)))
        for q in queries:
            try:
                resp = await client.get(
                    "https://public.api.bsky.app/xrpc/app.bsky.feed.searchPosts",
                    params={"q": q, "sort": "latest", "limit": per_q},
                )
                if resp.status_code != 200:
                    self.store.record_source_activity(
                        "bluesky", calls_delta=1, status="degraded", error=f"HTTP {resp.status_code}"
                    )
                    continue
                self.store.record_source_activity("bluesky", calls_delta=1, status="ok")
                for post in resp.json().get("posts", []):
                    rec = post.get("record") or {}
                    text = (rec.get("text") or "").strip()
                    if not text:
                        continue
                    author = (post.get("author") or {}).get("handle", "unknown")
                    uri = post.get("uri") or ""
                    rkey = uri.split("/")[-1] if "/" in uri else ""
                    post_url = f"https://bsky.app/profile/{author}/post/{rkey}" if rkey else f"https://bsky.app/profile/{author}"
                    urls = re.findall(r"https?://[^\s\)\]>\"']+", text)
                    target_url = urls[0] if urls else post_url
                    canon_id, base_id, ver = extract_canonical_identity(target_url)
                    likes = float(post.get("likeCount") or 0)
                    reposts = float(post.get("repostCount") or 0)
                    items.append(
                        {
                            "item_id": canon_id,
                            "canonical_id": canon_id,
                            "arxiv_base_id": base_id,
                            "arxiv_version": ver,
                            "kind": "social_post",
                            "modality": "web",
                            "source": "bluesky",
                            "title": f"@{author}: {text[:110]}",
                            "abstract": text[:1500],
                            "canonical_url": canonicalize_url(target_url),
                            "published_date": (rec.get("createdAt") or "")[:10],
                            "raw_impact": likes + 2.0 * reposts,
                            "extracted_links": urls[:5],
                        }
                    )
            except Exception as exc:
                self.store.record_source_activity("bluesky", calls_delta=1, status="error", error=str(exc))
        return items

    async def _fetch_blog_feeds(self, client: httpx.AsyncClient, limit: int) -> list[dict[str, Any]]:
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

    async def fetch_repo_readme_markdown(self, candidate: dict[str, Any]) -> str:
        """Fetch GitHub README + metadata directly without running git clone (zero disk bloat)."""
        full_name = candidate.get("repo_full_name") or ""
        branch = candidate.get("default_branch", "main")
        readme_body = ""
        if full_name:
            async with httpx.AsyncClient(headers={"User-Agent": _USER_AGENT}, timeout=20.0) as client:
                for fname in ("README.md", "readme.md", "README.rst"):
                    url = f"https://raw.githubusercontent.com/{full_name}/{branch}/{fname}"
                    try:
                        validate_outbound_url(url, resolve_dns=True)
                        resp = await client.get(url)
                        if resp.status_code == 200 and resp.text.strip():
                            readme_body = resp.text[:25000]
                            break
                    except Exception:
                        continue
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

    async def fetch_article_markdown(self, candidate: dict[str, Any]) -> str:
        """Extract clean article text via httpx + trafilatura (SSRF-guarded)."""
        url = candidate["canonical_url"]
        extracted = ""
        try:
            validate_outbound_url(url, resolve_dns=True)
            async with httpx.AsyncClient(headers={"User-Agent": _USER_AGENT}, timeout=20.0, follow_redirects=True) as client:
                resp = await client.get(url)
                if resp.status_code == 200 and "text/html" in (resp.headers.get("content-type") or "").lower():
                    extracted = trafilatura.extract(resp.text, include_links=True, output_format="markdown") or ""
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
