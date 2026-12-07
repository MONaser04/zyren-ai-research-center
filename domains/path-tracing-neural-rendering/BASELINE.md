# Gate 0 Baseline Specification — Path Tracing & Neural Rendering

## Local Smoke Profile (`--suite smoke`)
Runs deterministically on Windows 11 CPU / 4 GB GTX 1650 in `< 5` seconds for rapid iteration, CI, and Gate 0 verification:
- **Integrator / Material Baseline:** Analytically verified Cosine-Weighted Lambertian BRDF ($f_r = \rho / \pi$, $p(\omega) = \cos\theta / \pi$) + Cook-Torrance GGX Microfacet specular lobe evaluated on a synthetic direct-illumination + soft-shadow benchmark scene (`96×96` linear HDR buffer).
- **Required Gate 0 Metrics:**
  - `white_furnace_max_err <= 0.02`
  - `reciprocity_max_err <= 1e-6`
  - `chi2_p_value >= 0.01`
  - `relmse_slope` in `[-1.25, -0.75]`
  - `hdr_flip_mean <= 0.15`
  - `nan_inf_count == 0`

## Workstation GPU Profiles (`--suite dev | sealed`)
Designed for Linux SSH GPU boxes (RTX 4090 / 5090 / A100) with `Mitsuba 3`, `SlangPy`, `gsplat`, `flip-evaluator`, and `NVIDIA Nsight Compute (ncu)`:
- Increases convergence sweep to `16 / 256 / 4096 SPP`, runs multi-seed paired bootstrap `95%` CIs across stress scenes (caustics, glossy indirect, high occlusion), and evaluates blind held-out scenes in `sealed` mode.
