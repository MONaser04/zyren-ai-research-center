"""Unified stateless CLI control plane for Zyren Research Center (ZRC v1.0)."""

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
from zrc.config import ZRCPaths, find_project_root, load_budget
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

app = typer.Typer(
    name="zrc",
    help="Zyren Research Center (ZRC v1.0) — Model-Agnostic Scientific Research Harness CLI",
    add_completion=False,
)
ingest_app = typer.Typer(help="Ingest scientific papers, slides, videos, and reference repos.")
app.add_typer(ingest_app, name="ingest")


def _ctx(root: Optional[Path] = None) -> tuple[ZRCPaths, ZRCIndexDB]:
    paths = ZRCPaths(find_project_root(root))
    paths.ensure_dirs()
    return paths, ZRCIndexDB(paths.db_path)


def _emit(payload: dict) -> None:
    typer.echo(json.dumps(payload, indent=2, ensure_ascii=True))


@app.command()
def doctor(
    root: Optional[Path] = typer.Option(None, "--root", help="Explicit ZRC workspace root."),
) -> None:
    """Verify CPU-only core health, SQLite FTS5, python -I, cross-OS locks, and compute profile."""
    paths, db = _ctx(root)
    budget = load_budget(paths)

    # Verify SQLite FTS5 availability
    conn = sqlite3.connect(":memory:")
    fts5_ok = False
    try:
        conn.execute("CREATE VIRTUAL TABLE _t USING fts5(x);")
        fts5_ok = True
    except sqlite3.OperationalError:
        fts5_ok = False
    finally:
        conn.close()

    # Check isolated python -I execution
    iso_proc = subprocess.run(
        [sys.executable, "-I", "-c", "import sys; print(sys.flags.isolated)"],
        capture_output=True,
        text=True,
    )
    iso_ok = iso_proc.returncode == 0 and iso_proc.stdout.strip() == "1"

    # Warn if running on WSL /mnt/* or network mount where SQLite WAL can corrupt
    root_str = str(paths.root).replace("\\", "/")
    fs_warning = None
    if root_str.startswith("/mnt/") or root_str.startswith("//"):
        fs_warning = "Workspace appears to be on a WSL 9P or network mount; store SQLite on native NVMe."

    # Check GPU and ncu availability (graceful fallback)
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
    root: Optional[Path] = typer.Option(None, "--root", help="Explicit ZRC workspace root."),
) -> None:
    """Audit or safely sanitize the ZRC vault against binary/UTF-8/FTS5 pollution (recoverable via .zrc/quarantine/)."""
    paths, db = _ctx(root)
    res = sanitize_vault(paths, db, apply=fix, remove_lock_orphans=prune_lock_orphans)
    _emit(res)
    audit = res.get("audit_after") if fix else res.get("audit")
    if audit and audit.get("status") != "CLEAN":
        raise typer.Exit(code=2)


@app.command()
def purge(
    source_id: str = typer.Argument(..., help="Indexed source_id to quarantine and remove cleanly."),
    reason: str = typer.Option("manual_purge", "--reason", help="Audit reason recorded in quarantine manifest."),
    root: Optional[Path] = typer.Option(None, "--root", help="Explicit ZRC workspace root."),
) -> None:
    """Safely quarantine a source's blob and atomically purge it from SQLite FTS5 and vault/sources.lock.json."""
    paths, db = _ctx(root)
    src = db.get_source(source_id)
    if not src:
        _emit({"status": "NOT_FOUND", "source_id": source_id})
        raise typer.Exit(code=1)
    bp = (paths.root / src["blob_path"]).resolve() if src.get("blob_path") else None
    q_dir = quarantine_artifact(paths, source_id=source_id, reason=reason, blob_path=bp, metadata=src)
    deleted = db.delete_source(source_id)
    removed_lock = remove_from_sources_lock(paths, source_id)
    db.rebuild_fts()
    _emit(
        {
            "status": "PURGED",
            "source_id": source_id,
            "deleted_from_db": deleted,
            "removed_from_lock": removed_lock,
            "quarantine_dir": str(q_dir.relative_to(paths.root)).replace("\\", "/"),
        }
    )


@ingest_app.command("arxiv")
def ingest_arxiv_cmd(
    arxiv_id: str = typer.Argument(..., help="arXiv identifier (e.g. 2512.08296)"),
    title: Optional[str] = typer.Option(None, "--title"),
    source_file: Optional[Path] = typer.Option(None, "--source-file", help="Local .tar.gz or .tex source"),
    root: Optional[Path] = typer.Option(None, "--root"),
) -> None:
    """Ingest raw arXiv LaTeX source (lossless math, zero OCR)."""
    paths, db = _ctx(root)
    _emit(ingest_arxiv(paths, db, arxiv_id=arxiv_id, title=title, local_source_file=source_file))


@ingest_app.command("pdf")
def ingest_pdf_cmd(
    pdf_path: Path = typer.Argument(..., help="Path to local PDF file"),
    title: Optional[str] = typer.Option(None, "--title"),
    source_id: Optional[str] = typer.Option(None, "--id"),
    root: Optional[Path] = typer.Option(None, "--root"),
) -> None:
    """Ingest a PDF on CPU with TOC extraction and display-math zoom flags."""
    paths, db = _ctx(root)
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
    root: Optional[Path] = typer.Option(None, "--root"),
) -> None:
    """Ingest PowerPoint slides including raw OMML (a14:m / m:oMath) equations."""
    paths, db = _ctx(root)
    _emit(ingest_pptx(paths, db, pptx_path=pptx_path, title=title, source_id=source_id))


@ingest_app.command("video")
def ingest_video_cmd(
    video_path: Path = typer.Argument(..., help="Path to video file"),
    transcript: Optional[Path] = typer.Option(None, "--transcript", help="Path to .srt or .vtt transcript"),
    title: Optional[str] = typer.Option(None, "--title"),
    source_id: Optional[str] = typer.Option(None, "--id"),
    root: Optional[Path] = typer.Option(None, "--root"),
) -> None:
    """Ingest a lecture video transcript into SQLite FTS5 for lazy ffmpeg frame zoom."""
    paths, db = _ctx(root)
    _emit(ingest_video(paths, db, video_path=video_path, transcript_path=transcript, title=title, source_id=source_id))


@ingest_app.command("repo")
def ingest_repo_cmd(
    repo_source: str = typer.Argument(..., help="Git URL or local code directory"),
    name: Optional[str] = typer.Option(None, "--name"),
    root: Optional[Path] = typer.Option(None, "--root"),
) -> None:
    """Shallow-clone or import a SOTA reference repository into .zrc/blobs/repos/."""
    paths, db = _ctx(root)
    _emit(ingest_repo(paths, db, repo_source=repo_source, name=name))


@ingest_app.command("web")
def ingest_web_cmd(
    url: str = typer.Argument(..., help="Web page, blog, docs, or online talk URL"),
    title: Optional[str] = typer.Option(None, "--title"),
    notes: str = typer.Option("", "--notes", help="Optional researcher/agent notes to index alongside page"),
    force: bool = typer.Option(False, "--force", help="Ingest even if duplicate content hash exists"),
    root: Optional[Path] = typer.Option(None, "--root"),
) -> None:
    """Archive and index any web page/article/talk URL with smart content deduplication & PDF auto-routing."""
    paths, db = _ctx(root)
    try:
        _emit(ingest_web(paths, db, url=url, title=title, notes=notes, force=force))
    except ContentHygieneError as exc:
        _emit({"status": "REJECTED_HYGIENE", "code": exc.code, "reason": exc.reason, "url": url})
        raise typer.Exit(code=2)


@ingest_app.command("auto")
def ingest_auto_cmd(
    path: Path = typer.Argument(..., help="Single file OR entire recursive folder to auto-ingest"),
    force: bool = typer.Option(False, "--force", help="Ingest even if duplicate file/content hash exists"),
    root: Optional[Path] = typer.Option(None, "--root"),
) -> None:
    """Auto-detect and ingest a single file or entire folder recursively with 3-tier smart deduplication."""
    paths, db = _ctx(root)
    try:
        _emit(ingest_auto(paths, db, target_path=path, force=force))
    except ContentHygieneError as exc:
        _emit({"status": "REJECTED_HYGIENE", "code": exc.code, "reason": exc.reason, "path": str(path)})
        raise typer.Exit(code=2)


@app.command()
def search(
    query: str = typer.Argument(..., help="Search query across papers, slides, videos, and repos"),
    limit: int = typer.Option(8, "--limit", "-k"),
    kind: Optional[str] = typer.Option(None, "--kind", help="Filter by kind (pdf|arxiv_latex|pptx|video|repo)"),
    semantic: bool = typer.Option(False, "--semantic", help="Return separate opt-in CPU semantic list (no blind RRF)"),
    root: Optional[Path] = typer.Option(None, "--root"),
) -> None:
    """Instant lexical search over SQLite FTS5 + reference repos, with optional Fusion-Tax-free semantic channel."""
    paths, db = _ctx(root)
    lexical_hits = db.search_lexical(query, limit=limit, kind=kind)
    repo_hits = [] if (kind and kind != "repo") else search_repos_live(paths, query, limit=max(4, limit // 2))

    payload: dict = {
        "query": query,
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
    root: Optional[Path] = typer.Option(None, "--root"),
) -> None:
    """Lazily render a PDF page/bbox or video frame to compact WebP (<=1024px, 500MB LRU)."""
    paths, db = _ctx(root)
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


@app.command("pin-verifiers")
def pin_verifiers_cmd(
    domain: str = typer.Option("path-tracing-neural-rendering", "--domain", "-d"),
    root: Optional[Path] = typer.Option(None, "--root"),
) -> None:
    """Compute and pin the canonical verifier tree SHA-256 into vault/ANCHOR_SPEC.md."""
    paths, _ = _ctx(root)
    sha = pin_verifier_sha(paths, domain_id=domain)
    _emit({"domain": domain, "pinned_verifier_tree_sha": sha, "anchor_spec": str(paths.anchor_spec)})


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
    root: Optional[Path] = typer.Option(None, "--root"),
) -> None:
    """Run a hermetic python -I domain evaluation, emit signed receipt & 4-panel visual diagnostic sheet."""
    paths, _ = _ctx(root)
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
    root: Optional[Path] = typer.Option(None, "--root"),
) -> None:
    """Prepare a blind cross-family critique bundle ($0 default) or invoke an external critic API."""
    paths, _ = _ctx(root)
    if api:
        _emit(run_api_critique(paths, run_ulid))
    else:
        _emit(build_critique_bundle(paths, run_ulid))


@app.command("render-report")
def render_report_cmd(
    template: Path = typer.Argument(..., help="Markdown template containing {{ledger:<ulid>.<metric>}} tokens"),
    output: Optional[Path] = typer.Option(None, "--output", "-o", help="Output rendered Markdown file"),
    skip_sig: bool = typer.Option(False, "--skip-sig", help="Skip Ed25519 signature check"),
    root: Optional[Path] = typer.Option(None, "--root"),
) -> None:
    """Deterministically expand machine-verified metrics from receipts into a scientific report."""
    paths, _ = _ctx(root)
    res = render_verified_report(paths, template_path=template, output_path=output, verify_signatures=not skip_sig)
    _emit(
        {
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
    root: Optional[Path] = typer.Option(None, "--root"),
) -> None:
    """Run a budget-guarded Git-worktree autonomous ratchet loop."""
    paths, _ = _ctx(root)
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
