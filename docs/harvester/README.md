<div align="center">

# ŽYREN Harvester (`ZRC Harvester v1.1`) — Architecture & Operations Guide

**Portable, 100% Free Multi-Source, Dual-Direction Autonomous Research Engine & Local Mission Control UI**

[![Release](https://img.shields.io/badge/Release-v1.1.0-6366F1?style=for-the-badge)]()
[![Free Sources](https://img.shields.io/badge/Free%20APIs-12%2B%20Multi--Modal%20Sources-10B981?style=for-the-badge)]()
[![Tests](https://img.shields.io/badge/Tests-24%2F24%20Passing-10B981?style=for-the-badge)]()
[![License](https://img.shields.io/badge/License-MIT-0B101E?style=for-the-badge)]()

</div>

---

For the complete standalone Quick Start, 12+ Free Source Matrix, Environment Template (`.env.example`), CLI Reference, and Security Policy, see **[`harvester/README.md`](../../harvester/README.md)**.

## Design & Audit Documentation Map

| Document | Scope & Purpose |
| :--- | :--- |
| [Standalone Package README](../../harvester/README.md) | Complete GitHub-ready guide covering all `12+` free sources, `NVIDIA Nemotron 3.5` calibration, `Pending Sync` UI, Quick Start, and CLI reference. |
| [01 — Platform Comparison & December 2026 SOTA Audit](01-platform-and-sota-audit.md) | Verified NVIDIA NIM `40 RPM` limits, `OpenCode v2.x` vs. `n8n` vs. `Python Async` analysis, and API/legal realities for all scholarly, video, web, and community sources. |
| [02 — Red-Team Audit & Hardening Record](02-red-team-audit.md) | Transparent record of all production-killing failure modes caught across internal and external adversarial reviews and their root-cause fixes. |
| [03 — Final Architecture Specification](03-final-architecture.md) | Complete engineering blueprint covering the 4-agent topology, SQLite NIM gateway, 4-tier modality-partitioned dedup, direction-aware hybrid ranking, typed promotion bridge, and Mission Control UI. |
| [04 — Master Execution Plan (`Phases H1 → H5`)](04-execution-plan.md) | Implementation roadmap, repository layout, `models.yaml` / `topic.yaml` / `MANIFEST.json` contracts, Mission Control UI, and verification exit gates. |
| [Verified References (December 2026)](references.md) | Categorized primary sources covering NVIDIA NIM, OpenAlex, arXiv, GitHub, YouTube/`yt-dlp`, SQLite WAL queues, and legal boundaries. |
