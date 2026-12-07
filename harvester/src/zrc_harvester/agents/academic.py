"""Agent 1 — Academic & Document Specialist (OpenAlex $1/d Key, arXiv, Semantic Scholar, Unpaywall)."""

from __future__ import annotations

import asyncio
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx

from zrc_harvester.config import TopicConfig, get_secret
from zrc_harvester.gateway.security import canonicalize_url
from zrc_harvester.state.dedup import extract_canonical_identity
from zrc_harvester.state.store import HarvesterStore


_USER_AGENT = "ZRC-Harvester/1.0 (+https://github.com/zyren-research-center; academic-research)"
_ATOM_NS = {"a": "http://www.w3.org/2005/Atom", "arxiv": "http://arxiv.org/schemas/atom"}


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


class AcademicAgent:
    """Discovers papers, LaTeX sources, and open-access PDFs using zero NIM RPM."""

    def __init__(self, store: HarvesterStore, topic: TopicConfig) -> None:
        self.store = store
        self.topic = topic

    async def discover(
        self,
        queries: list[str],
        *,
        seminal_backfill: bool = False,
        max_per_source: int = 25,
    ) -> list[dict[str, Any]]:
        results: list[dict[str, Any]] = []
        async with httpx.AsyncClient(headers={"User-Agent": _USER_AGENT}, timeout=30.0) as client:
            arxiv_items = await self._fetch_arxiv(client, queries, seminal_backfill=seminal_backfill, limit=max_per_source)
            results.extend(arxiv_items)

            oa_items = await self._fetch_openalex(client, queries, seminal_backfill=seminal_backfill, limit=max_per_source)
            results.extend(oa_items)

            s2_items = await self._fetch_semantic_scholar(client, queries[:2], limit=min(15, max_per_source))
            results.extend(s2_items)
        return results

    @staticmethod
    def _build_arxiv_query(raw_query: str) -> str:
        """Convert a technical phrase or keyword query into strict arXiv Atom boolean syntax."""
        q = raw_query.strip()
        if any(op in q for op in ("all:", "ti:", "abs:", "cat:")):
            return q
        # If query has commas or ' OR ', treat each segment as a quoted exact phrase
        parts = [p.strip().strip('"') for p in re.split(r"\s+OR\s+|,", q) if p.strip()]
        if len(parts) > 1:
            return " OR ".join(f'all:"{p}"' for p in parts)
        words = q.strip('"').split()
        if len(words) <= 4:
            return f'all:"{" ".join(words)}"'
        # For longer queries, AND-join the first two 2-word keyphrases
        return " AND ".join(f'all:"{w}"' for w in words[:4])

    async def _fetch_arxiv(
        self,
        client: httpx.AsyncClient,
        queries: list[str],
        *,
        seminal_backfill: bool,
        limit: int,
    ) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        sort_by = "relevance" if seminal_backfill else "submittedDate"
        per_q = max(6, limit // max(1, min(len(queries), 3)))

        for idx, q in enumerate(queries[:3]):
            if idx > 0:
                await asyncio.sleep(3.5)  # Polite arXiv rate limit
            arxiv_expr = self._build_arxiv_query(q)
            try:
                resp = await client.get(
                    "https://export.arxiv.org/api/query",
                    params={
                        "search_query": arxiv_expr,
                        "start": 0,
                        "max_results": per_q,
                        "sortBy": sort_by,
                        "sortOrder": "descending",
                    },
                )
                resp.raise_for_status()
                root = ET.fromstring(resp.text)
                for entry in root.findall("a:entry", _ATOM_NS):
                    raw_id = (entry.findtext("a:id", "", _ATOM_NS) or "").strip()
                    title = re.sub(r"\s+", " ", (entry.findtext("a:title", "", _ATOM_NS) or "").strip())
                    summary = re.sub(r"\s+", " ", (entry.findtext("a:summary", "", _ATOM_NS) or "").strip())
                    published = (entry.findtext("a:published", "", _ATOM_NS) or "")[:10]
                    authors = [
                        (a.findtext("a:name", "", _ATOM_NS) or "").strip()
                        for a in entry.findall("a:author", _ATOM_NS)
                    ]
                    doi = (entry.findtext("arxiv:doi", "", _ATOM_NS) or "").strip() or None
                    canon_id, base_id, ver = extract_canonical_identity(raw_id, doi=None)
                    if not base_id:
                        continue
                    pdf_url = f"https://arxiv.org/pdf/{base_id}v{ver}.pdf"
                    eprint_url = f"https://arxiv.org/e-print/{base_id}v{ver}"
                    items.append(
                        {
                            "item_id": canon_id,
                            "canonical_id": canon_id,
                            "arxiv_base_id": base_id,
                            "arxiv_version": ver,
                            "kind": "arxiv_latex",
                            "modality": "paper",
                            "source": "arxiv",
                            "title": title,
                            "abstract": summary[:2000],
                            "canonical_url": f"https://arxiv.org/abs/{base_id}v{ver}",
                            "download_url": eprint_url,
                            "fallback_pdf_url": pdf_url,
                            "published_date": published,
                            "raw_impact": 0.0,
                            "authors": authors[:8],
                            "doi": doi,
                            "extracted_links": self._extract_links_from_text(summary),
                        }
                    )
                self.store.record_source_activity("arxiv", calls_delta=1, status="ok")
            except Exception as exc:
                self.store.record_source_activity("arxiv", calls_delta=1, status="error", error=str(exc))
                self.store.log_event("WARNING", "source_error", "arxiv", f"arXiv query failed: {exc}", {"query": q})
        return items

    async def _fetch_openalex(
        self,
        client: httpx.AsyncClient,
        queries: list[str],
        *,
        seminal_backfill: bool,
        limit: int,
    ) -> list[dict[str, Any]]:
        api_key = get_secret("OPENALEX_API_KEY")
        if not api_key:
            self.store.record_source_activity(
                "openalex", calls_delta=0, status="degraded", error="OPENALEX_API_KEY not set (skipped to avoid $0.10 shared pool)"
            )
            self.store.log_event(
                "WARNING",
                "config_missing",
                "openalex",
                "OPENALEX_API_KEY is not configured; skipping OpenAlex until free key is added to .env",
            )
            return []

        spent = self.store.get_source_spend_today("openalex")
        if spent >= self.topic.limits.openalex_daily_budget_usd:
            self.store.record_source_activity(
                "openalex", calls_delta=0, status="budget_capped", error=f"Daily cap ${spent:.2f} reached"
            )
            self.store.log_event(
                "WARNING",
                "budget_cap",
                "openalex",
                f"OpenAlex daily budget guard triggered (${spent:.2f} >= ${self.topic.limits.openalex_daily_budget_usd:.2f})",
            )
            return []

        items: list[dict[str, Any]] = []
        now_utc = datetime.now(timezone.utc)
        since_date = (now_utc - timedelta(days=365 if not seminal_backfill else 3650)).strftime("%Y-%m-%d")
        today_date = now_utc.strftime("%Y-%m-%d")
        sort_param = "cited_by_count:desc" if seminal_backfill else "publication_date:desc"

        # Use title_and_abstract.search with quoted phrases (filter= is 10x cheaper than search=)
        # and cap to_publication_date at today UTC so future-dated publisher stubs never pollute results.
        for q in queries[:2]:
            phrases = [p.strip().strip('"') for p in re.split(r"\s+OR\s+|,", q) if p.strip()]
            primary = re.sub(r"[^A-Za-z0-9 \-]", " ", phrases[0] if phrases else q).strip()
            if not primary:
                continue
            try:
                params = {
                    "api_key": api_key,
                    "filter": (
                        f'title_and_abstract.search:"{primary}",'
                        f"from_publication_date:{since_date},"
                        f"to_publication_date:{today_date}"
                    ),
                    "sort": sort_param,
                    "per-page": min(100, max(25, limit)),
                    "select": "id,doi,title,publication_date,cited_by_count,open_access,primary_location,abstract_inverted_index,authorships",
                }
                resp = await client.get("https://api.openalex.org/works", params=params)
                resp.raise_for_status()
                # Track conservative $0.001 per filter+search call
                self.store.record_source_activity("openalex", calls_delta=1, spent_usd_delta=0.001, status="ok")
                data = resp.json()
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
                    authors = [
                        (a.get("author") or {}).get("display_name", "")
                        for a in (work.get("authorships") or [])[:8]
                    ]
                    items.append(
                        {
                            "item_id": canon_id,
                            "canonical_id": canon_id,
                            "arxiv_base_id": base_id,
                            "arxiv_version": ver,
                            "kind": "pdf" if pdf_url else "paper_meta",
                            "modality": "paper",
                            "source": "openalex",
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
            except Exception as exc:
                self.store.record_source_activity("openalex", calls_delta=1, status="error", error=str(exc))
                self.store.log_event("WARNING", "source_error", "openalex", f"OpenAlex query failed: {exc}", {"query": q})
        return items

    async def _fetch_semantic_scholar(
        self,
        client: httpx.AsyncClient,
        queries: list[str],
        *,
        limit: int,
    ) -> list[dict[str, Any]]:
        api_key = get_secret("S2_API_KEY")
        if not api_key:
            # S2 unauthenticated free pool is heavily rate-limited in 2026; skip quietly unless keyed
            return []
        items: list[dict[str, Any]] = []
        headers = {"x-api-key": api_key, "User-Agent": _USER_AGENT}
        for idx, q in enumerate(queries):
            if idx > 0:
                await asyncio.sleep(1.1)  # Strict 1 RPS cap
            try:
                resp = await client.get(
                    "https://api.semanticscholar.org/graph/v1/paper/search",
                    headers=headers,
                    params={
                        "query": q,
                        "limit": limit,
                        "fields": "title,abstract,url,year,publicationDate,citationCount,openAccessPdf,externalIds,authors",
                    },
                )
                resp.raise_for_status()
                self.store.record_source_activity("semantic_scholar", calls_delta=1, status="ok")
                for p in resp.json().get("data", []):
                    title = (p.get("title") or "").strip()
                    if not title:
                        continue
                    ext_ids = p.get("externalIds") or {}
                    arxiv_raw = ext_ids.get("ArXiv")
                    doi = ext_ids.get("DOI")
                    url = p.get("url") or (f"https://arxiv.org/abs/{arxiv_raw}" if arxiv_raw else "")
                    if not url:
                        continue
                    canon_id, base_id, ver = extract_canonical_identity(url, arxiv_id=arxiv_raw, doi=doi)
                    oa_pdf = (p.get("openAccessPdf") or {}).get("url")
                    items.append(
                        {
                            "item_id": canon_id,
                            "canonical_id": canon_id,
                            "arxiv_base_id": base_id,
                            "arxiv_version": ver,
                            "kind": "pdf" if oa_pdf else "paper_meta",
                            "modality": "paper",
                            "source": "semantic_scholar",
                            "title": title,
                            "abstract": (p.get("abstract") or "")[:2000],
                            "canonical_url": canonicalize_url(url),
                            "download_url": oa_pdf,
                            "published_date": p.get("publicationDate") or (str(p.get("year")) if p.get("year") else None),
                            "raw_impact": float(p.get("citationCount") or 0),
                            "authors": [a.get("name", "") for a in (p.get("authors") or [])[:8]],
                            "doi": doi,
                            "extracted_links": self._extract_links_from_text(p.get("abstract") or ""),
                        }
                    )
            except Exception as exc:
                self.store.record_source_activity("semantic_scholar", calls_delta=1, status="error", error=str(exc))
                self.store.log_event("WARNING", "source_error", "semantic_scholar", f"S2 query failed: {exc}")
        return items

    @staticmethod
    def _extract_links_from_text(text: str) -> list[str]:
        urls = re.findall(r"https?://[^\s\)\]>\"']+", text or "")
        return sorted({u.rstrip(".,;") for u in urls if any(k in u.lower() for k in ("github.com", "arxiv.org", "doi.org"))})[:10]
