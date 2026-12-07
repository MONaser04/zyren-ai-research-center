# Multi-Round Adversarial Self-Critique (Red-Team Audit)

> **Purpose:** To prevent confirmation bias and architectural drift in our *own* design, our initial draft architecture (*Pre-Release Draft 0.1*) underwent **three adversarial review rounds**: (1) an internal dual-critic attack by a *Hostile Architecture Critic* and a *Skeptical Minimalist Architect*, (2) an external counter-critique against our hardened draft, and (3) a final verification pass closing remaining edge cases. Every real flaw uncovered and its resolution in **`ZRC v1.0`** is transparently documented below.

---

## 1. Round 1 — Internal Dual-Critic Red-Team (`12` Flaws Resolved)

Our initial draft eliminated explicit Gemini API lock-in and heavy Neo4j/Docling servers, but the dual internal audit exposed **12 genuine engineering flaws** — proving we had smuggled ~40%–70% of `LASAGNA` complexity back under "optional" labels while overlooking real concurrency, security, and rendering diagnostics traps.

### Critical Blockers Resolved

| ID | Flaw in Pre-Release Draft 0.1 | Concrete Failure Mode | Root-Cause Fix in `ZRC v1.0` |
| :--- | :--- | :--- | :--- |
| **RT-01** | **Security Theater in Writable `SHA-256` Chain & Hook Locks** | Any agent with shell access could edit `ledger.jsonl`, recompute hashes in 3 lines of Python, shadow imports via `PYTHONPATH`, or hardcode White Furnace scene cheats. | **4-Layer Integrity:** (1) Hermetic `python -I` verifier execution pinned against human-approved `git tree SHA`; (2) fast dev suite vs. **blind sealed held-out scenes**; (3) privilege-separated `Ed25519` signing in Phase 1; (4) deterministic report rendering (`zrc render-report` expanding `{{ledger:<ulid>.<metric>}}`). |
| **RT-02** | **Split-Brain & Hash-Chain Forks Under Parallelism** | Linear `ledger.jsonl`, monolithic `hep_registry.json`, and a single global stall file fork and collide across parallel `git worktree` runs or `/swarm` workers. | **Conflict-Free Per-Run Files:** Immutable `vault/ledger/runs/<ulid>.receipt.json` + append-only `vault/hep/events/<ulid>_<worker>.json` + `.zrc/lease.lock` + per-`(session_id, worker_id)` stall counters. |
| **RT-03** | **Embedded DB Lock Crashes & Process Multiplication** | `QdrantClient(path=...)` holds an exclusive `portalocker` lock (`BlockingIOError` on a second window or `/swarm` worker); `stdio MCP` spawns 8 heavy Python processes; `SQLite WAL` corrupts over `SSHFS`/`WSL /mnt/c/`. | **Delete `Qdrant-local` Permanently:** Single native-NVMe **`SQLite WAL + FTS5`** (`busy_timeout=15000ms`), accessed via a **stateless `zrc` CLI** (with optional ultra-thin MCP bridge). |
| **RT-04** | **VRAM Contention & Corrupted GPU Benchmarks** | Resident `ColQwen` (`6–16 GB`) + `Qwen3-Reranker` (`8 GB`) cause instant OOM alongside `3DGS`/`Mitsuba`, and concurrent retrieval silently corrupts `ncu` roofline & frame-time measurements. | **Zero-VRAM Core Law:** `engine/` is **100% CPU-only** in an isolated `uv` environment (zero `PyTorch/CUDA` imports), plus an exclusive cross-platform GPU mutex (`filelock`). |
| **RT-05** | **Prefix-Cache Busting via `PreInvocation` Injection & Heavy MCP Schemas** | Mutating system/pre-invocation prompts when `stall_count >= 3` invalidates 100% of KV prefix cache; static 6–8 tool MCP schemas waste ~2,500 tokens per turn across shell-capable hosts. | **Immutable Prefix Contract:** Static `< 2 KB` `AGENTS.md`, `0`-schema CLI control plane, and `[STALL_BREAKER]` directives appended strictly at the **context tail** of `zrc eval` output. |
| **RT-06** | **Smuggled `LASAGNA` Bloat & Dual Competing Runtimes on Day 1** | Bundling `ColQwen`, `Reranker`, `LDAR`, `LinearRAG`, `ShinkaEvolve`, `TransHarness`, 11 upfront verifiers, and 4 host adapters before running Experiment #1. | **Guilty-Until-Proven-Needed Discipline:** Ship a lean, immediately bootable **Phase 0A** (`~20%` complexity → `~85%` leverage), unlocking advanced modules strictly via quantitative ablation gates. |

### High-Priority Fixes Resolved

| ID | Flaw in Pre-Release Draft 0.1 | Root-Cause Fix in `ZRC v1.0` |
| :--- | :--- | :--- |
| **RT-07** | **Governance Leaked into `adapters/antigravity/`** | Moved 100% of verification, blind critique, stall detection, and report rendering into `engine/`; host adapters remain thin, non-load-bearing UX wrappers. |
| **RT-08** | **Disk & Token Explosion From Pre-Rendered 300-DPI PNGs** | Strict `Git` (small text/JSON) vs. gitignored `.zrc/blobs/` split; lazy `< 25ms` on-demand `PyMuPDF` rendering capped at `1024px WebP q82` (`500 MB LRU`) + stateless `--extract` mode. |
| **RT-09** | **Unbounded Overnight Spend in `zrc loop`** | Mandatory `budget.yaml` circuit breakers (`max_usd_per_run`, `max_tokens_per_step`, `max_wall_minutes`, `max_consecutive_build_fails=3`, `max_no_improve_evals=10`, `4 KB` deterministic log truncation). |
| **RT-10** | **Confirmation Bias in Self-Reported `HEP` Updates** | Pre-registered executable falsification predicates evaluated **deterministically in `engine/`** (revoking LLM authority to self-mark `SUPPORTED`) + zero-history **Blind Cross-Family Critic** (`zrc critique`). |
| **RT-11** | **Cross-OS Hashing & `ncu` Permission/Hang Traps** | `.gitattributes` enforcing `* text=auto eol=lf`, Git tree SHA pinning, `NVTX`-scoped single-launch `ncu` (`60s` timeout) with graceful `CUDA Events / nvidia-smi` fallback on `ERR_NVGPUCTRPERM`. |
| **RT-12** | **Missing Visual Render Diagnostics, Reference Repos & Gate 0** | Mandatory **4-Panel Visual Diagnostic Contact Sheet** (`Reference | Candidate | False-Color Error Map | 4× Worst-Tile Crop`) on every `zrc eval`, first-class `vault/repos/` code search, **Gate 0 baseline reproduction**, and **Equal-Time / Equal-SPP Pareto** scoring with `95%` paired bootstrap CIs. |

---

## 2. Rounds 2 & 3 — External Counter-Critique & Final Verification Audit

Following Round 1, our hardened design underwent an external adversarial review, and every claim from that review was independently fact-checked against December 2026 primary sources.

### Verified Catches Accepted into `ZRC v1.0`

| ID | Verified Catch | Resolution in `ZRC v1.0` |
| :--- | :--- | :--- |
| **R2-01** | Removing `.pptx` and video ingestion dropped an explicit multimodal requirement. | Restored both at **`0 GB VRAM`**: `pptx.py` + `video.py` (`.srt/.vtt` or one-time CPU `faster-whisper` batch + lazy `ffmpeg` frame zoom) inside the same `SQLite FTS5` store. |
| **R2-02** | `python-pptx` silently drops PowerPoint `OMML` math (`a14:m / m:oMath` and `mc:AlternateContent`, per `docling#4603`). | `pptx.py` parses raw slide XML directly to extract `m:oMath` equations and tags math/figure slides with `[HAS_MATH_OR_FIGURE]` (with optional `LibreOffice` slide rendering for visual zoom). |
| **R2-03** | `pymupdf4llm` collapses on non-`arXiv` display equations (`0.29 / 10` on `657` display formulas vs. `6.50 / 10` on `1,413` inline formulas; weighted `4.53 / 10` in `phorn1/pdf-parse-bench`). | Enforced a 3-tier policy: `arXiv LaTeX` first → `pymupdf4llm` for text/TOC with **mandatory `zrc zoom`** on display equations → optional isolated offline `Docling/MinerU` batch for heavy non-`arXiv` scans. |
| **R2-04** | `zrc critique` calling external `LiteLLM` APIs causes double billing when `Claude Opus 5.5` is already included in an Antigravity subscription. | Implemented dual-mode `zrc critique`: **`--bundle-only` default** (`$0` extra API cost via a clean-slate cross-family subagent) + `--api` optional for unattended headless loops. |
| **R2-05** | `fcntl.flock` breaks on Windows; Antigravity `CLI v1.5.25` switched user `PreToolUse` hooks to `fail open`; Antigravity `App v2.36.0` on Windows 11 freezes if hook stdout emits non-`UTF-8` or PowerShell quoting mangles JSON. | Switched locking to cross-platform **`filelock`** + added a `local-smoke` Windows profile; hardened hook scripts with `json.dumps(..., ensure_ascii=True)`, `PYTHONUTF8=1`, explicit `exit 0` + `{"decision": "deny"}`, direct `python` invocation (avoiding `python3` Store stubs and PowerShell wrappers), and active App tool matcher `write_file|edit_file`. |
| **R2-06** | `SplatAtlas (arXiv:2612.03433)` was verified as published Dec 2, 2026; Phase 0 benefits from a 2-day bootable split. | Restored `SplatAtlas` in [Verified References](references.md) and split Phase 0 into **`Phase 0A` (2-day bootable core → immediate Gate 0)** and **`Phase 0B` (demand-driven deep verifiers + `--semantic`)**. |

### Counter-Critique Claims Audited & Rejected / Refined

| Claim Audited | Evidence-Backed Resolution |
| :--- | :--- |
| **Bolting `sqlite-vec + FastEmbed` into every default `zrc search` with `RRF`** | Rejected blind Day-1 `RRF` because it triggers both **`The Fusion Tax` (`13%–48%` query degradation)** without a GPU reranker and **`1.5–4s` ONNX cold-start latency** per stateless CLI command. Instead, `Phase 0A` stays instant (`FTS5` + agentic query expansion), and `Phase 0B` adds opt-in `--semantic` (`sqlite-vec int8` + thread-pinned `FastEmbed`) returning **two separate ranked lists** so the frontier LLM acts as a zero-VRAM listwise reranker. |
| **Claiming `CLI-First` breaks Antigravity Sandbox networking** | Overstated: `90%` of `zrc` commands (`search`, local `zoom`, `eval`, `critique --bundle-only`, `render-report`) are **100% offline**. For `zrc ingest`, Antigravity's Sandbox supports domain allow-lists (`read_url` domains like `arxiv.org`, `github.com`) without opening full terminal network access. |
| **Demanding full container/UID isolation inside a 2-day Phase 0** | Internal contradiction resolved cleanly: `Phase 0` explicitly documents its interactive trust boundary (`python -I + git diff` + human review), while privilege-separated `Ed25519` + sealed suites activate in `Phase 1` for unattended overnight loops. |

---

## 3. Summary

Three rigorous rounds of adversarial review transformed an early draft into **`ZRC v1.0`**: zero VRAM contention, zero daemon sprawl, full multimodal coverage (`arXiv LaTeX`, `PDF`, `PPTX OMML`, `Video`, `Repos`), native Windows + Linux portability, real anti-reward-hacking, visual experiment diagnostics, and zero-extra-cost blind cross-family critique.
