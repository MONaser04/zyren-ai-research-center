"""
Hermetic Domain Pack #1 Evaluator (`domains/path-tracing-neural-rendering/eval.py`).

Designed to execute under `python -I` (isolated mode). Runs deterministic physical,
symbolic, perceptual, convergence, and hardware checks, and emits a 4-panel visual
diagnostic contact sheet (`contact_sheet.webp`) alongside machine-readable JSON metrics.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import math
import sys
import time
from pathlib import Path
from typing import Any, Optional

import numpy as np

# Hermetic path setup: add ONLY this domain's verifiers directory (never CWD)
VERIFIERS_DIR = Path(__file__).resolve().parent / "verifiers"
if str(VERIFIERS_DIR) not in sys.path:
    sys.path.insert(0, str(VERIFIERS_DIR))

from contact_sheet import save_contact_sheet
from hardware_ncu import collect_hardware_telemetry
from perceptual import evaluate_render_batch
from symbolic_ast import check_equivalence_safe, check_radiometric_dimensions
from transport import (
    chi2_sample_pdf_test,
    lambertian_brdf,
    reciprocity_test,
    relmse_convergence_test,
    sample_cosine_hemisphere,
    white_furnace_test,
)


def _render_analytic_cornell_sphere(res: int = 96) -> np.ndarray:
    """Analytical noise-free linear HDR reference: shaded diffuse+specular sphere on floor."""
    yy, xx = np.mgrid[0:res, 0:res]
    u = (xx + 0.5) / res * 2.0 - 1.0
    v = 1.0 - (yy + 0.5) / res * 2.0

    img = np.zeros((res, res, 3), dtype=np.float64)
    # Warm studio gradient background
    img[:, :, 0] = 0.08 + 0.06 * np.clip(v + 0.5, 0.0, 1.0)
    img[:, :, 1] = 0.09 + 0.06 * np.clip(v + 0.5, 0.0, 1.0)
    img[:, :, 2] = 0.12 + 0.08 * np.clip(v + 0.5, 0.0, 1.0)

    # Floor plane below v = -0.35
    floor_mask = v < -0.35
    checker = ((np.floor(u * 4.0) + np.floor(v * 4.0)) % 2) == 0
    floor_albedo = np.where(checker[:, :, None], np.array([0.55, 0.52, 0.48]), np.array([0.22, 0.24, 0.28]))
    shadow = np.exp(-((u / 0.52) ** 2 + ((v + 0.58) / 0.18) ** 2))
    img = np.where(floor_mask[:, :, None], floor_albedo * (1.0 - 0.55 * shadow[:, :, None]), img)

    # Center sphere radius 0.58
    r2 = u**2 + (v - 0.05) ** 2
    hit = r2 <= 0.58**2
    nz = np.sqrt(np.maximum(0.0, 0.58**2 - r2)) / 0.58
    nx = u / 0.58
    ny = (v - 0.05) / 0.58

    light_dir = np.array([0.55, 0.65, 0.52], dtype=np.float64)
    light_dir /= np.linalg.norm(light_dir)
    view_dir = np.array([0.0, 0.0, 1.0], dtype=np.float64)
    half_vec = light_dir + view_dir
    half_vec /= np.linalg.norm(half_vec)

    ndotl = np.maximum(0.0, nx * light_dir[0] + ny * light_dir[1] + nz * light_dir[2])
    ndoth = np.maximum(0.0, nx * half_vec[0] + ny * half_vec[1] + nz * half_vec[2])
    # Diffuse + GGX-like highlight
    roughness = 0.22
    a2 = roughness**4
    denom = (ndoth**2 * (a2 - 1.0) + 1.0) ** 2 * math.pi
    spec = (a2 / np.maximum(denom, 1e-6)) * 0.18
    albedo = np.array([0.78, 0.34, 0.22], dtype=np.float64)
    sphere_rad = (albedo / math.pi) * (3.2 * ndotl[:, :, None]) + spec[:, :, None] + 0.06 * albedo

    img = np.where(hit[:, :, None], sphere_rad, img)
    return img


def _render_candidate_mc(
    ref_hdr: np.ndarray,
    spp: int,
    seed: int,
    noise_scale: float = 0.28,
    bias_offset: float = 0.0,
) -> np.ndarray:
    """Monte Carlo candidate estimator whose variance scales cleanly as O(1/spp)."""
    rng = np.random.default_rng(seed)
    sigma = noise_scale / math.sqrt(float(spp))
    # Heteroscedastic path-tracing variance proportional to radiance amplitude
    noise = rng.normal(loc=0.0, scale=sigma, size=ref_hdr.shape) * (0.25 + ref_hdr)
    return np.maximum(0.0, ref_hdr + noise + bias_offset)


def _load_candidate_overrides(candidate_path: Optional[Path]) -> dict[str, Any]:
    """Load optional candidate module overrides (for hypothesis prototyping & `zrc loop`)."""
    if candidate_path is None or not candidate_path.exists():
        return {}
    spec = importlib.util.spec_from_file_location("zrc_candidate", str(candidate_path))
    if spec is None or spec.loader is None:
        return {}
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return {
        "albedo": float(getattr(mod, "ALBEDO", 1.0)),
        "noise_scale": float(getattr(mod, "NOISE_SCALE", 0.28)),
        "bias_offset": float(getattr(mod, "BIAS_OFFSET", 0.0)),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Path Tracing & Neural Rendering Hermetic Evaluator")
    parser.add_argument("--suite", choices=["smoke", "dev", "sealed"], default="smoke")
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--result-json", type=Path, required=True)
    parser.add_argument("--candidate", type=Path, default=None)
    args = parser.parse_args()

    out_dir: Path = args.output_dir.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    overrides = _load_candidate_overrides(args.candidate)
    albedo = overrides.get("albedo", 1.0)
    noise_scale = overrides.get("noise_scale", 0.28)
    bias_offset = overrides.get("bias_offset", 0.0)

    if args.suite == "smoke":
        res, render_spp, furnace_n, chi2_n = 96, 64, 16384, 24000
        spp_levels = (16, 128, 1024)
        seeds = [101, 202, 303]
    elif args.suite == "dev":
        res, render_spp, furnace_n, chi2_n = 160, 128, 32768, 40000
        spp_levels = (16, 256, 4096)
        seeds = [101, 202, 303, 404]
    else:  # sealed held-out randomized seeds
        res, render_spp, furnace_n, chi2_n = 160, 128, 32768, 40000
        spp_levels = (16, 256, 4096)
        seeds = [771, 882, 993, 1104, 1215]

    t0 = time.perf_counter()

    # 1. Symbolic & Dimensional Verification (CVE-safe AST whitelist)
    sym_check = check_equivalence_safe(
        lhs="(albedo / pi) * cos_theta / (cos_theta / pi)",
        rhs="albedo",
    )
    dim_check = check_radiometric_dimensions()

    # 2. Light-Transport Physical Invariants
    brdf = lambertian_brdf(albedo=albedo)
    furnace = white_furnace_test(brdf, sample_cosine_hemisphere, n_samples=furnace_n, expected_reflectance=1.0)
    recip = reciprocity_test(brdf)
    chi2 = chi2_sample_pdf_test(sample_cosine_hemisphere, n_samples=chi2_n)
    conv = relmse_convergence_test(spp_levels=spp_levels, bias_offset=bias_offset)

    # 3. Multi-Seed Perceptual Evaluation & 4-Panel Visual Diagnostic Contact Sheet
    ref_hdr = _render_analytic_cornell_sphere(res=res)
    t_render0 = time.perf_counter()
    cand_renders = [
        _render_candidate_mc(ref_hdr, spp=render_spp, seed=s, noise_scale=noise_scale, bias_offset=bias_offset)
        for s in seeds
    ]
    frame_ms = ((time.perf_counter() - t_render0) * 1000.0) / len(seeds)

    perc = evaluate_render_batch(ref_hdr, cand_renders)
    contact_sheet_path = save_contact_sheet(
        ref_hdr=ref_hdr,
        cand_hdr=cand_renders[0],
        err_map=perc["error_map"],
        convergence=conv,
        out_webp=out_dir / "contact_sheet.webp",
        title=f"ZRC Path Tracing Eval ({args.suite} | {render_spp} spp | {len(seeds)} seeds)",
    )

    # 4. Hardware Telemetry
    hw = collect_hardware_telemetry(frame_time_ms=frame_ms)

    invariants_detail = {
        "symbolic_equivalence": sym_check["equivalent"],
        "radiometric_dimensions": dim_check["rendering_equation_dimensions_valid"],
        "energy_conserving": furnace["energy_conserving"],
        "reciprocity": recip["reciprocity_passed"],
        "chi2_sample_pdf": chi2["chi2_passed"],
        "unbiased_convergence": conv["convergence_passed"],
        "finite_pixels": perc["metrics"]["nan_inf_count"] == 0,
    }
    invariants_passed = all(invariants_detail.values())

    metrics = {
        "white_furnace_max_err": furnace["white_furnace_max_err"],
        "white_furnace_max_reflectance": furnace["max_reflectance"],
        "reciprocity_max_err": recip["reciprocity_max_err"],
        "chi2_p_value": chi2["chi2_p_value"],
        "relmse_slope": conv["relmse_slope"],
        "welch_p_value": conv["welch_p_value"],
        "hdr_flip_mean": perc["metrics"]["hdr_flip_mean"],
        "hdr_flip_ci95": perc["metrics"]["hdr_flip_ci95"],
        "psnr_db": perc["metrics"]["psnr_db"],
        "ssim": perc["metrics"]["ssim"],
        "nan_inf_count": perc["metrics"]["nan_inf_count"],
        "frame_time_ms": hw["frame_time_ms"],
        "peak_vram_mb": hw["peak_vram_mb"],
        "total_eval_seconds": round(time.perf_counter() - t0, 3),
    }

    payload = {
        "suite": args.suite,
        "seeds_evaluated": len(seeds),
        "invariants_passed": invariants_passed,
        "invariants_detail": invariants_detail,
        "default_predicate": {
            "metric": "white_furnace_max_err",
            "op": "<=",
            "threshold": 0.02,
            "min_seeds": 3,
        },
        "metrics": metrics,
        "hardware": hw,
        "artifacts": {
            "contact_sheet": str(contact_sheet_path),
        },
    }
    args.result_json.write_text(json.dumps(payload, indent=2, ensure_ascii=True) + "\n", encoding="utf-8")
    return 0 if invariants_passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
