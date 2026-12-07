"""Dual-Direction (Forward Watch + Backward Drill) tests: cursors, dry-well, recency-neutral ranking, yt-dlp guard."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import httpx
import pytest
import respx

from zrc_harvester.agents.academic import AcademicAgent
from zrc_harvester.agents.video import VideoAgent
from zrc_harvester.agents.web_social import WebSocialAgent
from zrc_harvester.config import RankingWeightsConfig, TopicConfig
from zrc_harvester.state.ranker import score_and_rank_candidates
from zrc_harvester.state.store import HarvesterStore


@pytest.mark.asyncio
async def test_openalex_backward_cursor_advances_and_exhausts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENALEX_API_KEY", "test-oa-key")
    store = HarvesterStore(tmp_path / "state.db")
    topic = TopicConfig(slug="pt", prompt="path tracing")
    agent = AcademicAgent(store, topic)

    call_cursors: list[str] = []

    with respx.mock(assert_all_called=False) as mock:
        def _handler(req: httpx.Request) -> httpx.Response:
            c = req.url.params.get("cursor", "")
            call_cursors.append(c)
            if c == "*":
                return httpx.Response(
                    200,
                    json={
                        "meta": {"next_cursor": "CURSOR_PAGE_2"},
                        "results": [
                            {
                                "id": "https://openalex.org/W1",
                                "title": "ReSTIR GI 2025",
                                "publication_date": "2025-06-01",
                                "cited_by_count": 42,
                                "primary_location": {"landing_page_url": "https://example.org/w1"},
                            }
                        ],
                    },
                )
            return httpx.Response(
                200,
                json={
                    "meta": {"next_cursor": None},
                    "results": [
                        {
                            "id": "https://openalex.org/W2",
                            "title": "ReSTIR PT 2022",
                            "publication_date": "2022-07-15",
                            "cited_by_count": 320,
                            "primary_location": {"landing_page_url": "https://example.org/w2"},
                        }
                    ],
                },
            )

        mock.get("https://api.openalex.org/works").mock(side_effect=_handler)
        async with httpx.AsyncClient() as client:
            p1 = await agent.drill_openalex_backward(client, "path tracing OR ReSTIR")
            p2 = await agent.drill_openalex_backward(client, "path tracing OR ReSTIR")
            p3 = await agent.drill_openalex_backward(client, "path tracing OR ReSTIR")  # Should skip EXHAUSTED!

    assert call_cursors == ["*", "CURSOR_PAGE_2"]
    assert len(p1) == 1 and len(p2) == 1 and len(p3) == 0
    cursors = store.list_cursors("pt", direction="backward")
    assert cursors[0]["status"] == "EXHAUSTED"
    assert cursors[0]["oldest_seen_date"] == "2022-07-15"


@pytest.mark.asyncio
async def test_hn_backward_epoch_cursor_digs_older_without_repeating(tmp_path: Path) -> None:
    store = HarvesterStore(tmp_path / "state.db")
    topic = TopicConfig(slug="pt", prompt="path tracing")
    agent = WebSocialAgent(store, topic)
    seen_filters: list[str] = []

    with respx.mock(assert_all_called=False) as mock:
        def _hn_handler(req: httpx.Request) -> httpx.Response:
            nf = req.url.params.get("numericFilters", "")
            seen_filters.append(nf)
            if len(seen_filters) == 1:
                return httpx.Response(
                    200,
                    json={"hits": [{"objectID": "1", "title": "2025 Post", "url": "https://a.example/1", "created_at": "2025-05-01T00:00:00Z", "created_at_i": 1746057600, "points": 90, "num_comments": 20}]},
                )
            return httpx.Response(
                200,
                json={"hits": [{"objectID": "2", "title": "2023 Post", "url": "https://a.example/2", "created_at": "2023-08-01T00:00:00Z", "created_at_i": 1690848000, "points": 210, "num_comments": 50}]},
            )

        mock.get("https://hn.algolia.com/api/v1/search_by_date").mock(side_effect=_hn_handler)
        async with httpx.AsyncClient() as client:
            r1 = await agent.drill_hn_backward(client, "3D Gaussian Splatting")
            r2 = await agent.drill_hn_backward(client, "3D Gaussian Splatting")

    assert len(r1) == 1 and len(r2) == 1
    assert "created_at_i<1746057599" in seen_filters[1]
    cur = store.list_cursors("pt", direction="backward")[0]
    assert cur["oldest_seen_date"] == "2023-07-31"


def test_backward_drill_uses_recency_neutral_ranking_for_landmark_papers() -> None:
    candidates = [
        {
            "item_id": "classic_2021",
            "modality": "paper",
            "direction": "backward",
            "published_date": "2021-07-01",
            "raw_impact": 800,
            "rerank_prob": 0.85,
        },
        {
            "item_id": "recent_mediocre",
            "modality": "paper",
            "direction": "forward",
            "published_date": "2026-12-06",
            "raw_impact": 0,
            "rerank_prob": 0.60,
        },
    ]
    accepted, _ = score_and_rank_candidates(candidates, RankingWeightsConfig(), relevance_floor=0.55)
    assert accepted[0]["item_id"] == "classic_2021"
    assert accepted[0]["final_score"] > 0.85


@pytest.mark.asyncio
async def test_video_fetch_captions_false_never_invokes_ytdlp(tmp_path: Path) -> None:
    store = HarvesterStore(tmp_path / "state.db")
    agent = VideoAgent(store, TopicConfig(slug="pt", prompt="path tracing"))
    cand = {
        "item_id": "yt:abc12345678",
        "video_id": "abc12345678",
        "title": "SIGGRAPH Path Tracing Talk",
        "abstract": "Paper https://arxiv.org/abs/2512.08296",
        "canonical_url": "https://www.youtube.com/watch?v=abc12345678",
        "extracted_links": [],
    }
    with patch("zrc_harvester.agents.video.subprocess.run") as mock_sub:
        md = await agent.capture_caption_markdown(cand, fetch_captions=False, jitter=False)
        assert mock_sub.call_count == 0
        assert "https://arxiv.org/abs/2512.08296" in md


def test_durable_queue_never_drops_item_11_and_recovers_after_crash(tmp_path: Path) -> None:
    store = HarvesterStore(tmp_path / "state.db")
    # Enqueue 25 relevant items (#1 .. #25) — NONE may ever be dropped!
    for i in range(1, 26):
        ok = store.enqueue_item(
            {
                "item_id": f"arxiv:2512.{10000 + i}v1",
                "canonical_id": f"arxiv:2512.{10000 + i}v1",
                "kind": "pdf",
                "modality": "paper",
                "source": "arxiv",
                "title": f"Important Path Tracing Paper #{i}",
                "canonical_url": f"https://arxiv.org/abs/2512.{10000 + i}v1",
                "rerank_prob": 0.90 - i * 0.01,
                "final_score": 0.90 - i * 0.01,
            }
        )
        assert ok is True

    assert store.count_queued_items() == 25

    # Batch 1 claims top 10 (#1..#10); simulate crash after committing only #1..#7!
    b1 = store.claim_queued_items(limit=10)
    assert len(b1) == 10
    assert store.count_queued_items() == 15
    for item in b1[:7]:
        store.set_item_state(item["item_id"], "COMMITTED")

    # Simulate restart crash recovery: #8..#10 left RUNNING must be recovered back to QUEUED!
    reaped = store.reap_stale_running_items(stale_seconds=0)
    assert reaped == 3
    assert store.count_queued_items() == 18

    # Drain remaining 18 items in 2 more batches -> ALL 25/25 committed with ZERO lost items!
    b2 = store.claim_queued_items(limit=10)
    b3 = store.claim_queued_items(limit=10)
    assert len(b2) == 10 and len(b3) == 8
    for item in b2 + b3:
        store.set_item_state(item["item_id"], "COMMITTED")
    assert store.count_queued_items() == 0
    assert store.get_item_counts()["COMMITTED"] == 25
