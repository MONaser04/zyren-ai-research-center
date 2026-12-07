# Master Execution Plan — `ZRC Harvester v1.0`

> **Status:** Finalized pre-build plan (**no Harvester code written yet**). Ready for autonomous end-to-end implementation upon user approval.

---

## 1. Repository & Worktree Layout (`harvester` Branch)

Code lives cleanly on dedicated Git branch **`harvester`** inside `zyren-research-center`, while 24/7 execution runs out of an isolated **`git worktree`** (`d:\PROJECTS\zrc-harvester-wt`) so branch switching in `Antigravity` never interrupts scheduled runs.

```text
zyren-research-center/ (branch: harvester)
├── .gitignore                                # Adds harvest/, .harvester/, harvester_state.db*
├── harvester/
│   ├── pyproject.toml                        # Isolated Python 3.12 async package (uv)
│   ├── models.yaml                           # User-editable 4 capability slots (NIM / Local / OpenAI-compatible)
│   ├── topics/
│   │   └── path-tracing-neural-rendering.yaml  # Single high-level user prompt + cadences + disk/NIM caps
│   ├── src/zrc_harvester/
│   │   ├── __init__.py
│   │   ├── cli.py                            # `zrc-harvest` CLI: doctor|plan|run|promote|status|prune
│   │   ├── config.py                         # Pydantic models for models.yaml, topic.yaml, disk/NIM guards
│   │   ├── gateway/
│   │   │   ├── nim_gateway.py                # Singleton filelock + SQLite sliding-window (30 RPM / 3 concurrent)
│   │   │   └── security.py                   # SSRF DNS/IP blocker, Content-Length caps, zip-bomb guards
│   │   ├── state/
│   │   │   ├── store.py                      # SQLite WAL 2-phase state (DISCOVERED->STAGED->COMMITTED->PROMOTED)
│   │   │   ├── dedup.py                      # Tier 0 (ZRC DB) + Tiers 1-3 hard drop + Tier 4 work_cluster_id
│   │   │   └── ranker.py                     # Normalized [0,1] hybrid scorer + relevance floor + cold-start prior
│   │   ├── agents/
│   │   │   ├── orchestrator.py               # Agent 0: cached query plan, tiered cadence, atomic UTC staging
│   │   │   ├── academic.py                   # Agent 1: OpenAlex, arXiv RSS/OAI, keyed S2, CrossRef/Unpaywall
│   │   │   ├── video.py                      # Agent 2: YouTube RSS, Data API v3, Top-K jittered yt-dlp captions
│   │   │   └── web_social.py                 # Agent 3: GitHub PAT, HN, Bluesky, httpx+trafilatura/Crawl4AI (Reddit off)
│   │   ├── bridge/
│   │   │   └── promote.py                    # Typed MANIFEST.json -> ZRC v1.0 promoter + watermark + hardlink/move
│   │   └── ui/
│   │       ├── server.py                     # FastAPI (127.0.0.1:8787, workers=1), read-only WAL poller, SSE broker, CSRF
│   │       └── static/                       # Self-contained offline dark-mode HTML/CSS/JS Mission Control console
│   └── tests/                                # Unit, rate-limit concurrency, dedup veto, crash-recovery, UI & E2E tests
└── scripts/
    ├── setup_harvester_worktree.ps1          # One-time isolated git worktree + Windows Task Scheduler + UI shortcut
    └── opencode_harvester_skill.md           # Optional OpenCode v2.x command wrapper (100% swappable)
```

---

## 2. Configuration Contracts (Zero Ambiguity)

### A. Locked Model Lineup (`harvester/models.yaml`)

```yaml
provider:
  base_url: "https://integrate.api.nvidia.com/v1"
  api_key_env: "NVIDIA_API_KEY"
  max_rpm: 30                 # Safe margin below NVIDIA NIM's 40 RPM free tier
  max_concurrent: 3           # Hard ceiling across ALL processes via SQLite lease table
  max_daily_nim_calls: 600    # Protects finite free starter credits
  circuit_breaker_threshold: 3

roles:
  planner_llm:
    model: "nvidia/nemotron-3.5-super-vl-120b-a12b"
    full_url: "https://integrate.api.nvidia.com/v1/chat/completions"
    reasoning_effort: "high"                   # Highest official level ("high" | "low" | "none")
    extra_body:
      chat_template_kwargs:
        enable_thinking: true                  # Uncapped native thinking (no reasoning_budget cap)
    temperature: 1.0                           # NVIDIA recommended thinking-mode sampling
    top_p: 0.95
    max_input_tokens: 32000
    max_tokens: 16384                          # Generous ceiling so full CoT never truncates JSON

  triage_llm:
    model: "nvidia/nemotron-3.5-super-vl-120b-a12b"
    full_url: "https://integrate.api.nvidia.com/v1/chat/completions"
    reasoning_effort: "high"                   # Highest official level always enabled
    extra_body:
      chat_template_kwargs:
        enable_thinking: true
    temperature: 1.0
    top_p: 0.95
    max_input_tokens: 16000
    max_tokens: 16384
    max_batch_items: 12                        # Strictly tool-less + Pydantic JSON validation/retry

  reranker_model:
    model: "nvidia/nemotron-3.5-rerank-8b"
    full_url: "https://ai.api.nvidia.com/v1/retrieval/nvidia/nemotron-3.5-rerank-8b/reranking"
    fallback_model: "nvidia/nemotron-3.5-rerank-1b"
    fallback_url: "https://ai.api.nvidia.com/v1/retrieval/nvidia/nemotron-3.5-rerank-1b/reranking"
    schema: "nvidia_retrieval_rerank"          # {"query":{"text":...},"passages":[{"text":...}],"truncate":"END"}
    truncate: "END"
    max_input_tokens: 4096                     # Model supports up to 32,768; 4096 keeps latency fast
    max_batch_items: 32
    relevance_floor: 0.55                      # Calibrated per model on 20 Path Tracing samples in Exit Gate H2/H3

  embedding_model:
    backend: "nim"                             # Uses NIM 8B -> 1B; falls back to local_fastembed ONLY if circuit breaker opens
    model: "nvidia/nemotron-3.5-embed-8b"
    full_url: "https://integrate.api.nvidia.com/v1/embeddings"
    fallback_model: "nvidia/nemotron-3.5-embed-1b"
    fallback_url: "https://integrate.api.nvidia.com/v1/embeddings"
    circuit_breaker_local_model: "BAAI/bge-small-en-v1.5"
    input_type: "passage"
    encoding_format: "float"
    max_input_tokens: 4096                     # Supports up to 32,768 tokens; 4,096-dim vectors namespaced by (model_id, dim)
    max_batch_items: 32
```

### B. Single-Prompt Topic Definition (`harvester/topics/path-tracing-neural-rendering.yaml`)

```yaml
slug: "path-tracing-neural-rendering"
prompt: >
  Path tracing variance reduction, multiple importance sampling (MIS), ReSTIR GI/PT,
  neural radiance caching, differentiable rendering (Mitsuba 3, Slang/SlangPy),
  and 3D Gaussian Splatting (3DGS) algorithms, papers, slides, talks, and implementations.

cadence:
  social_github_youtube_rss_hours: 2
  academic_daily_utc_hour: 2
  seminal_backfill_days: 7

limits:
  openalex_daily_budget_usd: 0.90   # Safe margin under OpenAlex free $1.00/day key cap
  max_binary_downloads_per_hour: 10
  max_arxiv_eprint_per_hour: 6      # Polite cap on raw arXiv /e-print/ LaTeX downloads
  max_yt_caption_fetches_per_hour: 5
  yt_sub_langs: "en"
  yt_sleep_subtitles_s: 5
  max_pdf_mb: 50
  max_tarball_mb: 100
  download_video_mp4: false         # Captions + metadata + thumbnails by default; true for top-K opt-in
  clone_repos_on_promote: false     # Promote README + metadata by default; --clone-repos opt-in
  min_free_disk_gb: 15
  max_harvest_disk_gb: 30
  unpromoted_binary_ttl_days: 14

ranking_weights:
  relevance: 0.50
  recency: 0.30
  importance: 0.20
  recency_half_life_days: 90
```

### C. Atomic Hourly Manifest (`harvest/YYYY-MM-DD/HH-00Z/MANIFEST.json`)

```json
{
  "schema_version": "zrc.harvest.manifest.v1",
  "run_ulid": "01JEX...",
  "topic_slug": "path-tracing-neural-rendering",
  "slot_utc": "2026-12-07/16-00Z",
  "nim_calls_used": 9,
  "degraded_mode": false,
  "items": [
    {
      "item_id": "arxiv:2610.30468v1",
      "kind": "arxiv_latex",
      "work_cluster_id": "wc_9a8f12c4",
      "title": "SplatLab: Autonomous Scientific Discovery for 3DGS Research",
      "canonical_url": "https://arxiv.org/abs/2610.30468",
      "local_path": "papers/arxiv_9a8f12c4_splatlab-autonomous-scientific.tar.gz",
      "published_date": "2026-10-30",
      "scores": {
        "final": 0.891,
        "rerank_prob": 0.94,
        "recency": 0.78,
        "importance": 0.85
      },
      "extracted_links": ["https://github.com/seemandhar/SplatLab"]
    }
  ]
}
```

---

## 3. Phased Execution Roadmap (`Phases H1 → H5`)

### Phase H1 — Branch Isolation, Security & Cross-Process NIM Gateway
- Create branch `harvester` and update `.gitignore` (`harvest/`, `.harvester/`).
- Build `config.py`, `security.py` (SSRF + size/zip-bomb guards), `store.py` (SQLite WAL 2-phase state + `PRAGMA wal_checkpoint(TRUNCATE)`), `nim_gateway.py` (per-topic `topic.lock` + SQLite `BEGIN IMMEDIATE` `30 RPM / 3 concurrent` window + per-role `full_url` + NVIDIA rerank schema + `Retry-After` + batch auto-bisect + `402/429` circuit breaker), and `zrc-harvest doctor` (checking `Deno >= 2.3.0` or `Node >= 22`, `OPENALEX_API_KEY`, `NVIDIA_API_KEY`, disk space).
- **Exit Gate H1:** Concurrency stress test spawning `6` simultaneous processes proves aggregate NIM dispatch never exceeds `30 RPM` or `3` concurrent leases, `Retry-After` is honored, and `HTTP 402/429` trips graceful fallback cleanly.

### Phase H2 — The 4 Agents (`Orchestrator + 3 Parallel Specialists`)
- Implement `academic.py` (`OpenAlex` with `OPENALEX_API_KEY` + `$0.90/day` budget tracker + `per_page=100` filter-first, `arXiv` polite `3.5s` delay + `/e-print/` cap, keyed `Semantic Scholar`, `CrossRef`/`Unpaywall`), `video.py` (`YouTube RSS` with automatic `HTTP 404` fallback to `YouTube Data API v3 playlistItems.list` [`UU...` = 1 unit], jittered Top-K `yt-dlp --sub-langs en --sleep-subtitles 5` with `Deno` / `--js-runtimes node`, **deterministic Regex `0 RPM` link extraction**, `AUTH_REQUIRED_BOOKMARK`), `web_social.py` (`GitHub PAT`, `HN`, `Bluesky`, `httpx + trafilatura`, bounded `20s` `Crawl4AI` subprocess; Reddit disabled by default), and `orchestrator.py` (cached `topics/<slug>.plan.yaml` + tiered cadence).
- **Exit Gate H2:** Live dry-run across real public APIs (`OpenAlex`, `arXiv`, `HN`, `Bluesky`, `YouTube RSS/playlistItems`) harvests real Path Tracing items at `0` bot bans and `< 10` NIM calls, and calibrates per-model `relevance_floor` on 20 Path Tracing samples.

### Phase H3 — 4-Tier Dedup, Modality Clustering, Normalized Ranking & Atomic Packaging
- Implement `dedup.py` (Tier 0 ZRC DB read-only check, Tiers 1–3 hard drops, Tier 4 modality-partitioned `work_cluster_id` with `Part/Lecture/vN` veto & `(model_id, dim)` vector namespacing), `ranker.py` (normalized `[0,1]` scorer + calibrated `models.yaml` relevance floor + weekly seminal backfill), and Windows-safe atomic UTC staging (retry-with-backoff on `os.replace`, `MANIFEST.json` written LAST, short Windows-safe filenames, `heartbeat.jsonl`, disk guard).
- **Exit Gate H3:** Automated tests prove (1) `Part 1` vs `Part 2` and `arXiv v1 -> v2` are NEVER dropped, (2) Paper + Repo + YouTube Talk cluster under one `work_cluster_id`, (3) mid-run simulated crash does NOT blackhole items, and (4) `Windows MAX_PATH` long titles truncate safely.

### Phase H4 — Typed `ZRC v1.0` Promotion Bridge, 24/7 Scheduling & End-to-End Verification
- Apply the `.tar.gz` arXiv stem fix directly on **`main`** (`engine/zrc/ingest/auto.py`) — NEVER modify `engine/zrc/` inside branch `harvester`.
- Implement `promote.py` (`zrc-harvest promote --zrc-root <main_path> --since-watermark`) invoking `main`'s `zrc` CLI by `item.kind`, formatting video transcripts into structured `.md`, promoting GitHub repos as `README + metadata` by default (`--clone-repos` opt-in), and moving/hardlinking blobs with `shutil.move` cross-drive fallback.
- Add `scripts/setup_harvester_worktree.ps1` (isolated `git worktree` + Windows Task Scheduler hourly task) and optional `scripts/opencode_harvester_skill.md`.
- **Exit Gate H4:** Full end-to-end test runs one real UTC hourly harvest slot, promotes it cleanly into `ZRC v1.0` via `--zrc-root`, verifies all papers/transcripts/repo-READMEs appear in `zrc search` with ZERO `MANIFEST.json`/`HOUR_REPORT.md` index pollution, and confirms `100%` passing tests.

### Phase H5 — Local Mission Control Web UI (`zrc-harvest ui`) & Antigravity Skill
- Build `ui/server.py` (`FastAPI` + single-worker `Uvicorn` on `127.0.0.1:8787`, strict read-only SQLite WAL connection `?mode=ro` + `PRAGMA query_only=ON`, single `2s` background poller -> `asyncio.Queue` SSE broadcaster, per-session CSRF token, safe subprocess action dispatch for `run`, `promote`, `doctor`, and schedule pause/resume).
- Build `ui/static/` (clean, self-contained dark-mode Mission Control UI with zero external CDN dependencies: Top Health & Alert Banner, Live Telemetry KPI cards, Filterable Activity & Error Timeline, `YYYY-MM-DD/HH-00Z` Batch & `work_cluster_id` Explorer, and Safe Quick-Control Bar).
- Add Antigravity skill `.agents/skills/zrc-harvester/SKILL.md` so any new Antigravity chat can manage topics, launch the UI, inspect health, or promote batches conversationally, plus an optional one-click Desktop shortcut created by `setup_harvester_worktree.ps1`.
- **Exit Gate H5:** Automated FastAPI `TestClient` + live browser verification confirms (1) UI reads live SQLite WAL cleanly while a concurrent harvest writes without any `database is locked` errors, (2) SSE pushes live state updates and simulates/displays `Circuit Breaker` & `OpenAlex Cap` alerts accurately, (3) unauthorized POST without CSRF token is rejected (`403`), and (4) rendered UI passes visual inspection cleanly.
