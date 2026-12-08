<div align="center">

# Zyren Research Center (`ZRC v1.1`) + ŽYREN Harvester (`v1.3`)

**A Unified, Model-Agnostic, Multi-Project Isolated Scientific Research Harness & 24/7 Autonomous Multi-Modal Discovery Engine — Engineered to December 2026 SOTA**

[![Release](https://img.shields.io/badge/Release-ZRC%20v1.1%20%7C%20Harvester%20v1.3-0A66C2?style=for-the-badge)]()
[![Architecture](https://img.shields.io/badge/Monorepo-uv%20Workspace%20%7C%20DB--per--Project-6366F1?style=for-the-badge)]()
[![Portability](https://img.shields.io/badge/Model%20%26%20Host-100%25%20Agnostic-2EA043?style=for-the-badge)]()
[![Engine](https://img.shields.io/badge/Core%20Engine-CPU--Only%20%7C%200%20GB%20VRAM-111827?style=for-the-badge)]()
[![Tests](https://img.shields.io/badge/Tests-83%2F83%20Passing%20(38%20Core%20%2B%2045%20Harvester)-10B981?style=for-the-badge)]()
[![Benchmark](https://img.shields.io/badge/Benchmark-14%2F15%20(93.3%25)%20vs.%2060%25%20Raw%20AI-D97706?style=for-the-badge)]()

</div>

---

## Executive Overview

**Zyren Research Center (`ZRC v1.1`)** is a lightweight, deterministic, open-standard **Multi-Project Scientific Research Platform** built as a single unified **`uv` Workspace Monorepo** combining two modular, cleanly bounded subsystems:

1. **ZRC Core Harness (`engine/zrc`)** — A pure CPU-only local scientific memory, multimodal ingestion, visual verification (`zrc zoom`), hermetic experiment runner (`python -I`), blind cross-family critique, and receipt-backed reporting engine that turns any frontier LLM into a disciplined research partner without fine-tuning.
2. **ŽYREN Harvester (`harvester/`)** — A 24/7, 100% free multi-source, dual-direction (*Forward Watch + Backward Historical Drill*) autonomous discovery engine across **`12+` academic, video, code, and community APIs** powered by **NVIDIA Nemotron 3.5** with a local **ŽYREN FRAME Mission Control Web UI (`http://127.0.0.1:8787`)** that automatically ranks, deduplicates, and promotes discoveries straight into each project's isolated `ZRC` vault.

Both subsystems share **one Git repository (`main`), one `uv.lock`, one `.venv`, and one `.env`**, while preserving **strict runtime process isolation** (Harvester runs as an independent subprocess/daemon with its own `.harvester/harvester_state.db` and promotes cleanly via the typed `zrc` CLI boundary) and **strict physical project isolation** (one SQLite FTS5 database and Git MemFS vault per research field + shared SHA-256 CAS blobs).

---

## Unified Architecture (`ZRC v1.1` + `ŽYREN Harvester v1.3`)

```mermaid
flowchart TB
    U["Human Researcher<br/>Conversational Chat (Zero-CMD) or Mission Control Web UI"] --> A
    U --> UI["ŽYREN FRAME Mission Control UI (127.0.0.1:8787)<br/>Navbar Project Switcher · Live Status · Research Feed · Schedule"]

    subgraph A["Any Frontier Model & Any Host (100% Swappable)"]
        M["Antigravity / Claude Code / Codex / Cursor / OpenCode / API"]
    end

    subgraph HARV["ŽYREN Harvester v1.3 (uv Workspace Member · Independent Subprocess)"]
        H1["3 Concurrent Discovery Specialists (12+ Free Sources)<br/>arXiv · OpenAlex · HF Papers/Hub · OpenReview · Crossref<br/>YouTube Search + oEmbed · media.ccc · PeerTube · GitHub · HN · SE · Lobste.rs"]
        H2["NVIDIA Nemotron 3.5 Gateway (<=30 RPM SQLite Leases)<br/>Schema v2 Topic-Scoped Dedup & Durable WAL Queue (.harvester/)"]
        H1 --> H2
    end

    UI <-->|"Read-Only WAL + SSE · Auto-Syncs Active Project"| H2
    H2 -->|"Typed --auto-promote (--project slug)"| CORE
    A -->|"Immutable AGENTS.md (<2KB) · Zero-CMD Auto-Project Routing"| CORE

    subgraph CORE["ZRC v1.1 Deterministic Core (100% CPU-Only · Zero Daemons)"]
        P["Physical Multi-Project Isolation<br/>.zrc/projects/&lt;slug&gt;/zrc_index.db (Pure Localized BM25 IDF)<br/>vault/projects/&lt;slug&gt;/ (ANCHOR_SPEC, LESSONS, DEAD_ENDS, Ledger)<br/>Opt-In Federated Search (--all-projects via RRF k=60)"]
        CAS["Shared SHA-256 CAS Blobs (.zrc/blobs/)<br/>Lossless arXiv LaTeX · PDF · PPTX (OMML) · Video · Repos<br/>Ref-Counted Purge & Canonical Lazy Zoom (PyMuPDF/ffmpeg)"]
        E["Hermetic Runner (python -I) · OWASP ASI06:2026 Hygiene Shield<br/>Deterministic Predicates · 4-Panel Visual Eval · Blind Critique"]
    end

    CORE --> D["Swappable Domain Packs<br/>Pack #1: Path Tracing & Neural Rendering (domains/)<br/>Add or swap a folder to target any scientific field"]
```

---

## Why This Architecture Beats Rejected Alternatives

| Architecture | Verdict | Root Scientific & Engineering Reason |
| :--- | :---: | :--- |
| **Fine-Tuning / QLoRA (`7B–14B` on `15–24 GB` Colab)** | ❌ Rejected | Hard reasoning ceiling, increased hallucination on injected knowledge (*EMNLP 2024*), documented `LoRA` degradation in math & code (*TMLR 2024*), catastrophic forgetting. |
| **Pure `1M` Long-Context Stuffing** | ❌ Rejected | Severe reasoning degradation from `Context Rot` (*Chroma*) and distracting passages (`LDAR` — *ICLR 2026*), plus high token cost under cache misses. |
| **Monolithic `10-MCP / 3-Sidecar` Vendor-Locked Stack** | ❌ Rejected | Heavy vendor/host lock-in, `20–40 GB RAM` & `12–24 GB VRAM` overhead, `LASAGNA` diminishing returns, and brittle hook schemas. |
| **Single Shared Global Index Across Multiple Fields** | ❌ Rejected | Cross-domain **BM25 IDF collapse** in SQLite FTS5, post-filter top-K starvation, WAL write contention, and cross-project memory bleed (`ANCHOR_SPEC.md` / `LESSONS.md`). |
| **Zero-Human Fully Autonomous AI Scientist** | ❌ Rejected | Documented `2%–18%` Orthogonal Novelty deficit (`ONS` — *arXiv:2610.17439*) and `68%` confirmation-bias rate ignoring contradicting evidence (*arXiv:2604.18805*). |
| **`ZRC v1.1 + Harvester v1.3` (`uv` Workspace Monorepo)** | ✅ **Adopted** | **One repo, one lockfile, one `.venv`**, physical DB-per-project + Vault-per-project isolation, shared SHA-256 CAS with ref-counted purge, opt-in RRF (`k=60`) federation, subprocess crash isolation, `0 GB VRAM` core, and **zero-CMD conversational project routing**. |

---

## Quick Start (One Repository, One Install)

### 1. Clone & Install Everything (`uv` Workspace)
Requires **Python `3.12` or `3.13`**, **[`uv`](https://docs.astral.sh/uv/)**, and **Node.js `>= 22`** (or **Deno `>= 2.3`**) for `yt-dlp` YouTube JS extraction.

```bash
# Install BOTH ZRC Core + ŽYREN Harvester + dev test suite in one shared .venv
uv sync --all-packages --extra dev

# (Optional: install lightweight ZRC Core only, without Harvester web/video deps)
uv sync
```

### 2. Configure Free API Keys (For 24/7 Harvester)
```bash
cp .env.example .env
# Add free NVIDIA_API_KEY (build.nvidia.com, 40 RPM free tier)
# Recommended free keys (no card): OPENALEX_API_KEY, GITHUB_TOKEN
```

### 3. Launch Mission Control UI or Talk Directly to Your AI Agent
- **Zero-CMD Conversational Workflow:** Open this repository in **Antigravity**, **Claude Code**, **Cursor**, **Codex**, or **OpenCode** and speak naturally (e.g. *"Start a new research project on agentic AI systems"* or *"Switch to my path tracing project and search ReSTIR GI"*). `AGENTS.md` and `.agents/skills/` automatically inspect `zrc project list`, create/switch isolated projects, search local + online sources, and archive every finding — without asking you to type CLI commands.
- **One-Click Windows Mission Control Launcher:** Double-click **[`start-harvester.bat`](start-harvester.bat)** in the repository root to open the **ŽYREN FRAME** dashboard at `http://127.0.0.1:8787`. Switching or creating a research topic in the navbar dropdown automatically provisions and activates the matching isolated `ZRC v1.1` project.

### 4. Direct CLI Reference (Optional / Automation)
```bash
# Health checks (never prints API keys)
uv run zrc doctor
uv run --package zrc-harvester zrc-harvest doctor

# Multi-project management (Database-per-Project + Shared CAS)
uv run zrc project list
uv run zrc project create agentic-ai-systems --title "Agentic AI Systems" --use
uv run zrc project use path-tracing-neural-rendering

# Ingest & search (strictly isolated by default; opt-in RRF cross-project federation)
uv run zrc ingest auto path/to/paper_or_slides_or_folder
uv run zrc search "multiple importance sampling white furnace"
uv run zrc search "differentiable rendering agents" --all-projects

# Run Gate 0 baseline, blind cross-family critique, verified report & vault hygiene
uv run zrc eval --domain path-tracing-neural-rendering --hypothesis H-000 --suite smoke
uv run zrc critique <RUN_ULID> --bundle-only
uv run zrc render-report report_template.md -o verified_report.md
uv run zrc sanitize --fix

# Run Harvester CLI directly (auto-detects unified ZRC root automatically)
uv run --package zrc-harvester zrc-harvest ui
uv run --package zrc-harvester zrc-harvest run --once --mode dual --topic path-tracing-neural-rendering --auto-promote

# Run ALL 83 automated tests across ZRC Core + Harvester in one command
uv run pytest -q
```

---

## Repository Structure (Clean Unified Monorepo)

```text
zyren-research-center/
├── AGENTS.md                        # Static root agent protocol (< 2 KB, zero-CMD auto-project routing)
├── pyproject.toml                   # Unified uv Workspace root (zrc core + member: harvester)
├── uv.lock                          # Single unified lockfile across both packages
├── start-harvester.bat              # One-click portable Windows launcher for Mission Control UI (127.0.0.1:8787)
├── .env.example                     # Secret-free API key template (copy to .env; strictly gitignored)
├── budget.yaml                      # Hard compute/wall-time/stall circuit breakers
├── opencode.jsonc                   # Portable OpenCode v2.3+ project permissions & verifier guards
├── .agents/skills/                  # Portable agent skills (zrc-plan, zrc-research-sweep, zrc-experiment, zrc-review, zrc-harvester)
├── adapters/                        # Host adapters & UTF-8-safe verifier guard hooks (Antigravity, etc.)
├── engine/zrc/                      # ZRC v1.1 CPU-only core engine (CLI, isolated projects, FTS5, CAS, zoom, hygiene, runner, critic)
├── domains/                         # Swappable scientific domain packs (Pack #1: path-tracing-neural-rendering)
├── harvester/                       # ŽYREN Harvester v1.3 uv Workspace member package
│   ├── pyproject.toml               # Harvester package dependencies & zrc-harvest entrypoint
│   ├── models.yaml                  # Locked NVIDIA Nemotron 3.5 roles, Platt calibration & rate limits
│   ├── topics/                      # Per-topic research briefs & cached weekly query plans
│   ├── src/zrc_harvester/           # Async multi-source agents, NIM gateway, Schema v2 store, dedup, ZRC bridge & Mission Control UI
│   └── tests/                       # 45 Harvester unit, isolation & E2E tests
├── vault/projects/<slug>/           # Per-project Git MemFS memory (ANCHOR_SPEC, LESSONS, DEAD_ENDS, ledger/runs, sources.lock.json)
├── tests/                           # 38 ZRC core unit, isolation, hygiene & ratchet tests
├── docs/                            # Complete architecture specs, SOTA surveys, red-team audits, plans & 4-way benchmark
└── scripts/                         # Optional cross-host wrapper docs (OpenCode skill)
```

*(Runtime directories `.zrc/`, `.harvester/`, `harvest/`, `.venv/`, and `.env` are strictly gitignored.)*

---

## Live Verified Status (December 2026)

- **Unified Test Suite (`83/83` Passing in One Command):** **`38/38`** ZRC Core tests (including `8` Multi-Project Isolation tests, canonical `zrc zoom` cache deduplication, and `6` OWASP `ASI06:2026` Vault Hygiene Shield tests) + **`45/45`** ŽYREN Harvester tests (including `7` Multi-Topic Isolation & real two-project E2E promotion tests) — **`0` failures**.
- **Zero-Loss Live Production State Verified:**
  - **ZRC `v1.1` Isolated Project (`path-tracing-neural-rendering`):** **`2,369` clean multi-modal sources, `17,936` FTS5 chunks, `12,242` ToC nodes**, `zrc doctor = OK`, `hygiene = CLEAN`, `missing_blob_count = 0`, `agents_md_bytes = 1,934` (`< 2 KB`).
  - **ŽYREN Harvester `v1.3` (`Schema v2` SQLite WAL):** **`3,512` tracked items, `2,305` promoted/committed items visible in Mission Control, `2,305` embedding vectors, `267` runs, `168` crawl cursors (`81%` historical backfill depth to `2018-01-01`), `254` harvest manifests**, `PRAGMA integrity_check = ok`, `zrc-harvest doctor = OK`.
- **Proven 4-Way Research Advantage:** In our independently audited 4-way benchmark ([`docs/benchmarks/zrc-3way-benchmark-dec-2026.md`](docs/benchmarks/zrc-3way-benchmark-dec-2026.md)), both `ZRC` Full Hybrid workflows (`R3` single-agent & `R4` `/boost`) tied for #1 at **`14/15` (`93.3%`)**, outperforming standalone Raw AI (`R2`, `60.0%`) by **`+33.3` percentage points (`+55.6%` relative lift)**. Single-agent `R3` won precision (`100%` equation purity, `3.29×` faster, `6.26×` fewer uncached tokens), while `/boost` + scaled vault `R4` won exhaustive breadth (`25` zoomed PDFs, `22` `2024–2026` works, `23/23` live GitHub repos).

---

## Documentation Map

| Document | Scope & Purpose |
| :--- | :--- |
| [01 — Conversation Synthesis](docs/01-conversation-synthesis.md) | Original research motivation, requirement evolution, and core design decisions. |
| [02 — Prior Architecture Audit & Rejected Designs](docs/02-gemini-architecture-audit.md) | Evidence-backed critique of prior vendor-locked proposals and rejected-architectures ledger. |
| [03 — State of the Art Survey (December 2026)](docs/03-sota-research-dec-2026.md) | Comprehensive survey of 2025–2026 autonomous discovery systems, agent scaling laws, Git memory, multimodal retrieval, and verification tooling. |
| [04 — Multi-Round Red-Team Self-Critique](docs/04-red-team-self-critique.md) | Full record of adversarial internal & external reviews (`12` Round-1 design flaws + counter-audit resolutions). |
| [05 — Final Architecture Specification (`ZRC`)](docs/05-final-architecture.md) | Seven architectural laws, four modular layers, portability guarantees, and Domain Pack #1 contract. |
| [06 — Master Execution Plan](docs/06-execution-plan.md) | Phased implementation blueprint (`Phase 0A → Phase 2`) with schemas, hook contracts, and exit gates. |
| [07 — Multi-Project Isolation Plan (`ZRC v1.1`)](docs/07-multi-project-isolation-plan.md) | Shared CAS + DB-per-Project + Vault-per-Project + RRF `k=60` federation architecture and zero-loss migration plan. |
| [08 — 4-Way Quantitative Benchmark (December 2026)](docs/benchmarks/zrc-3way-benchmark-dec-2026.md) | Auditable forensic 15-point comparison across `R1`, `R2`, `R3`, and `R4` with full latency & token telemetry. |
| [ŽYREN Harvester Subsystem Docs (`v1.3`)](docs/harvester/README.md) | Full architecture, `12+` free source integrations, NVIDIA Nemotron 3.5 gateway, Schema v2 isolation, and Mission Control UI guide ([Harvester Package README](harvester/README.md)). |
| [Verified References (December 2026)](docs/references.md) | Categorized bibliography of peer-reviewed papers, official vendor docs, benchmarks, and 2026 security advisories (`CVEs`). |

---

## Summary

**Zyren Research Center (`ZRC v1.1`) + ŽYREN Harvester (`v1.3`)** unifies autonomous 24/7 literature/code/video harvesting with a portable, multi-project isolated, visually verified scientific research harness inside **one clean `uv` Workspace repository**. Grounded in verified December 2026 SOTA research and backed by **`83/83` passing tests**, it scales cleanly across concurrent scientific fields, frontier models, hosts, and operating systems.
