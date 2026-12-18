"""Exit Gate H2/H3 tests: Dedup veto (Part 1/2, arXiv v1->v2, cross-modal clustering), crash recovery, ranking, YouTube fallback."""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta
from pathlib import Path

import httpx
import numpy as np
import pytest
import respx

from zrc_harvester.agents.video import VideoAgent, extract_hidden_links_regex
from zrc_harvester.config import RankingWeightsConfig, SeedChannel, TopicConfig
from zrc_harvester.state.dedup import DedupEngine, compute_normalized_text_hash, extract_canonical_identity
from zrc_harvester.state.ranker import compute_bm25_probs, score_and_rank_candidates
from zrc_harvester.state.store import HarvesterStore


def test_dedup_never_drops_series_or_arxiv_revisions_or_cross_modal(tmp_path: Path) -> None:
    store = HarvesterStore(tmp_path / "state.db")
    dedup = DedupEngine(store)
    identical_vec = np.ones(16, dtype=np.float32)

    # Commit arXiv v1 paper
    store.upsert_item(
        {
            "item_id": "arxiv:2512.08296v1",
            "canonical_id": "arxiv:2512.08296v1",
            "kind": "arxiv_latex",
            "modality": "paper",
            "source": "arxiv",
            "state": "COMMITTED",
            "title": "ReSTIR Path Tracing Part 1",
            "canonical_url": "https://arxiv.org/abs/2512.08296v1",
            "content_sha256": compute_normalized_text_hash("Paper v1 text"),
            "work_cluster_id": "wc_restir01",
        }
    )
    store.save_vector("arxiv:2512.08296v1", "nvidia/nemotron-3.5-embed-8b", "paper", identical_vec)

    # 1. Exact duplicate arXiv v1 -> DROP
    d1 = dedup.evaluate_candidate(
        item_id="arxiv:2512.08296v1",
        canonical_id="arxiv:2512.08296v1",
        arxiv_base_id="2512.08296",
        arxiv_version=1,
        title="ReSTIR Path Tracing Part 1",
        modality="paper",
    )
    assert d1.action == "DROP_TIER1_ID"

    # 2. Newer revision arXiv v2 -> KEEP with supersedes_item_id & SAME work_cluster_id!
    d2 = dedup.evaluate_candidate(
        item_id="arxiv:2512.08296v2",
        canonical_id="arxiv:2512.08296v2",
        arxiv_base_id="2512.08296",
        arxiv_version=2,
        title="ReSTIR Path Tracing Part 1 (Revised)",
        modality="paper",
    )
    assert d2.action == "KEEP"
    assert d2.supersedes_item_id == "arxiv:2512.08296v1"
    assert d2.work_cluster_id == "wc_restir01"

    # 3. Same modality "Part 2" with cosine=1.0 -> Identity-Distinctness Veto MUST KEEP!
    d3 = dedup.evaluate_candidate(
        item_id="url:part2",
        canonical_id="url:part2",
        arxiv_base_id=None,
        arxiv_version=None,
        title="ReSTIR Path Tracing Part 2",
        modality="paper",
        embedding=identical_vec,
        embed_model_id="nvidia/nemotron-3.5-embed-8b",
    )
    assert d3.action == "KEEP"

    # 4. Cross-modal GitHub Repo + YouTube Talk with cosine=1.0 -> MUST KEEP & SHARE work_cluster_id!
    d4 = dedup.evaluate_candidate(
        item_id="gh:nvidia/restir-pt",
        canonical_id="gh:nvidia/restir-pt",
        arxiv_base_id=None,
        arxiv_version=None,
        title="ReSTIR Path Tracing Official Code",
        modality="code",
        embedding=identical_vec,
        embed_model_id="nvidia/nemotron-3.5-embed-8b",
    )
    assert d4.action == "KEEP"
    assert d4.work_cluster_id == "wc_restir01"

    d5 = dedup.evaluate_candidate(
        item_id="yt:abc12345678",
        canonical_id="yt:abc12345678",
        arxiv_base_id=None,
        arxiv_version=None,
        title="SIGGRAPH Talk: ReSTIR Path Tracing",
        modality="video",
        embedding=identical_vec,
        embed_model_id="nvidia/nemotron-3.5-embed-8b",
    )
    assert d5.action == "KEEP"
    assert d5.work_cluster_id == "wc_restir01"


def test_crashed_staged_item_never_blackholes_rerun(tmp_path: Path) -> None:
    store = HarvesterStore(tmp_path / "state.db")
    dedup = DedupEngine(store)
    store.upsert_item(
        {
            "item_id": "arxiv:2610.99999v1",
            "canonical_id": "arxiv:2610.99999v1",
            "kind": "arxiv_latex",
            "modality": "paper",
            "source": "arxiv",
            "state": "STAGED",  # Simulated mid-run crash before COMMITTED
            "title": "Unfinished Paper",
            "canonical_url": "https://arxiv.org/abs/2610.99999v1",
        }
    )
    dec = dedup.evaluate_candidate(
        item_id="arxiv:2610.99999v1",
        canonical_id="arxiv:2610.99999v1",
        arxiv_base_id="2610.99999",
        arxiv_version=1,
        title="Unfinished Paper",
        modality="paper",
    )
    assert dec.action == "KEEP"


def test_tier0_zrc_vault_dedup(tmp_path: Path) -> None:
    zrc_db = tmp_path / "zrc_index.db"
    conn = sqlite3.connect(str(zrc_db))
    conn.execute("CREATE TABLE sources (source_id TEXT PRIMARY KEY, sha256 TEXT, content_sha256 TEXT)")
    conn.execute("INSERT INTO sources VALUES ('arxiv:2501.12345', 'deadbeef', 'cafebabe')")
    conn.commit()
    conn.close()

    store = HarvesterStore(tmp_path / "state.db")
    dedup = DedupEngine(store, zrc_db_path=zrc_db)
    dec = dedup.evaluate_candidate(
        item_id="arxiv:2501.12345v1",
        canonical_id="arxiv:2501.12345v1",
        arxiv_base_id="2501.12345",
        arxiv_version=1,
        title="Existing Vault Paper",
        modality="paper",
    )
    assert dec.action == "DROP_TIER0_ZRC"


def test_hybrid_ranker_enforces_relevance_floor_and_cold_start() -> None:
    recent_date = (date.today() - timedelta(days=1)).isoformat()
    today_date = date.today().isoformat()
    candidates = [
        {
            "item_id": "good_new",
            "modality": "paper",
            "published_date": recent_date,
            "raw_impact": 0,
            "rerank_prob": 0.88,
        },
        {
            "item_id": "viral_noise",
            "modality": "code",
            "published_date": today_date,
            "raw_impact": 50000,
            "rerank_prob": 0.20,  # Below relevance_floor -> MUST be rejected despite 50k stars!
        },
    ]
    accepted, rejected = score_and_rank_candidates(candidates, RankingWeightsConfig(), relevance_floor=0.55)
    assert [c["item_id"] for c in accepted] == ["good_new"]
    assert [c["item_id"] for c in rejected] == ["viral_noise"]
    assert accepted[0]["scores"]["importance"] == 0.45  # Cold-start prior applied!
    probs = compute_bm25_probs("ReSTIR path tracing", ["ReSTIR path tracing paper", "banana cake recipe"])
    assert probs[0] > probs[1]


@pytest.mark.asyncio
async def test_youtube_rss_404_falls_back_to_playlist_items_and_regex_extracts_links(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("YOUTUBE_API_KEY", "test-yt-key")
    store = HarvesterStore(tmp_path / "state.db")
    topic = TopicConfig(
        slug="test",
        prompt="path tracing",
        seed_youtube_channels=[SeedChannel(name="TestChan", channel_id="UC1234567890123456789012")],
    )
    agent = VideoAgent(store, topic)

    with respx.mock(assert_all_called=False) as mock:
        mock.get("https://www.youtube.com/feeds/videos.xml").mock(return_value=httpx.Response(404))
        mock.get("https://www.googleapis.com/youtube/v3/playlistItems").mock(
            return_value=httpx.Response(
                200,
                json={
                    "items": [
                        {
                            "snippet": {
                                "title": "ReSTIR PT Explained",
                                "description": "Paper: https://arxiv.org/abs/2512.08296 Code: https://github.com/NVIDIAGameWorks/Falcor",
                                "publishedAt": "2026-12-05T10:00:00Z",
                                "resourceId": {"videoId": "dQw4w9WgXcQ"},
                            }
                        }
                    ]
                },
            )
        )
        items = await agent.discover()

    assert len(items) == 1
    assert items[0]["source"] == "youtube_data_api"
    assert "https://arxiv.org/abs/2512.08296" in items[0]["extracted_links"]
    assert "https://github.com/NVIDIAGameWorks/Falcor" in items[0]["extracted_links"]
    assert len(extract_hidden_links_regex("Check https://doi.org/10.1145/3592407")) == 1
