<div align="center">

# Zyren Research Center (`ZRC v1.0`)

**A Model-Agnostic, Host-Portable, Domain-Pluggable Scientific Research & Verification Harness — Engineered to December 2026 SOTA**

[![Release](https://img.shields.io/badge/Release-ZRC%20v1.0-0A66C2?style=for-the-badge)]()
[![Portability](https://img.shields.io/badge/Model%20%26%20Host-100%25%20Agnostic-2EA043?style=for-the-badge)]()
[![Domain](https://img.shields.io/badge/Domain%20Pack%20%231-Path%20Tracing%20%26%20Neural%20Rendering-8A2BE2?style=for-the-badge)]()
[![Engine](https://img.shields.io/badge/Core%20Engine-CPU--Only%20%7C%200%20GB%20VRAM-111827?style=for-the-badge)]()
[![Evidence](https://img.shields.io/badge/Research%20Baseline-Dec%202026%20SOTA-D97706?style=for-the-badge)]()

</div>

---

## Executive Overview

**Zyren Research Center (`ZRC v1.0`)** is a lightweight, deterministic, open-standard **Scientific Research Harness** designed to turn frontier LLMs into disciplined research partners capable of tackling unsolved but solvable scientific and engineering problems — without fine-tuning or model weight updates.

Rather than locking research workflows into a single vendor API, IDE, or GPU-hungry infrastructure stack, `ZRC v1.0` separates **truth, memory, and deterministic verification** into a pure CPU-only local core (`Git + SQLite WAL/FTS5 + Stateless CLI`) while treating **models**, **host applications**, and **scientific domains** as swappable layers.

Its architecture is the result of three independent verification cycles completed in **December 2026**:
1. **Critical Audit of a Prior Deep-Research Architecture**: Identified severe context drift toward Google Antigravity / Gemini API lock-in, `LASAGNA`-violating bloat (`10` MCP servers + `3` daemons), and real schema/hook bugs against official Antigravity specifications.
2. **Independent December 2026 SOTA Survey**: Synthesized landmark 2025–2026 breakthroughs across autonomous discovery (`AlphaEvolve`, Karpathy's `autoresearch`, `ShinkaEvolve`, `SplatLab`, `Meta-Harness`), memory (`Letta Git MemFS`, `ACE/MCE`, `HEP`), multimodal retrieval (`LASAGNA`, `The Fusion Tax`, `pdf-parse-bench`, `PageIndex`), and open portability standards (`AGENTS.md` + `SKILL.md` + `MCP`).
3. **Multi-Round Adversarial Red-Teaming**: Subjected our own draft design to two hostile internal critics (*Hostile Architecture Critic* + *Skeptical Minimalist Architect*) followed by an external counter-critique and independent fact-checking — resolving `12` core architectural flaws and `6` operational edge cases (including PowerPoint `OMML` equation preservation, cross-platform Windows/Linux locking, zero-extra-billing blind cross-family review, and `UTF-8`-safe Antigravity hooks).

---

## Architecture at a Glance (`ZRC v1.0`)

```mermaid
flowchart LR
    H["Human Researcher<br/>Orthogonal Intuition (ONS)<br/>& Gate Approval"] --> A
    subgraph A["Any Frontier Model & Any Host (100% Swappable)"]
        M["Antigravity App / Claude Code<br/>Codex / Cursor / Headless API"]
    end
    A -->|"Immutable AGENTS.md (<2KB)<br/>+ Stateless zrc CLI"| C
    subgraph C["Portable Deterministic Core (100% CPU-Only — Zero Daemons)"]
        V["Git MemFS + SQLite WAL/FTS5<br/>ArXiv LaTeX + PDF + PPTX (OMML)<br/>Video + Vault Repos<br/>Lazy PyMuPDF/ffmpeg Zoom<br/>Conflict-Free Receipts (<ulid>.json)"]
        E["Hermetic Runner (python -I)<br/>Cross-Platform GPU Lock (filelock)<br/>Deterministic Predicates & Stall Breaker<br/>Blind Cross-Family Critique (--bundle-only | --api)<br/>budget.yaml Circuit Breakers"]
    end
    C --> D["Swappable Domain Pack<br/>Pack #1: Path Tracing & Neural Rendering<br/>(Gate 0 + Dev/Sealed Suites + 4-Panel Visual Eval)<br/>Swap one folder to switch scientific fields"]
```

---

## Why `ZRC v1.0` Beats Rejected Alternatives

| Architecture | Verdict | Root Scientific & Engineering Reason |
| :--- | :---: | :--- |
| **Fine-Tuning / QLoRA (`7B–14B` on `15–24 GB` Colab)** | ❌ Rejected | Hard reasoning ceiling, increased hallucination on injected knowledge (*EMNLP 2024*), documented `LoRA` degradation in math & code (*TMLR 2024*), catastrophic forgetting. |
| **Pure `1M` Long-Context Stuffing** | ❌ Rejected | Severe reasoning degradation from `Context Rot` (*Chroma*) and distracting passages (`LDAR` — *ICLR 2026*), plus high token cost under cache misses. |
| **Monolithic `10-MCP / 3-Sidecar` Antigravity-Locked Stack** | ❌ Rejected | Heavy vendor/host lock-in (`Gemini File Search/Slicing`, proprietary slash workflows), `20–40 GB RAM` & `12–24 GB VRAM` overhead, `LASAGNA` diminishing returns, and broken `hooks.json` schema. |
| **Zero-Human Fully Autonomous AI Scientist** | ❌ Rejected | Documented `2%–18%` Orthogonal Novelty deficit (`ONS` — *arXiv:2610.17439*) and `68%` confirmation-bias rate ignoring contradicting evidence (*arXiv:2604.18805*). |
| **`ZRC v1.0` (CPU Core + Git MemFS + Swappable Domain Packs)** | ✅ **Adopted** | **100% model-, host-, and domain-agnostic**, `0 GB VRAM` core, full multimodal support (`arXiv LaTeX`, `PDF`, `PPTX OMML`, `Video`, `Repos`), visual render diagnostics, zero-extra-cost blind cross-family critique, and ablation-gated scaling. |

---

## Quick Start

```bash
# 1. Install core CPU-only environment (Python 3.12 via uv)
uv sync --extra dev

# 2. Verify environment, SQLite FTS5, isolation, and compute profile
uv run zrc doctor

# 3. Ingest papers, slides, videos, or reference code repositories
uv run zrc ingest pdf path/to/paper.pdf --title "Paper Title"
uv run zrc ingest pptx path/to/lecture.pptx --title "SIGGRAPH Course"
uv run zrc ingest video path/to/talk.mp4 --transcript path/to/talk.srt
uv run zrc ingest repo https://github.com/org/reference-repo

# 4. Search across papers, slides, transcripts, repos, and vault memory
uv run zrc search "multiple importance sampling white furnace"

# 5. Run Gate 0 baseline evaluation with 4-panel visual diagnostic contact sheet
uv run zrc eval --domain path-tracing-neural-rendering --hypothesis H-000 --suite smoke

# 6. Prepare zero-extra-cost blind cross-family critique bundle
uv run zrc critique <RUN_ULID> --bundle-only

# 7. Render hallucination-free report with machine-verified metrics
uv run zrc render-report report_template.md -o verified_report.md

# 8. Audit & sanitize vault hygiene (OWASP ASI06:2026 anti-pollution shield)
uv run zrc sanitize          # dry-run audit
uv run zrc sanitize --fix    # quarantine & purge polluted artifacts + rebuild FTS5
```

---

## Documentation Map

All research, critical audits, red-team records, architectural specifications, verified references, and the phased execution plan are organized cleanly inside [`docs/`](docs/):

| Document | Scope & Purpose |
| :--- | :--- |
| [01 — Conversation Synthesis](docs/01-conversation-synthesis.md) | Structured synthesis of the original research motivation, requirement evolution, and what was retained vs. redesigned from the initial exploration. |
| [02 — Prior Architecture Audit & Rejected Designs](docs/02-gemini-architecture-audit.md) | Objective, evidence-backed critique of the prior Gemini deep-research proposal, concrete first-party Antigravity schema errors, and full rejected-architectures ledger. |
| [03 — State of the Art Survey (December 2026)](docs/03-sota-research-dec-2026.md) | Comprehensive survey of 2025–2026 autonomous discovery systems, agent scaling laws, Git-backed memory, multimodal retrieval, open standards, and graphics verification tooling. |
| [04 — Multi-Round Red-Team Self-Critique](docs/04-red-team-self-critique.md) | Transparent record of all adversarial review rounds against our own architecture (`12` Round-1 design flaws + Round-2/3 counter-audit resolutions) that shaped `ZRC v1.0`. |
| [05 — Final Architecture Specification (`ZRC v1.0`)](docs/05-final-architecture.md) | Complete blueprint of the seven architectural laws, four modular layers, portability guarantees, Domain Pack #1 (`Path Tracing & Neural Rendering`), and domain-switching contract. |
| [06 — Master Execution Plan](docs/06-execution-plan.md) | Zero-ambiguity phased implementation plan (`Phase 0A → Phase 0B → Phase 1 → Phase 2`) with exact file trees, JSON/YAML contracts, hook schemas, and exit gates. |
| [07 — 3-Way Quantitative Benchmark (December 2026)](docs/benchmarks/zrc-3way-benchmark-dec-2026.md) | Auditable forensic 15-point binary comparison (`ZRC Full Hybrid` `14/15` [`93.3%`] vs. `Stateless Raw AI + Web` `9/15` [`60.0%`] vs. `ZRC Local-Only` `5/15` [`33.3%`]; **`12/13` [`92.3%`] vs. `9/13` [`69.2%`]** on pure output quality & reliability). |
| [Verified References (December 2026)](docs/references.md) | Categorized bibliography of peer-reviewed papers, arXiv preprints, official vendor documentation, benchmarks, and 2026 security advisories (`CVEs`) with verification status. |

---

## Live Verified Status (December 2026)

- **Core Harness (`ZRC v1.0` on `main`):** `29/29` automated tests passing (`0` failures, including `6` adversarial Vault Hygiene Shield tests), `zrc doctor = OK` (`hygiene = CLEAN`), SQLite WAL `PRAGMA integrity_check = ok`, `1,140+` multi-modal sources indexed (`3,570+` FTS5 chunks, `3,220+` TOC nodes), and `0` leaked secrets.
- **Vault Hygiene & Anti-Pollution Shield (`OWASP ASI06:2026`):** 5-layer deterministic ingestion firewall (`engine/zrc/storage/hygiene.py`) enforcing ISO 32000-1 `%PDF-` magic-byte checks, SSRF blocking, automatic PDF-URL routing (`zrc ingest web` → `ingest_pdf`), null-byte / `U+FFFD` / bot-wall rejection, Unicode smuggling stripping & indirect prompt-injection taint tagging (`SUSPECT_PROMPT_INJECTION`), hard FTS5 chunk ceilings, recoverable `.zrc/quarantine/` isolation, and `zrc sanitize` / `zrc purge` commands.
- **Proven Research Advantage:** In our independently audited benchmark ([`docs/benchmarks/zrc-3way-benchmark-dec-2026.md`](docs/benchmarks/zrc-3way-benchmark-dec-2026.md)), `ZRC` outperformed standalone Raw AI by **`+33.3` percentage points** (`+55.6%` relative lift overall; **`+23.1` pts / `+33.3%` relative** on pure output quality & reliability alone) using `50%` fewer web searches (`12` vs. `24`) while visually verifying `28` PDF equation pages via `zrc zoom` and permanently archiving `18` primary full-text artifacts.

---

## Subsystems

- **[ŽYREN Harvester (`v1.1.0`) — 24/7 Dual-Direction Autonomous Research Harvester & Mission Control](docs/harvester/README.md):** Built, end-to-end audited (`25/25` Harvester tests + `29/29` ZRC core tests passing), and GitHub-ready on dedicated branch `harvester` inside an isolated `git worktree`. Features **100% Free Multi-Modal Discovery across 12+ Sources** (*Papers*: `arXiv`, `OpenAlex`, `Hugging Face Papers`, `OpenReview v2`, `Crossref Polite`; *Videos*: Topic-Driven `YouTube Search` via `yt-dlp` flat-playlist with exact `publishDate` enrichment & split caption/search circuit breakers, Cross-Modal `YouTube oEmbed` link promotion, `media.ccc.de`, `PeerTube`, `YouTube RSS`; *Code & Models*: `GitHub`, `Hugging Face Hub` Models/Spaces; *Communities & Web*: `Hacker News`, `Stack Exchange v2.3`, `Lobste.rs`, `Blogs RSS`, optional free `Tavily`), **Dual-Direction Discovery** (*Forward Watch* + modality-balanced *Backward Historical Drill* to `2018`), a **Modality-Stratified Durable SQLite WAL Queue** (zero dropped items, zero video starvation, `%PDF-` magic-byte guard, per-item crash recovery), locked **NVIDIA Nemotron 3.5** models (`Super-VL-120B` at `reasoning_effort="high"`, calibrated `Rerank-8B -> 1B`, `Embed-8B -> 1B`) guarded by a cross-process `30 RPM / 3 concurrent` gateway, automatic promotion (`--auto-promote`) into `ZRC v1.0`, one-click portable Windows launcher (`start-harvester.bat`), and a **ŽYREN FRAME**-branded local Mission Control Web UI (`http://127.0.0.1:8787`) featuring an uncapped full-library `Research Feed` (`total_feed_items`), `Pending Sync` tracking, and lightweight `10–90`/page pagination.

---

## Summary

**Zyren Research Center (`ZRC v1.0`)** transforms frontier LLMs from single-shot chat assistants into a **portable, verifiable, visual-diagnostic scientific laboratory**. Every component is grounded in verified December 2026 research, battle-tested through multi-round adversarial review, and engineered to run cleanly across models, operating systems, hosts, and future scientific domains.
