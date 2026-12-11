# Background & Requirements Synthesis (Prior Exploration Record)

> **Purpose:** A structured, professional synthesis of the initial ideation dialogue and deep-research phase that motivated **ŽYREN AI Research Center (`ZRC v1.0`)**. This document records the core user objectives, the evolution of architectural decisions, and the clear boundary between insights retained and designs rejected.

---

## 1. Core Objectives (The North Star)

Four non-negotiable requirements emerged from the initial exploration:

- **Tackling Unsolved, Solvable Frontier Problems:** Build an AI engineering harness that moves far beyond a generic chat copilot into a **disciplined scientific research partner** capable of deeply absorbing domain literature, generating testable hypotheses, building prototypes, and verifying results quantitatively and visually.
- **Deep, Cumulative, Multimodal Research Memory:** Enable the system to ingest a rich scientific library — research PDFs packed with equations and figures, `PowerPoint (.pptx)` lecture decks, long technical videos, and reference codebases — while preserving experimental history, dead ends, and validated lessons across sessions without restarting from scratch.
- **True Model-Agnosticism & Host Portability:** Run seamlessly on **any frontier model** (`Gemini 4 Neon/Carbon`, `Claude Opus/Sonnet 5.5`, `GPT-6`, `Nemotron 3.5 Super VL`, or future open-weight models) and migrate effortlessly across **any host surface** (`Google Antigravity App`, `Claude Code`, `OpenAI Codex`, `Cursor`, or headless Linux GPU servers) without rewriting core logic.
- **Domain-Pluggable Extensibility:** Launch with **Path Tracing & Neural Rendering** as Reference Domain Pack #1, while isolating domain invariants, verifiers, and baselines so switching to any future scientific discipline (e.g., Robotics, Compilers, ML Systems, Computational Physics) requires swapping only a single domain folder.

---

## 2. Chronological Evolution of the Concept

The initial exploration progressed through five pivotal stages:

### Stage 1 — The Fork in the Road: Fine-Tuning (`QLoRA`) vs. Harness Engineering
- **Initial Hypothesis:** Download an open-source model and fine-tune it on `Google Colab` (`15–24 GB VRAM`) using curated domain PDFs, PowerPoint decks, and lecture videos to rival or surpass a frontier model like `Gemini 4 Neon (High)`.
- **Scientific Resolution:** Peer-reviewed literature through late 2026 decisively favors **Frontier Model + Research Harness** over small-GPU fine-tuning for four empirical reasons:
  - A `15–24 GB VRAM` ceiling confines `4-bit QLoRA` to `7B–14B` models with an inherently low reasoning ceiling.
  - Injecting unfamiliar factual knowledge via fine-tuning *increases* hallucination rates (*Gekhman et al., EMNLP 2024*; *Ovadia et al., EMNLP 2024*).
  - `LoRA` specifically underperforms full fine-tuning on **mathematics and coding** (*Biderman et al., TMLR 2024*) — the exact core of Path Tracing and Neural Rendering.
  - External retrieval and structured memory update instantaneously with zero catastrophic forgetting.
- **Decision:** Permanently abandon small-model `QLoRA` retraining in favor of harness and verification engineering around frontier models.

### Stage 2 — Exploring 2026 Context & Harness Engineering Primitives
- The dialogue explored modern 2025–2026 primitives: `Hybrid RAG`, `Distraction-Aware Retrieval (LDAR)`, `Agentic Experiment Harnesses`, visual document retrieval (`ColPali / ColQwen`), temporal video retrieval (`TV-RAG`), knowledge graphs (`GraphRAG / MG²-RAG`), and `Agentic Context Engineering (ACE)` (`Write / Select / Compress / Isolate`).
- **Context Constraint Introduced:** During that conversation, the user noted they planned to operate inside `Google Antigravity App` exclusively — a constraint that later caused the prior deep-research report to over-couple the entire design to Antigravity and Gemini APIs.

### Stage 3 — Quantitative Harness Gains & Open-Weight Comparison (`Nemotron 3.5 Super VL`)
- Benchmark reviews through late 2026 confirmed that upgrading only the **harness** (holding base model weights fixed) yields `+11` to `+34` percentage-point gains — and `2×–3×` success-rate multipliers — on complex engineering tasks (`SWE-sweep`, `Terminal-Bench`, `SWE-bench`, `AutomationBench`).
- Evaluating `NVIDIA Nemotron 3.5 Super VL (120B-A12B)` confirmed strong harness responsiveness (`Cline` and `Afnio` experiments), but highlighted its `~82 GB VRAM` local footprint (requiring cloud/NIM hosting rather than `15–24 GB` Colab) and lower raw reasoning ceiling on frontier science exams (`HLE-Diamond`, `CritPt v2`) compared to top frontier models.

### Stage 4 — Extrapolated Index Projections & the Prior Deep-Research Blueprint
- When asked to project how far a harness could push `Nemotron 3.5 Super VL` or `Gemini 4 Neon (High)` on the `Artificial Analysis Intelligence Index v5.0.2`, the prior dialogue drifted into speculative numerical extrapolations (`60 → 82` or `85–90`) — conflating closed-book leaderboard scores with closed-loop experimental productivity.
- The dialogue concluded with an exhaustive deep-research blueprint specifically tailored to `Google Antigravity App`, spanning ~90,000 characters and 217 citations.

### Stage 5 — Independent Audit & Reset for `ZRC v1.0`
- Recognizing that a massive specification is not automatically the *best* architecture — and suspecting context drift, vendor lock-in, and over-engineering — the user commissioned an **independent, evidence-backed December 2026 audit, brutal red-teaming of both the prior proposal and our own replacement, and a clean English engineering specification** (`ZRC v1.0`).

---

## 3. Retained Principles vs. Architectural Redesigns

| Dimension | Retained from Prior Exploration | Redesigned for `ZRC v1.0` |
| :--- | :--- | :--- |
| **Model Strategy** | Reject `QLoRA` on consumer GPUs; invest in a deterministic research harness around frontier models with tiered routing. | Remove all hard dependencies on `Gemini File Search / File Slicing` from the core retrieval layer so any model or host works identically. |
| **Scientific Verification** | Fail-closed deterministic verifiers, tamper-resistant experiment ledgers, and cross-family adversarial critique. | Move `100%` of integrity enforcement into `engine/` instead of host-specific `hooks.json`; fix broken hook schemas and add visual render contact sheets. |
| **Memory & Knowledge** | Reject blind long-context stuffing (`Context Rot`); adopt atomic lessons (`ACE`) and explicit hypothesis tracking (`HEP`). | Replace the `10-MCP / 3-Sidecar` daemon stack (`Neo4j/Graphiti + Qdrant + Docling Serve`) with a `0 GB VRAM` embedded `Git MemFS + SQLite WAL/FTS5` core supporting `arXiv LaTeX`, `PDF`, `PPTX (OMML)`, `Video`, and `Repos`. |
| **Domain Scope** | Deep domain rigor for Path Tracing & Neural Rendering (`White Furnace`, `χ²`, `HDR-FLIP`, `SlangPy`, `ncu`). | Isolate all domain-specific invariants, baselines, and verifiers inside swappable `domains/<domain-id>/` packs. |
| **Autonomy & Experimentation** | Combine surgical human intuition (breaking the `ONS` novelty ceiling) with strict automated verification. | Add a portable, budget-guarded Git-worktree ratchet runner (`zrc loop`, inspired by Karpathy's `autoresearch`) plus a zero-extra-cost `--bundle-only` blind critic mode. |

---

## 4. Summary

The initial exploration established the foundational premise of `ZRC v1.0`: **harness and verification engineering around frontier models decisively outperforms small-GPU fine-tuning**. However, conversational drift steered the earlier blueprint into a bloated, Antigravity/Gemini-locked design. `ZRC v1.0` preserves the validated scientific principles while rebuilding the system from the ground up as a lean, portable, domain-pluggable research engine.
