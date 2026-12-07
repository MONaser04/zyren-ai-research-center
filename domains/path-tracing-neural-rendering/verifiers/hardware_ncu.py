"""Controlled GPU telemetry: NVTX-scoped ncu micro-benchmark with safe CUDA/CPU fallback."""

from __future__ import annotations

import shutil
import subprocess
from typing import Any, Optional


def collect_hardware_telemetry(
    frame_time_ms: float,
    ncu_target_cmd: Optional[list[str]] = None,
    nvtx_range: str = "target_kernel/",
) -> dict[str, Any]:
    """
    Collect hardware metrics safely:
    - Never runs `ncu` on an unbounded full render; restricts strictly to NVTX-scoped
      `--launch-count 1 --replay-mode kernel` with a hard 60s timeout.
    - Gracefully falls back to `nvidia-smi` + high-res wall timing if `ncu` is missing
      or blocked by ERR_NVGPUCTRPERM.
    """
    gpu_info: dict[str, Any] = {
        "frame_time_ms": round(frame_time_ms, 3),
        "gpu_detected": None,
        "peak_vram_mb": 0.0,
        "ncu_status": "fallback-wall-clock",
    }

    if shutil.which("nvidia-smi"):
        p = subprocess.run(
            ["nvidia-smi", "--query-gpu=name,memory.used,memory.total", "--format=csv,noheader,nounits"],
            capture_output=True,
            text=True,
            timeout=10,
        )
        if p.returncode == 0 and p.stdout.strip():
            parts = [x.strip() for x in p.stdout.strip().splitlines()[0].split(",")]
            if len(parts) >= 3:
                gpu_info["gpu_detected"] = parts[0]
                gpu_info["peak_vram_mb"] = float(parts[1])
                gpu_info["total_vram_mb"] = float(parts[2])

    ncu_bin = shutil.which("ncu")
    if ncu_bin and ncu_target_cmd:
        try:
            proc = subprocess.run(
                [
                    ncu_bin,
                    "--nvtx",
                    "--nvtx-include",
                    nvtx_range,
                    "--launch-count",
                    "1",
                    "--replay-mode",
                    "kernel",
                    "--csv",
                    *ncu_target_cmd,
                ],
                capture_output=True,
                text=True,
                timeout=60,
            )
            if proc.returncode == 0:
                gpu_info["ncu_status"] = "ok"
                gpu_info["ncu_csv_lines"] = len(proc.stdout.splitlines())
            elif "ERR_NVGPUCTRPERM" in proc.stderr or "ERR_NVGPUCTRPERM" in proc.stdout:
                gpu_info["ncu_status"] = "fallback-ERR_NVGPUCTRPERM"
            else:
                gpu_info["ncu_status"] = f"fallback-rc-{proc.returncode}"
        except subprocess.TimeoutExpired:
            gpu_info["ncu_status"] = "fallback-timeout-60s"

    return gpu_info
