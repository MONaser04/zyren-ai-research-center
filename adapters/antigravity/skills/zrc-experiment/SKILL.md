---
name: zrc-experiment
description: >-
  Use when executing, diagnosing, or iterating on a scientific experiment or candidate algorithm in ŽYREN AI Research Center (ZRC v1.0).
  Enforces pre-registered predicates, 4-panel visual diagnostic inspection, and parallel-vs-sequential scaling discipline.
---

# ZRC Experiment & Diagnostic Loop (`zrc-experiment`)

1. **Sequential vs. Parallel Rule:** Keep strict mathematical derivations and kernel debugging in a single deep thread; use parallel subagents only for decomposable sweeps (multiple scenes or literature axes).
2. **Pre-Register Predicate:** Always pass `--metric`, `--op`, and `--threshold` to `uv run zrc eval` before evaluating a candidate.
3. **Inspect Visually:** Immediately inspect the generated 4-panel diagnostic contact sheet (`contact_sheet.webp`) using your native image reader to catch fireflies, bias floors, or localized energy leaks.
4. **Respect `[STALL_BREAKER]`:** If `zrc eval` appends `[STALL_BREAKER]` at the output tail, stop repeating minor tweaks, log the failure in `vault/DEAD_ENDS.md`, and pivot hypothesis direction.
5. **Never Touch Verifiers:** Do not edit `domains/*/verifiers/` or `eval.py` during experiments; `engine/` rejects tampered verifier SHAs automatically.
