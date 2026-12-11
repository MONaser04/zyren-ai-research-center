"""Tests for deterministic ZRC session status aggregator (`zrc status`) and enriched MCP bridge."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from typer.testing import CliRunner

from zrc.cli import app
from zrc.config import ZRCPaths
from zrc.ingest.auto import ingest_auto
from zrc.mcp_bridge import handle_mcp_request
from zrc.storage.db import ZRCIndexDB
from zrc.storage.projects import create_project
from zrc.storage.receipts import record_hep_event, write_receipt


def test_zrc_status_aggregates_sources_reports_receipts_and_harvester(tmp_path: Path) -> None:
    create_project(tmp_path, "neural-optics", title="Neural Optics", use=True)
    paths = ZRCPaths(tmp_path, project="neural-optics")
    paths.ensure_dirs()
    db = ZRCIndexDB(paths.db_path)

    doc = tmp_path / "inputs" / "sample_paper.md"
    doc.parent.mkdir(parents=True, exist_ok=True)
    doc.write_text("# Sample Neural Paper\n\nBRDF importance sampling test note.\n", encoding="utf-8")
    ingest_auto(paths, db, doc)

    report = paths.vault / "reports" / "SUMMARY.md"
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text("# Summary Report\nVerified findings.\n", encoding="utf-8")

    receipt = {
        "schema_version": "zrc.receipt.v1",
        "run_ulid": "01JEX9STATUS00000000000001",
        "domain_id": "path-tracing-neural-rendering",
        "hypothesis_id": "H-001",
        "predicate": {"verdict": "SUPPORTED"},
        "metrics": {"hdr_flip_mean": 0.031},
    }
    write_receipt(paths, receipt, sign=True)
    record_hep_event(
        paths,
        hypothesis_id="H-001",
        domain_id="path-tracing-neural-rendering",
        run_ulid="01JEX9STATUS00000000000001",
        verdict="SUPPORTED",
        predicate={"metric": "hdr_flip_mean", "threshold": 0.05},
        note="Passed smoke suite.",
    )

    # Seed lightweight Harvester state DB to test zero-duplication Harvester visibility
    harvester_db = tmp_path / ".harvester" / "harvester_state.db"
    harvester_db.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(harvester_db))
    conn.execute(
        """
        CREATE TABLE runs (
            run_ulid TEXT PRIMARY KEY,
            topic_slug TEXT NOT NULL,
            slot_utc TEXT NOT NULL,
            started_at TEXT NOT NULL,
            finished_at TEXT,
            status TEXT NOT NULL,
            discovered_count INTEGER NOT NULL DEFAULT 0,
            accepted_count INTEGER NOT NULL DEFAULT 0,
            dedup_dropped_count INTEGER NOT NULL DEFAULT 0
        )
        """
    )
    conn.execute(
        "CREATE TABLE items (topic_slug TEXT NOT NULL, item_id TEXT NOT NULL, state TEXT NOT NULL)"
    )
    conn.execute(
        """
        INSERT INTO runs VALUES (
            '01JHARV0000000000000000001', 'neural-optics', '2026-12-10/18-00-00Z',
            '2026-12-10T18:00:00Z', '2026-12-10T18:01:00Z', 'COMMITTED', 4, 2, 1
        )
        """
    )
    conn.execute("INSERT INTO items VALUES ('neural-optics', 'i1', 'PROMOTED')")
    conn.commit()
    conn.close()

    runner = CliRunner()
    res = runner.invoke(app, ["status", "--root", str(tmp_path)])
    assert res.exit_code == 0, res.stdout
    assert len(res.stdout.splitlines()) < 80
    payload = json.loads(res.stdout)

    assert payload["project"] == "neural-optics"
    assert payload["index_stats"]["sources"] == 1
    assert len(payload["recent_sources"]) == 1
    assert payload["recent_reports"][0]["path"].endswith("reports/SUMMARY.md")
    assert payload["recent_reports"][0]["title"] == "Summary Report"
    assert payload["recent_reports"][0]["size_kb"] >= 0.0
    assert payload["recent_receipts"][0]["run_ulid"] == "01JEX9STATUS00000000000001"
    assert payload["recent_hep_events"][0]["verdict"] == "SUPPORTED"
    assert payload["harvester"]["available"] is True
    assert payload["harvester"]["latest_run"]["status"] == "COMMITTED"
    assert payload["harvester"]["item_state_counts"] == {"PROMOTED": 1}

    # Verify MCP zrc_eval_status uses the exact same enriched snapshot
    mcp_resp = handle_mcp_request(
        {
            "jsonrpc": "2.0",
            "id": 7,
            "method": "tools/call",
            "params": {"name": "zrc_eval_status", "arguments": {"limit": 5}},
        },
        paths,
    )
    mcp_payload = json.loads(mcp_resp["result"]["content"][0]["text"])
    assert mcp_payload["project"] == "neural-optics"
    assert mcp_payload["recent_reports"][0]["path"].endswith("reports/SUMMARY.md")
    assert mcp_payload["recent_receipts"][0]["run_ulid"] == "01JEX9STATUS00000000000001"
    assert mcp_payload["harvester"]["available"] is True


def test_repo_agents_md_stays_under_2kb_and_references_status() -> None:
    repo_root = Path(__file__).resolve().parent.parent
    agents_md = repo_root / "AGENTS.md"
    raw = agents_md.read_bytes()
    assert len(raw) <= 2048
    text = raw.decode("utf-8")
    assert "zrc status" in text
