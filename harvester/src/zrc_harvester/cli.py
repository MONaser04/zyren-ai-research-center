"""CLI entrypoint (`zrc-harvest`) for ŽYREN Harvester v1.1."""

from __future__ import annotations

import argparse
import asyncio
import importlib.util
import json
import shutil
import sys
import webbrowser
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from zrc_harvester.agents.orchestrator import HarvesterOrchestrator
from zrc_harvester.agents.video import detect_js_runtime
from zrc_harvester.bridge.promote import promote_manifest, promote_since_watermark
from zrc_harvester.config import (
    HarvesterPaths,
    has_secret,
    list_topics,
    load_env_safely,
    load_models_config,
    load_topic_config,
)
from zrc_harvester.gateway.nim_gateway import NIMGateway
from zrc_harvester.gateway.security import get_disk_usage_gb
from zrc_harvester.state.store import HarvesterStore


def _default_zrc_root(paths: HarvesterPaths) -> Path:
    if (paths.root / "AGENTS.md").is_file() or (paths.root / ".zrc").is_dir():
        return paths.root
    sibling = paths.root.parent / "zyren-research-center"
    return sibling if sibling.is_dir() else paths.root


def cmd_doctor(paths: HarvesterPaths) -> dict[str, Any]:
    paths.ensure_dirs()
    load_env_safely(paths)
    models_cfg = load_models_config(paths)
    store = HarvesterStore(paths.db_path)
    js_rt, js_flags = detect_js_runtime()
    harvest_gb, free_gb = get_disk_usage_gb(paths.harvest_dir)

    checks = {
        "worktree_root": str(paths.root),
        "models_yaml_valid": True,
        "locked_models": {
            "planner_llm": f"{models_cfg.roles.planner_llm.model} (reasoning_effort={models_cfg.roles.planner_llm.reasoning_effort})",
            "triage_llm": f"{models_cfg.roles.triage_llm.model} (reasoning_effort={models_cfg.roles.triage_llm.reasoning_effort})",
            "reranker_model": f"{models_cfg.roles.reranker_model.model} -> fallback {models_cfg.roles.reranker_model.fallback_model}",
            "embedding_model": f"{models_cfg.roles.embedding_model.model} -> fallback {models_cfg.roles.embedding_model.fallback_model}",
        },
        "secrets_present": {
            "NVIDIA_API_KEY": has_secret("NVIDIA_API_KEY"),
            "OPENALEX_API_KEY": has_secret("OPENALEX_API_KEY"),
            "GITHUB_TOKEN": has_secret("GITHUB_TOKEN"),
            "YOUTUBE_API_KEY": has_secret("YOUTUBE_API_KEY"),
            "HF_TOKEN": has_secret("HF_TOKEN"),
            "STACKEXCHANGE_KEY": has_secret("STACKEXCHANGE_KEY"),
            "TAVILY_API_KEY": has_secret("TAVILY_API_KEY"),
        },
        "tools": {
            "yt_dlp": shutil.which("yt-dlp") is not None or importlib.util.find_spec("yt_dlp") is not None,
            "js_runtime": js_rt or "MISSING",
            "yt_dlp_js_flags": js_flags,
            "ffmpeg": shutil.which("ffmpeg") is not None,
        },
        "disk": {
            "harvest_gb": harvest_gb,
            "free_gb": free_gb,
        },
        "nim_telemetry": store.get_nim_telemetry(),
        "topics": [t.slug for t in list_topics(paths)],
    }
    ok = checks["secrets_present"]["NVIDIA_API_KEY"] and checks["tools"]["js_runtime"] != "MISSING" and free_gb >= 15.0
    checks["status"] = "OK" if ok else "WARNINGS"
    return checks


def cmd_status(paths: HarvesterPaths) -> dict[str, Any]:
    paths.ensure_dirs()
    load_env_safely(paths)
    store = HarvesterStore(paths.db_path)
    harvest_gb, free_gb = get_disk_usage_gb(paths.harvest_dir)
    return {
        "status": "OK",
        "nim_telemetry": store.get_nim_telemetry(),
        "item_counts": store.get_item_counts(),
        "source_health": store.get_all_source_health(),
        "last_promoted_slot": store.get_watermark("last_promoted_slot"),
        "recent_runs": store.get_recent_runs(limit=5),
        "disk": {"harvest_gb": harvest_gb, "free_gb": free_gb},
    }


def cmd_prune(paths: HarvesterPaths, ttl_days: int = 14) -> dict[str, Any]:
    """Prune unpromoted raw binaries older than ttl_days while keeping MANIFEST.json and HOUR_REPORT.md."""
    cutoff = datetime.now(timezone.utc) - timedelta(days=ttl_days)
    removed_files = 0
    freed_bytes = 0
    binary_exts = {".pdf", ".gz", ".pptx", ".docx", ".mp4", ".mkv", ".webm"}
    if paths.harvest_dir.exists():
        # Support both unified v1.3 layout (harvest/<topic>/<YYYY-MM-DD>/) and legacy (harvest/<YYYY-MM-DD>/)
        day_dirs: list[Path] = []
        for entry in paths.harvest_dir.iterdir():
            if not entry.is_dir():
                continue
            try:
                datetime.strptime(entry.name, "%Y-%m-%d")
                day_dirs.append(entry)
            except ValueError:
                for sub in entry.iterdir():
                    if sub.is_dir():
                        day_dirs.append(sub)
        for day_dir in day_dirs:
            try:
                day_dt = datetime.strptime(day_dir.name, "%Y-%m-%d").replace(tzinfo=timezone.utc)
            except ValueError:
                continue
            if day_dt >= cutoff:
                continue
            for f in day_dir.rglob("*"):
                if f.is_file() and f.suffix.lower() in binary_exts:
                    freed_bytes += f.stat().st_size
                    f.unlink()
                    removed_files += 1
    return {
        "status": "PRUNED",
        "ttl_days": ttl_days,
        "removed_files": removed_files,
        "freed_mb": round(freed_bytes / (1024**2), 2),
    }


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="zrc-harvest", description="ŽYREN Harvester v1.3 CLI")
    p.add_argument("--root", type=Path, default=None, help="Override harvester worktree root")
    sub = p.add_subparsers(dest="command", required=True)

    sub.add_parser("doctor", help="Check API keys (presence only), JS runtime, disk, and models.yaml")
    sub.add_parser("status", help="Show NIM telemetry, source health, item counts, and recent runs")

    p_plan = sub.add_parser("plan", help="Generate or refresh weekly query plan for a topic")
    p_plan.add_argument("--topic", default="path-tracing-neural-rendering")
    p_plan.add_argument("--refresh", action="store_true")

    p_run = sub.add_parser("run", help="Run a single atomic Dual-Direction harvest cycle")
    p_run.add_argument("--topic", default="path-tracing-neural-rendering")
    p_run.add_argument("--once", action="store_true", default=True)
    p_run.add_argument("--mode", choices=["dual", "forward", "backward"], default="dual")
    p_run.add_argument("--drill-pages", type=int, default=None)
    p_run.add_argument("--dry-run", action="store_true")
    p_run.add_argument("--seminal", action="store_true")
    p_run.add_argument("--max-downloads", type=int, default=None)
    p_run.add_argument("--skip-captions", action="store_true")
    p_run.add_argument("--auto-promote", action="store_true", help="Automatically promote committed batches into ZRC v1.0")
    p_run.add_argument("--clone-repos", action="store_true")
    p_run.add_argument("--zrc-root", type=Path, default=None)

    p_cur = sub.add_parser("cursors", help="Inspect or reset Dual-Direction Forward/Backward cursors")
    p_cur.add_argument("--topic", default="path-tracing-neural-rendering")
    p_cur.add_argument("--reset", action="store_true")
    p_cur.add_argument("--source", default=None)

    p_prom = sub.add_parser("promote", help="Promote harvested UTC batches into isolated ZRC v1.1 projects")
    p_prom.add_argument("target", nargs="?", default=None, help="Optional MANIFEST.json or slot directory")
    p_prom.add_argument("--topic", default=None, help="Optional topic slug to promote (defaults to all topics)")
    p_prom.add_argument("--since-watermark", action="store_true")
    p_prom.add_argument("--zrc-root", type=Path, default=None)
    p_prom.add_argument("--clone-repos", action="store_true")

    p_prune = sub.add_parser("prune", help="Evict unpromoted raw binaries older than TTL days")
    p_prune.add_argument("--ttl-days", type=int, default=14)

    p_ui = sub.add_parser("ui", help="Launch local Mission Control Web UI (127.0.0.1:8787)")
    p_ui.add_argument("--host", default="127.0.0.1")
    p_ui.add_argument("--port", type=int, default=8787)
    p_ui.add_argument("--no-browser", action="store_true")
    p_ui.add_argument("--zrc-root", type=Path, default=None)

    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    paths = HarvesterPaths(args.root)
    load_env_safely(paths)

    if args.command == "doctor":
        print(json.dumps(cmd_doctor(paths), indent=2))
        return 0

    if args.command == "status":
        print(json.dumps(cmd_status(paths), indent=2))
        return 0

    if args.command == "prune":
        print(json.dumps(cmd_prune(paths, ttl_days=args.ttl_days), indent=2))
        return 0

    if args.command == "plan":
        paths.ensure_dirs()
        models_cfg = load_models_config(paths)
        topic = load_topic_config(paths, args.topic)
        store = HarvesterStore(paths.db_path)
        gw = NIMGateway(models_cfg, store)
        orch = HarvesterOrchestrator(paths, models_cfg, topic, store, gw)
        plan = asyncio.run(orch.ensure_query_plan(force_refresh=args.refresh))
        print(json.dumps(plan.model_dump(), indent=2))
        return 0

    if args.command == "cursors":
        paths.ensure_dirs()
        store = HarvesterStore(paths.db_path)
        if args.reset:
            deleted = store.reset_cursors(args.topic, source=args.source)
            print(json.dumps({"status": "RESET", "topic": args.topic, "source": args.source or "ALL", "deleted": deleted}, indent=2))
        else:
            print(json.dumps(store.list_cursors(args.topic), indent=2))
        return 0

    if args.command == "run":
        paths.ensure_dirs()
        models_cfg = load_models_config(paths)
        topic = load_topic_config(paths, args.topic)
        store = HarvesterStore(paths.db_path)
        gw = NIMGateway(models_cfg, store)
        zrc_root = args.zrc_root or _default_zrc_root(paths)
        orch = HarvesterOrchestrator(paths, models_cfg, topic, store, gw, zrc_root=zrc_root)
        res = asyncio.run(
            orch.run_once(
                mode=args.mode,
                drill_pages=args.drill_pages,
                dry_run=args.dry_run,
                seminal_backfill=args.seminal,
                max_downloads=args.max_downloads,
                skip_captions=args.skip_captions,
            )
        )
        if args.auto_promote and not args.dry_run and res.get("status") == "COMMITTED":
            prom = promote_since_watermark(
                paths, store, zrc_root, clone_repos=args.clone_repos, topic_slug=topic.slug
            )
            res["auto_promote"] = prom
        print(json.dumps(res, indent=2))
        return 0

    if args.command == "promote":
        paths.ensure_dirs()
        store = HarvesterStore(paths.db_path)
        zrc_root = (args.zrc_root or _default_zrc_root(paths)).resolve()
        if args.target:
            tpath = Path(args.target)
            mp = tpath / "MANIFEST.json" if tpath.is_dir() else tpath
            res = promote_manifest(paths, store, mp, zrc_root, clone_repos=args.clone_repos, topic_slug=args.topic)
        else:
            res = promote_since_watermark(paths, store, zrc_root, clone_repos=args.clone_repos, topic_slug=args.topic)
        print(json.dumps(res, indent=2))
        return 0

    if args.command == "ui":
        import uvicorn
        from zrc_harvester.ui.server import create_app

        # Enforce strictly localhost binding for safety
        host = args.host if args.host in ("127.0.0.1", "localhost") else "127.0.0.1"
        zrc_root = (args.zrc_root or _default_zrc_root(paths)).resolve()
        app = create_app(paths=paths, zrc_root=zrc_root)
        url = f"http://{host}:{args.port}"
        if not args.no_browser:
            webbrowser.open(url)
        # Single worker strictly required on Windows for SQLite WAL stability
        uvicorn.run(app, host=host, port=args.port, workers=1, log_level="warning")
        return 0

    return 1


if __name__ == "__main__":
    sys.exit(main())
