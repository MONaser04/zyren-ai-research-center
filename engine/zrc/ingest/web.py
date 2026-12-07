"""Web page, technical blog, documentation, and online talk/article ingestion (`zrc ingest web`)."""

from __future__ import annotations

import html
import re
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Optional
from urllib.parse import urlparse

import httpx

from zrc.config import ZRCPaths
from zrc.storage.blobs import sha256_bytes, update_sources_lock, utc_now_iso
from zrc.storage.db import ZRCIndexDB, compute_normalized_content_hash


class _ReadableHTMLParser(HTMLParser):
    """Lightweight stdlib HTML-to-text extractor stripping scripts, styles, and nav boilerplate."""

    SKIP_TAGS = {"script", "style", "noscript", "svg", "iframe"}

    def __init__(self) -> None:
        super().__init__()
        self._skip_depth = 0
        self._in_title = False
        self.title_parts: list[str] = []
        self.blocks: list[str] = []
        self._cur: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, Optional[str]]]) -> None:
        t = tag.lower()
        if t in self.SKIP_TAGS:
            self._skip_depth += 1
        elif t == "title":
            self._in_title = True
        elif t in {"p", "div", "section", "article", "li", "h1", "h2", "h3", "h4", "pre", "tr", "br"}:
            self._flush()

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t in self.SKIP_TAGS and self._skip_depth > 0:
            self._skip_depth -= 1
        elif t == "title":
            self._in_title = False
        elif t in {"p", "div", "section", "article", "li", "h1", "h2", "h3", "h4", "pre", "tr"}:
            self._flush()

    def handle_data(self, data: str) -> None:
        if self._skip_depth > 0:
            return
        txt = html.unescape(data)
        if self._in_title:
            self.title_parts.append(txt.strip())
        else:
            self._cur.append(txt)

    def _flush(self) -> None:
        joined = re.sub(r"\s+", " ", "".join(self._cur)).strip()
        if joined:
            self.blocks.append(joined)
        self._cur = []

    def get_text(self) -> tuple[str, str]:
        self._flush()
        title = re.sub(r"\s+", " ", " ".join(self.title_parts)).strip()
        return title, "\n\n".join(self.blocks)


def _slugify(text: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", text.strip().lower()).strip("-")
    return slug[:48] or "web"


def _chunk_text(text: str, max_chars: int = 2400) -> list[dict[str, Any]]:
    paras = [p.strip() for p in text.split("\n\n") if p.strip()]
    chunks: list[dict[str, Any]] = []
    buf: list[str] = []
    cur_len = 0
    idx = 1
    for p in paras:
        if buf and cur_len + len(p) > max_chars:
            chunks.append(
                {
                    "location": f"sec:{idx}",
                    "heading": f"Section {idx}",
                    "content": "\n\n".join(buf),
                    "flags": ["WEB_ARCHIVE"],
                }
            )
            idx += 1
            buf = []
            cur_len = 0
        buf.append(p)
        cur_len += len(p)
    if buf:
        chunks.append(
            {
                "location": f"sec:{idx}",
                "heading": f"Section {idx}",
                "content": "\n\n".join(buf),
                "flags": ["WEB_ARCHIVE"],
            }
        )
    return chunks


def ingest_web(
    paths: ZRCPaths,
    db: ZRCIndexDB,
    url: str,
    title: Optional[str] = None,
    raw_html: Optional[str] = None,
    notes: str = "",
    force: bool = False,
) -> dict[str, Any]:
    """
    Archive and index any web page, blog post, documentation page, or online talk link
    into .zrc/blobs/web/ and SQLite FTS5 with smart content-hash deduplication.
    """
    if raw_html is None:
        with httpx.Client(timeout=30.0, follow_redirects=True) as client:
            resp = client.get(url, headers={"User-Agent": "ZRC/1.0 (+research-harness)"})
            resp.raise_for_status()
            raw_html = resp.text

    raw_bytes = raw_html.encode("utf-8", errors="replace")
    digest = sha256_bytes(raw_bytes)

    parser = _ReadableHTMLParser()
    parser.feed(raw_html)
    parsed_title, extracted_text = parser.get_text()

    if notes.strip():
        extracted_text = f"[RESEARCH_NOTES]\n{notes.strip()}\n\n{extracted_text}".strip()

    content_hash = compute_normalized_content_hash(extracted_text)
    if not force:
        dup = db.find_duplicate(file_sha256=digest, content_sha256=content_hash)
        if dup:
            return {
                "status": "SKIPPED_DUPLICATE",
                "match_type": dup["match_type"],
                "existing_source_id": dup["source_id"],
                "existing_title": dup["title"],
                "url": url,
            }

    parsed_url = urlparse(url)
    final_title = title or parsed_title or f"{parsed_url.netloc}{parsed_url.path}"
    sid = f"web:{_slugify(final_title)}-{digest[:8]}"

    blob_dir = paths.blobs / "web"
    blob_dir.mkdir(parents=True, exist_ok=True)
    blob_path = blob_dir / f"{digest}.html"
    if not blob_path.exists():
        blob_path.write_bytes(raw_bytes)

    chunks = _chunk_text(extracted_text or f"Archived URL: {url}")
    rel_blob = str(blob_path.relative_to(paths.root)).replace("\\", "/")
    n_chunks = db.upsert_source(
        source_id=sid,
        kind="web",
        title=final_title,
        sha256=digest,
        content_sha256=content_hash,
        blob_path=rel_blob,
        ingested_at=utc_now_iso(),
        chunks=chunks,
        toc=[{"level": 1, "title": c["heading"], "location": c["location"]} for c in chunks[:20]],
        metadata={"url": url, "domain": parsed_url.netloc},
    )
    update_sources_lock(
        paths,
        source_id=sid,
        kind="web",
        title=final_title,
        sha256=digest,
        origin=url,
        rel_blob=rel_blob,
    )
    return {
        "status": "INGESTED",
        "source_id": sid,
        "kind": "web",
        "title": final_title,
        "url": url,
        "chunks": n_chunks,
        "sha256": digest,
    }
