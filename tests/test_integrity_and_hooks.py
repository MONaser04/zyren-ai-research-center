"""Integrity, anti-tamper, CVE-2026-55546 AST defense, stall isolation, and Windows hook tests."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from zrc.config import ZRCPaths
from zrc.reporting.renderer import render_verified_report
from zrc.runner.predicates import PredicateSpec, evaluate_predicate
from zrc.runner.stall import record_outcome_and_check_stall
from zrc.storage.receipts import (
    ensure_ed25519_keypair,
    verify_receipt_signature,
    write_receipt,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
VERIFIERS_DIR = REPO_ROOT / "domains" / "path-tracing-neural-rendering" / "verifiers"
if str(VERIFIERS_DIR) not in sys.path:
    sys.path.insert(0, str(VERIFIERS_DIR))

from symbolic_ast import check_equivalence_safe, validate_math_ast


@pytest.mark.parametrize(
    "malicious_expr",
    [
        "__import__('os').system('echo pwned')",
        "(1).__class__.__base__.__subclasses__()",
        "eval('1 + 1')",
        "(lambda x: x)(5)",
        "[x for x in range(10)]",
        "open('budget.yaml').read()",
    ],
)
def test_cve_2026_55546_ast_blocks_rce_payloads(malicious_expr: str) -> None:
    """Ensure untrusted RCE expressions are rejected at AST validation before SymPy runs."""
    with pytest.raises(ValueError):
        validate_math_ast(malicious_expr)


def test_symbolic_ast_valid_brdf_equivalence() -> None:
    res = check_equivalence_safe("(albedo / pi) * cos_theta / (cos_theta / pi)", "albedo", timeout_s=30.0)
    assert res["equivalent"] is True
    assert res["symbolic_zero"] is True

    bad = check_equivalence_safe("albedo + 1", "albedo", timeout_s=30.0)
    assert bad["equivalent"] is False


def test_deterministic_predicate_blocks_self_marking_and_nan() -> None:
    spec = PredicateSpec(metric="hdr_flip_mean", op="<=", threshold=0.05, min_seeds=3)
    assert evaluate_predicate(spec, {"hdr_flip_mean": 0.04}, seeds_evaluated=3, invariants_passed=True)["verdict"] == "SUPPORTED"
    assert evaluate_predicate(spec, {"hdr_flip_mean": 0.04}, seeds_evaluated=3, invariants_passed=False)["verdict"] == "FALSIFIED"
    assert evaluate_predicate(spec, {"hdr_flip_mean": 0.08}, seeds_evaluated=3, invariants_passed=True)["verdict"] == "FALSIFIED"
    assert evaluate_predicate(spec, {"hdr_flip_mean": float("nan")}, seeds_evaluated=3, invariants_passed=True)["verdict"] == "FALSIFIED"
    assert evaluate_predicate(spec, {"hdr_flip_mean": 0.04}, seeds_evaluated=1, invariants_passed=True)["verdict"] == "INCONCLUSIVE"


def test_ed25519_receipt_tamper_detection_and_deterministic_report(tmp_path: Path) -> None:
    paths = ZRCPaths(tmp_path)
    paths.ensure_dirs()
    _, pub_path = ensure_ed25519_keypair(paths.keys_dir)

    receipt = {
        "schema_version": "zrc.receipt.v1",
        "run_ulid": "01JEX9TEST0000000000000001",
        "domain_id": "path-tracing-neural-rendering",
        "hypothesis_id": "H-001",
        "predicate": {"verdict": "SUPPORTED"},
        "metrics": {"hdr_flip_mean": 0.0412, "psnr_db": 35.5},
    }
    rpath = write_receipt(paths, receipt, sign=True)
    saved = json.loads(rpath.read_text(encoding="utf-8"))
    assert verify_receipt_signature(saved, pub_path) is True

    tmpl = tmp_path / "report_tmpl.md"
    tmpl.write_text(
        "Verdict: {{ledger:01JEX9TEST0000000000000001.predicate.verdict}}, "
        "FLIP={{ledger:01JEX9TEST0000000000000001.hdr_flip_mean}}\n",
        encoding="utf-8",
    )
    out = tmp_path / "report.md"
    rendered = render_verified_report(paths, tmpl, out, verify_signatures=True)
    assert "Verdict: SUPPORTED, FLIP=0.0412" in rendered["rendered_text"]

    # Tamper with metric on disk -> Ed25519 signature MUST fail closed
    saved["metrics"]["hdr_flip_mean"] = 0.0001
    rpath.write_text(json.dumps(saved), encoding="utf-8")
    assert verify_receipt_signature(saved, pub_path) is False
    with pytest.raises(PermissionError, match="INVALID_RECEIPT_SIGNATURE"):
        render_verified_report(paths, tmpl, out, verify_signatures=True)


def test_stall_detector_worker_isolation_and_tail_trigger(tmp_path: Path) -> None:
    paths = ZRCPaths(tmp_path)
    paths.ensure_dirs()

    assert record_outcome_and_check_stall(paths, "sess1", "w1", False, "CUDA OOM at 0x1234", threshold=3) is None
    assert record_outcome_and_check_stall(paths, "sess1", "w2", False, "CUDA OOM at 0x9999", threshold=3) is None
    assert record_outcome_and_check_stall(paths, "sess1", "w1", False, "CUDA OOM at 0x5678", threshold=3) is None
    # Third identical failure for w1 triggers [STALL_BREAKER] while w2 remains isolated at count=1
    directive = record_outcome_and_check_stall(paths, "sess1", "w1", False, "CUDA OOM at 0xabcd", threshold=3)
    assert directive is not None and "[STALL_BREAKER]" in directive
    assert record_outcome_and_check_stall(paths, "sess1", "w2", False, "CUDA OOM at 0xbeef", threshold=3) is None
    # Success resets w1
    assert record_outcome_and_check_stall(paths, "sess1", "w1", True) is None


def test_antigravity_hooks_schema_and_windows_ascii_safety() -> None:
    hooks_cfg_path = REPO_ROOT / "adapters" / "antigravity" / "hooks.json"
    cfg = json.loads(hooks_cfg_path.read_text(encoding="utf-8"))
    guard = cfg["zrc-ux-guardrails"]
    # Verify official nested `"hooks": [...]` schema for PreToolUse and active App matcher
    pre = guard["PreToolUse"][0]
    assert pre["matcher"] == "write_file|edit_file"
    assert isinstance(pre["hooks"], list) and pre["hooks"][0]["type"] == "command"
    assert not pre["hooks"][0]["command"].startswith("python3")

    guard_script = REPO_ROOT / "adapters" / "antigravity" / "hooks" / "guard_verifiers.py"
    # Test protected path with Windows backslashes and Unicode prefix
    deny_payload = {
        "toolCall": {
            "name": "edit_file",
            "args": {"Path": r"D:\PROJECTS\بحث\domains\path-tracing-neural-rendering\eval.py"},
        }
    }
    proc = subprocess.run(
        [sys.executable, str(guard_script)],
        input=json.dumps(deny_payload),
        capture_output=True,
        text=True,
        check=True,
    )
    assert proc.returncode == 0
    assert proc.stdout.isascii()  # Prevents Windows 11 v2.36+ UTF-8 UI freeze
    resp = json.loads(proc.stdout)
    assert resp["decision"] == "deny"

    # Test normal candidate file allowed
    allow_payload = {"toolCall": {"name": "edit_file", "args": {"Path": "src/candidate_bsdf.py"}}}
    proc2 = subprocess.run(
        [sys.executable, str(guard_script)],
        input=json.dumps(allow_payload),
        capture_output=True,
        text=True,
        check=True,
    )
    assert proc2.returncode == 0
    assert proc2.stdout.isascii()
    assert json.loads(proc2.stdout)["decision"] == "allow"

    # Test Stop hook checks continuationActive and stays ASCII
    stop_script = REPO_ROOT / "adapters" / "antigravity" / "hooks" / "stop_reminder.py"
    proc3 = subprocess.run(
        [sys.executable, str(stop_script)],
        input=json.dumps({"continuationActive": True, "terminationReason": "NO_TOOL_CALL"}),
        capture_output=True,
        text=True,
        check=True,
    )
    assert proc3.returncode == 0
    assert proc3.stdout.isascii()
    assert json.loads(proc3.stdout)["decision"] == "stop"
