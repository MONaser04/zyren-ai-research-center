"""Reference SOTA repository ingestion and fast code search (rg with pure-Python fallback)."""

from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path
from typing import Any, Optional

from zrc.config import ZRCPaths
from zrc.storage.blobs import sha256_bytes, update_sources_lock, utc_now_iso
from zrc.storage.db import SearchHit, ZRCIndexDB


CODE_EXTS = {
    ".py", ".cpp", ".cc", ".c", ".h", ".hpp", ".cu", ".cuh", ".slang", ".hlsl", ".glsl",
    ".rs", ".ts", ".js", ".md", ".txt", ".yaml", ".yml", ".json", ".toml", ".cmake",
}
SKIP_DIRS = {".git", "__pycache__", "node_modules", ".venv", "build", "dist", ".zrc"}


def _slugify(text: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", text.strip().lower()).strip("-")
    return slug[:48] or "repo"


def ingest_repo(
    paths: ZRCPaths,
    db: ZRCIndexDB,
    repo_source: str,
    name: Optional[str] = None,
) -> dict[str, Any]:
    """Shallow-clone a remote Git repo or copy/link a local code directory into .zrc/blobs/repos/."""
    paths.repos_dir.mkdir(parents=True, exist_ok=True)
    src_path = Path(repo_source)
    repo_name = name or _slugify(src_path.stem if src_path.exists() else repo_source.rstrip("/").split("/")[-1].replace(".git", ""))
    dest = paths.repos_dir / repo_name

    if src_path.exists() and src_path.is_dir():
        if dest.exists():
            shutil.rmtree(dest)
        shutil.copytree(
            src_path,
            dest,
            ignore=shutil.ignore_patterns(".git", "__pycache__", ".venv", "node_modules", ".zrc"),
        )
        commit_sha = sha256_bytes(str(sorted(str(p.relative_to(dest)) for p in dest.rglob("*") if p.is_file())).encode())
    else:
        if dest.exists():
            subprocess.run(["git", "-C", str(dest), "pull", "--ff-only"], check=False, capture_output=True)
        else:
            subprocess.run(
                ["git", "clone", "--depth", "1", repo_source, str(dest)],
                check=True,
                capture_output=True,
                text=True,
            )
        proc = subprocess.run(["git", "-C", str(dest), "rev-parse", "HEAD"], capture_output=True, text=True)
        commit_sha = proc.stdout.strip() or sha256_bytes(repo_source.encode())

    # Index file summaries / key symbols into SQLite so unified `zrc search` also discovers repos
    chunks: list[dict[str, Any]] = []
    file_count = 0
    for p in sorted(dest.rglob("*")):
        rel_parts = p.relative_to(dest).parts
        if not p.is_file() or any(part in SKIP_DIRS for part in rel_parts):
            continue
        if p.suffix.lower() not in CODE_EXTS or p.stat().st_size > 256_000:
            continue
        file_count += 1
        rel = str(p.relative_to(dest)).replace("\\", "/")
        text = p.read_text(encoding="utf-8", errors="replace")
        chunks.append(
            {
                "location": f"file:{rel}",
                "heading": rel,
                "content": text[:8000],
                "flags": ["REFERENCE_REPO"],
            }
        )

    sid = f"repo:{repo_name}"
    rel_blob = str(dest.relative_to(paths.root)).replace("\\", "/")
    n_chunks = db.upsert_source(
        source_id=sid,
        kind="repo",
        title=repo_name,
        sha256=commit_sha,
        blob_path=rel_blob,
        ingested_at=utc_now_iso(),
        chunks=chunks,
        toc=[{"level": 1, "title": c["heading"], "location": c["location"]} for c in chunks[:50]],
        metadata={"origin": repo_source, "indexed_files": file_count},
    )
    update_sources_lock(
        paths,
        source_id=sid,
        kind="repo",
        title=repo_name,
        sha256=commit_sha,
        origin=repo_source,
        rel_blob=rel_blob,
    )
    return {
        "source_id": sid,
        "kind": "repo",
        "title": repo_name,
        "indexed_files": file_count,
        "chunks": n_chunks,
        "sha256": commit_sha,
    }


def search_repos_live(paths: ZRCPaths, query: str, limit: int = 8) -> list[SearchHit]:
    """Search cloned reference repositories via ripgrep (`rg`), falling back to fast Python regex."""
    if not paths.repos_dir.exists():
        return []
    tokens = [t for t in re.findall(r"[A-Za-z0-9_.\-]+", query) if len(t) >= 2]
    if not tokens:
        return []
    pattern = "|".join(re.escape(t) for t in dict.fromkeys(tokens))
    rg_bin = shutil.which("rg")
    hits: list[SearchHit] = []

    if rg_bin:
        proc = subprocess.run(
            [rg_bin, "-n", "-i", "--max-count", "2", "--no-heading", pattern, str(paths.repos_dir)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        for line in proc.stdout.splitlines():
            parts = line.split(":", 2)
            if len(parts) < 3:
                continue
            fpath, lineno, content = parts
            try:
                rel = Path(fpath).resolve().relative_to(paths.repos_dir.resolve())
                repo_name = rel.parts[0]
                file_rel = "/".join(rel.parts[1:])
            except Exception:
                repo_name = "repo"
                file_rel = fpath
            hits.append(
                SearchHit(
                    source_id=f"repo:{repo_name}",
                    kind="repo_code",
                    title=repo_name,
                    location=f"{file_rel}:{lineno}",
                    snippet=content.strip()[:200],
                    score=1.0,
                    flags=["RG_MATCH"],
                    channel="repo",
                )
            )
            if len(hits) >= limit:
                break
        return hits

    # Pure-Python fallback when ripgrep is not installed on PATH
    regex = re.compile(pattern, re.IGNORECASE)
    for repo_dir in sorted(p for p in paths.repos_dir.iterdir() if p.is_dir()):
        for fpath in sorted(repo_dir.rglob("*")):
            rel_parts = fpath.relative_to(repo_dir).parts
            if not fpath.is_file() or any(part in SKIP_DIRS for part in rel_parts):
                continue
            if fpath.suffix.lower() not in CODE_EXTS or fpath.stat().st_size > 256_000:
                continue
            try:
                for lineno, line in enumerate(
                    fpath.read_text(encoding="utf-8", errors="replace").splitlines(), start=1
                ):
                    if regex.search(line):
                        rel = str(fpath.relative_to(repo_dir)).replace("\\", "/")
                        hits.append(
                            SearchHit(
                                source_id=f"repo:{repo_dir.name}",
                                kind="repo_code",
                                title=repo_dir.name,
                                location=f"{rel}:{lineno}",
                                snippet=line.strip()[:200],
                                score=1.0,
                                flags=["PY_REGEX_MATCH"],
                                channel="repo",
                            )
                        )
                        break
            except OSError:
                continue
            if len(hits) >= limit:
                return hits
    return hits
