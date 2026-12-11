---
name: zrc-plan
description: >-
  Use when starting a new scientific research problem, project, or campaign inside ŽYREN AI Research Center (ZRC v1.1).
  Automatically creates or switches to an isolated ZRC project from the user's natural language (zero CMD required),
  guides literature ingestion, Gate 0 baseline selection, and locks vault/projects/<slug>/ANCHOR_SPEC.md with pre-registered falsification predicates.
---

# ZRC Research Planning Protocol (`zrc-plan`)

**Zero-CMD Rule:** NEVER tell the user to open CMD or run `zrc` commands manually — execute every step yourself based on their natural-language request.

1. **Auto-Route or Provision Isolated Project:**
   - Run `uv run zrc project list`.
   - If the user is starting a new research field/project, derive a clean lowercase slug (e.g. `agentic-ai-systems`) and run `uv run zrc project create <slug> --title "<Title>" --use`.
   - If continuing an existing project, switch automatically via `uv run zrc project use <slug>`.
2. Run `uv run zrc doctor` to confirm workspace health, active project hygiene, and compute profile (`smoke` vs. `dev`).
3. Ingest core literature into the active project (`--project <slug>`) before hypothesizing:
   - Priority 1 (arXiv raw LaTeX): `uv run zrc ingest arxiv <id> --project <slug>`
   - Non-arXiv PDFs: `uv run zrc ingest pdf <path> --project <slug>` (inspect display formulas via `zrc zoom`)
   - PowerPoint decks: `uv run zrc ingest pptx <path> --project <slug>` (preserves raw `a14:m / m:oMath`)
   - Lecture videos: `uv run zrc ingest video <path> --transcript <srt/vtt> --project <slug>`
   - Reference SOTA codebases: `uv run zrc ingest repo <url-or-path> --project <slug>`
4. Search prior knowledge via `uv run zrc search "<query>"` and inspect `vault/projects/<slug>/DEAD_ENDS.md`.
5. Lock the problem specification in `vault/projects/<slug>/ANCHOR_SPEC.md` and pin verifiers via `uv run zrc pin-verifiers` (when a domain pack applies).
6. Run Gate 0 baseline (`uv run zrc eval --hypothesis H-000 --suite smoke`) before proposing any novel hypothesis.
