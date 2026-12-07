---
name: path-tracing-audit
description: >-
  Use when auditing Path Tracing, BSDF/BRDF importance sampling, differentiable rendering, or 3DGS candidates inside Domain Pack #1.
---

# Path Tracing & Neural Rendering Audit Runbook

1. Verify symbolic BRDF/PDF derivations via `domains/path-tracing-neural-rendering/verifiers/symbolic_ast.py` (never raw `eval` or `sympy.sympify`).
2. Verify all 5 physical invariants in `domains/path-tracing-neural-rendering/INVARIANTS.md`:
   - White Furnace energy conservation (`<= 1.02` smoke / `<= 1.005` dev)
   - Helmholtz reciprocity (`<= 1e-6`)
   - Sample-vs-PDF `chi2` (`p_value >= 0.01`)
   - 3-order `relMSE` slope (`-1.0 +/- 0.25`) + Welch's t-test (`p >= 0.01`)
   - Zero `NaN/Inf` pixels
3. Compare candidates strictly on Equal-Time and Equal-SPP Pareto frontiers (`hdr_flip_mean`, `psnr_db`, `frame_time_ms`, `peak_vram_mb`).
