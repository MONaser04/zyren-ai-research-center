<div align="center">

# ŽYREN Harvester (`ZRC Harvester v1.3`)

**A Portable, 100% Free Multi-Source, Fully Multi-Topic Isolated, Dual-Direction Autonomous Scientific Research Harvester & Local Mission Control Web UI**

[![Release](https://img.shields.io/badge/Release-v1.3.0-6366F1?style=for-the-badge)]()
[![Isolation](https://img.shields.io/badge/Isolation-Schema%20v2%20%7C%20ZRC%20v1.1%20--project-8B5CF6?style=for-the-badge)]()
[![Python](https://img.shields.io/badge/Python-3.12%20%7C%203.13-3776AB?style=for-the-badge)]()
[![Free Sources](https://img.shields.io/badge/Free%20APIs-12%2B%20Multi--Modal%20Sources-10B981?style=for-the-badge)]()
[![Models](https://img.shields.io/badge/Intelligence-Model--Agnostic%20Rerank%20%2B%20Triage-76B900?style=for-the-badge)]()
[![Tests](https://img.shields.io/badge/Tests-52%2F52%20Passing-10B981?style=for-the-badge)]()
[![License](https://img.shields.io/badge/License-MIT-0B101E?style=for-the-badge)]()

</div>

---

## Overview

**ŽYREN Harvester (`zrc-harvester`)** is a standalone, cross-platform Python async research engine designed to run **24/7** on any developer workstation with **zero paid APIs and zero local GPU requirements**. It continuously discovers, deduplicates, scores, clusters, downloads, and syncs high-signal scientific papers, LaTeX source bundles, open-source repositories, Hugging Face models/Spaces, conference talks, timestamped video transcripts, and engineering discussions directly into physically isolated **ŽYREN AI Research Center (`ZRC v1.1`)** projects (`--project <topic_slug>`) — or operates cleanly as an independent multi-topic research archive.

Unlike fragile single-page scrapers or paywalled aggregators, **ŽYREN Harvester v1.3** is engineered around six core principles:

- **Full Multi-Topic & Multi-Project Isolation (`Schema v2` + `ZRC v1.1`):** Compound SQLite primary keys `(topic_slug, item_id)` & `(topic_slug, item_id, model_id, dim)` with automatic zero-loss v1 → v2 migration, topic-scoped `DedupEngine` & `harvest/<topic_slug>/<YYYY-MM-DD>/<slot>/` folders, independent per-topic promotion watermarks (`last_promoted_slot:<topic_slug>`), and automatic `ZRC v1.1` project provisioning (`zrc project create <slug> --exist-ok`) + `--project <topic_slug>` routing — zero cross-topic contamination even when two research fields share interdisciplinary papers.

- **100% Free Multi-Modal Discovery (`12+` Active Sources):** Covers Academic Papers, Technical Videos/Talks (universal **3-Pass YouTube Search** + gaming/mod noise filter + Cross-Modal `oEmbed`), Open-Source Code/Models (GitHub official `/readme` API + HF Hub), and Engineering Communities (full-body+answers Stack Exchange v2.3, strict-acronym HN, Lobste.rs, Blogs RSS) concurrently with zero paid tiers or channel hardcoding.
- **Dual-Direction Discovery (*Forward Watch + User-Configurable Backward Historical Drill*):** Simultaneously monitors brand-new publications as they drop (*Forward*) while methodically excavating archives backwards to your chosen **`Dig Back To Year`** (`1970–2026`, default `2018-01-01`) using persistent SQLite `crawl_cursors` and **Fair Least-Recently-Polled Modality Round-Robin** scheduling (so papers and code never starve web/Q&A sources).
- **Relevance-First Hybrid Intelligence & 3-Tier Non-Destructive Triage (`models.yaml`):** Uses **Per-Pillar Max-Score Cross-Encoder Reranking** (`<= 8` topic pillars, `HTTP 422` bisection, `>= 0.72` smart-skip), **Fail-Closed 3-Tier Triage (`CORE` | `ADJACENT` | `REJECT`)** with topic-level `scope_exclusions` (isolating downstream adjacent-domain applications from Core Vault promotion without deleting them), **content-first zero-star-bias GitHub README pre-triage & verbatim clone dedup (`Jaccard >= 0.92`)**, source-aware `seen_candidates`, and recency-neutral historical scoring (`65%` relevance + `35%` impact).
- **Per-Pillar Deficit Round-Robin & Modality-Stratified Durable SQLite WAL Queue (Zero Dropped Items):** Persists `100%` of relevant discoveries in `SQLite WAL` with per-pillar backfill throttling and **Per-Pillar Deficit Round-Robin** claiming (preventing high-volume pillars from starving rare high-value pillars), cross-source exact normalized-title paper deduplication (`DROP_TIER3_TITLE` + OpenAlex `ids.arxiv` unification), per-item atomic crash recovery, and promotion watermark safety.
- **Local ŽYREN FRAME Mission Control UI (`127.0.0.1:8787`):** Offline, zero-CDN `FastAPI` + `SSE` dashboard with a **Navbar Project Switcher** (`POST /api/topics/switch`, cleanly pausing any active cycle before switching), **Tier Filter (`Core Research` / `Adjacent / Shallow` / `All Collected`)**, topic-isolated Live Status / Research Feed / Pending Sync counts by default plus an opt-in **`Scope: All Topics`** view, real-time moving per-query drill dates & progress bars, interactive **`Dig Back To Year`** control, uncapped full-library Research Feed (`total_feed_items` + `10–90`/page pagination), 7-mode sorting, topic editing, and CSRF-protected controls.

---

## Architecture at a Glance

```mermaid
flowchart TB
    U["Topic Brief & Direction Mode<br/>(Dual | Backward Drill | Forward Watch)"] --> O["Agent 0: Concurrent Orchestrator<br/>(Weekly QueryPlan + Cadence Gate + Backpressure)"]

    subgraph WORKERS["3 Concurrent Specialists · DomainPacerRegistry · 12+ Free Sources · 0 NIM RPM"]
        direction LR
        A1["Agent 1 · Academic Papers<br/>arXiv · OpenAlex · HF Papers<br/>OpenReview v2 · Crossref Polite"]
        A2["Agent 2 · Videos & Talks<br/>YouTube Topic Search (Flat + Split Breaker)<br/>Cross-Modal oEmbed · media.ccc · PeerTube"]
        A3["Agent 3 · Code & Communities<br/>GitHub · HF Hub (Models/Spaces)<br/>HN · StackExchange · Lobste.rs · Blogs"]
    end

    O --> A1 & A2 & A3

    subgraph GW["Cross-Process NIM Gateway (SQLite BEGIN IMMEDIATE · <=30 RPM · <=3 Concurrent)"]
        NIM["NVIDIA Nemotron 3.5 Locked Lineup (models.yaml)<br/>Super-VL-120B (reasoning_effort: high)<br/>Rerank-8B -> 1B (Platt -3.20) | Embed-8B -> 1B"]
    end

    A1 & A2 & A3 --> DEDUP["4-Tier Deduplication (10.48550/arXiv.* Fix)<br/>+ Direction-Aware Hybrid Ranking (Floor >= 0.55)"]
    DEDUP <--> GW
    DEDUP -->|"100% Relevant -> Durable SQLite Queue"| Q["Modality-Stratified SQLite WAL Queue<br/>QUEUED -> RUNNING -> COMMITTED -> PROMOTED<br/>Zero Silent Drops · Crash Reaper · Cross-Modal Video Promotion"]
    Q -->|"Typed --auto-promote (--project <topic_slug>)"| ZRC["ŽYREN AI Research Center (ZRC v1.1)<br/>Isolated DB-per-Project + Shared CAS Blobs · Zero Pollution"]
    Q -.->|"Topic-Scoped Read-Only WAL + SSE (127.0.0.1:8787)"| UI["ŽYREN HARVESTER Mission Control UI<br/>Project Switcher | Live Status | Research Feed (+ Scope Toggle) | Topic & Schedule | System"]
```

---

## 100% Free Multi-Modal Sources (`12+` Active Integrations)

Every enabled source is verified free with built-in per-domain politeness pacing (`DomainPacerRegistry`) and automatic cooldown handling:

| Modality | Source | Auth / Cost | Discovery Strategy & Signal |
| :--- | :--- | :--- | :--- |
| **Papers** | **arXiv** | Free, zero key | Forward Watch (`6h`) + adaptive reverse `submittedDate` windows (`3.5s` shared pacer) + full LaTeX `.tar.gz` downloads. |
| **Papers** | **OpenAlex** | Free key (`$1.00/day` grant) | Forward Watch + native `cursor=*` Backward Drill with `$0.90/day` hard ceiling + `ids.arxiv` canonical unification for zero arXiv/OpenAlex duplicates. |
| **Papers** | **Hugging Face Papers** | Free, zero key (opt. `HF_TOKEN`) | Community upvotes solve `0`-citation cold-start for brand-new papers + auto-spawns linked official GitHub repos into `Code`. |
| **Papers** | **OpenReview API v2** | Free, zero key | Peer-reviewed top-venue submissions (`ICLR`, `NeurIPS`, `ICML`, `TMLR`, `CoRL`) with strict submission-only filtering (`replyto is None` & `id == forum`) and `3.0s` polite pacing. |
| **Papers** | **Crossref REST Polite** | Free, zero key (`mailto`) | Native `cursor=*` coverage for `ACM SIGGRAPH`, `IEEE`, `Eurographics`, and `Nature` DOIs with lexical precision guard. |
| **Videos** | **YouTube Topic Search** | Free, zero key (`yt-dlp`) | Topic-driven newest-first Forward Watch (`sp=CAI%3D`) + universal **3-Pass Backward Drill** (`ytsearch50`, `lecture OR talk`, `conference OR tutorial`), consumer gaming/FPS/mod noise filter, `180s–10800s` Shorts/livestream filter, exact `publishDate` enrichment, Top-K `VTT` transcripts (accurate quota charging), and split caption vs. search circuit breakers. |
| **Videos** | **Cross-Modal Promotion** | Free, zero key (`oEmbed`) | Automatically reclassifies YouTube URLs found on HN/Lobste.rs/Blogs as `video_transcript` AND resolves YouTube demo links embedded inside paper abstracts & GitHub READMEs via `youtube.com/oembed`, scored strictly on their own truthful video metadata through the live reranker. |
| **Videos** | **media.ccc.de** | Free, zero key | Public conference talk JSON API covering systems, graphics, ML, math, and security lectures. |
| **Videos** | **PeerTube (`SepiaSearch`)** | Free, zero key | Federated open-science, `FOSDEM`, and `Blender` English-language technical talks. |
| **Videos** | **YouTube RSS + Data API v3** | Free (opt. `YOUTUBE_API_KEY`) | Optional seed-channel monitoring with automatic `playlistItems.list` fallback (`1` quota unit). |
| **Code** | **GitHub** | Free (rec. `GITHUB_TOKEN`) | Forward Watch + immutable `created:` date-slice Backward Drill (`fork:false`, `size > 0`, zero star-count cutoff — preserves `0–2`-star original repos) + pre-triage `/repos/{owner}/{repo}/readme` inspection & `>= 0.92` verbatim clone dedup. |
| **Code** | **Hugging Face Hub** | Free, zero key (opt. `HF_TOKEN`) | Models & interactive Spaces (`sort=likes`, `likes >= 3`, anti-quant-spam filter) with raw `README.md` capture. |
| **Web / Q&A** | **Hacker News Algolia** | Free, zero key | Forward Watch + infinite `created_at_i<` epoch keyset Backward Drill + smart URL modality reclassification. |
| **Web / Q&A** | **Stack Exchange v2.3** | Free (`300/d` anon, `10k/d` key) | Domain-allowlisted technical Q&A sites (`computergraphics`, `scicomp`, `ai`, `cs`, `stats`, etc.) fetching full question bodies (`filter=withbody`) + top 2 answers, honoring JSON `backoff` & quota guard. |
| **Web / Q&A** | **Lobste.rs JSON** | Free, zero key | Invite-only high-signal systems/graphics/AI community feeds (`/t/{tag}.json`) with lexical filtering and URL reclassification. |
| **Web / Q&A** | **Blogs RSS + Optional Tavily** | Free (opt. `TAVILY_API_KEY`) | Curated engineering RSS feeds plus optional free-no-card Tavily open-web search (`1,000` credits/month, completely silent when unset). |

---

## Intelligence, Ranking & Anti-Ban Safety

### Locked NVIDIA Nemotron 3.5 Pipeline (`models.yaml`)
- **Query Planning & Tool-less Triage:** `nvidia/nemotron-3.5-super-vl-120b-a12b` (`reasoning_effort: "high"`, `enable_thinking: true`, `temperature: 1.0`, `top_p: 0.95`, `max_tokens: 16384`).
- **Cross-Encoder Reranking:** `nvidia/nemotron-3.5-rerank-8b` → automatic failover to `nvidia/nemotron-3.5-rerank-1b`, empirically Platt-calibrated (`logit_center: -3.20`, `logit_scale: 2.0`, `relevance_floor: 0.55`).
- **Embeddings & Cross-Modal Clustering:** `nvidia/nemotron-3.5-embed-8b` (`4,096`-dim) → `nvidia/nemotron-3.5-embed-1b` → deterministic local CPU fallback, with `(model_id, dim)` vector namespacing and modality-partitioned `work_cluster_id` soft clustering (never hard-drops a paper's companion repo or talk).

### Direction-Aware Hybrid Ranking
- **Forward Watch (New Releases):** `0.50 × relevance + 0.30 × recency + 0.20 × importance` (with a `0.45` cold-start prior for `< 7`-day items with `0` citations/stars).
- **Backward Drill (Historical Landmarks):** `0.65 × relevance + 0.35 × importance` (recency-neutral so foundational `2018–2024` papers and talks rank fairly alongside new releases).
- **Strict Gate:** Any candidate scoring below `relevance_floor` (`0.55`) is cached in `seen_candidates` so NIM tokens are never spent re-evaluating known off-topic items.

### Security & Anti-Ban Guardrails
- **Cross-Process NIM Gateway:** SQLite `BEGIN IMMEDIATE` sliding-window lease guard (`<= 30 RPM`, `<= 3` concurrent calls, editable daily cap) + automatic `402/429` circuit breaker.
- **Split YouTube Circuit Breakers:** A `429` on YouTube auto-subtitles pauses **only caption downloads** (`1h` → `6h`) without freezing topic video search; genuine search/bot challenges independently pause `yt-dlp` search (`2h` → `6h`).
- **Defense-in-Depth Security:** Private-IP / loopback SSRF blocking (`validate_outbound_url`), `%PDF-` magic-byte verification (auto-falling back to metadata cards on 0-byte/HTML paywalls), tar/zip path-traversal & decompression-bomb verification (`verify_archive_safety`), Windows-safe atomic file replacement, disk space ceiling guards (`min_free_disk_gb = 15`, `max_harvest_disk_gb = 30`), and strict `.env` secret isolation.

---

## ŽYREN FRAME Mission Control Web UI

Launch the local dashboard at `http://127.0.0.1:8787` (bound strictly to loopback, read-only SQLite WAL connections, per-session CSRF token):

- **Navbar Project Switcher:** Instantly switch between isolated research projects from any tab (`POST /api/topics/switch`), automatically pausing any running harvest cycle safely and provisioning the matching `ZRC v1.1` project.
- **Live Status:** One-click **Start Now** (Continuous Stream or fixed `5 / 15 / 60 min` cadence for `6h / 12h / 24h / Unlimited`), **Run 1 Cycle Only**, **Stop Now** (clean process-tree termination), **Dual / Backward / Forward** mode selector, interactive **`Dig Back To Year`** (`1970–2026`) with smart cursor resume, live agent cards, and per-source historical backfill depth cards showing real-time moving per-query progress bars and exact `Now: "<query>" @ <date>` drill indicators.
- **Research Feed:** Topic-isolated searchable library by default (with an opt-in **`Scope: All Topics`** toggle that tags cards with their `topic_slug`), live category badges (**All**, **Papers**, **Code**, **Videos**, **Articles**, and **⏳ Pending Sync** showing `Downloading Now`, `Awaiting ZRC Sync`, and `Queued in SQLite` items with one-click sync), per-source filter counts, **7 sort modes**, and lightweight **client-side pagination** (`10 / 20 / 30 / 50 / 90` items per page).
- **Topic & Schedule:** Create or edit research topics on the fly (automatically provisioning the isolated `ZRC v1.1` project, refreshing the weekly AI query plan, and updating the 24/7 background schedule) and pause/resume hourly scheduling.
- **System:** Live NIM RPM & editable daily cap controls, API key boolean presence pills (never prints secret values), disk usage & runtime checks (`yt-dlp`, `Node`/`Deno`), and filterable event logs.

---

## Quick Start

### Prerequisites
- **Python `3.12` or `3.13`** and **[`uv`](https://docs.astral.sh/uv/)** package manager.
- **Node.js `>= 22`** (or **Deno `>= 2.3`**) on `PATH` for `yt-dlp` YouTube JS extraction.

### 1. Install Dependencies (Unified `uv` Workspace)
```bash
# From the repository root (installs BOTH ZRC Core + ŽYREN Harvester in one shared .venv)
uv sync --all-packages --extra dev
```

### 2. Configure Free API Keys
Copy the template file and add your free API keys (never commit `.env`):

```bash
cp .env.example .env
```

| Environment Variable | Tier | Cost / Card | Purpose |
| :--- | :--- | :--- | :--- |
| `NVIDIA_API_KEY` | **Required** | Free (`build.nvidia.com`, 40 RPM) | Powers Nemotron 3.5 planning, reranking, embeddings, and triage. |
| `OPENALEX_API_KEY` | **Recommended** | Free (`$1.00/day`, no card) | Unlocks OpenAlex `cursor=*` deep academic indexing. |
| `GITHUB_TOKEN` | **Recommended** | Free read-only public PAT | Raises GitHub search limit from `10` → `30` req/min (`5,000` core/hr). |
| `TAVILY_API_KEY` | Optional | Free (`1,000/mo`, no card) | Adds broad open-web technical blog & project page search. |
| `HF_TOKEN` | Optional | Free (`huggingface.co`) | Raises anonymous rate limits on HF Papers & HF Hub. |
| `STACKEXCHANGE_KEY` | Optional | Free app key | Raises Stack Exchange quota from `300/day` → `10,000/day`. |
| `YOUTUBE_API_KEY` | Optional | Free (`10,000 units/day`) | Adds official YouTube Data API v3 search & playlist fallback. |

### 3. Verify Health & Run

**One-Click Windows Launcher:**
Double-click **[`start-harvester.bat`](../start-harvester.bat)** in the repository root. It automatically detects whether Mission Control is already listening on port `8787` (opening the dashboard directly if running, or starting the server cleanly and launching `http://127.0.0.1:8787` in your default browser).

**CLI Commands (Windows / macOS / Linux — Run from Repository Root):**
```bash
# Check environment, secret presence (boolean only), JS runtime, and disk guards
uv run --package zrc-harvester zrc-harvest doctor

# Launch the ŽYREN FRAME Mission Control Web UI (http://127.0.0.1:8787)
uv run --package zrc-harvester zrc-harvest ui

# Run a single Dual-Direction harvest cycle (auto-routes to isolated ZRC v1.1 project `--project <topic_slug>`)
uv run --package zrc-harvester zrc-harvest run --once --mode dual --topic path-tracing-neural-rendering --drill-pages 4 --auto-promote

# Inspect or reset historical backward drill cursors
uv run --package zrc-harvester zrc-harvest cursors --topic path-tracing-neural-rendering

# Manually promote pending committed batches for a specific topic into its isolated ZRC v1.1 project
uv run --package zrc-harvester zrc-harvest promote --since-watermark --topic path-tracing-neural-rendering
```

### 4. Run Automated Tests
```bash
# Run all 52 Harvester tests (or `uv run pytest -q` at root for all 92 unified tests)
uv run pytest harvester/tests -q
```

---

## Project Layout

```text
.
├── start-harvester.bat          # One-click portable Windows launcher for Mission Control UI
└── harvester/
    ├── models.yaml              # Locked NVIDIA Nemotron 3.5 roles, Platt calibration & rate limits
├── pyproject.toml               # Package metadata, dependencies & zrc-harvest CLI entrypoint
├── .env.example                 # Secret-free environment template (copy to .env)
├── LICENSE                      # MIT License
├── SECURITY.md                  # Security & privacy posture
├── topics/
│   └── path-tracing-neural-rendering.yaml   # Example topic brief, cadence & limits
├── src/zrc_harvester/
│   ├── cli.py                   # CLI commands: doctor, run, promote, ui, cursors, reset-cursors
│   ├── config.py                # Pydantic config models & safe .env loader
│   ├── agents/
│   │   ├── orchestrator.py      # Agent 0: concurrent discovery, dedup, triage, queue & promotion
│   │   ├── academic.py          # Agent 1: arXiv, OpenAlex, HF Papers, OpenReview v2, Crossref
│   │   ├── video.py             # Agent 2: YouTube Search, Cross-Modal oEmbed, media.ccc, PeerTube, RSS
│   │   └── web_social.py        # Agent 3: GitHub, HF Hub, HN, Stack Exchange, Lobste.rs, Blogs, Tavily
│   ├── gateway/
│   │   ├── nim_gateway.py       # Cross-process SQLite RPM/concurrency leases & circuit breaker
│   │   ├── pacer.py             # Unified DomainPacerRegistry & split YouTube cooldown breakers
│   │   └── security.py          # SSRF guards, archive safety, disk guards & atomic Windows I/O
│   ├── state/
│   │   ├── store.py             # SQLite WAL Schema v2 (compound topic PKs), cursors, queue & crash reaper
│   │   ├── dedup.py             # Topic-scoped 4-tier dedup, 10.48550/arXiv.* normalization & URL modality routing
│   │   └── ranker.py            # Direction-aware hybrid ranking & BM25 circuit-breaker fallback
│   ├── bridge/
│   │   └── promote.py           # Typed ZRC v1.1 CLI promotion bridge (--project routing + auto-provisioning)
│   └── ui/
│       ├── server.py            # Localhost-only FastAPI + SSE Pub/Sub + topic-scoped RO WAL & /api/topics/switch
│       └── static/              # Offline ŽYREN FRAME UI (index.html, app.js, styles.css, brand assets)
└── tests/                       # 52 automated unit, quality-guard, isolation & E2E tests (pytest + respx)
```

---

## License

Released under the [MIT License](LICENSE).
