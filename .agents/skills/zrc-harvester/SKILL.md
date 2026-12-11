---
name: zrc-harvester
description: Operate, monitor, switch or create isolated research topics/projects, launch the local Mission Control UI, and promote 24/7 harvested batches from ŽYREN Harvester v1.3 into isolated ŽYREN AI Research Center (ZRC v1.1) projects inside the unified monorepo (d:\PROJECTS\zyren-research-center). Use whenever the user talks conversationally about switching/creating a project or topic, harvesting sources, checking harvester status/errors, opening the harvester UI, pausing/resuming scheduling, or pulling harvested batches into ZRC — handling all commands silently with zero CMD required from the user.
---

# ŽYREN Harvester v1.3 — Zero-CMD Conversational Control Protocol

`ŽYREN Harvester v1.3` lives as a unified `uv` workspace member inside **`d:\PROJECTS\zyren-research-center/harvester/`** (sharing one `.venv` and `uv.lock`, while keeping its own `.harvester/harvester_state.db` and subprocess runtime boundary) and syncs each topic straight into its physically isolated **`ZRC v1.1`** project (`--project <topic_slug>`).

> **Zero-CMD Rule:** NEVER tell the user to open CMD or type `zrc` / `zrc-harvest` commands! When the user speaks naturally (e.g. *"خليك على مشروع agentic AI"* or *"ابدأ مشروع جديد عن الروبوتات"*), execute both the Harvester topic switch/creation AND the ZRC project switch/creation yourself automatically.
> **Security Rule:** NEVER read, print, or expose the contents of `.env` files! Only inspect boolean key presence via `zrc-harvest doctor`.

## Standard Operations (Run inside `d:\PROJECTS\zyren-research-center`)

1. **Switch or Create an Isolated Project/Topic Conversationally (Both Harvester + ZRC):**
   - **Switch existing:** Call `uv run zrc project use <slug>` and update Harvester's active topic (via `POST http://127.0.0.1:8787/api/topics/switch` with CSRF token if UI is running, or via `HarvesterStore.set_watermark("active_topic", slug)`).
   - **Create new:** Provision ZRC project via `uv run zrc project create <slug> --title "<Title>" --use`, create `harvester/topics/<slug>.yaml` from the user's natural-language brief (or call `POST /api/topics/save` if UI is running), and activate it in Harvester so 24/7 harvesting routes straight into `--project <slug>`.
2. **Check Health & Live Telemetry:**
   - `uv run --package zrc-harvester zrc-harvest doctor`
   - `uv run --package zrc-harvester zrc-harvest status`
3. **Run a Single Isolated Harvest Cycle Now:**
   - `uv run --package zrc-harvester zrc-harvest run --once --mode dual --topic <slug> --auto-promote`
4. **Pull All Newly Harvested Batches for a Topic Into Its Isolated `ZRC v1.1` Project:**
   - `uv run --package zrc-harvester zrc-harvest promote --since-watermark --topic <slug>`
   - *(Default indexes GitHub repos as `README + metadata`; pass `--clone-repos` ONLY if explicitly requested.)*
5. **Launch the Local Mission Control Web UI (`http://127.0.0.1:8787`):**
   - Start daemon: `uv run --package zrc-harvester zrc-harvest ui --no-browser` (or user double-clicks `start-harvester.bat`).
6. **Pause / Resume 24/7 Windows Schedule:**
   - Pause: `schtasks /Change /TN "ZRC-Harvester-Hourly" /DISABLE`
   - Resume: `schtasks /Change /TN "ZRC-Harvester-Hourly" /ENABLE`
