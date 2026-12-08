---
name: zrc-harvester
description: Operate, monitor, switch or create isolated research topics/projects, launch the local Mission Control UI, and promote 24/7 harvested batches from ŽYREN Harvester v1.3 (isolated worktree d:\PROJECTS\zrc-harvester-wt) into isolated Zyren Research Center (ZRC v1.1) projects. Use whenever the user talks conversationally about switching/creating a project or topic, harvesting sources, checking harvester status/errors, opening the harvester UI, pausing/resuming scheduling, or pulling harvested batches into ZRC — handling all commands silently with zero CMD required from the user.
---

# ŽYREN Harvester v1.3 — Zero-CMD Conversational Control Protocol

`ŽYREN Harvester v1.3` runs on dedicated branch `harvester` inside the isolated Git worktree **`d:\PROJECTS\zrc-harvester-wt`** and syncs each topic into its physically isolated **`ZRC v1.1`** project (`--project <topic_slug>`).

> **Zero-CMD Rule:** NEVER tell the user to open CMD or type `zrc` / `zrc-harvest` commands! When the user speaks naturally (e.g. *"خليك على مشروع agentic AI"* or *"ابدأ مشروع جديد عن الروبوتات"*), execute both the Harvester topic switch/creation AND the ZRC project switch/creation yourself automatically.
> **Security Rule:** NEVER read, print, or expose the contents of `.env` files! Only inspect boolean key presence via `zrc-harvest doctor`.

## Standard Operations (Run via `uv run --directory d:\PROJECTS\zrc-harvester-wt\harvester`)

1. **Switch or Create an Isolated Project/Topic Conversationally (Both Harvester + ZRC):**
   - **Switch existing:** Call `uv run zrc project use <slug>` in `d:\PROJECTS\zyren-research-center`, and update Harvester's active topic (via `POST http://127.0.0.1:8787/api/topics/switch` with CSRF token if UI is running, or via `HarvesterStore.set_watermark("active_topic", slug)`).
   - **Create new:** Provision ZRC project via `uv run zrc project create <slug> --title "<Title>" --use`, create `d:\PROJECTS\zrc-harvester-wt\harvester\topics\<slug>.yaml` from the user's natural-language brief (or call `POST /api/topics/save` if UI is running), and activate it in Harvester so 24/7 harvesting routes straight into `--project <slug>`.
2. **Check Health & Live Telemetry:**
   - `zrc-harvest doctor`
   - `zrc-harvest status`
3. **Run a Single Isolated Harvest Cycle Now:**
   - `zrc-harvest run --once --mode dual --topic <slug> --auto-promote --zrc-root d:\PROJECTS\zyren-research-center`
4. **Pull All Newly Harvested Batches for a Topic Into Its Isolated `ZRC v1.1` Project:**
   - `zrc-harvest promote --since-watermark --topic <slug> --zrc-root d:\PROJECTS\zyren-research-center`
   - *(Default indexes GitHub repos as `README + metadata`; pass `--clone-repos` ONLY if explicitly requested.)*
5. **Launch the Local Mission Control Web UI (`http://127.0.0.1:8787`):**
   - Start daemon: `zrc-harvest ui --no-browser --zrc-root d:\PROJECTS\zyren-research-center`
   - Inform the user it is live on `http://127.0.0.1:8787`.
6. **Pause / Resume 24/7 Windows Schedule:**
   - Pause: `schtasks /Change /TN "ZRC-Harvester-Hourly" /DISABLE`
   - Resume: `schtasks /Change /TN "ZRC-Harvester-Hourly" /ENABLE`
