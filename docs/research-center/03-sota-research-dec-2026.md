# State-of-the-Art Research Survey (Updated to December 2026)

> **Purpose:** A curated, independently verified synthesis of peer-reviewed papers, production frameworks, and engineering findings from leading AI research labs (`Google DeepMind`, `Anthropic`, `Sakana AI`, `Stanford / MIT / UC Berkeley`, `NVIDIA`, `Letta`, `FutureHouse`) through **December 7, 2026** — forming the empirical foundation of **`ZRC v1.0`**.

---

## 1. The 2026 Paradigm Shift: Harness Engineering

By late 2026, consensus across academic research (`Meta-Harness`, `TransHarness`), industrial labs (`Anthropic`, `Google DeepMind`), and Lilian Weng's July 2026 synthesis converged on a core equation:

$$\text{Effective Research Capability} = \text{Base Reasoning Model} \times \text{Harness Quality} \times \text{Verifier Fidelity}$$

- **Empirical Multiplier:** Holding model weights completely fixed, moving `Gemini 4 Neon` from a minimal scaffold (`Mini-SWE`) to the Antigravity harness raised `SWE-sweep` performance more than `3×` (`12.8% → 39.0%`). Similarly, context and stall-detection improvements (`Cline`, `Afnio`) lifted `NVIDIA Nemotron 3.5 Super VL` by `+14.7%` to `+37.6%` (`~3×` success rate on `AutomationBench`).
- **Avoiding Harness Overfitting (`TransHarness`, Nov 2026, `arXiv:2611.33757`):** Hard-coding rigid, benchmark-specific prompt rules degrades generalization on unseen tasks. Effective harnesses keep instructions minimal, general, and regression-tested.

---

## 2. Autonomous Scientific Discovery Paradigms (2025–2026)

Five landmark systems define the 2026 frontier for AI-assisted discovery:

| System / Paper | Organization | Core Mechanism | Architectural Lesson for `ZRC v1.0` |
| :--- | :--- | :--- | :--- |
| **`AlphaEvolve` / `OpenEvolve`** | `Google DeepMind` / OSS | Evolutionary mutation inside `EVOLVE-BLOCK` regions using tiered LLMs (fast + frontier) and deterministic automated evaluators. | Automated discovery succeeds strictly where **deterministic quantitative verifiers** exist and model tiers control compute cost. |
| **`autoresearch`** | `Andrej Karpathy` (`Mar 2026`) | Minimalist (~630 LOC) single-GPU overnight loop driven by a concise spec (`program.md`) and a **Git ratchet** (`commit` wins, `revert` losses). | **Lethal Simplicity:** A clean Git-ratchet loop outperforms heavy multi-agent frameworks on real single-GPU iteration throughput. |
| **`ShinkaEvolve` & `AI Scientist v2`** | `Sakana AI` (`ICLR 2026`) | Sample-efficient program evolution (adaptive parent sampling, novelty rejection, bandit LLM ensemble) and template-free agentic tree search. | Add novelty/deduplication guards before scaling to multi-branch evolution, and only escalate beyond single-branch hill climbing once local optima stall progress. |
| **`SplatLab` (`NeurIPS 2026`)** | `UC San Diego` (`arXiv:2610.30468`) | End-to-end 3DGS research agent enforcing baseline reproduction, two-layer context compression (`Anchor + Delta`), and an adversarial `Standing Falsifier`. | Enforce a mandatory **Gate 0 baseline reproduction** and an **adversarial falsifier** testing out-of-distribution (`OOD`) edge cases. |
| **`Meta-Harness`** | `Stanford / MIT / Princeton` (`arXiv:2603.28052`) | Outer-loop harness optimizer granting the agent unrestricted filesystem access to raw execution traces, code, and scores (`+7.7` pts over `ACE`, `+8.6` over `MCE` at `11.4K` vs. `50.8K` tokens). | Preserve **raw execution traces and diffs on disk** rather than compressing everything into lossy prose summaries. |

---

## 3. Agent Scaling Laws & Epistemic Failure Modes (2026 Reality Check)

Three rigorous 2026 studies define strict guardrails for multi-agent and scientific systems:

- **Quantitative Agent Scaling (*Nature Machine Intelligence 2026*, `arXiv:2512.08296`):**
  - Multi-agent coordination boosts **parallelizable/decomposable tasks** by up to **`+81%`**.
  - It **degrades strict sequential planning/derivation tasks by `-39%` to `-70%`**.
  - Uncoordinated agents amplify errors **`17.2×`** (vs. `4.4×` under centralized orchestration), and tool-coordination overhead spikes sharply above `16` tools per agent.
- **The Scientific Reasoning Deficit (`Corral` — `arXiv:2604.18805`, Apr 2026):** Across `25,000+` scientific agent runs, agents **ignored contradicting evidence in `68%` of trajectories** and revised beliefs upon refutation in only **`26%`**. The **Hypothesis Evolution Protocol (`HEP` — `arXiv:2607.09195`, Jul 2026)** mitigates this via explicit auditable `Hypothesis → Test → Evidence → Belief` transitions — which `ZRC v1.0` hardens further by computing verdicts **deterministically in code** rather than trusting self-reported LLM belief updates.
- **Orthogonal Novelty Ceiling (`ONS` — `arXiv:2610.17439`, Oct 2026; `arXiv:2605.08956`, May 2026):** Across `26.9M` human papers and `524,308` LLM hypotheses, models strongly extend existing frontiers (`54%–77%` win rate) but trail human researchers by `2%–18%` on orthogonal novelty. Optimal discovery pairs **surgical human intuition** with **autonomous verification and iteration**.

---

## 4. Long-Term Memory & Context Engineering (2026)

2026 saw a decisive shift toward **transparent, filesystem-native memory** for coding and research agents:

- **Git-Backed Context Repositories (`Letta MemFS`, Feb 2026) + `SQLite FTS5` vs. Heavy Graph Servers (`Neo4j / Graphiti`):**
  - Modeling memory as plain Markdown/JSON files under `Git` with local `SQLite FTS5` indexing delivers zero external daemons, instant human inspection (`git diff`) and rollback (`git revert`), native parallel branching (`git worktree`), zero ingestion LLM cost, and instant `git clone` portability.
  - Heavy graph databases (`Graphiti + Neo4j`) remain justified primarily for multi-tenant enterprise entity graphs, not lean single-researcher scientific harnesses.
- **Preventing Context Collapse (`ACE` — `ICLR 2026` & `MCE` — `ICML 2026`):** Rewriting memory monolithically triggers brevity bias and context collapse (`18,282 → 122` tokens in `Dynamic Cheatsheet`). Bounded atomic lessons (`LESSONS.md`, capped at `≤ 30` active rules / `< 1,500` tokens with explicit eviction) prevent bloat and collapse alike.
- **Preventing Context Rot (`Chroma`, `LDAR` — `ICLR 2026`, `Observation Masking` — `NeurIPS 2025`):**
  - Long, noisy inputs degrade reasoning even when the target passage is present. Keeping tool outputs concise, storing verbose logs/artifacts on disk, and keeping a byte-immutable static prefix (`AGENTS.md < 2 KB`) preserves both reasoning sharpness and KV prefix caching (`Gemini 4`, `Claude`, `OpenAI`).

---

## 5. Multimodal Scientific Retrieval: Verified Findings (2026)

Five empirical findings govern how `ZRC v1.0` ingests and searches scientific libraries (`PDF`, `LaTeX`, `PPTX`, `Video`, `Code`):

1. **Sub-Additive RAG Compositionality (`LASAGNA`, `arXiv:2610.29722`, Oct 2026):** Stacking retrieval modules loses ~`41%` of expected additive gains (`+47%` predicted → `+17%` actual) while inflating latency (`0.7s → >12s`), and rigid `CRAG/Self-RAG` gates often hurt recall. A lean, fast retriever inside an agentic search loop wins.
2. **The Fusion Tax (`arXiv:2610.30612`, Oct 2026):** Naive `BM25 + Dense` Reciprocal Rank Fusion hurts `13%–48%` of individual queries (`8%–21%` worse than dense alone) unless paired with a heavy cross-encoder reranker. Returning **separate lexical and semantic candidate lists** lets the frontier LLM itself act as a zero-VRAM listwise reranker without incurring the Fusion Tax.
3. **PDF Formula Reality (`phorn1/pdf-parse-bench`, `2026-q1-formulas-only`, `arXiv:2512.09874`):** Fast CPU text-layer parsers like `pymupdf4llm` score `6.50 / 10` on `1,413` inline formulas but collapse to **`0.29 / 10`** on `657` display equations (weighted average **`4.53 / 10`**). Therefore, `arXiv` raw `LaTeX` sources must always take priority, and any non-`arXiv` display equation (`SIGGRAPH / ACM TOG / EGSR`) must be inspected visually via lazy `PyMuPDF` page/bbox cropping (`zrc zoom`).
4. **PowerPoint Equation Reality (`docling#4603`, Oct 2026):** High-level `python-pptx` text extraction silently drops native PowerPoint `OMML` math elements (`a14:m / m:oMath`) and `mc:AlternateContent` blocks. Direct raw-XML inspection is mandatory for technical lecture slides.
5. **Embedded Vector Trade-Offs (`sqlite-vec + FastEmbed ONNX CPU`):** Fast below `100K–250K` rows when `int8`-quantized and thread-pinned (`intra_op=1..2`), but incurs `1.5–4s` cold-start overhead per stateless CLI invocation — making it ideal as an **opt-in `--semantic` mode** rather than blocking every fast lexical search.

---

## 6. Open Portability Standards (December 2026)

Three open standards enable write-once, run-anywhere agent harnesses across `Google Antigravity 2.0`, `Claude Code`, `OpenAI Codex`, `Cursor`, and headless runtimes:

1. **`AGENTS.md`:** Universal always-loaded repository instructions (`< 2 KB`, byte-immutable for prefix-cache safety).
2. **`SKILL.md` (`agentskills.io`):** Progressive-disclosure procedural runbooks with bundled `scripts/` and `references/`.
3. **`MCP` (`Model Context Protocol`, Linux Foundation AAIF):** Standardized tool/data bridge — complemented by a **CLI-first core** (`zrc`) that incurs `0` permanent tool-schema tokens across every shell-capable host.

---

## 7. Path Tracing & Neural Rendering Verification Tooling (2026)

For Domain Pack #1, late-2026 best practices combine deterministic physics, perceptual metrics, and hardware telemetry:

- **Safe Symbolic & Dimensional Math:** Strict `ast.parse` whitelist → `SymPy + Pint` inside a CPU/RAM-capped subprocess (`5s / 512 MB`), preventing the `SymPy.parse_expr()` RCE class (`CVE-2026-55546`).
- **Light-Transport Correctness:** White Furnace energy conservation test, Helmholtz reciprocity check, `χ²` sample-vs-PDF validation (`mitsuba.chi2`), and `relMSE` convergence slope across $\ge 3$ orders of magnitude of SPP (`16, 256, 4096`) with Welch's `t`-test against ground truth.
- **Differentiable & Perceptual Quality:** `Slang / SlangPy` (`neural.slang` and `bwd_diff` highlighted at `SIGGRAPH 2026`), `Mitsuba 3 (Dr.Jit)`, `gsplat`, `NVIDIA ꟻLIP` (`HDR-FLIP`), paired `95%` bootstrap CIs across multi-scene suites, and state-level structural metrics (`SplatAtlas`, `arXiv:2612.03433`, Dec 2, 2026) tracked on **Equal-Time and Equal-SPP Pareto frontiers**.
- **Controlled GPU Profiling:** `slangc` compilation checks + NVTX-scoped single-launch `NVIDIA Nsight Compute (ncu)` micro-benchmarks (`CudaForge`, `arXiv:2511.01884`) with graceful fallback to `CUDA Events / nvidia-smi` when kernel perf counters are restricted (`ERR_NVGPUCTRPERM`).

---

## 8. Summary

December 2026 empirical evidence converges on **disciplined minimalism backed by deterministic verification**: a CPU-only, Git-backed, CLI-first core using open standards (`AGENTS.md + SKILL.md + optional MCP`), model-agnostic visual zoom for equations and render diagnostics, cross-family blind critique, and ablation-gated scaling.
