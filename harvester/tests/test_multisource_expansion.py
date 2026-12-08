"""Unit tests for v1.1 100% Free Multi-Source Expansion, dedup fixes, stratified queue, and yt-dlp breaker."""

from __future__ import annotations

from pathlib import Path

from zrc_harvester.agents.orchestrator import HarvesterOrchestrator, QueryPlan
from zrc_harvester.agents.video import extract_youtube_video_ids
from zrc_harvester.config import HarvesterPaths, TopicConfig
from zrc_harvester.gateway.pacer import (
    clear_yt_cooldown_strikes,
    is_yt_ban_stderr,
    is_yt_caption_cooldown_active,
    is_yt_cooldown_active,
    is_yt_search_cooldown_active,
    is_yt_subtitle_only_429,
    trip_yt_caption_cooldown,
    trip_yt_cooldown,
)
from zrc_harvester.state.dedup import classify_url_modality, extract_canonical_identity
from zrc_harvester.state.store import HarvesterStore


def test_arxiv_doi_normalizes_to_arxiv_canonical_id() -> None:
    cid, base, ver = extract_canonical_identity(
        "https://doi.org/10.48550/arXiv.2401.12345",
        doi="10.48550/arXiv.2401.12345",
    )
    assert cid == "arxiv:2401.12345v1"
    assert base == "2401.12345"
    assert ver == 1


def test_new_canonical_ids_and_url_modality_reclassification() -> None:
    yt_cid, _, _ = extract_canonical_identity("https://www.youtube.com/live/AtFBbMnUgoc?si=abc")
    assert yt_cid == "yt:AtFBbMnUgoc"
    kind, mod, extra = classify_url_modality("https://www.youtube.com/live/AtFBbMnUgoc", yt_cid)
    assert (kind, mod, extra["video_id"]) == ("video_transcript", "video", "AtFBbMnUgoc")

    # Reject Shorts and playlists from yt: canonical identity
    short_cid, _, _ = extract_canonical_identity("https://www.youtube.com/shorts/AtFBbMnUgoc")
    assert short_cid.startswith("url:")

    or_cid, _, _ = extract_canonical_identity("https://openreview.net/forum?id=AbCdEf123")
    assert or_cid == "openreview:AbCdEf123"
    assert classify_url_modality("https://openreview.net/forum?id=AbCdEf123", or_cid)[:2] == ("pdf", "paper")

    hf_s_cid, _, _ = extract_canonical_identity("https://huggingface.co/spaces/nvidia/gaussian-demo")
    assert hf_s_cid == "hf:space/nvidia/gaussian-demo"
    assert classify_url_modality("https://huggingface.co/spaces/nvidia/gaussian-demo", hf_s_cid)[:2] == ("hf_artifact", "code")

    ccc_cid, _, _ = extract_canonical_identity("https://media.ccc.de/v/xdc2021-11-ray_tracing")
    assert ccc_cid == "ccc:xdc2021-11-ray_tracing"
    assert classify_url_modality("https://media.ccc.de/v/xdc2021-11-ray_tracing", ccc_cid)[:2] == ("video_transcript", "video")

    se_cid, _, _ = extract_canonical_identity("https://computergraphics.stackexchange.com/questions/12345/restir-pdf")
    assert se_cid == "se:computergraphics/12345"


def test_extract_youtube_video_ids_filters_playlists_and_shorts() -> None:
    urls = [
        "https://www.youtube.com/watch?v=AtFBbMnUgoc&t=10s",
        "https://youtu.be/AtFBbMnUgoc",
        "https://www.youtube.com/shorts/3OKj0SQ_UTw",
        "https://www.youtube.com/playlist?list=PL12345",
        "https://www.youtube.com/@SIGGRAPH",
        "https://www.youtube.com/live/2txz4nHM5KU",
    ]
    pairs = extract_youtube_video_ids(urls)
    assert [vid for vid, _ in pairs] == ["AtFBbMnUgoc", "2txz4nHM5KU"]


def test_modality_stratified_queue_prevents_video_starvation(tmp_path: Path) -> None:
    store = HarvesterStore(tmp_path / "state.db")
    # Enqueue 15 high-scoring papers (0.95) and 3 slightly lower-scoring videos (0.72)
    for i in range(15):
        store.enqueue_item(
            {
                "item_id": f"arxiv:2601.000{i:02d}v1",
                "canonical_id": f"arxiv:2601.000{i:02d}v1",
                "kind": "arxiv_latex",
                "modality": "paper",
                "source": "arxiv",
                "title": f"Paper {i}",
                "canonical_url": f"https://arxiv.org/abs/2601.000{i:02d}v1",
                "rerank_prob": 0.95,
                "final_score": 0.95,
            },
            topic_slug="test-topic",
        )
    for j in range(3):
        store.enqueue_item(
            {
                "item_id": f"yt:vid0000000{j}",
                "canonical_id": f"yt:vid0000000{j}",
                "kind": "video_transcript",
                "modality": "video",
                "source": "youtube_search",
                "title": f"SIGGRAPH Talk {j}",
                "canonical_url": f"https://www.youtube.com/watch?v=vid0000000{j}",
                "rerank_prob": 0.72,
                "final_score": 0.72,
            },
            topic_slug="test-topic",
        )

    assert store.count_queued_items(topic_slug="test-topic") == 18
    claimed = store.claim_queued_items(limit=10, topic_slug="test-topic")
    assert len(claimed) == 10
    claimed_videos = [c for c in claimed if c["modality"] == "video"]
    assert len(claimed_videos) == 3, "Videos must NOT be starved by higher-scoring papers!"


def test_yt_dlp_shared_cooldown_circuit_breaker(tmp_path: Path) -> None:
    store = HarvesterStore(tmp_path / "state.db")
    assert is_yt_ban_stderr("ERROR: Sign in to confirm you're not a bot")
    assert is_yt_ban_stderr("HTTP Error 429: Too Many Requests")
    assert is_yt_subtitle_only_429("ERROR: Unable to download video subtitles for 'en': HTTP Error 429: Too Many Requests")
    assert not is_yt_ban_stderr("WARNING: No subtitles found")
    assert not is_yt_cooldown_active(store)

    # Subtitle 429 MUST pause ONLY captions and NEVER freeze YouTube search!
    trip_yt_caption_cooldown(store, "Unable to download video subtitles HTTP Error 429", base_seconds=3600.0)
    assert is_yt_caption_cooldown_active(store)
    assert not is_yt_search_cooldown_active(store)

    # Search/bot wall pauses search too
    trip_yt_cooldown(store, "Sign in to confirm you're not a bot", base_seconds=3600.0)
    assert is_yt_search_cooldown_active(store)
    clear_yt_cooldown_strikes(store)
    assert store.get_watermark("yt_dlp_cooldown_strikes") == "0"


def test_query_plan_sanitization_populates_video_se_and_lobsters(tmp_path: Path) -> None:
    topic = TopicConfig(slug="rendering-test", prompt="Real-time path tracing, ReSTIR, neural radiance caching, and 3D Gaussian Splatting")
    orch = HarvesterOrchestrator.__new__(HarvesterOrchestrator)
    orch.topic = topic
    plan = orch._sanitize_plan(
        QueryPlan(
            academic_queries=["path tracing OR ReSTIR", "neural radiance caching OR differentiable rendering"],
            code_social_queries=["ReSTIR implementation", "ReSTIR GI", "ReSTIR PT", "3D Gaussian Splatting"],
            stackexchange_sites=["computergraphics", "invalid_site_xyz"],
            lobsters_tags=["graphics", "not_a_real_tag"],
            rerank_query="Real-time path tracing and neural rendering",
        )
    )
    assert len(plan.video_queries) >= 4
    assert all("talk lecture" not in q for q in plan.video_queries)
    # Prefix-redundant variants ('ReSTIR GI', 'ReSTIR PT') must collapse into single 'ReSTIR'
    restir_hits = [q for q in plan.code_social_queries if q.lower().startswith("restir")]
    assert restir_hits == ["ReSTIR"]
    assert "path tracing" in [q.lower() for q in plan.video_queries]
    assert "neural radiance caching" in [q.lower() for q in plan.video_queries]
    assert len(plan.stackexchange_queries) == 3
    assert plan.stackexchange_sites == ["computergraphics"]
    assert plan.lobsters_tags == ["graphics"]


def test_ui_snapshot_exposes_pending_sync_items_cleanly(tmp_path: Path) -> None:
    from zrc_harvester.ui.server import _load_pending_items

    store = HarvesterStore(tmp_path / "state.db")
    # 1. QUEUED item (must appear in pending)
    store.enqueue_item(
        {
            "item_id": "yt:pendingVid01",
            "canonical_id": "yt:pendingVid01",
            "kind": "video_transcript",
            "modality": "video",
            "source": "youtube_search",
            "title": "Queued Talk",
            "canonical_url": "https://www.youtube.com/watch?v=pendingVid01",
            "rerank_prob": 0.85,
            "final_score": 0.85,
        },
        topic_slug="t1",
    )
    # 2. COMMITTED item newer than watermark (must appear in pending)
    store.upsert_item(
        {
            "item_id": "arxiv:2601.99999v1",
            "canonical_id": "arxiv:2601.99999v1",
            "kind": "arxiv_latex",
            "modality": "paper",
            "source": "arxiv",
            "state": "COMMITTED",
            "title": "Unpromoted Paper",
            "canonical_url": "https://arxiv.org/abs/2601.99999v1",
            "slot_utc": "2026-12-07/20-00-00Z_AAAAAA",
            "final_score": 0.90,
            "meta": {"triage_summary": "Ready for ZRC"},
        }
    )
    # 3. PROMOTED item (must NOT appear in pending)
    store.upsert_item(
        {
            "item_id": "gh:org/already-synced",
            "canonical_id": "gh:org/already-synced",
            "kind": "github_repo",
            "modality": "code",
            "source": "github",
            "state": "PROMOTED",
            "title": "Synced Repo",
            "canonical_url": "https://github.com/org/already-synced",
            "slot_utc": "2026-12-07/19-00-00Z_BBBBBB",
            "final_score": 0.92,
            "meta": {},
        }
    )

    ro = HarvesterStore(tmp_path / "state.db", read_only=True)
    pending = _load_pending_items(ro, watermark="2026-12-07/19-30-00Z_CCCCCC")
    ids = [p["item_id"] for p in pending]
    assert "yt:pendingVid01" in ids
    assert "arxiv:2601.99999v1" in ids
    assert "gh:org/already-synced" not in ids
    assert all(p["in_zrc"] is False for p in pending)


def test_ui_recent_items_not_capped_at_1000(tmp_path: Path) -> None:
    """Research Feed loader must never silently truncate at 1,000 items."""
    from zrc_harvester.config import HarvesterPaths
    from zrc_harvester.ui.server import _load_recent_items

    paths = HarvesterPaths(tmp_path)
    store = HarvesterStore(tmp_path / "state.db")
    with store.connect() as conn:
        rows = [
            (
                f"item:{i}",
                f"cid:{i}",
                "paper_pdf",
                "paper",
                "arxiv",
                "PROMOTED",
                f"Paper {i}",
                f"https://arxiv.org/abs/2601.{i:05d}",
                "2026-12-07",
                f"wc:{i}",
                "2026-12-07/20-00-00Z_AAAAAA",
                0.85,
                0.85,
                "{}",
                "2026-12-07T20:00:00Z",
                "2026-12-07T20:00:00Z",
            )
            for i in range(1050)
        ]
        conn.executemany(
            """
            INSERT INTO items (
                item_id, canonical_id, kind, modality, source, state, title,
                canonical_url, published_date, work_cluster_id, slot_utc,
                rerank_prob, final_score, meta_json, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            rows,
        )

    ro = HarvesterStore(tmp_path / "state.db", read_only=True)
    loaded = _load_recent_items(paths, ro, watermark="2026-12-07/20-00-00Z_AAAAAA")
    assert len(loaded) == 1050


def test_drill_summary_uses_chronological_cursor_date_not_relevance_oldest_date(tmp_path: Path) -> None:
    """Relevance sources (e.g. OpenReview returning a 1999 hit) must never spoof chronological drill dates."""
    from zrc_harvester.config import HarvesterPaths
    from zrc_harvester.ui.server import _collect_snapshot

    paths = HarvesterPaths(tmp_path)
    paths.state_dir.mkdir(parents=True, exist_ok=True)
    paths.topics_dir.mkdir(parents=True, exist_ok=True)
    paths.models_yaml.parent.mkdir(parents=True, exist_ok=True)
    real_models = Path(__file__).resolve().parents[1] / "models.yaml"
    paths.models_yaml.write_text(real_models.read_text(encoding="utf-8"), encoding="utf-8")
    store = HarvesterStore(paths.db_path)
    store.set_watermark("active_topic", "t1")
    with store.connect() as conn:
        # Chronological arXiv cursor currently digging at 2024-06-01 (NOT done yet!)
        conn.execute(
            """
            INSERT INTO crawl_cursors (
                topic_slug, source, query_key, query_raw, direction, cursor_type,
                cursor_json, oldest_seen_date, items_yielded_total, status, updated_at
            ) VALUES (?, ?, ?, ?, 'backward', 'date_window', ?, ?, 120, 'ACTIVE', '2026-12-08T05:00:00Z')
            """,
            ("t1", "arxiv", "q1", "restir", '{"window_end": "2024-06-01", "window_days": 180, "start": 0}', "2024-06-01"),
        )
        # Relevance OpenReview cursor that happened to see a 1999 paper on page 1
        conn.execute(
            """
            INSERT INTO crawl_cursors (
                topic_slug, source, query_key, query_raw, direction, cursor_type,
                cursor_json, oldest_seen_date, items_yielded_total, status, updated_at
            ) VALUES (?, ?, ?, ?, 'backward', 'offset', ?, ?, 40, 'ACTIVE', '2026-12-08T05:00:00Z')
            """,
            ("t1", "openreview", "q1", "restir", '{"offset": 40}', "1999-12-31"),
        )

    snap = _collect_snapshot(paths, tmp_path)
    ds = snap["drill_summary"]
    assert ds["current_digging_date"] == "2024-06-01"
    assert ds["oldest_reached_date"] == "2024-06-01"  # Must NOT be 1999-12-31!
    assert ds["all_exhausted"] is False
    by_src = {d["source"]: d for d in snap["drill_progress"]}
    assert by_src["arxiv"]["traversal_mode"] == "chronological"
    assert by_src["openreview"]["traversal_mode"] == "relevance"
    assert by_src["openreview"]["oldest_date"] is None


def test_floor_date_api_updates_yaml_and_resumes_only_chronological_cursors(tmp_path: Path) -> None:
    """Changing Dig Back To Year (e.g. 2018 -> 2010) updates topic YAML and resumes ONLY chronological cursors."""
    import yaml
    from fastapi.testclient import TestClient
    from zrc_harvester.config import HarvesterPaths
    from zrc_harvester.ui.server import create_app

    paths = HarvesterPaths(tmp_path)
    paths.state_dir.mkdir(parents=True, exist_ok=True)
    paths.topics_dir.mkdir(parents=True, exist_ok=True)
    paths.models_yaml.parent.mkdir(parents=True, exist_ok=True)
    real_models = Path(__file__).resolve().parents[1] / "models.yaml"
    paths.models_yaml.write_text(real_models.read_text(encoding="utf-8"), encoding="utf-8")

    topic_file = paths.topics_dir / "t1.yaml"
    topic_file.write_text(
        yaml.safe_dump({"slug": "t1", "prompt": "Path tracing test topic prompt", "limits": {"backfill_floor_date": "2018-01-01"}}),
        encoding="utf-8",
    )

    store = HarvesterStore(paths.db_path)
    store.set_watermark("active_topic", "t1")
    with store.connect() as conn:
        conn.execute(
            """
            INSERT INTO crawl_cursors (
                topic_slug, source, query_key, query_raw, direction, cursor_type,
                cursor_json, oldest_seen_date, items_yielded_total, status, updated_at
            ) VALUES (?, ?, ?, ?, 'backward', 'date_window', ?, ?, 50, 'EXHAUSTED', '2026-12-08T05:00:00Z')
            """,
            ("t1", "arxiv", "q1", "restir", '{"window_end": "2017-12-31", "window_days": 180, "start": 0}', "2018-01-01"),
        )
        conn.execute(
            """
            INSERT INTO crawl_cursors (
                topic_slug, source, query_key, query_raw, direction, cursor_type,
                cursor_json, oldest_seen_date, items_yielded_total, status, updated_at
            ) VALUES (?, ?, ?, ?, 'backward', 'offset', ?, ?, 30, 'EXHAUSTED', '2026-12-08T05:00:00Z')
            """,
            ("t1", "openreview", "q1", "restir", '{"offset": 160}', "2000-01-01"),
        )

    app = create_app(paths=paths, zrc_root=tmp_path)
    csrf = app.state.csrf_token
    with TestClient(app) as client:
        # Reject invalid year
        bad = client.post("/api/topics/floor-date", json={"floor_date": "1800"}, headers={"X-ZRC-CSRF": csrf})
        assert bad.status_code == 400

        # Extend 2018 -> 2010
        ok = client.post("/api/topics/floor-date", json={"floor_date": "2010"}, headers={"X-ZRC-CSRF": csrf})
        assert ok.status_code == 200
        body = ok.json()
        assert body["floor_date"] == "2010-01-01"
        assert body["resumed_cursors"] == 1  # arXiv resumed, openreview untouched

    updated_yaml = yaml.safe_load(topic_file.read_text(encoding="utf-8"))
    assert updated_yaml["limits"]["backfill_floor_date"] == "2010-01-01"

    cursors = {c["source"]: c for c in store.list_cursors("t1", direction="backward")}
    assert cursors["arxiv"]["status"] == "ACTIVE"
    assert cursors["arxiv"]["cursor"].get("window_end") == "2017-12-31"  # Resumes from 2018, not 2026!
    assert cursors["openreview"]["status"] == "EXHAUSTED"
