"""Tests verifying all 6 quality, dedup, anti-drift, and per-pillar balance guards (zero star-count bias)."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import httpx
import pytest

from zrc_harvester.agents.academic import AcademicAgent
from zrc_harvester.agents.orchestrator import HarvesterOrchestrator, QueryPlan, TriageBatchResult, TriageItemVerdict
from zrc_harvester.agents.video import VideoAgent
from zrc_harvester.agents.web_social import WebSocialAgent
from zrc_harvester.bridge.promote import promote_manifest
from zrc_harvester.config import HarvesterPaths, TopicConfig, load_models_config
from zrc_harvester.state.dedup import DedupEngine, compute_readme_shingles, readme_jaccard
from zrc_harvester.state.store import HarvesterStore


def _make_topic() -> TopicConfig:
    return TopicConfig(
        slug="path-tracing-neural-rendering",
        prompt="Path tracing variance reduction, ReSTIR GI, neural rendering, Mitsuba 3, Slang, and 3DGS.",
        scope_exclusions=[
            "Non-optical RF/radar/sonar/ultrasound waves",
            "Pure statistics importance sampling without rendering context",
        ],
    )


def test_github_content_gate_preserves_zero_and_two_star_gems(tmp_path: Path) -> None:
    store = HarvesterStore(tmp_path / "state.db")
    agent = WebSocialAgent(store, _make_topic())
    seen_queries: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_queries.append(str(request.url.params.get("q") or ""))
        return httpx.Response(
            200,
            json={
                "total_count": 6,
                "items": [
                    # 2-star hidden gem (GTX 1650 neural renderer) -> MUST SURVIVE
                    {
                        "full_name": "dev/gtx1650-neural-renderer",
                        "html_url": "https://github.com/dev/gtx1650-neural-renderer",
                        "description": "Real-time neural renderer optimized for GTX 1650",
                        "language": "C++",
                        "size": 1420,
                        "stargazers_count": 2,
                        "fork": False,
                        "is_template": False,
                        "created_at": "2026-12-10T00:00:00Z",
                    },
                    # 0-star original Slang renderer with no description -> MUST SURVIVE (has real code!)
                    {
                        "full_name": "dev/slang-restir-pt",
                        "html_url": "https://github.com/dev/slang-restir-pt",
                        "description": "",
                        "language": "Slang",
                        "size": 310,
                        "stargazers_count": 0,
                        "fork": False,
                        "is_template": False,
                        "created_at": "2026-12-11T00:00:00Z",
                    },
                    # Official fork -> DROP
                    {
                        "full_name": "user/gaussian-splatting-fork",
                        "html_url": "https://github.com/user/gaussian-splatting-fork",
                        "description": "Fork of 3DGS",
                        "language": "Python",
                        "size": 2500,
                        "stargazers_count": 50,
                        "fork": True,
                        "is_template": False,
                    },
                    # 0 KB empty repo -> DROP
                    {
                        "full_name": "user/empty-repo",
                        "html_url": "https://github.com/user/empty-repo",
                        "description": "Empty 3DGS placeholder",
                        "language": "Python",
                        "size": 0,
                        "stargazers_count": 10,
                        "fork": False,
                        "is_template": False,
                    },
                    # Template repo -> DROP
                    {
                        "full_name": "user/template-3dgs",
                        "html_url": "https://github.com/user/template-3dgs",
                        "description": "Template repo",
                        "language": "Python",
                        "size": 100,
                        "stargazers_count": 20,
                        "fork": False,
                        "is_template": True,
                    },
                    # No description AND no language -> DROP
                    {
                        "full_name": "user/blank-notes",
                        "html_url": "https://github.com/user/blank-notes",
                        "description": "",
                        "language": None,
                        "size": 12,
                        "stargazers_count": 5,
                        "fork": False,
                        "is_template": False,
                    },
                ],
            },
        )

    async def _run() -> list[dict[str, Any]]:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            items, _, _ = await agent._execute_github_search(
                client, q="neural rendering", sort="updated", per_page=10, page=1, direction="forward"
            )
            return items

    items = asyncio.run(_run())
    assert seen_queries and "fork:false" in seen_queries[0]
    ids = {i["item_id"] for i in items}
    assert ids == {"gh:dev/gtx1650-neural-renderer", "gh:dev/slang-restir-pt"}


def test_openreview_v2_excludes_review_replies_and_keeps_submissions(tmp_path: Path) -> None:
    store = HarvesterStore(tmp_path / "state.db")
    agent = AcademicAgent(store, _make_topic())

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "notes": [
                    {
                        "id": "sub123",
                        "forum": "sub123",
                        "replyto": None,
                        "pdate": 1734000000000,
                        "content": {
                            "title": {"value": "Neural Radiance Caching for Path Tracing"},
                            "abstract": {"value": "Real-time path tracing with neural caching."},
                            "venue": {"value": "ICLR 2026 Oral"},
                        },
                    },
                    {
                        "id": "rev999",
                        "forum": "sub123",
                        "replyto": "sub123",
                        "pdate": 1734000000000,
                        "content": {
                            "title": {"value": "W1: Interpretation of the variance reduction guarantee."},
                            "abstract": {"value": "Official reviewer weakness comment."},
                        },
                    },
                ]
            },
        )

    async def _run() -> list[dict[str, Any]]:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            items, _ = await agent._execute_openreview(client, "variance reduction", offset=0, limit=10, direction="forward")
            return items

    items = asyncio.run(_run())
    assert len(items) == 1
    assert items[0]["item_id"] == "openreview:sub123"


def test_openalex_arxiv_id_unification_and_exact_title_dedup(tmp_path: Path) -> None:
    store = HarvesterStore(tmp_path / "state.db")
    dedup = DedupEngine(store, topic_slug="path-tracing-neural-rendering")

    # Commit arXiv paper first
    store.upsert_item(
        {
            "topic_slug": "path-tracing-neural-rendering",
            "item_id": "arxiv:2601.12345v1",
            "canonical_id": "arxiv:2601.12345v1",
            "kind": "arxiv_latex",
            "modality": "paper",
            "source": "arxiv",
            "state": "COMMITTED",
            "title": "Adaptive Shells for Efficient Neural Radiance Field Rendering",
            "canonical_url": "https://arxiv.org/abs/2601.12345v1",
            "work_cluster_id": "wc_shells",
        }
    )

    # OpenAlex copy with different DOI but identical normalized title -> DROP_TIER3_TITLE
    dec = dedup.evaluate_candidate(
        item_id="doi:10.1145/3618390",
        canonical_id="doi:10.1145/3618390",
        arxiv_base_id=None,
        arxiv_version=None,
        title="Adaptive Shells for Efficient Neural Radiance Field Rendering!",
        modality="paper",
    )
    assert dec.action == "DROP_TIER3_TITLE"

    # Distinct Part 1 vs Part 2 papers -> MUST KEEP both!
    store.upsert_item(
        {
            "topic_slug": "path-tracing-neural-rendering",
            "item_id": "doi:10.1145/part1",
            "canonical_id": "doi:10.1145/part1",
            "kind": "pdf",
            "modality": "paper",
            "source": "openalex",
            "state": "COMMITTED",
            "title": "Path Tracing Variance Reduction Course Part 1",
            "canonical_url": "https://doi.org/10.1145/part1",
            "work_cluster_id": "wc_part1",
        }
    )
    dec_part2 = dedup.evaluate_candidate(
        item_id="doi:10.1145/part2",
        canonical_id="doi:10.1145/part2",
        arxiv_base_id=None,
        arxiv_version=None,
        title="Path Tracing Variance Reduction Course Part 2",
        modality="paper",
    )
    assert dec_part2.action == "KEEP"


def test_cross_modal_video_does_not_forge_rerank_or_parent_abstract(tmp_path: Path) -> None:
    store = HarvesterStore(tmp_path / "state.db")
    agent = VideoAgent(store, _make_topic())

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"title": "PhysGen: Rigid-Body Image-to-Video", "author_name": "RandomLab"})

    parent = {
        "source": "github",
        "modality": "code",
        "title": "med-air/EndoGS: Endoscopic 3D Gaussian Splatting",
        "canonical_url": "https://github.com/med-air/EndoGS",
        "rerank_prob": 0.92,
        "final_score": 0.89,
        "extracted_links": ["https://www.youtube.com/watch?v=lCc1rHePEFQ"],
    }

    async def _run() -> list[dict[str, Any]]:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await agent.resolve_cross_modal_youtube_links(client, [parent])

    promoted = asyncio.run(_run())
    assert len(promoted) == 1
    vid = promoted[0]
    assert "rerank_prob" not in vid
    assert vid["needs_rerank"] is True
    assert "Endoscopic" not in vid["abstract"]
    assert "PhysGen" in vid["abstract"]


def test_per_pillar_deficit_round_robin_prevents_3dgs_starvation(tmp_path: Path) -> None:
    store = HarvesterStore(tmp_path / "state.db")
    slug = "path-tracing-neural-rendering"

    # Flood queue with 8 very high-scoring 3DGS papers + 2 ReSTIR papers + 2 Path Tracing papers
    for i in range(8):
        store.enqueue_item(
            {
                "item_id": f"arxiv:2601.000{i}v1",
                "canonical_id": f"arxiv:2601.000{i}v1",
                "kind": "arxiv_latex",
                "modality": "paper",
                "source": "arxiv",
                "title": f"3DGS Paper {i}",
                "canonical_url": f"https://arxiv.org/abs/2601.000{i}v1",
                "pillar": "3d-gaussian-splatting",
                "rerank_prob": 0.95,
                "final_score": 0.95 - i * 0.001,
            },
            topic_slug=slug,
        )
    for i in range(2):
        store.enqueue_item(
            {
                "item_id": f"arxiv:2602.000{i}v1",
                "canonical_id": f"arxiv:2602.000{i}v1",
                "kind": "arxiv_latex",
                "modality": "paper",
                "source": "arxiv",
                "title": f"ReSTIR PT Paper {i}",
                "canonical_url": f"https://arxiv.org/abs/2602.000{i}v1",
                "pillar": "restir-spatiotemporal-resampling",
                "rerank_prob": 0.72,
                "final_score": 0.72 - i * 0.001,
            },
            topic_slug=slug,
        )
    for i in range(2):
        store.enqueue_item(
            {
                "item_id": f"arxiv:2603.000{i}v1",
                "canonical_id": f"arxiv:2603.000{i}v1",
                "kind": "arxiv_latex",
                "modality": "paper",
                "source": "arxiv",
                "title": f"MIS Variance Paper {i}",
                "canonical_url": f"https://arxiv.org/abs/2603.000{i}v1",
                "pillar": "path-tracing-variance-reduction",
                "rerank_prob": 0.74,
                "final_score": 0.74 - i * 0.001,
            },
            topic_slug=slug,
        )

    claimed = store.claim_queued_items(limit=6, topic_slug=slug)
    pillars = [c["pillar"] for c in claimed]
    assert len(claimed) == 6
    assert pillars.count("3d-gaussian-splatting") == 2
    assert pillars.count("restir-spatiotemporal-resampling") == 2
    assert pillars.count("path-tracing-variance-reduction") == 2


def test_readme_clone_detection_keeps_modified_forks_and_drops_verbatim_clones() -> None:
    base_readme = " ".join(
        [
            "3D Gaussian Splatting for Real Time Radiance Field Rendering official repository.",
            "Install conda environment with pytorch cuda toolkit and compile diff gaussian rasterization.",
            "Run train.py on mipnerf360 tanksandtemples and deepblending datasets with colmap cameras.",
            "Interactive SIBR viewer supports real time rendering at 1080p resolution across scenes.",
            "Cite Kerbl et al SIGGRAPH 2023 if you use this codebase in academic research projects.",
        ]
    )
    sh_orig = compute_readme_shingles(base_readme)
    sh_clone = compute_readme_shingles(base_readme + " Minor typo fix.")
    assert len(sh_orig) >= 15
    assert readme_jaccard(sh_orig, sh_clone) >= 0.92
    assert not HarvesterOrchestrator._has_novel_repo_delta("user/gaussian-splatting", "graphdeco-inria/gaussian-splatting")
    assert HarvesterOrchestrator._has_novel_repo_delta(
        "dev/gs-gtx1650: Low-VRAM FP16 quantization and custom tile rasterizer for GTX 1650",
        "graphdeco-inria/gaussian-splatting: Official implementation of 3D Gaussian Splatting",
    )


def test_three_tier_triage_and_adjacent_promotion_isolation(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    paths = HarvesterPaths(tmp_path)
    (tmp_path / "harvester").mkdir(parents=True, exist_ok=True)
    real_models = Path(r"d:\PROJECTS\zyren-research-center\harvester\models.yaml")
    (tmp_path / "harvester" / "models.yaml").write_text(real_models.read_text(encoding="utf-8"), encoding="utf-8")
    models_cfg = load_models_config(paths)
    store = HarvesterStore(paths.db_path)

    class _FakeGateway:
        async def chat_json(self, role: str, sys_prompt: str, user_prompt: str, schema_cls: Any = None) -> Any:
            return TriageBatchResult(
                decisions=[
                    TriageItemVerdict(item_id="gh:dev/gtx1650-nr", keep=True, tier="CORE", summary="Original GTX 1650 neural renderer."),
                    TriageItemVerdict(item_id="doi:10.1/endo-gs", keep=True, tier="ADJACENT", summary="Surgical endoscopy 3DGS downstream app."),
                    TriageItemVerdict(item_id="doi:10.1/sar-radar", keep=False, tier="REJECT", summary="Non-optical SAR radar imaging."),
                ]
            )

    orch = HarvesterOrchestrator(paths, models_cfg, _make_topic(), store, _FakeGateway())  # type: ignore[arg-type]
    winners = [
        {"item_id": "gh:dev/gtx1650-nr", "canonical_id": "gh:dev/gtx1650-nr", "kind": "github_repo", "source": "github", "modality": "code", "title": "dev/gtx1650-nr", "abstract": "Neural renderer", "_readme_body": "Runs neural shading on GTX 1650."},
        {"item_id": "doi:10.1/endo-gs", "canonical_id": "doi:10.1/endo-gs", "kind": "paper_meta", "source": "openalex", "modality": "paper", "title": "EndoGS", "abstract": "Endoscopy 3DGS"},
        {"item_id": "doi:10.1/sar-radar", "canonical_id": "doi:10.1/sar-radar", "kind": "paper_meta", "source": "openalex", "modality": "paper", "title": "SAR-3DGS", "abstract": "Radar"},
    ]
    kept = asyncio.run(orch._run_toolless_triage(winners, plan_hash="abc123"))
    assert [c["item_id"] for c in kept] == ["gh:dev/gtx1650-nr", "doi:10.1/endo-gs"]
    assert kept[0]["scope_tier"] == "CORE"
    assert kept[1]["scope_tier"] == "ADJACENT"

    # Verify promote_manifest skips ADJACENT by default and promotes CORE cleanly
    slot_dir = tmp_path / "harvest" / "path-tracing-neural-rendering" / "2026-12-18" / "12-00-00Z_01TEST"
    (slot_dir / "web_social").mkdir(parents=True, exist_ok=True)
    (slot_dir / "papers").mkdir(parents=True, exist_ok=True)
    (slot_dir / "web_social" / "core.md").write_text("# Core\n", encoding="utf-8")
    (slot_dir / "papers" / "adj.md").write_text("# Adj\n", encoding="utf-8")
    manifest = {
        "slot_utc": "2026-12-18/12-00-00Z_01TEST",
        "topic_slug": "path-tracing-neural-rendering",
        "items": [
            {"item_id": "gh:dev/gtx1650-nr", "kind": "github_repo", "local_path": "web_social/core.md", "canonical_url": "https://github.com/dev/gtx1650-nr", "scope_tier": "CORE"},
            {"item_id": "doi:10.1/endo-gs", "kind": "paper_meta", "local_path": "papers/adj.md", "canonical_url": "https://doi.org/10.1/endo-gs", "scope_tier": "ADJACENT"},
        ],
    }
    mpath = slot_dir / "MANIFEST.json"
    mpath.write_text(json.dumps(manifest), encoding="utf-8")

    monkeypatch.setattr("zrc_harvester.bridge.promote._run_zrc_cli", lambda root, args: (0, "INGESTED_OK", ""))
    res = promote_manifest(paths, store, mpath, tmp_path)
    assert res["promoted"] == 1
    assert res["skipped"] == 1
    assert res["failed"] == 0
    statuses = {d["item_id"]: d["status"] for d in res["details"]}
    assert statuses["gh:dev/gtx1650-nr"] == "PROMOTED"
    assert statuses["doi:10.1/endo-gs"] == "SKIPPED_ADJACENT"
