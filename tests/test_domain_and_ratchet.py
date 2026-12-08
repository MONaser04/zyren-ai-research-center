"""End-to-end Domain Pack #1 physics, visual contact sheet, tamper rejection, blind critique & ratchet tests."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest
from PIL import Image

from zrc.config import BudgetConfig, ZRCPaths
from zrc.critic.blind_review import build_critique_bundle
from zrc.runner.evaluator import pin_verifier_sha, run_domain_evaluation
from zrc.runner.predicates import PredicateSpec
from zrc.runner.ratchet import run_ratchet_loop

REPO_ROOT = Path(__file__).resolve().parent.parent


def _setup_isolated_workspace(tmp_path: Path) -> ZRCPaths:
    """Copy minimal ZRC structure into a temp Git repo for isolated E2E testing."""
    shutil.copytree(
        REPO_ROOT / "domains" / "path-tracing-neural-rendering",
        tmp_path / "domains" / "path-tracing-neural-rendering",
    )
    shutil.copy2(REPO_ROOT / "budget.yaml", tmp_path / "budget.yaml")
    shutil.copy2(REPO_ROOT / "AGENTS.md", tmp_path / "AGENTS.md")
    paths = ZRCPaths(tmp_path)
    paths.ensure_dirs()
    repo_paths = ZRCPaths(REPO_ROOT)
    shutil.copy2(repo_paths.anchor_spec, paths.anchor_spec)
    shutil.copy2(repo_paths.dead_ends, paths.dead_ends)
    return paths


def test_gate0_domain_eval_visual_sheet_and_tamper_rejection(tmp_path: Path) -> None:
    paths = _setup_isolated_workspace(tmp_path)
    budget = BudgetConfig()

    # 1. Pin verifiers and execute Gate 0 hermetic evaluation
    pinned = pin_verifier_sha(paths, "path-tracing-neural-rendering")
    assert len(pinned) == 64

    res = run_domain_evaluation(
        paths=paths,
        budget=budget,
        domain_id="path-tracing-neural-rendering",
        hypothesis_id="H-000",
        suite="smoke",
    )
    assert res["verdict"] == "SUPPORTED"
    assert res["invariants_passed"] is True
    assert res["metrics"]["white_furnace_max_err"] <= 0.02
    assert res["metrics"]["reciprocity_max_err"] <= 1e-6
    assert res["metrics"]["chi2_p_value"] >= 0.01
    assert -1.30 <= res["metrics"]["relmse_slope"] <= -0.70
    assert res["metrics"]["nan_inf_count"] == 0

    # Verify 4-panel visual diagnostic contact sheet exists and is a valid WebP image
    cs_rel = res["artifacts"]["contact_sheet"]
    cs_path = paths.root / cs_rel
    assert cs_path.exists()
    with Image.open(cs_path) as img:
        assert img.width >= 400 and img.height >= 200

    # 2. Blind critique bundle ($0 mode)
    bundle = build_critique_bundle(paths, res["run_ulid"])
    bpath = Path(bundle["bundle_path"])
    assert bpath.exists()
    btext = bpath.read_text(encoding="utf-8")
    assert res["run_ulid"] in btext
    assert "PROMOTE" in btext and "REJECT" in btext

    # 3. Energy-violating candidate MUST be deterministically FALSIFIED
    bad_cand = tmp_path / "bad_candidate.py"
    bad_cand.write_text("ALBEDO = 1.45\nNOISE_SCALE = 0.28\nBIAS_OFFSET = 0.25\n", encoding="utf-8")
    bad_res = run_domain_evaluation(
        paths=paths,
        budget=budget,
        domain_id="path-tracing-neural-rendering",
        hypothesis_id="H-BAD",
        suite="smoke",
        candidate_script=bad_cand,
    )
    assert bad_res["invariants_passed"] is False
    assert bad_res["verdict"] == "FALSIFIED"

    # 4. Tampering with eval.py MUST raise PermissionError
    eval_py = tmp_path / "domains" / "path-tracing-neural-rendering" / "eval.py"
    eval_py.write_text(eval_py.read_text(encoding="utf-8") + "\n# tampered\n", encoding="utf-8")
    with pytest.raises(PermissionError, match="VERIFIER_TAMPER_DETECTED"):
        run_domain_evaluation(
            paths=paths,
            budget=budget,
            domain_id="path-tracing-neural-rendering",
            hypothesis_id="H-TAMPER",
            suite="smoke",
        )


def test_git_worktree_ratchet_loop_keep_and_revert(tmp_path: Path) -> None:
    paths = _setup_isolated_workspace(tmp_path)
    budget = BudgetConfig()
    budget.runner.max_no_improve_evals = 3
    pin_verifier_sha(paths, "path-tracing-neural-rendering")

    # Initialize temp git repo so git worktree ratchet operates end-to-end
    subprocess.run(["git", "-C", str(tmp_path), "init", "-b", "main"], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(tmp_path), "config", "user.email", "test@zrc.local"], check=True)
    subprocess.run(["git", "-C", str(tmp_path), "config", "user.name", "ZRC Test"], check=True)
    (tmp_path / "candidate_notes.txt").write_text("baseline\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(tmp_path), "add", "-A"], check=True)
    subprocess.run(["git", "-C", str(tmp_path), "commit", "-m", "initial"], check=True, capture_output=True)

    def _mutator(wt_dir: Path, step: int, best: dict | None) -> bool:
        (wt_dir / "candidate_notes.txt").write_text(f"step-{step}\n", encoding="utf-8")
        return True

    summary = run_ratchet_loop(
        paths=paths,
        budget=budget,
        domain_id="path-tracing-neural-rendering",
        hypothesis_id="H-RATCHET",
        primary_metric="hdr_flip_mean",
        minimize=True,
        suite="smoke",
        max_iterations=2,
        mutator_fn=_mutator,
    )
    assert len(summary["steps"]) == 2
    assert summary["steps"][0]["action"] == "KEEP_COMMIT"
    assert summary["best_metrics"] is not None
    assert Path(summary["summary_path"]).exists()
