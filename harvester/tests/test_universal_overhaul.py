"""Regression & adversarial tests for the Universal Harvester v1.2 Overhaul (all 12+ root-cause fixes)."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import httpx
import numpy as np
import pytest

from zrc_harvester.agents.academic import _clean_plain_query
from zrc_harvester.agents.orchestrator import HarvesterOrchestrator, QueryPlan
from zrc_harvester.agents.video import VideoAgent
from zrc_harvester.agents.web_social import WebSocialAgent
from zrc_harvester.bridge.promote import promote_since_watermark
from zrc_harvester.config import HarvesterPaths, TopicConfig, load_models_config
from zrc_harvester.gateway.nim_gateway import NIMGateway, local_hash_embed
from zrc_harvester.state.dedup import DedupEngine, _arxiv_base_prefix, titles_have_distinct_identity
from zrc_harvester.state.ranker import compute_bm25_probs
from zrc_harvester.state.store import HarvesterStore


def test_arxiv_base_prefix_never_splits_on_v_in_arxiv_and_tier0_preserves_distinct_v1_papers(tmp_path: Path) -> None:
    """Fix for S1 ('arxi%' wipeout): distinct arXiv v1 papers MUST NOT collide with existing arXiv papers in ZRC."""
    assert _arxiv_base_prefix("arxiv:2308.04079v1") == "arxiv:2308.04079"
    assert _arxiv_base_prefix("arxiv:2308.04079v2") == "arxiv:2308.04079"
    assert titles_have_distinct_identity("3DGS", "Other", "arxiv:2308.04079v1", "arxiv:1803.04305v2") is True

    # Build a minimal read-only ZRC index containing ONE existing arXiv paper
    zrc_db = tmp_path / "zrc_index.db"
    conn = sqlite3.connect(str(zrc_db))
    conn.execute("CREATE TABLE sources (source_id TEXT PRIMARY KEY, sha256 TEXT, content_sha256 TEXT)")
    conn.execute("INSERT INTO sources VALUES ('arxiv:1803.04305v2', 'sha1', 'csha1')")
    conn.commit()
    conn.close()

    store = HarvesterStore(tmp_path / "harvester.db")
    dedup = DedupEngine(store, zrc_db_path=zrc_db)

    # Brand-new v1 paper MUST be kept!
    d1 = dedup.evaluate_candidate(
        item_id="arxiv:2308.04079v1",
        canonical_id="arxiv:2308.04079v1",
        arxiv_base_id="2308.04079",
        arxiv_version=1,
        title="3D Gaussian Splatting for Real-Time Radiance Field Rendering",
        modality="paper",
    )
    assert d1.action == "KEEP"

    # Exact duplicate base ID (v1 already in vault) MUST still be dropped!
    d2 = dedup.evaluate_candidate(
        item_id="arxiv:1803.04305v1",
        canonical_id="arxiv:1803.04305v1",
        arxiv_base_id="1803.04305",
        arxiv_version=1,
        title="Existing Paper",
        modality="paper",
    )
    assert d2.action == "DROP_TIER0_ZRC"


def test_seen_candidates_stub_rejection_never_poisons_rich_primary_source(tmp_path: Path) -> None:
    """Fix for N2: HN 1-line stub rejection must NOT block GitHub/YouTube from later scoring full metadata."""
    store = HarvesterStore(tmp_path / "state.db")
    store.mark_seen_candidate("t1", "ph1", "gh:nvlabs/nvdiffrast", "hacker_news", "REJECTED_FLOOR", 0.402)

    # Blocked if HN sees it again
    assert store.is_seen_rejected("t1", "ph1", "gh:nvlabs/nvdiffrast", incoming_source="hacker_news") is True
    # ALLOWED when GitHub discovers it with full description & README!
    assert store.is_seen_rejected("t1", "ph1", "gh:nvlabs/nvdiffrast", incoming_source="github") is False

    # If GitHub itself rejects it with full metadata, GitHub stays blocked
    store.mark_seen_candidate("t1", "ph1", "gh:org/junk", "github", "REJECTED_FLOOR", 0.12)
    assert store.is_seen_rejected("t1", "ph1", "gh:org/junk", incoming_source="github") is True


def test_bm25_filters_stopwords_and_local_hash_embed_is_blake2b_deterministic() -> None:
    """Fixes for N3 (BM25 stopwords) & N7 (deterministic blake2b fallback vectors)."""
    q = "path tracing variance reduction through open source papers and implementations"
    probs = compute_bm25_probs(
        q,
        [
            "Seattle constrains new housing through single-family zoning",
            "MongoDB forks new open-source license for enterprise",
            "Path tracing variance reduction with ReSTIR GI and MIS",
        ],
    )
    assert probs[0] == 0.0
    assert probs[1] == 0.0
    assert probs[2] > 0.50

    v1 = local_hash_embed(["ReSTIR GI neural radiance caching"])
    v2 = local_hash_embed(["ReSTIR GI neural radiance caching"])
    assert np.allclose(v1, v2)
    assert float(np.linalg.norm(v1[0])) == pytest.approx(1.0, abs=1e-5)


def test_upsert_item_updates_kind_on_conflict(tmp_path: Path) -> None:
    """Fix for N6: fallback from pdf/arxiv_latex to paper_meta must update items.kind cleanly."""
    store = HarvesterStore(tmp_path / "state.db")
    store.upsert_item(
        {
            "item_id": "doi:10.1145/test",
            "canonical_id": "doi:10.1145/test",
            "kind": "pdf",
            "modality": "paper",
            "source": "openalex",
            "state": "QUEUED",
            "title": "Test Paper",
            "canonical_url": "https://doi.org/10.1145/test",
        }
    )
    store.upsert_item(
        {
            "item_id": "doi:10.1145/test",
            "canonical_id": "doi:10.1145/test",
            "kind": "paper_meta",
            "modality": "paper",
            "source": "openalex",
            "state": "COMMITTED",
            "title": "Test Paper",
            "canonical_url": "https://doi.org/10.1145/test",
            "local_path": "papers/paper_test.md",
        }
    )
    with store.connect() as conn:
        row = conn.execute("SELECT kind, state FROM items WHERE item_id = 'doi:10.1145/test'").fetchone()
    assert row["kind"] == "paper_meta"
    assert row["state"] == "COMMITTED"


def test_clean_plain_query_keeps_focused_single_clause() -> None:
    assert _clean_plain_query("ReSTIR OR resampled importance sampling") == "ReSTIR"
    assert _clean_plain_query("neural rendering, neural shading") == "neural rendering"


@pytest.mark.asyncio
async def test_nim_gateway_422_bisects_and_isolates_single_bad_passage(tmp_path: Path) -> None:
    """Fix for NIM HTTP 422 batch poisoning: single 422 item is isolated as 0.0 without failing the rest."""
    paths = HarvesterPaths(tmp_path)
    real_models = Path(__file__).resolve().parents[1] / "models.yaml"
    paths.models_yaml.parent.mkdir(parents=True, exist_ok=True)
    paths.models_yaml.write_text(real_models.read_text(encoding="utf-8"), encoding="utf-8")
    cfg = load_models_config(paths)
    store = HarvesterStore(tmp_path / "state.db")
    gw = NIMGateway(cfg, store)

    async def fake_post(role, url, model, payload, timeout_s=90.0):
        passages = [p["text"] for p in payload["passages"]]
        if any("POISON_422" in p for p in passages):
            req = httpx.Request("POST", url)
            resp = httpx.Response(422, request=req, text="content safety screening")
            raise httpx.HTTPStatusError("422", request=req, response=resp)
        return {"rankings": [{"index": i, "logit": 2.0} for i in range(len(passages))]}

    gw._post_json = fake_post  # type: ignore[method-assign]
    probs, _ = await gw.rerank("neural rendering", ["Good talk 1", "POISON_422 bad text", "Good talk 2"])
    assert probs[0] > 0.9
    assert probs[1] == 0.0
    assert probs[2] > 0.9


@pytest.mark.asyncio
async def test_triage_is_fail_closed_when_llm_omits_item_id(tmp_path: Path) -> None:
    """Fix for N1: omitted items in triage_llm response MUST be re-queued, never silently accepted."""
    paths = HarvesterPaths(tmp_path)
    real_models = Path(__file__).resolve().parents[1] / "models.yaml"
    paths.models_yaml.parent.mkdir(parents=True, exist_ok=True)
    paths.models_yaml.write_text(real_models.read_text(encoding="utf-8"), encoding="utf-8")
    cfg = load_models_config(paths)
    store = HarvesterStore(tmp_path / "state.db")
    topic = TopicConfig(slug="t1", prompt="Path tracing and neural rendering")
    gw = NIMGateway(cfg, store)
    orch = HarvesterOrchestrator(paths, cfg, topic, store, gw)

    c1 = {"item_id": "id:good", "canonical_id": "id:good", "source": "arxiv", "modality": "paper", "kind": "pdf", "title": "Good", "canonical_url": "https://a"}
    c2 = {"item_id": "id:omitted", "canonical_id": "id:omitted", "source": "hacker_news", "modality": "web", "kind": "web_article", "title": "Brainrot", "canonical_url": "https://b"}
    store.upsert_item({**c1, "state": "RUNNING"}, topic_slug=topic.slug)
    store.upsert_item({**c2, "state": "RUNNING"}, topic_slug=topic.slug)

    from zrc_harvester.agents.orchestrator import TriageBatchResult, TriageItemVerdict

    orch.gateway.chat_json = AsyncMock(  # type: ignore[method-assign]
        return_value=TriageBatchResult(decisions=[TriageItemVerdict(item_id="id:good", keep=True, summary="Solid paper")])
    )
    kept = await orch._run_toolless_triage([c1, c2], plan_hash="ph1")
    assert [k["item_id"] for k in kept] == ["id:good"]
    with store.connect() as conn:
        st = conn.execute("SELECT state FROM items WHERE item_id = 'id:omitted'").fetchone()["state"]
    assert st == "QUEUED"


@pytest.mark.asyncio
async def test_universal_youtube_backward_drill_runs_3_passes_not_one_shot(tmp_path: Path) -> None:
    """Universal YouTube search runs 3 distinct passes across the whole platform before marking EXHAUSTED."""
    store = HarvesterStore(tmp_path / "state.db")
    topic = TopicConfig(slug="t1", prompt="Neural rendering")
    va = VideoAgent(store, topic)
    seen_queries: list[str] = []

    async def fake_search(client, query, *, limit, sort_by_date, direction):
        seen_queries.append(query)
        return []

    va._search_youtube_api_or_ytdlp = fake_search  # type: ignore[method-assign]
    async with httpx.AsyncClient() as client:
        await va.drill_youtube_search_backward(client, "neural rendering")
        await va.drill_youtube_search_backward(client, "neural rendering")
        await va.drill_youtube_search_backward(client, "neural rendering")
        await va.drill_youtube_search_backward(client, "neural rendering")  # 4th call must be no-op (EXHAUSTED)

    assert len(seen_queries) == 3
    assert seen_queries[0] == "neural rendering"
    assert "lecture" in seen_queries[1]
    assert "conference" in seen_queries[2]


def test_promote_since_watermark_never_abandons_earlier_failed_slot(tmp_path: Path, monkeypatch) -> None:
    """Fix for C3: if slot A fails promotion, slot B succeeding must NOT advance watermark past slot A."""
    paths = HarvesterPaths(tmp_path)
    store = HarvesterStore(tmp_path / "state.db")
    slot_a = paths.harvest_dir / "2026-12-07" / "20-00-00Z_AAAAAA"
    slot_b = paths.harvest_dir / "2026-12-07" / "21-00-00Z_BBBBBB"
    (slot_a / "web_social").mkdir(parents=True)
    (slot_b / "web_social").mkdir(parents=True)
    (slot_a / "web_social" / "a.md").write_text("# A", encoding="utf-8")
    (slot_b / "web_social" / "b.md").write_text("# B", encoding="utf-8")
    import json

    (slot_a / "MANIFEST.json").write_text(
        json.dumps({"slot_utc": "2026-12-07/20-00-00Z_AAAAAA", "items": [{"item_id": "a", "kind": "web_article", "local_path": "web_social/a.md", "canonical_url": "https://a"}]}),
        encoding="utf-8",
    )
    (slot_b / "MANIFEST.json").write_text(
        json.dumps({"slot_utc": "2026-12-07/21-00-00Z_BBBBBB", "items": [{"item_id": "b", "kind": "web_article", "local_path": "web_social/b.md", "canonical_url": "https://b"}]}),
        encoding="utf-8",
    )

    def fake_cli(zrc_root, args):
        if "a.md" in str(args[-1]):
            return 1, "", "simulated failure"
        return 0, '{"status": "INGESTED"}', ""

    monkeypatch.setattr("zrc_harvester.bridge.promote._run_zrc_cli", fake_cli)
    res = promote_since_watermark(paths, store, tmp_path)
    assert res["slots_processed"] == 2
    assert res["new_watermark"] is None  # Must NOT jump past failed slot A!


def test_drill_snapshot_moves_live_and_never_freezes_at_today(tmp_path: Path):
    """If 1 of 8 queries is still at Today while others dug to 2021-2022, UI must show real % and live cursor date."""
    from zrc_harvester.config import HarvesterPaths
    from zrc_harvester.state.store import HarvesterStore
    from zrc_harvester.ui.server import _collect_snapshot

    paths = HarvesterPaths(tmp_path)
    paths.state_dir.mkdir(parents=True, exist_ok=True)
    paths.topics_dir.mkdir(parents=True, exist_ok=True)
    paths.models_yaml.parent.mkdir(parents=True, exist_ok=True)
    real_models = Path(__file__).resolve().parents[1] / "models.yaml"
    paths.models_yaml.write_text(real_models.read_text(encoding="utf-8"), encoding="utf-8")
    (paths.topics_dir / "t.yaml").write_text(
        "slug: t\nprompt: test rendering topic\nlimits:\n  backfill_floor_date: '2018-01-01'\n",
        encoding="utf-8",
    )
    store = HarvesterStore(paths.db_path)
    store.set_watermark("active_topic", "t")
    # Query 1: still at today
    store.get_or_create_cursor("t", "github", "q1", "gaussian splatting", "backward", "date_window", {"window_end": "2026-12-08"})
    store.update_cursor("t", "github", "q1", "backward", cursor={"window_end": "2026-12-08"}, oldest_seen_date="2026-12-01", items_delta=50)
    # Query 2: dug down to 2021-12-08 and polled MORE recently
    store.get_or_create_cursor("t", "github", "q2", "multiple importance sampling", "backward", "date_window", {"window_end": "2026-12-08"})
    store.update_cursor("t", "github", "q2", "backward", cursor={"window_end": "2021-12-08"}, oldest_seen_date="2021-12-10", items_delta=30)
    # Force q2 to have a strictly newer last_polled_at than q1
    with store.connect() as conn:
        conn.execute("UPDATE crawl_cursors SET last_polled_at = 1000.0 WHERE query_key = 'q1'")
        conn.execute("UPDATE crawl_cursors SET last_polled_at = 2000.0 WHERE query_key = 'q2'")
    # OpenReview relevance cursor with partial offset=75/150 (50%)
    store.get_or_create_cursor("t", "openreview", "q3", "neural rendering", "backward", "offset", {"offset": 0})
    store.update_cursor("t", "openreview", "q3", "backward", cursor={"offset": 75}, items_delta=20)

    snap = _collect_snapshot(paths, tmp_path)
    gh = next(d for d in snap["drill_progress"] if d["source"] == "github")
    orv = next(d for d in snap["drill_progress"] if d["source"] == "openreview")
    assert gh["oldest_date"] == "2021-12-08"
    assert gh["last_polled_date"] == "2021-12-08"
    assert gh["last_polled_query"] == "multiple importance sampling"
    assert gh["percent"] >= 25  # Average of 0% (q1) and ~56% (q2) -> ~28%, NOT frozen at 0%!
    assert orv["percent"] == 50  # 75/150 -> 50%, NOT frozen at 0%!
    assert snap["drill_summary"]["live_source"] == "github"
    assert snap["drill_summary"]["current_digging_date"] == "2021-12-08"
    assert snap["drill_summary"]["oldest_reached_date"] == "2021-12-08"


def test_crossref_handles_invalid_year_without_unbound_error():
    """Crossref date parser must not raise UnboundLocalError on out-of-range years and must sort by published desc."""
    import asyncio
    from zrc_harvester.agents.academic import AcademicAgent
    from zrc_harvester.config import TopicConfig
    from zrc_harvester.gateway.pacer import DomainPacerRegistry
    from zrc_harvester.state.store import HarvesterStore

    class _FakeResp:
        status_code = 200
        def raise_for_status(self): pass
        def json(self):
            return {
                "message": {
                    "next-cursor": "abc",
                    "items": [
                        {
                            "title": ["Neural Rendering Future Test"],
                            "DOI": "10.1000/test1",
                            "URL": "https://doi.org/10.1000/test1",
                            "container-title": ["SIGGRAPH"],
                            "abstract": "Neural rendering variance reduction test.",
                            "published": {"date-parts": [[2099, 1, 1]]},
                        }
                    ],
                }
            }

    seen_params = {}
    class _FakeClient:
        async def get(self, url, params=None):
            seen_params.update(params or {})
            return _FakeResp()

    import tempfile
    with tempfile.TemporaryDirectory() as td:
        store = HarvesterStore(Path(td) / "s.db")
        topic = TopicConfig(slug="t", prompt="neural rendering")
        agent = AcademicAgent(store, topic, DomainPacerRegistry())
        items, nxt, err, oldest = asyncio.run(
            agent._execute_crossref(_FakeClient(), "neural rendering", rows=10, cursor="*", extra_filter="from-pub-date:2018-01-01", direction="backward")
        )
        assert err is None
        assert nxt == "abc"
        assert len(items) == 1
        assert items[0]["published_date"] is None
        assert oldest is None
        assert "sort" not in seen_params  # Crossref forbids sort=published with cursor=* (HTTP 400)
        assert seen_params["cursor"] == "*"
