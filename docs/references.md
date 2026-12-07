# Verified References & Primary Sources (Updated to December 7, 2026)

> **Verification Methodology:** Every citation below was independently checked against primary sources (`arXiv`, peer-reviewed venues `ICLR / ICML / NeurIPS / ECCV / SIGGRAPH / Nature`, official engineering documentation from `Google DeepMind`, `Anthropic`, `NVIDIA`, `Khronos/Slang`, `Letta`, and public security advisories `CVE / GHSA`) as of **December 7, 2026**.

---

## 1. Autonomous Scientific Discovery & Harness Engineering (2025–2026)

- **`AlphaEvolve` (Google DeepMind, 2025):** Evolutionary coding agent for algorithm discovery using `EVOLVE-BLOCK` mutations, tiered LLM ensembles, and deterministic automated evaluators — [Google DeepMind Blog](https://deepmind.google/discover/blog/alphaevolve-a-gemini-powered-coding-agent-for-designing-advanced-algorithms/) *(Verified)*.
- **`AI Co-Scientist` (Google DeepMind, 2025–2026):** Multi-agent hypothesis generation, deep reflection, and Elo tournament ranking — [arXiv:2502.18864](https://arxiv.org/abs/2502.18864) *(Verified)*.
- **`autoresearch` (Andrej Karpathy, March 2026):** Minimalist (~630 LOC) single-GPU overnight research harness built around a fixed-window evaluation loop and Git ratchet (`commit` wins / `revert` losses) — [GitHub: karpathy/autoresearch](https://github.com/karpathy/autoresearch) *(Verified)*.
- **`ShinkaEvolve` (Sakana AI, `ICLR 2026`):** Open-ended, sample-efficient program evolution using adaptive parent sampling, novelty rejection, and bandit-based LLM selection — [GitHub: SakanaAI/ShinkaEvolve](https://github.com/SakanaAI/ShinkaEvolve) *(Verified)*.
- **`AI Scientist v2` (Sakana AI, 2025–2026):** Template-free autonomous ML discovery via progressive agentic tree search — [Sakana AI](https://sakana.ai/ai-scientist-first-publication/) *(Verified)*.
- **`Kosmos` (FutureHouse / Edison Scientific, 2025–2026):** Data-driven autonomous scientist combining parallel literature analysis, data exploration, and hypothesis testing — [FutureHouse](https://www.futurehouse.org/) *(Verified)*.
- **`Meta-Harness` (Stanford / MIT / Princeton, March 2026):** End-to-end harness optimization giving proposers direct filesystem access to raw execution traces and prior candidate code — [arXiv:2603.28052](https://arxiv.org/abs/2603.28052) *(Verified)*.
- **`SplatLab` (UC San Diego, `NeurIPS 2026`):** Autonomous 3D Gaussian Splatting discovery with baseline reproduction gating, two-layer anchor+delta compression, and an adversarial `Standing Falsifier` — [arXiv:2610.30468](https://arxiv.org/abs/2610.30468) | [Project Page](https://seemandharjain.com/splatlab/) *(Verified)*.
- **`TransHarness` (Nov 2026):** Mitigating benchmark overfitting in coding-agent harness evolution via transferable policies — [arXiv:2611.33757](https://arxiv.org/abs/2611.33757) *(Verified)*.
- **Lilian Weng (July 2026):** Synthesis of harness engineering and filesystem-as-persistent-memory for self-improving agents — [Harness Engineering for Self-Improvement — Lil'Log](https://lilianweng.github.io/posts/2026-07-04-harness/) *(Verified)*.
- **Anthropic Engineering (2025–2026):** Initializer/coding agent hand-offs, `Default-FAIL` contracts, and structured scaffolding for long-running agents — [Effective Harnesses for Long-Running Agents](https://www.anthropic.com/engineering/effective-harnesses-for-long-running-agents) *(Verified)*.

---

## 2. Agent Scaling Laws & Epistemic Limits of AI Scientists (2024–2026)

- **`Towards a Science of Scaling Agent Systems` (Google Research / DeepMind / MIT, *Nature Machine Intelligence* 2026):** Multi-agent systems gain up to `+81%` on parallelizable tasks but degrade `-39%` to `-70%` on sequential reasoning and amplify errors `17.2×` without centralization — [arXiv:2512.08296](https://arxiv.org/abs/2512.08296) | [Google Research Blog](https://research.google/blog/towards-a-science-of-scaling-agent-systems-when-and-why-agent-systems-work/) *(Verified)*.
- **`Corral` — *AI Scientists Produce Results Without Reasoning Scientifically* (Apr 2026):** Analysis of `25,000+` scientific runs showing agents ignore refuting evidence in `68%` of trajectories and revise beliefs in only `26%` — [arXiv:2604.18805](https://arxiv.org/abs/2604.18805) *(Verified)*.
- **`HEP` — *Toward Auditable AI Scientists: A Hypothesis Evolution Protocol* (Univ. of Tokyo, Jul 2026):** Formal auditable `Hypothesis → Test → Evidence → Belief` state transitions — [arXiv:2607.09195](https://arxiv.org/abs/2607.09195) *(Verified)*.
- **Orthogonal Novelty (`ONS`) — *LLMs Extend Known Research But Do Not Create New Research Directions* (Univ. of Edinburgh, Oct 2026):** `26.9M` papers & `524,308` hypotheses showing a `2%–18%` novelty deficit vs. humans — [arXiv:2610.17439](https://arxiv.org/abs/2610.17439) *(Verified)*.
- **Position Paper — *Agentic AI Scientists Are Not Built For Autonomous Scientific Discovery* (May 2026):** Tacit lab knowledge, problem selection bias, and diversity collapse — [arXiv:2605.08956](https://arxiv.org/abs/2605.08956) *(Verified)*.
- **Fine-Tuning vs. Retrieval Foundational Studies (2024):**
  - *Does Fine-Tuning LLMs on New Knowledge Encourage Hallucinations?* (Gekhman et al., Google Research, `EMNLP 2024`) — [arXiv:2405.05904](https://arxiv.org/abs/2405.05904) *(Verified)*.
  - *Fine-Tuning or Retrieval? Comparing Knowledge Injection in LLMs* (Ovadia et al., Microsoft Research, `EMNLP 2024`) — [arXiv:2312.05934](https://arxiv.org/abs/2312.05934) *(Verified)*.
  - *LoRA Learns Less and Forgets Less* (Biderman et al., `TMLR 2024`) — [arXiv:2405.09673](https://arxiv.org/abs/2405.09673) *(Verified)*.

---

## 3. Long-Term Memory & Context Engineering (2025–2026)

- **`ACE` — *Agentic Context Engineering* (Stanford / SambaNova / UC Berkeley, `ICLR 2026`):** Incremental atomic playbook deltas preventing brevity bias and context collapse — [arXiv:2510.04618](https://arxiv.org/abs/2510.04618) *(Verified)*.
- **`MCE` — *Meta Context Engineering via Agentic Skill Evolution* (Peking Univ., `ICML 2026`):** Bi-level evolution of context-management skills and scripts — [arXiv:2601.21557](https://arxiv.org/abs/2601.21557) *(Verified)*.
- **`Letta` (`Context Repositories / MemFS` & `Sleep-Time Compute`, 2025–2026):** Git-backed Markdown/YAML agent memory repositories with native branching, rollback, and asynchronous consolidation — [Letta](https://www.letta.com/) *(Verified)*.
- **`Context Rot` (Chroma Research):** Empirical degradation of LLM accuracy across `18` frontier models as input context and distractors grow — [Chroma Research](https://www.trychroma.com/research/context-rot) *(Verified)*.
- **`LDAR` — *Beyond RAG vs. Long-Context* (`ICLR 2026`):** Band-based adaptive distraction-aware retrieval — [arXiv:2509.21865](https://arxiv.org/abs/2509.21865) *(Verified)*.
- **`The Complexity Trap` (JetBrains Research, `NeurIPS 2025` DL4Code):** Simple observation masking matches LLM summarization at half the cost — [arXiv:2508.21433](https://arxiv.org/abs/2508.21433) *(Verified)*.
- **`ACON` (`ICML 2026`):** Long-horizon context compression preserving file paths, parameters, and environment state — [arXiv:2510.00615](https://arxiv.org/abs/2510.00615) *(Verified)*.

---

## 4. Multimodal Scientific Retrieval, Parsing & Storage (2025–2026)

- **`LASAGNA` (IBM & Weizmann Institute, Oct 2026):** Demonstrates sub-additive RAG gains (`+47%` predicted → `+17%` actual) and latency inflation when stacking modules — [arXiv:2610.29722](https://arxiv.org/abs/2610.29722) | [Project Page](https://dolev31.github.io/lasagna/) *(Verified)*.
- **`The Fusion Tax` (Oct 2026):** Shows naive `BM25 + Dense` RRF hurts `13%–48%` of individual queries without strong reranking — [arXiv:2610.30612](https://arxiv.org/abs/2610.30612) *(Verified)*.
- **`pdf-parse-bench` (`phorn1/pdf-parse-bench`, `2026-q1-formulas-only`):** LLM-as-a-Judge evaluation across `2,070` formulas (`1,413` inline + `657` display) showing `PyMuPDF4LLM` scores **`6.50 / 10`** inline vs. **`0.29 / 10`** display (weighted average **`4.53 / 10`**) — [arXiv:2512.09874](https://arxiv.org/abs/2512.09874) | [GitHub: phorn1/pdf-parse-bench](https://github.com/phorn1/pdf-parse-bench) *(Verified with exact split)*.
- **PowerPoint `OMML` Silent Equation Drop (`docling#4603`, Oct 2026):** `python-pptx` (and Docling above it) silently drops native `a14:m / m:oMath` math elements and `mc:AlternateContent` blocks — [GitHub: docling-project/docling#4603](https://github.com/docling-project/docling/issues/4603) *(Verified)*.
- **Vectorless Structural Navigation (`PageIndex`, 2025–2026):** Hierarchical TOC tree reasoning for deep single-document QA — [GitHub: VectifyAI/PageIndex](https://github.com/VectifyAI/PageIndex) *(Verified)*.
- **Visual Document Retrievers & Parsers (`2025–2026`):** `ColQwen2.5 / ColQwen3 / EVIE-Preview-4.5B` ([ViDoRe](https://huggingface.co/vidore)), `Docling` ([GitHub](https://github.com/docling-project/docling)), `MinerU2.5` ([GitHub](https://github.com/opendatalab/MinerU)), `PaddleOCR-VL-1.6` ([Docs](https://paddleocr.ai/)) *(Verified)*.
- **GraphRAG Neutral Evaluations:** *When to Use Graphs in RAG* (`ICLR 2026`, [arXiv:2506.05690](https://arxiv.org/abs/2506.05690)), *Unbiased Evaluation* ([arXiv:2506.06331](https://arxiv.org/abs/2506.06331)), `LinearRAG` (`ICLR 2026`, [arXiv:2510.10114](https://arxiv.org/abs/2510.10114)), `MG²-RAG` (`ECCV 2026`, [arXiv:2604.04969](https://arxiv.org/abs/2604.04969)) *(Verified)*.
- **Embedded Hybrid SQLite (`sqlite-vec + FastEmbed ONNX CPU`):** Single-file local vector+FTS5 trade-offs (linear scan ceiling `~250K–500K` rows, ONNX cold-start overhead, thread oversubscription mitigation) *(Verified)*.

---

## 5. Open Standards, `Google Antigravity 2.0`, & `Gemini 4 Neon` (December 2026)

- **Open Agent Triad:** `Model Context Protocol (MCP)` ([modelcontextprotocol.io](https://modelcontextprotocol.io/)), `Agent Skills (SKILL.md)` ([agentskills.io](https://agentskills.io/)), and `AGENTS.md` *(Verified)*.
- **Google Antigravity 2.0 Official Docs (Dec 2026):** [antigravity.google/llms.txt](https://antigravity.google/llms.txt) and built-in customization specs (`hooks.md`, `mcp_servers.md`, `rules.md`, `skills.md`) *(Verified)*.
- **Antigravity Release & Windows Hook Notes (Dec 2026):**
  - `Antigravity CLI (agy) v1.5.25`: User/workspace `PreToolUse` hooks default to `fail open` on crash/timeout while explicit `exit 0` + `{"decision": "deny"}` stays `fail closed` *(Verified)*.
  - `Antigravity App v2.36.0–v2.38.0` on Windows 11: Non-`UTF-8` / BOM output or PowerShell quote-escaping errors in `PreToolUse` can freeze the conversation in `"Working"` state; mitigated by `json.dumps(..., ensure_ascii=True)`, `PYTHONUTF8=1`, and direct `python` invocation *(Verified)*.
- **`Gemini 4 Neon` & Caching (Nov–Dec 2026):** [Model Card](https://deepmind.google/models/model-cards/gemini-4-neon/) | [Gemini Caching Docs](https://aistudio.google.com/docs/caching) | [File Slicing Controls Blog](https://blog.google/innovation-and-ai/technology/developers-tools/file-slicing-controls/) *(Verified; developer telemetry also reports bimodal implicit cache misses in long sessions)*.

---

## 6. Path Tracing, Neural Rendering & 2026 Security Advisories (`CVEs`)

- **`Slang` & `SlangPy` (`SIGGRAPH 2026`):** *Introduction to Neural Shading* course, `neural.slang`, and `bwd_diff` automatic differentiation — [shader-slang.org/landing/siggraph-26](https://shader-slang.org/landing/siggraph-26/) | [GitHub: neural-shading-s26](https://github.com/shader-slang/neural-shading-s26) *(Verified)*.
- **`SplatAtlas` (Dec 2, 2026):** State-level 3DGS benchmark covering `30` methods × `31` scenes (`930` trained states), Xuan Lin et al. — [arXiv:2612.03433](https://arxiv.org/abs/2612.03433) *(Verified)*.
- **Rendering & Hardware Verification:** `Mitsuba 3` ([Docs](https://mitsuba.readthedocs.io/)), `NVIDIA ꟻLIP` ([GitHub: NVlabs/flip](https://github.com/NVlabs/flip)), `gsplat` ([GitHub](https://github.com/nerfstudio-project/gsplat)), `CudaForge` ([arXiv:2511.01884](https://arxiv.org/abs/2511.01884)) *(Verified)*.
- **2026 Security Advisories (`CVEs`):**
  - `qwed-mcp` SymPy `parse_expr()` RCE (`CVE-2026-55546`, `CVE-2026-55585` / `GHSA-q27q-98j4-9pfv`) — mitigated in `ZRC v1.0` via strict AST-whitelist parser inside a resource-capped subprocess *(Verified)*.
  - `datalayer/jupyter-mcp-server` unauthenticated management & DNS rebinding (`CVE-2026-77318`, `CVE-2026-77359`, `CVE-2026-137189`) — avoided entirely in `ZRC v1.0` by using stateless deterministic script execution instead of persistent Jupyter kernels *(Verified)*.
