# Critical Audit of the Prior Architecture & Rejected Designs

> **Purpose:** An objective, evidence-backed engineering audit of the prior Gemini deep-research architecture and conversational blueprint, separating **verified scientific strengths** from **context drift, over-engineering, first-party technical bugs, and rejected architectural dead ends**.

---

## 1. Executive Verdict

The prior deep-research report assembled a strong, largely accurate survey of 2025–2026 papers (`LASAGNA`, `The Fusion Tax`, `SplatLab`, `TransHarness`, `ACE/MCE`, `HEP`, `SplatAtlas`, and agent scaling laws).

**Architecturally, however, the proposal failed the "best, cleanest, and most portable" test due to severe context drift.** By over-optimizing for a single conversational mention of `Google Antigravity App`, it produced a bloated, vendor-locked design containing **six major engineering flaws** — including configuration snippets that fail outright against official Antigravity schemas.

---

## 2. Verified Strengths Retained

For full scientific objectivity, six core conclusions from the prior report passed independent December 2026 verification and remain embedded in `ZRC v1.0`:

- **Rejection of Small-GPU `QLoRA` Retraining:** Confirmed by *Gekhman et al. (EMNLP 2024)*, *Ovadia et al. (EMNLP 2024)*, and *Biderman et al. (TMLR 2024)*.
- **Fail-Closed Verification Mindset:** Protecting verifiers, grounding numeric claims in machine-written experiment ledgers, and fighting the `68%` confirmation-bias rate (*arXiv:2604.18805*) are non-negotiable for scientific rigor.
- **Agent Scaling Discipline (*Nature Machine Intelligence 2026*):** Reserving parallel swarms for decomposable work while executing strict sequential derivations in a single deep reasoning thread.
- **Atomic Memory Evolution (`ACE / MCE`) & Anti-Overfitting (`TransHarness`):** Preventing context collapse from full-file rewrites and enforcing zero regression on held-out tasks.
- **2026 MCP Security Awareness:** Accurately flagging real CVEs in `qwed-mcp` (`CVE-2026-55546` / `CVE-2026-55585`) and `jupyter-mcp-server` (`CVE-2026-77318`, `CVE-2026-77359`, `CVE-2026-137189`).
- **Honest Limits on Autonomous Novelty:** Recognizing that LLMs excel at extending known research (`54%–77%`) but trail humans by `2%–18%` on Orthogonal Novelty (`ONS` — *arXiv:2610.17439*), requiring surgical human direction.

---

## 3. Six Critical Architectural Flaws Identified

### Flaw 1 — Context Drift & Disguised Vendor Lock-In ("Fake Model-Agnosticism")
- Although the prior report included a brief paragraph claiming model-agnosticism, its actual architecture hard-wired:
  - **`Gemini File Search` (`models/gemini-embedding-2`) and `Gemini Native File Slicing`** (Google Gemini API-exclusive features) into its primary retrieval pipeline — breaking completely on `Claude`, `GPT`, open-weight models, or offline servers.
  - **Antigravity-proprietary orchestration and safety mechanisms** (`/boost`, `/swarm`, `/teamwork`, `/learn`, `/grill-me`, `/goal`, `Sidecars`, `hooks.json`) as the core governance plane rather than a thin host adapter.
- **Impact:** Migrating to `Claude Code`, `OpenAI Codex`, `Cursor`, or a headless GPU server would break ~`70%` of the architecture.

### Flaw 2 — Kitchen-Sink Bloat Contradicting `LASAGNA`
- **The Irony:** The prior report explicitly cited `LASAGNA (arXiv:2610.29722)` warning against stacking RAG components and cited Antigravity's `20,000`-token customization budget — and then recommended stacking **`10` MCP servers + `3` persistent background Sidecars (`Qdrant`, `docling-serve`, `Graphiti/Neo4j`) + `ColQwen2.5 / EVIE-4.5B` + `Qwen3-Reranker-4B` + `PaddleOCR-VL-1.6` + `MinerU2.5` + `HippoRAG 2 / LinearRAG / MG²-RAG` + `4` video RAG papers + `Lean 4 Mathlib` + `XERJ` + `6` custom subagents + `4` hooks**.
- **Operational Reality:** That stack consumes `20–40 GB RAM` and `12–24 GB VRAM` idle before running a single graphics experiment, blows past the `20,000`-token tool-schema budget (`30K–60K` tokens), and creates severe CUDA/PyTorch dependency conflicts with `Mitsuba 3 / SlangPy / gsplat`.

### Flaw 3 — Verified First-Party Technical Bugs Against Official Antigravity Specs
Cross-checking against Antigravity's built-in official customization specifications (`agy-customizations/docs/hooks.md`, `mcp_servers.md`) uncovered two concrete implementation bugs:

- **Broken `hooks.json` Schema:** The prior report placed `"command"` directly inside `PreToolUse` and `PostToolUse` matcher objects instead of nesting handlers inside `"hooks": [{ "type": "command", "command": "...", "timeout": 10 }]`. As written, the config fails schema validation.
- **Impossible `PostToolUse` Stall Detector Design:** Official `hooks.md` explicitly specifies that `PostToolUse` **does not receive tool stdout** and only supports `overwriteResult` (which *erases and replaces* the tool output) — it does **not** support `injectSteps`. Injecting recovery instructions there destroys tool output instead of guiding the agent.
- **Fragile Workspace MCP Assumptions:** While `.agents/mcp_config.json` is supported in newer Antigravity docs alongside `~/.gemini/config/mcp_config.json` and plugin configs, it suffered from silent ignores and `$HOME` CWD fallback issues across several 2026 releases (`antigravity-cli#60`), and relying on client-side `enabledTools` to hide 30-tool servers (`lightrag-mcp`) is strictly inferior to a lean stateless CLI (`zrc`) with zero schema tax.

### Flaw 4 — Hard Domain Coupling
- Path Tracing and `3DGS` verifiers (`White Furnace`, `chi2`, `HDR-FLIP`, `SlangPy`, `gsplat`, `ncu`) were woven directly into core layers and hook logic rather than isolated behind a swappable `domains/<domain-id>/` boundary. Switching research domains would force invasive core rewrites.

### Flaw 5 — Missing Four Landmark 2026 Simplification Breakthroughs
- **Karpathy's `autoresearch` (March 2026) & Sakana AI's `ShinkaEvolve` (`ICLR 2026`):** Minimalist Git-ratchet overnight experiment loops and sample-efficient program evolution (`novelty rejection` + bandit model selection).
- **Letta `Context Repositories / MemFS` (Feb 2026) + `SQLite FTS5`:** Git-backed human-readable Markdown/JSON memory with native branching, `git diff`/`git revert` rollback, zero graph-database servers, and full `git clone` portability.
- **Structural Tree Navigation (`PageIndex`) + Model-Agnostic Local Visual Zoom:** Achieving the exact `Skim-Then-Zoom` benefit with zero Gemini API lock-in across any vision LLM.
- **`Meta-Harness` (`arXiv:2603.28052`, March 2026):** Giving outer-loop improvement direct filesystem access to raw execution traces and diffs (outperforming `ACE` by `+7.7` pts and `MCE` by `+8.6` pts using `11.4K` tokens vs. `50.8K`).

### Flaw 6 — Speculative Leaderboard Extrapolations & Over-Reliance on Gemini 4 Caching
- Projecting `Gemini 4 Neon (High)` from `60` to `82–90` on `Artificial Analysis Intelligence Index v5.0.2` conflated closed-book exam scores with domain-specific closed-loop capability.
- Developer telemetry from late Nov–Dec 2026 (`antigravity-cli#1533`) showed Gemini 4 implicit caching exhibits bimodal "all-or-nothing" misses (`0%` hit on shard/gap transitions), proving that minimizing context size itself (`AGENTS.md < 2 KB`) matters more than assuming permanent `95%` cache discounts.
- *(Verification Correction Note: An initial check mistakenly flagged `SplatAtlas (arXiv:2612.03433)` as unindexed due to a crowded query; isolated verification confirmed it was published on `arXiv` on December 2, 2026, and it is properly restored in [Verified References](references.md).)*

---

## 4. Ledger of Rejected Architectures

| Rejected Architecture | Core Concept | Scientific & Engineering Reason for Rejection |
| :--- | :--- | :--- |
| **1. Consumer-GPU `QLoRA` (`7B–14B` on `15–24 GB`)** | Bake the research library into a small open model's weights. | Low reasoning ceiling, higher factual hallucination (*EMNLP 2024*), weak math/coding under `LoRA` (*TMLR 2024*), and catastrophic forgetting on paper updates. |
| **2. Pure `1M` Long-Context Stuffing** | Dump full papers and repositories into a `512K–1M` prompt window. | Accuracy drops sharply from `Context Rot` (*Chroma*) and distracting passages (`LDAR` — *ICLR 2026*); fragile token economics under cache misses. |
| **3. Monolithic `10-MCP / 3-Sidecar` Antigravity Stack** | Stack `Gemini File Slicing`, `Qdrant`, `Neo4j/Graphiti`, `Docling Serve`, `ColQwen`, `Qwen3-Reranker`, `Lean 4`, and `Jupyter MCP` on Day 1. | Violates `LASAGNA` compositionality, locks core logic to Google/Antigravity, wastes `VRAM/RAM`, introduces persistent Jupyter CUDA state leaks, and fails `hooks.json` schema validation. |
| **4. Zero-Human Autonomous AI Scientist** | Let agents choose problems, invent theories, and publish completely unattended. | Fails on Orthogonal Novelty (`ONS` deficit `2%–18%`, *arXiv:2610.17439*) and ignores refuting evidence in `68%` of trajectories (*arXiv:2604.18805*). |
| **5. `Neo4j / Graphiti` as Primary Day-1 Memory** | Maintain a dedicated graph database daemon for every paper and episode. | High operational overhead, no gain over lexical+dense retrieval on direct factual lookup (*ICLR 2026* & *arXiv:2506.06331*), and inferior transparency compared to `Git MemFS + SQLite`. |
| **6. Unconstrained Multi-Agent Swarms** | Spawn `6–10` debating agents for every problem. | Degrades strict sequential reasoning by `-39%` to `-70%` and amplifies errors `17.2×` without centralized coordination (*Nature Machine Intelligence 2026*). |

---

## 5. Summary

While the prior deep-research report collected solid 2025–2026 literature, conversational drift trapped it inside an over-engineered, Antigravity/Gemini-locked stack with broken hook schemas and missing 2026 breakthroughs. Stripping away those flaws and rejected architectures cleared the path for **`ZRC v1.0`**.
