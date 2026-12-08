<div align="center">

# ŽYREN Harvester (`ZRC Harvester v1.2`) — 24/7 Dual-Direction Multi-Modal Research Engine

**A Portable, 100% Free Multi-Source, Rate-Limit-Safe, Dual-Direction (*Forward Watch + Backward Historical Drill*) Research Harvester with a Modality-Stratified SQLite WAL Queue & ŽYREN FRAME Mission Control UI**

[![Status](https://img.shields.io/badge/Status-v1.2.1%20Live%20%7C%2038%2F38%20Tests-10B981?style=for-the-badge)]()
[![Sources](https://img.shields.io/badge/Free%20Sources-12%2B%20Multi--Modal%20APIs-6366F1?style=for-the-badge)]()
[![Models](https://img.shields.io/badge/NVIDIA%20NIM-Nemotron%203.5%20(High%20Reasoning)-76B900?style=for-the-badge)]()
[![Rate Limit](https://img.shields.io/badge/Safety-30%20RPM%20%7C%20DomainPacer%20%7C%20YT%20Breaker-8B5CF6?style=for-the-badge)]()
[![UI](https://img.shields.io/badge/Mission%20Control-%C5%BDYREN%20FRAME%20Web%20UI-0B101E?style=for-the-badge)]()

</div>

---

## Executive Overview

**ŽYREN Harvester (`v1.2.1`)** is a standalone, 100% portable Python 3.12 async subsystem living on Git branch **`harvester`** inside an isolated `git worktree` (`d:\PROJECTS\zrc-harvester-wt`). It continuously discovers, scores, deduplicates, clusters, downloads, and automatically promotes high-signal scientific papers, LaTeX sources, PDFs, open-source repositories, conference talks, and technical articles directly into **Zyren Research Center (`ZRC v1.0`)** without consuming your interactive Antigravity / Gemini quota.

### Core Production Capabilities (Verified Live)
- **100% Free Universal Multi-Modal Source Coverage (`12+` APIs, Zero Paid Tiers, Zero Channel Hardcoding, Concurrent `asyncio.gather`):**
  - **Academic Papers (`5` sources):** `arXiv` (reverse `submittedDate` windows, `3.5s` pacer, full LaTeX `.tar.gz`, version-safe `v1` dedup), `OpenAlex` (`cursor=*`, `$0.90/day` budget guard), `Hugging Face Papers` (community upvotes solving `0`-citation cold-start + auto-spawned official GitHub repos), `OpenReview API v2` (ICLR/NeurIPS/ICML/TMLR + floor-date guard), and `Crossref REST Polite Pool` (ACM SIGGRAPH/IEEE/Eurographics/Nature DOIs with `cursor=*` and zero-key fallback).
  - **Videos & Conference Talks (`5` layers — Universal for ANY Topic):** Topic-driven `YouTube Search` (`yt-dlp --flat-playlist` newest-first Forward Watch + universal **3-Pass Backward Drill** [`ytsearch50`, `lecture OR talk`, `conference OR tutorial`], consumer gaming/FPS/mod noise filter, `180s–10800s` filter, split caption vs. search anti-ban circuit breakers), **Cross-Modal Video Promotion** (automatically routes YouTube URLs found on HN/Lobste.rs/Blogs to `video_transcript` AND resolves YouTube demo links embedded inside paper abstracts & GitHub READMEs via free `YouTube oEmbed`), `media.ccc.de` public JSON API, federated `PeerTube` (`SepiaSearch`), and optional seed `YouTube RSS` + Data API v3 fallback.
  - **Code, Models & Interactive Demos (`2` sources):** `GitHub` (immutable `created:` date slices, `2.5s` auth / `6.5s` unauth pacer, official `/repos/{owner}/{repo}/readme` API with `main`/`master` fallback) + `Hugging Face Hub` Models & Spaces (`sort=likes`, `likes >= 3`, anti-quant-spam filter, full `README.md` materialization).
  - **Communities & Open Web (`4` sources):** `Hacker News Algolia` (`created_at_i<` infinite epoch drill + strict acronym & `typoTolerance=false` guards), `Stack Exchange API v2.3` (full question body `filter=withbody` + top 2 answers on domain-allowlisted Q&A sites like `computergraphics`/`scicomp`/`ai`/`cs`, honors JSON `backoff` & quota guard), `Lobste.rs` tag JSON feeds, `Blogs RSS` (`60`-entry RFC 2822 parsing), plus optional free-no-CC `Tavily` web search (`1,000` credits/month if `TAVILY_API_KEY` is added).
- **Dual-Direction Discovery, Fair Scheduling & Modality-Stratified Durable SQLite WAL Queue:**
  - **Fair Least-Recently-Polled Modality Round-Robin & User-Configurable `Dig Back To Year` (`1970–2026`):** Dynamically orders modalities by their oldest-polled active cursor so `Hacker News` and `Stack Exchange` are never starved by papers/code, while letting researchers adjust historical backfill depth on the fly with smart cursor resume.
  - **Zero truncation, zero silent drops & promotion watermark safety:** `100%` of novel items are scored via **Per-Pillar Max-Score Reranking** (`HTTP 422` bisection + `>= 0.72` smart-skip), filtered by **Fail-Closed `triage_llm`** (omitted/errored items re-queued safely), persisted to topic-scoped SQLite **`QUEUED`** with modality-stratified claiming, and promoted without ever advancing `last_promoted_slot` past a failed slot.
  - **Hardened Tier-1 Deduplication & Source-Aware Rejections:** Normalizes arXiv DOIs (`10.48550/arXiv.*`) and `v1` suffixes cleanly without prefix wipeouts, ensures stub sources (`HN`/`Lobste.rs`/`RSS`) never poison rich primary sources (`GitHub`/`YouTube`/`arXiv`), and runs intra-batch Tier-4 semantic dedup.
- **Locked NVIDIA Nemotron 3.5 Trio (Empirically Calibrated):**
  - `planner_llm` & tool-less `triage_llm`: **`nvidia/nemotron-3.5-super-vl-120b-a12b`** (`reasoning_effort: "high"`, `enable_thinking: true`, uncapped CoT, `temperature: 1.0`, `top_p: 0.95`, `max_tokens: 16384`, honoring `keep=false` verdicts).
  - `reranker_model`: **`nvidia/nemotron-3.5-rerank-8b`** → automatic failover to **`nvidia/nemotron-3.5-rerank-1b`** (`ai.api.nvidia.com/v1/retrieval/.../reranking`, empirically Platt-calibrated at `logit_center: -3.20`, `logit_scale: 2.0`, `truncate: "END"`).
  - `embedding_model`: **`nvidia/nemotron-3.5-embed-8b`** (`4,096`-dim) → automatic failover to **`nvidia/nemotron-3.5-embed-1b`** → deterministic local CPU fallback on circuit-breaker open, with `(model_id, dim)` vector namespacing and modality-partitioned `work_cluster_id` clustering.
- **Continuous Stream + 24/7 Windows Schedule + Automatic ZRC Promotion (`--auto-promote`):**
  - Runs continuously in **Continuous Stream** mode (no artificial idle sleeps while digging/draining, relying on exact per-domain politeness delays) OR on fixed intervals (`5 / 15 / 60 min`) for `6h / 12h / 24h / Unlimited`, plus hourly background Windows Task Scheduler (`ZRC-Harvester-Hourly`), auto-promoting every committed slot cleanly via `main`'s `zrc` CLI with zero index pollution.
- **ŽYREN FRAME Mission Control Web UI (`http://127.0.0.1:8787`):**
  - Offline, zero-CDN `FastAPI` + single-worker `Uvicorn` + `SSE` Pub/Sub dashboard reading `SQLite WAL` strictly read-only (`?mode=ro` + `PRAGMA query_only=ON`) with per-session `CSRF` protection, one-click portable Windows launch (`start-harvester.bat`), and Windows process-tree stop (`taskkill /T /F`).
  - Styled faithfully to the official **ŽYREN FRAME** brand identity (`#070B14` Void, `#0B101E` spotlight `.frame-card`s, `#6366F1`/`#8B5CF6` Indigo/Violet, official 2D isometric `Ž` mark) across 4 clean tabs: **`Live Status`** (live moving per-query drill dates & progress bars, interactive `Dig Back To Year`, strict separation of chronological vs. relevance sources), **`Research Feed`** (uncapped full library with `total_feed_items`, live category counts, **`⏳ Pending Sync`** view, 7 sort modes, and `10–90`/page pagination), **`Topic & Schedule`**, and **`System`**.

---

## Architecture at a Glance

```mermaid
flowchart TB
    U["Topic Brief & Mode<br/>(Dual | Backward Drill | Forward Watch)"] --> O["Agent 0: Dual-Direction Orchestrator<br/>(Weekly Plan Cache + Cadence Gate + Backpressure)"]

    subgraph WORKERS["3 Concurrent Specialists (DomainPacerRegistry · 12+ Free Sources · 0 NIM RPM)"]
        direction LR
        A1["Agent 1: Academic Papers<br/>arXiv · OpenAlex · HF Papers<br/>OpenReview v2 · Crossref Polite"]
        A2["Agent 2: Videos & Talks<br/>YouTube Search (Flat + Breaker)<br/>Cross-Modal oEmbed · media.ccc · PeerTube"]
        A3["Agent 3: Code & Communities<br/>GitHub · HF Hub (Models/Spaces)<br/>HN · StackExchange · Lobste.rs · Blogs"]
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

# 5. Run the automated test suite (38/38 passing)
uv run --directory d:\PROJECTS\zrc-harvester-wt\harvester pytest -v
```

### Environment Keys (`.env` — Strictly Gitignored, 100% Free Only)
- **Required:** `NVIDIA_API_KEY` (free at `build.nvidia.com` — `40 RPM` tier)
- **Strongly Recommended (Free, No Card):** `OPENALEX_API_KEY` (`$1.00/day` free allowance at `openalex.org/settings/api`) and `GITHUB_TOKEN` (fine-grained read-only public repos PAT — `30` search req/min & `5,000` core req/hr)
- **Optional Free Upgrades (Zero Credit Card, Silent When Unset):**
  - `TAVILY_API_KEY` (`1,000` free open-web searches/month at `app.tavily.com`, no credit card)
  - `HF_TOKEN` (free Hugging Face read token lifting anonymous rate limits on HF Papers & Hub)
  - `STACKEXCHANGE_KEY` (free app key lifting Stack Exchange quota from `300/day` to `10,000/day`)
  - `YOUTUBE_API_KEY` (free Google Cloud YouTube Data API v3 `10,000 units/day` fallback)

---

## Documentation Map

| Document | Scope & Purpose |
| :--- | :--- |
| [01 — Platform Comparison & December 2026 SOTA Audit](01-platform-and-sota-audit.md) | Verified NVIDIA NIM `40 RPM` limits, `OpenCode v2.x` vs. `n8n` vs. `Python Async` analysis, and API/legal realities for all academic, video, web, and social sources. |
| [02 — Red-Team Audit & Hardening Record](02-red-team-audit.md) | Transparent record of all production-killing failure modes caught across internal and external adversarial reviews and their root-cause fixes. |
| [03 — Final Architecture Specification (`ZRC Harvester v1.0`)](03-final-architecture.md) | Complete engineering blueprint covering the 4-agent topology, SQLite NIM gateway, 4-tier modality-partitioned dedup, normalized hybrid ranking, typed promotion bridge, and Mission Control UI. |
| [04 — Master Execution Plan (`Phases H1 → H5`)](04-execution-plan.md) | Implementation roadmap, repository layout, `models.yaml` / `topic.yaml` / `MANIFEST.json` contracts, Mission Control UI, and verification exit gates. |
| [Verified References (December 2026)](references.md) | Categorized primary sources covering NVIDIA NIM, OpenAlex, arXiv, GitHub, YouTube/yt-dlp, SQLite WAL queues, and legal boundaries. |
