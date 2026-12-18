"""Agent 3 — Web, Code & Community Specialist (GitHub + Hugging Face Hub + HN + Stack Exchange + Lobste.rs + Blogs + Optional Free Tavily)."""

from __future__ import annotations

import hashlib
import re
import time
from datetime import date, datetime, timedelta, timezone
from typing import Any

import feedparser
import httpx
import trafilatura

from zrc_harvester.config import TopicConfig, get_secret
from zrc_harvester.gateway.pacer import DomainPacerRegistry
from zrc_harvester.gateway.security import canonicalize_url, validate_outbound_url
from zrc_harvester.state.dedup import classify_url_modality, extract_canonical_identity
from zrc_harvester.state.store import HarvesterStore


_USER_AGENT = "ZRC-Harvester/1.3 (+https://github.com/MONaser04/zyren-ai-research-center)"
_QUANT_SPAM_RE = re.compile(r"\b(gguf|awq|gptq|exl2|bnb-4bit|imatrix|q4_k_m|q8_0)\b", re.IGNORECASE)
_EMBEDDED_LINK_RE = re.compile(
    r"https?://(?:www\.)?(?:youtube\.com/(?:watch\?[^\s\)\]>\"']*v=[A-Za-z0-9_-]{11}[^\s\)\]>\"']*|live/[A-Za-z0-9_-]{11})|youtu\.be/[A-Za-z0-9_-]{11}|arxiv\.org/(?:abs|pdf)/\d{4}\.\d{4,5}(?:v\d+)?|doi\.org/10\.\d{4,9}/[^\s\)\]>\"']+)",
    re.IGNORECASE,
)


def _qkey(text: str) -> str:
    return hashlib.sha256(text.strip().lower().encode("utf-8")).hexdigest()[:16]


def _parse_date(s: str | None, fallback: date) -> date:
    if not s:
        return fallback
    try:
        return date.fromisoformat(s[:10])
    except ValueError:
        return fallback


def _extract_embedded_links(text: str) -> list[str]:
    return sorted({m.group(0).rstrip(".,;:") for m in _EMBEDDED_LINK_RE.finditer(text or "")})[:12]


class WebSocialAgent:
    """Harvests GitHub, Hugging Face Hub, Hacker News, Stack Exchange, Lobste.rs, Blogs, and optional free Tavily."""

    def __init__(
        self,
        store: HarvesterStore,
        topic: TopicConfig,
        pacer: DomainPacerRegistry | None = None,
    ) -> None:
        self.store = store
        self.topic = topic
        self.pacer = pacer or DomainPacerRegistry()

    async def discover(self, queries: list[str], max_per_source: int = 20) -> list[dict[str, Any]]:
        """Forward discovery across GitHub, HN, and seed blogs (kept for compatibility & unit tests)."""
        results: list[dict[str, Any]] = []
        async with httpx.AsyncClient(headers={"User-Agent": _USER_AGENT}, timeout=25.0) as client:
            for q in queries[:2]:
                results.extend(await self.poll_github_forward(client, q, limit=min(15, max_per_source)))
                results.extend(await self.poll_hn_forward(client, q, limit=min(15, max_per_source)))
            results.extend(await self.poll_blog_feeds(client, limit=min(10, max_per_source)))
        return results

    # --- 1. GitHub Forward Watch & Immutable `created:` Date-Slice Backward Drill ---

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
        if cooldown_s and not items:
            self.store.update_cursor(self.topic.slug, "github", qk, "forward", cooldown_until=time.time() + cooldown_s)
            return []
        newest = max((i["published_date"] for i in items if i.get("published_date")), default=None)
        self.store.update_cursor(
            self.topic.slug, "github", qk, "forward",
            head_watermark_ts=newest,
            items_delta=len(items),
            empty_page=(len(items) == 0),
            cooldown_until=(time.time() + cooldown_s) if cooldown_s else None,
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
        if cooldown_s and not items:
            self.store.update_cursor(self.topic.slug, "github", qk, "backward", cooldown_until=now + cooldown_s)
            return []

        if total_count > 900 and w_days > 14:
            new_state = {"window_end": w_end.isoformat(), "window_days": max(14, w_days // 2), "page": 1}
        elif len(items) == 0 or (page * per_page) >= min(total_count, 900) or page >= 5:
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
            cursor=new_state, oldest_seen_date=oldest_dt, items_delta=len(items), empty_page=empty,
            status=new_status, cooldown_until=(now + cooldown_s) if cooldown_s else None,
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
        await self.pacer.wait("github_auth" if "Authorization" in headers else "github_unauth")
        search_q = q if "fork:" in q.lower() else f"{q} fork:false"
        try:
            resp = await client.get(
                "https://api.github.com/search/repositories",
                headers=headers,
                params={"q": search_q, "sort": sort, "order": "desc", "per_page": per_page, "page": page},
            )
            if resp.status_code in (403, 429):
                retry_after = resp.headers.get("Retry-After")
                reset_hdr = resp.headers.get("X-RateLimit-Reset")
                wait_s = 65.0
                if retry_after and retry_after.isdigit():
                    wait_s = float(retry_after) + 2.0
                elif reset_hdr and reset_hdr.isdigit():
                    wait_s = max(10.0, float(reset_hdr) - time.time() + 5.0)
                msg = f"GitHub Search API rate limit (HTTP {resp.status_code}; cap 30/min auth, 10 unauth); cooling {int(wait_s)}s."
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
                # Official GitHub REST API content-quality gates (ZERO star-count discrimination:
                # preserves 0-2 star original gems while deterministically dropping forks, templates, and 0-KB empty repos).
                if repo.get("fork") is True or repo.get("is_template") is True or repo.get("disabled") is True:
                    continue
                if "size" in repo and int(repo.get("size") or 0) == 0:
                    continue
                desc = (repo.get("description") or "").strip()
                language = (repo.get("language") or "").strip()
                if not desc and not language:
                    continue
                canon_id, _, _ = extract_canonical_identity(html_url, github_repo=full_name)
                topics = ", ".join(repo.get("topics") or [])
                homepage = (repo.get("homepage") or "").strip()
                links = [html_url]
                if homepage.startswith("http"):
                    links.append(homepage)
                size_kb = int(repo.get("size") or 0)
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
                        "repo_size_kb": size_kb,
                        "repo_language": language or "Unknown",
                        "abstract": f"{desc}\nTopics: {topics}\nLanguage: {language or 'Unknown'}\nRepoSizeKB: {size_kb}",
                        "canonical_url": canonicalize_url(html_url),
                        "published_date": (repo.get("created_at") or repo.get("pushed_at") or "")[:10],
                        "raw_impact": float(repo.get("stargazers_count") or 0),
                        "stars": int(repo.get("stargazers_count") or 0),
                        "extracted_links": links,
                    }
                )
            rem = resp.headers.get("X-RateLimit-Remaining")
            cooldown_out = 60.0 if (rem and rem.isdigit() and int(rem) <= 2) else None
            return items, total_count, cooldown_out
        except Exception as exc:
            self.store.record_source_activity("github", calls_delta=1, status="error", error=str(exc))
            self.store.log_event("WARNING", "source_error", "github", f"GitHub search failed: {exc}")
            return [], 0, 60.0

    # --- 2. Hugging Face Hub (Models & Spaces — 100% Free, Zero Key, Anti-Quant-Spam Filter) ---

    async def poll_hf_hub_forward(self, client: httpx.AsyncClient, query: str, limit: int = 10) -> list[dict[str, Any]]:
        qk = _qkey(query)
        cur = self.store.get_or_create_cursor(self.topic.slug, "hf_hub", qk, query, "forward", "none")
        if time.time() < float(cur["cooldown_until"]):
            return []
        headers = {"User-Agent": _USER_AGENT}
        hf_tok = get_secret("HF_TOKEN")
        if hf_tok:
            headers["Authorization"] = f"Bearer {hf_tok}"
        allow_quant = any(k in query.lower() for k in ("quant", "gguf", "awq", "gptq"))
        items: list[dict[str, Any]] = []
        for kind_path, hf_type in (("models", "model"), ("spaces", "space")):
            await self.pacer.wait("hf_hub")
            try:
                resp = await client.get(
                    f"https://huggingface.co/api/{kind_path}",
                    headers=headers,
                    params={"search": query, "sort": "likes", "direction": -1, "limit": limit},
                )
                if resp.status_code == 429:
                    wait_s = float(resp.headers.get("Retry-After", "900") or 900)
                    self.store.record_source_activity("hf_hub", calls_delta=1, status="rate_limited", error="HTTP 429")
                    self.store.update_cursor(self.topic.slug, "hf_hub", qk, "forward", cooldown_until=time.time() + wait_s)
                    return items
                resp.raise_for_status()
                self.store.record_source_activity("hf_hub", calls_delta=1, status="ok")
                for row in resp.json() or []:
                    repo_id = (row.get("id") or "").strip()
                    likes = int(row.get("likes") or 0)
                    if not repo_id or likes < 3:
                        continue
                    if not allow_quant and _QUANT_SPAM_RE.search(repo_id):
                        continue
                    url = f"https://huggingface.co/{'spaces/' if hf_type == 'space' else ''}{repo_id}"
                    canon_id, _, _ = extract_canonical_identity(url)
                    tags = ", ".join((row.get("tags") or [])[:8])
                    dl = int(row.get("downloads") or 0)
                    pub = (row.get("createdAt") or row.get("lastModified") or "")[:10]
                    items.append(
                        {
                            "item_id": canon_id,
                            "canonical_id": canon_id,
                            "arxiv_base_id": None,
                            "arxiv_version": None,
                            "kind": "hf_artifact",
                            "modality": "code",
                            "source": "hf_hub",
                            "direction": "forward",
                            "hf_type": hf_type,
                            "hf_repo_id": repo_id,
                            "title": f"HF {hf_type.title()}: {repo_id}",
                            "abstract": f"Hugging Face {hf_type} ({likes} likes, {dl} downloads). Tags: {tags}",
                            "canonical_url": canonicalize_url(url),
                            "published_date": pub or None,
                            "raw_impact": float(likes * 4 + min(dl, 5000) * 0.02),
                            "extracted_links": [url],
                        }
                    )
            except Exception as exc:
                self.store.record_source_activity("hf_hub", calls_delta=1, status="error", error=str(exc))
        newest = max((i["published_date"] for i in items if i.get("published_date")), default=None)
        self.store.update_cursor(
            self.topic.slug, "hf_hub", qk, "forward",
            head_watermark_ts=newest, items_delta=len(items), empty_page=(len(items) == 0),
        )
        return items

    # --- 3. Hacker News Algolia Forward Watch & Infinite `created_at_i<` Backward Drill ---

    async def poll_hn_forward(self, client: httpx.AsyncClient, query: str, limit: int = 20) -> list[dict[str, Any]]:
        qk = _qkey(query)
        cur = self.store.get_or_create_cursor(self.topic.slug, "hacker_news", qk, query, "forward", "none")
        if time.time() < float(cur["cooldown_until"]):
            return []
        items, _, _ = await self._execute_hn(client, query, numeric_filters=None, limit=limit, direction="forward")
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

        items, min_epoch, had_error = await self._execute_hn(
            client, query, numeric_filters=f"created_at_i<{max_epoch},created_at_i>={floor_epoch}", limit=limit, direction="backward"
        )
        if had_error:
            self.store.update_cursor(self.topic.slug, "hacker_news", qk, "backward", cooldown_until=now + 300.0)
            return []
        empty = len(items) == 0 and min_epoch is None
        next_epoch = (min_epoch - 1) if min_epoch else floor_epoch
        oldest_dt = datetime.fromtimestamp(next_epoch, tz=timezone.utc).strftime("%Y-%m-%d") if min_epoch else None
        empty_cnt = int(cur["consecutive_empty_pages"]) + 1 if len(items) == 0 else 0
        new_status = "EXHAUSTED" if (empty or next_epoch <= floor_epoch or empty_cnt >= self.topic.limits.dry_well_empty_pages) else "ACTIVE"
        self.store.update_cursor(
            self.topic.slug, "hacker_news", qk, "backward",
            cursor={"max_epoch": next_epoch},
            oldest_seen_date=oldest_dt, items_delta=len(items), empty_page=(len(items) == 0), status=new_status,
        )
        return items

    async def _execute_hn(
        self, client: httpx.AsyncClient, query: str, *, numeric_filters: str | None, limit: int, direction: str
    ) -> tuple[list[dict[str, Any]], int | None, bool]:
        await self.pacer.wait("hacker_news")
        # Disable Algolia fuzzy typo matching (stops 'ReSTIR' matching 'restricting'/'restraining')
        params: dict[str, Any] = {
            "query": query,
            "tags": "story",
            "hitsPerPage": limit,
            "typoTolerance": "false",
        }
        if numeric_filters:
            params["numericFilters"] = numeric_filters
        q_words = [w.lower() for w in re.findall(r"[a-zA-Z0-9]{2,}", query)]
        try:
            resp = await client.get("https://hn.algolia.com/api/v1/search_by_date", params=params)
            resp.raise_for_status()
            self.store.record_source_activity("hacker_news", calls_delta=1, status="ok")
            items: list[dict[str, Any]] = []
            min_epoch: int | None = None
            for hit in resp.json().get("hits", []):
                title = (hit.get("title") or "").strip()
                url = (hit.get("url") or "").strip() or f"https://news.ycombinator.com/item?id={hit.get('objectID')}"
                ep = hit.get("created_at_i")
                if isinstance(ep, int):
                    min_epoch = ep if min_epoch is None else min(min_epoch, ep)
                if not title:
                    continue
                # Guard against Algolia fuzzy noise on short single-token acronyms (e.g. 'ReSTIR')
                if len(q_words) == 1:
                    hay = f"{title} {url}".lower()
                    if not re.search(rf"\b{re.escape(q_words[0])}\b", hay):
                        continue
                canon_id, base_id, ver = extract_canonical_identity(url)
                kind, modality, extra = classify_url_modality(url, canon_id)
                points = float(hit.get("points") or 0)
                comments = float(hit.get("num_comments") or 0)
                item: dict[str, Any] = {
                    "item_id": canon_id,
                    "canonical_id": canon_id,
                    "arxiv_base_id": base_id,
                    "arxiv_version": ver,
                    "kind": kind,
                    "modality": modality,
                    "source": "hacker_news",
                    "direction": direction,
                    "title": title,
                    "abstract": f"Hacker News discussion ({int(points)} points, {int(comments)} comments). URL: {url}",
                    "canonical_url": canonicalize_url(url),
                    "published_date": (hit.get("created_at") or "")[:10],
                    "raw_impact": points + 0.5 * comments,
                    "extracted_links": [url],
                }
                item.update(extra)
                items.append(item)
            return items, min_epoch, False
        except Exception as exc:
            self.store.record_source_activity("hacker_news", calls_delta=1, status="error", error=str(exc))
            self.store.log_event("WARNING", "source_error", "hacker_news", f"HN query failed: {exc}")
            return [], None, True

    # --- 4. Stack Exchange API v2.3 (100% Free, 300/day keyless or 10k/day free key, Honors Backoff) ---

    async def poll_stackexchange_forward(
        self, client: httpx.AsyncClient, site_query: str, limit: int = 15
    ) -> list[dict[str, Any]]:
        """`site_query` format: '<site>|<query>' (e.g. 'computergraphics|path tracing ReSTIR')."""
        site, query = site_query.split("|", 1) if "|" in site_query else ("computergraphics", site_query)
        qk = _qkey(site_query)
        cur = self.store.get_or_create_cursor(self.topic.slug, "stackexchange", qk, site_query, "forward", "none")
        if time.time() < float(cur["cooldown_until"]):
            return []
        items, backoff_s, quota_low = await self._execute_stackexchange(
            client, site=site, query=query, page=1, sort="creation", min_score=None, accepted=False, pagesize=limit, direction="forward"
        )
        if backoff_s or quota_low:
            wait = max(backoff_s or 0.0, 3600.0 if quota_low else 60.0)
            self.store.update_cursor(self.topic.slug, "stackexchange", qk, "forward", cooldown_until=time.time() + wait)
        newest = max((i["published_date"] for i in items if i.get("published_date")), default=None)
        self.store.update_cursor(
            self.topic.slug, "stackexchange", qk, "forward",
            head_watermark_ts=newest, items_delta=len(items), empty_page=(len(items) == 0),
        )
        return items

    async def drill_stackexchange_backward(
        self, client: httpx.AsyncClient, site_query: str, limit: int = 20
    ) -> list[dict[str, Any]]:
        site, query = site_query.split("|", 1) if "|" in site_query else ("computergraphics", site_query)
        qk = _qkey(site_query)
        init_state = {"page": 1}
        cur = self.store.get_or_create_cursor(self.topic.slug, "stackexchange", qk, site_query, "backward", "page_num", init_state)
        now = time.time()
        if cur["status"] != "ACTIVE" or now < float(cur["cooldown_until"]):
            return []
        page = max(1, int((cur["cursor"] or init_state).get("page", 1)))
        items, backoff_s, quota_low = await self._execute_stackexchange(
            client, site=site, query=query, page=page, sort="votes", min_score=3, accepted=True, pagesize=limit, direction="backward"
        )
        if backoff_s or quota_low:
            wait = max(backoff_s or 0.0, 3600.0 if quota_low else 60.0)
            self.store.update_cursor(self.topic.slug, "stackexchange", qk, "backward", cooldown_until=now + wait)
            return items
        empty = len(items) == 0
        oldest = min((i["published_date"] for i in items if i.get("published_date")), default=None)
        new_status = "EXHAUSTED" if (empty or page >= 5) else "ACTIVE"
        self.store.update_cursor(
            self.topic.slug, "stackexchange", qk, "backward",
            cursor={"page": page + 1}, oldest_seen_date=oldest, items_delta=len(items), empty_page=empty, status=new_status,
        )
        return items

    async def _execute_stackexchange(
        self,
        client: httpx.AsyncClient,
        *,
        site: str,
        query: str,
        page: int,
        sort: str,
        min_score: int | None,
        accepted: bool,
        pagesize: int,
        direction: str,
    ) -> tuple[list[dict[str, Any]], float | None, bool]:
        await self.pacer.wait("stackexchange")
        params: dict[str, Any] = {
            "q": query,
            "site": site,
            "sort": sort,
            "order": "desc",
            "answers": 1,
            "filter": "withbody",
            "page": page,
            "pagesize": pagesize,
        }
        if accepted:
            params["accepted"] = "True"
        if min_score is not None:
            params["min"] = min_score
        se_key = get_secret("STACKEXCHANGE_KEY")
        if se_key:
            params["key"] = se_key
        try:
            resp = await client.get("https://api.stackexchange.com/2.3/search/advanced", params=params)
            if resp.status_code in (400, 429, 503):
                self.store.record_source_activity("stackexchange", calls_delta=1, status="rate_limited", error=f"HTTP {resp.status_code}")
                return [], 600.0, False
            resp.raise_for_status()
            data = resp.json()
            backoff = float(data["backoff"]) if data.get("backoff") else None
            quota_rem = int(data.get("quota_remaining") or 100)
            quota_low = quota_rem <= 15
            self.store.record_source_activity("stackexchange", calls_delta=1, status="ok")
            items: list[dict[str, Any]] = []
            for row in data.get("items") or []:
                title = (row.get("title") or "").strip()
                link = (row.get("link") or "").strip()
                if not title or not link:
                    continue
                score = int(row.get("score") or 0)
                ans_cnt = int(row.get("answer_count") or 0)
                tags = ", ".join(row.get("tags") or [])
                qid = row.get("question_id")
                raw_body = re.sub(r"<[^>]+>", " ", (row.get("body") or "")).strip()
                raw_body = " ".join(raw_body.split())
                cd = row.get("creation_date")
                pub = datetime.fromtimestamp(cd, tz=timezone.utc).strftime("%Y-%m-%d") if isinstance(cd, int) else None
                canon_id, _, _ = extract_canonical_identity(link)
                items.append(
                    {
                        "item_id": canon_id,
                        "canonical_id": canon_id,
                        "arxiv_base_id": None,
                        "arxiv_version": None,
                        "kind": "web_article",
                        "modality": "web",
                        "source": "stackexchange",
                        "direction": direction,
                        "se_site": site,
                        "se_question_id": int(qid) if qid else None,
                        "se_question_body": (row.get("body") or "")[:12000],
                        "title": f"[{site}.SE] {title}",
                        "abstract": f"Stack Exchange ({site}) Q&A | Score: {score}, Answers: {ans_cnt} | Tags: {tags}\n{raw_body[:1200]}".strip(),
                        "canonical_url": canonicalize_url(link),
                        "published_date": pub,
                        "raw_impact": float(max(0, score) * 3 + ans_cnt * 2),
                        "extracted_links": [link] + _extract_embedded_links(raw_body),
                    }
                )
            return items, backoff, quota_low
        except Exception as exc:
            self.store.record_source_activity("stackexchange", calls_delta=1, status="error", error=str(exc))
            return [], None, False

    # --- 5. Lobste.rs JSON API (100% Free, Zero Key, High-Signal CS/Graphics Community, Forward-Only) ---

    async def poll_lobsters_forward(
        self, client: httpx.AsyncClient, tags: list[str], topic_keywords: list[str]
    ) -> list[dict[str, Any]]:
        """Poll Lobste.rs tag JSON endpoints with fast lexical filtering + URL modality reclassification."""
        items: list[dict[str, Any]] = []
        kw_tokens = {
            w.lower()
            for phrase in topic_keywords
            for w in re.findall(r"[A-Za-z0-9]{4,}", phrase)
            if w.lower() not in {"with", "from", "that", "this", "using", "neural", "learning", "model", "models"}
        }
        endpoints = [f"https://lobste.rs/t/{t}.json" for t in tags[:2]]
        if not endpoints:
            endpoints = ["https://lobste.rs/hottest.json"]
        for ep in endpoints:
            await self.pacer.wait("lobsters")
            try:
                resp = await client.get(ep)
                if resp.status_code != 200:
                    continue
                self.store.record_source_activity("lobsters", calls_delta=1, status="ok")
                for row in (resp.json() or [])[:25]:
                    title = (row.get("title") or "").strip()
                    url = (row.get("url") or "").strip() or f"https://lobste.rs/s/{row.get('short_id')}"
                    desc = (row.get("description_plain") or "").strip()
                    blob = f"{title} {desc} {' '.join(row.get('tags') or [])}".lower()
                    if kw_tokens and not any(tok in blob for tok in kw_tokens):
                        continue
                    canon_id, base_id, ver = extract_canonical_identity(url)
                    kind, modality, extra = classify_url_modality(url, canon_id)
                    score = float(row.get("score") or 0)
                    comments = float(row.get("comment_count") or 0)
                    item: dict[str, Any] = {
                        "item_id": canon_id,
                        "canonical_id": canon_id,
                        "arxiv_base_id": base_id,
                        "arxiv_version": ver,
                        "kind": kind,
                        "modality": modality,
                        "source": "lobsters",
                        "direction": "forward",
                        "title": title,
                        "abstract": f"Lobste.rs ({int(score)} pts, {int(comments)} comments). {desc[:800]}",
                        "canonical_url": canonicalize_url(url),
                        "published_date": (row.get("created_at") or "")[:10] or None,
                        "raw_impact": score * 2.0 + comments,
                        "extracted_links": [url],
                    }
                    item.update(extra)
                    items.append(item)
            except Exception as exc:
                self.store.record_source_activity("lobsters", calls_delta=1, status="error", error=str(exc))
        return items

    # --- 6. OPTIONAL Free-No-CC Tavily Open-Web Search (1,000 free/mo — Silent when Key Unset) ---

    async def poll_tavily_forward(self, client: httpx.AsyncClient, query: str, limit: int = 8) -> list[dict[str, Any]]:
        api_key = get_secret("TAVILY_API_KEY")
        if not api_key:
            return []
        qk = _qkey(query)
        cur = self.store.get_or_create_cursor(self.topic.slug, "tavily", qk, query, "forward", "none")
        if time.time() < float(cur["cooldown_until"]):
            return []
        await self.pacer.wait("tavily")
        try:
            resp = await client.post(
                "https://api.tavily.com/search",
                json={
                    "api_key": api_key,
                    "query": query,
                    "search_depth": "basic",
                    "max_results": min(10, limit),
                    "include_answer": False,
                },
            )
            if resp.status_code in (429, 432, 433):
                self.store.record_source_activity("tavily", calls_delta=1, status="rate_limited", error=f"HTTP {resp.status_code}")
                self.store.update_cursor(self.topic.slug, "tavily", qk, "forward", cooldown_until=time.time() + 86400.0)
                return []
            resp.raise_for_status()
            self.store.record_source_activity("tavily", calls_delta=1, status="ok")
            items: list[dict[str, Any]] = []
            for r in resp.json().get("results") or []:
                title = (r.get("title") or "").strip()
                url = (r.get("url") or "").strip()
                content = (r.get("content") or "").strip()
                if not title or not url:
                    continue
                canon_id, base_id, ver = extract_canonical_identity(url)
                kind, modality, extra = classify_url_modality(url, canon_id)
                item: dict[str, Any] = {
                    "item_id": canon_id,
                    "canonical_id": canon_id,
                    "arxiv_base_id": base_id,
                    "arxiv_version": ver,
                    "kind": kind,
                    "modality": modality,
                    "source": "tavily",
                    "direction": "forward",
                    "title": title,
                    "abstract": content[:1500],
                    "canonical_url": canonicalize_url(url),
                    "published_date": (r.get("published_date") or "")[:10] or None,
                    "raw_impact": float(r.get("score") or 0.5) * 20.0,
                    "extracted_links": [url] + _extract_embedded_links(content),
                }
                item.update(extra)
                items.append(item)
            self.store.update_cursor(
                self.topic.slug, "tavily", qk, "forward", items_delta=len(items), empty_page=(len(items) == 0)
            )
            return items
        except Exception as exc:
            self.store.record_source_activity("tavily", calls_delta=1, status="error", error=str(exc))
            return []

    # --- 7. Seed Blog & Technical RSS Feeds ---

    async def poll_blog_feeds(self, client: httpx.AsyncClient, limit: int = 60) -> list[dict[str, Any]]:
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
                    pub_struct = getattr(entry, "published_parsed", None) or getattr(entry, "updated_parsed", None)
                    if pub_struct:
                        pub_date = f"{pub_struct.tm_year:04d}-{pub_struct.tm_mon:02d}-{pub_struct.tm_mday:02d}"
                    else:
                        raw_pub = (getattr(entry, "published", "") or "").strip()
                        pub_date = raw_pub[:10] if re.match(r"^\d{4}-\d{2}-\d{2}", raw_pub) else None
                    canon_id, base_id, ver = extract_canonical_identity(link)
                    kind, modality, extra = classify_url_modality(link, canon_id)
                    item: dict[str, Any] = {
                        "item_id": canon_id,
                        "canonical_id": canon_id,
                        "arxiv_base_id": base_id,
                        "arxiv_version": ver,
                        "kind": kind,
                        "modality": modality,
                        "source": "blogs_rss",
                        "direction": "forward",
                        "title": title,
                        "abstract": summary[:1500],
                        "canonical_url": canonicalize_url(link),
                        "published_date": pub_date,
                        "raw_impact": 5.0,
                        "extracted_links": [link] + _extract_embedded_links(summary),
                    }
                    item.update(extra)
                    items.append(item)
            except Exception as exc:
                self.store.record_source_activity("blogs_rss", calls_delta=1, status="error", error=str(exc))
        return items

    # Legacy alias
    async def _fetch_github(self, client: httpx.AsyncClient, queries: list[str], limit: int) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for q in queries:
            out.extend(await self.poll_github_forward(client, q, limit=limit))
        return out

    # --- Artifact Materializers (GitHub README, Hugging Face README, Web Article) ---

    async def fetch_repo_readme_body(self, candidate: dict[str, Any], client: httpx.AsyncClient | None = None) -> str:
        """Fetch and cache raw GitHub README text once (used pre-triage and reused during materialization)."""
        cached = candidate.get("_readme_body")
        if isinstance(cached, str):
            return cached
        full_name = candidate.get("repo_full_name") or ""
        branch = candidate.get("default_branch", "main")
        readme_body = ""
        if full_name:
            own = client is None
            c = client or httpx.AsyncClient(headers={"User-Agent": _USER_AGENT}, timeout=20.0)
            try:
                # 1. Official GitHub README API resolves default branch & exact filename case automatically
                api_url = f"https://api.github.com/repos/{full_name}/readme"
                try:
                    validate_outbound_url(api_url, resolve_dns=True)
                    gh_headers = self._github_headers()
                    gh_headers["Accept"] = "application/vnd.github.raw+json"
                    resp = await c.get(api_url, headers=gh_headers)
                    if resp.status_code == 200 and resp.text.strip():
                        readme_body = resp.text[:25000]
                except Exception:
                    pass
                # 2. Raw fallback across both configured branch + main/master & common README casings
                if not readme_body:
                    branches = list(dict.fromkeys([branch, "main", "master"]))
                    for br in branches:
                        for fname in ("README.md", "Readme.md", "readme.md", "README.rst", "README"):
                            url = f"https://raw.githubusercontent.com/{full_name}/{br}/{fname}"
                            try:
                                validate_outbound_url(url, resolve_dns=True)
                                resp = await c.get(url)
                                if resp.status_code == 200 and resp.text.strip():
                                    readme_body = resp.text[:25000]
                                    break
                            except Exception:
                                continue
                        if readme_body:
                            break
            finally:
                if own:
                    await c.aclose()
        candidate["_readme_body"] = readme_body
        if readme_body:
            found = _extract_embedded_links(readme_body)
            candidate["extracted_links"] = sorted(set(candidate.get("extracted_links") or []) | set(found))[:16]
        return readme_body

    async def fetch_repo_readme_markdown(self, candidate: dict[str, Any], client: httpx.AsyncClient | None = None) -> str:
        full_name = candidate.get("repo_full_name") or ""
        readme_body = await self.fetch_repo_readme_body(candidate, client=client)
        return (
            f"---\n"
            f"item_id: \"{candidate['item_id']}\"\n"
            f"kind: \"github_repo\"\n"
            f"repo: \"{full_name}\"\n"
            f"stars: {candidate.get('stars', 0)}\n"
            f"canonical_url: \"{candidate['canonical_url']}\"\n"
            f"published_date: \"{candidate.get('published_date', '') or ''}\"\n"
            f"---\n\n"
            f"# {candidate['title']}\n\n"
            f"{readme_body or candidate.get('abstract', '')}\n"
        )

    async def fetch_hf_readme_markdown(self, candidate: dict[str, Any], client: httpx.AsyncClient | None = None) -> str:
        repo_id = candidate.get("hf_repo_id") or ""
        hf_type = candidate.get("hf_type") or ("space" if "/spaces/" in candidate.get("canonical_url", "") else "model")
        readme_body = ""
        if repo_id:
            prefix = "spaces/" if hf_type == "space" else ""
            raw_url = f"https://huggingface.co/{prefix}{repo_id}/raw/main/README.md"
            own = client is None
            c = client or httpx.AsyncClient(headers={"User-Agent": _USER_AGENT}, timeout=20.0, follow_redirects=True)
            try:
                validate_outbound_url(raw_url, resolve_dns=True)
                resp = await c.get(raw_url)
                if resp.status_code == 200 and resp.text.strip():
                    readme_body = resp.text[:25000]
            except Exception:
                pass
            finally:
                if own:
                    await c.aclose()
        if readme_body:
            found = _extract_embedded_links(readme_body)
            candidate["extracted_links"] = sorted(set(candidate.get("extracted_links") or []) | set(found))[:16]
        return (
            f"---\n"
            f"item_id: \"{candidate['item_id']}\"\n"
            f"kind: \"hf_artifact\"\n"
            f"hf_type: \"{hf_type}\"\n"
            f"repo: \"{repo_id}\"\n"
            f"canonical_url: \"{candidate['canonical_url']}\"\n"
            f"published_date: \"{candidate.get('published_date', '') or ''}\"\n"
            f"---\n\n"
            f"# {candidate['title']}\n\n"
            f"{readme_body or candidate.get('abstract', '')}\n"
        )

    async def fetch_article_markdown(self, candidate: dict[str, Any], client: httpx.AsyncClient | None = None) -> str:
        url = candidate["canonical_url"]
        extracted = ""
        # Native Stack Exchange API body + top answers extraction (bypasses Cloudflare 100% cleanly!)
        if candidate.get("source") == "stackexchange" and candidate.get("se_question_id"):
            site = candidate.get("se_site") or "computergraphics"
            qid = int(candidate["se_question_id"])
            q_html = candidate.get("se_question_body") or ""
            q_md = trafilatura.extract(f"<html><body>{q_html}</body></html>", output_format="markdown") or re.sub(r"<[^>]+>", " ", q_html).strip()
            parts: list[str] = [f"## Question\n\n{q_md.strip()}"] if q_md.strip() else []
            own = client is None
            c = client or httpx.AsyncClient(headers={"User-Agent": _USER_AGENT}, timeout=20.0)
            try:
                await self.pacer.wait("stackexchange")
                ans_params: dict[str, Any] = {"order": "desc", "sort": "votes", "site": site, "filter": "withbody", "pagesize": 3}
                se_key = get_secret("STACKEXCHANGE_KEY")
                if se_key:
                    ans_params["key"] = se_key
                resp = await c.get(f"https://api.stackexchange.com/2.3/questions/{qid}/answers", params=ans_params)
                if resp.status_code == 200:
                    for idx_a, ans in enumerate((resp.json().get("items") or [])[:2], 1):
                        a_html = ans.get("body") or ""
                        a_md = trafilatura.extract(f"<html><body>{a_html}</body></html>", output_format="markdown") or re.sub(r"<[^>]+>", " ", a_html).strip()
                        tag = "Accepted Answer" if ans.get("is_accepted") else f"Top Answer #{idx_a}"
                        parts.append(f"## {tag} (Score: {ans.get('score', 0)})\n\n{a_md.strip()}")
            except Exception:
                pass
            finally:
                if own:
                    await c.aclose()
            extracted = "\n\n".join(parts)

        if not extracted:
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
            f"published_date: \"{candidate.get('published_date', '') or ''}\"\n"
            f"---\n\n"
            f"# {candidate['title']}\n\n"
            f"{extracted[:25000] or candidate.get('abstract', '')}\n"
        )
