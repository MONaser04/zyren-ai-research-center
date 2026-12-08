"""Adversarial & integration tests for ZRC v1.1 Multi-Project Isolation (Database-per-Project + Shared CAS + RRF)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from zrc.cli import app
from zrc.config import ProjectNotFoundError, ZRCPaths, get_active_project
from zrc.ingest.auto import ingest_auto
from zrc.storage.db import ZRCIndexDB
from zrc.storage.projects import (
    count_blob_references,
    create_project,
    federated_search_rrf,
    migrate_legacy_to_projects,
)


def _write_md(path: Path, title: str, body: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"# {title}\n\n{body}\n", encoding="utf-8")
    return path


def test_pure_localized_bm25_idf_no_cross_domain_bleed(tmp_path: Path) -> None:
    """Adding 50 Agentic AI docs containing 'sampling' & 'cache' must NOT alter Path Tracing BM25 scores or hits."""
    create_project(tmp_path, "path-tracing", title="Path Tracing", use=True)
    create_project(tmp_path, "agentic-ai", title="Agentic AI")

    p_gfx = ZRCPaths(tmp_path, project="path-tracing")
    db_gfx = ZRCIndexDB(p_gfx.db_path)
    doc_gfx = _write_md(
        tmp_path / "inputs" / "restir.md",
        "ReSTIR Path Tracing Importance Sampling",
        "Reservoir importance sampling and neural radiance cache reduce Monte Carlo path tracing variance.",
    )
    ingest_auto(p_gfx, db_gfx, doc_gfx)

    baseline_hits = db_gfx.search_lexical("importance sampling cache", limit=5)
    assert len(baseline_hits) == 1
    baseline_score = baseline_hits[0].score

    # Flood second project with 50 Agentic AI docs using overlapping polysemous terms
    p_ai = ZRCPaths(tmp_path, project="agentic-ai")
    db_ai = ZRCIndexDB(p_ai.db_path)
    for i in range(50):
        d = _write_md(
            tmp_path / "inputs" / f"agent_{i}.md",
            f"Agentic Planning Policy Cache #{i}",
            f"Autonomous multi-agent tree search importance sampling policy cache trajectory reward step {i}.",
        )
        ingest_auto(p_ai, db_ai, d)

    # Path Tracing BM25 score and hits must be 100% identical (zero IDF collapse, zero cross-domain bleed)
    after_hits = db_gfx.search_lexical("importance sampling cache", limit=5)
    assert len(after_hits) == 1
    assert after_hits[0].source_id == baseline_hits[0].source_id
    assert after_hits[0].score == pytest.approx(baseline_score, rel=1e-9)

    # Agentic AI search returns ONLY Agentic AI hits
    ai_hits = db_ai.search_lexical("importance sampling cache", limit=5)
    assert len(ai_hits) == 5
    assert all("restir" not in h.source_id.lower() for h in ai_hits)


def test_reject_by_default_unknown_project(tmp_path: Path) -> None:
    """Unknown project slugs must be hard-rejected and NEVER silently fall back to another project."""
    create_project(tmp_path, "path-tracing", use=True)
    with pytest.raises(ProjectNotFoundError):
        ZRCPaths(tmp_path, project="nonexistent-domain")

    runner = CliRunner()
    res = runner.invoke(app, ["search", "sampling", "--project", "nonexistent-domain", "--root", str(tmp_path)])
    assert res.exit_code == 2
    assert "PROJECT_NOT_FOUND" in res.stdout


def test_isolated_vault_memory_files_per_project(tmp_path: Path) -> None:
    """Each project has physically separate ANCHOR_SPEC, LESSONS, DEAD_ENDS, HYPOTHESES, and sources.lock.json."""
    create_project(tmp_path, "proj-alpha", title="Alpha", use=True)
    create_project(tmp_path, "proj-beta", title="Beta")

    pa = ZRCPaths(tmp_path, project="proj-alpha")
    pb = ZRCPaths(tmp_path, project="proj-beta")
    assert pa.lessons != pb.lessons
    assert pa.dead_ends != pb.dead_ends
    assert pa.anchor_spec != pb.anchor_spec
    assert pa.sources_lock != pb.sources_lock
    assert pa.db_path != pb.db_path
    assert pa.blobs == pb.blobs  # Shared CAS!

    pa.lessons.write_text("# LESSONS\n- GPU warp divergence rule\n", encoding="utf-8")
    assert "GPU warp" not in pb.lessons.read_text(encoding="utf-8")


def test_shared_cas_blob_deduplication_and_ref_counted_purge(tmp_path: Path) -> None:
    """Shared raw file is stored ONCE in .zrc/blobs/; purging from Project A preserves it for Project B."""
    create_project(tmp_path, "proj-a", use=True)
    create_project(tmp_path, "proj-b")

    shared_doc = _write_md(
        tmp_path / "inputs" / "shared_transformer.md",
        "Attention Mechanism Foundations",
        "Scaled dot-product attention is foundational for both neural rendering and agentic AI systems.",
    )
    pa = ZRCPaths(tmp_path, project="proj-a")
    pb = ZRCPaths(tmp_path, project="proj-b")
    dba = ZRCIndexDB(pa.db_path)
    dbb = ZRCIndexDB(pb.db_path)

    ingest_auto(pa, dba, shared_doc)
    ingest_auto(pb, dbb, shared_doc)
    with dba.connect() as ca:
        sid_a = str(ca.execute("SELECT source_id FROM sources LIMIT 1").fetchone()["source_id"])
    with dbb.connect() as cb:
        sid_b = str(cb.execute("SELECT source_id FROM sources LIMIT 1").fetchone()["source_id"])

    src_a = dba.get_source(sid_a)
    src_b = dbb.get_source(sid_b)
    assert src_a is not None and src_b is not None
    assert src_a["blob_path"] == src_b["blob_path"]
    blob_abs = (tmp_path / src_a["blob_path"]).resolve()
    assert blob_abs.is_file()
    assert count_blob_references(tmp_path, src_a["blob_path"], exclude_project="proj-a") == 1

    # Purge from proj-a via CLI: blob MUST survive because proj-b still references it!
    runner = CliRunner()
    r1 = runner.invoke(app, ["purge", sid_a, "--project", "proj-a", "--root", str(tmp_path)])
    assert r1.exit_code == 0, r1.stdout
    out1 = json.loads(r1.stdout)
    assert out1["blob_preserved_shared"] is True
    assert blob_abs.is_file()
    assert dba.get_source(sid_a) is None
    assert dbb.get_source(sid_b) is not None

    # Purge from proj-b: ref_count is now 0, so blob is cleanly quarantined & removed from .zrc/blobs/
    r2 = runner.invoke(app, ["purge", sid_b, "--project", "proj-b", "--root", str(tmp_path)])
    assert r2.exit_code == 0, r2.stdout
    out2 = json.loads(r2.stdout)
    assert out2["blob_preserved_shared"] is False
    assert not blob_abs.exists()


def test_opt_in_federated_search_rrf_tags_project_slug(tmp_path: Path) -> None:
    """Opt-in --all-projects search merges isolated DBs via RRF (k=60) and tags every hit with project_slug."""
    create_project(tmp_path, "proj-gfx", use=True)
    create_project(tmp_path, "proj-agents")

    ingest_auto(
        ZRCPaths(tmp_path, project="proj-gfx"),
        ZRCIndexDB(ZRCPaths(tmp_path, project="proj-gfx").db_path),
        _write_md(tmp_path / "inputs" / "g.md", "MCTS Path Guiding", "Monte Carlo tree search for ray path guiding."),
    )
    ingest_auto(
        ZRCPaths(tmp_path, project="proj-agents"),
        ZRCIndexDB(ZRCPaths(tmp_path, project="proj-agents").db_path),
        _write_md(tmp_path / "inputs" / "a.md", "MCTS Agent Planner", "Monte Carlo tree search for tool-use agents."),
    )

    fed = federated_search_rrf(tmp_path, "Monte Carlo tree search", limit=6)
    assert set(fed["searched_projects"]) == {"proj-gfx", "proj-agents"}
    found_projects = {h["project_slug"] for h in fed["lexical_hits"]}
    assert found_projects == {"proj-gfx", "proj-agents"}
    assert all(h["rrf_score"] > 0 for h in fed["lexical_hits"])


def test_zero_loss_legacy_migration_and_idempotency(tmp_path: Path) -> None:
    """Migrating a populated legacy ZRC v1.0 workspace preserves 100% sources, chunks, blobs, and hygiene."""
    legacy = ZRCPaths(tmp_path)
    legacy.ensure_dirs()
    assert legacy.project_slug is None
    legacy.lessons.write_text("# LESSONS\n- Legacy rule #1\n", encoding="utf-8")
    legacy.dead_ends.write_text("# DEAD_ENDS\n- Legacy dead end\n", encoding="utf-8")
    legacy.anchor_spec.write_text("# ANCHOR_SPEC\n- Legacy spec\n", encoding="utf-8")

    db_legacy = ZRCIndexDB(legacy.db_path)
    doc = _write_md(tmp_path / "inputs" / "legacy.md", "GRIS Foundations", "Generalized resampled importance sampling.")
    ingest_auto(legacy, db_legacy, doc)
    stats_before = db_legacy.stats()
    assert stats_before["sources"] == 1

    res = migrate_legacy_to_projects(tmp_path, default_project="path-tracing-neural-rendering", domain_pack=None)
    assert res["status"] == "MIGRATED"
    assert res["zero_data_loss"] is True
    assert res["after_stats"] == stats_before
    assert get_active_project(tmp_path) == "path-tracing-neural-rendering"
    assert not (tmp_path / ".zrc" / "zrc_index.db").exists()

    # Re-running migration is idempotent
    res2 = migrate_legacy_to_projects(tmp_path, default_project="path-tracing-neural-rendering", domain_pack=None)
    assert res2["status"] == "ALREADY_MIGRATED"

    # Doctor passes cleanly on migrated project
    runner = CliRunner()
    doc_res = runner.invoke(app, ["doctor", "--root", str(tmp_path)])
    assert doc_res.exit_code == 0, doc_res.stdout
    rep = json.loads(doc_res.stdout)
    assert rep["project"] == "path-tracing-neural-rendering"
    assert rep["hygiene"]["status"] == "CLEAN"
    assert rep["index_stats"] == stats_before


def test_cli_project_lifecycle_commands(tmp_path: Path) -> None:
    """Verify zrc project create (--exist-ok), list, use, and info CLI commands end-to-end."""
    runner = CliRunner()
    r1 = runner.invoke(app, ["project", "create", "alpha-lab", "--title", "Alpha Lab", "--use", "--root", str(tmp_path)])
    assert r1.exit_code == 0, r1.stdout
    assert json.loads(r1.stdout)["status"] == "CREATED"

    # Idempotent create with --exist-ok
    r1_dup = runner.invoke(app, ["project", "create", "alpha-lab", "--exist-ok", "--root", str(tmp_path)])
    assert r1_dup.exit_code == 0
    assert json.loads(r1_dup.stdout)["status"] == "EXISTS"

    r2 = runner.invoke(app, ["project", "create", "beta-lab", "--title", "Beta Lab", "--root", str(tmp_path)])
    assert r2.exit_code == 0

    r_use = runner.invoke(app, ["project", "use", "beta-lab", "--root", str(tmp_path)])
    assert r_use.exit_code == 0
    assert json.loads(r_use.stdout)["active_project"] == "beta-lab"

    r_list = runner.invoke(app, ["project", "list", "--root", str(tmp_path)])
    assert r_list.exit_code == 0
    plist = json.loads(r_list.stdout)
    assert plist["active_project"] == "beta-lab"
    assert {p["slug"] for p in plist["projects"]} == {"alpha-lab", "beta-lab"}


def test_guard_verifiers_protects_multi_project_ledgers_and_lockfiles() -> None:
    """Antigravity hook must block direct edits to any project's ledger/runs or sources.lock.json."""
    import subprocess, sys

    hook = Path(__file__).resolve().parents[1] / "adapters" / "antigravity" / "hooks" / "guard_verifiers.py"
    for protected_path in [
        r"D:\PROJECTS\zyren-research-center\vault\projects\agentic-ai\sources.lock.json",
        r"D:\PROJECTS\zyren-research-center\vault\projects\agentic-ai\ledger\runs\01ABC.json",
    ]:
        payload = json.dumps({"toolCall": {"args": {"Path": protected_path}}})
        proc = subprocess.run([sys.executable, str(hook)], input=payload, capture_output=True, text=True, check=True)
        assert json.loads(proc.stdout)["decision"] == "deny"
