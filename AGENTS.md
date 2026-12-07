# AGENTS.md — Zyren Research Center (ZRC v1.0)

> Static, byte-immutable root protocol (< 2 KB). Do NOT insert dates, counters, or mutable run state here.

## Core Research Rules
1. **CLI-First Control Plane:** Use `zrc` (`doctor`, `ingest auto|arxiv|pdf|pptx|video|web|repo`, `search`, `zoom`, `eval`, `critique`, `render-report`, `loop`).
2. **Smart Search Routing & Auto-Capture:** When researching any topic, ALWAYS check `zrc search` first, then automatically pick the best online tool without waiting to be told (academic papers -> `literature-search-arxiv`/`paper-finder`; code/blogs/videos -> web search). Archive EVERY relevant source found (even weak leads) into ZRC via `zrc ingest arxiv|web|repo|auto` so nothing is lost.
3. **Never Trust Unverified Math or Numbers:**
   - For non-arXiv PDF display equations (0.29/10 in `pdf-parse-bench`) and `[HAS_MATH_OR_FIGURE]` slides, ALWAYS inspect via `zrc zoom`.
   - NEVER hand-type metrics into final reports; expand `{{ledger:<run_ulid>.<metric>}}` via `zrc render-report`.
4. **Immutable Verifiers & Gate 0:** NEVER edit `domains/*/verifiers/`, `eval.py`, or `vault/ledger/runs/` during experiments. Lock a Gate 0 baseline receipt before novel hypotheses.
5. **Anti-Confirmation-Bias:** Pre-register pass/fail predicates before `zrc eval`, inspect the 4-panel visual contact sheet, and run `zrc critique <run_ulid> --bundle-only` with a clean-slate cross-family subagent before promotion.
6. **Scaling & Bounded Memory:** Use parallel workers only for decomposable work; keep deep derivations single-threaded. Log dead ends in `vault/DEAD_ENDS.md`; cap `vault/LESSONS.md` at <= 30 rules (< 1,500 tokens).
