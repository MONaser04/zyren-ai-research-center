# AGENTS.md — ŽYREN AI Research Center (ZRC v1.1)

> Static, byte-immutable root protocol (< 2 KB). Do NOT insert dates, counters, or mutable run state here.

## Core Research Rules
1. **Zero-CMD Routing & Instant Resume:** NEVER ask the user to run `zrc` commands—run `zrc` (or `uv run zrc`) yourself (`status`, `project list|use|create`, `doctor`, `ingest`, `search`, `zoom`, `eval`, `critique`, `render-report`, `loop`). When asked where we left off, run `zrc status` directly (never pipe to `Select-Object`) FIRST before git/file scans. Infer active project (`zrc project list|use|create --use`), scope with `--project <slug>`, use `--all-projects` only if asked.
2. **Smart Search Routing & Auto-Capture:** Check `zrc search` in the matched project first, then pick the best online tool automatically (papers -> `literature-search-arxiv`/`paper-finder`; code/blogs/videos -> web search). Archive EVERY relevant source found into that project via `zrc ingest arxiv|web|repo|auto`.
3. **Never Trust Unverified Math or Numbers:**
   - For non-arXiv PDF display equations (0.29/10 in `pdf-parse-bench`) and `[HAS_MATH_OR_FIGURE]` slides, ALWAYS inspect via `zrc zoom`.
   - NEVER hand-type metrics into final reports; expand `{{ledger:<run_ulid>.<metric>}}` via `zrc render-report`.
4. **Immutable Verifiers & Gate 0:** NEVER edit `domains/*/verifiers/`, `eval.py`, or `*/ledger/runs/` during experiments. Lock a Gate 0 baseline receipt before novel hypotheses.
5. **Anti-Confirmation-Bias:** Pre-register pass/fail predicates before `zrc eval`, inspect the 4-panel visual contact sheet, and run `zrc critique <run_ulid> --bundle-only` with a clean-slate cross-family subagent before promotion.
6. **Scaling & Bounded Memory:** Parallelize only decomposable work; keep deep derivations single-threaded. Maintain `DEAD_ENDS.md` and `LESSONS.md` (<= 30 rules, < 1,500 tokens) inside the active `vault/projects/<slug>/`.
