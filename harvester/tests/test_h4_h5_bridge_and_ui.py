"""Exit Gate H4 & H5 tests: Typed ZRC promoter (zero index pollution) + Mission Control UI (WAL RO, alerts, CSRF)."""

from __future__ import annotations

import json
import time
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from zrc_harvester.bridge.promote import promote_manifest
from zrc_harvester.config import HarvesterPaths
from zrc_harvester.state.store import HarvesterStore, utc_now_iso
from zrc_harvester.ui.server import create_app


def _make_temp_worktree(tmp_path: Path) -> HarvesterPaths:
    src_models = Path(__file__).resolve().parents[1] / "models.yaml"
    src_topic = Path(__file__).resolve().parents[1] / "topics" / "path-tracing-neural-rendering.yaml"
    (tmp_path / "harvester" / "topics").mkdir(parents=True, exist_ok=True)
    (tmp_path / "harvester" / "models.yaml").write_text(src_models.read_text(encoding="utf-8"), encoding="utf-8")
    (tmp_path / "harvester" / "topics" / "path-tracing-neural-rendering.yaml").write_text(
        src_topic.read_text(encoding="utf-8"), encoding="utf-8"
    )
    p = HarvesterPaths(tmp_path)
    p.ensure_dirs()
    return p


def test_typed_promoter_never_ingests_manifest_or_hour_report(tmp_path: Path) -> None:
    paths = _make_temp_worktree(tmp_path)
    store = HarvesterStore(paths.db_path)
    slot_dir = paths.harvest_dir / "2026-12-07" / "16-00Z"
    (slot_dir / "videos").mkdir(parents=True, exist_ok=True)
    (slot_dir / "web_social").mkdir(parents=True, exist_ok=True)

    vid_file = slot_dir / "videos" / "vid_12345678_restir-talk.md"
    vid_file.write_text("# ReSTIR Talk\n[00:01:00] Multiple importance sampling", encoding="utf-8")
    repo_file = slot_dir / "web_social" / "repo_abcdef12_falcor.md"
    repo_file.write_text("# Falcor README\nReal-time path tracing framework", encoding="utf-8")
    (slot_dir / "HOUR_REPORT.md").write_text("# Hourly Digest", encoding="utf-8")

    manifest = {
        "schema_version": "zrc.harvest.manifest.v1",
        "run_ulid": "01TEST",
        "topic_slug": "path-tracing-neural-rendering",
        "slot_utc": "2026-12-07/16-00Z",
        "items": [
            {
                "item_id": "yt:12345678901",
                "kind": "video_transcript",
                "canonical_url": "https://www.youtube.com/watch?v=12345678901",
                "local_path": "videos/vid_12345678_restir-talk.md",
            },
            {
                "item_id": "gh:nvidia/falcor",
                "kind": "github_repo",
                "canonical_url": "https://github.com/NVIDIAGameWorks/Falcor",
                "local_path": "web_social/repo_abcdef12_falcor.md",
            },
        ],
    }
    mp = slot_dir / "MANIFEST.json"
    mp.write_text(json.dumps(manifest), encoding="utf-8")

    dispatched: list[list[str]] = []

    def _fake_zrc_cli(_zrc_root: Path, args: list[str]) -> tuple[int, str, str]:
        dispatched.append(args)
        return 0, '{"status": "INGESTED"}', ""

    with patch("zrc_harvester.bridge.promote._run_zrc_cli", side_effect=_fake_zrc_cli):
        res = promote_manifest(paths, store, mp, tmp_path / "fake_zrc", clone_repos=False)

    assert res["promoted"] == 2
    assert res["failed"] == 0
    # Default repo promotion uses README.md (`ingest auto`), NEVER `ingest repo` unless --clone-repos
    assert all("MANIFEST.json" not in " ".join(c) and "HOUR_REPORT.md" not in " ".join(c) for c in dispatched)
    assert all(c[:2] == ["ingest", "auto"] for c in dispatched)
    assert store.get_watermark("last_promoted_slot") == "2026-12-07/16-00Z"


def test_mission_control_ui_readonly_wal_alerts_and_csrf(tmp_path: Path) -> None:
    paths = _make_temp_worktree(tmp_path)
    store = HarvesterStore(paths.db_path)

    # Simulate live circuit breaker trip + OpenAlex near cap + event log
    with store.connect() as conn:
        conn.execute(
            """
            INSERT INTO circuit_state (service, consecutive_failures, opened_until, last_error, updated_at)
            VALUES ('nvidia_nim', 3, ?, 'HTTP 402 credits exhausted', ?)
            """,
            (time.time() + 600, utc_now_iso()),
        )
    store.record_source_activity("openalex", calls_delta=88, spent_usd_delta=0.88, status="ok")
    store.log_event("ERROR", "circuit_breaker", "nvidia_nim", "Simulated NIM 402 alert")

    app = create_app(paths=paths, zrc_root=tmp_path)
    client = TestClient(app)

    # 1. Self-contained offline ŽYREN FRAME branded HTML (zero external CDN scripts/styles)
    r_idx = client.get("/")
    assert r_idx.status_code == 200
    assert "HARVESTER" in r_idx.text
    assert "zyren-mark-2d.png" in r_idx.text
    assert "cdn.jsdelivr.net" not in r_idx.text
    assert "unpkg.com" not in r_idx.text

    # 2. Snapshot surfaces silent failures accurately from read-only WAL
    r_snap = client.get("/api/snapshot")
    assert r_snap.status_code == 200
    snap = r_snap.json()
    assert snap["overall_status"] == "ERROR"
    alert_titles = [a["title"] for a in snap["alerts"]]
    assert "NVIDIA NIM Circuit Breaker OPEN" in alert_titles
    assert "OpenAlex Daily Budget Near Cap" in alert_titles

    # 3. Unauthorized POST without CSRF -> 403 Forbidden
    r_no_csrf = client.post("/api/actions/doctor")
    assert r_no_csrf.status_code == 403

    # 4. Path traversal on batch detail -> 400/404
    r_bad = client.get("/api/batch/..%2F..%2Fetc/passwd")
    assert r_bad.status_code in (400, 404)

    # 5. Topic save requires CSRF, and succeeds cleanly with valid CSRF
    r_topic_403 = client.post("/api/topics/save", json={"slug": "quantum-optics", "prompt": "Quantum optics and photonics research"})
    assert r_topic_403.status_code == 403
    with patch("zrc_harvester.ui.server.subprocess.run") as mock_sched:
        mock_sched.return_value.returncode = 0
        r_topic_ok = client.post(
            "/api/topics/save",
            headers={"X-ZRC-CSRF": app.state.csrf_token},
            json={"slug": "quantum-optics", "prompt": "Quantum optics, single-photon detectors, and cavity QED papers."},
        )
        assert r_topic_ok.status_code == 200
        assert (paths.topics_dir / "quantum-optics.yaml").is_file()

    # 6. Stop endpoint requires CSRF and safely handles idle state
    assert client.post("/api/actions/stop").status_code == 403
    r_stop = client.post("/api/actions/stop", headers={"X-ZRC-CSRF": app.state.csrf_token})
    assert r_stop.status_code == 200

    # 7. Limits endpoint requires CSRF and updates models.yaml cleanly (0 = Unlimited)
    assert client.post("/api/settings/limits", json={"max_rpm": 35, "max_daily_nim_calls": 0}).status_code == 403
    r_lim = client.post(
        "/api/settings/limits",
        headers={"X-ZRC-CSRF": app.state.csrf_token},
        json={"max_rpm": 35, "max_daily_nim_calls": 0},
    )
    assert r_lim.status_code == 200
    assert r_lim.json()["max_daily_nim_calls"] == 0
