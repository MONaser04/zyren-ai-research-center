"""Web page, technical blog, documentation, and online talk/article ingestion (`zrc ingest web`).

Hardened by ZRC Vault Hygiene Shield:
- SSRF guard blocking private/loopback/link-local hosts
- Streaming download size caps
- Magic-byte binary firewall (never trusts Content-Type or URL extension)
- Automatic safe routing of real PDF URLs -> `ingest_pdf` with SHA-256 & content deduplication
- Bot-wall / empty page rejection and strictly bounded FTS5 chunking
"""

from __future__ import annotations

import html
import re
import tempfile
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Optional
from urllib.parse import unquote, urlparse

import httpx

from zrc.config import ZRCPaths
from zrc.storage.blobs import sha256_bytes, update_sources_lock, utc_now_iso
from zrc.storage.db import ZRCIndexDB, compute_normalized_content_hash
from zrc.storage.hygiene import (
    MAX_ROUTED_PDF_BYTES,
    MAX_WEB_DOWNLOAD_BYTES,
    ContentHygieneError,
    check_bot_block_or_empty_web,
    chunk_text_bounded,
    detect_magic_format,
    validate_and_sanitize_text,
    validate_pdf_bytes,
    validate_public_http_url,
)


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
    return chunk_text_bounded(
        text,
        max_chars=max_chars,
        location_prefix="sec",
        heading_prefix="Section",
        base_flags=["WEB_ARCHIVE"],
    )


def _download_bounded(url: str) -> tuple[bytes, str, str]:
    """Stream-download a URL with SSRF validation and strict byte caps."""
    validate_public_http_url(url)
    buf = bytearray()
    content_type = ""
    final_url = url
    with httpx.Client(timeout=30.0, follow_redirects=True) as client:
        with client.stream(
            "GET",
            url,
            headers={"User-Agent": "ZRC/1.0 (+research-harness)"},
        ) as resp:
            resp.raise_for_status()
            final_url = str(resp.url)
            if final_url != url:
                validate_public_http_url(final_url)
            content_type = (resp.headers.get("content-type") or "").split(";")[0].strip().lower()
            is_pdf_hint = content_type == "application/pdf" or urlparse(final_url).path.lower().endswith(".pdf")
            cap = MAX_ROUTED_PDF_BYTES if is_pdf_hint else MAX_WEB_DOWNLOAD_BYTES

            for chunk in resp.iter_bytes(chunk_size=65536):
                buf.extend(chunk)
                if len(buf) <= 64 and not is_pdf_hint and detect_magic_format(bytes(buf)) == "pdf":
                    is_pdf_hint = True
                    cap = MAX_ROUTED_PDF_BYTES
                if len(buf) > cap:
                    raise ContentHygieneError(
                        f"Download exceeded safety cap ({cap // (1024 * 1024)} MB) for {final_url}",
                        code="DOWNLOAD_TOO_LARGE",
                    )
    return bytes(buf), content_type, final_url


def _route_pdf_bytes_to_pdf_ingestor(
    paths: ZRCPaths,
    db: ZRCIndexDB,
    raw_bytes: bytes,
    url: str,
    title: Optional[str],
    force: bool,
) -> dict[str, Any]:
    """Safely route a PDF served from a web URL into `ingest_pdf` with full deduplication."""
    from zrc.ingest.pdf import ingest_pdf

    validate_pdf_bytes(raw_bytes)
    digest = sha256_bytes(raw_bytes)
    if not force:
        dup = db.find_duplicate(file_sha256=digest)
        if dup:
            return {
                "status": "SKIPPED_DUPLICATE",
                "routed_from": "web",
                "detected_format": "pdf",
                "match_type": dup["match_type"],
                "existing_source_id": dup["source_id"],
                "existing_title": dup["title"],
                "url": url,
            }

    url_stem = Path(unquote(urlparse(url).path)).stem or "downloaded-paper"
    doc_title = title or url_stem
    safe_name = f"{_slugify(doc_title)}.pdf"
    with tempfile.TemporaryDirectory(prefix="zrc_pdf_route_") as td:
        tmp_pdf = Path(td) / safe_name
        tmp_pdf.write_bytes(raw_bytes)
        info = ingest_pdf(paths, db, pdf_path=tmp_pdf, title=doc_title, origin_override=url)

    # Tier-2 normalized content dedup check (catches identical PDF re-compressed/re-exported)
    if not force and "source_id" in info:
        src = db.get_source(info["source_id"])
        if src and src.get("content_sha256"):
            with db.connect() as conn:
                earlier = conn.execute(
                    """
                    SELECT source_id, title FROM sources
                    WHERE content_sha256 = ? AND source_id != ?
                    ORDER BY ingested_at ASC LIMIT 1
                    """,
                    (src["content_sha256"], info["source_id"]),
                ).fetchone()
                if earlier:
                    from zrc.storage.blobs import remove_from_sources_lock

                    db.delete_source(info["source_id"])
                    remove_from_sources_lock(paths, info["source_id"])
                    return {
                        "status": "SKIPPED_DUPLICATE",
                        "routed_from": "web",
                        "detected_format": "pdf",
                        "match_type": "normalized_content_sha256",
                        "existing_source_id": earlier["source_id"],
                        "existing_title": earlier["title"],
                        "url": url,
                    }

    return {"status": "ROUTED_TO_PDF", "url": url, **info}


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
    into .zrc/blobs/web/ and SQLite FTS5 with hygiene protection & automatic PDF routing.
    """
    content_type = "text/html"
    final_url = url
    if raw_html is None:
        raw_bytes, content_type, final_url = _download_bounded(url)
        magic = detect_magic_format(raw_bytes)
        if magic == "pdf" or (content_type == "application/pdf" and magic == "pdf"):
            return _route_pdf_bytes_to_pdf_ingestor(
                paths, db, raw_bytes=raw_bytes, url=final_url, title=title, force=force
            )
        if magic is not None:
            raise ContentHygieneError(
                f"Refusing to archive non-text binary ({magic}, content-type={content_type!r}) as web HTML: {final_url}",
                code="REJECTED_NON_TEXT_BINARY",
            )
        if b"\x00" in raw_bytes[:65536]:
            raise ContentHygieneError(
                f"Binary null bytes detected in HTTP response ({content_type!r}); refusing web ingest: {final_url}",
                code="REJECTED_NON_TEXT_BINARY",
            )
        raw_html = raw_bytes.decode("utf-8", errors="replace")
    else:
        raw_bytes = raw_html.encode("utf-8", errors="replace")
        if detect_magic_format(raw_bytes) == "pdf":
            raise ContentHygieneError(
                "Raw PDF data passed to `ingest_web`; use `zrc ingest pdf` or `zrc ingest auto`.",
                code="PDF_BINARY_IN_TEXT",
            )

    # Validate raw HTML decoding did not produce UTF-8 binary corruption
    validate_and_sanitize_text(raw_html[:200_000], kind="web", allow_large=True)

    digest = sha256_bytes(raw_bytes)
    parser = _ReadableHTMLParser()
    parser.feed(raw_html)
    parsed_title, extracted_text = parser.get_text()

    # Reject empty / Cloudflare / CAPTCHA / 403 error interstitials on live fetches
    if not url.startswith("file://"):
        check_bot_block_or_empty_web(extracted_text, title=title or parsed_title, notes=notes)

    if notes.strip():
        extracted_text = f"[RESEARCH_NOTES]\n{notes.strip()}\n\n{extracted_text}".strip()

    sanitized = validate_and_sanitize_text(extracted_text, kind="web", allow_large=True)
    extracted_text = sanitized.text

    content_hash = compute_normalized_content_hash(extracted_text)
    if not force:
        dup = db.find_duplicate(file_sha256=digest, content_sha256=content_hash)
        if dup:
            return {
                "status": "SKIPPED_DUPLICATE",
                "match_type": dup["match_type"],
                "existing_source_id": dup["source_id"],
                "existing_title": dup["title"],
                "url": final_url,
            }

    parsed_url = urlparse(final_url)
    final_title = title or parsed_title or f"{parsed_url.netloc}{parsed_url.path}"
    sid = f"web:{_slugify(final_title)}-{digest[:8]}"

    chunks = _chunk_text(extracted_text or f"Archived URL: {final_url}")
    if sanitized.extra_flags:
        for ch in chunks:
            ch["flags"] = list(dict.fromkeys([*ch["flags"], *sanitized.extra_flags]))

    blob_dir = paths.blobs / "web"
    blob_dir.mkdir(parents=True, exist_ok=True)
    blob_path = blob_dir / f"{digest}.html"
    rel_blob = str(blob_path.relative_to(paths.root)).replace("\\", "/")

    # Validate and write to DB first; only persist blob after DB hygiene check passes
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
        metadata={"url": final_url, "domain": parsed_url.netloc, "content_type": content_type},
    )
    if not blob_path.exists():
        blob_path.write_bytes(raw_bytes)

    update_sources_lock(
        paths,
        source_id=sid,
        kind="web",
        title=final_title,
        sha256=digest,
        origin=final_url,
        rel_blob=rel_blob,
    )
    return {
        "status": "INGESTED",
        "source_id": sid,
        "kind": "web",
        "title": final_title,
        "url": final_url,
        "chunks": n_chunks,
        "sha256": digest,
        "hygiene_flags": sanitized.extra_flags,
    }
