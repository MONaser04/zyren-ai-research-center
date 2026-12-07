# Domain Invariants — Path Tracing & Neural Rendering (`domains/path-tracing-neural-rendering`)

All candidate algorithms, BRDF/BSDF formulations, importance samplers, neural shading layers, and 3DGS modifications MUST satisfy these non-negotiable physical and numerical invariants:

1. **Energy Conservation (White Furnace):** For a unit-albedo surface inside a uniform unit-radiance white furnace, the hemispherical reflectance integral MUST NOT exceed `1.0 + tolerance` (`<= 1.02` in Monte Carlo smoke runs; `<= 1.005` in high-SPP dev/sealed runs).
2. **Helmholtz Reciprocity:** Symmetric BRDFs MUST satisfy $|f_r(\omega_o, \omega_i) - f_r(\omega_i, \omega_o)| \le 10^{-6}$ (modulo the standard $\eta^2$ adjoint radiance scaling for refractive dielectrics).
3. **Sample-to-PDF Consistency ($\chi^2$):** Importance sampling `sample()` histograms MUST match analytical `pdf()` expectations (`p_value >= 0.01`, matching `mitsuba.chi2` discipline).
4. **Unbiased Variance Decay (No Hidden Bias Floor):** Across $\ge 3$ orders of magnitude of SPP, log-log `relMSE` slope MUST track $-1.0 \pm 0.25$ and show zero statistically significant bias via Welch's `t`-test against ground truth.
5. **Finite Numerical Hygiene:** Zero `NaN` or `Inf` values across all rendered pixels, gradients, and multi-seed runs.
6. **Equal-Time & Equal-SPP Pareto Honesty:** Quality gains (`HDR-FLIP`, `PSNR`, `SSIM`, `95%` paired bootstrap CI) MUST be reported alongside wall-clock frame time (`ms`), peak memory (`VRAM`/`RAM`), and primitive/parameter count (`SplatAtlas` discipline).
