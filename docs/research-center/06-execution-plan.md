# Master Execution Plan — ŽYREN AI Research Center (`ZRC v1.0`)

> **Status:** Active build specification for **`ZRC v1.0`**. Every file path, JSON/YAML contract, hook schema, cross-platform safeguard, and automated/practical verification gate is defined with zero ambiguity.

---

## 1. Target Repository Structure (`ZRC v1.0`)

```text
zyren-research-center/
├── README.md                                 # GitHub-ready executive overview
├── AGENTS.md                                 # Immutable root agent protocol (<2 KB, cache-safe)
├── .python-version                           # Pinned to 3.12 for rock-solid binary wheels
├── .gitattributes                            # Enforces * text=auto eol=lf across Windows/Linux
├── .gitignore                                # Excludes .zrc/blobs/, .zrc/runtime/, *.db*, caches
├── pyproject.toml                            # CPU-only core engine dependencies via uv (0 PyTorch/CUDA)
├── budget.yaml                               # Mandatory spend, token, wall-time, and stall circuit breakers
├── docs/                                     # Complete English research, audits, architecture, plan, references
├── engine/                                   # Model-, host-, and domain-agnostic deterministic core
│   └── zrc/
│       ├── __init__.py
│       ├── cli.py                            # Stateless CLI: doctor|ingest|search|zoom|eval|critique|render-report|loop
│       ├── config.py                         # Project root discovery, budget.yaml & settings loader
│       ├── storage/
│       │   ├── db.py                         # SQLite WAL + FTS5 (+ opt-in sqlite-vec) on local NVMe
│       │   ├── blobs.py                      # SHA-256 content-addressed .zrc/blobs/, sources.lock.json, 500MB LRU
│       │   └── receipts.py                   # Conflict-free <ulid>.receipt.json, HEP events, optional Ed25519
│       ├── ingest/
│       │   ├── arxiv.py                      # Priority 1: raw arXiv LaTeX source extraction
│       │   ├── pdf.py                        # CPU pymupdf4llm + TOC tree + display-math zoom markers
│       │   ├── pptx.py                       # python-pptx + raw XML a14:m/m:oMath/mc:AlternateContent parser
│       │   ├── video.py                      # .srt/.vtt transcript indexing + lazy ffmpeg frame extraction
│       │   ├── repos.py                      # Shallow repo clone + ripgrep (with pure-Python regex fallback)
│       │   └── zoom.py                       # Lazy <25-150ms PyMuPDF/ffmpeg WebP crop (<=1024px) + --extract
│       ├── runner/
│       │   ├── evaluator.py                  # Hermetic python -I runner + git tree SHA pin + receipt emitter
│       │   ├── predicates.py                 # Deterministic SUPPORTED | FALSIFIED | INCONCLUSIVE calculator
│       │   ├── stall.py                      # Per-(session_id, worker_id) stall tracker -> tail [STALL_BREAKER]
│       │   ├── ratchet.py                    # Budget-guarded Git-worktree overnight ratchet (zrc loop)
│       │   └── gpu_lock.py                   # Cross-platform exclusive GPU/workspace lock via filelock
│       ├── critic/
│       │   └── blind_review.py               # Dual-mode: --bundle-only ($0 default) + --api (headless optional)
│       ├── reporting/
│       │   └── renderer.py                   # Deterministic {{ledger:<ulid>.<metric>}} report renderer
│       └── mcp_bridge.py                     # Optional ultra-thin 2-tool stdio MCP bridge
├── vault/                                    # Git-tracked lightweight text/JSON epistemic memory
│   ├── ANCHOR_SPEC.md                        # Immutable problem spec, Gate 0 baseline, and pinned verifier SHA
│   ├── HYPOTHESES.md                         # Human-readable active hypotheses table
│   ├── DEAD_ENDS.md                          # Confirmed dead ends (injected into blind critique)
│   ├── LESSONS.md                            # Bounded atomic playbook (<=30 active rules / <1,500 tokens)
│   ├── sources.lock.json                     # SHA-256 manifest of all ingested papers, slides, videos, repos
│   ├── hep/events/                           # Conflict-free per-event hypothesis transitions
│   └── ledger/runs/                          # Conflict-free per-run signed/verified receipts
├── domains/                                  # Swappable domain packs (isolated domain logic)
│   └── path-tracing-neural-rendering/
│       ├── INVARIANTS.md                     # Energy conservation, reciprocity, AD, equal-time Pareto laws
│       ├── BASELINE.md                       # Gate 0 baseline spec (local-smoke & Linux GPU Mitsuba/Slang/gsplat)
│       ├── eval.py                           # Deterministic evaluator + 4-panel visual diagnostic contact sheet
│       ├── verifiers/
│       │   ├── symbolic_ast.py               # AST-whitelist SymPy + Pint in 5s/512MB subprocess (CVE-safe)
│       │   ├── transport.py                  # White Furnace, Helmholtz reciprocity, chi2, relMSE 3-order slope
│       │   ├── perceptual.py                 # HDR/LDR-FLIP (or calibrated fallback), PSNR/SSIM, 95% bootstrap CI
│       │   ├── contact_sheet.py              # [Reference | Candidate | Error Heatmap | 4x Worst Tile] + slope plot
│       │   └── hardware_ncu.py               # slangc + NVTX-scoped ncu (60s) + CUDA Events/CPU timing fallback
│       └── skills/                           # Domain SKILL.md runbooks
├── adapters/
│   └── antigravity/                          # Thin, non-load-bearing Antigravity App 2.0 adapter
│       ├── hooks.json                        # Valid nested schema, Windows-safe direct python, write_file|edit_file
│       ├── hooks/
│       │   ├── guard_verifiers.py            # ensure_ascii=True, PYTHONUTF8=1, explicit exit 0 + deny (fail-open safe)
│       │   └── stop_reminder.py              # Checks continuationActive, ensure_ascii=True
│       └── skills/
│           ├── zrc-plan/SKILL.md             # Maps /plan /grill-me -> ANCHOR_SPEC.md
│           ├── zrc-experiment/SKILL.md       # Maps zrc eval + visual zoom + /boost vs /swarm rules
│           └── zrc-review/SKILL.md           # Maps zrc critique --bundle-only + zrc render-report
├── .agents/skills/                           # Root open-standard skills symlink/copy for universal host discovery
└── tests/                                    # Comprehensive unit, concurrency, anti-tamper, cross-OS & E2E tests
```

---

## 2. Core Data & Governance Contracts

### A. Conflict-Free Per-Run Receipt (`vault/ledger/runs/<ulid>.receipt.json`)

```json
{
  "schema_version": "zrc.receipt.v1",
  "run_ulid": "01JEX9K4Q2W8M7N3P5R6T8V0YZ",
  "timestamp_utc": "2026-12-07T14:50:00Z",
  "domain_id": "path-tracing-neural-rendering",
  "hypothesis_id": "H-000",
  "suite": "smoke",
  "git": {
    "branch": "main",
    "commit_sha": "a1b2c3d4...",
    "dirty_worktree": false,
    "verifier_tree_sha": "9f8e7d6c...",
    "verifier_pin_verified": true
  },
  "predicate": {
    "metric": "white_furnace_max_err",
    "op": "<=",
    "threshold": 0.02,
    "min_seeds": 3,
    "verdict": "SUPPORTED"
  },
  "metrics": {
    "white_furnace_max_err": 0.0041,
    "reciprocity_max_err": 0.0,
    "chi2_p_value": 0.642,
    "relmse_slope": -1.012,
    "hdr_flip_mean": 0.0315,
    "psnr_db": 34.82,
    "frame_time_ms": 18.4
  },
  "artifacts": {
    "contact_sheet": ".zrc/blobs/runs/01JEX9.../contact_sheet.webp",
    "raw_trace": ".zrc/blobs/runs/01JEX9.../raw_trace.json"
  },
  "signature": {
    "mode": "ed25519",
    "key_id": "zrc-local-dev",
    "sig_b64": "..."
  }
}
```

### B. Budget & Circuit-Breaker Contract (`budget.yaml`)

```yaml
runner:
  max_usd_per_run: 15.00
  max_tokens_per_step: 64000
  max_wall_minutes: 240
  max_consecutive_build_fails: 3
  max_no_improve_evals: 10
  failure_log_max_bytes: 4096

routing:
  syntax_repair_model: "fast-tier"
  hypothesis_model: "frontier-tier"
  blind_critic_model: "cross-family-tier"

storage:
  zoom_lru_cache_mb: 500
  zoom_max_dimension_px: 1024
  zoom_webp_quality: 82
  lessons_max_active_rules: 30
  lessons_max_tokens: 1500
```

### C. Windows/Linux-Safe Antigravity Hook Contract (`adapters/antigravity/hooks.json`)

```json
{
  "zrc-ux-guardrails": {
    "enabled": true,
    "PreToolUse": [
      {
        "matcher": "write_file|edit_file",
        "hooks": [
          {
            "type": "command",
            "command": "python adapters/antigravity/hooks/guard_verifiers.py",
            "timeout": 10
          }
        ]
      }
    ],
    "Stop": [
      {
        "type": "command",
        "command": "python adapters/antigravity/hooks/stop_reminder.py",
        "timeout": 15
      }
    ]
  }
}
```

---

## 3. Phased Build & Verification Roadmap

### Phase 0A — Bootable Core & Gate 0 Baseline (Immediate Build)
- **0A.1 Core Scaffold:** `.python-version (3.12)`, `.gitattributes`, `.gitignore`, `pyproject.toml`, `budget.yaml`, immutable `AGENTS.md (< 2 KB)`, `zrc doctor`.
- **0A.2 Multimodal CPU Vault:** `SQLite WAL + FTS5`, `.zrc/blobs/` SHA-256 store + `500 MB` LRU, `arxiv.py`, `pdf.py` (with display-math zoom flagging), `pptx.py` (raw `a14:m / m:oMath` XML extraction), `video.py` (`.srt/.vtt` + lazy `ffmpeg` frames), `repos.py` (`rg` + pure-Python fallback), `zrc search`, and `zrc zoom`.
- **0A.3 Core Eval & Gate 0:** Hermetic `python -I` runner, cross-platform `filelock` GPU/workspace locks, `<ulid>.receipt.json`, `contact_sheet.py` (4-panel diagnostic image + convergence slope plot), and `zrc critique --bundle-only`.
- **Exit Gate 0A:** `zrc doctor` passes; real PDF/PPTX (with `m:oMath`)/Video/Repo ingest + search + zoom pass; Gate 0 Path Tracing baseline reproduces physical invariants and emits a verified receipt + 4-panel diagnostic `WebP`.

### Phase 0B — Deep Verifiers, Reporting, Anti-Stall & Antigravity Adapter (Immediate Build)
- Implement `symbolic_ast.py` (AST-whitelist `SymPy + Pint` in `5s/512MB` subprocess), `transport.py` (White Furnace, Reciprocity, `χ²`, 3-order `relMSE` slope + Welch `t`-test), `perceptual.py` (`FLIP`/perceptual error + `PSNR/SSIM` + `95%` paired bootstrap CI + Equal-Time Pareto), and `hardware_ncu.py` (`slangc`/`ncu` with safe fallback).
- Implement `predicates.py`, `stall.py` (tail `[STALL_BREAKER]`), `zrc render-report`, opt-in `--semantic` dual-list interface, and `zrc` skills + Windows-safe `hooks.json` (`ensure_ascii=True`, fail-open-safe explicit `deny`).
- **Exit Gate 0B:** `100%` `pytest` pass rate covering unit tests, 8-worker `SQLite WAL` concurrency, tampered-verifier rejection, AST RCE injection blocking, `m:oMath` extraction, Windows `ensure_ascii=True` hook verification, and full E2E CLI workflow.

### Phase 1 — Autonomous Overnight Ratchet & Hardened Provenance (Included in `ZRC v1.0`)
- Implement `ratchet.py` (`zrc loop` in isolated `git worktree` guarded by `budget.yaml` circuit breakers), optional `Ed25519` receipt signing (`receipts.py`), and ultra-thin 2-tool `mcp_bridge.py`.
- **Exit Gate 1:** Dry-run & real local ratchet test verifies commit-on-win, revert-on-regression, circuit-breaker stop on consecutive failures, and valid `Ed25519` signature verification.

### Phase 2 — Ablation-Gated Future Upgrades (Strictly On-Demand)
- Isolated `Docling / MinerU` batch converter (only when scanned non-`arXiv` corpus exceeds visual zoom convenience).
- `ShinkaEvolve` population search (only if single-branch `zrc loop` plateaus for `> 30` runs).
- Formal `domain.yaml` loader (extracted when onboarding Research Domain #2).
- Secondary host adapters (`adapters/claude-code/`, `adapters/codex/`) written on the day of actual migration.

---

## 4. Summary

This plan delivers a **complete, verified, battle-tested `ZRC v1.0`** — spanning Phase 0A, Phase 0B, and Phase 1 core capabilities — running natively on Windows 11 today (`local-smoke` profile) and scaling effortlessly to Linux SSH GPU workstations and any future scientific domain.
