# Final Architecture Specification — ŽYREN AI Research Center (`ZRC v1.0`)

> **Definition:** A **model-agnostic, host-portable, domain-pluggable** scientific research and verification harness engineered to verified **December 2026** standards and hardened across three rounds of adversarial review. `ZRC v1.0` launches with **Path Tracing & Neural Rendering** as Reference Domain Pack #1 and supports switching to any future research discipline by swapping a single domain directory.

---

## 1. High-Level Architectural Blueprint

`ZRC v1.0` follows a strict hexagonal principle: **a pure CPU-only deterministic core (`Git + SQLite WAL/FTS5 + Stateless CLI`) owns 100% of memory, provenance, and verification; models, hosts, compute tiers, and scientific domains plug in cleanly around it.**

```mermaid
flowchart TB
    subgraph HUMAN["Human Researcher (Surgical Intuition & Gate Governance)"]
        H1["Problem Selection & Orthogonal Intuition (ONS)"]
        H2["Pin Gate 0 Baseline & Sealed Evaluation Suites"]
        H3["Approve Winning Branches & Bounded LESSONS.md"]
    end

    subgraph HOSTS["Model & Host Layer (100% Swappable — Zero Lock-In)"]
        direction LR
        AGY["Google Antigravity App<br/>(Orchestrator / boost / swarm / SSH)"]
        CC["Claude Code / Codex / Cursor"]
        HL["Headless GPU Ratchet<br/>(zrc loop via APIs / Subscriptions)"]
    end

    subgraph CONTRACT["Universal Control Plane (Immutable <2KB AGENTS.md + Stateless zrc CLI + Optional Thin MCP)"]
        CLI["zrc CLI<br/>doctor | ingest | search | zoom | eval | critique | render-report | loop"]
    end

    subgraph CORE["Portable Deterministic Core (100% CPU-Only — Zero Daemons — Native Local NVMe)"]
        direction TB
        subgraph VAULT["Knowledge & Epistemic Vault (Git Text/JSON + Gitignored .zrc/blobs/)"]
            V1["Living Memory (Git MemFS)<br/>ANCHOR_SPEC.md / HYPOTHESES.md<br/>DEAD_ENDS.md / LESSONS.md (<=30 rules)"]
            V2["Conflict-Free Provenance<br/>vault/ledger/runs/<ulid>.receipt.json<br/>vault/hep/events/<ulid>_<worker>.json"]
            V3["Multimodal Library (0 GB VRAM)<br/>SQLite WAL + FTS5 (+ Opt-In --semantic)<br/>ArXiv LaTeX + PDF + PPTX (OMML XML)<br/>Video (.srt/CPU Whisper + ffmpeg) + Repos"]
        end

        subgraph ENGINE["Deterministic Verification & Integrity Engine (engine/)"]
            E1["Hermetic Verifier Runner<br/>(python -I + Pinned Git Tree SHA<br/>+ Cross-Platform filelock GPU Mutex)"]
            E2["Deterministic Predicate Evaluator<br/>& Tail Stall-Breaker ([STALL_BREAKER])"]
            E3["Blind Cross-Family Critique<br/>(--bundle-only $0 Default | --api Optional)"]
            E4["budget.yaml Circuit Breakers<br/>& Deterministic Report Renderer"]
        end
    end

    subgraph DOMAIN["Swappable Domain Packs (Isolated Per-Domain Environments)"]
        D1["Pack #1: Path Tracing & Neural Rendering<br/>INVARIANTS.md | BASELINE.md | eval.py<br/>4-Panel Visual Contact Sheet | Equal-Time Pareto<br/>AST-Safe SymPy/Pint | White Furnace / chi2 / HDR-FLIP / NVTX ncu"]
        D2["Future Packs: Robotics / Compilers / ML Systems / Physics / Math<br/>(Drop in one folder — zero changes to engine/ or vault/)"]
    end

    HUMAN --> HOSTS
    HOSTS --> CONTRACT
    CONTRACT --> VAULT
    CONTRACT --> ENGINE
    ENGINE --> DOMAIN
    DOMAIN -->|"Per-Run Receipts + 4-Panel Contact Sheet"| V2
    V2 -->|"Deterministic Expansion {{ledger:...}}"| E4
```

---

## 2. The Seven Non-Negotiable Architectural Laws

1. **Zero-VRAM, Zero-Daemon Core Law:**
   - `engine/` runs **100% on CPU** inside a lightweight `uv` Python 3.12 environment with **zero `PyTorch` or `CUDA` imports**.
   - Zero external servers (`Neo4j`, `FalkorDB`, `Qdrant`, `Docker`). Storage is a single native-NVMe **`SQLite WAL + FTS5`** database paired with plain `Git`-tracked Markdown/JSON files.
   - The experiment GPU is protected by a cross-platform exclusive lock (**`filelock`**) so no concurrent process ever corrupts VRAM or timing benchmarks.
2. **CLI-First, Thin-MCP-Optional Law:**
   - Every capability is exposed via the stateless `zrc` CLI (`0` permanent tool-schema tokens across `Antigravity`, `Claude Code`, `Codex`, `Cursor`, and headless SSH).
   - An ultra-thin `2`-tool MCP bridge (`engine/zrc/mcp_bridge.py`) is provided strictly as an optional adapter for hosts without shell or native image access.
3. **Immutable Prefix Law (Cache Hygiene):**
   - Root `AGENTS.md` stays **`< 2 KB`** and **byte-immutable** throughout a session (no timestamps, counters, or mutable state).
   - All dynamic signals — including `[STALL_BREAKER]` recovery directives — are injected strictly at the **context tail** of `zrc eval` output, protecting KV prefix caching across `Gemini 4`, `Claude`, and `OpenAI`.
4. **Engine-Owned Integrity Law:**
   - Integrity never depends on host-specific `hooks.json`.
   - `zrc eval` executes domain verifiers via **`python -I`** (ignoring CWD/`PYTHONPATH`) against a human-pinned verifier Git tree SHA, writes conflict-free per-run receipts (`vault/ledger/runs/<ulid>.receipt.json`), and powers deterministic report generation (`zrc render-report` expanding `{{ledger:<ulid>.<metric>}}`).
   - Trust boundary is explicit by phase: `Phase 0` relies on `python -I` + pinned SHA + human `git diff` review; `Phase 1` adds privilege-separated `Ed25519` signing and unreadable `sealed_suite` held-out scenes for unattended overnight runs.
5. **Anti-Confirmation-Bias Law (Deterministic Predicates + Blind Cross-Family Critique):**
   - Models cannot manually declare a hypothesis `SUPPORTED`. Executable pass/fail predicates (`metric`, `op`, `threshold`, `min_seeds`) are registered *before* evaluation and resolved **deterministically inside `engine/`**.
   - `zrc critique` assembles a narrative-free evidence packet (`git diff` + receipt + `DEAD_ENDS.md` + `4-Panel Contact Sheet`) for review by a **different model family** in a clean-slate context (`--bundle-only` default for `$0` extra billing within subscriptions; `--api` optional for headless automation).
6. **Strict Git vs. Blob Split Law:**
   - `Git` tracks only small text/JSON (`AGENTS.md`, `vault/*.md`, `vault/sources.lock.json`, `vault/hep/events/`, `vault/ledger/runs/`), ensuring instant `git clone` portability.
   - Raw PDFs, `.pptx`, videos, cloned repos, SQLite DBs, and the `500 MB` visual LRU cache live exclusively inside gitignored `.zrc/blobs/` and `.zrc/runtime/`.
7. **Ablation-Gated Complexity Law:**
   - Every advanced extension (`Docling/MinerU` offline batch, `ShinkaEvolve`, formal `domain.yaml` schema, secondary host adapters) remains off until quantitative failure logs justify enabling it.

---

## 3. Detailed Layer Breakdown

### Layer 1 — Portable Knowledge & Epistemic Vault (`vault/` + `.zrc/blobs/`)

- **Living Memory (`Git MemFS`):**
  - `vault/ANCHOR_SPEC.md`: Immutable problem specification, Gate 0 baseline target, and evaluation criteria (never auto-rewritten).
  - `vault/HYPOTHESES.md` & `vault/DEAD_ENDS.md`: Human-readable active hypotheses and confirmed dead ends backed by conflict-free event files in `vault/hep/events/`.
  - `vault/LESSONS.md`: Atomic playbook capped at **`≤ 30` active rules (`< 1,500` tokens)** with explicit eviction upon reaching capacity and human approval via `git diff`.
- **Multimodal Library (`0 GB VRAM`):**
  - **Reference Codebases (`vault/repos/`):** Shallow clones of SOTA domain repos searched via `ripgrep (rg)` with automatic fast pure-Python regex fallback when `rg` is absent.
  - **Scientific Papers (`arXiv LaTeX` + `PDF`):** Priority 1 fetches raw `arXiv LaTeX` source (100% lossless math); Priority 2 parses non-`arXiv` PDFs on CPU via `pymupdf4llm` for text/TOC structure while **mandating `zrc zoom`** on display equations (addressing `pymupdf4llm`'s `0.29 / 10` display-formula score in `phorn1/pdf-parse-bench`); Priority 3 optionally accepts isolated offline `Docling/MinerU` batch conversions.
  - **PowerPoint Decks (`.pptx`):** `pptx.py` combines `python-pptx` with **direct raw-XML parsing of `a14:m`, `m:oMath`, and `mc:AlternateContent`** (preventing the silent equation drop documented in `docling#4603`), tagging math/figure slides with `[HAS_MATH_OR_FIGURE]` and supporting optional headless `LibreOffice` slide rendering for visual zoom.
  - **Lecture Videos:** `video.py` ingests `.srt/.vtt` transcripts (or optional one-time CPU `faster-whisper` batch transcripts) into `SQLite FTS5` with lazy `ffmpeg` keyframe extraction at exact timestamps via `zrc zoom <video_id> <timestamp>`.
  - **Lexical Instant Search + Fusion-Tax-Free `--semantic` Opt-In:** Default `zrc search` runs in milliseconds on `SQLite FTS5` + repo search (`0` cold-start). Opt-in `--semantic` (`sqlite-vec int8` + thread-pinned `FastEmbed ONNX CPU`) returns **separate lexical and semantic lists** so the frontier LLM acts as a zero-VRAM listwise reranker without triggering `The Fusion Tax`.
  - **Model-Agnostic Lazy Visual Zoom:** `zrc zoom` renders requested PDF pages, normalized `[x1, y1, x2, y2]` crops, or video timestamps on CPU in `< 25–150ms` to compact `WebP` (`max 1024px, q82`) inside a `500 MB` LRU cache — working identically across every vision-capable model, plus `--extract "<question>"` for concise stateless text/LaTeX extraction.

### Layer 2 — Deterministic Verification & Experiment Engine (`engine/`)

Core `zrc` CLI commands:
- `zrc doctor`: Audits `python -I`, `SQLite FTS5`, `rg` (or Python fallback), `ffmpeg`, `filelock`, filesystem locality (warning on `SSHFS`/`WSL /mnt/*`), GPU availability, and `ncu` permissions.
- `zrc ingest <arxiv|pdf|pptx|video|repo>`: Content-addresses sources (`SHA-256`) into `.zrc/blobs/`, records metadata in `vault/sources.lock.json`, and indexes text/TOC/equations/transcripts into `SQLite WAL + FTS5`.
- `zrc search "<query>" [--semantic] [--kind ...]`: Unified concise search across papers, slides, video transcripts, reference repos, and `vault/` memory.
- `zrc zoom <source_id> <page_or_ts> [--bbox ...] [--extract ...]`: Lazy visual inspection returning a compact `WebP` path (or stateless structured text/LaTeX).
- `zrc eval --domain <id> --hypothesis <H-id> [--suite smoke|dev|sealed]`:
  1. Acquires cross-platform `filelock` GPU mutex and workspace lease.
  2. Verifies `git rev-parse` verifier tree hash against pinned `ANCHOR_SPEC.md` / lock config.
  3. Runs `domains/<id>/eval.py` via isolated `python -I`.
  4. Evaluates pre-registered predicate deterministically (`SUPPORTED | FALSIFIED | INCONCLUSIVE`).
  5. Writes immutable `vault/ledger/runs/<ulid>.receipt.json` + **4-Panel Visual Diagnostic Contact Sheet**.
  6. Updates per-`(session_id, worker_id)` stall tracker and appends `[STALL_BREAKER]` at output tail if 3 identical failures occur.
- `zrc critique <run_ulid> [--bundle-only | --api]`: Builds narrative-free cross-family critique bundle (default `$0` extra billing) or calls configured cross-family API.
- `zrc render-report <template.md> -o <out.md>`: Deterministically expands `{{ledger:<ulid>.<metric>}}` tokens from verified receipts (failing closed on missing or unverified references).
- `zrc loop`: Budget-capped (`budget.yaml`) Git-worktree autonomous ratchet (`commit` verified Pareto improvements, `revert` failures, log dead ends).

### Layer 3 — Swappable Domain Packs (`domains/`)

Every research domain conforms to a clean, self-contained convention:

```text
domains/<domain-id>/
├── INVARIANTS.md         # Domain physical, mathematical, or logical invariants
├── BASELINE.md           # Published SOTA baseline specification for Gate 0
├── eval.py               # Deterministic evaluator outputting standard JSON + visual contact sheet
├── verifiers/            # Domain-specific isolated verification modules
└── skills/               # Progressive-disclosure SKILL.md runbooks
```

#### Reference Domain Pack #1: `domains/path-tracing-neural-rendering/`
- **Profiles:** Supports both **`smoke`** (runs cleanly on local Windows CPU / 4 GB GTX 1650 for instant development and CI) and **`dev` / `sealed`** (full multi-scene GPU suites on Linux SSH workstations with `Mitsuba 3`, `SlangPy`, `gsplat`).
- **4-Panel Visual Diagnostic Contact Sheet (`contact_sheet.py`):** Every evaluation emits `[Reference | Candidate | False-Color HDR-FLIP / Perceptual Error Map | 4× Worst-Tile Crop]` plus a log-log `relMSE` convergence plot so any vision LLM visually catches fireflies, energy leaks, color bias, and floaters.
- **Deterministic Verifiers (`verifiers/`):**
  - `symbolic_ast.py`: Strict `ast.parse` whitelist → `SymPy + Pint` inside a `5s` / `512 MB` isolated subprocess (immune to `SymPy.parse_expr` RCE `CVE-2026-55546`).
  - `transport.py`: White Furnace energy-conservation test, Helmholtz reciprocity check, `χ²` sample-vs-PDF uniformity/goodness-of-fit test, and `relMSE` vs. $1/N$ convergence slope across $\ge 3$ SPP orders (`16, 256, 4096`) with Welch's `t`-test.
  - `perceptual.py`: `HDR-FLIP` / `LDR-FLIP` (using `flip-evaluator` when installed with calibrated perceptual/tonemapped fallback for CPU smoke runs), `PSNR`, `SSIM`, `95%` paired bootstrap CI, and **Equal-Time / Equal-SPP Pareto** dominance tracking.
  - `hardware_ncu.py`: `slangc` check + `NVTX`-scoped single-launch `ncu` micro-benchmark (`60s` timeout) with graceful fallback to `CUDA Events` / `nvidia-smi` / CPU timing when perf counters are restricted.

#### Switching to Any Future Research Domain (`< 30` Minutes)
Create `domains/<new-domain>/` with `INVARIANTS.md`, `BASELINE.md`, `eval.py` (emitting the standard JSON metrics contract), and domain `skills/`, update `vault/ANCHOR_SPEC.md`, and run `zrc ingest`. **Zero lines change in `engine/`, `vault/`, or `adapters/`.**

### Layer 4 — Thin Host Adapters (`adapters/`)

- **Universal Open Standard Root:** `AGENTS.md` (`< 2 KB` immutable) + `.agents/skills/*/SKILL.md` + `zrc` CLI work natively across `Antigravity App`, `Claude Code`, `Codex`, and `Cursor`.
- **`adapters/antigravity/`:**
  - `3` concise workflow skills (`zrc-plan`, `zrc-experiment`, `zrc-review`).
  - `hooks.json` 100% compliant with `Antigravity App v2.36–v2.38` & `CLI v1.5.25`: nested `"hooks": [...]`, active App matcher `write_file|edit_file`, direct `python` command (no PowerShell wrapper or `python3` Windows Store stub), `json.dumps(..., ensure_ascii=True)` + `PYTHONUTF8=1` (preventing Windows 11 freezes), and explicit `exit 0` + `{"decision": "deny"}` (defending against `fail open`).

---

## 4. Portability & Overhead Comparison

| Dimension | Prior Monolithic Stack | `ZRC v1.0` |
| :--- | :--- | :--- |
| **Model Switching (`Gemini ↔ Claude ↔ GPT ↔ Local`)** | Broken on retrieval (`Gemini File Search/Slicing`). | **100% Agnostic** across all vision & text models. |
| **Host Switching (`Antigravity → Claude Code / Codex / SSH`)** | ~`70%` locked to Antigravity primitives. | **100% Portable** (`CLI + Git + SQLite` runs anywhere). |
| **Domain Switching (`Path Tracing → Robotics / ML / Physics`)** | Hard-coupled into core hooks and agents. | **Drop-In** (swap one `domains/<id>/` folder). |
| **Idle Background Footprint** | `20–40 GB RAM` + `12–24 GB VRAM` (`10 MCPs + 3 Sidecars`). | **`0 GB VRAM`, `0` background daemons**. |
| **Host Tool-Schema Tax (`20K` Budget)** | `30K–60K` tokens (overflows budget immediately). | **`0` tokens** in CLI mode (`< 800` tokens with optional 2-tool MCP). |
| **Cross-OS Compatibility** | Linux/POSIX assumptions (`flock`, `python3`, `CRLF` drift). | **Native Windows 11 + Linux SSH** (`filelock`, `eol=lf`, `ensure_ascii=True`, `local-smoke` profile). |

---

## 5. Summary

**`ZRC v1.0`** distills December 2026's verified research into a clean, zero-VRAM, zero-daemon scientific harness: transparent `Git + SQLite` memory, full multimodal ingestion (`arXiv LaTeX`, `PDF`, `PPTX OMML`, `Video`, `Repos`), visual render diagnostics, deterministic anti-reward-hacking, zero-extra-cost blind cross-family critique, and instant portability across models, hosts, and research domains.
