# Platform Evaluation & December 2026 SOTA Audit (`ZRC Harvester`)

> **Purpose:** Independently verified December 2026 research underpinning every platform, rate-limit, model-role, and source-API decision for **ZRC Harvester (`v1.0`)**.

---

## 1. Critical Reality Check: NVIDIA NIM Free-Tier Limits (December 2026)

A pre-architecture fact-check against `build.nvidia.com` documentation and developer reports revealed a mission-critical correction:

- **Actual Rate Limit: `~40 RPM` (Requests Per *Minute*), NOT `40 RPS` (Requests Per *Second*):**
  - Free NVIDIA Developer prototyping endpoints enforce roughly **`40` requests per minute** (`~0.67 req/sec` aggregate across ALL concurrent agents, chat calls, embeddings, and rerankers combined).
  - Exact ceilings vary dynamically by model weight and global platform load, and NVIDIA does not grant manual limit increases on the free tier.
- **Finite Starter Credits & Tail Latency:**
  - Free developer accounts carry finite starter credits (`HTTP 402/403` upon exhaustion) and sporadic `15–45s` tail latency or `HTTP 503/504` responses on heavy models.
- **Free Hosted Retrieval Microservices Available (Dec 2026):**
  - Next-gen `Nemotron Retriever` free endpoints exist via NVIDIA API Catalog (note **different domain & per-model path for reranking!**):
    - Chat/Completions: `https://integrate.api.nvidia.com/v1/chat/completions`
    - Embeddings: `nvidia/nemotron-3.5-embed-1b`, `nvidia/nemotron-3.5-embed-8b` (`https://integrate.api.nvidia.com/v1/embeddings`; legacy `nv-embedqa-e5-v5` has a `512`-token cap).
    - Rerankers: `nvidia/nemotron-3.5-rerank-8b` (supports up to `32,768` tokens and `truncate: "END"`, outputs raw logits) hosted at **`POST https://ai.api.nvidia.com/v1/retrieval/nvidia/nemotron-3.5-rerank-8b/reranking`** with `{"query": {"text": ...}, "passages": [{"text": ...}]}` schema — **NOT** `integrate.api.nvidia.com/v1/rerank`!
- **Architectural Implication:** Any chatty multi-agent framework making per-URL LLM calls will instantly spiral into `HTTP 429` bans. Only a **deterministic-discovery + batched-NIM-triage** architecture can sustain high-volume 24/7 harvesting within `30 RPM` (`<= 3` concurrent).

---

## 2. Runtime Comparison: `OpenCode v2.x` vs. `n8n` vs. Pure Python Async Core

### A. `OpenCode v2.x` (December 2026 Release)
- **Verified Capabilities:** OpenCode v2.x matured substantially with background subagents by default, isolated child sessions, MCP "Code Mode" composition, hot-reloading plugins, and community cron plugins (`opencode-cron`).
- **Why Rejected as the 24/7 Core Engine:**
  1. **LLM-Per-Step Overhead:** Every agent reasoning turn consumes NIM `RPM`; 4 OpenCode agents browsing and tool-calling continuously burn `40 RPM` within seconds.
  2. **Cross-Process Rate-Limit & Dedup Gaps:** Plugin-level rate limiters cannot easily coordinate batched embeddings, reranker auto-bisection, or cross-day global SQLite clustering across ephemeral child sessions.
  3. **Vendor/Tool Lock-In:** Coupling your 24/7 harvester to OpenCode plugin APIs undermines instant migration when newer tools emerge.
- **Optimal Role for OpenCode:** Use `OpenCode v2.x` as an **optional interactive control/maintenance surface** invoking `zrc-harvest` via CLI/MCP — while the harvester core stays 100% independent Python.

### B. `n8n` (Low-Code Visual Workflow Engine)
- **Strengths:** Built-in cron UI, visual retries, and 400+ SaaS integrations.
- **Why Rejected:** Requires running Docker/Node infrastructure 24/7, turns complex multi-source scraping, PDF/LaTeX verification, and semantic clustering into brittle low-code nodes, stores logic in huge diff-hostile JSON exports, and creates heavy platform lock-in.

### C. Pure Python 3.12 Async Engine (`zrc-harvest`) — **ADOPTED**
- **100% Portable Forever:** Runs identically under Windows Task Scheduler, Linux `systemd`/`cron`, Docker, `OpenCode v2.x`, `Antigravity`, or `Claude Code` with zero rewrite.
- **Zero-RPM Raw Harvesting:** `90%` of network discovery (`OpenAlex`, `arXiv`, `Semantic Scholar`, `YouTube RSS`, `GitHub`, `HN`, `Bluesky`, `httpx`) executes in pure Python async code using **0 NVIDIA NIM requests**.
- **Exact Mathematical Budget Control:** Enforces a cross-process SQLite sliding-window limiter (`30 RPM`, `<= 3` active leases), batch-first API calls, per-model token truncation, and graceful fallback on `HTTP 402/429`.

---

## 3. Source-by-Source Harvesting & Legal/Rate-Limit Audit (December 2026)

| Modality / Source | Recommended Access Method | Verified 2026 Limits & Caveats | Optimal Polling Cadence |
| :--- | :--- | :--- | :--- |
| **Academic Graph (`OpenAlex`)** | Official REST API (**free `OPENALEX_API_KEY` required**) | Since Feb 2026, unauthenticated calls share a `$0.10/day` pool (`Insufficient budget`). Free verified API keys get **`$1.00/day`** (ID lookups free, `filter=` `$0.10/1k` with `per_page=100`, `search=` `$1.00/1k`). | Daily (budget-tracked) |
| **Preprints (`arXiv`)** | Daily RSS + OAI-PMH + polite `/e-print/` LaTeX | Publishes **once per weekday (~00:00 UTC)**; ToU mandates `<= 1 req / 3s` single-threaded with descriptive `User-Agent` and strict cap on `/e-print/` downloads. | Daily (post-UTC publish) |
| **Citations (`Semantic Scholar`)** | Official REST API (**free API key required**) | Unauthenticated pool hits constant `429`; keyed tier supports clean `1 RPS` steady access. | Daily + Weekly Seminal |
| **Legal OA PDFs (`CrossRef` + `Unpaywall`)** | Official REST APIs (polite `mailto:`) | Resolves legal publisher/repository PDFs cleanly without bypassing paywalls. | Daily |
| **Videos (`YouTube` / NVIDIA / SIGGRAPH)** | **Channel RSS (`feeds/videos.xml`) + automatic `YouTube Data API v3 playlistItems.list` (`UU...` = `1` unit)** + Top-K `yt-dlp` captions | `feeds/videos.xml` suffers recurring multi-hour **`404` outages** in 2026 -> treat as transient and fall back to `playlistItems.list` (`1` unit/50 videos vs. `100` for `search.list`). `yt-dlp` requires **`Deno >= 2.3.0`** (or explicit `--js-runtimes node` for `Node >= 22`) via `yt-dlp-ejs`, plus `--sub-langs en --sleep-subtitles 5` to avoid immediate `429`s. | Every `1–4` hours |
| **Login-Walled Talks (`NVIDIA GTC` / `ACM DL`)** | Metadata bookmarking only | Protected by developer auth/JWT or Cloudflare Turnstile; record cleanly as `AUTH_REQUIRED_BOOKMARK` (never bypass auth/CAPTCHA). | On discovery |
| **Code (`GitHub`)** | Official REST/GraphQL API (free personal PAT) | `5,000 req/hr` authenticated; tracks stars, releases, and recent commits. Promoted as `README + metadata` by default (`--clone-repos` opt-in). | Every `1–4` hours |
| **Web Blogs & Docs** | `httpx + trafilatura` first; bounded `Crawl4AI` fallback; opt-in `Exa` (`$10/mo` free) / `Tavily` (`1,000/mo` free) | Public SearXNG instances block JSON bots; self-hosted SearXNG triggers upstream CAPTCHAs; Chromium `Crawl4AI` must run in a `20s` timeout subprocess to prevent memory leaks. | Every `2–4` hours |
| **Open Social (`HN`, `Bluesky`)** | `HN Algolia/Firebase` (open), `Bluesky ATProto` (open) | Frictionless, free, open JSON/ATProto APIs with strong graphics/AI researcher signal. | Every `1–4` hours |
| **Closed Social (`Reddit`, `X / Twitter`, `LinkedIn`)** | **Excluded from defaults** (`Reddit` legacy token opt-in only) | Reddit closed new free API requests on **Oct 31, 2026**, killed public RSS on **Nov 13, 2026**, and ends remaining legacy public API in **March 2027**. X/LinkedIn remain behind paid APIs & Cloudflare Turnstile. | N/A |

---

## 4. Summary

Verified December 2026 realities — especially NVIDIA NIM's **`40 RPM`** cap, YouTube's bot defenses, arXiv's daily publishing cadence, and OpenCode's conversational token model — decisively establish a **standalone Python 3.12 async harvester (`zrc-harvest`)** with tiered source cadences and a central SQLite NIM gateway as the strongest, most portable 24/7 foundation.
