"""Agent 1 — Academic & Document Specialist (Dual-Direction Forward Watch + Backward Drill)."""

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
from zrc_harvester.gateway.security import canonicalize_url
from zrc_harvester.state.dedup import extract_canonical_identity
from zrc_harvester.state.store import HarvesterStore


_USER_AGENT = "ZRC-Harvester/1.0 (+https://github.com/zyren-research-center; academic-research)"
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


class AcademicAgent:
    """Discovers papers, LaTeX sources, and open-access PDFs across Forward Watch & Backward Drill."""

    def __init__(self, store: HarvesterStore, topic: TopicConfig, arxiv_pacer: ArxivPacer | None = None) -> None:
        self.store = store
        self.topic = topic
        self.arxiv_pacer = arxiv_pacer or ArxivPacer(3.5)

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

    # --- arXiv Forward Watch & Reverse Date-Window Backward Drill ---

    async def poll_arxiv_forward(self, client: httpx.AsyncClient, query: str, limit: int = 20) -> list[dict[str, Any]]:
        qk = query_key_for(query)
        cur = self.store.get_or_create_cursor(self.topic.slug, "arxiv", qk, query, "forward", "date_window")
        now = time.time()
        if now < float(cur["cooldown_until"]):
            return []
        expr = self._build_arxiv_query(query)
        items, total, err_code = await self._execute_arxiv_query(client, expr, start=0, max_results=limit, direction="forward")
        if err_code in (429, 503):
            self.store.update_cursor(self.topic.slug, "arxiv", qk, "forward", cooldown_until=now + 600.0)
            return []
        newest = max((i["published_date"] for i in items if i.get("published_date")), default=None)
        self.store.update_cursor(
            self.topic.slug, "arxiv", qk, "forward",
            head_watermark_ts=newest,
            items_delta=len(items),
            empty_page=(len(items) == 0),
        )
        return items

    async def drill_arxiv_backward(self, client: httpx.AsyncClient, query: str, page_size: int = 25) -> list[dict[str, Any]]:
        """Reverse date-window slicing (`submittedDate:[W_start TO W_end]`) — never hits arXiv deep-offset 500s."""
        qk = query_key_for(query)
        today = datetime.now(timezone.utc).date()
        floor_d = _parse_iso_date(self.topic.limits.backfill_floor_date, date(2018, 1, 1))
        init_state = {
            "window_end": today.isoformat(),
            "window_days": 60,
            "start": 0,
        }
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
        if err_code in (429, 503):
            self.store.update_cursor(self.topic.slug, "arxiv", qk, "backward", cooldown_until=now + 600.0)
            return []

        # Adaptive window sizing & safe pagination advancement
        next_start = start + len(items)
        if total_results > 400 and w_days > 7:
            # Too dense — halve window and stay near w_end
            new_state = {"window_end": w_end.isoformat(), "window_days": max(7, w_days // 2), "start": 0}
        elif len(items) == 0 or next_start >= min(total_results, 300):
            # Window complete — slide backwards!
            next_end = w_start - timedelta(days=1)
            next_days = min(180, w_days * 2) if total_results < 15 else w_days
            new_state = {"window_end": next_end.isoformat(), "window_days": next_days, "start": 0}
        else:
            new_state = {"window_end": w_end.isoformat(), "window_days": w_days, "start": next_start}

        oldest_dt = min((i["published_date"] for i in items if i.get("published_date")), default=w_start.isoformat())
        next_end_d = _parse_iso_date(new_state["window_end"], floor_d)
        empty = len(items) == 0
        next_empty_cnt = int(cur["consecutive_empty_pages"]) + 1 if empty else 0
        new_status = "EXHAUSTED" if (next_end_d < floor_d or next_empty_cnt >= self.topic.limits.dry_well_empty_pages) else "ACTIVE"

        self.store.update_cursor(
            self.topic.slug, "arxiv", qk, "backward",
            cursor=new_state,
            oldest_seen_date=oldest_dt,
            items_delta=len(items),
            empty_page=empty,
            status=new_status,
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

    # --- OpenAlex Forward Watch & Native Keyset Cursor (`cursor=*`) Backward Drill ---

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
            "select": "id,doi,title,publication_date,cited_by_count,open_access,primary_location,abstract_inverted_index,authorships",
        }
        items, _, err_code = await self._execute_openalex(client, params, direction="forward")
        if err_code == 429:
            self.store.update_cursor(self.topic.slug, "openalex", qk, "forward", cooldown_until=time.time() + 300.0)
            return []
        newest = max((i["published_date"] for i in items if i.get("published_date")), default=None)
        self.store.update_cursor(
            self.topic.slug, "openalex", qk, "forward",
            head_watermark_ts=newest,
            items_delta=len(items),
            empty_page=(len(items) == 0),
        )
        return items

    async def drill_openalex_backward(self, client: httpx.AsyncClient, query: str, per_page: int = 50) -> list[dict[str, Any]]:
        """Deep keyset cursor paging (`cursor=*` -> `meta.next_cursor`) reserving 20% daily budget for Forward Head."""
        api_key = get_secret("OPENALEX_API_KEY")
        if not api_key:
            return []
        # Reserve 20% of daily $0.90 cap exclusively for Forward Watch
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
            "select": "id,doi,title,publication_date,cited_by_count,open_access,primary_location,abstract_inverted_index,authorships",
        }
        items, next_cursor, err_code = await self._execute_openalex(client, params, direction="backward")
        if err_code == 429:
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
            oldest_seen_date=oldest_dt,
            items_delta=len(items),
            empty_page=empty,
            status=new_status,
        )
        return items

    async def _execute_openalex(
        self, client: httpx.AsyncClient, params: dict[str, Any], *, direction: str
    ) -> tuple[list[dict[str, Any]], str | None, int | None]:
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
                primary_loc = work.get("primary_location") or {}
                landing_url = primary_loc.get("landing_page_url") or doi or work.get("id") or ""
                pdf_url = primary_loc.get("pdf_url") or (work.get("open_access") or {}).get("oa_url")
                if not landing_url:
                    continue
                canon_id, base_id, ver = extract_canonical_identity(landing_url, doi=doi)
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
        return sorted({u.rstrip(".,;") for u in urls if any(k in u.lower() for k in ("github.com", "arxiv.org", "doi.org"))})[:10]
