# Anchor Specification (`ANCHOR_SPEC.md`)

> Immutable problem anchor for the active research campaign. Do NOT auto-rewrite this file during autonomous iterations.

## Active Domain
- **Domain Pack:** `path-tracing-neural-rendering`
- **Active Compute Profile:** `smoke` (local Windows CPU / 4 GB GTX 1650) — scalable to `dev` / `sealed` on Linux SSH GPU workstations.

## Gate 0 Baseline Target
- Reproduce a physically valid Monte Carlo light-transport & importance-sampling baseline satisfying:
  - White Furnace energy conservation error `<= 0.02`
  - Helmholtz reciprocity error `<= 1e-6`
  - Sample-vs-PDF `chi2` goodness-of-fit `p_value >= 0.01`
  - `relMSE` convergence slope across 3 SPP orders within `[-1.25, -0.75]` (consistent with unbiased $O(1/N)$ Monte Carlo variance decay)
  - Perceptual error `hdr_flip_mean <= 0.15` on reference render with zero `NaN/Inf` values

## Pinned Verifier Integrity
- `pinned_verifier_tree_sha`: `539614fbf5b56e9259e5dc26e97d0d8e002ceaa451ef8894d5aabc522e4bda06` *(Updated via `zrc pin-verifiers` once the baseline Git commit is locked)*
- **Phase 0 Trust Boundary:** Hermetic `python -I` execution + Git tree SHA pinning + human `git diff` review.
- **Phase 1 Trust Boundary:** Privilege-separated `Ed25519` receipt signing + unreadable `sealed_suite`.
