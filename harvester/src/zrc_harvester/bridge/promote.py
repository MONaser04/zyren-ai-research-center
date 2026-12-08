"""Typed ZRC v1.0 promotion bridge: invokes main's `zrc` CLI by item.kind, zero index pollution."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from typing import Any

from zrc_harvester.config import HarvesterPaths
from zrc_harvester.state.store import HarvesterStore


def find_pending_manifests(paths: HarvesterPaths, since_watermark: str | None = None) -> list[Path]:
    """Return sorted MANIFEST.json files strictly newer than last_promoted_slot watermark."""
    if not paths.harvest_dir.exists():
        return []
    manifests: list[tuple[str, Path]] = []
    for mpath in paths.harvest_dir.glob("*/*/MANIFEST.json"):
        slot = f"{mpath.parent.parent.name}/{mpath.parent.name}"
        if since_watermark and slot <= since_watermark:
            continue
        manifests.append((slot, mpath))
    manifests.sort(key=lambda x: x[0])
    return [p for _, p in manifests]


def _run_zrc_cli(zrc_root: Path, args: list[str]) -> tuple[int, str, str]:
    venv_py_win = zrc_root / ".venv" / "Scripts" / "python.exe"
    venv_py_posix = zrc_root / ".venv" / "bin" / "python"
    if venv_py_win.is_file():
        cmd = [str(venv_py_win), "-m", "zrc.cli", *args]
    elif venv_py_posix.is_file():
        cmd = [str(venv_py_posix), "-m", "zrc.cli", *args]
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


def promote_manifest(
    paths: HarvesterPaths,
    store: HarvesterStore,
    manifest_path: Path,
    zrc_root: Path,
    *,
    clone_repos: bool = False,
    advance_watermark: bool = True,
) -> dict[str, Any]:
    """
    Promote a single atomic harvest slot into ZRC v1.0 strictly by item.kind.
    - NEVER ingests MANIFEST.json or HOUR_REPORT.md into ZRC FTS5.
    - Promotes GitHub repos as README + metadata (.md) by default; full clone only with clone_repos=True.
    - Invokes main ZRC CLI cleanly (never writes directly to main's SQLite DB).
    """
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    slot_dir = manifest_path.parent
    slot_utc = data["slot_utc"]
    items = data.get("items", [])

    promoted = 0
    skipped = 0
    failed = 0
    details: list[dict[str, Any]] = []

    # Fast O(1) lookup of items already promoted/dropped so re-scanning a stalled watermark
    # never wastes minutes re-invoking ZRC CLI on hundreds of already-promoted items.
    existing_states: dict[str, str] = {}
    item_ids = [it["item_id"] for it in items if it.get("item_id")]
    if item_ids:
        placeholders = ",".join("?" for _ in item_ids)
        with store.connect() as conn:
            for row in conn.execute(
                f"SELECT item_id, state FROM items WHERE item_id IN ({placeholders})", item_ids
            ).fetchall():
                existing_states[str(row["item_id"])] = str(row["state"])

    for it in items:
        if existing_states.get(it["item_id"]) in ("PROMOTED", "DROPPED_INVALID_PDF"):
            skipped += 1
            details.append({"item_id": it["item_id"], "kind": it.get("kind", ""), "status": "ALREADY_PROMOTED"})
            continue

        kind = it.get("kind", "")
        local_rel = it.get("local_path", "")
        artifact_path = (slot_dir / local_rel).resolve()

        if not artifact_path.is_file():
            failed += 1
            details.append({"item_id": it["item_id"], "status": "MISSING_FILE", "path": str(artifact_path)})
            continue

        # Dispatch strictly by typed item.kind (MANIFEST.json & HOUR_REPORT.md are never in `items`)
        if kind == "github_repo" and clone_repos:
            cli_args = ["ingest", "repo", it["canonical_url"]]
        elif kind == "arxiv_latex" and artifact_path.name.lower().endswith(".tar.gz"):
            arxiv_id = it["item_id"].removeprefix("arxiv:")
            cli_args = ["ingest", "arxiv", arxiv_id, "--source-file", str(artifact_path)]
        elif kind == "pdf":
            if artifact_path.stat().st_size < 256 or not artifact_path.read_bytes()[:5].startswith(b"%PDF-"):
                skipped += 1
                store.set_item_state(it["item_id"], "DROPPED_INVALID_PDF", slot_utc=slot_utc, local_path=local_rel)
                details.append({"item_id": it["item_id"], "kind": kind, "status": "SKIPPED_INVALID_PDF"})
                continue
            cli_args = ["ingest", "pdf", str(artifact_path)]
        elif kind == "pptx":
            cli_args = ["ingest", "pptx", str(artifact_path)]
        else:
            # Structured markdown artifacts: video_transcript, github_repo README, web_article, paper_meta, social_post
            cli_args = ["ingest", "auto", str(artifact_path)]

        rc, stdout, stderr = _run_zrc_cli(zrc_root, cli_args)
        if rc == 0:
            if "SKIPPED_DUPLICATE" in stdout:
                skipped += 1
                st = "SKIPPED_DUPLICATE"
            else:
                promoted += 1
                st = "PROMOTED"
            store.set_item_state(it["item_id"], "PROMOTED", slot_utc=slot_utc, local_path=local_rel)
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
                f"Failed to promote {it['item_id']} into ZRC v1.0: {err_msg}",
            )

    if failed == 0 and advance_watermark:
        cur_wm = store.get_watermark("last_promoted_slot")
        if not cur_wm or slot_utc > cur_wm:
            store.set_watermark("last_promoted_slot", slot_utc)

    store.log_event(
        "INFO",
        "promote",
        "bridge",
        f"Promoted slot {slot_utc} into ZRC v1.0: {promoted} ingested, {skipped} deduped, {failed} failed",
        {"slot_utc": slot_utc, "promoted": promoted, "skipped": skipped, "failed": failed},
    )
    store.checkpoint()
    return {
        "slot_utc": slot_utc,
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
) -> dict[str, Any]:
    wm = store.get_watermark("last_promoted_slot")
    manifests = find_pending_manifests(paths, since_watermark=wm)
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
        )
        if res.get("failed", 0) > 0:
            prior_slot_failed = True
        results.append(res)
    return {
        "previous_watermark": wm,
        "new_watermark": store.get_watermark("last_promoted_slot"),
        "slots_processed": len(results),
        "results": results,
    }
