"""Exit Gate H1 tests: SSRF, archive bombs, Windows filenames, NIM leases, failover, bisection, circuit breaker."""

from __future__ import annotations

import asyncio
import json
import zipfile
from pathlib import Path

import httpx
import pytest
import respx

from zrc_harvester.config import HarvesterPaths, load_models_config
from zrc_harvester.gateway.nim_gateway import CircuitOpenError, NIMGateway, extract_json_payload
from zrc_harvester.gateway.security import (
    SecurityError,
    safe_artifact_filename,
    validate_outbound_url,
    verify_archive_safety,
)
from zrc_harvester.state.store import HarvesterStore


def test_ssrf_blocks_private_and_local_urls() -> None:
    for bad in (
        "http://127.0.0.1:8787/api",
        "http://localhost/admin",
        "http://10.0.0.5/secret",
        "http://169.254.169.254/latest/meta-data",
        "file:///C:/Windows/win.ini",
        "ftp://example.com/a.pdf",
    ):
        with pytest.raises(SecurityError):
            validate_outbound_url(bad, resolve_dns=False)
    assert validate_outbound_url("https://arxiv.org/abs/2512.08296", resolve_dns=False).startswith("https://")


def test_windows_safe_filename_and_archive_traversal_guard(tmp_path: Path) -> None:
    fn = safe_artifact_filename("pdf", "arxiv:2512.08296v1", "CON", "pdf")
    assert len(fn) < 80
    assert not fn.upper().startswith("CON.")

    long_fn = safe_artifact_filename("paper", "seed-123", "A" * 200 + " — Path Tracing & Neural Rendering!", "tar.gz")
    assert len(long_fn) < 80
    assert long_fn.endswith(".tar.gz")

    bad_zip = tmp_path / "evil.zip"
    with zipfile.ZipFile(bad_zip, "w") as zf:
        zf.writestr("../escape.txt", "boom")
    with pytest.raises(SecurityError):
        verify_archive_safety(bad_zip)


def test_extract_json_strips_nemotron_thinking_trace() -> None:
    raw = '<think>\nLet me analyze path tracing MIS carefully...\n</think>\n```json\n{"decisions": [{"item_id": "a", "keep": true}]}\n```'
    parsed = extract_json_payload(raw)
    assert parsed["decisions"][0]["item_id"] == "a"


@pytest.mark.asyncio
async def test_nim_gateway_concurrent_lease_and_failover_and_bisect(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("NVIDIA_API_KEY", "test-key-not-real")
    paths = HarvesterPaths(Path(__file__).resolve().parents[2])
    models_cfg = load_models_config(paths)
    models_cfg.provider.max_concurrent = 3
    models_cfg.provider.max_rpm = 30
    store = HarvesterStore(tmp_path / "state.db")

    in_flight = 0
    max_observed = 0
    rerank_calls: list[str] = []

    with respx.mock(assert_all_called=False) as mock:
        async def _rerank_8b_handler(request: httpx.Request) -> httpx.Response:
            rerank_calls.append("8b")
            return httpx.Response(404, json={"detail": "model temporarily unavailable"})

        async def _rerank_1b_handler(request: httpx.Request) -> httpx.Response:
            nonlocal in_flight, max_observed
            body = json.loads(request.content)
            rerank_calls.append(f"1b:{len(body['passages'])}")
            # Trigger auto-bisect if batch > 2
            if len(body["passages"]) > 2:
                return httpx.Response(413, json={"detail": "batch too large"})
            in_flight += 1
            max_observed = max(max_observed, in_flight)
            await asyncio.sleep(0.05)
            in_flight -= 1
            rankings = [{"index": i, "logit": 1.5} for i in range(len(body["passages"]))]
            return httpx.Response(200, json={"rankings": rankings})

        mock.post(models_cfg.roles.reranker_model.full_url).mock(side_effect=_rerank_8b_handler)
        mock.post(models_cfg.roles.reranker_model.fallback_url).mock(side_effect=_rerank_1b_handler)

        async with httpx.AsyncClient() as client:
            gw = NIMGateway(models_cfg, store, http_client=client)
            # 1) Failover 8b -> 1b AND auto-bisect 4 passages -> 2 + 2
            probs, model_used = await gw.rerank("ReSTIR path tracing", ["p1", "p2", "p3", "p4"])
            assert len(probs) == 4
            assert all(p > 0.8 for p in probs)
            assert model_used == models_cfg.roles.reranker_model.fallback_model

            # 2) 6 simultaneous callers must NEVER exceed 3 concurrent leases!
            results = await asyncio.gather(
                *[gw.rerank("ReSTIR", ["doc A", "doc B"]) for _ in range(6)]
            )
            assert len(results) == 6
            assert max_observed <= 3


@pytest.mark.asyncio
async def test_nim_gateway_402_trips_circuit_breaker_immediately(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("NVIDIA_API_KEY", "test-key-not-real")
    paths = HarvesterPaths(Path(__file__).resolve().parents[2])
    models_cfg = load_models_config(paths)
    store = HarvesterStore(tmp_path / "state.db")

    with respx.mock(assert_all_called=False) as mock:
        mock.post(models_cfg.roles.reranker_model.full_url).mock(
            return_value=httpx.Response(402, json={"detail": "credits exhausted"})
        )
        async with httpx.AsyncClient() as client:
            gw = NIMGateway(models_cfg, store, http_client=client)
            with pytest.raises(CircuitOpenError):
                await gw.rerank("ReSTIR", ["doc A"])
            telem = store.get_nim_telemetry()
            assert telem["circuit_open"] is True
            # Embedding should gracefully fall back to deterministic local CPU embedding when circuit open
            vecs, used = await gw.embed(["ReSTIR path tracing"])
            assert vecs.shape[0] == 1
            assert used.startswith("local:")
