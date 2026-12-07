# Verified References — `ZRC Harvester v1.0` (Updated to December 7, 2026)

> **Verification Methodology:** Every rate limit, API specification, tool capability, and legal boundary below was independently verified against official documentation and primary sources as of **December 7, 2026**.

---

## 1. NVIDIA NIM Free Tier, Embeddings & Rerankers (December 2026)

- **NVIDIA NIM Free Prototyping API (`build.nvidia.com`):** OpenAI-compatible hosted endpoint (`https://integrate.api.nvidia.com/v1`) enforcing a **`~40 RPM` (Requests Per Minute)** free-tier prototyping ceiling (dynamic by model load, no manual free-tier limit increases) — [NVIDIA Developer Forums / build.nvidia.com](https://build.nvidia.com) *(Verified)*.
- **NVIDIA Nemotron Retriever 3.5 Retrieval Microservices (Oct–Nov 2026):** Hosted free-tier multimodal embeddings (`nvidia/nemotron-3.5-embed-1b`, `nvidia/nemotron-3.5-embed-8b`) and reranking (`nvidia/nemotron-3.5-rerank-8b` up to `32,768` tokens, `truncate: "END"`, raw logits) hosted specifically at **`https://ai.api.nvidia.com/v1/retrieval/nvidia/nemotron-3.5-rerank-8b/reranking`** — [NVIDIA NIM API Reference](https://docs.api.nvidia.com/nim/reference/nvidia-nemotron-3_5-rerank-8b-infer) *(Verified)*.

---

## 2. Runtime & Orchestration Evaluation (December 2026)

- **OpenCode `v2.x` (December 2026 Release Cycle):** Background subagents by default, isolated child sessions, MCP Code Mode composition, hot-reloading plugins, and headless `opencode run` / `opencode-cron` workflows — [OpenCode Docs](https://opencode.ai/) *(Verified)*.
- **n8n Workflow Automation:** Source-available node orchestrator with cron triggers and AI Agent nodes; evaluated and rejected as core 24/7 scraping engine due to Docker/Node overhead, DOM/dedup rigidity, and JSON workflow lock-in — [n8n Docs](https://n8n.io/) *(Verified)*.
- **Python `asyncio` + OS Scheduler (Ephemeral Hourly Process Pattern):** Combines process-level crash isolation (zero memory leaks across days) with cross-OS Python portability and SQLite WAL persistence *(Verified)*.

---

## 3. Academic, Video, Web & Social Harvesting APIs (December 2026)

- **OpenAlex API (2026 Budget Model):** Free email-verified `OPENALEX_API_KEY` unlocks **`$1.00/day`** free budget (single ID/DOI lookups free, `filter=` `$0.10/1k` with `per_page=100`, `search=` `$1.00/1k`; unauthenticated shares `$0.10/day` pool) — [OpenAlex Docs](https://docs.openalex.org/) *(Verified)*.
- **arXiv API & Bulk Access:** Daily weekday publication cycle (~00:00 UTC), RSS/OAI-PMH feeds, and Terms of Use mandating `<= 1 req / 3s` single-threaded — [arXiv API Terms](https://info.arxiv.org/help/api/tou.html) *(Verified)*.
- **Semantic Scholar Academic Graph API:** Dense CS/AI citation graphs requiring a free API key (`1 RPS`) to avoid shared unauthenticated `429` throttling — [Semantic Scholar API](https://www.semanticscholar.org/product/api) *(Verified)*.
- **CrossRef & Unpaywall:** Legal DOI metadata and open-access PDF link resolution — [CrossRef](https://api.crossref.org/) | [Unpaywall](https://unpaywall.org/products/api) *(Verified)*.
- **YouTube Data API v3, RSS Feeds & `yt-dlp` (2026 Updates):**
  - Channel RSS (`https://www.youtube.com/feeds/videos.xml?channel_id=...`) operates at `0` API quota when healthy but experiences recurring platform-wide **`404` outages** in 2026; fallback `YouTube Data API v3 playlistItems.list` (`UU...` uploads playlist) costs only **`1` unit per 50 videos** (vs. `100` for `search.list`) *(Verified)*.
  - `yt-dlp` requires an external JS runtime via `yt-dlp-ejs` (**`Deno >= 2.3.0`** enabled by default; `Node >= 22` requires explicit `--js-runtimes node`) and strict `--sub-langs en --sleep-subtitles 5` to avoid `429` throttling — [GitHub: yt-dlp/yt-dlp](https://github.com/yt-dlp/yt-dlp) *(Verified)*.
- **Web Search & Extraction (`Crawl4AI`, `Exa`, `Tavily`, `Brave`, `SearXNG`):**
  - `Crawl4AI` open-source async Playwright Markdown extractor — [crawl4ai.com](https://crawl4ai.com/) *(Verified)*.
  - `Tavily` (`1,000` free credits/mo, `100 RPM`), `Exa` (`$10/mo` free credits, `10 QPS`), `Brave` (`$5/mo` credit, card required), `SearXNG` (self-hosted, subject to upstream IP blocks) *(Verified)*.
- **Social & Developer Communities:**
  - **Hacker News:** Open official Firebase / Algolia APIs with zero paywall *(Verified)*.
  - **Bluesky:** Open decentralized `AT Protocol` public APIs *(Verified)*.
  - **Reddit (Closed to New Free Apps):** Self-service OAuth dismantled under the `Responsible Builder Policy`; new public API requests closed **Oct 31, 2026**, public RSS ended **Nov 13, 2026**, and remaining legacy public API closes **March 2027** — removed from defaults *(Verified)*.
  - **X/Twitter & LinkedIn:** Restricted by `$100+/mo` APIs, login walls, and Cloudflare Turnstile; excluded from direct scraping under legal/CFAA (*hiQ Labs v. LinkedIn* public-access boundary) and anti-bot compliance *(Verified)*.
