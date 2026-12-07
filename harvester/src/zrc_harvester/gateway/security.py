"""Outbound SSRF protection, archive-bomb guards, Windows-safe filenames, and atomic file ops."""

from __future__ import annotations

import hashlib
import ipaddress
import os
import re
import shutil
import socket
import tarfile
import time
import zipfile
from pathlib import Path
from urllib.parse import urlparse

import httpx


_WIN_RESERVED = {
    "CON", "PRN", "AUX", "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
}

_TRACKING_PARAMS = {
    "utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content",
    "fbclid", "gclid", "mc_cid", "mc_eid", "ref", "si", "feature",
}


class SecurityError(RuntimeError):
    """Raised when an outbound URL, download size, or archive violates safety policy."""


def _is_blocked_ip(ip_str: str) -> bool:
    ip = ipaddress.ip_address(ip_str)
    return bool(
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    )


def validate_outbound_url(url: str, resolve_dns: bool = True) -> str:
    """Strictly allow only public http(s) URLs; block localhost, RFC1918, and link-local ranges."""
    parsed = urlparse(url.strip())
    if parsed.scheme not in ("http", "https"):
        raise SecurityError(f"Blocked non-HTTP(S) URL scheme: {parsed.scheme!r}")
    host = (parsed.hostname or "").strip().lower()
    if not host:
        raise SecurityError("Blocked URL with empty hostname")
    if host in {"localhost", "localhost.localdomain", "0.0.0.0"} or host.endswith(".local"):
        raise SecurityError(f"Blocked local hostname: {host!r}")

    # Direct IP literal check
    parsed_ip = None
    try:
        parsed_ip = ipaddress.ip_address(host)
    except ValueError:
        parsed_ip = None
    if parsed_ip is not None:
        if _is_blocked_ip(str(parsed_ip)):
            raise SecurityError(f"Blocked private/loopback IP literal: {host}")
        return url.strip()

    if resolve_dns:
        try:
            infos = socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme == "https" else 80))
        except socket.gaierror as exc:
            raise SecurityError(f"DNS resolution failed for {host}: {exc}") from exc
        for info in infos:
            sockaddr = info[4]
            if sockaddr and _is_blocked_ip(sockaddr[0]):
                raise SecurityError(f"Blocked SSRF target IP {sockaddr[0]} for host {host}")
    return url.strip()


def canonicalize_url(url: str) -> str:
    """Normalize URL by stripping fragments, tracking params, and trailing slashes."""
    from urllib.parse import parse_qsl, urlencode, urlunparse

    parsed = urlparse(url.strip())
    scheme = (parsed.scheme or "https").lower()
    netloc = parsed.netloc.lower()
    if netloc.startswith("www."):
        netloc = netloc[4:]
    path = re.sub(r"/{2,}", "/", parsed.path or "/").rstrip("/") or "/"
    query_pairs = [
        (k, v)
        for k, v in parse_qsl(parsed.query, keep_blank_values=False)
        if k.lower() not in _TRACKING_PARAMS
    ]
    query = urlencode(sorted(query_pairs))
    return urlunparse((scheme, netloc, path, "", query, ""))


def safe_artifact_filename(kind: str, identity_seed: str, title: str, ext: str) -> str:
    """Generate a short, Windows-safe ASCII filename: <kind>_<sha8>_<slug36>.<ext>."""
    sha8 = hashlib.sha256(identity_seed.encode("utf-8")).hexdigest()[:8]
    clean_kind = re.sub(r"[^a-z0-9]+", "", kind.lower())[:10] or "item"
    ascii_title = title.encode("ascii", "ignore").decode("ascii").lower()
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_title).strip("-")[:36] or "artifact"
    if slug.upper() in _WIN_RESERVED:
        slug = f"f-{slug}"
    clean_ext = ext.lstrip(".").lower()
    return f"{clean_kind}_{sha8}_{slug}.{clean_ext}"


async def safe_stream_download(
    client: httpx.AsyncClient,
    url: str,
    dest_path: Path,
    max_bytes: int,
    headers: dict[str, str] | None = None,
    timeout: float = 45.0,
) -> tuple[Path, int, str]:
    """Stream-download a public URL with SSRF checks and hard byte ceiling; returns (path, size, sha256)."""
    validate_outbound_url(url, resolve_dns=True)
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = dest_path.with_suffix(dest_path.suffix + ".part")
    hasher = hashlib.sha256()
    total = 0

    try:
        async with client.stream("GET", url, headers=headers, timeout=timeout, follow_redirects=True) as resp:
            resp.raise_for_status()
            # Re-validate final redirected URL
            validate_outbound_url(str(resp.url), resolve_dns=True)
            cl = resp.headers.get("Content-Length")
            if cl and cl.isdigit() and int(cl) > max_bytes:
                raise SecurityError(f"Content-Length {cl} exceeds cap {max_bytes} bytes for {url}")
            with tmp_path.open("wb") as fh:
                async for chunk in resp.aiter_bytes(chunk_size=65536):
                    total += len(chunk)
                    if total > max_bytes:
                        raise SecurityError(f"Stream download exceeded cap {max_bytes} bytes for {url}")
                    hasher.update(chunk)
                    fh.write(chunk)
        atomic_replace_win(tmp_path, dest_path)
        return dest_path, total, hasher.hexdigest()
    except Exception:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def verify_archive_safety(
    archive_path: Path,
    max_files: int = 500,
    max_uncompressed_bytes: int = 500 * 1024 * 1024,
) -> None:
    """Guard against zip/tar bombs and path traversal without extracting."""
    name = archive_path.name.lower()
    if name.endswith(".zip"):
        with zipfile.ZipFile(archive_path, "r") as zf:
            infos = zf.infolist()
            if len(infos) > max_files:
                raise SecurityError(f"Zip archive exceeds max_files ({len(infos)} > {max_files})")
            total_size = 0
            for info in infos:
                if info.filename.startswith("/") or ".." in Path(info.filename).parts:
                    raise SecurityError(f"Zip path traversal detected: {info.filename}")
                total_size += info.file_size
                if total_size > max_uncompressed_bytes:
                    raise SecurityError("Zip uncompressed size exceeds safety ceiling")
    elif name.endswith(".tar.gz") or name.endswith(".tgz") or name.endswith(".tar"):
        with tarfile.open(archive_path, "r:*") as tf:
            members = tf.getmembers()
            if len(members) > max_files:
                raise SecurityError(f"Tar archive exceeds max_files ({len(members)} > {max_files})")
            total_size = 0
            for m in members:
                if m.name.startswith("/") or ".." in Path(m.name).parts:
                    raise SecurityError(f"Tar path traversal detected: {m.name}")
                if m.issym() or m.islnk():
                    if m.linkname.startswith("/") or ".." in Path(m.linkname).parts:
                        raise SecurityError(f"Unsafe tar symlink: {m.name} -> {m.linkname}")
                total_size += max(0, m.size)
                if total_size > max_uncompressed_bytes:
                    raise SecurityError("Tar uncompressed size exceeds safety ceiling")


def atomic_replace_win(src: Path, dst: Path, retries: int = 6, base_delay: float = 0.15) -> None:
    """Windows-safe os.replace with retry-with-backoff against transient Defender/indexer locks."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    last_exc: Exception | None = None
    for attempt in range(retries):
        try:
            os.replace(src, dst)
            return
        except PermissionError as exc:
            last_exc = exc
            time.sleep(base_delay * (2**attempt))
    raise PermissionError(f"Failed atomic replace {src} -> {dst} after {retries} retries: {last_exc}")


def link_or_move(src: Path, dst: Path, prefer_hardlink: bool = True) -> str:
    """Hardlink on same drive (zero double storage), falling back cleanly to shutil.move across drives."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists():
        return "exists"
    if prefer_hardlink:
        try:
            os.link(src, dst)
            return "hardlink"
        except OSError:
            pass
    shutil.move(str(src), str(dst))
    return "move"


def get_disk_usage_gb(path: Path) -> tuple[float, float]:
    """Return (dir_size_gb, free_disk_gb)."""
    total_bytes = 0
    if path.exists():
        for root, _, files in os.walk(path):
            for fname in files:
                try:
                    total_bytes += (Path(root) / fname).stat().st_size
                except OSError:
                    continue
    usage = shutil.disk_usage(path if path.exists() else path.parent)
    return round(total_bytes / (1024**3), 3), round(usage.free / (1024**3), 3)
