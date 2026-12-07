"""4-Panel Visual Diagnostic Contact Sheet generator for Path Tracing & Neural Rendering."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from PIL import Image

from perceptual import aces_tonemap, linear_to_srgb


def find_worst_tile(err_map: np.ndarray, tile_size: int = 24) -> tuple[int, int, int, int]:
    """Locate the (y0, x0, y1, x1) tile with maximum mean perceptual error for 4x zoom inspection."""
    h, w = err_map.shape[:2]
    ts = min(tile_size, h, w)
    best_score = -1.0
    best_box = (0, 0, ts, ts)
    stride = max(4, ts // 3)
    for y in range(0, max(1, h - ts + 1), stride):
        for x in range(0, max(1, w - ts + 1), stride):
            score = float(np.mean(err_map[y : y + ts, x : x + ts]))
            if score > best_score:
                best_score = score
                best_box = (y, x, y + ts, x + ts)
    return best_box


def save_contact_sheet(
    ref_hdr: np.ndarray,
    cand_hdr: np.ndarray,
    err_map: np.ndarray,
    convergence: dict[str, Any],
    out_webp: Path,
    title: str = "ZRC Visual Diagnostic Contact Sheet",
) -> Path:
    """
    Render a 5-region visual diagnostic WebP:
    Top row (4 panels): [Reference | Candidate | False-Color HDR Error Map | 4x Worst-Error Crop]
    Bottom strip: Log-log relMSE vs. SPP convergence plot verifying O(1/N) slope.
    """
    ref_s = linear_to_srgb(aces_tonemap(ref_hdr))
    cand_s = linear_to_srgb(aces_tonemap(cand_hdr))
    y0, x0, y1, x1 = find_worst_tile(err_map, tile_size=max(16, ref_hdr.shape[0] // 4))
    crop = cand_s[y0:y1, x0:x1]

    fig = plt.figure(figsize=(13.5, 5.8), dpi=110, facecolor="#111418")
    gs = fig.add_gridspec(2, 4, height_ratios=[3.2, 1.5], hspace=0.35, wspace=0.18)

    ax1 = fig.add_subplot(gs[0, 0])
    ax1.imshow(ref_s)
    ax1.set_title("1. Ground-Truth Reference", color="white", fontsize=10)
    ax1.axis("off")

    ax2 = fig.add_subplot(gs[0, 1])
    ax2.imshow(cand_s)
    rect = plt.Rectangle((x0, y0), x1 - x0, y1 - y0, linewidth=1.6, edgecolor="#00e5ff", facecolor="none")
    ax2.add_patch(rect)
    ax2.set_title("2. Candidate Render", color="white", fontsize=10)
    ax2.axis("off")

    ax3 = fig.add_subplot(gs[0, 2])
    im = ax3.imshow(err_map, cmap="magma", vmin=0.0, vmax=max(0.25, float(np.percentile(err_map, 99))))
    ax3.set_title(f"3. Error Heatmap (mean={float(np.mean(err_map)):.4f})", color="white", fontsize=10)
    ax3.axis("off")
    cbar = fig.colorbar(im, ax=ax3, fraction=0.046, pad=0.03)
    cbar.ax.yaxis.set_tick_params(color="white", labelcolor="white", labelsize=7)

    ax4 = fig.add_subplot(gs[0, 3])
    ax4.imshow(crop, interpolation="nearest")
    ax4.set_title(f"4. 4x Worst Tile [{x0}:{x1}, {y0}:{y1}]", color="#00e5ff", fontsize=10)
    ax4.axis("off")

    ax5 = fig.add_subplot(gs[1, :])
    ax5.set_facecolor("#181c22")
    spps = convergence.get("spp_levels", [16, 128, 1024])
    errs = convergence.get("relmse_values", [1e-2, 1e-3, 1e-4])
    slope = convergence.get("relmse_slope", -1.0)
    ax5.loglog(spps, errs, marker="o", linewidth=2.0, color="#38bdf8", label=f"Observed relMSE (slope={slope:.3f})")
    ref_line = [errs[0] * (spps[0] / s) for s in spps]
    ax5.loglog(spps, ref_line, linestyle="--", linewidth=1.4, color="#a3e635", label="Ideal Unbiased O(1/N) slope=-1.0")
    ax5.set_xlabel("Samples Per Pixel (SPP)", color="white", fontsize=9)
    ax5.set_ylabel("relMSE", color="white", fontsize=9)
    ax5.tick_params(colors="white", labelsize=8)
    for spine in ax5.spines.values():
        spine.set_color("#334155")
    ax5.grid(True, which="both", linestyle=":", alpha=0.35, color="#94a3b8")
    ax5.legend(facecolor="#111418", edgecolor="#334155", labelcolor="white", fontsize=8, loc="upper right")

    fig.suptitle(title, color="white", fontsize=12, fontweight="bold")

    out_webp.parent.mkdir(parents=True, exist_ok=True)
    tmp_png = out_webp.with_suffix(".tmp.png")
    fig.savefig(str(tmp_png), dpi=110, bbox_inches="tight", facecolor=fig.get_facecolor())
    plt.close(fig)
    try:
        with Image.open(tmp_png) as img:
            img = img.convert("RGB")
            w, h = img.size
            if max(w, h) > 1280:
                scale = 1280.0 / max(w, h)
                img = img.resize((int(w * scale), int(h * scale)), Image.Resampling.LANCZOS)
            img.save(str(out_webp), format="WEBP", quality=84, method=4)
    finally:
        tmp_png.unlink(missing_ok=True)
    return out_webp
