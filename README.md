<div align="center">

<img src="harvester/src/zrc_harvester/ui/static/brand/zyren-mark-2d.png" alt="ŽYREN AI Research Center Emblem" width="92" />

# ŽYREN AI Research Center

**Model-Agnostic Multi-Project Scientific Research Platform & 24/7 Autonomous Multi-Modal Discovery Engine**

[![Release](https://img.shields.io/badge/Release-ZRC_v1.1_%7C_Harvester_v1.3-6366F1?style=for-the-badge)](pyproject.toml)
[![Tests](https://img.shields.io/badge/Pytest-92%2F92_Passing-10B981?style=for-the-badge&logo=pytest&logoColor=white)](tests/)
[![Benchmark](https://img.shields.io/badge/Benchmark-93.3%25_vs._60%25_Raw_AI-D97706?style=for-the-badge)](docs/benchmarks/zrc-3way-benchmark-dec-2026.md)
[![Runtime](https://img.shields.io/badge/Core_Engine-CPU--Only_%7C_0_GB_VRAM-0F172A?style=for-the-badge)](engine/zrc/)
[![Portability](https://img.shields.io/badge/Models_%26_IDEs-100%25_Agnostic-2EA043?style=for-the-badge)](AGENTS.md)
[![License](https://img.shields.io/badge/License-MIT-3B82F6?style=for-the-badge)](LICENSE)

*Turn any frontier AI agent into a rigorous, visually verified, compounding research partner — powered by physically isolated per-project knowledge bases, a 24/7 zero-cost literature/code/video harvester, and deterministic receipt-backed experiments.*

[Mission Control UI](#mission-control-ui) • [4-Way Benchmark](#4-way-quantitative-benchmark) • [Architecture](#unified-architecture) • [Quick Start](#quick-start) • [Documentation](#documentation-map)

</div>

---

## Mission Control UI

Both subsystems share the unified dark-blueprint **ŽYREN FRAME** interface (`http://127.0.0.1:8787`, zero CDN, offline-first FastAPI + SSE) with instant cross-project switching, dual-direction historical excavation, and full multi-modal feed inspection:

<table>
  <tr>
    <td width="50%" align="center">
      <img src="docs/assets/mission-control-live.png" alt="ŽYREN AI Research Center — Mission Control Live Status" width="100%" />
      <sub><b>Mission Control — Live Status &amp; Dual-Direction Drill</b><br/>Project switcher, real-time backfill depth, 16/16 source health &amp; 24/7 auto-sync</sub>
    </td>
    <td width="50%" align="center">
      <img src="docs/assets/mission-control-feed.png" alt="ŽYREN AI Research Center — Multi-Modal Research Feed" width="100%" />
      <sub><b>Multi-Modal Research Feed</b><br/>Unified library across Papers, Code, Videos &amp; Articles with relevance scoring &amp; topic isolation</sub>
    </td>
  </tr>
</table>

---

## Executive Overview

**ŽYREN AI Research Center (`ZRC v1.1` + `ŽYREN Harvester v1.3`)** is a deterministic, open-standard **Scientific Research Operating System** packaged as a single unified **`uv` Workspace Monorepo** combining two cleanly bounded engines:

1. **ZRC Core Harness (`engine/zrc`)** — A pure CPU-only (`0 GB VRAM`), zero-daemon scientific memory and verification harness: lossless arXiv LaTeX/PDF/PPTX/video/repo ingestion, canonical pixel-level visual equation inspection (`zrc zoom`), OWASP `ASI06:2026` Vault Hygiene Shield, hermetic `python -I` experiment execution with SHA-pinned immutable verifiers, blind cross-family critique bundles, and deterministic receipt-backed report rendering (`{{ledger:<run_ulid>.<metric>}}`).
2. **ŽYREN Harvester (`harvester/`)** — A 24/7, `$0`-cost, dual-direction (*Forward Watch + Backward Historical Drill*) autonomous discovery engine spanning **`12+` free academic, code, video, and community APIs** with configurable cross-encoder reranking/embeddings, content-first zero-star-bias GitHub README triage, Per-Pillar Deficit Round-Robin scheduling, non-destructive 3-tier (`CORE` | `ADJACENT` | `REJECT`) filtering with explicit `scope_exclusions`, Schema v2 multi-topic isolation, and automatic typed promotion directly into each project's isolated `ZRC` vault.

Both subsystems share **one Git repository, one `uv.lock`, one `.venv`, and one `.env`**, while preserving **strict runtime crash isolation** (Harvester runs as an independent subprocess with `.harvester/harvester_state.db`) and **strict physical project isolation** (dedicated SQLite FTS5 database + Git MemFS vault per research field + shared SHA-256 content-addressed blobs).

---

## 4-Way Quantitative Benchmark

In an independently log-audited, strictly binary **15-point scientific & engineering benchmark** ([full forensic report](docs/benchmarks/zrc-3way-benchmark-dec-2026.md)) on identical underlying model weights (`gemini-4-neon-high`), **ŽYREN AI Research Center** outperformed stateless Raw AI + Live Web by **`+33.3` percentage points (`+55.6%` relative lift)** — unlocking pixel-verified PDF equations, 2026 primary-source math, measured paper benchmarks, and compounding local memory:

```mermaid
xychart-beta
    title "Locked 15-Point Strictly Binary Scientific Audit Score (%)"
    x-axis ["R1: Local-Only", "R2: Raw AI + Web", "R3: ZRC Hybrid", "R4: ZRC + /boost"]
    y-axis "Verified Audit Score (%)" 0 --> 100
    bar [33.3, 60.0, 93.3, 93.3]
```

| Rank | Workflow *(Identical Model Weights)* | Technical (`A1–A10`) | Verification & Memory (`B1–B5`) | Binary Score | Lift vs. Raw AI | Runtime & Token Profile |
| :---: | :--- | :---: | :---: | :---: | :---: | :--- |
| **#1 (Tie)** | **`R3` — ZRC Full Hybrid (Single Agent)** | **`10 / 10`** | **`4 / 5`** | **`14 / 15` (`93.3%`)** | **`+33.3` pts** (`+55.6%`) | **`17.17 min`** · `100%` valid equations (`22/22`) · `3.29×` faster & `6.26×` fewer uncached tokens than `R4` |
| **#1 (Tie)** | **`R4` — ZRC Full Hybrid + `/boost` (Scaled Vault)** | **`10 / 10`** | **`4 / 5`** | **`14 / 15` (`93.3%`)** | **`+33.3` pts** (`+55.6%`) | `56.53 min` · `25` zoomed PDFs (`86` pages) · `22` `2024–2026` works · `23/23` live GitHub repos |
| **#3** | **`R2` — Stateless Raw AI + Live Web** | `7 / 10` | `2 / 5` | **`9 / 15` (`60.0%`)** | Baseline | `2.85 min` · `0` visually verified PDFs · `0` `2026` verified equations · `0` persisted artifacts |
| **#4** | **`R1` — Offline Local Vault Only** *(no web)* | `3 / 10` | `2 / 5` | **`5 / 15` (`33.3%`)** | `-26.7` pts | `4.85 min` · bounded by pre-populated offline snapshot |

---

## Unified Architecture

```mermaid
flowchart TB
    U["Human Researcher<br/>Natural Language Chat (Zero-CMD) or Mission Control Web UI"] --> A
    U --> UI["ŽYREN FRAME Mission Control UI (127.0.0.1:8787)<br/>Navbar Project Switcher · Live Status · Research Feed · Schedule"]

    subgraph A["Any Frontier Model & Any IDE / Host (100% Swappable)"]
        M["Antigravity · Claude Code · OpenCode · Codex · Cursor · Custom API"]
    end

    subgraph HARV["ŽYREN Harvester v1.3 (uv Workspace Member · Independent Subprocess)"]
        H1["3 Concurrent Discovery Specialists (12+ Free Multi-Modal Sources)<br/>arXiv · OpenAlex · HF Papers/Hub · OpenReview · Crossref<br/>YouTube Search + oEmbed · media.ccc · PeerTube · GitHub · HN · SE · Lobste.rs"]
        H2["NVIDIA NIM Gateway (SQLite Leases <=30 RPM · Rerank + Embed)<br/>Schema v2 Topic-Scoped Dedup & Durable WAL Queue (.harvester/)"]
        H1 --> H2
    end

    UI <-->|"Read-Only WAL + SSE · Auto-Syncs Active Project"| H2
    H2 -->|"Typed --auto-promote (--project slug)"| CORE
    A -->|"Byte-Immutable AGENTS.md (<2KB) · Zero-CMD Auto-Routing"| CORE

    subgraph CORE["ZRC v1.1 Deterministic Core (100% CPU-Only · Zero Daemons)"]
        P["Physical Multi-Project Isolation<br/>.zrc/projects/&lt;slug&gt;/zrc_index.db (Pure Localized BM25 IDF)<br/>vault/projects/&lt;slug&gt;/ (ANCHOR_SPEC, LESSONS, DEAD_ENDS, Ledger)<br/>Opt-In Federated Search (--all-projects via RRF k=60)"]
        CAS["Shared SHA-256 CAS Blobs (.zrc/blobs/)<br/>Lossless arXiv LaTeX · PDF · PPTX (OMML) · Video · Repos<br/>Ref-Counted Purge & Canonical Lazy Zoom (PyMuPDF / ffmpeg)"]
        E["Hermetic Runner (python -I) · OWASP ASI06:2026 Hygiene Shield<br/>Pre-Registered Predicates · 4-Panel Visual Eval · Blind Critique"]
    end

    CORE --> D["Swappable Scientific Domain Packs<br/>Pack #1: Path Tracing & Neural Rendering (domains/)<br/>Drop in a new folder to target any scientific discipline"]
```

---

## Why This Architecture Beats Rejected Alternatives

| Architecture Pattern | Verdict | Root Scientific & Engineering Reason |
| :--- | :---: | :--- |
| **Fine-Tuning / QLoRA (`7B–14B` on Colab)** | ❌ Rejected | Hard reasoning ceiling, elevated hallucination on injected facts (*EMNLP 2024*), math/code degradation under LoRA (*TMLR 2024*), and catastrophic forgetting. |
| **Pure `1M`-Token Context Stuffing** | ❌ Rejected | Severe reasoning decay from **Context Rot** (*Chroma*) and distracting passages (*LDAR — ICLR 2026*), plus steep uncached token bills. |
| **Monolithic `10-MCP / 3-Sidecar` Vendor Stack** | ❌ Rejected | Heavy host lock-in, `20–40 GB RAM` & `12–24 GB VRAM` footprint, diminishing returns from tool bloat, and brittle proprietary hooks. |
| **Single Shared Global Index Across Fields** | ❌ Rejected | Cross-domain **BM25 IDF collapse** in SQLite FTS5, post-filter top-K starvation, WAL write contention, and cross-project memory bleed (`ANCHOR_SPEC` / `LESSONS`). |
| **Zero-Human Fully Autonomous AI Scientist** | ❌ Rejected | Documented `2%–18%` Orthogonal Novelty deficit (`ONS` — *arXiv:2610.17439*) and `68%` confirmation-bias rate ignoring contradicting evidence (*arXiv:2604.18805*). |
| **`ŽYREN AI Research Center` (`ZRC v1.1 + Harvester v1.3`)** | ✅ **Adopted** | **Zero-CMD conversational routing**, physical DB-per-project + Vault-per-project isolation, shared SHA-256 CAS with ref-counted purge, opt-in RRF (`k=60`) federation, pixel-verified `zrc zoom`, SHA-pinned verifiers, and `0 GB VRAM` portability. |

---

## Key Capabilities & Engineering Guarantees

- **Zero-CMD Conversational Project Routing:** Just talk naturally inside **Antigravity**, **Claude Code**, **OpenCode**, **Cursor**, or **Codex** (*"Start a new project on agentic AI systems"* or *"Resume where we left off"*). The byte-immutable root protocol (`AGENTS.md`, `1,924` bytes `< 2 KB`) and `.agents/skills/` automatically run `zrc status`, create/switch isolated projects, search local + live online sources, and archive every artifact silently.
- **Physical Multi-Project Isolation + Shared CAS:** Every research domain gets its own SQLite FTS5 index (`.zrc/projects/<slug>/zrc_index.db`) and Git MemFS vault (`vault/projects/<slug>/`) so BM25 IDF statistics and lessons never pollute across disciplines — while shared binary PDFs/LaTeX/videos deduplicate automatically via content-addressed SHA-256 blobs (`.zrc/blobs/`). Cross-project discovery remains 1 flag away (`--all-projects` using Reciprocal Rank Fusion `k=60`).
- **Canonical Visual Verification (`zrc zoom`):** Because automated PDF parsers score poorly on complex display equations, `zrc zoom` renders exact PDF pages, bounding boxes, slide figures, and video keyframes to deduplicated canonical WebP images so vision-capable models inspect the true pixels before citing a single formula.
- **Immutable Verifiers & Receipt-Backed Reports:** `domains/*/verifiers/`, `eval.py`, and `ledger/runs/` are SHA-256 pinned and guard-hook protected. Every experiment runs hermetically (`python -I`), emits a signed JSON receipt + 4-panel visual diagnostic contact sheet, undergoes clean-slate blind critique (`zrc critique --bundle-only`), and expands metrics deterministically into Markdown via `{{ledger:<run_ulid>.<metric>}}` — eliminating hand-typed numbers forever.
- **OWASP `ASI06:2026` Vault Hygiene Shield:** Built-in prompt-injection & dirty-ingest quarantine (`zrc sanitize`) keeps external web/paper content cleanly separated from trusted agent instructions.
- **24/7 Dual-Direction Multi-Modal Harvester & Zero-Star-Bias Quality Gates:** Continuously monitors brand-new drops (*Forward Watch*) while excavating literature back to any target year (`1970–2026`, *Backward Drill*) across **arXiv, OpenAlex, Hugging Face Papers & Hub, OpenReview v2, Crossref, GitHub, YouTube Search/oEmbed, media.ccc, PeerTube, Hacker News, Stack Exchange, Lobste.rs, and Engineering RSS** — with zero paid tiers. Enforces **Per-Pillar Deficit Round-Robin** scheduling (so high-volume pillars never starve rare ones), **content-first GitHub quality filtering** (`fork:false`, `size > 0`, pre-triage README inspection, and `>= 0.92` verbatim clone dedup with zero star-count bias), **OpenReview submission-only** & **truthful cross-modal video reranking** guards, cross-source paper exact-title dedup (`ids.arxiv` + `DROP_TIER3_TITLE`), and **3-tier non-destructive triage (`CORE` | `ADJACENT` | `REJECT`)** backed by topic `scope_exclusions` and a live Mission Control tier filter.

---

## Live Verified Production Scale (December 2026)

- **Unified Automated Test Suite (`92 / 92` Passing):** `40` ZRC Core tests (Multi-Project Isolation, `zrc status` session resume, canonical `zrc zoom` cache dedup, OWASP `ASI06:2026` Hygiene Shield, Gate 0 physics/visual eval, and Git worktree ratchet loop) + `52` ŽYREN Harvester tests (Schema v2 isolation, rate-limited gateway, content-first zero-star-bias GitHub/README clone guards, Per-Pillar Deficit Round-Robin, 3-tier triage isolation, OpenReview/OpenAlex/cross-modal integrity, Mission Control API, and two-project E2E promotion).
- **Verified Real-World Workload (`path-tracing-neural-rendering`):**
  - **ZRC Core Index:** **`5,806+` clean multi-modal sources**, **`31,940+` FTS5 chunks**, **`25,209+` ToC nodes**, `AGENTS.md = 1,924 bytes (< 2 KB)`, `Gate 0 = SUPPORTED`.
  - **ŽYREN Harvester Audited Archive:** **`6,763` surviving verified references** cleanly partitioned into **`5,731` `CORE`** (`3,353` code, `1,840` papers, `394` videos, `144` articles — preserving **`1,744` original `0–2`-star GitHub repos**) + **`1,032` `ADJACENT`** (non-destructively isolated from Core Vault promotion), **`16 / 16` sources online**, `PRAGMA integrity_check = ok`.

---

## Quick Start

### 1. Clone & Install Everything (`uv` Workspace)
Requires **Python `3.12` or `3.13`**, **[`uv`](https://docs.astral.sh/uv/)**, and optionally **Node.js `>= 22`** (or **Deno `>= 2.3`**) for `yt-dlp` YouTube extraction.

```bash
git clone https://github.com/MONaser04/zyren-ai-research-center.git
cd zyren-ai-research-center

# Install BOTH ZRC Core + ŽYREN Harvester + dev test suite in one shared .venv
uv sync --all-packages --extra dev

# (Or install lightweight ZRC Core only, without Harvester web/video deps)
uv sync
```

### 2. Configure Free API Keys *(Optional — For 24/7 Harvester)*
```bash
cp .env.example .env
# Add free NVIDIA_API_KEY (build.nvidia.com, 40 RPM free tier, no card)
# Recommended free keys (no card): OPENALEX_API_KEY, GITHUB_TOKEN
```

### 3. Launch Mission Control UI or Talk Directly to Your AI Agent
- **Zero-CMD Agent Workflow:** Open the repo in **Antigravity**, **Claude Code**, **OpenCode**, **Cursor**, or **Codex** and speak naturally. `AGENTS.md` + `.agents/skills/` handle routing, searching, zooming, ingesting, and status resume automatically.
- **One-Click Windows Mission Control Launcher:** Double-click **[`start-harvester.bat`](start-harvester.bat)** to launch the **ŽYREN FRAME** dashboard at `http://127.0.0.1:8787`. Switching or creating a topic in the top navbar automatically provisions and activates the matching isolated `ZRC v1.1` project.

### 4. Direct CLI Reference *(Automation & Power Users)*
```bash
# Instant session resume & health diagnostics (never prints API keys)
uv run zrc status
uv run zrc doctor
uv run --package zrc-harvester zrc-harvest doctor

# Multi-project isolation (Database-per-Project + Shared CAS)
uv run zrc project list
uv run zrc project create agentic-ai-systems --title "Agentic AI Systems" --use
uv run zrc project use path-tracing-neural-rendering

# Multi-modal ingest, isolated search & opt-in cross-project RRF federation
uv run zrc ingest auto path/to/paper_or_slides_or_folder
uv run zrc search "multiple importance sampling white furnace"
uv run zrc search "differentiable rendering agents" --all-projects

# Hermetic Gate 0 eval, blind cross-family critique, verified report & vault hygiene
uv run zrc eval --domain path-tracing-neural-rendering --hypothesis H-000 --suite smoke
uv run zrc critique <RUN_ULID> --bundle-only
uv run zrc render-report report_template.md -o verified_report.md
uv run zrc sanitize --fix

# Run Harvester UI or a single dual-direction cycle directly
uv run --package zrc-harvester zrc-harvest ui
uv run --package zrc-harvester zrc-harvest run --once --mode dual --topic path-tracing-neural-rendering --auto-promote

# Execute the full 92-test unified verification suite
uv run pytest -q
```

---

## Repository Structure

```text
zyren-ai-research-center/
├── AGENTS.md                        # Static root agent protocol (< 2 KB, zero-CMD auto-project routing)
├── pyproject.toml                   # Unified uv Workspace root (zrc core + member: harvester)
├── uv.lock                          # Single unified lockfile across both packages
├── start-harvester.bat              # One-click portable Windows launcher for Mission Control UI (127.0.0.1:8787)
├── .env.example                     # Secret-free API key template (copy to .env; strictly gitignored)
├── budget.yaml                      # Hard compute/wall-time/stall circuit breakers
├── opencode.jsonc                   # Portable OpenCode v2.3+ project permissions & verifier guards
├── LICENSE                          # MIT License
├── .agents/skills/                  # Portable agent skills (zrc-plan, zrc-research-sweep, zrc-experiment, zrc-review, zrc-harvester)
├── adapters/                        # Host adapters & UTF-8-safe verifier guard hooks
├── engine/zrc/                      # ZRC v1.1 CPU-only core engine (CLI, isolated projects, status, FTS5, CAS, zoom, hygiene, runner, critic)
├── domains/                         # Swappable scientific domain packs (Pack #1: path-tracing-neural-rendering)
├── harvester/                       # ŽYREN Harvester v1.3 uv Workspace member package
│   ├── pyproject.toml               # Harvester package dependencies & zrc-harvest entrypoint
│   ├── models.yaml                  # Locked NVIDIA NIM roles, Platt calibration & rate limits
│   ├── topics/                      # Per-topic research briefs & query configurations
│   ├── src/zrc_harvester/           # Async multi-source agents, NIM gateway, Schema v2 store, dedup, ZRC bridge & Mission Control UI
│   └── tests/                       # 52 Harvester unit, quality-guard, isolation & E2E tests
├── vault/projects/<slug>/           # Per-project Git MemFS memory (ANCHOR_SPEC, LESSONS, DEAD_ENDS, ledger/runs)
├── tests/                           # 40 ZRC core unit, status, isolation, hygiene & ratchet tests
├── docs/                            # Complete architecture specs, SOTA surveys, red-team audits, benchmarks & visual assets
└── scripts/                         # Optional cross-host wrapper docs
```

*(Runtime state directories `.zrc/`, `.harvester/`, `harvest/`, `.venv/`, and `.env` are strictly gitignored.)*

---

## Documentation Map

| Document | Scope & Purpose |
| :--- | :--- |
| [01 — Conversation Synthesis](docs/research-center/01-conversation-synthesis.md) | Research motivation, requirement evolution, and core design decisions. |
| [02 — Prior Architecture Audit & Rejected Designs](docs/research-center/02-gemini-architecture-audit.md) | Evidence-backed critique of vendor-locked proposals and rejected-architectures ledger. |
| [03 — State of the Art Survey (December 2026)](docs/research-center/03-sota-research-dec-2026.md) | Survey of 2025–2026 autonomous discovery systems, agent scaling laws, Git memory, multimodal retrieval, and verification tooling. |
| [04 — Multi-Round Red-Team Self-Critique](docs/research-center/04-red-team-self-critique.md) | Full record of adversarial internal & external reviews (`12` design flaws + counter-audit resolutions). |
| [05 — Final Architecture Specification (`ZRC`)](docs/research-center/05-final-architecture.md) | Seven architectural laws, four modular layers, portability guarantees, and Domain Pack #1 contract. |
| [06 — Master Execution Plan](docs/research-center/06-execution-plan.md) | Phased implementation blueprint (`Phase 0A → Phase 2`) with schemas, hook contracts, and exit gates. |
| [07 — Multi-Project Isolation Plan (`ZRC v1.1`)](docs/research-center/07-multi-project-isolation-plan.md) | Shared CAS + DB-per-Project + Vault-per-Project + RRF `k=60` federation architecture and zero-loss migration plan. |
| [08 — 4-Way Quantitative Benchmark (December 2026)](docs/benchmarks/zrc-3way-benchmark-dec-2026.md) | Auditable forensic 15-point comparison across `R1`, `R2`, `R3`, and `R4` with full latency & token telemetry. |
| [ŽYREN Harvester Subsystem Docs (`v1.3`)](docs/harvester/README.md) | Full architecture, `12+` free source integrations, NVIDIA NIM gateway, Schema v2 isolation, and Mission Control UI guide ([Package README](harvester/README.md)). |
| [Verified References (December 2026)](docs/research-center/references.md) | Categorized bibliography of peer-reviewed papers, official vendor docs, benchmarks, and 2026 security advisories (`CVEs`). |

---

## ŽYREN Ecosystem

- **[ŽYREN AI Research Center](https://github.com/MONaser04/zyren-ai-research-center)** *(this repo)* — Multi-project scientific research harness & 24/7 autonomous literature/code/video harvester.
- **[ŽYREN AI Companion](https://github.com/MONaser04/zyren-ai-companion)** — Sovereign lifelong AI companion & permanent cross-device/cross-IDE memory (`$0/mo` on Cloudflare Workers + D1 + Remote MCP + Private PWA).

---

## License

Released under the [MIT License](LICENSE).
