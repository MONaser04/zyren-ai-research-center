# OpenCode v2.x Optional Skill — `ZRC Harvester v1.0`

Use this lightweight wrapper whenever controlling `ZRC Harvester v1.0` from `OpenCode v2.x` (zero lock-in; calls the exact same guarded Python engine).

- **Doctor Check:** `uv run --directory d:\PROJECTS\zrc-harvester-wt\harvester zrc-harvest doctor`
- **Status Telemetry:** `uv run --directory d:\PROJECTS\zrc-harvester-wt\harvester zrc-harvest status`
- **Single Hourly Run:** `uv run --directory d:\PROJECTS\zrc-harvester-wt\harvester zrc-harvest run --once --topic path-tracing-neural-rendering --zrc-root d:\PROJECTS\zyren-research-center`
- **Promote New Batches Into ZRC v1.0:** `uv run --directory d:\PROJECTS\zrc-harvester-wt\harvester zrc-harvest promote --since-watermark --zrc-root d:\PROJECTS\zyren-research-center`
- **Launch Local Mission Control UI:** `uv run --directory d:\PROJECTS\zrc-harvester-wt\harvester zrc-harvest ui --zrc-root d:\PROJECTS\zyren-research-center`
