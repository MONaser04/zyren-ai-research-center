<div align="center">

# ŽYREN Harvester (`ZRC Harvester v1.0`) — 24/7 Dual-Direction Autonomous Research Engine

**A Portable, Rate-Limit-Safe, Dual-Direction (*Forward Watch + Backward Historical Drill*) Research Harvester with a Durable SQLite WAL Queue & ŽYREN FRAME Mission Control UI**

[![Status](https://img.shields.io/badge/Status-Production%20Live%20%7C%2017%2F17%20Tests-10B981?style=for-the-badge)]()
[![Mode](https://img.shields.io/badge/Engine-Dual--Direction%20%2B%20Durable%20Queue-6366F1?style=for-the-badge)]()
[![Models](https://img.shields.io/badge/NVIDIA%20NIM-Nemotron%203.5%20(High%20Reasoning)-76B900?style=for-the-badge)]()
[![Rate Limit](https://img.shields.io/badge/Safety-30%20RPM%20Cap%20%7C%20Per--Domain%20Pacing-8B5CF6?style=for-the-badge)]()
[![UI](https://img.shields.io/badge/Mission%20Control-%C5%BDYREN%20FRAME%20Web%20UI-0B101E?style=for-the-badge)]()

</div>

---

## Executive Overview

**ZRC Harvester (`v1.0`)** is a standalone, 100% portable Python 3.12 async subsystem living on Git branch **`harvester`** inside an isolated `git worktree` (`d:\PROJECTS\zrc-harvester-wt`). It continuously discovers, scores, deduplicates, clusters, downloads, and automatically promotes high-signal scientific papers, LaTeX sources, PDFs, open-source repositories, conference talks, and technical articles directly into **Zyren Research Center (`ZRC v1.0`)** without consuming your interactive Antigravity / Gemini quota.

### Core Production Capabilities (Verified Live)
- **Dual-Direction Discovery (*Forward Watch + Backward Historical Drill*):**
  - **Forward Head:** Cadence-gated monitoring for brand-new releases (`arXiv` & `OpenAlex` every `6h`, `GitHub` & `YouTube RSS` every `2h`, `Hacker News` every `1h`, `Blogs` every `4h`) — zero source spam.
  - **Backward Drill:** Persistent SQLite `crawl_cursors` excavating newest → oldest back to `2018-01-01` using official pagination mechanisms (`OpenAlex cursor=*` with full `|` OR expressions, `arXiv` adaptive reverse `submittedDate` windows with shared `3.5s` pacer, `GitHub` immutable `created:` date slices bypassing the `1,000`-result cap, and `HN Algolia` `created_at_i<` keyset cursors) with recency-neutral landmark ranking (`65%` relevance + `35%` impact) and a `5`-empty-page Dry-Well guard.
- **Durable SQLite WAL Producer-Consumer Queue (Zero Dropped Items & Crash Recovery):**
  - **Zero truncation & zero silent drops:** `100%` of novel items are scored in automatic `32`-item batches, and `100%` of items passing `relevance_floor` (`#1`, `#11`, `#50`, `#80`...) are immediately persisted to SQLite as **`QUEUED`** with backpressure preventing backward cursors from advancing until the queue drains.
  - **Per-item crash-safe commits:** Each downloaded item is moved atomically to its unique monotonic UTC slot (`YYYY-MM-DD/HH-MM-SSZ_<ulid6>/`) and committed individually (`COMMITTED`). On startup, `reap_stale_running_items` automatically returns any orphaned `RUNNING` job from a power/network cut back to `QUEUED`.
- **Locked NVIDIA Nemotron 3.5 Trio (Empirically Calibrated):**
  - `planner_llm` & tool-less `triage_llm`: **`nvidia/nemotron-3.5-super-vl-120b-a12b`** (`reasoning_effort: "high"`, `enable_thinking: true`, uncapped CoT, `temperature: 1.0`, `top_p: 0.95`, `max_tokens: 16384`, honoring `keep=false` verdicts).
  - `reranker_model`: **`nvidia/nemotron-3.5-rerank-8b`** → automatic failover to **`nvidia/nemotron-3.5-rerank-1b`** (`ai.api.nvidia.com/v1/retrieval/.../reranking`, empirically Platt-calibrated at `logit_center: -3.20`, `logit_scale: 2.0`, `truncate: "END"`).
  - `embedding_model`: **`nvidia/nemotron-3.5-embed-8b`** (`4,096`-dim) → automatic failover to **`nvidia/nemotron-3.5-embed-1b`** → deterministic local CPU fallback on circuit-breaker open, with `(model_id, dim)` vector namespacing and modality-partitioned `work_cluster_id` clustering.
- **Continuous Stream + 24/7 Windows Schedule + Automatic ZRC Promotion (`--auto-promote`):**
  - Runs continuously in **Continuous Stream** mode (no artificial idle sleeps while digging/draining, relying on exact per-domain politeness delays) OR on fixed intervals (`5 / 15 / 60 min`) for `6h / 12h / 24h / Unlimited`, plus hourly background Windows Task Scheduler (`ZRC-Harvester-Hourly`), auto-promoting every committed slot cleanly via `main`'s `zrc` CLI with zero index pollution.
- **ŽYREN FRAME Mission Control Web UI (`http://127.0.0.1:8787`):**
  - Offline, zero-CDN `FastAPI` + single-worker `Uvicorn` + `SSE` Pub/Sub dashboard reading `SQLite WAL` strictly read-only (`?mode=ro` + `PRAGMA query_only=ON`) with per-session `CSRF` protection and Windows process-tree stop (`taskkill /T /F`).
  - Styled faithfully to the official **ŽYREN FRAME** brand identity (`#070B14` Void, `#0B101E` spotlight `.frame-card`s, `#6366F1`/`#8B5CF6` Indigo/Violet, official 2D isometric `Ž` mark) across 4 clean tabs: **`Live Status`**, **`Research Feed`**, **`Topic & Schedule`**, and **`System`**.

---

## Architecture at a Glance

```mermaid
flowchart TB
    U["Topic Brief & Mode<br/>(Dual | Backward Drill | Forward Watch)"] --> O["Agent 0: Dual-Direction Orchestrator<br/>(Weekly Plan Cache + Cadence Gate + Backpressure)"]

    subgraph WORKERS["3 Parallel Specialists (Per-Domain Politeness · 0 NIM RPM)"]
        direction LR
        A1["Agent 1: Academic<br/>arXiv (Reverse Windows · 3.5s Pacer)<br/>OpenAlex (cursor=* · $0.90/d Guard)"]
        A2["Agent 2: Videos & Talks<br/>YouTube RSS (200 OK · 3 Channels)<br/>Capped yt-dlp (Node + certifi) + Regex Links"]
        A3["Agent 3: Code & Web<br/>GitHub (created: Date Slices · 403/429 Guard)<br/>HN Algolia (created_at_i< Cursor) · Blogs"]
    end

    O --> A1 & A2 & A3

    subgraph GW["Cross-Process NIM Gateway (SQLite BEGIN IMMEDIATE: <=30 RPM, <=3 Concurrent, Unlimited/Editable Daily Cap)"]
        NIM["Nemotron 3.5 Locked Lineup (models.yaml)<br/>Super-VL-120B (reasoning_effort: high)<br/>Rerank-8B -> 1B (Calibrated -3.20) | Embed-8B -> 1B"]
    end

    A1 & A2 & A3 --> DEDUP["4-Tier Dedup + seen_candidates Cache<br/>& Direction-Aware Ranking (Recency-Neutral Backfill)"]
    DEDUP <--> GW
    DEDUP -->|"100% Relevant -> Durable SQLite Queue"| Q["Durable SQLite WAL Queue (QUEUED -> RUNNING -> COMMITTED)<br/>Zero Dropped #11+ Items · Per-Item Atomic Commit · Crash Reaper"]
    Q -->|"Typed --auto-promote via main zrc CLI"| ZRC["Zyren Research Center (ZRC v1.0)<br/>SQLite FTS5 Index · Zero Manifest Pollution"]
    Q -.->|"Read-Only WAL + SSE (127.0.0.1:8787)"| UI["ŽYREN HARVESTER Mission Control UI<br/>Live Status | Research Feed | Topic & Schedule | System"]
```

---

## Quick Start & Daily Operations

```powershell
# All commands run inside the isolated harvester worktree (d:\PROJECTS\zrc-harvester-wt\harvester)

# 1. Check system health, API key presence (never prints secrets), JS runtime & disk
uv run --directory d:\PROJECTS\zrc-harvester-wt\harvester zrc-harvest doctor

# 2. Launch the ŽYREN FRAME Mission Control Web UI (or double-click Desktop shortcut)
uv run --directory d:\PROJECTS\zrc-harvester-wt\harvester zrc-harvest ui --zrc-root d:\PROJECTS\zyren-research-center

# 3. Run one Dual-Direction cycle manually with automatic promotion into ZRC v1.0
uv run --directory d:\PROJECTS\zrc-harvester-wt\harvester zrc-harvest run --once --mode dual --auto-promote --zrc-root d:\PROJECTS\zyren-research-center

# 4. Inspect or reset historical backward drill cursors
uv run --directory d:\PROJECTS\zrc-harvester-wt\harvester zrc-harvest cursors --topic path-tracing-neural-rendering

# 5. Run the automated test suite (17/17 passing)
uv run --directory d:\PROJECTS\zrc-harvester-wt\harvester pytest -v
```

### Environment Keys (`.env` — Strictly Gitignored)
- **Required:** `NVIDIA_API_KEY` (free at `build.nvidia.com` — `40 RPM` tier)
- **Strongly Recommended (Free):** `OPENALEX_API_KEY` (`$1.00/day` free allowance at `openalex.org/settings/api`, no credit card) and `GITHUB_TOKEN` (fine-grained read-only public repos PAT — `30` search req/min & `5,000` core req/hr)
- **Optional (Free):** `YOUTUBE_API_KEY` (fallback only if YouTube RSS has outages) and `S2_API_KEY` (Semantic Scholar)

---

## Documentation Map

| Document | Scope & Purpose |
| :--- | :--- |
| [01 — Platform Comparison & December 2026 SOTA Audit](01-platform-and-sota-audit.md) | Verified NVIDIA NIM `40 RPM` limits, `OpenCode v2.x` vs. `n8n` vs. `Python Async` analysis, and API/legal realities for all academic, video, web, and social sources. |
| [02 — Red-Team Audit & Hardening Record](02-red-team-audit.md) | Transparent record of all production-killing failure modes caught across internal and external adversarial reviews and their root-cause fixes. |
| [03 — Final Architecture Specification (`ZRC Harvester v1.0`)](03-final-architecture.md) | Complete engineering blueprint covering the 4-agent topology, SQLite NIM gateway, 4-tier modality-partitioned dedup, normalized hybrid ranking, typed promotion bridge, and Mission Control UI. |
| [04 — Master Execution Plan (`Phases H1 → H5`)](04-execution-plan.md) | Implementation roadmap, repository layout, `models.yaml` / `topic.yaml` / `MANIFEST.json` contracts, Mission Control UI, and verification exit gates. |
| [Verified References (December 2026)](references.md) | Categorized primary sources covering NVIDIA NIM, OpenAlex, arXiv, GitHub, YouTube/yt-dlp, SQLite WAL queues, and legal boundaries. |
