# Final Architecture Specification — `ZRC Harvester v1.0`

> **Definition:** A standalone, 100% portable, Python 3.12 asynchronous 24/7 research harvesting subsystem built on a dedicated Git branch (`harvester`) inside **Zyren Research Center**, designed to safely maximize free **NVIDIA NIM (`40 RPM`)** endpoints with `<= 4` agents (`<= 3` concurrent), user-selectable models, modality-aware deduplication, normalized hybrid ranking, atomic UTC hourly/daily packaging, and a typed promotion bridge into `ZRC v1.0`.

---

## 1. Seven Architectural Laws of `ZRC Harvester v1.0`

1. **Zero-Lock-In Portable Runtime:** The entire harvesting engine lives as a pure Python 3.12 async package (`harvester/`) decoupled from `OpenCode`, `n8n`, and `Antigravity`. Any scheduler (`Windows Task Scheduler`, `cron`, `Docker`) or agent (`OpenCode v2.x`, `Antigravity`) can trigger `zrc-harvest run --once` cleanly.
2. **Isolated Git Worktree Execution:** Code lives on branch `harvester`, while 24/7 execution runs inside a dedicated **`git worktree`** (`d:\PROJECTS\zrc-harvester-wt`) with `harvest/` and `.harvester/` gitignored. Harvester processes **never** run `git checkout`, `git pull`, or `git commit`.
3. **Strict `<= 4` Agent Budget & Cross-Process `<= 30 RPM / <= 3` Concurrent Ceiling:** All NIM calls pass through a single **SQLite sliding-window gateway** (`BEGIN IMMEDIATE` short lease transactions + separate per-topic `topic.lock` + `Retry-After` compliance) — guaranteeing zero `429` bursts even if scheduled and interactive runs overlap.
4. **Metadata-First, Lazy-Download Pipeline:** Discovery, deduplication, and ranking run exclusively on lightweight metadata/abstracts/transcripts first; binary downloads (`PDF`, `PPTX`, `DOCX`, optional video) execute **only** for Top-K winners passing the per-model calibrated relevance floor in `models.yaml`.
5. **Never Hard-Drop Legitimate Series, Versions, or Cross-Modal Bundles:** Hard-dropping occurs strictly on exact identity/hash matches (Tiers 1–3). Semantic similarity (Tier 4) links Paper + Code + Talk into a **`work_cluster_id`** while obeying an **Identity-Distinctness Veto** (`Part 1` vs. `Part 2`, `arXiv v1` vs. `v2`).
6. **Atomic UTC Hourly Packaging:** Every run locks `slot_utc = YYYY-MM-DD/HH-00Z` at startup, writes into `.harvester/staging/<ulid>/`, atomically swaps into `harvest/YYYY-MM-DD/HH-00Z/`, uses two-phase DB commits (`DISCOVERED -> STAGED -> COMMITTED -> PROMOTED`), and logs empty hours to `heartbeat.jsonl`.
7. **Tool-Less Triage Security & Typed ZRC Promotion:** Untrusted scraped text is processed strictly by a **tool-less JSON-only** NIM call (zero shell/filesystem access), SSRF/size limits guard every download, and promotion into `ZRC v1.0` runs via typed `zrc-harvest promote` (never blind folder ingestion).

---

## 2. Four-Agent Topology (Hard Cap: 4 Total, Max 3 Parallel)

### Agent 0 — Orchestrator (`Query Planner, Ranker & Atomic Packager`)
- Reads your single high-level research brief from `topics/<slug>.yaml`.
- Invokes `planner_llm` **only on topic creation/edit or weekly refresh** (caching expanded queries, synonyms, seminal author seeds, and YouTube channels in `topics/<slug>.plan.yaml`).
- Dispatches Agents `1`, `2`, and `3` according to each source's **Tiered Cadence** (hourly/4h vs. daily vs. weekly seminal backfill).
- Executes 4-tier deduplication, normalized hybrid ranking, Top-K lazy binary downloads, atomic folder packaging, and `MANIFEST.json` + `HOUR_REPORT.md` generation.

### Agent 1 — Academic & Document Specialist (`Papers, LaTeX, Slides, Docs`)
- **Primary Open APIs (`0` NIM RPM):**
  - `OpenAlex` (requires free `OPENALEX_API_KEY` — `$1.00/day` budget tracked locally, `per_page=100`, prioritizing `filter=` & free ID lookups over `10×`-costlier `search=`).
  - `arXiv` daily RSS & OAI-PMH (`>= 3.5s` polite delay, descriptive `User-Agent`, strict hourly cap on `/e-print/` LaTeX tarballs).
  - `Semantic Scholar` (free API key, strict `1 RPS` cap — citation velocity & seminal graph).
  - `CrossRef` + `Unpaywall` (legal open-access PDF resolution).
- **Course Slides & Documents (`.pdf`, `.pptx`, `.docx`):** Discovers SIGGRAPH / EGSR / university course pages via `httpx + trafilatura` (with bounded `20s` `Crawl4AI` subprocess fallback when JS rendering is required).

### Agent 2 — Video & Talks Specialist (`YouTube / NVIDIA / Conference Talks`)
- **Resilient Zero/Low-Quota Discovery:** Polls curated & discovered YouTube channel/playlist RSS feeds (`feeds/videos.xml`) AND treats `HTTP 404/500` as transient outages with **automatic fallback to `YouTube Data API v3 playlistItems.list`** via each channel's uploads playlist (`UU...` = **`1` quota unit per 50 videos**, avoiding `100`-unit `search.list`).
- **2026-Compliant Top-K Transcript Capture:** Verifies **`Deno >= 2.3.0`** (or passes explicit `--js-runtimes node` for `Node >= 22`) for `yt-dlp-ejs`, and runs `yt-dlp --skip-download --write-auto-sub --write-sub --sub-langs en --sleep-subtitles 5` on at most `5` pre-ranked Top-K videos per hour with random `5–15s` jitter and **never** borrows personal browser cookies.
- **Zero-RPM Deterministic Link Extraction:** Parses video descriptions and transcripts with **deterministic Regex (`0` NIM RPM)** to extract hidden `arXiv`, `DOI`, project-page, and `GitHub` links and feeds them directly to Agent 1 and Agent 3!
- **Auth-Walled Talks:** Login-gated `NVIDIA GTC` or conference streams are preserved cleanly as `AUTH_REQUIRED_BOOKMARK` entries rather than crashing or bypassing auth.

### Agent 3 — Web, Code & Community Specialist (`GitHub, Blogs, Docs, Social`)
- **Codebases:** `GitHub` REST API (authenticated free PAT = `5,000 req/hr`) tracking SOTA implementations, releases, and commit velocity (promoted as `README + metadata` by default; full `git clone` opt-in via `--clone-repos`).
- **Technical Blogs & Docs:** RSS feeds (NVIDIA Developer, Khronos Slang, Mitsuba, researcher blogs) + `httpx + trafilatura` (+ opt-in budget-capped `Exa` / `Tavily` free monthly credits, capped at `max_calls_per_day`).
- **Open Research Communities:** `Hacker News (Algolia API)` and `Bluesky (ATProto API)`. *(Reddit is disabled by default following its Oct 31 / Nov 13, 2026 API & RSS closures and supported only as `optional_legacy_token_only`; X/Twitter and LinkedIn are excluded by design).*

---

## 3. Locked Model Routing (`models.yaml`) & NIM Gateway

You can swap **any** model at any time by editing `models.yaml`. For `ZRC Harvester v1.0`, the finalized production lineup locks in your exact **NVIDIA Nemotron 3.5** trio with **maximum native reasoning** always enabled:

| Capability Role | Function | Locked Model & Fallback (`models.yaml`) | Reasoning / Precision Mode | Call Frequency |
| :--- | :--- | :--- | :--- | :--- |
| **`planner_llm`** | Expand user topic brief into multi-angle queries, synonyms, and seed channels + write `HOUR_REPORT.md` | **`nvidia/nemotron-3.5-super-vl-120b-a12b`** *(no weak fallback)* | **`reasoning_effort: "high"`** (highest official level; `enable_thinking: true`, uncapped thinking, `temp: 1.0`, `top_p: 0.95`, `max_tokens: 16384`) | Once per topic + weekly refresh + 1/active hour |
| **`triage_llm`** | Batch JSON relevance filtering & concise summaries (strictly **tool-less** + Pydantic-validated) | **`nvidia/nemotron-3.5-super-vl-120b-a12b`** *(same flagship 120B MoE)* | **`reasoning_effort: "high"`** (full native thinking + strict Pydantic JSON extraction & retry) | `~5–12` batched calls/hour (`10–12` items/call) |
| **`reranker_model`** | High-precision query-to-candidate relevance scoring | Primary: **`nvidia/nemotron-3.5-rerank-8b`**<br/>Fallback: **`nvidia/nemotron-3.5-rerank-1b`** | Full native scoring precision *(cross-encoder reranker; no reasoning toggle exists)*, `truncate: "END"`, batch `32` | `~2–6` calls/hour |
| **`embedding_model`** | Tier-4 modality-partitioned soft clustering (`work_cluster_id`) | Primary: **`nvidia/nemotron-3.5-embed-8b`** (`4096d`)<br/>Fallback: **`nvidia/nemotron-3.5-embed-1b`**<br/>Circuit-breaker fallback: local CPU `FastEmbed` | Full native embedding precision *(encoder model; no reasoning toggle exists)*, `input_type: "passage"`, batch `32`, namespaced by `(model_id, dim)` | `~2–5` batched calls/hour |

**Gateway Guarantees (`nim_gateway.py`):**
- Per-topic `topic.lock` + short SQLite `BEGIN IMMEDIATE` sliding-window lease transactions (`max_rpm: 30`, `max_concurrent: 3`, `90s` lease TTL) + full `Retry-After` header compliance.
- Per-role `full_url` (supporting `ai.api.nvidia.com/v1/retrieval/nvidia/nemotron-3.5-rerank-{8b|1b}/reranking` with `truncate: "END"` alongside `integrate.api.nvidia.com/v1/chat/completions` and `/v1/embeddings`), automatic primary→fallback failover on HTTP `404/5xx`, per-model `max_input_tokens`, `max_batch_size`, and automatic batch bisection on `HTTP 400/413`.
- Hard daily call budget (`max_daily_nim_calls`) + automatic circuit breaker on `HTTP 402` or `3` consecutive `429/503` responses (graceful fallback to deterministic local BM25 + metadata scoring + local CPU `FastEmbed`).

---

## 4. Four-Tier Cross-Day Deduplication & Cross-Modal Clustering

Backed by persistent `SQLite WAL` (`harvester_state.db`, checkpointed via `PRAGMA wal_checkpoint(TRUNCATE)` every run):

- **Tier 0 — Vault Sync (Read-Only):** Checks `ZRC v1.0`'s `.zrc/zrc_index.db` so manually ingested papers/repos/videos are skipped immediately.
- **Tier 1 — Canonical Identity Hard-Drop:** Strips tracking params (`utm_*`, `fbclid`, fragments) and matches canonical `DOI`, `arXiv` base ID, `YouTube` video ID, or `GitHub owner/repo`. *(Same `arXiv` base ID with higher `vN` triggers `VERSION_SUPERSEDES` instead of drop!)*
- **Tier 2 — Exact File Hash Hard-Drop:** Matches `SHA-256` bytes (catches renamed identical files).
- **Tier 3 — Normalized Text Hash Hard-Drop:** Matches `content_sha256` on lowercased, whitespace-normalized body text (catches re-saved/metadata-edited duplicates).
- **Tier 4 — Modality-Partitioned Soft Clustering (`work_cluster_id`):** Computes cosine similarity using vectors namespaced by `(model_id, dim)`. **Never hard-drops across modalities** (instead links `Paper + GitHub Repo + YouTube Talk` into one `work_cluster_id`), and enforces an **Identity-Distinctness Veto** so distinct DOIs, `Part 1`/`Part 2`, or `Lecture N` series are never suppressed.

---

## 5. Normalized Hybrid Ranking ("Newest + Most Important")

Every candidate passing dedup is scored on `[0, 1]`-normalized components:

$$S = w_r \cdot \sigma(\text{RerankLogit}) + w_t \cdot e^{-\lambda \cdot \text{age\_days}} + w_i \cdot \frac{\ln(1 + \text{Impact}_{\text{mod}})}{\ln(1 + P_{95,\text{mod}})}$$

- **Cold-Start Prior (`< 7` days):** Brand-new papers (`0` citations) inherit a fair prior from venue/author match and community velocity (`HN`/`GitHub`/`Bluesky`) so breaking work ranks immediately.
- **Per-Model Calibrated Relevance Floor (in `models.yaml`):** Because raw reranker logit zero-points vary across models, each reranker specifies its own calibrated `relevance_floor` (empirically tuned on 20 Path Tracing samples during Exit Gate H2/H3) so candidates below floor are discarded regardless of recency or star count.
- **Dual-Track Caps (Never Forced Minimums):** Daily/hourly runs cap bleeding-edge additions cleanly, while a dedicated **weekly + topic-init Seminal Backfill** harvests foundational classics without starving hourly freshness.

---

## 6. Atomic Hourly/Daily Output & Typed `ZRC v1.0` Promotion Bridge

```text
harvest/
└── 2026-12-07/
    ├── heartbeat.jsonl                  # 1-line entries for quiet hours (no empty folder bloat)
    └── 16-00Z/                          # Atomic UTC slot (Windows-safe ASCII filenames)
        ├── papers/                      # pdf_<sha8>_<slug36>.pdf | arxiv_<id>.tar.gz | pptx_...
        ├── videos/                      # vid_<ytid>_<slug36>.md (YAML + [HH:MM:SS] transcript + links)
        ├── web_social/                  # web_<sha8>_<slug36>.md | repo_<owner_name>.meta.json
        ├── MANIFEST.json                # Typed manifest with scores, work_cluster_id, dedup stats
        └── HOUR_REPORT.md               # 1-page executive digest for human & Antigravity
```

**Typed Promotion Into `ZRC v1.0` (`zrc-harvest promote --zrc-root <main_path>`):**
- Invokes `main`'s `zrc` CLI (never directly mutating `main`'s SQLite DB or editing `engine/zrc/` from branch `harvester`), writes `MANIFEST.json` LAST as the Windows-safe atomic commit marker (with retry-with-backoff on `os.replace` and `shutil.move` fallback if `hardlink` spans drives), and tracks a persistent `last_promoted_slot` watermark.
- Dispatches each artifact cleanly by `item.kind` (papers → `zrc ingest arxiv|pdf|pptx`; structured video `.md` transcripts → indexed directly with timestamps & Regex-extracted links; GitHub repos → `README + metadata` by default with `--clone-repos` opt-in; blogs/social → `zrc ingest web`) while **excluding** `MANIFEST.json` and `HOUR_REPORT.md` from polluting ZRC's FTS5 index!
- In `Antigravity App`, you simply say: *"Pull all newly harvested batches into ZRC since our last check"* — zero manual paths or PowerShell required.

---

## 7. Local Mission Control UI (`zrc-harvest ui`) — Zero-Bloat Observability

Because a 24/7 headless background harvester can suffer silent failures (circuit breaker trips, OpenAlex daily budget exhaustion, YouTube RSS `404` fallback, missing `Deno`/`Node`, or disk pressure), `ZRC Harvester v1.0` includes an ultra-lightweight **Local Mission Control Dashboard** launched on demand via `zrc-harvest ui` (or a Windows Desktop shortcut / Antigravity prompt) at **`http://127.0.0.1:8787`**.

### Architecture & Safety Guarantees
- **Stack (`~25 MB RAM`, Zero Node/npm Build):** `FastAPI` + single-worker `Uvicorn` (`workers=1` — critical on Windows to avoid `spawn` SQLite lock collisions) + **Server-Sent Events (`SSE`)** + self-contained dark-mode HTML/CSS/JS (zero external CDN dependency; works offline).
- **Strict Read-Only DB Isolation:** Opens `harvester_state.db` strictly in **read-only WAL mode** (`?mode=ro` + `PRAGMA query_only=ON` + `5s` timeout) via a **single background poller (`2s`) -> `asyncio.Queue` Pub/Sub broadcaster**, ensuring zero extra DB queries per open browser tab and **zero risk** of locking or corrupting active background harvests.
- **Localhost-Only & CSRF-Protected Controls:** Bound strictly to `127.0.0.1` (never exposed to LAN/WAN) with a per-launch CSRF token on all POST actions. Control buttons never write directly to SQLite — they dispatch the exact guarded CLI commands (`zrc-harvest run --once`, `zrc-harvest promote`, `zrc-harvest doctor`, Windows Task Scheduler pause/resume) through `asyncio.create_subprocess_exec`.

### Five Dashboard Views
1. **Top Health & Instant Alert Banner:** Immediate `HEALTHY / DEGRADED / ERROR` state surfacing silent background incidents (NIM `402/429` circuit open, OpenAlex `$0.90/day` cap reached, YouTube RSS fallback active, missing JS runtime, low disk, or missed schedule > 3h).
2. **Live Telemetry KPI Cards (SSE-Streamed):** Real-time NIM sliding window (`X / 30 RPM`, `Y / 3` leases, daily calls, primary vs. `1b` fallback indicator), source-by-source health dots (`OpenAlex` spend, `arXiv`, `YouTube`, `GitHub`, `HN`, `Bluesky`), yield/dedup funnel (Tiers 0–4), and disk/WAL usage gauge.
3. **Structured Error & Activity Timeline:** Filterable chronological stream (`All | Errors & Warnings | Runs | Promotions | Heartbeats`) with expandable root-cause diagnostics and actionable fix hints.
4. **Hourly/Daily Batch & Cluster Explorer:** Interactive browser for `harvest/YYYY-MM-DD/HH-00Z/` rendering `HOUR_REPORT.md`, `MANIFEST.json` score breakdowns, `work_cluster_id` multi-modal bundles (`Paper + Repo + Talk`), and promotion badges (`STAGED / COMMITTED / PROMOTED`).
5. **Safe Quick-Control Bar:** One-click `Run Harvest Now`, `Promote Pending to ZRC`, `Run Doctor`, and `Pause / Resume 24/7 Schedule`.
