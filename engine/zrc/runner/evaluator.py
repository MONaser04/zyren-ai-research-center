"""Hermetic python -I domain evaluator with canonical verifier tree SHA pinning & receipt emission."""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Optional

from zrc.config import BudgetConfig, ZRCPaths
from zrc.runner.gpu_lock import acquire_gpu_lock
from zrc.runner.predicates import PredicateSpec, evaluate_predicate
from zrc.runner.stall import record_outcome_and_check_stall
from zrc.storage.blobs import utc_now_iso
from zrc.storage.receipts import new_ulid, record_hep_event, write_receipt


PIN_RE = re.compile(r"pinned_verifier_tree_sha[`:\s]+`?([a-fA-F0-9]{16,64}|UNPINNED_BOOTSTRAP)`?")


def compute_canonical_verifier_sha(domain_dir: Path) -> str:
    """
    Compute a canonical cross-OS (CRLF->LF normalized, POSIX relative path sorted) SHA-256
    over eval.py and all files under verifiers/ inside the domain pack.
    """
    h = hashlib.sha256()
    targets: list[Path] = []
    eval_py = domain_dir / "eval.py"
    if eval_py.exists():
        targets.append(eval_py)
    verifiers_dir = domain_dir / "verifiers"
    if verifiers_dir.exists():
        for p in sorted(verifiers_dir.rglob("*")):
            if p.is_file() and "__pycache__" not in p.parts and p.suffix != ".pyc":
                targets.append(p)

    for p in sorted(targets, key=lambda x: str(x.relative_to(domain_dir)).replace("\\", "/")):
        rel = str(p.relative_to(domain_dir)).replace("\\", "/")
        raw = p.read_bytes().replace(b"\r\n", b"\n")
        h.update(rel.encode("utf-8") + b"\x00")
        h.update(raw + b"\x00")
    return h.hexdigest()


def read_pinned_verifier_sha(paths: ZRCPaths) -> Optional[str]:
    if not paths.anchor_spec.exists():
        return None
    text = paths.anchor_spec.read_text(encoding="utf-8")
    m = PIN_RE.search(text)
    return m.group(1) if m else None


def pin_verifier_sha(paths: ZRCPaths, domain_id: str) -> str:
    domain_dir = paths.domains / domain_id
    if not domain_dir.exists():
        raise FileNotFoundError(f"Domain pack not found: {domain_dir}")
    digest = compute_canonical_verifier_sha(domain_dir)
    if paths.anchor_spec.exists():
        text = paths.anchor_spec.read_text(encoding="utf-8")
        if PIN_RE.search(text):
            new_text = PIN_RE.sub(f"pinned_verifier_tree_sha`: `{digest}`", text, count=1)
        else:
            new_text = text.rstrip() + f"\n- `pinned_verifier_tree_sha`: `{digest}`\n"
        paths.anchor_spec.write_text(new_text, encoding="utf-8")
    return digest


def _git_metadata(root: Path) -> dict[str, Any]:
    def _run(args: list[str]) -> str:
        try:
            proc = subprocess.run(
                ["git", "-C", str(root), *args],
                capture_output=True,
                text=True,
                timeout=10,
            )
            return proc.stdout.strip() if proc.returncode == 0 else ""
        except Exception:
            return ""

    branch = _run(["rev-parse", "--abbrev-ref", "HEAD"]) or "no-git"
    commit = _run(["rev-parse", "HEAD"]) or "uncommitted"
    status = _run(["status", "--porcelain"])
    return {
        "branch": branch,
        "commit_sha": commit,
        "dirty_worktree": bool(status),
    }


def _truncate_log(text: str, max_bytes: int) -> str:
    encoded = text.encode("utf-8", errors="replace")
    if len(encoded) <= max_bytes:
        return text
    head = encoded[: max_bytes // 2].decode("utf-8", errors="ignore")
    tail = encoded[-(max_bytes // 2) :].decode("utf-8", errors="ignore")
    return f"{head}\n... [TRUNCATED {len(encoded) - max_bytes} BYTES] ...\n{tail}"


def run_domain_evaluation(
    paths: ZRCPaths,
    budget: BudgetConfig,
    domain_id: str,
    hypothesis_id: str,
    suite: str = "smoke",
    predicate: Optional[PredicateSpec] = None,
    candidate_script: Optional[Path] = None,
    session_id: str = "default",
    worker_id: str = "main",
    device_id: str = "0",
    allow_unpinned: bool = False,
    sign_receipts: bool = True,
) -> dict[str, Any]:
    """
    Execute a domain pack evaluator hermetically (`python -I`), verify pinned verifier SHA,
    compute deterministic predicate verdict, emit signed per-run receipt + HEP event,
    and append [STALL_BREAKER] at output tail if stuck.
    """
    paths.ensure_dirs()
    domain_dir = paths.domains / domain_id
    eval_script = domain_dir / "eval.py"
    if not eval_script.exists():
        raise FileNotFoundError(f"Domain evaluator not found: {eval_script}")

    current_sha = compute_canonical_verifier_sha(domain_dir)
    pinned_sha = read_pinned_verifier_sha(paths)
    pin_verified = False

    if pinned_sha and pinned_sha != "UNPINNED_BOOTSTRAP":
        if current_sha != pinned_sha:
            if not allow_unpinned:
                raise PermissionError(
                    "VERIFIER_TAMPER_DETECTED: Canonical verifier tree SHA mismatch!\n"
                    f"  Expected (pinned): {pinned_sha}\n"
                    f"  Observed (actual): {current_sha}\n"
                    "Refusing to run evaluation. Revert verifier changes or have a human run `zrc pin-verifiers`."
                )
        else:
            pin_verified = True
    elif not allow_unpinned and pinned_sha != "UNPINNED_BOOTSTRAP":
        raise PermissionError("Verifier tree SHA is not pinned in vault/ANCHOR_SPEC.md.")

    run_ulid = new_ulid()
    run_blob_dir = paths.runs_blobs / run_ulid
    run_blob_dir.mkdir(parents=True, exist_ok=True)
    result_json_path = run_blob_dir / "eval_output.json"

    cmd = [
        sys.executable,
        "-I",  # Hermetic isolated mode: ignores CWD, PYTHONPATH, and user site-packages
        str(eval_script),
        "--suite",
        suite,
        "--output-dir",
        str(run_blob_dir),
        "--result-json",
        str(result_json_path),
    ]
    if candidate_script is not None:
        cmd.extend(["--candidate", str(candidate_script.resolve())])

    # Clean minimal environment (UTF-8 enforced on Windows)
    clean_env = {
        k: v
        for k, v in os.environ.items()
        if k.upper() in {"PATH", "SYSTEMROOT", "TEMP", "TMP", "HOME", "USERPROFILE", "CUDA_VISIBLE_DEVICES", "VIRTUAL_ENV"}
    }
    clean_env["PYTHONUTF8"] = "1"
    clean_env["PYTHONIOENCODING"] = "utf-8"

    t0 = time.perf_counter()
    with acquire_gpu_lock(paths, device_id=device_id):
        proc = subprocess.run(
            cmd,
            cwd=str(run_blob_dir),  # Never run in repo root to prevent shadowing imports
            env=clean_env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=budget.runner.max_wall_minutes * 60,
        )
    wall_s = round(time.perf_counter() - t0, 3)

    raw_trace = {
        "returncode": proc.returncode,
        "wall_seconds": wall_s,
        "stdout": _truncate_log(proc.stdout, budget.runner.failure_log_max_bytes),
        "stderr": _truncate_log(proc.stderr, budget.runner.failure_log_max_bytes),
    }
    raw_trace_path = run_blob_dir / "raw_trace.json"
    raw_trace_path.write_text(json.dumps(raw_trace, indent=2, ensure_ascii=True), encoding="utf-8")

    eval_data: dict[str, Any] = {}
    if result_json_path.exists():
        eval_data = json.loads(result_json_path.read_text(encoding="utf-8"))

    metrics = eval_data.get("metrics", {})
    invariants_passed = bool(eval_data.get("invariants_passed", False)) and proc.returncode == 0
    seeds_evaluated = int(eval_data.get("seeds_evaluated", 1))
    artifacts = dict(eval_data.get("artifacts", {}))
    artifacts["raw_trace"] = str(raw_trace_path.resolve())

    # Normalize artifact paths to repo-relative POSIX strings when inside workspace
    for k, v in list(artifacts.items()):
        p = Path(v)
        if p.is_absolute():
            try:
                artifacts[k] = str(p.resolve().relative_to(paths.root)).replace("\\", "/")
            except ValueError:
                artifacts[k] = str(p)

    if predicate is None:
        predicate = PredicateSpec(
            metric=eval_data.get("default_predicate", {}).get("metric", "white_furnace_max_err"),
            op=eval_data.get("default_predicate", {}).get("op", "<="),
            threshold=float(eval_data.get("default_predicate", {}).get("threshold", 0.02)),
            min_seeds=int(eval_data.get("default_predicate", {}).get("min_seeds", 1)),
        )

    pred_result = evaluate_predicate(
        predicate,
        metrics=metrics,
        seeds_evaluated=seeds_evaluated,
        invariants_passed=invariants_passed,
    )

    git_info = _git_metadata(paths.root)
    git_info["verifier_tree_sha"] = current_sha
    git_info["verifier_pin_verified"] = pin_verified

    receipt: dict[str, Any] = {
        "schema_version": "zrc.receipt.v1",
        "run_ulid": run_ulid,
        "timestamp_utc": utc_now_iso(),
        "domain_id": domain_id,
        "hypothesis_id": hypothesis_id,
        "suite": suite,
        "wall_seconds": wall_s,
        "returncode": proc.returncode,
        "invariants_passed": invariants_passed,
        "invariants_detail": eval_data.get("invariants_detail", {}),
        "git": git_info,
        "predicate": pred_result,
        "metrics": metrics,
        "artifacts": artifacts,
    }

    receipt_path = write_receipt(paths, receipt, sign=sign_receipts)
    record_hep_event(
        paths,
        hypothesis_id=hypothesis_id,
        domain_id=domain_id,
        run_ulid=run_ulid,
        verdict=pred_result["verdict"],
        predicate=pred_result,
        worker_id=worker_id,
        note=pred_result.get("reason", ""),
    )

    succeeded = pred_result["verdict"] == "SUPPORTED"
    err_summary = proc.stderr or eval_data.get("error", "") or pred_result.get("reason", "")
    stall_directive = record_outcome_and_check_stall(
        paths,
        session_id=session_id,
        worker_id=worker_id,
        succeeded=succeeded,
        error_text=err_summary,
        threshold=budget.runner.max_consecutive_build_fails,
    )

    out = {
        "run_ulid": run_ulid,
        "receipt_path": str(receipt_path),
        "verdict": pred_result["verdict"],
        "invariants_passed": invariants_passed,
        "metrics": metrics,
        "artifacts": artifacts,
        "wall_seconds": wall_s,
    }
    if stall_directive:
        out["stall_breaker"] = stall_directive
    return out
