---
name: zrc-review
description: >-
  Use before promoting a winning hypothesis branch, drafting a verified report, or updating project memory in ŽYREN AI Research Center (ZRC v1.1).
  Runs zero-extra-cost blind clean-slate critique and deterministic receipt-backed report rendering, and autonomously maintains vault/projects/<slug>/ memory files.
---

# ZRC Blind Critique, Autonomous Memory & Verified Reporting (`zrc-review`)

1. Ensure the active isolated project matches the user's current work (`uv run zrc project list` / `uv run zrc project use <slug>`—never ask the user to run CLI commands).
2. Generate a narrative-free critique packet at `$0` extra API cost:
   `uv run zrc critique <run_ulid>` (default `--bundle-only`).
3. Dispatch a **clean-slate subagent** (`invoke_subagent`, zero conversation history — on a different model family whenever available) to inspect ONLY `critique_bundle.md` and `contact_sheet.webp` and return `PROMOTE` or `REJECT`.
4. Never type experimental metrics by hand in final reports. Write placeholders `{{ledger:<run_ulid>.<metric>}}` and render via:
   `uv run zrc render-report <template.md> -o <report.md>`.
5. **Autonomous Project Vault Maintenance:** Keep `vault/projects/<slug>/HYPOTHESES.md`, `DEAD_ENDS.md`, and `LESSONS.md` (strictly `<= 30` active rules / `< 1,500` tokens, evicting weaker rules when full) updated cleanly by yourself without asking the researcher to manually edit them.
