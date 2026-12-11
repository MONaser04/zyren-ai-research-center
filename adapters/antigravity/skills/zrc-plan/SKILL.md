---
name: zrc-plan
description: >-
  Use when starting a new scientific research problem or campaign inside ŽYREN AI Research Center (ZRC v1.0).
  Guides literature ingestion, Gate 0 baseline selection, and locking vault/ANCHOR_SPEC.md with pre-registered falsification predicates.
---

# ZRC Research Planning Protocol (`zrc-plan`)

1. Run `uv run zrc doctor` to confirm workspace health and active compute profile (`smoke` vs. `dev`).
2. Ingest core literature before hypothesizing:
   - Priority 1 (arXiv raw LaTeX): `uv run zrc ingest arxiv <id>`
   - Non-arXiv PDFs: `uv run zrc ingest pdf <path>` (inspect display formulas via `zrc zoom`)
   - PowerPoint decks: `uv run zrc ingest pptx <path>` (preserves raw `a14:m / m:oMath`)
   - Lecture videos: `uv run zrc ingest video <path> --transcript <srt/vtt>`
   - Reference SOTA codebases: `uv run zrc ingest repo <url-or-path>`
3. Search prior knowledge via `uv run zrc search "<query>"` and inspect `vault/DEAD_ENDS.md`.
4. Lock the problem specification in `vault/ANCHOR_SPEC.md` and pin verifiers via `uv run zrc pin-verifiers`.
5. Run Gate 0 baseline (`uv run zrc eval --hypothesis H-000 --suite smoke`) before proposing any novel hypothesis.
