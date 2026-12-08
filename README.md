<div align="center">

# Zyren Research Center (`ZRC v1.1`)

**A Model-Agnostic, Host-Portable, Multi-Project Isolated, Domain-Pluggable Scientific Research & Verification Harness — Engineered to December 2026 SOTA**

[![Release](https://img.shields.io/badge/Release-ZRC%20v1.1-0A66C2?style=for-the-badge)]()
[![Isolation](https://img.shields.io/badge/Multi--Project-DB--per--Project%20%2B%20Shared%20CAS-6366F1?style=for-the-badge)]()
[![Portability](https://img.shields.io/badge/Model%20%26%20Host-100%25%20Agnostic-2EA043?style=for-the-badge)]()
[![Engine](https://img.shields.io/badge/Core%20Engine-CPU--Only%20%7C%200%20GB%20VRAM-111827?style=for-the-badge)]()
[![Tests](https://img.shields.io/badge/Tests-38%2F38%20Core%20%7C%2045%2F45%20Harvester-10B981?style=for-the-badge)]()
[![Evidence](https://img.shields.io/badge/Benchmark-14%2F15%20(93.3%25)%20vs.%2060%25%20Raw%20AI-D97706?style=for-the-badge)]()

</div>

---

## Executive Overview

**Zyren Research Center (`ZRC v1.1`)** is a lightweight, deterministic, open-standard **Multi-Project Scientific Research Harness** designed to turn frontier LLMs into disciplined research partners capable of tackling multiple independent scientific and engineering fields concurrently — with **zero cross-domain retrieval contamination, zero BM25 IDF dilution, and zero fine-tuning**.

Rather than locking research workflows into a single vendor API, IDE, or GPU-hungry infrastructure stack — or dumping unrelated research topics into one polluted global index — `ZRC v1.1` separates **truth, memory, and deterministic verification** into a pure CPU-only local core (**Database-per-Project SQLite WAL/FTS5 + Vault-per-Project Git MemFS + Shared SHA-256 CAS Blobs + Opt-In RRF Cross-Project Federation + Stateless CLI**) while treating **models**, **host applications**, and **scientific domains** as swappable layers.

Its architecture is the result of three independent verification cycles completed in **December 2026**:
1. **Critical Audit of a Prior Deep-Research Architecture**: Identified severe context drift toward Google Antigravity / Gemini API lock-in, `LASAGNA`-violating bloat (`10` MCP servers + `3` daemons), and real schema/hook bugs against official Antigravity specifications.
2. **Independent December 2026 SOTA Survey**: Synthesized landmark 2025–2026 breakthroughs across autonomous discovery (`AlphaEvolve`, Karpathy's `autoresearch`, `ShinkaEvolve`, `SplatLab`, `Meta-Harness`), memory (`Letta Git MemFS`, `ACE/MCE`, `HEP`), multimodal retrieval (`LASAGNA`, `The Fusion Tax`, `pdf-parse-bench`, `PageIndex`), and open portability standards (`AGENTS.md` + `SKILL.md` + `MCP`).
3. **Multi-Round Adversarial Red-Teaming**: Subjected our own draft design to two hostile internal critics (*Hostile Architecture Critic* + *Skeptical Minimalist Architect*) followed by an external counter-critique and independent fact-checking — resolving `12` core architectural flaws and `6` operational edge cases (including PowerPoint `OMML` equation preservation, cross-platform Windows/Linux locking, zero-extra-billing blind cross-family review, and `UTF-8`-safe Antigravity hooks).

---

## Architecture at a Glance (`ZRC v1.1`)

```mermaid
flowchart LR
    H["Human Researcher<br/>Orthogonal Intuition (ONS)<br/>& Gate Approval"] --> A
    subgraph A["Any Frontier Model & Any Host (100% Swappable)"]
        M["Antigravity App / Claude Code<br/>Codex / Cursor / OpenCode / API"]
    end
    A -->|"Immutable AGENTS.md (<2KB)<br/>+ Stateless zrc CLI (--project slug)"| C
    subgraph C["Portable Deterministic Core (100% CPU-Only — Zero Daemons)"]
        P["Physical Multi-Project Isolation<br/>.zrc/projects/&lt;slug&gt;/zrc_index.db (Pure Localized BM25 IDF)<br/>vault/projects/&lt;slug&gt;/ (ANCHOR_SPEC, LESSONS, DEAD_ENDS, Ledger)<br/>Opt-In Federated Search (--all-projects via RRF k=60)"]
        CAS["Shared Content-Addressed Storage (.zrc/blobs/)<br/>SHA-256 Deduplicated PDFs, LaTeX, Slides, Videos, Repos<br/>Reference-Counted Purge & Lazy PyMuPDF/ffmpeg Zoom"]
        E["Hermetic Runner (python -I) & Security<br/>Cross-Platform GPU Lock (filelock) · Verifier Guards<br/>Blind Cross-Family Critique (--bundle-only | --api)<br/>OWASP ASI06:2026 Vault Hygiene Shield"]
    end
    C --> D["Swappable Domain Packs<br/>Pack #1: Path Tracing & Neural Rendering<br/>(Gate 0 + Dev/Sealed Suites + 4-Panel Visual Eval)<br/>Add or swap a project & domain pack cleanly"]
```

---

## Why `ZRC v1.0` Beats Rejected Alternatives

| Architecture | Verdict | Root Scientific & Engineering Reason |
| :--- | :---: | :--- |
| **Fine-Tuning / QLoRA (`7B–14B` on `15–24 GB` Colab)** | ❌ Rejected | Hard reasoning ceiling, increased hallucination on injected knowledge (*EMNLP 2024*), documented `LoRA` degradation in math & code (*TMLR 2024*), catastrophic forgetting. |
| **Pure `1M` Long-Context Stuffing** | ❌ Rejected | Severe reasoning degradation from `Context Rot` (*Chroma*) and distracting passages (`LDAR` — *ICLR 2026*), plus high token cost under cache misses. |
| **Monolithic `10-MCP / 3-Sidecar` Antigravity-Locked Stack** | ❌ Rejected | Heavy vendor/host lock-in (`Gemini File Search/Slicing`, proprietary slash workflows), `20–40 GB RAM` & `12–24 GB VRAM` overhead, `LASAGNA` diminishing returns, and broken `hooks.json` schema. |
| **Zero-Human Fully Autonomous AI Scientist** | ❌ Rejected | Documented `2%–18%` Orthogonal Novelty deficit (`ONS` — *arXiv:2610.17439*) and `68%` confirmation-bias rate ignoring contradicting evidence (*arXiv:2604.18805*). |
| **Single Shared Global Index Across Multiple Fields (`WHERE topic = ?`)** | ❌ Rejected | Cross-domain **BM25 IDF collapse** in SQLite FTS5, post-filter top-K starvation, WAL single-writer lock contention, and cross-project memory bleed (`ANCHOR_SPEC.md` / `LESSONS.md`). |
| **`ZRC v1.1` (DB-per-Project + Shared CAS + Git MemFS + Swappable Packs)** | ✅ **Adopted** | **100% physical project isolation**, pure localized BM25 IDF, deduplicated SHA-256 blobs with ref-counted purge, opt-in RRF (`k=60`) cross-project search, `0 GB VRAM` core, and ablation-gated scaling. |

---

## Quick Start

```bash
# 1. Install core CPU-only environment (Python 3.12 via uv)
uv sync --extra dev

# 2. Verify environment, SQLite FTS5, isolation, and active project vault hygiene
uv run zrc doctor

# 3. Manage physically isolated research projects (Database-per-Project + Shared CAS)
uv run zrc project list
uv run zrc project create agentic-ai-systems --title "Agentic AI Systems" --use
uv run zrc project use path-tracing-neural-rendering
uv run zrc project info

# 4. Ingest papers, slides, videos, or reference repos (auto-scoped to active project or --project <slug>)
uv run zrc ingest pdf path/to/paper.pdf --title "Paper Title"
uv run zrc ingest pptx path/to/lecture.pptx --title "SIGGRAPH Course"
uv run zrc ingest video path/to/talk.mp4 --transcript path/to/talk.srt
uv run zrc ingest repo https://github.com/org/reference-repo --project agentic-ai-systems

# 5. Search strictly within the active project (default) OR opt-in cross-project RRF federation
uv run zrc search "multiple importance sampling white furnace"
uv run zrc search "differentiable rendering agents" --all-projects
uv run zrc search "monte carlo tree search" --projects path-tracing-neural-rendering,agentic-ai-systems

# 6. Run Gate 0 baseline evaluation with 4-panel visual diagnostic contact sheet
uv run zrc eval --domain path-tracing-neural-rendering --hypothesis H-000 --suite smoke

# 7. Prepare zero-extra-cost blind cross-family critique bundle
uv run zrc critique <RUN_ULID> --bundle-only

# 8. Render hallucination-free report with machine-verified metrics
uv run zrc render-report report_template.md -o verified_report.md

# 9. Audit & sanitize project vault hygiene (OWASP ASI06:2026 anti-pollution shield + ref-counted CAS purge)
uv run zrc sanitize          # dry-run audit
uv run zrc sanitize --fix    # quarantine & purge polluted artifacts + rebuild FTS5

# 10. Zero-loss upgrade of any legacy v1.0 single-project workspace to v1.1 multi-project layout
uv run zrc migrate-projects --default-project path-tracing-neural-rendering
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
| [07 — Multi-Project Isolation Architecture & Execution Plan (`ZRC v1.1`)](docs/07-multi-project-isolation-plan.md) | Research-backed blueprint (December 2026 SOTA: *BM25 IDF localization*, *SQLite DB-per-tenant*, *Chroma Context Rot*, *RRF `k=60` federation*) detailing Shared CAS Blobs + DB-per-Project + Vault-per-Project isolation, ref-counted purge, and zero-loss live migration. |
| [08 — 4-Way Quantitative Benchmark (December 2026)](docs/benchmarks/zrc-3way-benchmark-dec-2026.md) | Auditable forensic 15-point binary comparison across all 4 workflows & full execution telemetry (`ZRC Full Hybrid R3` `14/15` [`93.3%`] & `ZRC Hybrid + /boost R4` `14/15` [`93.3%`] vs. `Stateless Raw AI + Web R2` `9/15` [`60.0%`] vs. `ZRC Local-Only R1` `5/15` [`33.3%`]), including single-agent vs. `/boost` latency, token economy, and root-cause analysis. |
| [Verified References (December 2026)](docs/references.md) | Categorized bibliography of peer-reviewed papers, arXiv preprints, official vendor documentation, benchmarks, and 2026 security advisories (`CVEs`) with verification status. |

---

## Live Verified Status (December 2026)

- **Core Harness (`ZRC v1.1` on `main`):** **`38/38` automated tests passing** (`0` failures — including `8` dedicated Multi-Project Isolation tests covering physical DB/vault separation, reject-by-default unknown `--project` slugs, ref-counted shared CAS purge, opt-in RRF `k=60` federated search, and zero-loss migration; plus canonical `zrc zoom` deduplication and `6` Vault Hygiene Shield tests).
- **Live Zero-Loss Production Migration Verified:** Existing `path-tracing-neural-rendering` research library (**`2,270` clean multi-modal sources, `13,654` FTS5 chunks, `11,820` ToC nodes, `72.87 MB` isolated DB**) migrated in-place into `.zrc/projects/path-tracing-neural-rendering/` and `vault/projects/path-tracing-neural-rendering/` with **`zrc doctor = OK`**, **`hygiene = CLEAN`**, **`missing_blob_count = 0`**, and `0` leaked secrets.
- **Physical Multi-Project Isolation (`Shared CAS + DB-per-Project + Vault-per-Project`):** Every research field owns its own isolated SQLite FTS5 database (preserving `100%` pure localized BM25 IDF and linear WAL concurrency) and its own `vault/projects/<slug>/` memory (`ANCHOR_SPEC.md`, `LESSONS.md`, `DEAD_ENDS.md`, `HYPOTHESES.md`, `ledger/runs/`, `sources.lock.json`), while transparently sharing content-addressed SHA-256 raw blobs in `.zrc/blobs/` with cross-project reference counting on `purge` and `sanitize`.
- **Vault Hygiene & Anti-Pollution Shield (`OWASP ASI06:2026`):** 5-layer deterministic ingestion firewall (`engine/zrc/storage/hygiene.py`) enforcing ISO 32000-1 `%PDF-` magic-byte checks, SSRF blocking, automatic PDF-URL routing, UTF-16 lone surrogate sanitization, null-byte / `U+FFFD` / bot-wall rejection, Unicode smuggling stripping & indirect prompt-injection taint tagging (`SUSPECT_PROMPT_INJECTION`), hard FTS5 chunk ceilings, recoverable `.zrc/quarantine/` isolation, and `zrc sanitize` / `zrc purge` commands.
- **Canonical Visual Verification (`zrc zoom`):** Pre-hash target (`5` / `page:5` / `PAGE:05` / `p5`) and full-page `bbox` normalization with human-readable cache filenames (`<source>__page-N__<hash12>.webp`) and atomic `os.replace` writes — eliminating duplicate WebP renders and torn reads across concurrent multi-agent runs.
- **Proven 4-Way Research Advantage:** In our independently audited 4-way benchmark ([`docs/benchmarks/zrc-3way-benchmark-dec-2026.md`](docs/benchmarks/zrc-3way-benchmark-dec-2026.md)), both `ZRC` Full Hybrid workflows (`R3` single-agent & `R4` `/boost`) tied for #1 at **`14/15` (`93.3%`)**, outperforming standalone Raw AI (`R2`, `60.0%`) by **`+33.3` percentage points (`+55.6%` relative lift)**. Single-agent `R3` won precision (`100%` equation purity, `3.29×` faster, `6.26×` fewer uncached tokens), while `/boost` + scaled vault `R4` won exhaustive breadth (`25` zoomed PDFs, `22` `2024–2026` works, `23/23` live GitHub repos) with near-zero search lag (`3.83s` avg `zrc search` at `1,829` sources).

---

## Subsystems

- **[ŽYREN Harvester (`v1.3.0`) — 24/7 Multi-Topic Isolated Dual-Direction Research Harvester & Mission Control](docs/harvester/README.md):** Built, end-to-end audited (**`45/45` Harvester tests** + **`38/38` ZRC core tests = `83/83` passing**), and GitHub-ready on dedicated branch `harvester` inside an isolated `git worktree`. Features **Full End-to-End Multi-Topic Isolation** (SQLite Schema v2 compound PKs `(topic_slug, item_id)` & `(topic_slug, item_id, model_id, dim)` migrated live across `3,421` items / `2,218` vectors with `0` data loss, topic-scoped `DedupEngine`, `harvest/<topic_slug>/<YYYY-MM-DD>/<slot>/` folders, independent per-topic promotion watermarks, auto-provisioning `ensure_zrc_project()` + `--project <topic_slug>` ZRC routing, and instant **Navbar Project Switcher** + opt-in **All Topics** Feed view), **Universal Discovery across `12+` Free Multi-Modal Sources**, **Dual-Direction Discovery** with **Fair Least-Recently-Polled Modality Round-Robin** and user-configurable **`Dig Back To Year` (`1970–2026`)**, **Per-Pillar Max-Score Reranking** + **Fail-Closed `triage_llm`**, one-click portable Windows launcher (`start-harvester.bat`), and a **ŽYREN FRAME** local Mission Control Web UI (`http://127.0.0.1:8787`).

---

## Summary

**Zyren Research Center (`ZRC v1.1`)** transforms frontier LLMs from single-shot chat assistants into a **portable, multi-project isolated, verifiable, visual-diagnostic scientific laboratory**. Every component is grounded in verified December 2026 research, battle-tested through multi-round adversarial review (`83/83` passing tests), and engineered to scale cleanly across concurrent research fields, models, operating systems, hosts, and future scientific domains.
