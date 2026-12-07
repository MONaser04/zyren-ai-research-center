---
name: zrc-harvester
description: Operate, monitor, configure topics, launch the local Mission Control UI, and promote 24/7 harvested research batches from ZRC Harvester v1.0 (isolated worktree d:\PROJECTS\zrc-harvester-wt) into Zyren Research Center (ZRC v1.0). Use whenever the user asks to harvest sources, check harvester status/errors, open the harvester UI, add/change a 24/7 topic, pause/resume scheduling, or pull harvested batches into ZRC.
---

# ZRC Harvester v1.0 — Conversational Control Protocol

`ZRC Harvester v1.0` runs on dedicated branch `harvester` inside the isolated Git worktree **`d:\PROJECTS\zrc-harvester-wt`** so main `ZRC v1.0` (`d:\PROJECTS\zyren-research-center`) stays completely clean.

> **Security Rule:** NEVER read, print, or expose the contents of `.env` files! Only inspect boolean key presence via `zrc-harvest doctor`.

## Standard Operations (Run via `uv run --directory d:\PROJECTS\zrc-harvester-wt\harvester`)

1. **Check Health & Live Telemetry:**
   - `zrc-harvest doctor`
   - `zrc-harvest status`
2. **Run a Single Hourly Harvest Cycle Now:**
   - `zrc-harvest run --once --topic <slug> --zrc-root d:\PROJECTS\zyren-research-center`
3. **Pull All Newly Harvested Batches Into `ZRC v1.0`:**
   - `zrc-harvest promote --since-watermark --zrc-root d:\PROJECTS\zyren-research-center`
   - *(Default indexes GitHub repos as `README + metadata`; pass `--clone-repos` ONLY if the user explicitly asks to clone repositories.)*
4. **Launch the Local Mission Control Web UI (`http://127.0.0.1:8787`):**
   - Start daemon: `zrc-harvest ui --no-browser --zrc-root d:\PROJECTS\zyren-research-center`
   - Open `http://127.0.0.1:8787` or inform the user it is live on localhost.
5. **Add or Change a 24/7 Research Topic:**
   - Create/update `d:\PROJECTS\zrc-harvester-wt\harvester\topics\<slug>.yaml` from the user's single high-level prompt, then run `zrc-harvest plan --topic <slug> --refresh`.
6. **Pause / Resume 24/7 Windows Schedule:**
   - Pause: `schtasks /Change /TN "ZRC-Harvester-Hourly" /DISABLE`
   - Resume: `schtasks /Change /TN "ZRC-Harvester-Hourly" /ENABLE`
