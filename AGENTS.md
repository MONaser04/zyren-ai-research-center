# AGENTS.md — Zyren Research Center (ZRC v1.1)

> Static, byte-immutable root protocol (< 2 KB). Do NOT insert dates, counters, or mutable run state here.

## Core Research Rules
1. **Zero-CMD Auto-Project Routing:** NEVER ask the user to open CMD or type `zrc` commands—run `zrc` yourself (`project list|use|create`, `doctor`, `ingest`, `search`, `zoom`, `eval`, `critique`, `render-report`, `loop`). Infer the user's project from natural language: inspect `zrc project list`, switch automatically via `zrc project use <slug>` (or `zrc project create <slug> --use` for a new field), and scope commands with `--project <slug>`. Use `--all-projects` ONLY if explicitly requested.
2. **Smart Search Routing & Auto-Capture:** Check `zrc search` in the matched project first, then pick the best online tool automatically (papers -> `literature-search-arxiv`/`paper-finder`; code/blogs/videos -> web search). Archive EVERY relevant source found into that project via `zrc ingest arxiv|web|repo|auto`.
3. **Never Trust Unverified Math or Numbers:**
   - For non-arXiv PDF display equations (0.29/10 in `pdf-parse-bench`) and `[HAS_MATH_OR_FIGURE]` slides, ALWAYS inspect via `zrc zoom`.
   - NEVER hand-type metrics into final reports; expand `{{ledger:<run_ulid>.<metric>}}` via `zrc render-report`.
4. **Immutable Verifiers & Gate 0:** NEVER edit `domains/*/verifiers/`, `eval.py`, or `*/ledger/runs/` during experiments. Lock a Gate 0 baseline receipt before novel hypotheses.
5. **Anti-Confirmation-Bias:** Pre-register pass/fail predicates before `zrc eval`, inspect the 4-panel visual contact sheet, and run `zrc critique <run_ulid> --bundle-only` with a clean-slate cross-family subagent before promotion.
6. **Scaling & Bounded Memory:** Parallelize only decomposable work; keep deep derivations single-threaded. Maintain `DEAD_ENDS.md` and `LESSONS.md` (<= 30 rules, < 1,500 tokens) inside the active `vault/projects/<slug>/`.
