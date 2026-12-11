---
name: zrc-review
description: >-
  Use before promoting a winning hypothesis branch, drafting a verified report, or updating vault/LESSONS.md in ŽYREN AI Research Center (ZRC v1.0).
  Runs zero-extra-cost blind clean-slate critique and deterministic receipt-backed report rendering, and autonomously maintains vault memory files.
---

# ZRC Blind Critique, Autonomous Memory & Verified Reporting (`zrc-review`)

1. Generate a narrative-free critique packet at `$0` extra API cost:
   `uv run zrc critique <run_ulid>` (default `--bundle-only`).
2. Dispatch a **clean-slate subagent** (`invoke_subagent`, zero conversation history — on `Gemini 4 Neon High` / `Gemini 4 Hydrogen High` within your subscription, or a different model family whenever available) to inspect ONLY `critique_bundle.md` and `contact_sheet.webp` and return `PROMOTE` or `REJECT`.
3. Never type experimental metrics by hand in final reports. Write placeholders `{{ledger:<run_ulid>.<metric>}}` and render via:
   `uv run zrc render-report <template.md> -o <report.md>`.
4. **Autonomous Vault Maintenance:** Keep `vault/HYPOTHESES.md`, `vault/DEAD_ENDS.md`, and `vault/LESSONS.md` (strictly `<= 30` active rules / `< 1,500` tokens, evicting weaker rules when full) updated cleanly by yourself without asking the researcher to manually edit them.
