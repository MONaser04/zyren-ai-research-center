"""Agent 1 — Academic & Document Specialist (arXiv + OpenAlex + Hugging Face Papers + OpenReview v2 + Crossref Polite)."""

from __future__ import annotations

import asyncio
import hashlib
import re
import time
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta, timezone
from typing import Any

import httpx

from zrc_harvester.config import TopicConfig, get_secret
from zrc_harvester.gateway.pacer import DomainPacerRegistry
from zrc_harvester.gateway.security import canonicalize_url
from zrc_harvester.state.dedup import extract_canonical_identity
from zrc_harvester.state.store import HarvesterStore


_USER_AGENT = "ZRC-Harvester/1.3 (mailto:research@zyren.local; +https://github.com/MONaser04/zyren-ai-research-center)"
_ATOM_NS = {
    "a": "http://www.w3.org/2005/Atom",
    "arxiv": "http://arxiv.org/schemas/atom",
    "opensearch": "http://a9.com/-/spec/opensearch/1.1/",
}


def query_key_for(text: str) -> str:
    return hashlib.sha256(text.strip().lower().encode("utf-8")).hexdigest()[:16]


class ArxivPacer:
    """Shared pacer guaranteeing >= 3.5s between EVERY arXiv request (search + /e-print/ + /pdf/)."""

    def __init__(self, min_gap_s: float = 3.5) -> None:
        self._min_gap_s = min_gap_s
        self._lock = asyncio.Lock()
        self._last_ts = 0.0

    async def wait(self) -> None:
        async with self._lock:
            now = time.monotonic()
            rem = self._min_gap_s - (now - self._last_ts)
            if rem > 0:
                await asyncio.sleep(rem)
            self._last_ts = time.monotonic()


def _reconstruct_openalex_abstract(inv_index: dict[str, list[int]] | None) -> str:
    if not inv_index or not isinstance(inv_index, dict):
        return ""
    pos_map: dict[int, str] = {}
    for word, positions in inv_index.items():
        for p in positions:
            pos_map[int(p)] = word
    if not pos_map:
        return ""
    return " ".join(pos_map[i] for i in sorted(pos_map.keys()))[:2000]


def _parse_iso_date(s: str | None, fallback: date) -> date:
    if not s:
        return fallback
    try:
        return date.fromisoformat(s[:10])
    except ValueError:
        return fallback


def _unwrap_or_val(obj: Any) -> str:
    """Unwrap OpenReview API v2 {'value': ...} field wrappers."""
    if isinstance(obj, dict):
        val = obj.get("value", "")
        if isinstance(val, list):
            return ", ".join(str(x) for x in val)
        return str(val or "")
    if isinstance(obj, list):
        return ", ".join(str(x) for x in obj)
    return str(obj or "")


def _clean_plain_query(raw_query: str) -> str:
    """Turn 'path tracing OR ReSTIR' into a focused single-clause phrase for APIs that don't support OR."""
    parts = [p.strip().strip('"') for p in re.split(r"\s+OR\s+|,", raw_query) if p.strip()]
    return (parts[0] if parts else raw_query.strip())[:120]


class AcademicAgent:
    """Discovers papers, LaTeX sources, and open-access PDFs across 5 free scholarly APIs."""

    def __init__(
        self,
        store: HarvesterStore,
        topic: TopicConfig,
        arxiv_pacer: ArxivPacer | None = None,
        pacer: DomainPacerRegistry | None = None,
    ) -> None:
        self.store = store
        self.topic = topic
        self.arxiv_pacer = arxiv_pacer or ArxivPacer(3.5)
        self.pacer = pacer or DomainPacerRegistry()

    @staticmethod
    def _build_arxiv_query(raw_query: str) -> str:
        q = raw_query.strip()
        if any(op in q for op in ("all:", "ti:", "abs:", "cat:")):
            return q
        parts = [p.strip().strip('"') for p in re.split(r"\s+OR\s+|,", q) if p.strip()]
        if len(parts) > 1:
            return "(" + " OR ".join(f'all:"{p}"' for p in parts) + ")"
        words = q.strip('"').split()
        if len(words) <= 4:
            return f'all:"{" ".join(words)}"'
        return "(" + " AND ".join(f'all:"{w}"' for w in words[:4]) + ")"

    @staticmethod
    def _build_openalex_search_expr(raw_query: str) -> str:
        """Preserve ALL OR clauses using OpenAlex's native `|` pipe syntax."""
        phrases = [p.strip().strip('"') for p in re.split(r"\s+OR\s+|,", raw_query) if p.strip()]
        cleaned = [re.sub(r"[^A-Za-z0-9 \-]", " ", p).strip() for p in phrases]
        cleaned = [c for c in cleaned if c]
        if not cleaned:
            return ""
        if len(cleaned) == 1:
            return f'"{cleaned[0]}"'
        return "|".join(f'"{c}"' for c in cleaned[:3])

    async def discover(
        self,
        queries: list[str],
        *,
        seminal_backfill: bool = False,
        max_per_source: int = 25,
    ) -> list[dict[str, Any]]:
        """Legacy one-shot forward discovery helper (kept for compatibility & unit tests)."""
        results: list[dict[str, Any]] = []
        async with httpx.AsyncClient(headers={"User-Agent": _USER_AGENT}, timeout=30.0) as client:
            for q in queries[:3]:
                results.extend(await self.poll_arxiv_forward(client, q, limit=max(8, max_per_source // 3)))
            for q in queries[:2]:
                results.extend(await self.poll_openalex_forward(client, q, limit=max_per_source, seminal=seminal_backfill))
        return results

    # --- 1. arXiv Forward Watch & Reverse Date-Window Backward Drill ---

    async def poll_arxiv_forward(self, client: httpx.AsyncClient, query: str, limit: int = 20) -> list[dict[str, Any]]:
        qk = query_key_for(query)
        cur = self.store.get_or_create_cursor(self.topic.slug, "arxiv", qk, query, "forward", "date_window")
        now = time.time()
        if now < float(cur["cooldown_until"]):
            return []
        expr = self._build_arxiv_query(query)
        items, _, err_code = await self._execute_arxiv_query(client, expr, start=0, max_results=limit, direction="forward")
        if err_code in (429, 503):
            self.store.update_cursor(self.topic.slug, "arxiv", qk, "forward", cooldown_until=now + 600.0)
            return []
        newest = max((i["published_date"] for i in items if i.get("published_date")), default=None)
        self.store.update_cursor(
            self.topic.slug, "arxiv", qk, "forward",
            head_watermark_ts=newest, items_delta=len(items), empty_page=(len(items) == 0),
        )
        return items

    async def drill_arxiv_backward(self, client: httpx.AsyncClient, query: str, page_size: int = 25) -> list[dict[str, Any]]:
        """Reverse date-window slicing (`submittedDate:[W_start TO W_end]`) — never hits arXiv deep-offset 500s."""
        qk = query_key_for(query)
        today = datetime.now(timezone.utc).date()
        floor_d = _parse_iso_date(self.topic.limits.backfill_floor_date, date(2018, 1, 1))
        init_state = {"window_end": today.isoformat(), "window_days": 60, "start": 0}
        cur = self.store.get_or_create_cursor(self.topic.slug, "arxiv", qk, query, "backward", "date_window", init_state)
        now = time.time()
        if cur["status"] != "ACTIVE" or now < float(cur["cooldown_until"]):
            return []

        state = dict(cur["cursor"] or init_state)
        w_end = _parse_iso_date(state.get("window_end"), today)
        w_days = max(3, min(180, int(state.get("window_days", 60))))
        start = max(0, int(state.get("start", 0)))

        if w_end < floor_d:
            self.store.update_cursor(self.topic.slug, "arxiv", qk, "backward", status="EXHAUSTED")
            return []

        w_start = max(floor_d, w_end - timedelta(days=w_days))
        date_clause = f"submittedDate:[{w_start.strftime('%Y%m%d')}0000 TO {w_end.strftime('%Y%m%d')}2359]"
        expr = f"{self._build_arxiv_query(query)} AND {date_clause}"
        items, total_results, err_code = await self._execute_arxiv_query(
            client, expr, start=start, max_results=page_size, direction="backward"
        )
        if err_code in (429, 500, 502, 503, 504):
            self.store.update_cursor(self.topic.slug, "arxiv", qk, "backward", cooldown_until=now + 300.0)
            return []

        next_start = start + len(items)
        if total_results > 400 and w_days > 7:
            new_state = {"window_end": w_end.isoformat(), "window_days": max(7, w_days // 2), "start": 0}
        elif len(items) == 0 or next_start >= min(total_results, 300):
            next_end = w_start - timedelta(days=1)
            next_days = min(365, w_days * 2) if total_results < 15 else w_days
            new_state = {"window_end": next_end.isoformat(), "window_days": next_days, "start": 0}
        else:
            new_state = {"window_end": w_end.isoformat(), "window_days": w_days, "start": next_start}

        oldest_dt = min((i["published_date"] for i in items if i.get("published_date")), default=w_start.isoformat())
        next_end_d = _parse_iso_date(new_state["window_end"], floor_d)
        empty = len(items) == 0
        next_empty_cnt = int(cur["consecutive_empty_pages"]) + 1 if empty else 0
        # Never prematurely exhaust an arXiv date-window cursor before reaching floor_d unless >= 16 consecutive empty windows
        new_status = "EXHAUSTED" if (next_end_d < floor_d or next_empty_cnt >= max(16, self.topic.limits.dry_well_empty_pages)) else "ACTIVE"

        self.store.update_cursor(
            self.topic.slug, "arxiv", qk, "backward",
            cursor=new_state, oldest_seen_date=oldest_dt, items_delta=len(items), empty_page=empty, status=new_status,
        )
        return items

    async def _execute_arxiv_query(
        self,
        client: httpx.AsyncClient,
        arxiv_expr: str,
        *,
        start: int,
        max_results: int,
        direction: str,
    ) -> tuple[list[dict[str, Any]], int, int | None]:
        await self.arxiv_pacer.wait()
        items: list[dict[str, Any]] = []
        try:
            resp = await client.get(
                "https://export.arxiv.org/api/query",
                params={
                    "search_query": arxiv_expr,
                    "start": start,
                    "max_results": max_results,
                    "sortBy": "submittedDate",
                    "sortOrder": "descending",
                },
            )
            if resp.status_code in (429, 503):
                self.store.record_source_activity("arxiv", calls_delta=1, status="rate_limited", error=f"HTTP {resp.status_code}")
                return [], 0, resp.status_code
            resp.raise_for_status()
            root = ET.fromstring(resp.text)
            total_txt = root.findtext("opensearch:totalResults", "0", _ATOM_NS) or "0"
            total_results = int(total_txt) if total_txt.isdigit() else 0

            for entry in root.findall("a:entry", _ATOM_NS):
                raw_id = (entry.findtext("a:id", "", _ATOM_NS) or "").strip()
                title = re.sub(r"\s+", " ", (entry.findtext("a:title", "", _ATOM_NS) or "").strip())
                summary = re.sub(r"\s+", " ", (entry.findtext("a:summary", "", _ATOM_NS) or "").strip())
                published = (entry.findtext("a:published", "", _ATOM_NS) or "")[:10]
                authors = [(a.findtext("a:name", "", _ATOM_NS) or "").strip() for a in entry.findall("a:author", _ATOM_NS)]
                doi = (entry.findtext("arxiv:doi", "", _ATOM_NS) or "").strip() or None
                canon_id, base_id, ver = extract_canonical_identity(raw_id, doi=None)
                if not base_id:
                    continue
                items.append(
                    {
                        "item_id": canon_id,
                        "canonical_id": canon_id,
                        "arxiv_base_id": base_id,
                        "arxiv_version": ver,
                        "kind": "arxiv_latex",
                        "modality": "paper",
                        "source": "arxiv",
                        "direction": direction,
                        "title": title,
                        "abstract": summary[:2000],
                        "canonical_url": f"https://arxiv.org/abs/{base_id}v{ver}",
                        "download_url": f"https://arxiv.org/e-print/{base_id}v{ver}",
                        "fallback_pdf_url": f"https://arxiv.org/pdf/{base_id}v{ver}.pdf",
                        "published_date": published,
                        "raw_impact": 0.0,
                        "authors": authors[:8],
                        "doi": doi,
                        "extracted_links": self._extract_links_from_text(summary),
                    }
                )
            self.store.record_source_activity("arxiv", calls_delta=1, status="ok")
            return items, total_results, None
        except Exception as exc:
            self.store.record_source_activity("arxiv", calls_delta=1, status="error", error=str(exc))
            self.store.log_event("WARNING", "source_error", "arxiv", f"arXiv query failed: {exc}")
            return [], 0, 500

    # --- 2. OpenAlex Forward Watch & Native Keyset Cursor (`cursor=*`) Backward Drill ---

    async def poll_openalex_forward(
        self, client: httpx.AsyncClient, query: str, limit: int = 30, seminal: bool = False
    ) -> list[dict[str, Any]]:
        api_key = get_secret("OPENALEX_API_KEY")
        if not api_key:
            self.store.record_source_activity("openalex", calls_delta=0, status="degraded", error="OPENALEX_API_KEY not set")
            return []
        if self.store.get_source_spend_today("openalex") >= self.topic.limits.openalex_daily_budget_usd:
            self.store.record_source_activity("openalex", calls_delta=0, status="budget_capped", error="Daily cap reached")
            return []

        qk = query_key_for(query)
        cur = self.store.get_or_create_cursor(self.topic.slug, "openalex", qk, query, "forward", "none")
        if time.time() < float(cur["cooldown_until"]):
            return []
        expr = self._build_openalex_search_expr(query)
        if not expr:
            return []
        now_utc = datetime.now(timezone.utc)
        today_str = now_utc.strftime("%Y-%m-%d")
        since_str = (now_utc - timedelta(days=30 if not seminal else 3650)).strftime("%Y-%m-%d")
        params = {
            "api_key": api_key,
            "filter": f"title_and_abstract.search:{expr},from_publication_date:{since_str},to_publication_date:{today_str}",
            "sort": "cited_by_count:desc" if seminal else "publication_date:desc",
            "per-page": min(100, max(25, limit)),
            "select": "id,ids,doi,title,publication_date,cited_by_count,open_access,primary_location,primary_topic,abstract_inverted_index,authorships",
        }
        items, _, err_code = await self._execute_openalex(client, params, direction="forward")
        if err_code == 429:
            self.store.update_cursor(self.topic.slug, "openalex", qk, "forward", cooldown_until=time.time() + 300.0)
            return []
        newest = max((i["published_date"] for i in items if i.get("published_date")), default=None)
        self.store.update_cursor(
            self.topic.slug, "openalex", qk, "forward",
            head_watermark_ts=newest, items_delta=len(items), empty_page=(len(items) == 0),
        )
        return items

    async def drill_openalex_backward(self, client: httpx.AsyncClient, query: str, per_page: int = 50) -> list[dict[str, Any]]:
        api_key = get_secret("OPENALEX_API_KEY")
        if not api_key:
            return []
        if self.store.get_source_spend_today("openalex") >= self.topic.limits.openalex_daily_budget_usd * 0.80:
            return []

        qk = query_key_for(query)
        today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        floor_str = self.topic.limits.backfill_floor_date
        init_state = {"cursor": "*", "anchor_date": today_str}
        cur = self.store.get_or_create_cursor(self.topic.slug, "openalex", qk, query, "backward", "keyset_token", init_state)
        now = time.time()
        if cur["status"] != "ACTIVE" or now < float(cur["cooldown_until"]):
            return []

        state = dict(cur["cursor"] or init_state)
        token = state.get("cursor") or "*"
        anchor = state.get("anchor_date") or today_str
        expr = self._build_openalex_search_expr(query)
        if not expr:
            return []

        params = {
            "api_key": api_key,
            "filter": f"title_and_abstract.search:{expr},from_publication_date:{floor_str},to_publication_date:{anchor}",
            "sort": "publication_date:desc",
            "per-page": min(100, max(25, per_page)),
            "cursor": token,
            "select": "id,ids,doi,title,publication_date,cited_by_count,open_access,primary_location,primary_topic,abstract_inverted_index,authorships",
        }
        items, next_cursor, err_code = await self._execute_openalex(client, params, direction="backward")
        if err_code is not None:
            self.store.update_cursor(self.topic.slug, "openalex", qk, "backward", cooldown_until=now + 300.0)
            return []

        oldest_dt = min((i["published_date"] for i in items if i.get("published_date")), default=None)
        empty = len(items) == 0
        empty_cnt = int(cur["consecutive_empty_pages"]) + 1 if empty else 0
        exhausted = (not next_cursor) or empty or (empty_cnt >= self.topic.limits.dry_well_empty_pages)
        new_status = "EXHAUSTED" if exhausted else "ACTIVE"
        self.store.update_cursor(
            self.topic.slug, "openalex", qk, "backward",
            cursor={"cursor": next_cursor, "anchor_date": anchor},
            oldest_seen_date=oldest_dt, items_delta=len(items), empty_page=empty, status=new_status,
        )
        return items

    async def _execute_openalex(
        self, client: httpx.AsyncClient, params: dict[str, Any], *, direction: str
    ) -> tuple[list[dict[str, Any]], str | None, int | None]:
        await self.pacer.wait("openalex")
        try:
            resp = await client.get("https://api.openalex.org/works", params=params)
            if resp.status_code == 429:
                self.store.record_source_activity("openalex", calls_delta=1, status="rate_limited", error="HTTP 429")
                return [], None, 429
            resp.raise_for_status()
            self.store.record_source_activity("openalex", calls_delta=1, spent_usd_delta=0.001, status="ok")
            data = resp.json()
            next_cursor = (data.get("meta") or {}).get("next_cursor")
            items: list[dict[str, Any]] = []
            for work in data.get("results", []):
                title = (work.get("title") or "").strip()
                if not title:
                    continue
                doi = work.get("doi")
                ids_map = work.get("ids") or {}
                arxiv_raw = ids_map.get("arxiv")
                primary_loc = work.get("primary_location") or {}
                landing_url = primary_loc.get("landing_page_url") or doi or work.get("id") or ""
                pdf_url = primary_loc.get("pdf_url") or (work.get("open_access") or {}).get("oa_url")
                if not landing_url:
                    continue
                canon_id, base_id, ver = extract_canonical_identity(landing_url, arxiv_id=arxiv_raw, doi=doi)
                abstract = _reconstruct_openalex_abstract(work.get("abstract_inverted_index"))
                authors = [(a.get("author") or {}).get("display_name", "") for a in (work.get("authorships") or [])[:8]]
                items.append(
                    {
                        "item_id": canon_id,
                        "canonical_id": canon_id,
                        "arxiv_base_id": base_id,
                        "arxiv_version": ver,
                        "kind": "pdf" if pdf_url else "paper_meta",
                        "modality": "paper",
                        "source": "openalex",
                        "direction": direction,
                        "title": title,
                        "abstract": abstract,
                        "canonical_url": canonicalize_url(landing_url),
                        "download_url": pdf_url,
                        "published_date": work.get("publication_date"),
                        "raw_impact": float(work.get("cited_by_count") or 0),
                        "authors": [a for a in authors if a],
                        "doi": doi,
                        "extracted_links": self._extract_links_from_text(abstract),
                    }
                )
            return items, next_cursor, None
        except Exception as exc:
            self.store.record_source_activity("openalex", calls_delta=1, status="error", error=str(exc))
            self.store.log_event("WARNING", "source_error", "openalex", f"OpenAlex query failed: {exc}")
            return [], None, 500

    # --- 3. Hugging Face Papers API (100% Free, Zero Key, Upvotes + Linked GitHub Repos!) ---

    async def poll_hf_papers_forward(
        self, client: httpx.AsyncClient, query: str, limit: int = 20
    ) -> list[dict[str, Any]]:
        """Search Hugging Face Papers (community upvotes solve 0-citation cold-start + auto-link GitHub repos!)."""
        qk = query_key_for(query)
        cur = self.store.get_or_create_cursor(self.topic.slug, "hf_papers", qk, query, "forward", "none")
        if time.time() < float(cur["cooldown_until"]):
            return []
        await self.pacer.wait("hf_papers")
        headers = {"User-Agent": _USER_AGENT}
        hf_tok = get_secret("HF_TOKEN")
        if hf_tok:
            headers["Authorization"] = f"Bearer {hf_tok}"
        clean_q = _clean_plain_query(query)
        try:
            resp = await client.get(
                "https://huggingface.co/api/papers/search",
                headers=headers,
                params={"q": clean_q},
            )
            if resp.status_code == 429:
                wait_s = float(resp.headers.get("Retry-After", "900") or 900)
                self.store.record_source_activity("hf_papers", calls_delta=1, status="rate_limited", error="HTTP 429")
                self.store.update_cursor(self.topic.slug, "hf_papers", qk, "forward", cooldown_until=time.time() + wait_s)
                return []
            resp.raise_for_status()
            self.store.record_source_activity("hf_papers", calls_delta=1, status="ok")
            rows = resp.json()
            if not isinstance(rows, list):
                return []
            items: list[dict[str, Any]] = []
            for row in rows[:limit]:
                paper = row.get("paper") or {}
                aid = str(paper.get("id") or "").strip()
                title = (row.get("title") or paper.get("title") or "").strip()
                summary = (row.get("summary") or paper.get("summary") or paper.get("ai_summary") or "").strip()
                if not aid or not title:
                    continue
                pub = (row.get("publishedAt") or paper.get("publishedAt") or "")[:10]
                upvotes = float(paper.get("upvotes") or 0)
                authors = [(a.get("name") or "").strip() for a in (paper.get("authors") or [])[:8] if isinstance(a, dict)]
                gh_repo = (paper.get("githubRepo") or "").strip()
                proj_page = (paper.get("projectPage") or "").strip()
                links = self._extract_links_from_text(summary)
                for extra in (gh_repo, proj_page):
                    if extra.startswith("http") and extra not in links:
                        links.append(extra)
                canon_id, base_id, ver = extract_canonical_identity(f"https://arxiv.org/abs/{aid}", arxiv_id=aid)
                if not base_id:
                    continue
                items.append(
                    {
                        "item_id": canon_id,
                        "canonical_id": canon_id,
                        "arxiv_base_id": base_id,
                        "arxiv_version": ver,
                        "kind": "arxiv_latex",
                        "modality": "paper",
                        "source": "hf_papers",
                        "direction": "forward",
                        "title": title,
                        "abstract": summary[:2000],
                        "canonical_url": f"https://arxiv.org/abs/{base_id}v{ver}",
                        "download_url": f"https://arxiv.org/e-print/{base_id}v{ver}",
                        "fallback_pdf_url": f"https://arxiv.org/pdf/{base_id}v{ver}.pdf",
                        "published_date": pub or None,
                        "raw_impact": upvotes * 5.0,
                        "authors": [a for a in authors if a],
                        "extracted_links": links[:12],
                    }
                )
                # Auto-spawn linked official GitHub repository into code modality!
                if gh_repo and "github.com/" in gh_repo.lower():
                    gh_cid, _, _ = extract_canonical_identity(gh_repo)
                    if gh_cid.startswith("gh:"):
                        repo_slug = gh_cid.split(":", 1)[1]
                        items.append(
                            {
                                "item_id": gh_cid,
                                "canonical_id": gh_cid,
                                "arxiv_base_id": None,
                                "arxiv_version": None,
                                "kind": "github_repo",
                                "modality": "code",
                                "source": "hf_papers",
                                "direction": "forward",
                                "title": f"{repo_slug}: Official code for {title[:100]}",
                                "repo_full_name": repo_slug,
                                "default_branch": "main",
                                "abstract": f"Official implementation linked from Hugging Face Paper ({int(upvotes)} upvotes): {title}\n{summary[:800]}",
                                "canonical_url": canonicalize_url(gh_repo),
                                "published_date": pub or None,
                                "raw_impact": float(paper.get("githubStars") or upvotes * 3.0),
                                "stars": int(paper.get("githubStars") or 0),
                                "extracted_links": [gh_repo, f"https://arxiv.org/abs/{base_id}v{ver}"],
                            }
                        )
            newest = max((i["published_date"] for i in items if i.get("published_date")), default=None)
            self.store.update_cursor(
                self.topic.slug, "hf_papers", qk, "forward",
                head_watermark_ts=newest, items_delta=len(items), empty_page=(len(items) == 0),
            )
            return items
        except Exception as exc:
            self.store.record_source_activity("hf_papers", calls_delta=1, status="error", error=str(exc))
            return []

    # --- 4. OpenReview API v2 (100% Free, Zero Key, Top Peer-Reviewed Venues + Direct Open PDFs) ---

    async def poll_openreview_forward(self, client: httpx.AsyncClient, query: str, limit: int = 20) -> list[dict[str, Any]]:
        qk = query_key_for(query)
        cur = self.store.get_or_create_cursor(self.topic.slug, "openreview", qk, query, "forward", "none")
        if time.time() < float(cur["cooldown_until"]):
            return []
        items, err_code = await self._execute_openreview(client, _clean_plain_query(query), offset=0, limit=limit, direction="forward")
        if err_code in (403, 429):
            self.store.update_cursor(self.topic.slug, "openreview", qk, "forward", cooldown_until=time.time() + 900.0)
            return []
        newest = max((i["published_date"] for i in items if i.get("published_date")), default=None)
        self.store.update_cursor(
            self.topic.slug, "openreview", qk, "forward",
            head_watermark_ts=newest, items_delta=len(items), empty_page=(len(items) == 0),
        )
        return items

    async def drill_openreview_backward(self, client: httpx.AsyncClient, query: str, limit: int = 25) -> list[dict[str, Any]]:
        qk = query_key_for(query)
        init_state = {"offset": 0}
        cur = self.store.get_or_create_cursor(self.topic.slug, "openreview", qk, query, "backward", "offset", init_state)
        now = time.time()
        if cur["status"] != "ACTIVE" or now < float(cur["cooldown_until"]):
            return []
        offset = max(0, int((cur["cursor"] or init_state).get("offset", 0)))
        items, err_code = await self._execute_openreview(client, _clean_plain_query(query), offset=offset, limit=limit, direction="backward")
        if err_code in (403, 429):
            self.store.update_cursor(self.topic.slug, "openreview", qk, "backward", cooldown_until=now + 900.0)
            return []
        next_offset = offset + limit
        empty = len(items) == 0
        oldest = min((i["published_date"] for i in items if i.get("published_date")), default=None)
        new_status = "EXHAUSTED" if (empty or next_offset >= 150) else "ACTIVE"
        self.store.update_cursor(
            self.topic.slug, "openreview", qk, "backward",
            cursor={"offset": next_offset}, oldest_seen_date=oldest, items_delta=len(items), empty_page=empty, status=new_status,
        )
        return items

    async def _execute_openreview(
        self, client: httpx.AsyncClient, term: str, *, offset: int, limit: int, direction: str
    ) -> tuple[list[dict[str, Any]], int | None]:
        await self.pacer.wait("openreview")
        try:
            resp = await client.get(
                "https://api2.openreview.net/notes/search",
                params={"term": term, "limit": limit, "offset": offset},
            )
            if resp.status_code in (403, 429):
                self.store.record_source_activity("openreview", calls_delta=1, status="rate_limited", error=f"HTTP {resp.status_code}")
                return [], resp.status_code
            resp.raise_for_status()
            self.store.record_source_activity("openreview", calls_delta=1, status="ok")
            items: list[dict[str, Any]] = []
            for note in resp.json().get("notes") or []:
                # Official OpenReview API v2 schema: top-level submissions have replyto=None and id==forum;
                # reviews, author rebuttals, and comments always carry a non-null replyto.
                if note.get("replyto") is not None:
                    continue
                note_id = str(note.get("id") or "").strip()
                content = note.get("content") or {}
                forum = str(note.get("forum") or note_id or "").strip()
                if note_id and forum and note_id != forum:
                    continue
                title = _unwrap_or_val(content.get("title")).strip()
                abstract = _unwrap_or_val(content.get("abstract") or content.get("summary")).strip()
                venue = _unwrap_or_val(content.get("venue")).strip()
                if not forum or not title:
                    continue
                cdate_ms = note.get("pdate") or note.get("cdate") or note.get("tcdate")
                pub = None
                if isinstance(cdate_ms, (int, float)) and cdate_ms > 0:
                    pub = datetime.fromtimestamp(cdate_ms / 1000.0, tz=timezone.utc).strftime("%Y-%m-%d")
                if pub and pub < self.topic.limits.backfill_floor_date:
                    continue
                forum_url = f"https://openreview.net/forum?id={forum}"
                has_pdf = bool(_unwrap_or_val(content.get("pdf")).strip())
                pdf_url = f"https://openreview.net/pdf?id={forum}" if has_pdf else None
                canon_id, _, _ = extract_canonical_identity(forum_url)
                venue_boost = 40.0 if any(k in venue.lower() for k in ("oral", "spotlight", "accepted", "poster")) else 5.0
                items.append(
                    {
                        "item_id": canon_id,
                        "canonical_id": canon_id,
                        "arxiv_base_id": None,
                        "arxiv_version": None,
                        "kind": "paper_meta",  # OpenReview PDF endpoints are Cloudflare-gated for bots; metadata+abstract card is clean & instant
                        "modality": "paper",
                        "source": "openreview",
                        "direction": direction,
                        "title": title,
                        "abstract": f"[{venue}] {abstract}"[:2000] if venue else abstract[:2000],
                        "canonical_url": forum_url,
                        "download_url": pdf_url,
                        "published_date": pub,
                        "raw_impact": venue_boost,
                        "extracted_links": self._extract_links_from_text(abstract),
                    }
                )
            return items, None
        except Exception as exc:
            self.store.record_source_activity("openreview", calls_delta=1, status="error", error=str(exc))
            return [], 500

    # --- 5. Crossref REST Polite Pool (100% Free, Zero Key, ACM/IEEE/SIGGRAPH/Nature DOIs + Native Cursor) ---

    async def poll_crossref_forward(self, client: httpx.AsyncClient, query: str, rows: int = 20) -> list[dict[str, Any]]:
        qk = query_key_for(query)
        cur = self.store.get_or_create_cursor(self.topic.slug, "crossref", qk, query, "forward", "none")
        if time.time() < float(cur["cooldown_until"]):
            return []
        since = (datetime.now(timezone.utc) - timedelta(days=90)).strftime("%Y-%m-%d")
        items, _, err_code, _ = await self._execute_crossref(
            client, _clean_plain_query(query), rows=rows, cursor=None, extra_filter=f"from-pub-date:{since}", direction="forward"
        )
        if err_code == 429:
            self.store.update_cursor(self.topic.slug, "crossref", qk, "forward", cooldown_until=time.time() + 300.0)
            return []
        newest = max((i["published_date"] for i in items if i.get("published_date")), default=None)
        self.store.update_cursor(
            self.topic.slug, "crossref", qk, "forward",
            head_watermark_ts=newest, items_delta=len(items), empty_page=(len(items) == 0),
        )
        return items

    async def drill_crossref_backward(self, client: httpx.AsyncClient, query: str, rows: int = 25) -> list[dict[str, Any]]:
        qk = query_key_for(query)
        floor_str = self.topic.limits.backfill_floor_date
        init_state = {"cursor": "*"}
        cur = self.store.get_or_create_cursor(self.topic.slug, "crossref", qk, query, "backward", "keyset_token", init_state)
        now = time.time()
        if cur["status"] != "ACTIVE" or now < float(cur["cooldown_until"]):
            return []
        token = (cur["cursor"] or init_state).get("cursor") or "*"
        items, next_cursor, err_code, page_oldest = await self._execute_crossref(
            client, _clean_plain_query(query), rows=rows, cursor=token, extra_filter=f"from-pub-date:{floor_str}", direction="backward"
        )
        if err_code is not None:
            self.store.update_cursor(self.topic.slug, "crossref", qk, "backward", cooldown_until=now + 300.0)
            return []
        empty = len(items) == 0
        oldest = min(
            [d for d in ([i.get("published_date") for i in items] + [page_oldest]) if d],
            default=None,
        )
        empty_cnt = int(cur["consecutive_empty_pages"]) + 1 if empty else 0
        # Never mark EXHAUSTED just because 1 page was lexically filtered out while next_cursor is still valid!
        exhausted = (not next_cursor) or (empty_cnt >= self.topic.limits.dry_well_empty_pages)
        self.store.update_cursor(
            self.topic.slug, "crossref", qk, "backward",
            cursor={"cursor": next_cursor}, oldest_seen_date=oldest, items_delta=len(items), empty_page=empty,
            status="EXHAUSTED" if exhausted else "ACTIVE",
        )
        return items

    async def _execute_crossref(
        self,
        client: httpx.AsyncClient,
        query: str,
        *,
        rows: int,
        cursor: str | None,
        extra_filter: str,
        direction: str,
    ) -> tuple[list[dict[str, Any]], str | None, int | None, str | None]:
        await self.pacer.wait("crossref")
        params: dict[str, Any] = {
            "query.bibliographic": query,
            "rows": rows,
            "filter": extra_filter,
            "mailto": "research@zyren.local",
        }
        if cursor:
            # Crossref REST API forbids sort=published with cursor (returns HTTP 400 validation-failure)
            params["cursor"] = cursor
        else:
            params["sort"] = "published"
            params["order"] = "desc"
        try:
            resp = await client.get("https://api.crossref.org/works", params=params)
            if resp.status_code == 429:
                self.store.record_source_activity("crossref", calls_delta=1, status="rate_limited", error="HTTP 429")
                return [], None, 429, None
            resp.raise_for_status()
            self.store.record_source_activity("crossref", calls_delta=1, status="ok")
            msg = resp.json().get("message") or {}
            next_cursor = msg.get("next-cursor")
            items: list[dict[str, Any]] = []
            page_oldest: str | None = None
            cur_yr = datetime.now(timezone.utc).year
            for w in msg.get("items") or []:
                dp = ((w.get("published") or w.get("created") or {}).get("date-parts") or [[]])[0]
                pub = None
                if dp and len(dp) >= 1:
                    yr = int(dp[0])
                    if 1970 <= yr <= cur_yr + 1:
                        mo = int(dp[1]) if len(dp) >= 2 else 1
                        dy = int(dp[2]) if len(dp) >= 3 else 1
                        pub = f"{yr:04d}-{mo:02d}-{dy:02d}"
                        if page_oldest is None or pub < page_oldest:
                            page_oldest = pub
                titles = w.get("title") or []
                title = (titles[0] if titles else "").strip()
                doi = (w.get("DOI") or "").strip()
                url = (w.get("URL") or (f"https://doi.org/{doi}" if doi else "")).strip()
                if not title or not url:
                    continue
                raw_abs = re.sub(r"<[^>]+>", " ", (w.get("abstract") or "")).strip()
                venue = ((w.get("container-title") or [""])[0] or "").strip()
                if not raw_abs and not venue:
                    continue
                # Fast lexical guard: drop off-topic medical/humanities Crossref matches before NIM rerank
                q_terms = [t.lower() for t in re.findall(r"[A-Za-z0-9]{4,}", query) if t.lower() not in {"with", "from", "using", "based"}]
                blob_low = f"{title} {raw_abs} {venue}".lower()
                if q_terms and sum(1 for t in set(q_terms) if t in blob_low) < min(2, len(set(q_terms))):
                    continue
                canon_id, base_id, ver = extract_canonical_identity(url, doi=doi)
                abstract = f"[{venue}] {raw_abs}" if venue else raw_abs
                items.append(
                    {
                        "item_id": canon_id,
                        "canonical_id": canon_id,
                        "arxiv_base_id": base_id,
                        "arxiv_version": ver,
                        "kind": "arxiv_latex" if base_id else "paper_meta",
                        "modality": "paper",
                        "source": "crossref",
                        "direction": direction,
                        "title": title,
                        "abstract": abstract[:2000],
                        "canonical_url": canonicalize_url(url),
                        "download_url": f"https://arxiv.org/e-print/{base_id}v{ver}" if base_id else None,
                        "published_date": pub,
                        "raw_impact": float(w.get("is-referenced-by-count") or 0),
                        "doi": doi or None,
                        "extracted_links": self._extract_links_from_text(abstract),
                    }
                )
            return items, next_cursor, None, page_oldest
        except Exception as exc:
            self.store.record_source_activity("crossref", calls_delta=1, status="error", error=str(exc))
            return [], None, 500, None

    # Legacy alias kept for direct probe calls
    async def _fetch_openalex(
        self, client: httpx.AsyncClient, queries: list[str], *, seminal_backfill: bool, limit: int
    ) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for q in queries[:2]:
            out.extend(await self.poll_openalex_forward(client, q, limit=limit, seminal=seminal_backfill))
        return out

    @staticmethod
    def _extract_links_from_text(text: str) -> list[str]:
        urls = re.findall(r"https?://[^\s\)\]>\"']+", text or "")
        keep_hosts = ("github.com", "arxiv.org", "doi.org", "youtube.com", "youtu.be", "huggingface.co")
        return sorted({u.rstrip(".,;") for u in urls if any(k in u.lower() for k in keep_hosts)})[:12]
