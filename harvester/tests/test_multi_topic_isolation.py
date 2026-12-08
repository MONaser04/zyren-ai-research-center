"""Multi-topic isolation tests for ŽYREN Harvester v1.3 + ZRC v1.1 bridge."""

from __future__ import annotations

import json
import sqlite3
import subprocess
from pathlib import Path
from unittest.mock import patch

import numpy as np
from fastapi.testclient import TestClient

from zrc_harvester.bridge.promote import find_pending_manifests, promote_manifest
from zrc_harvester.config import HarvesterPaths
from zrc_harvester.state.dedup import DedupEngine
from zrc_harvester.state.store import HarvesterStore
from zrc_harvester.ui.server import create_app


def _make_temp_worktree(tmp_path: Path) -> HarvesterPaths:
    src_models = Path(__file__).resolve().parents[1] / "models.yaml"
    src_topic = Path(__file__).resolve().parents[1] / "topics" / "path-tracing-neural-rendering.yaml"
    (tmp_path / "harvester" / "topics").mkdir(parents=True, exist_ok=True)
    (tmp_path / "harvester" / "models.yaml").write_text(src_models.read_text(encoding="utf-8"), encoding="utf-8")
    (tmp_path / "harvester" / "topics" / "path-tracing-neural-rendering.yaml").write_text(
        src_topic.read_text(encoding="utf-8"), encoding="utf-8"
    )
    second_yaml = src_topic.read_text(encoding="utf-8").replace(
        "slug: path-tracing-neural-rendering", "slug: agentic-ai-systems"
    )
    (tmp_path / "harvester" / "topics" / "agentic-ai-systems.yaml").write_text(second_yaml, encoding="utf-8")
    p = HarvesterPaths(tmp_path)
    p.ensure_dirs()
    return p


def test_schema_v1_to_v2_migration_zero_data_loss(tmp_path: Path) -> None:
    """Upgrading a legacy v1 SQLite DB preserves 100% of items, vectors, and watermarks."""
    db_path = tmp_path / "harvester_state.db"
    conn = sqlite3.connect(str(db_path))
    conn.executescript(
        """
        CREATE TABLE items (
            item_id TEXT PRIMARY KEY,
            canonical_id TEXT NOT NULL,
            kind TEXT NOT NULL,
            modality TEXT NOT NULL,
            source TEXT NOT NULL,
            state TEXT NOT NULL DEFAULT 'DISCOVERED',
            title TEXT NOT NULL,
            canonical_url TEXT NOT NULL,
            published_date TEXT,
            file_sha256 TEXT,
            content_sha256 TEXT,
            work_cluster_id TEXT,
            supersedes_item_id TEXT,
            slot_utc TEXT,
            local_path TEXT,
            rerank_prob REAL,
            final_score REAL,
            meta_json TEXT NOT NULL DEFAULT '{}',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE vectors (
            item_id TEXT NOT NULL,
            model_id TEXT NOT NULL,
            dim INTEGER NOT NULL,
            modality TEXT NOT NULL,
            vec_blob BLOB NOT NULL,
            created_at TEXT NOT NULL,
            PRIMARY KEY (item_id, model_id, dim)
        );
        CREATE TABLE watermarks (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        INSERT INTO items VALUES (
            'arxiv:2401.00001v1', 'arxiv:2401.00001v1', 'arxiv_latex', 'paper', 'arxiv',
            'PROMOTED', 'ReSTIR PT', 'https://arxiv.org/abs/2401.00001', '2024-01-01',
            'file_aaa', 'sha_aaa', 'wc_1', NULL, '2026-12-07/16-00Z', 'papers/p1.tar.gz',
            0.91, 0.89, '{}', '2026-12-07T16:00:00Z', '2026-12-07T16:00:00Z'
        );
        INSERT INTO vectors VALUES (
            'arxiv:2401.00001v1', 'embed-v1', 4, 'paper',
            X'0000803F000000000000000000000000', '2026-12-07T16:00:00Z'
        );
        INSERT INTO watermarks VALUES ('active_topic', 'path-tracing-neural-rendering', '2026-12-07T16:00:00Z');
        INSERT INTO watermarks VALUES ('last_promoted_slot', '2026-12-07/16-00Z', '2026-12-07T16:00:00Z');
        """
    )
    conn.commit()
    conn.close()

    store = HarvesterStore(db_path)
    with store.connect() as c:
        pks_items = [
            r["name"]
            for r in sorted(c.execute("PRAGMA table_info(items)").fetchall(), key=lambda x: x["pk"])
            if r["pk"] > 0
        ]
        pks_vecs = [
            r["name"]
            for r in sorted(c.execute("PRAGMA table_info(vectors)").fetchall(), key=lambda x: x["pk"])
            if r["pk"] > 0
        ]
        item_cnt = c.execute("SELECT COUNT(*) FROM items").fetchone()[0]
        vec_cnt = c.execute("SELECT COUNT(*) FROM vectors").fetchone()[0]
        migrated_slug = c.execute("SELECT topic_slug FROM items LIMIT 1").fetchone()[0]

    assert pks_items == ["topic_slug", "item_id"]
    assert pks_vecs == ["topic_slug", "item_id", "model_id", "dim"]
    assert item_cnt == 1
    assert vec_cnt == 1
    assert migrated_slug == "path-tracing-neural-rendering"
    assert store.get_promoted_watermark("path-tracing-neural-rendering") == "2026-12-07/16-00Z"


def test_shared_paper_can_exist_in_two_topics_independently(tmp_path: Path) -> None:
    """Identical paper & vector can be committed in topic A and still accepted in topic B."""
    paths = _make_temp_worktree(tmp_path)
    store = HarvesterStore(paths.db_path)

    item_dict = {
        "item_id": "arxiv:2601.55555v1",
        "canonical_id": "arxiv:2601.55555v1",
        "work_cluster_id": "wc_shared",
        "source": "arxiv",
        "modality": "paper",
        "kind": "arxiv_latex",
        "canonical_url": "https://arxiv.org/abs/2601.55555",
        "title": "Differentiable Ray Tracing for Embodied Agents",
        "published_date": "2026-01-15",
        "state": "PROMOTED",
        "final_score": 0.92,
        "file_sha256": "file_shared",
        "content_sha256": "sha_shared",
    }
    vec = np.array([1.0, 0.0, 0.0, 0.0], dtype=np.float32)

    store.upsert_item(item_dict, topic_slug="path-tracing-neural-rendering")
    store.save_vector(
        item_dict["item_id"], "test-embed", "paper", vec, topic_slug="path-tracing-neural-rendering"
    )

    dedup_a = DedupEngine(store, zrc_db_path=None, topic_slug="path-tracing-neural-rendering")
    dedup_b = DedupEngine(store, zrc_db_path=None, topic_slug="agentic-ai-systems")

    # Topic A rejects duplicate (Tier 1 & Tier 4)
    dec_a = dedup_a.evaluate_candidate(
        item_id="arxiv:2601.55555v1",
        canonical_id="arxiv:2601.55555v1",
        arxiv_base_id="2601.55555",
        arxiv_version=1,
        title=item_dict["title"],
        modality="paper",
        file_sha256="file_shared",
        content_sha256="sha_shared",
        embedding=vec,
        embed_model_id="test-embed",
    )
    assert dec_a.action != "KEEP"

    # Topic B admits cleanly!
    dec_b = dedup_b.evaluate_candidate(
        item_id="arxiv:2601.55555v1",
        canonical_id="arxiv:2601.55555v1",
        arxiv_base_id="2601.55555",
        arxiv_version=1,
        title=item_dict["title"],
        modality="paper",
        file_sha256="file_shared",
        content_sha256="sha_shared",
        embedding=vec,
        embed_model_id="test-embed",
    )
    assert dec_b.action == "KEEP"

    store.upsert_item({**item_dict, "state": "COMMITTED", "final_score": 0.88}, topic_slug="agentic-ai-systems")
    store.save_vector(item_dict["item_id"], "test-embed", "paper", vec, topic_slug="agentic-ai-systems")

    counts_a = store.get_item_counts(topic_slug="path-tracing-neural-rendering")
    counts_b = store.get_item_counts(topic_slug="agentic-ai-systems")
    assert counts_a.get("PROMOTED") == 1 and counts_a.get("COMMITTED", 0) == 0
    assert counts_b.get("COMMITTED") == 1 and counts_b.get("PROMOTED", 0) == 0


def test_harvest_slot_layout_scoped_and_legacy_compatible(tmp_path: Path) -> None:
    """find_pending_manifests isolates v1.3 scoped dirs while staying compatible with legacy slots."""
    paths = _make_temp_worktree(tmp_path)

    def _write_slot(folder: Path, slot_utc: str, topic_slug: str) -> Path:
        folder.mkdir(parents=True, exist_ok=True)
        mp = folder / "MANIFEST.json"
        mp.write_text(json.dumps({"slot_utc": slot_utc, "topic_slug": topic_slug, "items": []}), encoding="utf-8")
        return mp

    m_legacy = _write_slot(
        paths.harvest_dir / "2026-12-07" / "09-00Z", "2026-12-07/09-00Z", "path-tracing-neural-rendering"
    )
    m_pt = _write_slot(
        paths.harvest_dir / "path-tracing-neural-rendering" / "2026-12-08" / "10-00Z",
        "2026-12-08/10-00Z",
        "path-tracing-neural-rendering",
    )
    m_ag = _write_slot(
        paths.harvest_dir / "agentic-ai-systems" / "2026-12-08" / "10-00Z",
        "2026-12-08/10-00Z",
        "agentic-ai-systems",
    )

    pt_found = [p.resolve() for p in find_pending_manifests(paths, topic_slug="path-tracing-neural-rendering")]
    ag_found = [p.resolve() for p in find_pending_manifests(paths, topic_slug="agentic-ai-systems")]

    assert pt_found == [m_legacy.resolve(), m_pt.resolve()]
    assert ag_found == [m_ag.resolve()]


def test_independent_per_topic_promotion_watermarks(tmp_path: Path) -> None:
    """Advancing topic A watermark never skips older pending slots belonging to topic B."""
    paths = _make_temp_worktree(tmp_path)
    store = HarvesterStore(paths.db_path)

    slot_b = paths.harvest_dir / "agentic-ai-systems" / "2026-12-08" / "08-00Z"
    slot_b.mkdir(parents=True, exist_ok=True)
    mp_b = slot_b / "MANIFEST.json"
    mp_b.write_text(
        json.dumps({"slot_utc": "2026-12-08/08-00Z", "topic_slug": "agentic-ai-systems", "items": []}),
        encoding="utf-8",
    )

    store.set_promoted_watermark("2026-12-08/22-00Z", topic_slug="path-tracing-neural-rendering")

    assert store.get_promoted_watermark("path-tracing-neural-rendering") == "2026-12-08/22-00Z"
    assert store.get_promoted_watermark("agentic-ai-systems") is None

    pending_b = find_pending_manifests(
        paths,
        since_watermark=store.get_promoted_watermark("agentic-ai-systems"),
        topic_slug="agentic-ai-systems",
    )
    assert [p.resolve() for p in pending_b] == [mp_b.resolve()]


def test_promote_manifest_auto_provisions_and_passes_project_flag(tmp_path: Path) -> None:
    """In ZRC v1.1 multi-project mode, promote_manifest creates the project and appends --project <slug>."""
    paths = _make_temp_worktree(tmp_path)
    store = HarvesterStore(paths.db_path)

    fake_zrc = tmp_path / "zrc_multi"
    (fake_zrc / ".zrc" / "projects").mkdir(parents=True, exist_ok=True)

    slot_dir = paths.harvest_dir / "agentic-ai-systems" / "2026-12-08" / "11-00Z"
    (slot_dir / "web_social").mkdir(parents=True, exist_ok=True)
    doc = slot_dir / "web_social" / "art_001.md"
    doc.write_text("# Tool-Use Agents\nBenchmark details.", encoding="utf-8")

    mp = slot_dir / "MANIFEST.json"
    mp.write_text(
        json.dumps(
            {
                "slot_utc": "2026-12-08/11-00Z",
                "topic_slug": "agentic-ai-systems",
                "items": [
                    {
                        "item_id": "url:agent001",
                        "kind": "web_markdown",
                        "canonical_url": "https://example.com/agents",
                        "local_path": "web_social/art_001.md",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    calls: list[list[str]] = []

    def _fake_cli(_root: Path, args: list[str]) -> tuple[int, str, str]:
        calls.append(args)
        return 0, '{"status": "INGESTED"}', ""

    with patch("zrc_harvester.bridge.promote._run_zrc_cli", side_effect=_fake_cli):
        res = promote_manifest(paths, store, mp, fake_zrc)

    assert res["promoted"] == 1
    assert res["failed"] == 0
    assert calls[0][:4] == ["project", "create", "agentic-ai-systems", "--exist-ok"]
    assert calls[1][:2] == ["ingest", "auto"]
    assert calls[1][-2:] == ["--project", "agentic-ai-systems"]
    assert store.get_promoted_watermark("agentic-ai-systems") == "2026-12-08/11-00Z"


def test_mission_control_ui_topic_isolation_and_switch_endpoint(tmp_path: Path) -> None:
    """Mission Control /api/snapshot isolates active topic by default and supports /api/topics/switch & scope=all."""
    paths = _make_temp_worktree(tmp_path)
    store = HarvesterStore(paths.db_path)

    store.upsert_item(
        {
            "item_id": "arxiv:2401.11111v1",
            "canonical_id": "arxiv:2401.11111v1",
            "work_cluster_id": "wc_11111",
            "source": "arxiv",
            "modality": "paper",
            "kind": "pdf",
            "canonical_url": "https://arxiv.org/abs/2401.11111",
            "title": "Path Tracing Paper",
            "state": "PROMOTED",
            "final_score": 0.95,
        },
        topic_slug="path-tracing-neural-rendering",
    )
    store.upsert_item(
        {
            "item_id": "arxiv:2505.22222v1",
            "canonical_id": "arxiv:2505.22222v1",
            "work_cluster_id": "wc_22222",
            "source": "arxiv",
            "modality": "paper",
            "kind": "pdf",
            "canonical_url": "https://arxiv.org/abs/2505.22222",
            "title": "Agentic Memory Paper",
            "state": "PROMOTED",
            "final_score": 0.93,
        },
        topic_slug="agentic-ai-systems",
    )
    store.set_watermark("active_topic", "path-tracing-neural-rendering")

    app = create_app(paths=paths, zrc_root=tmp_path)
    client = TestClient(app)

    # Default snapshot only shows path-tracing-neural-rendering
    snap_pt = client.get("/api/snapshot").json()
    assert snap_pt["active_topic"] == "path-tracing-neural-rendering"
    assert [i["title"] for i in snap_pt["recent_items"]] == ["Path Tracing Paper"]
    assert len(snap_pt["topics_summary"]) == 2

    # Opt-in scope=all shows both topics
    snap_all = client.get("/api/snapshot?scope=all").json()
    assert sorted(i["title"] for i in snap_all["recent_items"]) == ["Agentic Memory Paper", "Path Tracing Paper"]

    # Switch endpoint requires CSRF
    assert client.post("/api/topics/switch", json={"slug": "agentic-ai-systems"}).status_code == 403

    # Unknown topic rejected with 404
    assert (
        client.post(
            "/api/topics/switch",
            headers={"X-ZRC-CSRF": app.state.csrf_token},
            json={"slug": "nonexistent-topic"},
        ).status_code
        == 404
    )

    # Valid switch immediately scopes snapshot to agentic-ai-systems
    r_sw = client.post(
        "/api/topics/switch",
        headers={"X-ZRC-CSRF": app.state.csrf_token},
        json={"slug": "agentic-ai-systems"},
    )
    assert r_sw.status_code == 200
    assert r_sw.json()["slug"] == "agentic-ai-systems"

    snap_ag = client.get("/api/snapshot").json()
    assert snap_ag["active_topic"] == "agentic-ai-systems"
    assert [i["title"] for i in snap_ag["recent_items"]] == ["Agentic Memory Paper"]


def test_end_to_end_two_topic_promotion_into_real_isolated_zrc_dbs(tmp_path: Path) -> None:
    """End-to-end verification: promoting identical doc into two topics populates two separate ZRC DBs sharing 1 CAS blob."""
    import sys

    zrc_repo = Path(__file__).resolve().parents[2]
    zrc_venv_py = zrc_repo / ".venv" / "Scripts" / "python.exe"
    if not zrc_venv_py.is_file():
        zrc_venv_py = Path(sys.executable)
    if not (zrc_repo / "engine" / "zrc" / "cli.py").is_file():
        return

    zrc_root = tmp_path / "zrc_e2e"
    (zrc_root / ".zrc" / "projects").mkdir(parents=True, exist_ok=True)
    (zrc_root / "vault" / "projects").mkdir(parents=True, exist_ok=True)
    (zrc_root / "AGENTS.md").write_text("# ZRC E2E\n", encoding="utf-8")

    paths = _make_temp_worktree(tmp_path / "harv_e2e")
    store = HarvesterStore(paths.db_path)

    shared_body = "# Shared Bridge Paper\n\nDifferentiable rendering meets autonomous planning agents.\n"
    manifests: dict[str, Path] = {}
    for slug in ("path-tracing-neural-rendering", "agentic-ai-systems"):
        slot_dir = paths.harvest_dir / slug / "2026-12-08" / "12-00Z"
        (slot_dir / "web_social").mkdir(parents=True, exist_ok=True)
        (slot_dir / "web_social" / "bridge_paper.md").write_text(shared_body, encoding="utf-8")
        mp = slot_dir / "MANIFEST.json"
        mp.write_text(
            json.dumps(
                {
                    "slot_utc": "2026-12-08/12-00Z",
                    "topic_slug": slug,
                    "items": [
                        {
                            "item_id": "url:shared-bridge",
                            "kind": "web_markdown",
                            "canonical_url": "https://example.com/shared-bridge",
                            "local_path": "web_social/bridge_paper.md",
                        }
                    ],
                }
            ),
            encoding="utf-8",
        )
        manifests[slug] = mp

    def _real_zrc_cli(root_dir: Path, args: list[str]) -> tuple[int, str, str]:
        proc = subprocess.run(
            [str(zrc_venv_py), "-m", "zrc.cli", *args, "--root", str(root_dir)],
            cwd=str(zrc_repo),
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
        return proc.returncode, proc.stdout, proc.stderr

    with patch("zrc_harvester.bridge.promote._run_zrc_cli", side_effect=_real_zrc_cli):
        r1 = promote_manifest(paths, store, manifests["path-tracing-neural-rendering"], zrc_root)
        r2 = promote_manifest(paths, store, manifests["agentic-ai-systems"], zrc_root)

    assert r1["promoted"] == 1 and r1["failed"] == 0
    assert r2["promoted"] == 1 and r2["failed"] == 0

    db_pt = zrc_root / ".zrc" / "projects" / "path-tracing-neural-rendering" / "zrc_index.db"
    db_ag = zrc_root / ".zrc" / "projects" / "agentic-ai-systems" / "zrc_index.db"
    assert db_pt.is_file() and db_ag.is_file()

    c_pt = sqlite3.connect(str(db_pt))
    c_ag = sqlite3.connect(str(db_ag))
    try:
        rows_pt = c_pt.execute("SELECT source_id, blob_path FROM sources").fetchall()
        rows_ag = c_ag.execute("SELECT source_id, blob_path FROM sources").fetchall()
    finally:
        c_pt.close()
        c_ag.close()

    assert len(rows_pt) == 1
    assert len(rows_ag) == 1
    assert rows_pt[0][1] == rows_ag[0][1]
    assert (zrc_root / rows_pt[0][1]).is_file()
