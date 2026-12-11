# OpenCode v2.x Optional Skill — `ŽYREN Harvester v1.3` (Unified Monorepo)

Use this lightweight wrapper whenever controlling `ŽYREN Harvester v1.3` from `OpenCode v2.x` inside the unified `ŽYREN AI Research Center` workspace (zero lock-in; calls the exact same guarded Python engine).

- **Doctor Check:** `uv run --package zrc-harvester zrc-harvest doctor`
- **Status Telemetry:** `uv run --package zrc-harvester zrc-harvest status`
- **Single Dual-Direction Cycle:** `uv run --package zrc-harvester zrc-harvest run --once --mode dual --topic path-tracing-neural-rendering --auto-promote`
- **Promote New Batches Into Isolated ZRC v1.1 Project:** `uv run --package zrc-harvester zrc-harvest promote --since-watermark --topic path-tracing-neural-rendering`
- **Launch Local Mission Control UI:** `uv run --package zrc-harvester zrc-harvest ui`
