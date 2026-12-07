"""Budget-guarded Git-worktree autonomous ratchet runner (`zrc loop`, Karpathy autoresearch pattern)."""

from __future__ import annotations

import json
import subprocess
import time
from pathlib import Path
from typing import Any, Callable, Optional

from zrc.config import BudgetConfig, ZRCPaths
from zrc.runner.evaluator import run_domain_evaluation
from zrc.runner.gpu_lock import acquire_workspace_lease
from zrc.runner.predicates import PredicateSpec
from zrc.storage.blobs import utc_now_iso


def _git(cwd: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(cwd), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=check,
    )


def _is_pareto_improvement(
    candidate_metrics: dict[str, Any],
    best_metrics: Optional[dict[str, Any]],
    primary_metric: str,
    minimize: bool = True,
) -> bool:
    if primary_metric not in candidate_metrics:
        return False
    c_val = float(candidate_metrics[primary_metric])
    if best_metrics is None or primary_metric not in best_metrics:
        return True
    b_val = float(best_metrics[primary_metric])
    return (c_val < b_val - 1e-9) if minimize else (c_val > b_val + 1e-9)


def run_ratchet_loop(
    paths: ZRCPaths,
    budget: BudgetConfig,
    domain_id: str,
    hypothesis_id: str,
    primary_metric: str,
    minimize: bool = True,
    suite: str = "smoke",
    max_iterations: int = 5,
    mutator_cmd: Optional[str] = None,
    mutator_fn: Optional[Callable[[Path, int, Optional[dict[str, Any]]], bool]] = None,
    allow_unpinned: bool = False,
) -> dict[str, Any]:
    """
    Execute a budget-bounded Git ratchet loop:
    - Acquires workspace lease (.zrc/runtime/lease.lock)
    - Creates an isolated git worktree branch `ratchet/<hypothesis_id>-<ts>`
    - Each iteration applies a candidate mutation, runs `zrc eval`, keeps commit ONLY on
      verified invariant pass + primary metric improvement, and reverts otherwise.
    - Enforces hard circuit breakers from budget.yaml (wall time, consecutive failures,
      no-improvement plateau).
    """
    if mutator_cmd is None and mutator_fn is None:
        raise ValueError("Provide either mutator_cmd or mutator_fn for `zrc loop`.")

    t_start = time.monotonic()
    max_wall_s = budget.runner.max_wall_minutes * 60.0
    branch_name = f"ratchet/{hypothesis_id.lower()}-{int(time.time())}"
    worktree_dir = paths.runtime / "worktrees" / branch_name.replace("/", "_")
    worktree_dir.parent.mkdir(parents=True, exist_ok=True)

    history: list[dict[str, Any]] = []
    best_metrics: Optional[dict[str, Any]] = None
    consecutive_fails = 0
    no_improve_streak = 0
    stop_reason = "MAX_ITERATIONS_REACHED"

    with acquire_workspace_lease(paths, mode="runner"):
        _git(paths.root, "worktree", "add", "-b", branch_name, str(worktree_dir), "HEAD")
        wt_paths = ZRCPaths(worktree_dir)
        wt_paths.ensure_dirs()
        # Keep receipts written directly to main vault ledger so they persist even after worktree cleanup
        wt_paths.ledger_runs = paths.ledger_runs
        wt_paths.hep_events = paths.hep_events
        wt_paths.runs_blobs = paths.runs_blobs
        wt_paths.keys_dir = paths.keys_dir
        wt_paths.runtime = paths.runtime

        try:
            for step in range(1, max_iterations + 1):
                elapsed = time.monotonic() - t_start
                if elapsed >= max_wall_s:
                    stop_reason = "MAX_WALL_MINUTES_EXCEEDED"
                    break
                if consecutive_fails >= budget.runner.max_consecutive_build_fails:
                    stop_reason = "CIRCUIT_BREAKER_CONSECUTIVE_FAILS"
                    break
                if no_improve_streak >= budget.runner.max_no_improve_evals:
                    stop_reason = "CIRCUIT_BREAKER_NO_IMPROVEMENT_PLATEAU"
                    break

                # Apply candidate mutation inside isolated worktree
                mut_ok = True
                if mutator_fn is not None:
                    mut_ok = bool(mutator_fn(worktree_dir, step, best_metrics))
                elif mutator_cmd is not None:
                    proc = subprocess.run(
                        mutator_cmd,
                        shell=True,
                        cwd=str(worktree_dir),
                        capture_output=True,
                        text=True,
                        timeout=120,
                    )
                    mut_ok = proc.returncode == 0

                if not mut_ok:
                    consecutive_fails += 1
                    no_improve_streak += 1
                    _git(worktree_dir, "reset", "--hard", "HEAD", check=False)
                    _git(worktree_dir, "clean", "-fd", check=False)
                    history.append({"step": step, "action": "REVERT_MUTATOR_ERROR"})
                    continue

                pred = PredicateSpec(
                    metric=primary_metric,
                    op="<=" if minimize else ">=",
                    threshold=float(best_metrics[primary_metric]) if best_metrics else (1e9 if minimize else -1e9),
                )
                res = run_domain_evaluation(
                    paths=wt_paths,
                    budget=budget,
                    domain_id=domain_id,
                    hypothesis_id=hypothesis_id,
                    suite=suite,
                    predicate=pred,
                    session_id=branch_name,
                    worker_id=f"ratchet-{step}",
                    allow_unpinned=allow_unpinned,
                )

                improved = res["invariants_passed"] and _is_pareto_improvement(
                    res["metrics"], best_metrics, primary_metric=primary_metric, minimize=minimize
                )

                if improved:
                    best_metrics = dict(res["metrics"])
                    consecutive_fails = 0
                    no_improve_streak = 0
                    status_out = _git(worktree_dir, "status", "--porcelain", check=False).stdout.strip()
                    if status_out:
                        _git(worktree_dir, "add", "-A", check=False)
                        _git(
                            worktree_dir,
                            "commit",
                            "-m",
                            f"ratchet({hypothesis_id}): step {step} {primary_metric}={best_metrics[primary_metric]} [{res['run_ulid']}]",
                            check=False,
                        )
                    history.append(
                        {
                            "step": step,
                            "run_ulid": res["run_ulid"],
                            "action": "KEEP_COMMIT",
                            "metric": best_metrics[primary_metric],
                        }
                    )
                else:
                    if not res["invariants_passed"]:
                        consecutive_fails += 1
                    else:
                        consecutive_fails = 0
                    no_improve_streak += 1
                    _git(worktree_dir, "reset", "--hard", "HEAD", check=False)
                    _git(worktree_dir, "clean", "-fd", check=False)
                    history.append(
                        {
                            "step": step,
                            "run_ulid": res["run_ulid"],
                            "action": "REVERT_NO_GAIN",
                            "metric": res["metrics"].get(primary_metric),
                        }
                    )
        finally:
            _git(paths.root, "worktree", "remove", "--force", str(worktree_dir), check=False)

    summary = {
        "schema_version": "zrc.ratchet.v1",
        "branch": branch_name,
        "hypothesis_id": hypothesis_id,
        "primary_metric": primary_metric,
        "stop_reason": stop_reason,
        "completed_at": utc_now_iso(),
        "best_metrics": best_metrics,
        "steps": history,
    }
    summary_path = paths.runtime / f"ratchet_{hypothesis_id}_{int(time.time())}.json"
    summary_path.write_text(json.dumps(summary, indent=2, ensure_ascii=True), encoding="utf-8")
    summary["summary_path"] = str(summary_path)
    return summary
