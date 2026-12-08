"""Multi-project lifecycle, zero-loss migration, CAS reference counting, and RRF federated search for ZRC v1.1."""

from __future__ import annotations

import json
import shutil
import sqlite3
from pathlib import Path
from typing import Any, Optional

import yaml

from zrc.config import (
    ProjectConfig,
    ProjectNotFoundError,
    ZRCPaths,
    get_active_project,
    list_project_slugs,
    set_active_project,
    validate_project_slug,
)
from zrc.storage.blobs import utc_now_iso
from zrc.storage.db import ZRCIndexDB


def _write_if_missing(path: Path, content: str) -> None:
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")


def create_project(
    root: Path,
    slug: str,
    *,
    title: Optional[str] = None,
    description: str = "",
    domain_pack: Optional[str] = None,
    harvester_topic: Optional[str] = None,
    exist_ok: bool = False,
    use: bool = False,
) -> dict[str, Any]:
    """Create a physically isolated ZRC project (isolated SQLite FTS5 DB + isolated Git MemFS vault)."""
    clean = validate_project_slug(slug)
    r = root.resolve()
    proj_vault = r / "vault" / "projects" / clean
    proj_zrc = r / ".zrc" / "projects" / clean
    already_exists = proj_vault.is_dir() and (proj_zrc / "zrc_index.db").is_file()
    if already_exists and not exist_ok:
        raise FileExistsError(f"Project '{clean}' already exists under {r}.")

    paths = ZRCPaths(r, project=clean, allow_create=True)
    paths.ensure_dirs()
    db = ZRCIndexDB(paths.db_path)

    cfg = ProjectConfig(
        slug=clean,
        title=title or clean.replace("-", " ").title(),
        description=description,
        domain_pack=domain_pack,
        harvester_topic=harvester_topic or clean,
        created_at=utc_now_iso(),
    )
    if not paths.project_yaml.exists():
        paths.project_yaml.write_text(
            yaml.safe_dump(cfg.model_dump(exclude_none=True), sort_keys=False, allow_unicode=True),
            encoding="utf-8",
        )

    _write_if_missing(
        paths.anchor_spec,
        f"# ANCHOR_SPEC — {cfg.title} (`{clean}`)\n\n"
        "> Define locked research objectives, baseline metrics, and pre-registered falsification predicates here.\n",
    )
    _write_if_missing(
        paths.lessons,
        f"# LESSONS — {cfg.title} (`{clean}`)\n\n"
        "> Bounded distilled rules for this project ONLY (strictly <= 30 rules, < 1,500 tokens).\n",
    )
    _write_if_missing(
        paths.dead_ends,
        f"# DEAD_ENDS — {cfg.title} (`{clean}`)\n\n"
        "> Log falsified hypotheses and failed approaches here so this project never repeats them.\n",
    )
    _write_if_missing(
        paths.hypotheses_md,
        f"# HYPOTHESES — {cfg.title} (`{clean}`)\n\n"
        "> Track active, supported, and falsified hypotheses for this project.\n",
    )
    if not paths.sources_lock.exists():
        paths.sources_lock.write_text(
            json.dumps({"schema_version": "zrc.sources.v1", "project": clean, "sources": {}}, indent=2) + "\n",
            encoding="utf-8",
        )

    if use or not get_active_project(r):
        set_active_project(r, clean)

    return {
        "status": "EXISTS" if already_exists else "CREATED",
        "project": clean,
        "title": cfg.title,
        "active_project": get_active_project(r),
        "vault_dir": str(paths.vault),
        "db_path": str(paths.db_path),
        "index_stats": db.stats(),
    }


def load_project_config(paths: ZRCPaths) -> dict[str, Any]:
    if paths.project_yaml.is_file():
        return yaml.safe_load(paths.project_yaml.read_text(encoding="utf-8")) or {}
    return {"slug": paths.project_slug or "legacy", "title": paths.project_slug or "Legacy Single Workspace"}


def list_projects_summary(root: Path) -> dict[str, Any]:
    r = root.resolve()
    active = get_active_project(r)
    slugs = list_project_slugs(r)
    rows: list[dict[str, Any]] = []
    for slug in slugs:
        p = ZRCPaths(r, project=slug)
        cfg = load_project_config(p)
        stats = {"sources": 0, "chunks": 0, "toc_nodes": 0}
        db_mb = 0.0
        if p.db_path.is_file():
            db_mb = round(p.db_path.stat().st_size / (1024 * 1024), 2)
            try:
                stats = ZRCIndexDB(p.db_path).stats()
            except Exception:
                pass
        rows.append(
            {
                "slug": slug,
                "title": cfg.get("title", slug),
                "domain_pack": cfg.get("domain_pack"),
                "harvester_topic": cfg.get("harvester_topic", slug),
                "active": slug == active,
                "db_size_mb": db_mb,
                **stats,
            }
        )
    return {
        "root": str(r),
        "multi_project": bool(slugs),
        "active_project": active,
        "projects": rows,
    }


def count_blob_references(root: Path, rel_blob_path: str, *, exclude_project: Optional[str] = None) -> int:
    """
    Count how many OTHER ZRC project SQLite databases reference `rel_blob_path`.
    Guarantees Reference-Counted CAS purge never deletes a shared blob still needed by another project.
    """
    if not rel_blob_path:
        return 0
    norm_target = rel_blob_path.replace("\\", "/")
    r = root.resolve()
    refs = 0
    db_candidates: list[tuple[Optional[str], Path]] = []
    for slug in list_project_slugs(r):
        if exclude_project and slug == exclude_project:
            continue
        dbp = r / ".zrc" / "projects" / slug / "zrc_index.db"
        if dbp.is_file():
            db_candidates.append((slug, dbp))
    legacy_db = r / ".zrc" / "zrc_index.db"
    if legacy_db.is_file() and exclude_project is not None:
        db_candidates.append((None, legacy_db))

    for _, dbp in db_candidates:
        try:
            conn = sqlite3.connect(f"file:{dbp.as_posix()}?mode=ro", uri=True)
            try:
                row = conn.execute(
                    "SELECT COUNT(*) FROM sources WHERE replace(blob_path, '\\', '/') = ?",
                    (norm_target,),
                ).fetchone()
                if row and int(row[0]) > 0:
                    refs += int(row[0])
            finally:
                conn.close()
        except Exception:
            continue
    return refs


def migrate_legacy_to_projects(
    root: Path,
    default_project: str = "path-tracing-neural-rendering",
    *,
    title: Optional[str] = None,
    domain_pack: Optional[str] = "path-tracing-neural-rendering",
) -> dict[str, Any]:
    """
    Zero-loss, idempotent in-place migration from legacy single-project layout
    (.zrc/zrc_index.db + vault/*) to ZRC v1.1 multi-project layout
    (.zrc/projects/<slug>/zrc_index.db + vault/projects/<slug>/*) while keeping
    shared CAS `.zrc/blobs/` completely untouched.
    """
    clean = validate_project_slug(default_project)
    r = root.resolve()
    legacy_db = r / ".zrc" / "zrc_index.db"
    target_zrc = r / ".zrc" / "projects" / clean
    target_db = target_zrc / "zrc_index.db"
    target_vault = r / "vault" / "projects" / clean

    if target_db.is_file() and not legacy_db.is_file():
        if not get_active_project(r):
            set_active_project(r, clean)
        db = ZRCIndexDB(target_db)
        return {
            "status": "ALREADY_MIGRATED",
            "project": clean,
            "active_project": get_active_project(r),
            "db_path": str(target_db),
            "vault_dir": str(target_vault),
            "index_stats": db.stats(),
        }

    if not legacy_db.is_file():
        raise FileNotFoundError(
            f"No legacy database found at {legacy_db}. Use `zrc project create {clean}` for a fresh workspace."
        )

    # 1. Checkpoint legacy SQLite WAL cleanly before moving
    before_stats = ZRCIndexDB(legacy_db).stats()
    conn = sqlite3.connect(str(legacy_db))
    try:
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE);")
        conn.commit()
    finally:
        conn.close()

    # 2. Move SQLite database atomically into .zrc/projects/<clean>/
    target_zrc.mkdir(parents=True, exist_ok=True)
    target_vault.mkdir(parents=True, exist_ok=True)
    shutil.move(str(legacy_db), str(target_db))
    for suffix in ("-wal", "-shm"):
        side = Path(f"{legacy_db}{suffix}")
        if side.exists():
            side.unlink(missing_ok=True)

    # 3. Move legacy vault memory files & ledgers into vault/projects/<clean>/
    moved_items: list[str] = []
    legacy_vault = r / "vault"
    movable_files = [
        "ANCHOR_SPEC.md",
        "LESSONS.md",
        "DEAD_ENDS.md",
        "HYPOTHESES.md",
        "sources.lock.json",
        "GATE0_REPORT_TEMPLATE.md",
        "GATE0_VERIFIED_REPORT.md",
    ]
    for fname in movable_files:
        src = legacy_vault / fname
        dst = target_vault / fname
        if src.is_file() and not dst.exists():
            shutil.move(str(src), str(dst))
            moved_items.append(fname)

    for dname in ("ledger", "hep", "drafts"):
        src_d = legacy_vault / dname
        dst_d = target_vault / dname
        if src_d.is_dir() and not dst_d.exists():
            shutil.move(str(src_d), str(dst_d))
            moved_items.append(f"{dname}/")

    # 4. Write project.yaml & set active_project
    cfg = ProjectConfig(
        slug=clean,
        title=title or clean.replace("-", " ").title(),
        description=f"Migrated cleanly from ZRC v1.0 single-project workspace on {utc_now_iso()}.",
        domain_pack=domain_pack if (domain_pack and (r / "domains" / domain_pack).is_dir()) else None,
        harvester_topic=clean,
        created_at=utc_now_iso(),
    )
    (target_vault / "project.yaml").write_text(
        yaml.safe_dump(cfg.model_dump(exclude_none=True), sort_keys=False, allow_unicode=True),
        encoding="utf-8",
    )
    set_active_project(r, clean)

    # 5. Verify zero data loss after migration
    after_db = ZRCIndexDB(target_db)
    after_stats = after_db.stats()
    return {
        "status": "MIGRATED",
        "project": clean,
        "active_project": clean,
        "moved_vault_items": moved_items,
        "shared_blobs_untouched": True,
        "before_stats": before_stats,
        "after_stats": after_stats,
        "zero_data_loss": before_stats == after_stats,
    }


def federated_search_rrf(
    root: Path,
    query: str,
    *,
    project_slugs: Optional[list[str]] = None,
    limit: int = 8,
    kind: Optional[str] = None,
    rrf_k: int = 60,
) -> dict[str, Any]:
    """
    Opt-in cross-project federated lexical search across isolated SQLite FTS5 databases.
    Uses scale-invariant Reciprocal Rank Fusion (RRF, k=60) so incompatible per-project
    BM25 IDF scales never distort rankings, and tags every hit with `project_slug`.
    """
    r = root.resolve()
    available = list_project_slugs(r)
    if project_slugs:
        targets = [validate_project_slug(s) for s in project_slugs]
        missing = [s for s in targets if s not in available]
        if missing:
            raise ProjectNotFoundError(f"Unknown project(s) in federated search: {missing}. Available: {available}")
    else:
        targets = available

    per_project_k = max(limit * 2, 16)
    fused: dict[tuple[str, str, str], dict[str, Any]] = {}
    per_project_counts: dict[str, int] = {}

    for slug in targets:
        p = ZRCPaths(r, project=slug)
        if not p.db_path.is_file():
            per_project_counts[slug] = 0
            continue
        db = ZRCIndexDB(p.db_path)
        hits = db.search_lexical(query, limit=per_project_k, kind=kind)
        per_project_counts[slug] = len(hits)
        for rank_idx, h in enumerate(hits, start=1):
            key = (slug, h.source_id, h.location)
            rrf_delta = 1.0 / (rrf_k + rank_idx)
            if key not in fused:
                rec = dict(h.__dict__)
                rec["project_slug"] = slug
                rec["project_rank"] = rank_idx
                rec["rrf_score"] = rrf_delta
                fused[key] = rec
            else:
                fused[key]["rrf_score"] += rrf_delta

    ranked = sorted(fused.values(), key=lambda x: (-x["rrf_score"], x["project_rank"]))[:limit]
    return {
        "query": query,
        "mode": "federated_rrf",
        "rrf_k": rrf_k,
        "searched_projects": targets,
        "per_project_candidate_counts": per_project_counts,
        "lexical_hits": ranked,
    }
