<div align="center">

# ZRC Harvester (`v1.0`) — 24/7 Autonomous Multi-Source Research Ingestion

**A Portable, Rate-Limit-Safe, Multi-Source Research Harvester Powered by Free NVIDIA NIM Endpoints — Designed as an Isolated Subsystem of Zyren Research Center (`ZRC v1.0`)**

[![Subsystem](https://img.shields.io/badge/Subsystem-ZRC%20Harvester%20v1.0-0A66C2?style=for-the-badge)]()
[![Agents](https://img.shields.io/badge/Topology-4%20Agents%20Max%20%7C%203%20Concurrent-2EA043?style=for-the-badge)]()
[![Rate Limit](https://img.shields.io/badge/NVIDIA%20NIM-30%20RPM%20Safe%20Cap%20(40%20RPM%20Tier)-76B900?style=for-the-badge)]()
[![Portability](https://img.shields.io/badge/Runtime-Pure%20Python%203.12%20Async%20(100%25%20Portable)-111827?style=for-the-badge)]()
[![Status](https://img.shields.io/badge/Phase-Architecture%20Finalized%20(Pre--Build)-D97706?style=for-the-badge)]()

</div>

---

## Executive Overview

**ZRC Harvester (`v1.0`)** is a dedicated 24/7 autonomous discovery, downloading, deduplication, hybrid ranking, and hourly/daily packaging subsystem built to feed **Zyren Research Center (`ZRC v1.0`)** continuously without consuming your interactive research quota (`Antigravity` / `Gemini 4 Neon`).

Unlike general problem-solving agents, `ZRC Harvester` does **zero solving and zero experimentation** — it focuses `100%` of its budget on discovering, filtering, clustering, and organizing high-signal scientific artifacts across:
- **Academic Literature & Slides:** `OpenAlex` (free `OPENALEX_API_KEY`, `$1/day` budget with `per_page=100` & filter-first optimization), `arXiv` (raw LaTeX + PDF), `Semantic Scholar` (free API key, `1 RPS`), `CrossRef / Unpaywall`, course `.pdf` / `.pptx` / `.docx` decks.
- **Technical Videos & Talks:** `YouTube RSS` with automatic **`YouTube Data API v3 playlistItems.list`** (`UU...` uploads playlist = `1` quota unit) fallback on transient `404` outages + top-K jittered `.srt/.vtt` transcript capture (`yt-dlp --skip-download --sub-langs en --sleep-subtitles 5` with `Deno >= 2.3.0` / `Node >= 22`) + **deterministic Regex (`0 NIM RPM`)** extraction of hidden paper/GitHub links from descriptions.
- **Web, Code & Open Communities:** `GitHub` SOTA repositories (promoted as `README + metadata` by default; `--clone-repos` opt-in), technical blogs/docs (`httpx + trafilatura` with bounded ephemeral `Crawl4AI` fallback), `Hacker News (Algolia)`, and `Bluesky (ATProto)`. *(Reddit excluded from defaults after its Oct 31 / Nov 13, 2026 API & RSS closures).*

It lives on a dedicated Git branch (`harvester`) executed from an isolated `git worktree` (so switching branches in `Antigravity` never breaks 24/7 scheduling), respects NVIDIA NIM's verified **`40 RPM` (Requests Per Minute)** free-tier cap via a cross-process `SQLite` rate-limit ledger (`30 RPM` safe cap, `max 3` concurrent), leaves **100% of model selection to you** via `models.yaml`, and hands off clean hourly/daily bundles (`harvest/YYYY-MM-DD/HH-00Z/`) to `ZRC v1.0` through a typed `zrc-harvest promote` bridge.

---

## Architecture at a Glance

```mermaid
flowchart TB
    U["Single Topic Prompt<br/>(topic.yaml + models.yaml)"] --> O["Agent 0: Orchestrator<br/>(Query Plan Cache + Hourly Atomic Packager)"]

    subgraph WORKERS["Max 3 Parallel Specialists (Zero NIM RPM for Raw Discovery)"]
        direction LR
        A1["Agent 1: Academic & Docs<br/>OpenAlex ($1/d Key) | arXiv | S2 | Unpaywall<br/>PDF / LaTeX / PPTX / DOCX"]
        A2["Agent 2: Videos & Talks<br/>YouTube RSS -> playlistItems.list (1u) Fallback<br/>Top-K yt-dlp (Deno) + Regex Link Extractor (0 RPM)"]
        A3["Agent 3: Web, Code & Social<br/>GitHub | HN | Bluesky<br/>httpx+trafilatura + Bounded Crawl4AI"]
    end

    O --> A1
    O --> A2
    O --> A3

    subgraph GW["Cross-Process NIM Gateway (SQLite Window: <=30 RPM, <=3 Concurrent, 402/429 Circuit Breaker)"]
        NIM["Locked NIM Lineup (models.yaml)<br/>planner_llm & triage_llm: nemotron-3.5-super-vl-120b-a12b (reasoning_effort: high)<br/>reranker: nemotron-3.5-rerank-8b -> fallback 1b (Batch 32)<br/>embedding: nemotron-3.5-embed-8b -> fallback 1b (Local FastEmbed Emergency Fallback)"]
    end

    A1 & A2 & A3 -->|"Metadata-First Candidates"| DEDUP["4-Tier Deduplication & Cross-Modal Clustering<br/>Tier 0: ZRC Vault | Tier 1-3: Hard Drop (ID/SHA256/Text)<br/>Tier 4: Modality-Partitioned Soft Cluster (work_cluster_id)"]
    DEDUP <--> GW
    DEDUP --> RANK["Normalized Hybrid Ranker<br/>(Per-Model Calibrated Floor + Recency Decay + Modality Impact)<br/>+ Weekly Seminal Backfill"]
    RANK -->|"Lazy Top-K Binary Download + Disk Guard"| STAGE["Atomic Staging -> harvest/YYYY-MM-DD/HH-00Z/<br/>papers/ | videos/ | web_social/ | HOUR_REPORT.md | MANIFEST.json (last)"]
    STAGE -->|"Typed Handoff: zrc-harvest promote --zrc-root (via main zrc CLI)"| ZRC["Zyren Research Center (ZRC v1.0)<br/>Antigravity / SQLite FTS5 / Vault"]
    STAGE -.->|"Read-Only SQLite WAL + SSE (127.0.0.1:8787)"| UI["Mission Control Web UI (zrc-harvest ui)<br/>Health Alerts | NIM & OpenAlex Gauges | Error Timeline | Batch Explorer | Safe Controls"]
```

---

## Platform Verdict Summary

| Candidate Runtime | 24/7 Fit Under `40 RPM` NIM Free Tier | Verdict |
| :--- | :--- | :---: |
| **Pure `OpenCode v2.x` Agent Loops** | Chatty multi-turn LLM tool loops blow `40 RPM`, lack cross-process sliding-window rate limits, and couple 24/7 pipelines to OpenCode plugin internals. | ❌ Rejected as 24/7 engine (✅ Optional control UI) |
| **`n8n` Visual Workflows** | Requires Docker/Node, weak on complex academic/video/semantic dedup logic, creates opaque JSON workflow lock-in. | ❌ Rejected |
| **Standalone Python 3.12 Async Engine (`zrc-harvest`)** | Zero lock-in (`Windows Task Scheduler`, `cron`, `Docker`, or invoked from `OpenCode v2.x` / `Antigravity`), exact mathematical `30 RPM` batching, instant future migration. | ✅ **Adopted** |

---

## Documentation Map

| Document | Scope & Purpose |
| :--- | :--- |
| [01 — Platform Comparison & December 2026 SOTA Audit](01-platform-and-sota-audit.md) | Verified NVIDIA NIM `40 RPM` (not RPS!) limits, `OpenCode v2.x` vs. `n8n` vs. `Python Async` analysis, and legal/API realities for every academic, video, web, and social source. |
| [02 — Red-Team Audit & Hardening Record](02-red-team-audit.md) | Transparent record of all `9` production-killing failure modes caught by our Hostile Architecture Critic (including `ZRC v1.0` handoff bugs, Git worktree traps, semantic dedup false positives, and YouTube IP bans) and their exact fixes. |
| [03 — Final Architecture Specification (`ZRC Harvester v1.0`)](03-final-architecture.md) | Complete engineering blueprint: 4-agent topology, SQLite cross-process NIM gateway, 4-tier modality-partitioned dedup, normalized hybrid ranking, atomic UTC hourly/daily folders, and typed ZRC promotion bridge. |
| [04 — Master Execution Plan (`Phases H1 → H5`)](04-execution-plan.md) | Zero-ambiguity implementation roadmap, exact repository tree, `models.yaml` / `topic.yaml` / `MANIFEST.json` contracts, Mission Control UI (`zrc-harvest ui`), Windows Task Scheduler & OpenCode integration, and verification gates. *(Kept separate from this README)*. |
| [Verified References (December 2026)](references.md) | Categorized primary sources covering NVIDIA NIM, OpenCode v2.x, OpenAlex, Semantic Scholar, YouTube/yt-dlp, Crawl4AI, social APIs, and legal boundaries. |
