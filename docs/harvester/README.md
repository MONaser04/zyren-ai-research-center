<div align="center">

# ŽYREN Harvester (`ZRC Harvester v1.3`) — 24/7 Multi-Topic Isolated Dual-Direction Research Engine

**A Portable, 100% Free Multi-Source, Fully Multi-Topic Isolated, Rate-Limit-Safe, Dual-Direction (*Forward Watch + Backward Historical Drill*) Research Harvester with a Modality-Stratified SQLite WAL Queue & ŽYREN FRAME Mission Control UI**

[![Status](https://img.shields.io/badge/Status-v1.3.0%20Live%20%7C%2052%2F52%20Tests-10B981?style=for-the-badge)]()
[![Isolation](https://img.shields.io/badge/Isolation-Schema%20v2%20%7C%20ZRC%20v1.1%20--project-6366F1?style=for-the-badge)]()
[![Sources](https://img.shields.io/badge/Free%20Sources-12%2B%20Multi--Modal%20APIs-0EA5E9?style=for-the-badge)]()
[![Models](https://img.shields.io/badge/NVIDIA%20NIM-Nemotron%203.5%20(High%20Reasoning)-76B900?style=for-the-badge)]()
[![UI](https://img.shields.io/badge/Mission%20Control-%C5%BDYREN%20FRAME%20Web%20UI-0B101E?style=for-the-badge)]()

</div>

---

## Executive Overview

**ŽYREN Harvester (`v1.3.0`)** is a standalone, 100% portable Python 3.12 async subsystem integrated as a **`uv` Workspace member** (`harvester/`) inside the unified **ŽYREN AI Research Center** repository (`main`), while preserving strict runtime process isolation (independent background subprocess & dedicated `.harvester/harvester_state.db`). It continuously discovers, scores, deduplicates, clusters, downloads, and automatically promotes high-signal scientific papers, LaTeX sources, PDFs, open-source repositories, conference talks, and technical articles directly into each topic's physically isolated **ŽYREN AI Research Center (`ZRC v1.1`)** project (`--project <topic_slug>`) without consuming your interactive AI quota.

### Core Production Capabilities (Verified Live)
- **Full End-to-End Multi-Topic & Multi-Project Isolation (`v1.3.0` + `ZRC v1.1`):**
  - **SQLite Schema v2 Compound Keys:** `items` (`PRIMARY KEY (topic_slug, item_id)`) and `vectors` (`PRIMARY KEY (topic_slug, item_id, model_id, dim)`) with automatic zero-loss in-place migration (verified live across `3,421` items & `2,218` vectors with `0` lost rows) — allowing interdisciplinary bridge papers to exist independently in multiple research projects without cross-topic collisions.
  - **Topic-Scoped Dedup, Slots & Independent Watermarks:** `DedupEngine` checks Tier 0–4 strictly against the active topic and its target `.zrc/projects/<topic_slug>/zrc_index.db`, writes slots to `harvest/<topic_slug>/<YYYY-MM-DD>/<slot>/`, and tracks independent `last_promoted_slot:<topic_slug>` watermarks so advancing Topic A never skips Topic B.
  - **Auto-Provisioning `ZRC v1.1` Promotion Bridge:** Creating/saving or switching a topic automatically provisions `.zrc/projects/<slug>/zrc_index.db` + `vault/projects/<slug>/` (`zrc project create <slug> --exist-ok`), routes every promoted item with `--project <topic_slug>`, and skips already-`PROMOTED` rows in O(1).
  - **Topic-Scoped Mission Control UI:** Compact **Navbar Project Switcher** (`POST /api/topics/switch`, cleanly pausing any active cycle before switching), topic-isolated Live Status / Research Feed / Pending Sync counts by default, plus an opt-in **`Scope: All Topics`** toggle in the Research Feed.
- **100% Free Universal Multi-Modal Source Coverage (`12+` APIs, Zero Paid Tiers, Zero Channel Hardcoding, Concurrent `asyncio.gather`):**
  - **Academic Papers (`5` sources):** `arXiv` (reverse `submittedDate` windows, `3.5s` pacer, full LaTeX `.tar.gz`, version-safe `v1` dedup), `OpenAlex` (`cursor=*`, `$0.90/day` budget guard), `Hugging Face Papers` (community upvotes solving `0`-citation cold-start + auto-spawned official GitHub repos), `OpenReview API v2` (ICLR/NeurIPS/ICML/TMLR + floor-date guard), and `Crossref REST Polite Pool` (ACM SIGGRAPH/IEEE/Eurographics/Nature DOIs with `cursor=*` and zero-key fallback).
  - **Videos & Conference Talks (`5` layers — Universal for ANY Topic):** Topic-driven `YouTube Search` (`yt-dlp --flat-playlist` newest-first Forward Watch + universal **3-Pass Backward Drill** [`ytsearch50`, `lecture OR talk`, `conference OR tutorial`], consumer gaming/FPS/mod noise filter, `180s–10800s` filter, split caption vs. search anti-ban circuit breakers), **Cross-Modal Video Promotion** (automatically routes YouTube URLs found on HN/Lobste.rs/Blogs to `video_transcript` AND resolves YouTube demo links embedded inside paper abstracts & GitHub READMEs via free `YouTube oEmbed`), `media.ccc.de` public JSON API, federated `PeerTube` (`SepiaSearch`), and optional seed `YouTube RSS` + Data API v3 fallback.
  - **Code, Models & Interactive Demos (`2` sources):** `GitHub` (immutable `created:` date slices, `2.5s` auth / `6.5s` unauth pacer, official `/repos/{owner}/{repo}/readme` API with `main`/`master` fallback) + `Hugging Face Hub` Models & Spaces (`sort=likes`, `likes >= 3`, anti-quant-spam filter, full `README.md` materialization).
  - **Communities & Open Web (`4` sources):** `Hacker News Algolia` (`created_at_i<` infinite epoch drill + strict acronym & `typoTolerance=false` guards), `Stack Exchange API v2.3` (full question body `filter=withbody` + top 2 answers on domain-allowlisted Q&A sites like `computergraphics`/`scicomp`/`ai`/`cs`, honors JSON `backoff` & quota guard), `Lobste.rs` tag JSON feeds, `Blogs RSS` (`60`-entry RFC 2822 parsing), plus optional free-no-CC `Tavily` web search (`1,000` credits/month if `TAVILY_API_KEY` is added).
- **Dual-Direction Discovery, Fair Scheduling & Modality-Stratified Durable SQLite WAL Queue:**
  - **Fair Least-Recently-Polled Modality Round-Robin & User-Configurable `Dig Back To Year` (`1970–2026`):** Dynamically orders modalities by their oldest-polled active cursor so `Hacker News` and `Stack Exchange` are never starved by papers/code, while letting researchers adjust historical backfill depth on the fly with smart cursor resume.
  - **Zero truncation, zero silent drops, Per-Pillar Deficit Round-Robin & 3-Tier Triage:** `100%` of novel items are scored via **Per-Pillar Max-Score Reranking** (`HTTP 422` bisection + `>= 0.72` smart-skip), filtered by **Fail-Closed 3-Tier `triage_llm` (`CORE` | `ADJACENT` | `REJECT`)** with topic `scope_exclusions` and pre-triage GitHub README inspection (zero star-count bias + `>= 0.92` verbatim clone dedup), claimed via **Per-Pillar Deficit Round-Robin** (preventing high-volume pillars from starving rare ones), and promoted into `ZRC` Core Vault cleanly (isolating `ADJACENT` items non-destructively).
  - **Hardened Multi-Source Integrity & Deduplication:** Enforces OpenReview v2 submission-only filtering (`replyto is None` & `id == forum`), truthful `cross_modal_video` reranking (never forging relevance or injecting parent abstracts), OpenAlex `ids.arxiv` unification + cross-source exact normalized-title paper dedup (`DROP_TIER3_TITLE`), and source-aware `seen_candidates` rejections.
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
    Q -->|"Typed --auto-promote (--project <topic_slug>)"| ZRC["ŽYREN AI Research Center (ZRC v1.1)<br/>Isolated DB-per-Project + Shared CAS Blobs · Zero Pollution"]
    Q -.->|"Topic-Scoped Read-Only WAL + SSE (127.0.0.1:8787)"| UI["ŽYREN HARVESTER Mission Control UI<br/>Navbar Project Switcher | Live Status | Research Feed | Topic & Schedule | System"]
```

---

## Quick Start & Daily Operations

```powershell
# All commands run directly inside the unified repository root (d:\PROJECTS\zyren-research-center)

# 1. Check system health, API key presence (never prints secrets), JS runtime & disk
uv run --package zrc-harvester zrc-harvest doctor

# 2. Launch the ŽYREN FRAME Mission Control Web UI (or double-click start-harvester.bat / Desktop shortcut)
uv run --package zrc-harvester zrc-harvest ui

# 3. Run one Dual-Direction cycle manually with automatic promotion into an isolated ZRC v1.1 project
uv run --package zrc-harvester zrc-harvest run --once --mode dual --topic path-tracing-neural-rendering --auto-promote

# 4. Promote pending batches for a specific isolated topic
uv run --package zrc-harvester zrc-harvest promote --since-watermark --topic agentic-ai-systems

# 5. Inspect or reset historical backward drill cursors
uv run --package zrc-harvester zrc-harvest cursors --topic path-tracing-neural-rendering

# 6. Run the full unified automated test suite (92/92 passing: 40 ZRC + 52 Harvester)
uv run pytest -q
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
| [05 — Multi-Project & Multi-Topic Isolation Plan (`v1.3`)](05-multi-project-isolation-plan.md) | End-to-end isolation architecture covering SQLite Schema v2 compound PKs, topic-scoped dedup & harvest slots, per-topic watermarks, `ZRC v1.1` `--project` routing, and Mission Control Project Switcher. |
| [Verified References (December 2026)](references.md) | Categorized primary sources covering NVIDIA NIM, OpenAlex, arXiv, GitHub, YouTube/yt-dlp, SQLite WAL queues, and legal boundaries. |
