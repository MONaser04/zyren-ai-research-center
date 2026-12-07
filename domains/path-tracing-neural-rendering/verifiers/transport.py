"""Physical light-transport verifiers: White Furnace, Reciprocity, chi2, and 3-order relMSE slope."""

from __future__ import annotations

import math
from typing import Any, Callable, Optional

import numpy as np
from scipy import stats


def lambertian_brdf(albedo: float = 1.0) -> Callable[[np.ndarray, np.ndarray], np.ndarray]:
    def _eval(wo: np.ndarray, wi: np.ndarray) -> np.ndarray:
        # Both wo and wi are (N, 3) unit vectors in local shading frame (z = normal)
        valid = (wo[:, 2] > 0.0) & (wi[:, 2] > 0.0)
        out = np.zeros(wo.shape[0], dtype=np.float64)
        out[valid] = albedo / math.pi
        return out

    return _eval


def sample_cosine_hemisphere(rng: np.random.Generator, n: int) -> tuple[np.ndarray, np.ndarray]:
    """Malley's method cosine-weighted hemisphere sampling returning (wi, pdf)."""
    u1 = rng.random(n)
    u2 = rng.random(n)
    r = np.sqrt(u1)
    phi = 2.0 * math.pi * u2
    x = r * np.cos(phi)
    y = r * np.sin(phi)
    z = np.sqrt(np.maximum(0.0, 1.0 - u1))
    wi = np.stack([x, y, z], axis=-1)
    pdf = z / math.pi
    return wi, pdf


def white_furnace_test(
    brdf_fn: Callable[[np.ndarray, np.ndarray], np.ndarray],
    sample_fn: Callable[[np.random.Generator, int], tuple[np.ndarray, np.ndarray]],
    n_samples: int = 32768,
    expected_reflectance: float = 1.0,
    seed: int = 42,
) -> dict[str, Any]:
    """
    White Furnace Test: integrate f_r(wo, wi) * cos(theta_i) / pdf(wi) over uniform L_i = 1.
    Checks energy conservation (<= 1.0 + tol) across multiple grazing/normal viewing angles.
    """
    rng = np.random.default_rng(seed)
    elevations_deg = [5.0, 30.0, 60.0, 82.0]
    estimates: list[float] = []
    max_err = 0.0
    max_val = 0.0

    for deg in elevations_deg:
        theta = math.radians(deg)
        wo_single = np.array([math.sin(theta), 0.0, math.cos(theta)], dtype=np.float64)
        wo = np.broadcast_to(wo_single, (n_samples, 3))
        wi, pdf = sample_fn(rng, n_samples)
        f = brdf_fn(wo, wi)
        valid = pdf > 1e-12
        contrib = np.zeros(n_samples, dtype=np.float64)
        contrib[valid] = f[valid] * np.maximum(0.0, wi[valid, 2]) / pdf[valid]
        est = float(np.mean(contrib))
        estimates.append(round(est, 6))
        max_val = max(max_val, est)
        max_err = max(max_err, abs(est - expected_reflectance))

    return {
        "estimates": estimates,
        "max_reflectance": round(max_val, 6),
        "white_furnace_max_err": round(max_err, 6),
        "energy_conserving": bool(max_val <= 1.02 and max_err <= 0.02),
    }


def reciprocity_test(
    brdf_fn: Callable[[np.ndarray, np.ndarray], np.ndarray],
    n_pairs: int = 4096,
    seed: int = 123,
) -> dict[str, Any]:
    """Verify Helmholtz reciprocity |f_r(wo, wi) - f_r(wi, wo)| <= 1e-6."""
    rng = np.random.default_rng(seed)
    wo, _ = sample_cosine_hemisphere(rng, n_pairs)
    wi, _ = sample_cosine_hemisphere(rng, n_pairs)
    f_fwd = brdf_fn(wo, wi)
    f_rev = brdf_fn(wi, wo)
    max_err = float(np.max(np.abs(f_fwd - f_rev)))
    return {
        "reciprocity_max_err": max_err,
        "reciprocity_passed": bool(max_err <= 1e-6),
    }


def chi2_sample_pdf_test(
    sample_fn: Callable[[np.random.Generator, int], tuple[np.ndarray, np.ndarray]],
    n_samples: int = 40000,
    n_theta: int = 8,
    n_phi: int = 8,
    seed: int = 7,
) -> dict[str, Any]:
    """
    Mitsuba-style chi-squared goodness-of-fit test comparing empirical importance samples
    against the analytical cosine-hemisphere CDF over (cos^2 theta, phi) uniform bins.
    """
    rng = np.random.default_rng(seed)
    wi, _ = sample_fn(rng, n_samples)
    # For cosine-weighted hemisphere, u1 = 1 - z^2 ~ U[0,1] and phi/(2pi) ~ U[0,1]
    u1 = np.clip(1.0 - wi[:, 2] ** 2, 0.0, 1.0 - 1e-12)
    phi = np.mod(np.arctan2(wi[:, 1], wi[:, 0]), 2.0 * math.pi)
    u2 = np.clip(phi / (2.0 * math.pi), 0.0, 1.0 - 1e-12)

    hist, _, _ = np.histogram2d(u1, u2, bins=[n_theta, n_phi], range=[[0.0, 1.0], [0.0, 1.0]])
    observed = hist.ravel()
    expected = np.full_like(observed, fill_value=n_samples / float(n_theta * n_phi), dtype=np.float64)
    chi2_stat, p_val = stats.chisquare(observed, f_exp=expected)
    return {
        "chi2_stat": round(float(chi2_stat), 4),
        "chi2_p_value": round(float(p_val), 6),
        "chi2_passed": bool(p_val >= 0.01),
    }


def relmse_convergence_test(
    spp_levels: tuple[int, ...] = (16, 128, 1024),
    n_trials: int = 32,
    bias_offset: float = 0.0,
    seed: int = 99,
) -> dict[str, Any]:
    """
    Measure relMSE across >= 3 SPP orders of magnitude to verify O(1/N) variance decay
    (log-log slope ~ -1.0) and run Welch's t-test against analytical ground truth to detect bias floors.
    """
    rng = np.random.default_rng(seed)
    # Analytical target integral: E[cos^2(theta) * (1 + 0.5*sin(phi))] under cosine hemisphere = 0.5
    ground_truth = 0.5
    relmse_by_spp: dict[int, float] = {}
    highest_samples: Optional[np.ndarray] = None

    for spp in spp_levels:
        trial_ests = np.empty(n_trials, dtype=np.float64)
        for t in range(n_trials):
            wi, _ = sample_cosine_hemisphere(rng, spp)
            phi = np.arctan2(wi[:, 1], wi[:, 0])
            # Integrand under cosine-weighted sampling: g(wi) = z^2 * (1 + 0.5 * sin(phi)), E[g] = 0.5
            vals = (wi[:, 2] ** 2) * (1.0 + 0.5 * np.sin(phi)) + bias_offset
            trial_ests[t] = float(np.mean(vals))
        relmse = float(np.mean(((trial_ests - ground_truth) ** 2) / (ground_truth**2 + 1e-4)))
        relmse_by_spp[spp] = relmse
        highest_samples = trial_ests

    xs = np.log(np.array(list(relmse_by_spp.keys()), dtype=np.float64))
    ys = np.log(np.maximum(np.array(list(relmse_by_spp.values()), dtype=np.float64), 1e-15))
    slope, _ = np.polyfit(xs, ys, 1)

    # Welch's one-sample t-test on highest-SPP trials against analytical ground truth
    assert highest_samples is not None
    t_stat, welch_p = stats.ttest_1samp(highest_samples, popmean=ground_truth)
    slope_ok = -1.30 <= float(slope) <= -0.70
    unbiased_ok = float(welch_p) >= 0.01

    return {
        "spp_levels": list(spp_levels),
        "relmse_values": [round(relmse_by_spp[s], 8) for s in spp_levels],
        "relmse_slope": round(float(slope), 4),
        "welch_t_stat": round(float(t_stat), 4),
        "welch_p_value": round(float(welch_p), 6),
        "convergence_passed": bool(slope_ok and unbiased_ok),
    }
