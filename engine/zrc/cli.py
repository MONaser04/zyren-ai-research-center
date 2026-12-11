"""Unified stateless CLI control plane for ŽYREN AI Research Center (ZRC v1.1)."""

from __future__ import annotations

import json
import platform
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path
from typing import Optional

import typer

from zrc import __version__
from zrc.config import (
    ProjectNotFoundError,
    ZRCPaths,
    find_project_root,
    load_budget,
    set_active_project,
)
from zrc.critic.blind_review import build_critique_bundle, run_api_critique
from zrc.ingest.arxiv import ingest_arxiv
from zrc.ingest.auto import ingest_auto
from zrc.ingest.pdf import ingest_pdf
from zrc.ingest.pptx import ingest_pptx
from zrc.ingest.repos import ingest_repo, search_repos_live
from zrc.ingest.video import ingest_video
from zrc.ingest.web import ingest_web
from zrc.ingest.zoom import zoom_source
from zrc.mcp_bridge import serve_stdio
from zrc.reporting.renderer import render_verified_report
from zrc.runner.evaluator import pin_verifier_sha, run_domain_evaluation
from zrc.runner.predicates import PredicateSpec
from zrc.runner.ratchet import run_ratchet_loop
from zrc.storage.blobs import remove_from_sources_lock
from zrc.storage.db import ZRCIndexDB
from zrc.storage.hygiene import (
    ContentHygieneError,
    audit_vault_hygiene,
    quarantine_artifact,
    sanitize_vault,
)
from zrc.storage.projects import (
    count_blob_references,
    create_project,
    federated_search_rrf,
    list_projects_summary,
    load_project_config,
    migrate_legacy_to_projects,
)
from zrc.storage.status import collect_project_status

app = typer.Typer(
    name="zrc",
    help="ŽYREN AI Research Center (ZRC v1.1) — Model-Agnostic Multi-Project Scientific Research Harness CLI",
    add_completion=False,
)
ingest_app = typer.Typer(help="Ingest scientific papers, slides, videos, and reference repos.")
project_app = typer.Typer(help="Manage physically isolated ZRC research projects (Database-per-Project + Shared CAS).")
app.add_typer(ingest_app, name="ingest")
app.add_typer(project_app, name="project")


def _ctx(
    root: Optional[Path] = None,
    project: Optional[str] = None,
    *,
    read_only: bool = False,
) -> tuple[ZRCPaths, ZRCIndexDB]:
    try:
        paths = ZRCPaths(find_project_root(root), project=project)
    except (ProjectNotFoundError, ValueError) as exc:
        _emit({"status": "ERROR", "code": "PROJECT_NOT_FOUND", "detail": str(exc)})
        raise typer.Exit(code=2)
    if not read_only:
        paths.ensure_dirs()
    return paths, ZRCIndexDB(paths.db_path, read_only=read_only)


def _supports_utf8_stdout() -> bool:
    try:
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
            return True
        return "utf" in (getattr(sys.stdout, "encoding", "") or "").lower()
    except Exception:
        return False


def _emit(payload: dict) -> None:
    typer.echo(json.dumps(payload, indent=2, ensure_ascii=True))


def _emit_status_compact(payload: dict) -> None:
    """Emit valid JSON formatted compactly (< 50 lines) so PowerShell callers never pipe/truncate it."""
    use_utf8 = _supports_utf8_stdout()
    dump = lambda obj: json.dumps(obj, ensure_ascii=not use_utf8, separators=(", ", ": "))
    lines = ["{"]
    items = list(payload.items())
    for idx, (k, v) in enumerate(items):
        comma = "," if idx < len(items) - 1 else ""
        if isinstance(v, list):
            if not v:
                lines.append(f"  {dump(k)}: []{comma}")
            else:
                lines.append(f"  {dump(k)}: [")
                for j, elem in enumerate(v):
                    ec = "," if j < len(v) - 1 else ""
                    lines.append(f"    {dump(elem)}{ec}")
                lines.append(f"  ]{comma}")
        elif k in {"harvester", "git", "memory_files"} and isinstance(v, dict):
            lines.append(f"  {dump(k)}: {{")
            sub = list(v.items())
            for j, (sk, sv) in enumerate(sub):
                sc = "," if j < len(sub) - 1 else ""
                lines.append(f"    {dump(sk)}: {dump(sv)}{sc}")
            lines.append(f"  }}{comma}")
        else:
            lines.append(f"  {dump(k)}: {dump(v)}{comma}")
    lines.append("}")
    typer.echo("\n".join(lines))


# --- Multi-Project Management Commands ---


@project_app.command("create")
def project_create_cmd(
    slug: str = typer.Argument(..., help="Lowercase project slug (e.g. agentic-ai-systems)"),
    title: Optional[str] = typer.Option(None, "--title", help="Human-readable project title"),
    description: str = typer.Option("", "--description", help="Short research project description"),
    domain: Optional[str] = typer.Option(None, "--domain", "-d", help="Optional linked domain pack under domains/"),
    harvester_topic: Optional[str] = typer.Option(None, "--harvester-topic", help="Linked ŽYREN Harvester topic slug"),
    exist_ok: bool = typer.Option(False, "--exist-ok", help="Idempotent: succeed if project already exists"),
    use: bool = typer.Option(False, "--use", help="Immediately switch .zrc/active_project to this project"),
    root: Optional[Path] = typer.Option(None, "--root", help="Explicit ZRC workspace root."),
) -> None:
    """Create a physically isolated ZRC research project with its own SQLite FTS5 DB and Git MemFS vault."""
    try:
        res = create_project(
            find_project_root(root),
            slug,
            title=title,
            description=description,
            domain_pack=domain,
            harvester_topic=harvester_topic,
            exist_ok=exist_ok,
            use=use,
        )
    except (FileExistsError, ValueError) as exc:
        _emit({"status": "ERROR", "detail": str(exc)})
        raise typer.Exit(code=2)
    _emit(res)


@project_app.command("list")
def project_list_cmd(
    root: Optional[Path] = typer.Option(None, "--root", help="Explicit ZRC workspace root."),
) -> None:
    """List all isolated ZRC research projects with live source counts and DB sizes."""
    _emit(list_projects_summary(find_project_root(root)))


@project_app.command("use")
def project_use_cmd(
    slug: str = typer.Argument(..., help="Existing project slug to activate"),
    root: Optional[Path] = typer.Option(None, "--root", help="Explicit ZRC workspace root."),
) -> None:
    """Switch the active default project pointer (.zrc/active_project). Rejects unknown slugs."""
    try:
        active = set_active_project(find_project_root(root), slug)
    except (ProjectNotFoundError, ValueError) as exc:
        _emit({"status": "ERROR", "code": "PROJECT_NOT_FOUND", "detail": str(exc)})
        raise typer.Exit(code=2)
    _emit({"status": "OK", "active_project": active})


@project_app.command("info")
def project_info_cmd(
    slug: Optional[str] = typer.Argument(None, help="Project slug (defaults to active project)"),
    root: Optional[Path] = typer.Option(None, "--root", help="Explicit ZRC workspace root."),
) -> None:
    """Show metadata, index stats, and hygiene status for a specific project."""
    paths, db = _ctx(root, slug)
    cfg = load_project_config(paths)
    hygiene = audit_vault_hygiene(paths, db)
    _emit(
        {
            "project": paths.project_slug or "legacy",
            "config": cfg,
            "vault_dir": str(paths.vault),
            "db_path": str(paths.db_path),
            "index_stats": db.stats(),
            "hygiene_status": hygiene["status"],
        }
    )


@app.command("migrate-projects")
def migrate_projects_cmd(
    default_project: str = typer.Option(
        "path-tracing-neural-rendering",
        "--default-project",
        help="Target project slug for existing legacy single-project data.",
    ),
    title: Optional[str] = typer.Option(None, "--title", help="Optional human title for migrated project"),
    domain: Optional[str] = typer.Option("path-tracing-neural-rendering", "--domain", "-d"),
    root: Optional[Path] = typer.Option(None, "--root", help="Explicit ZRC workspace root."),
) -> None:
    """Zero-loss in-place migration from legacy ZRC v1.0 layout into isolated ZRC v1.1 multi-project layout."""
    try:
        res = migrate_legacy_to_projects(
            find_project_root(root),
            default_project=default_project,
            title=title,
            domain_pack=domain,
        )
    except (FileNotFoundError, ValueError) as exc:
        _emit({"status": "ERROR", "detail": str(exc)})
        raise typer.Exit(code=2)
    _emit(res)


# --- Core Diagnostics & Hygiene ---


@app.command("status")
def status_cmd(
    limit: int = typer.Option(3, "--limit", "-n", min=1, max=50, help="Max recent items per section."),
    full: bool = typer.Option(False, "--full", help="Emit expanded multi-line JSON."),
    project: Optional[str] = typer.Option(None, "--project", "-p", help="Target isolated ZRC project slug."),
    root: Optional[Path] = typer.Option(None, "--root", help="Explicit ZRC workspace root."),
) -> None:
    """Return a single deterministic live snapshot (sources, reports, receipts, hypotheses, Harvester, Git)."""
    paths, db = _ctx(root, project, read_only=True)
    payload = collect_project_status(paths, db, limit=limit)
    if full:
        _emit(payload)
    else:
        _emit_status_compact(payload)


@app.command()
def doctor(
    project: Optional[str] = typer.Option(None, "--project", "-p", help="Target isolated ZRC project slug."),
    root: Optional[Path] = typer.Option(None, "--root", help="Explicit ZRC workspace root."),
) -> None:
    """Verify CPU-only core health, SQLite FTS5, python -I, cross-OS locks, and project vault hygiene."""
    paths, db = _ctx(root, project)
    budget = load_budget(paths)

    conn = sqlite3.connect(":memory:")
    fts5_ok = False
    try:
        conn.execute("CREATE VIRTUAL TABLE _t USING fts5(x);")
        fts5_ok = True
    except sqlite3.OperationalError:
        fts5_ok = False
    finally:
        conn.close()

    iso_proc = subprocess.run(
        [sys.executable, "-I", "-c", "import sys; print(sys.flags.isolated)"],
        capture_output=True,
        text=True,
    )
    iso_ok = iso_proc.returncode == 0 and iso_proc.stdout.strip() == "1"

    root_str = str(paths.root).replace("\\", "/")
    fs_warning = None
    if root_str.startswith("/mnt/") or root_str.startswith("//"):
        fs_warning = "Workspace appears to be on a WSL 9P or network mount; store SQLite on native NVMe."

    gpu_name = None
    if shutil.which("nvidia-smi"):
        p = subprocess.run(
            ["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader"],
            capture_output=True,
            text=True,
        )
        if p.returncode == 0:
            gpu_name = p.stdout.strip().splitlines()[0] if p.stdout.strip() else None

    ncu_bin = shutil.which("ncu")
    hygiene = audit_vault_hygiene(paths, db)
    hygiene_summary = {
        "status": hygiene["status"],
        "polluted_source_count": hygiene["polluted_source_count"],
        "oversized_chunk_count": hygiene["oversized_chunk_count"],
        "missing_blob_count": hygiene["missing_blob_count"],
        "lockfile_orphan_count": hygiene["lockfile_orphan_count"],
        "prompt_injection_flagged_count": len(hygiene["prompt_injection_flagged_sources"]),
    }
    if not (fts5_ok and iso_ok):
        overall = "DEGRADED"
    elif hygiene["status"] != "CLEAN":
        overall = "POLLUTED"
    else:
        overall = "OK"

    report = {
        "zrc_version": __version__,
        "os": f"{platform.system()} {platform.release()}",
        "python": platform.python_version(),
        "root": str(paths.root),
        "project": paths.project_slug or "legacy",
        "agents_md_bytes": (paths.root / "AGENTS.md").stat().st_size if (paths.root / "AGENTS.md").exists() else 0,
        "agents_md_under_2kb": ((paths.root / "AGENTS.md").stat().st_size <= 2048) if (paths.root / "AGENTS.md").exists() else False,
        "sqlite_fts5": fts5_ok,
        "python_isolated_mode": iso_ok,
        "ripgrep_available": bool(shutil.which("rg")),
        "repo_search_backend": "ripgrep" if shutil.which("rg") else "python-regex-fallback",
        "ffmpeg_available": bool(shutil.which("ffmpeg")),
        "libreoffice_available": bool(shutil.which("soffice") or shutil.which("libreoffice")),
        "gpu_detected": gpu_name or "CPU-only",
        "ncu_available": bool(ncu_bin),
        "recommended_profile": "smoke" if (not gpu_name or "1650" in (gpu_name or "")) else "dev",
        "filesystem_warning": fs_warning,
        "index_stats": db.stats(),
        "hygiene": hygiene_summary,
        "budget_max_usd": budget.runner.max_usd_per_run,
        "status": overall,
    }
    _emit(report)
    if report["status"] != "OK":
        raise typer.Exit(code=1)


@app.command()
def sanitize(
    fix: bool = typer.Option(False, "--fix", help="Quarantine and purge detected polluted sources and rebuild FTS5."),
    prune_lock_orphans: bool = typer.Option(
        False, "--prune-lock-orphans", help="Also prune lockfile entries missing from SQLite index (requires --fix)."
    ),
    project: Optional[str] = typer.Option(None, "--project", "-p", help="Target isolated ZRC project slug."),
    root: Optional[Path] = typer.Option(None, "--root", help="Explicit ZRC workspace root."),
) -> None:
    """Audit or safely sanitize the active/target project vault against binary/UTF-8/FTS5 pollution."""
    paths, db = _ctx(root, project)
    res = sanitize_vault(paths, db, apply=fix, remove_lock_orphans=prune_lock_orphans)
    res["project"] = paths.project_slug or "legacy"
    _emit(res)
    audit = res.get("audit_after") if fix else res.get("audit")
    if audit and audit.get("status") != "CLEAN":
        raise typer.Exit(code=2)


@app.command()
def purge(
    source_id: str = typer.Argument(..., help="Indexed source_id to quarantine and remove cleanly."),
    reason: str = typer.Option("manual_purge", "--reason", help="Audit reason recorded in quarantine manifest."),
    project: Optional[str] = typer.Option(None, "--project", "-p", help="Target isolated ZRC project slug."),
    root: Optional[Path] = typer.Option(None, "--root", help="Explicit ZRC workspace root."),
) -> None:
    """Reference-counted CAS purge: removes source from target project and only quarantines blob if unreferenced elsewhere."""
    paths, db = _ctx(root, project)
    src = db.get_source(source_id)
    if not src:
        _emit({"status": "NOT_FOUND", "source_id": source_id, "project": paths.project_slug or "legacy"})
        raise typer.Exit(code=1)
    rel_blob = str(src.get("blob_path") or "")
    shared_refs = count_blob_references(paths.root, rel_blob, exclude_project=paths.project_slug) if rel_blob else 0
    bp = (paths.root / rel_blob).resolve() if (rel_blob and shared_refs == 0) else None
    q_dir = quarantine_artifact(paths, source_id=source_id, reason=reason, blob_path=bp, metadata=src)
    deleted = db.delete_source(source_id)
    removed_lock = remove_from_sources_lock(paths, source_id)
    db.rebuild_fts()
    _emit(
        {
            "status": "PURGED",
            "project": paths.project_slug or "legacy",
            "source_id": source_id,
            "deleted_from_db": deleted,
            "removed_from_lock": removed_lock,
            "blob_preserved_shared": shared_refs > 0,
            "quarantine_dir": str(q_dir.relative_to(paths.root)).replace("\\", "/"),
        }
    )


# --- Multimodal Ingestion ---


@ingest_app.command("arxiv")
def ingest_arxiv_cmd(
    arxiv_id: str = typer.Argument(..., help="arXiv identifier (e.g. 2512.08296)"),
    title: Optional[str] = typer.Option(None, "--title"),
    source_file: Optional[Path] = typer.Option(None, "--source-file", help="Local .tar.gz or .tex source"),
    project: Optional[str] = typer.Option(None, "--project", "-p", help="Target isolated ZRC project slug."),
    root: Optional[Path] = typer.Option(None, "--root"),
) -> None:
    """Ingest raw arXiv LaTeX source (lossless math, zero OCR)."""
    paths, db = _ctx(root, project)
    _emit(ingest_arxiv(paths, db, arxiv_id=arxiv_id, title=title, local_source_file=source_file))


@ingest_app.command("pdf")
def ingest_pdf_cmd(
    pdf_path: Path = typer.Argument(..., help="Path to local PDF file"),
    title: Optional[str] = typer.Option(None, "--title"),
    source_id: Optional[str] = typer.Option(None, "--id"),
    project: Optional[str] = typer.Option(None, "--project", "-p", help="Target isolated ZRC project slug."),
    root: Optional[Path] = typer.Option(None, "--root"),
) -> None:
    """Ingest a PDF on CPU with TOC extraction and display-math zoom flags."""
    paths, db = _ctx(root, project)
    try:
        _emit(ingest_pdf(paths, db, pdf_path=pdf_path, title=title, source_id=source_id))
    except ContentHygieneError as exc:
        _emit({"status": "REJECTED_HYGIENE", "code": exc.code, "reason": exc.reason, "path": str(pdf_path)})
        raise typer.Exit(code=2)


@ingest_app.command("pptx")
def ingest_pptx_cmd(
    pptx_path: Path = typer.Argument(..., help="Path to PowerPoint (.pptx) deck"),
    title: Optional[str] = typer.Option(None, "--title"),
    source_id: Optional[str] = typer.Option(None, "--id"),
    project: Optional[str] = typer.Option(None, "--project", "-p", help="Target isolated ZRC project slug."),
    root: Optional[Path] = typer.Option(None, "--root"),
) -> None:
    """Ingest PowerPoint slides including raw OMML (a14:m / m:oMath) equations."""
    paths, db = _ctx(root, project)
    _emit(ingest_pptx(paths, db, pptx_path=pptx_path, title=title, source_id=source_id))


@ingest_app.command("video")
def ingest_video_cmd(
    video_path: Path = typer.Argument(..., help="Path to video file"),
    transcript: Optional[Path] = typer.Option(None, "--transcript", help="Path to .srt or .vtt transcript"),
    title: Optional[str] = typer.Option(None, "--title"),
    source_id: Optional[str] = typer.Option(None, "--id"),
    project: Optional[str] = typer.Option(None, "--project", "-p", help="Target isolated ZRC project slug."),
    root: Optional[Path] = typer.Option(None, "--root"),
) -> None:
    """Ingest a lecture video transcript into SQLite FTS5 for lazy ffmpeg frame zoom."""
    paths, db = _ctx(root, project)
    _emit(ingest_video(paths, db, video_path=video_path, transcript_path=transcript, title=title, source_id=source_id))


@ingest_app.command("repo")
def ingest_repo_cmd(
    repo_source: str = typer.Argument(..., help="Git URL or local code directory"),
    name: Optional[str] = typer.Option(None, "--name"),
    project: Optional[str] = typer.Option(None, "--project", "-p", help="Target isolated ZRC project slug."),
    root: Optional[Path] = typer.Option(None, "--root"),
) -> None:
    """Shallow-clone or import a SOTA reference repository into .zrc/blobs/repos/."""
    paths, db = _ctx(root, project)
    _emit(ingest_repo(paths, db, repo_source=repo_source, name=name))


@ingest_app.command("web")
def ingest_web_cmd(
    url: str = typer.Argument(..., help="Web page, blog, docs, or online talk URL"),
    title: Optional[str] = typer.Option(None, "--title"),
    notes: str = typer.Option("", "--notes", help="Optional researcher/agent notes to index alongside page"),
    force: bool = typer.Option(False, "--force", help="Ingest even if duplicate content hash exists"),
    project: Optional[str] = typer.Option(None, "--project", "-p", help="Target isolated ZRC project slug."),
    root: Optional[Path] = typer.Option(None, "--root"),
) -> None:
    """Archive and index any web page/article/talk URL with smart content deduplication & PDF auto-routing."""
    paths, db = _ctx(root, project)
    try:
        _emit(ingest_web(paths, db, url=url, title=title, notes=notes, force=force))
    except ContentHygieneError as exc:
        _emit({"status": "REJECTED_HYGIENE", "code": exc.code, "reason": exc.reason, "url": url})
        raise typer.Exit(code=2)


@ingest_app.command("auto")
def ingest_auto_cmd(
    path: Path = typer.Argument(..., help="Single file OR entire recursive folder to auto-ingest"),
    force: bool = typer.Option(False, "--force", help="Ingest even if duplicate file/content hash exists"),
    project: Optional[str] = typer.Option(None, "--project", "-p", help="Target isolated ZRC project slug."),
    root: Optional[Path] = typer.Option(None, "--root"),
) -> None:
    """Auto-detect and ingest a single file or entire folder recursively with 3-tier smart deduplication."""
    paths, db = _ctx(root, project)
    try:
        _emit(ingest_auto(paths, db, target_path=path, force=force))
    except ContentHygieneError as exc:
        _emit({"status": "REJECTED_HYGIENE", "code": exc.code, "reason": exc.reason, "path": str(path)})
        raise typer.Exit(code=2)


# --- Search & Lazy Visual Zoom ---


@app.command()
def search(
    query: str = typer.Argument(..., help="Search query across papers, slides, videos, and repos"),
    limit: int = typer.Option(8, "--limit", "-k"),
    kind: Optional[str] = typer.Option(None, "--kind", help="Filter by kind (pdf|arxiv_latex|pptx|video|repo)"),
    semantic: bool = typer.Option(False, "--semantic", help="Return separate opt-in CPU semantic list (no blind RRF)"),
    all_projects: bool = typer.Option(False, "--all-projects", help="Opt-in federated search across ALL projects via RRF (k=60)"),
    projects: Optional[str] = typer.Option(None, "--projects", help="Comma-separated project slugs for opt-in RRF federation"),
    project: Optional[str] = typer.Option(None, "--project", "-p", help="Target isolated ZRC project slug."),
    root: Optional[Path] = typer.Option(None, "--root"),
) -> None:
    """Instant lexical search over isolated per-project SQLite FTS5, with opt-in RRF cross-project federation."""
    if all_projects or projects:
        proj_list = [s.strip() for s in projects.split(",") if s.strip()] if projects else None
        try:
            res = federated_search_rrf(
                find_project_root(root), query, project_slugs=proj_list, limit=limit, kind=kind
            )
        except (ProjectNotFoundError, ValueError) as exc:
            _emit({"status": "ERROR", "code": "PROJECT_NOT_FOUND", "detail": str(exc)})
            raise typer.Exit(code=2)
        _emit(res)
        return

    paths, db = _ctx(root, project)
    lexical_hits = db.search_lexical(query, limit=limit, kind=kind)
    repo_hits = [] if (kind and kind != "repo") else search_repos_live(paths, query, limit=max(4, limit // 2))

    payload: dict = {
        "query": query,
        "project": paths.project_slug or "legacy",
        "lexical_hits": [h.__dict__ for h in lexical_hits],
        "repo_code_hits": [h.__dict__ for h in repo_hits],
    }
    if semantic:
        sem_hits, sem_note = db.search_semantic_optional(query, limit=limit, kind=kind)
        payload["semantic_hits"] = [h.__dict__ for h in sem_hits]
        if sem_note:
            payload["semantic_note"] = sem_note
    _emit(payload)


@app.command()
def zoom(
    source_id: str = typer.Argument(..., help="Indexed source_id (e.g., pdf:..., video:...)"),
    target: str = typer.Argument(..., help="Page number (e.g., 3) or video timestamp (e.g., 00:01:25)"),
    bbox: Optional[str] = typer.Option(None, "--bbox", help="Normalized crop x1,y1,x2,y2 (0..1)"),
    extract: Optional[str] = typer.Option(None, "--extract", help="Optional stateless VLM extraction question"),
    project: Optional[str] = typer.Option(None, "--project", "-p", help="Target isolated ZRC project slug."),
    root: Optional[Path] = typer.Option(None, "--root"),
) -> None:
    """Lazily render a PDF page/bbox or video frame to compact WebP (<=1024px, 500MB LRU)."""
    paths, db = _ctx(root, project)
    budget = load_budget(paths)
    parsed_bbox = None
    if bbox:
        parts = [float(x.strip()) for x in bbox.split(",")]
        if len(parts) != 4:
            raise typer.BadParameter("--bbox must have 4 comma-separated floats: x1,y1,x2,y2")
        parsed_bbox = (parts[0], parts[1], parts[2], parts[3])
    _emit(
        zoom_source(
            paths,
            db,
            budget,
            source_id=source_id,
            target=target,
            bbox=parsed_bbox,
            extract_question=extract,
        )
    )


# --- Evaluation, Critique, Reporting & Ratchet ---


@app.command("pin-verifiers")
def pin_verifiers_cmd(
    domain: str = typer.Option("path-tracing-neural-rendering", "--domain", "-d"),
    project: Optional[str] = typer.Option(None, "--project", "-p", help="Target isolated ZRC project slug."),
    root: Optional[Path] = typer.Option(None, "--root"),
) -> None:
    """Compute and pin the canonical verifier tree SHA-256 into the project's ANCHOR_SPEC.md."""
    paths, _ = _ctx(root, project)
    sha = pin_verifier_sha(paths, domain_id=domain)
    _emit({"project": paths.project_slug or "legacy", "domain": domain, "pinned_verifier_tree_sha": sha, "anchor_spec": str(paths.anchor_spec)})


@app.command("eval")
def eval_cmd(
    domain: str = typer.Option("path-tracing-neural-rendering", "--domain", "-d"),
    hypothesis: str = typer.Option("H-000", "--hypothesis", "-H"),
    suite: str = typer.Option("smoke", "--suite", "-s", help="smoke | dev | sealed"),
    metric: Optional[str] = typer.Option(None, "--metric", help="Pre-registered predicate metric name"),
    op: str = typer.Option("<=", "--op", help="Predicate operator (<=,<,>=,>,==,!=,between)"),
    threshold: Optional[float] = typer.Option(None, "--threshold", help="Predicate numeric threshold"),
    min_seeds: int = typer.Option(1, "--min-seeds"),
    candidate: Optional[Path] = typer.Option(None, "--candidate", help="Optional candidate module path"),
    session_id: str = typer.Option("default", "--session"),
    worker_id: str = typer.Option("main", "--worker"),
    allow_unpinned: bool = typer.Option(False, "--allow-unpinned"),
    project: Optional[str] = typer.Option(None, "--project", "-p", help="Target isolated ZRC project slug."),
    root: Optional[Path] = typer.Option(None, "--root"),
) -> None:
    """Run a hermetic python -I domain evaluation, emit signed receipt & 4-panel visual diagnostic sheet."""
    paths, _ = _ctx(root, project)
    budget = load_budget(paths)
    pred = None
    if metric is not None and threshold is not None:
        pred = PredicateSpec(metric=metric, op=op, threshold=threshold, min_seeds=min_seeds)
    res = run_domain_evaluation(
        paths=paths,
        budget=budget,
        domain_id=domain,
        hypothesis_id=hypothesis,
        suite=suite,
        predicate=pred,
        candidate_script=candidate,
        session_id=session_id,
        worker_id=worker_id,
        allow_unpinned=allow_unpinned,
    )
    _emit(res)
    if res["verdict"] != "SUPPORTED":
        raise typer.Exit(code=2)


@app.command()
def critique(
    run_ulid: str = typer.Argument(..., help="Receipt ULID to critique"),
    api: bool = typer.Option(False, "--api", help="Call external cross-family API instead of --bundle-only"),
    project: Optional[str] = typer.Option(None, "--project", "-p", help="Target isolated ZRC project slug."),
    root: Optional[Path] = typer.Option(None, "--root"),
) -> None:
    """Prepare a blind cross-family critique bundle ($0 default) or invoke an external critic API."""
    paths, _ = _ctx(root, project)
    if api:
        _emit(run_api_critique(paths, run_ulid))
    else:
        _emit(build_critique_bundle(paths, run_ulid))


@app.command("render-report")
def render_report_cmd(
    template: Path = typer.Argument(..., help="Markdown template containing {{ledger:<ulid>.<metric>}} tokens"),
    output: Optional[Path] = typer.Option(None, "--output", "-o", help="Output rendered Markdown file"),
    skip_sig: bool = typer.Option(False, "--skip-sig", help="Skip Ed25519 signature check"),
    project: Optional[str] = typer.Option(None, "--project", "-p", help="Target isolated ZRC project slug."),
    root: Optional[Path] = typer.Option(None, "--root"),
) -> None:
    """Deterministically expand machine-verified metrics from receipts into a scientific report."""
    paths, _ = _ctx(root, project)
    res = render_verified_report(paths, template_path=template, output_path=output, verify_signatures=not skip_sig)
    _emit(
        {
            "project": paths.project_slug or "legacy",
            "template": res["template"],
            "output": res["output"],
            "replacements": res["replacements"],
            "referenced_runs": res["referenced_runs"],
        }
    )


@app.command("loop")
def loop_cmd(
    domain: str = typer.Option("path-tracing-neural-rendering", "--domain", "-d"),
    hypothesis: str = typer.Option("H-001", "--hypothesis", "-H"),
    primary_metric: str = typer.Option("hdr_flip_mean", "--metric"),
    maximize: bool = typer.Option(False, "--maximize", help="Maximize primary metric instead of minimizing"),
    suite: str = typer.Option("smoke", "--suite"),
    max_iters: int = typer.Option(3, "--max-iters"),
    mutator_cmd: str = typer.Option(..., "--mutator-cmd", help="Shell command applying candidate mutation per step"),
    allow_unpinned: bool = typer.Option(False, "--allow-unpinned"),
    project: Optional[str] = typer.Option(None, "--project", "-p", help="Target isolated ZRC project slug."),
    root: Optional[Path] = typer.Option(None, "--root"),
) -> None:
    """Run a budget-guarded Git-worktree autonomous ratchet loop."""
    paths, _ = _ctx(root, project)
    budget = load_budget(paths)
    res = run_ratchet_loop(
        paths=paths,
        budget=budget,
        domain_id=domain,
        hypothesis_id=hypothesis,
        primary_metric=primary_metric,
        minimize=not maximize,
        suite=suite,
        max_iterations=max_iters,
        mutator_cmd=mutator_cmd,
        allow_unpinned=allow_unpinned,
    )
    _emit(res)


@app.command("mcp")
def mcp_cmd() -> None:
    """Run the optional ultra-thin 2-tool stdio MCP bridge."""
    serve_stdio()


if __name__ == "__main__":
    app()
