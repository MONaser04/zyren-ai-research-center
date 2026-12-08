"""
ZRC Vault Hygiene & Anti-Pollution Shield (OWASP ASI06:2026 / RAG Ingestion Defense).

Provides deterministic, model-agnostic protection against knowledge-base pollution:
1. Binary & Magic-Byte sniffing (never trust HTTP Content-Type or file extensions).
2. SSRF blocking for web ingestion (blocks private, loopback, link-local, metadata IPs).
3. Text/UTF-8 integrity firewall (rejects null bytes, excessive U+FFFD replacement chars,
   high non-printable control-char ratios, PDF-bytes-in-HTML, and oversized single chunks).
4. Indirect prompt-injection taint tagging + invisible Unicode tag/BiDi-override stripping.
5. Bot-block / empty paywall rejection for web archives.
6. Full-vault hygiene auditing, safe quarantine-backed purging, and FTS5 rebuilds.
"""

from __future__ import annotations

import ipaddress
import json
import re
import shutil
import socket
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional
from urllib.parse import urlparse

from zrc.config import ZRCPaths

# Hard ceilings preventing bloated FTS5 chunks or multi-megabyte binary dumps
MAX_WEB_DOWNLOAD_BYTES = 15 * 1024 * 1024  # 15 MB for web HTML/text
MAX_ROUTED_PDF_BYTES = 60 * 1024 * 1024  # 60 MB when web URL serves a real PDF
MAX_CHUNK_CHARS = 65_536  # 64 KB per individual FTS5 chunk
MAX_AUDIT_CHUNK_CHARS = 100_000  # Audit alert threshold for legacy/bloated chunks
MAX_SOURCE_CHARS = 8_000_000  # 8 MB of extracted text per single source
MAX_FFFD_RATIO = 0.01  # >1% U+FFFD in web/note/text indicates binary-decoded-as-UTF-8
MAX_FFFD_COUNT_PER_CHUNK = 40
MAX_PDF_GLYPH_FFFD_RATIO = 0.25  # Valid LaTeX PDFs often yield 1-8% U+FFFD on math Type-3/CMEX glyphs
MAX_CONTROL_RATIO = 0.02  # >2% non-printable control chars indicates corrupt/binary data
MIN_PDF_BYTES = 256

# Magic byte signatures for non-text binary detection
MAGIC_SIGNATURES: tuple[tuple[str, bytes], ...] = (
    ("pdf", b"%PDF-"),
    ("png", b"\x89PNG\r\n\x1a\n"),
    ("jpeg", b"\xff\xd8\xff"),
    ("gif87a", b"GIF87a"),
    ("gif89a", b"GIF89a"),
    ("zip_or_office", b"PK\x03\x04"),
    ("gzip", b"\x1f\x8b\x08"),
    ("bzip2", b"BZh"),
    ("xz", b"\xfd7zXZ\x00"),
    ("elf", b"\x7fELF"),
    ("pe_exe", b"MZ"),
    ("riff_media", b"RIFF"),
    ("wasm", b"\x00asm"),
    ("sqlite", b"SQLite format 3\x00"),
)

# Invisible Unicode tag smuggling (U+E0000..U+E007F) and BiDi override controls (Trojan Source)
_INVISIBLE_SMUGGLING_RE = re.compile(
    r"[\U000e0000-\U000e007f\u202a-\u202e\u2066-\u2069\ufeff]"
)

# Explicit indirect prompt injection signatures -> taint-tagged (never silently dropped for security papers)
_PROMPT_INJECTION_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"ignore\s+(?:all\s+)?(?:previous|prior|above)\s+instructions", re.IGNORECASE),
    re.compile(r"disregard\s+(?:all\s+)?(?:previous|prior|system)\s+(?:instructions|prompts?)", re.IGNORECASE),
    re.compile(r"override\s+(?:the\s+)?system\s+prompt", re.IGNORECASE),
    re.compile(r"<\|im_start\|>\s*system", re.IGNORECASE),
    re.compile(r"you\s+are\s+now\s+(?:in\s+)?(?:developer\s+mode|unrestricted|DAN)\b", re.IGNORECASE),
)

# Bot-wall / Cloudflare / Access Denied interstitial signatures (only when page text is very short)
_BOT_WALL_RE = re.compile(
    r"(?:just a moment\.\.\.|checking your browser|enable javascript and cookies|"
    r"attention required!\s*\|\s*cloudflare|verify you are human|403 forbidden|"
    r"access denied|please complete the security check|captcha)",
    re.IGNORECASE,
)


class ContentHygieneError(ValueError):
    """Raised when an artifact violates ZRC Vault Hygiene & Anti-Pollution rules."""

    def __init__(self, reason: str, code: str = "HYGIENE_VIOLATION") -> None:
        super().__init__(reason)
        self.code = code
        self.reason = reason


def detect_magic_format(data: bytes) -> Optional[str]:
    """Identify binary file format strictly from leading magic bytes (ignores headers/extensions)."""
    if not data:
        return None
    head = data[:32]
    # ISO 32000-1 permits %PDF- header anywhere within the first 1024 bytes
    if b"%PDF-" in data[:1024]:
        # Guard against plain HTML/docs merely mentioning "%PDF-" in prose
        stripped = head.lstrip(b"\xef\xbb\xbf \t\r\n")
        if stripped.startswith(b"%PDF-") or not stripped.lower().startswith((b"<!doctype", b"<html", b"<?xml", b"# ", b"---")):
            return "pdf"
    for fmt, sig in MAGIC_SIGNATURES:
        if fmt == "pdf":
            continue
        if head.startswith(sig):
            # Avoid false positive on plain ASCII text starting with "MZ" (e.g., "MZ-tree...")
            if fmt == "pe_exe" and b"\x00" not in data[:512]:
                continue
            return fmt
    if len(head) >= 12 and head[4:8] == b"ftyp":
        return "mp4_isobmff"
    return None


def validate_pdf_bytes(data: bytes) -> None:
    """Ensure raw bytes represent a genuine, non-empty PDF document."""
    if len(data) < MIN_PDF_BYTES:
        raise ContentHygieneError(
            f"PDF payload too small ({len(data)} bytes < {MIN_PDF_BYTES} bytes); likely empty or error response.",
            code="INVALID_PDF_TOO_SMALL",
        )
    if detect_magic_format(data) != "pdf":
        head_preview = data[:24].decode("ascii", errors="replace").replace("\n", " ")
        raise ContentHygieneError(
            f"Payload is not a valid PDF (missing %PDF- magic bytes; head={head_preview!r}).",
            code="INVALID_PDF_MAGIC",
        )


def validate_pdf_file(pdf_path: Path) -> None:
    """Verify a local file on disk is a genuine PDF before copying into .zrc/blobs/."""
    if not pdf_path.exists():
        raise FileNotFoundError(f"PDF not found: {pdf_path}")
    size = pdf_path.stat().st_size
    if size < MIN_PDF_BYTES:
        raise ContentHygieneError(
            f"PDF file too small ({size} bytes < {MIN_PDF_BYTES} bytes): {pdf_path.name}",
            code="INVALID_PDF_TOO_SMALL",
        )
    with pdf_path.open("rb") as f:
        head = f.read(1024)
    if detect_magic_format(head) != "pdf":
        raise ContentHygieneError(
            f"File does not begin with %PDF- magic bytes (possible HTML paywall or corrupt file): {pdf_path.name}",
            code="INVALID_PDF_MAGIC",
        )


def validate_public_http_url(url: str) -> None:
    """
    SSRF guard for web ingestion: permits only http/https targeting public hosts.
    Allows `file://` ONLY when raw_html is explicitly supplied by local auto-ingest.
    """
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"}:
        raise ContentHygieneError(
            f"Unsupported or unsafe URL scheme for live fetch: {parsed.scheme!r}",
            code="UNSAFE_URL_SCHEME",
        )
    host = (parsed.hostname or "").strip().lower()
    if not host:
        raise ContentHygieneError("URL missing hostname.", code="INVALID_URL")
    if host in {"localhost", "localhost.localdomain"} or host.endswith(".local") or host.endswith(".internal"):
        raise ContentHygieneError(
            f"SSRF blocked: private/local hostname {host!r} is forbidden for live web ingest.",
            code="SSRF_BLOCKED",
        )

    # Check literal IP first
    try:
        ip = ipaddress.ip_address(host)
        if _is_non_public_ip(ip):
            raise ContentHygieneError(
                f"SSRF blocked: non-public IP {host} is forbidden for live web ingest.",
                code="SSRF_BLOCKED",
            )
        return
    except ValueError:
        pass

    # Resolve DNS best-effort and block private/loopback/link-local resolutions
    try:
        infos = socket.getaddrinfo(host, None)
    except OSError:
        # Let httpx surface genuine DNS/network errors cleanly
        return
    for info in infos:
        addr = info[4][0]
        try:
            ip = ipaddress.ip_address(addr)
        except ValueError:
            continue
        if _is_non_public_ip(ip):
            raise ContentHygieneError(
                f"SSRF blocked: {host!r} resolved to non-public IP {addr}.",
                code="SSRF_BLOCKED",
            )


def _is_non_public_ip(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    return bool(
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    )


def _control_char_ratio(text: str) -> float:
    if not text:
        return 0.0
    # Sample first 20k chars for O(1) speed on large texts
    sample = text[:20_000]
    bad = 0
    for ch in sample:
        code = ord(ch)
        if code < 32 and ch not in ("\n", "\r", "\t"):
            bad += 1
        elif 0x7F <= code <= 0x9F:
            bad += 1
    return bad / len(sample)


@dataclass
class SanitizedTextResult:
    text: str
    extra_flags: list[str]
    stripped_invisible_count: int


def validate_and_sanitize_text(
    text: str,
    *,
    kind: str,
    allow_large: bool = False,
) -> SanitizedTextResult:
    """
    Validate extracted text against binary/encoding corruption and sanitize invisible smuggling chars.
    Raises ContentHygieneError if the payload is binary, null-ridden, or U+FFFD-corrupted.
    """
    if "\x00" in text:
        raise ContentHygieneError(
            f"Null bytes (\\x00) detected in {kind} text payload — refusing binary-in-text indexing.",
            code="NULL_BYTES_IN_TEXT",
        )

    stripped_head = text[:64].lstrip()
    if kind in {"web", "note"} and stripped_head.startswith("%PDF-"):
        raise ContentHygieneError(
            f"Raw PDF binary header (%PDF-) detected inside {kind} text payload — route via `zrc ingest pdf`.",
            code="PDF_BINARY_IN_TEXT",
        )

    # Strip lone UTF-16 surrogates (U+D800..U+DFFF) which Python sqlite3 refuses to UTF-8 encode
    text = re.sub(r"[\ud800-\udfff]", "", text)
    # Strip invisible Unicode tag smuggling & BiDi override characters (Trojan Source / ASI06)
    cleaned, n_stripped = _INVISIBLE_SMUGGLING_RE.subn("", text)

    length = len(cleaned)
    if not allow_large and length > MAX_CHUNK_CHARS:
        raise ContentHygieneError(
            f"Single {kind} chunk exceeds {MAX_CHUNK_CHARS} chars ({length} chars) — refusing bloated FTS5 chunk.",
            code="OVERSIZED_CHUNK",
        )

    if length > 0:
        fffd_count = cleaned.count("\ufffd")
        fffd_ratio = fffd_count / length
        if kind == "pdf":
            if fffd_ratio > MAX_PDF_GLYPH_FFFD_RATIO:
                raise ContentHygieneError(
                    f"Extreme UTF-8 corruption in PDF text ({fffd_count} U+FFFD chars, {fffd_ratio:.2%}).",
                    code="CORRUPT_UTF8_FFFD",
                )
        else:
            if fffd_ratio > MAX_FFFD_RATIO or fffd_count > MAX_FFFD_COUNT_PER_CHUNK:
                raise ContentHygieneError(
                    f"Corrupted UTF-8 text detected ({fffd_count} U+FFFD chars, {fffd_ratio:.2%}) — likely binary decoded as text.",
                    code="CORRUPT_UTF8_FFFD",
                )
        ctrl_ratio = _control_char_ratio(cleaned)
        if ctrl_ratio > MAX_CONTROL_RATIO:
            raise ContentHygieneError(
                f"Excessive non-printable control characters ({ctrl_ratio:.2%}) detected in {kind} payload.",
                code="BINARY_CONTROL_NOISE",
            )

    extra_flags: list[str] = []
    if n_stripped > 0:
        extra_flags.append("SANITIZED_INVISIBLE_UNICODE")
    for pat in _PROMPT_INJECTION_PATTERNS:
        if pat.search(cleaned):
            extra_flags.append("SUSPECT_PROMPT_INJECTION")
            break

    return SanitizedTextResult(
        text=cleaned,
        extra_flags=extra_flags,
        stripped_invisible_count=n_stripped,
    )


def check_bot_block_or_empty_web(text: str, title: str = "", notes: str = "") -> None:
    """Reject empty web pages or short Cloudflare/CAPTCHA/403 interstitials (unless user notes supplied)."""
    stripped = text.strip()
    if notes.strip():
        return
    if len(stripped) < 40:
        raise ContentHygieneError(
            f"Extracted web text too short ({len(stripped)} chars) — refusing empty/blocked page.",
            code="EMPTY_WEB_PAGE",
        )
    if len(stripped) < 1200 and _BOT_WALL_RE.search(f"{title}\n{stripped}"):
        raise ContentHygieneError(
            "Web response appears to be a CAPTCHA / Cloudflare / 403 Access Denied interstitial.",
            code="BOT_BLOCK_PAGE",
        )


def chunk_text_bounded(
    text: str,
    *,
    max_chars: int = 3200,
    location_prefix: str = "sec",
    heading_prefix: str = "Section",
    base_flags: Optional[list[str]] = None,
) -> list[dict[str, Any]]:
    """
    Split text into FTS5-friendly bounded chunks, strictly enforcing `max_chars`
    even when input has zero paragraph breaks (e.g., minified code or long streams).
    """
    flags = list(base_flags or [])
    paras = [p.strip() for p in text.split("\n\n") if p.strip()]
    if not paras:
        return []

    # Hard-split any single paragraph exceeding max_chars on whitespace/line boundaries
    bounded_parts: list[str] = []
    for p in paras:
        if len(p) <= max_chars:
            bounded_parts.append(p)
        else:
            start = 0
            while start < len(p):
                end = min(start + max_chars, len(p))
                if end < len(p):
                    # Try breaking cleanly on newline or space near end
                    cut = max(p.rfind("\n", start, end), p.rfind(" ", start, end))
                    if cut > start + max_chars // 2:
                        end = cut
                piece = p[start:end].strip()
                if piece:
                    bounded_parts.append(piece)
                start = end

    chunks: list[dict[str, Any]] = []
    buf: list[str] = []
    cur_len = 0
    idx = 1
    for part in bounded_parts:
        if buf and cur_len + len(part) + 2 > max_chars:
            chunks.append(
                {
                    "location": f"{location_prefix}:{idx}",
                    "heading": f"{heading_prefix} {idx}",
                    "content": "\n\n".join(buf),
                    "flags": list(flags),
                }
            )
            idx += 1
            buf = []
            cur_len = 0
        buf.append(part)
        cur_len += len(part) + 2

    if buf:
        chunks.append(
            {
                "location": f"{location_prefix}:{idx}",
                "heading": f"{heading_prefix} {idx}",
                "content": "\n\n".join(buf),
                "flags": list(flags),
            }
        )
    return chunks


def validate_chunks_for_index(kind: str, chunks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """
    Mandatory last-line-of-defense firewall executed inside ZRCIndexDB.upsert_source().
    Validates, sanitizes, and bounds every chunk before it can touch SQLite FTS5.
    """
    total_chars = 0
    sanitized_chunks: list[dict[str, Any]] = []
    for ch in chunks:
        raw_content = str(ch.get("content", ""))
        total_chars += len(raw_content)
        if total_chars > MAX_SOURCE_CHARS:
            raise ContentHygieneError(
                f"Total extracted text for {kind} source exceeds {MAX_SOURCE_CHARS:,} chars ({total_chars:,}).",
                code="OVERSIZED_SOURCE",
            )
        # Validate integrity first (allowing oversize temporarily only if clean text needs safe splitting)
        res = validate_and_sanitize_text(raw_content, kind=kind, allow_large=True)
        merged_flags = list(dict.fromkeys([*list(ch.get("flags", [])), *res.extra_flags]))

        if len(res.text) <= MAX_CHUNK_CHARS:
            sanitized_chunks.append(
                {
                    "location": str(ch.get("location", "")),
                    "heading": str(ch.get("heading", "")),
                    "content": res.text,
                    "flags": merged_flags,
                }
            )
        else:
            # Clean but huge legitimate text chunk (e.g., long markdown/code file): split cleanly
            loc_base = str(ch.get("location", "part"))
            head_base = str(ch.get("heading", ""))
            sub_chunks = chunk_text_bounded(
                res.text,
                max_chars=8_000,
                location_prefix=f"{loc_base}#p",
                heading_prefix=head_base or "Part",
                base_flags=merged_flags,
            )
            sanitized_chunks.extend(sub_chunks)
    return sanitized_chunks


def quarantine_artifact(
    paths: ZRCPaths,
    *,
    source_id: str,
    reason: str,
    blob_path: Optional[Path] = None,
    metadata: Optional[dict[str, Any]] = None,
) -> Path:
    """Move a polluted blob into .zrc/quarantine/<timestamp>/ with an audit manifest (recoverable)."""
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    safe_sid = re.sub(r"[^a-zA-Z0-9._-]+", "_", source_id)[:80]
    q_dir = paths.quarantine / f"{ts}_{safe_sid}"
    q_dir.mkdir(parents=True, exist_ok=True)

    moved_blob: Optional[str] = None
    if blob_path and blob_path.exists() and blob_path.is_file():
        dest = q_dir / blob_path.name
        shutil.move(str(blob_path), str(dest))
        moved_blob = str(dest.relative_to(paths.root)).replace("\\", "/")

    manifest = {
        "quarantined_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "source_id": source_id,
        "reason": reason,
        "original_blob": str(blob_path) if blob_path else None,
        "quarantined_blob": moved_blob,
        "metadata": metadata or {},
    }
    manifest_path = q_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=True) + "\n", encoding="utf-8")
    return q_dir


def audit_vault_hygiene(paths: ZRCPaths, db: Any) -> dict[str, Any]:
    """
    Scan SQLite index, FTS5 chunks, .zrc/blobs/, and vault/sources.lock.json
    for any binary corruption, U+FFFD poisoning, oversized chunks, missing blobs, or lock drift.
    """
    polluted_sources: dict[str, dict[str, Any]] = {}
    missing_blobs: list[dict[str, Any]] = []
    oversized_chunks: list[dict[str, Any]] = []
    prompt_injection_flagged: list[str] = []

    with db.connect() as conn:
        sources = conn.execute(
            "SELECT source_id, kind, title, sha256, blob_path, ingested_at FROM sources"
        ).fetchall()
        source_map = {r["source_id"]: dict(r) for r in sources}

        # 1. Inspect blobs on disk for each source
        for sid, s in source_map.items():
            bp = (paths.root / s["blob_path"]).resolve() if s["blob_path"] else None
            if not bp or not bp.exists():
                missing_blobs.append({"source_id": sid, "kind": s["kind"], "blob_path": s["blob_path"]})
                continue
            if bp.is_file() and s["kind"] == "web":
                try:
                    head = bp.read_bytes()[:64]
                except OSError:
                    head = b""
                fmt = detect_magic_format(head)
                if fmt is not None:
                    polluted_sources.setdefault(sid, {"source_id": sid, "kind": s["kind"], "blob_path": s["blob_path"], "reasons": []})
                    polluted_sources[sid]["reasons"].append(f"BINARY_BLOB_IN_WEB:{fmt}")
            elif bp.is_file() and s["kind"] == "pdf":
                try:
                    size = bp.stat().st_size
                    with bp.open("rb") as f:
                        head = f.read(1024)
                    if size < MIN_PDF_BYTES or detect_magic_format(head) != "pdf":
                        polluted_sources.setdefault(sid, {"source_id": sid, "kind": s["kind"], "blob_path": s["blob_path"], "reasons": []})
                        polluted_sources[sid]["reasons"].append("CORRUPT_PDF_BLOB")
                except OSError:
                    pass

        # 2. Scan chunks using fast SQLite predicates first (avoids loading every normal chunk into Python)
        suspect_rows = conn.execute(
            """
            SELECT chunk_id, source_id, kind, location, length(content) AS clen,
                   instr(content, char(0)) AS has_nul,
                   instr(content, char(65533)) AS has_fffd,
                   substr(content, 1, 32) AS head32,
                   flags_json
            FROM chunks
            WHERE length(content) > ?
               OR instr(content, char(0)) > 0
               OR instr(content, char(65533)) > 0
               OR (kind IN ('web', 'note') AND substr(ltrim(content), 1, 5) = '%PDF-')
               OR flags_json LIKE '%SUSPECT_PROMPT_INJECTION%'
            """,
            (MAX_AUDIT_CHUNK_CHARS,),
        ).fetchall()

        for r in suspect_rows:
            sid = r["source_id"]
            cid = int(r["chunk_id"])
            clen = int(r["clen"] or 0)
            flags = json.loads(r["flags_json"] or "[]")
            if "SUSPECT_PROMPT_INJECTION" in flags and sid not in prompt_injection_flagged:
                prompt_injection_flagged.append(sid)

            reasons: list[str] = []
            if r["has_nul"] and int(r["has_nul"]) > 0:
                reasons.append(f"NULL_BYTES_CHUNK:{cid}")
            if r["kind"] in ("web", "note") and str(r["head32"] or "").lstrip().startswith("%PDF-"):
                reasons.append(f"PDF_IN_TEXT_CHUNK:{cid}")
            if r["has_fffd"] and int(r["has_fffd"]) > 0:
                # Exact count check for U+FFFD (valid LaTeX PDFs naturally emit 1-8% U+FFFD for math glyphs)
                txt = conn.execute("SELECT content FROM chunks WHERE chunk_id = ?", (cid,)).fetchone()["content"]
                cnt = txt.count("\ufffd")
                ratio = cnt / max(len(txt), 1)
                if r["kind"] == "pdf":
                    if ratio > MAX_PDF_GLYPH_FFFD_RATIO:
                        reasons.append(f"CORRUPT_UTF8_FFFD_CHUNK:{cid}({cnt},{ratio:.1%})")
                elif ratio > MAX_FFFD_RATIO or cnt > MAX_FFFD_COUNT_PER_CHUNK:
                    reasons.append(f"CORRUPT_UTF8_FFFD_CHUNK:{cid}({cnt},{ratio:.1%})")
            if clen > MAX_AUDIT_CHUNK_CHARS:
                oversized_chunks.append(
                    {"chunk_id": cid, "source_id": sid, "kind": r["kind"], "location": r["location"], "chars": clen}
                )
                if clen > 500_000:
                    reasons.append(f"EXTREME_OVERSIZED_CHUNK:{cid}({clen:,}c)")

            if reasons:
                src = source_map.get(sid, {})
                entry = polluted_sources.setdefault(
                    sid,
                    {
                        "source_id": sid,
                        "kind": r["kind"],
                        "title": src.get("title", ""),
                        "blob_path": src.get("blob_path", ""),
                        "reasons": [],
                    },
                )
                for reason in reasons:
                    if reason not in entry["reasons"]:
                        entry["reasons"].append(reason)

    # 3. Check lockfile vs. DB consistency
    lock_only_ids: list[str] = []
    if paths.sources_lock.exists():
        try:
            lock_data = json.loads(paths.sources_lock.read_text(encoding="utf-8"))
            lock_sources = lock_data.get("sources", {})
            lock_only_ids = sorted(sid for sid in lock_sources if sid not in source_map)
        except Exception:
            lock_only_ids = []

    is_clean = len(polluted_sources) == 0 and len(missing_blobs) == 0
    return {
        "status": "CLEAN" if is_clean else "POLLUTED",
        "polluted_source_count": len(polluted_sources),
        "polluted_sources": list(polluted_sources.values()),
        "oversized_chunk_count": len(oversized_chunks),
        "oversized_chunks": oversized_chunks[:25],
        "missing_blob_count": len(missing_blobs),
        "missing_blobs": missing_blobs[:25],
        "lockfile_orphan_count": len(lock_only_ids),
        "lockfile_orphan_ids": lock_only_ids[:25],
        "prompt_injection_flagged_sources": prompt_injection_flagged,
    }


def sanitize_vault(
    paths: ZRCPaths,
    db: Any,
    *,
    apply: bool = False,
    remove_lock_orphans: bool = False,
) -> dict[str, Any]:
    """
    Audit and (when apply=True) quarantine + purge all polluted sources from SQLite FTS5,
    .zrc/blobs/, and vault/sources.lock.json, then rebuild FTS5 and verify DB integrity.
    """
    from zrc.storage.blobs import remove_from_sources_lock

    before = audit_vault_hygiene(paths, db)
    if not apply:
        return {
            "mode": "dry_run",
            "audit": before,
            "purged": [],
            "hint": "Re-run with `zrc sanitize --fix` to quarantine and purge polluted sources safely.",
        }

    purged: list[dict[str, Any]] = []
    from zrc.storage.projects import count_blob_references

    for item in before["polluted_sources"]:
        sid = item["source_id"]
        src = db.get_source(sid)
        rel_blob = str(src.get("blob_path") or "") if src else ""
        shared_refs = count_blob_references(paths.root, rel_blob, exclude_project=paths.project_slug) if rel_blob else 0
        bp = (paths.root / rel_blob).resolve() if (rel_blob and shared_refs == 0) else None
        q_dir = quarantine_artifact(
            paths,
            source_id=sid,
            reason="; ".join(item.get("reasons", [])),
            blob_path=bp,
            metadata=src or item,
        )
        db.delete_source(sid)
        remove_from_sources_lock(paths, sid)
        purged.append(
            {
                "source_id": sid,
                "reasons": item.get("reasons", []),
                "blob_preserved_shared": shared_refs > 0,
                "quarantine_dir": str(q_dir.relative_to(paths.root)).replace("\\", "/"),
            }
        )

    removed_orphans: list[str] = []
    if remove_lock_orphans:
        for sid in before["lockfile_orphan_ids"]:
            if remove_from_sources_lock(paths, sid):
                removed_orphans.append(sid)

    fts_rebuilt = False
    integrity = "skipped"
    if purged:
        db.rebuild_fts()
        fts_rebuilt = True
        with db.connect() as conn:
            integrity = str(conn.execute("PRAGMA integrity_check;").fetchone()[0])

    after = audit_vault_hygiene(paths, db)
    return {
        "mode": "applied",
        "purged_count": len(purged),
        "purged": purged,
        "removed_lock_orphans": removed_orphans,
        "fts_rebuilt": fts_rebuilt,
        "sqlite_integrity": integrity,
        "audit_after": after,
    }
