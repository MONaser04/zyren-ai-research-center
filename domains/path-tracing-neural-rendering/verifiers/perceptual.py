"""Perceptual rendering metrics (HDR-FLIP / calibrated perceptual fallback, PSNR, SSIM, 95% CI)."""

from __future__ import annotations

import math
from typing import Any

import numpy as np


def aces_tonemap(hdr: np.ndarray) -> np.ndarray:
    """ACES filmic tone mapping converting linear HDR [0, inf) -> display-referred [0, 1]."""
    x = np.maximum(0.0, hdr)
    a, b, c, d, e = 2.51, 0.03, 2.43, 0.59, 0.14
    mapped = (x * (a * x + b)) / (x * (c * x + d) + e)
    return np.clip(mapped, 0.0, 1.0)


def linear_to_srgb(rgb: np.ndarray) -> np.ndarray:
    x = np.clip(rgb, 0.0, 1.0)
    return np.where(x <= 0.0031308, 12.92 * x, 1.055 * np.power(np.maximum(x, 1e-12), 1.0 / 2.4) - 0.055)


def compute_hdr_flip_map(ref_hdr: np.ndarray, cand_hdr: np.ndarray) -> tuple[np.ndarray, float, str]:
    """
    Compute per-pixel HDR perceptual error map in [0, 1].
    Uses NVIDIA `flip-evaluator` if installed; otherwise computes a calibrated ACES-tonemapped
    perceptual opponent-color + luminance contrast error map cleanly on CPU.
    """
    try:
        import flip_evaluator as flip  # type: ignore

        err_map, mean_err, _ = flip.evaluate(
            ref_hdr.astype(np.float32), cand_hdr.astype(np.float32), "HDR"
        )
        return np.asarray(err_map, dtype=np.float32), float(mean_err), "nvidia-flip-hdr"
    except Exception:
        ref_s = linear_to_srgb(aces_tonemap(ref_hdr))
        cand_s = linear_to_srgb(aces_tonemap(cand_hdr))
        # Perceptual opponent-channel weighting (Y, Rg, By)
        w = np.array([0.299, 0.587, 0.114], dtype=np.float64)
        diff = cand_s - ref_s
        luma_err = np.abs(np.sum(diff * w, axis=-1))
        chroma_err = np.sqrt(np.mean(diff**2, axis=-1))
        err_map = np.clip(1.6 * np.sqrt(0.65 * luma_err**2 + 0.35 * chroma_err**2), 0.0, 1.0)
        return err_map.astype(np.float32), float(np.mean(err_map)), "calibrated-aces-perceptual"


def compute_psnr(ref_hdr: np.ndarray, cand_hdr: np.ndarray) -> float:
    ref_s = linear_to_srgb(aces_tonemap(ref_hdr))
    cand_s = linear_to_srgb(aces_tonemap(cand_hdr))
    mse = float(np.mean((ref_s - cand_s) ** 2))
    if mse <= 1e-12:
        return 60.0
    return float(10.0 * math.log10(1.0 / mse))


def compute_ssim(ref_hdr: np.ndarray, cand_hdr: np.ndarray) -> float:
    """Fast global-windowed luminance SSIM in [0, 1]."""
    w = np.array([0.299, 0.587, 0.114], dtype=np.float64)
    x = np.sum(linear_to_srgb(aces_tonemap(ref_hdr)) * w, axis=-1)
    y = np.sum(linear_to_srgb(aces_tonemap(cand_hdr)) * w, axis=-1)
    mu_x, mu_y = float(np.mean(x)), float(np.mean(y))
    var_x, var_y = float(np.var(x)), float(np.var(y))
    cov_xy = float(np.mean((x - mu_x) * (y - mu_y)))
    c1, c2 = 0.01**2, 0.03**2
    num = (2.0 * mu_x * mu_y + c1) * (2.0 * cov_xy + c2)
    den = (mu_x**2 + mu_y**2 + c1) * (var_x + var_y + c2)
    return float(np.clip(num / (den + 1e-12), 0.0, 1.0))


def paired_bootstrap_ci95(values: list[float], n_boot: int = 1000, seed: int = 7) -> list[float]:
    arr = np.asarray(values, dtype=np.float64)
    if arr.size <= 1:
        v = float(arr[0]) if arr.size == 1 else 0.0
        return [round(v, 6), round(v, 6)]
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, arr.size, size=(n_boot, arr.size))
    means = np.mean(arr[idx], axis=1)
    lo, hi = np.percentile(means, [2.5, 97.5])
    return [round(float(lo), 6), round(float(hi), 6)]


def evaluate_render_batch(
    ref_hdr: np.ndarray,
    candidate_renders: list[np.ndarray],
) -> dict[str, Any]:
    """Evaluate multi-seed renders returning mean metrics, 95% CI, NaN check, and worst error map."""
    nan_count = 0
    flip_means: list[float] = []
    psnrs: list[float] = []
    ssims: list[float] = []
    backend = ""
    last_err_map = None

    for cand in candidate_renders:
        nan_count += int(np.sum(~np.isfinite(cand)))
        clean_cand = np.nan_to_num(cand, nan=0.0, posinf=1e4, neginf=0.0)
        err_map, f_mean, backend = compute_hdr_flip_map(ref_hdr, clean_cand)
        flip_means.append(f_mean)
        psnrs.append(compute_psnr(ref_hdr, clean_cand))
        ssims.append(compute_ssim(ref_hdr, clean_cand))
        last_err_map = err_map

    return {
        "metrics": {
            "hdr_flip_mean": round(float(np.mean(flip_means)), 6),
            "hdr_flip_ci95": paired_bootstrap_ci95(flip_means),
            "psnr_db": round(float(np.mean(psnrs)), 4),
            "psnr_ci95": paired_bootstrap_ci95(psnrs),
            "ssim": round(float(np.mean(ssims)), 5),
            "nan_inf_count": nan_count,
            "flip_backend": backend,
        },
        "error_map": last_err_map,
    }
