"""Typed ZRC v1.1 promotion bridge: routes each topic into its physically isolated ZRC project (`--project <slug>`)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

from zrc_harvester.config import HarvesterPaths
from zrc_harvester.state.store import HarvesterStore


def _extract_manifest_meta(mpath: Path) -> tuple[str, str]:
    """Return (slot_utc, topic_slug) cleanly for both topic-scoped and legacy harvest folders."""
    slot = f"{mpath.parent.parent.name}/{mpath.parent.name}"
    topic_slug = ""
    try:
        data = json.loads(mpath.read_text(encoding="utf-8"))
        slot = str(data.get("slot_utc") or slot)
        topic_slug = str(data.get("topic_slug") or "")
    except Exception:
        pass
    if not topic_slug:
        # Infer from harvest/<topic_slug>/<YYYY-MM-DD>/<slot>/MANIFEST.json if present
        parent_day = mpath.parent.parent
        maybe_topic = parent_day.parent.name
        if maybe_topic and maybe_topic != "harvest":
            topic_slug = maybe_topic
    return slot, topic_slug


def find_pending_manifests(
    paths: HarvesterPaths,
    since_watermark: str | None = None,
    *,
    topic_slug: str | None = None,
) -> list[Path]:
    """Return sorted MANIFEST.json files strictly newer than watermark, supporting both scoped & legacy slot layouts."""
    if not paths.harvest_dir.exists():
        return []
    candidates: list[Path] = []
    # 1. New v1.3 topic-scoped layout: harvest/<topic_slug>/<YYYY-MM-DD>/<slot>/MANIFEST.json
    if topic_slug:
        scoped_root = paths.harvest_dir / topic_slug
        if scoped_root.is_dir():
            candidates.extend(scoped_root.glob("*/*/MANIFEST.json"))
    else:
        candidates.extend(paths.harvest_dir.glob("*/*/*/MANIFEST.json"))
    # 2. Legacy layout: harvest/<YYYY-MM-DD>/<slot>/MANIFEST.json
    candidates.extend(paths.harvest_dir.glob("*/*/MANIFEST.json"))

    seen: set[Path] = set()
    manifests: list[tuple[str, Path]] = []
    for mpath in candidates:
        rp = mpath.resolve()
        if rp in seen:
            continue
        seen.add(rp)
        slot, m_topic = _extract_manifest_meta(mpath)
        if topic_slug and m_topic and m_topic != topic_slug:
            continue
        if topic_slug and not m_topic and topic_slug != "path-tracing-neural-rendering":
            continue
        if since_watermark and slot <= since_watermark:
            continue
        manifests.append((slot, mpath))
    manifests.sort(key=lambda x: x[0])
    return [p for _, p in manifests]


def _zrc_uses_multi_project(zrc_root: Path) -> bool:
    return (zrc_root / ".zrc" / "projects").is_dir() or (zrc_root / "vault" / "projects").is_dir()


def _run_zrc_cli(zrc_root: Path, args: list[str]) -> tuple[int, str, str]:
    venv_py_win = zrc_root / ".venv" / "Scripts" / "python.exe"
    venv_py_posix = zrc_root / ".venv" / "bin" / "python"
    if venv_py_win.is_file():
        cmd = [str(venv_py_win), "-m", "zrc.cli", *args]
    elif venv_py_posix.is_file():
        cmd = [str(venv_py_posix), "-m", "zrc.cli", *args]
    elif (zrc_root / "engine" / "zrc" / "cli.py").is_file():
        cmd = [sys.executable, "-m", "zrc.cli", *args]
    else:
        cmd = ["uv", "run", "zrc", *args]
    env = {k: v for k, v in os.environ.items() if k != "VIRTUAL_ENV"}
    env.setdefault("UV_LINK_MODE", "copy")
    proc = subprocess.run(
        cmd,
        cwd=str(zrc_root),
        capture_output=True,
        text=True,
        timeout=180,
        check=False,
        env=env,
    )
    return proc.returncode, proc.stdout, proc.stderr


def ensure_zrc_project(
    zrc_root: Path,
    project_slug: str,
    *,
    title: str | None = None,
    activate: bool = False,
) -> tuple[bool, str]:
    """Ensure the isolated ZRC v1.1 project exists (idempotent --exist-ok); optionally activate .zrc/active_project."""
    if not project_slug or not _zrc_uses_multi_project(zrc_root):
        return True, "legacy_or_empty"
    args = ["project", "create", project_slug, "--exist-ok"]
    if title:
        args.extend(["--title", title])
    if activate:
        args.append("--use")
    rc, stdout, stderr = _run_zrc_cli(zrc_root, args)
    return rc == 0, (stdout or stderr).strip()[:400]


def promote_manifest(
    paths: HarvesterPaths,
    store: HarvesterStore,
    manifest_path: Path,
    zrc_root: Path,
    *,
    clone_repos: bool = False,
    advance_watermark: bool = True,
    topic_slug: str | None = None,
    include_adjacent: bool = False,
) -> dict[str, Any]:
    """
    Promote a single atomic harvest slot into its isolated ZRC v1.1 project strictly by item.kind.
    - NEVER ingests MANIFEST.json or HOUR_REPORT.md into ZRC FTS5.
    - Skips already-PROMOTED items in O(1) via SQLite lookup scoped to (topic_slug, item_id).
    - Passes `--project <topic_slug>` whenever ZRC is running in v1.1 multi-project mode.
    """
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    slot_dir = manifest_path.parent
    slot_utc = data["slot_utc"]
    m_topic = topic_slug or str(data.get("topic_slug") or "")
    items = data.get("items", [])

    use_project_flag = bool(m_topic and _zrc_uses_multi_project(zrc_root))
    if use_project_flag:
        ensure_zrc_project(zrc_root, m_topic)

    promoted = 0
    skipped = 0
    failed = 0
    details: list[dict[str, Any]] = []

    # Fast O(1) lookup of items already promoted/dropped/tiered within this topic
    existing_states: dict[str, str] = {}
    existing_tiers: dict[str, str] = {}
    item_ids = [it["item_id"] for it in items if it.get("item_id")]
    if item_ids:
        placeholders = ",".join("?" for _ in item_ids)
        with store.connect() as conn:
            if m_topic:
                rows = conn.execute(
                    f"SELECT item_id, state, meta_json FROM items WHERE topic_slug = ? AND item_id IN ({placeholders})",
                    [m_topic, *item_ids],
                ).fetchall()
            else:
                rows = conn.execute(
                    f"SELECT item_id, state, meta_json FROM items WHERE item_id IN ({placeholders})",
                    item_ids,
                ).fetchall()
            for row in rows:
                existing_states[str(row["item_id"])] = str(row["state"])
                try:
                    m = json.loads(row["meta_json"] or "{}")
                except json.JSONDecodeError:
                    m = {}
                existing_tiers[str(row["item_id"])] = str(m.get("scope_tier") or "CORE").upper()

    for it in items:
        cur_state = existing_states.get(it["item_id"])
        if cur_state in ("PROMOTED", "DROPPED_INVALID_PDF", "DROPPED_TRIAGE", "DROPPED_DUP"):
            skipped += 1
            details.append({"item_id": it["item_id"], "kind": it.get("kind", ""), "status": f"SKIPPED_{cur_state}"})
            continue
        item_tier = str(existing_tiers.get(it["item_id"]) or it.get("scope_tier") or "CORE").upper()
        if item_tier == "ADJACENT" and not include_adjacent:
            skipped += 1
            details.append({"item_id": it["item_id"], "kind": it.get("kind", ""), "status": "SKIPPED_ADJACENT"})
            continue

        kind = it.get("kind", "")
        local_rel = it.get("local_path", "")
        artifact_path = (slot_dir / local_rel).resolve()

        if not artifact_path.is_file():
            failed += 1
            details.append({"item_id": it["item_id"], "status": "MISSING_FILE", "path": str(artifact_path)})
            continue

        if kind == "github_repo" and clone_repos:
            cli_args = ["ingest", "repo", it["canonical_url"]]
        elif kind == "arxiv_latex" and artifact_path.name.lower().endswith(".tar.gz"):
            arxiv_id = it["item_id"].removeprefix("arxiv:")
            cli_args = ["ingest", "arxiv", arxiv_id, "--source-file", str(artifact_path)]
        elif kind == "pdf":
            if artifact_path.stat().st_size < 256 or not artifact_path.read_bytes()[:5].startswith(b"%PDF-"):
                skipped += 1
                store.set_item_state(
                    it["item_id"], "DROPPED_INVALID_PDF", slot_utc=slot_utc, local_path=local_rel, topic_slug=m_topic or None
                )
                details.append({"item_id": it["item_id"], "kind": kind, "status": "SKIPPED_INVALID_PDF"})
                continue
            cli_args = ["ingest", "pdf", str(artifact_path)]
        elif kind == "pptx":
            cli_args = ["ingest", "pptx", str(artifact_path)]
        else:
            cli_args = ["ingest", "auto", str(artifact_path)]

        if use_project_flag:
            cli_args.extend(["--project", m_topic])

        rc, stdout, stderr = _run_zrc_cli(zrc_root, cli_args)
        if rc == 0:
            if "SKIPPED_DUPLICATE" in stdout:
                skipped += 1
                st = "SKIPPED_DUPLICATE"
            else:
                promoted += 1
                st = "PROMOTED"
            store.set_item_state(
                it["item_id"], "PROMOTED", slot_utc=slot_utc, local_path=local_rel, topic_slug=m_topic or None
            )
            details.append({"item_id": it["item_id"], "kind": kind, "status": st})
        else:
            failed += 1
            raw_err = (stderr or stdout or f"exit {rc}").strip()
            err_msg = raw_err[-400:] if len(raw_err) > 400 else raw_err
            details.append({"item_id": it["item_id"], "kind": kind, "status": "ERROR", "error": err_msg})
            store.log_event(
                "ERROR",
                "promote_error",
                "bridge",
                f"Failed to promote {it['item_id']} ({m_topic or 'default'}) into ZRC: {err_msg}",
            )

    if failed == 0 and advance_watermark:
        store.set_promoted_watermark(slot_utc, topic_slug=m_topic or None)

    store.log_event(
        "INFO",
        "promote",
        "bridge",
        f"Promoted slot {slot_utc} [{m_topic or 'default'}] into ZRC: {promoted} ingested, {skipped} deduped, {failed} failed",
        {"slot_utc": slot_utc, "topic_slug": m_topic, "promoted": promoted, "skipped": skipped, "failed": failed},
    )
    store.checkpoint()
    return {
        "slot_utc": slot_utc,
        "topic_slug": m_topic,
        "promoted": promoted,
        "skipped": skipped,
        "failed": failed,
        "details": details,
    }


def promote_since_watermark(
    paths: HarvesterPaths,
    store: HarvesterStore,
    zrc_root: Path,
    *,
    clone_repos: bool = False,
    topic_slug: str | None = None,
) -> dict[str, Any]:
    wm = store.get_promoted_watermark(topic_slug=topic_slug)
    manifests = find_pending_manifests(paths, since_watermark=wm, topic_slug=topic_slug)
    results = []
    prior_slot_failed = False
    for mp in manifests:
        res = promote_manifest(
            paths,
            store,
            mp,
            zrc_root,
            clone_repos=clone_repos,
            advance_watermark=not prior_slot_failed,
            topic_slug=topic_slug,
        )
        if res.get("failed", 0) > 0:
            prior_slot_failed = True
        results.append(res)
    return {
        "topic_slug": topic_slug,
        "previous_watermark": wm,
        "new_watermark": store.get_promoted_watermark(topic_slug=topic_slug),
        "slots_processed": len(results),
        "results": results,
    }
