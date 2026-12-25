#!/usr/bin/env python3
"""Sample GPU 3D engine utilization for stuck detection.

Order of samplers:
  1. Windows performance counters (works on AMD / Intel / NVIDIA under WDDM)
  2. `nvidia-smi`
  3. `rocm-smi --showuse --json`
Each returns a percentage or None; `comfy_health.py` treats None as unknown.

Usage:
  python gpu_util.py [--samples 3] [--interval-sec 30]
  # prints `gpu3d_total=<pct>` per sample, exit 0 if at least one sample worked
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time


def _windows_perf_counter() -> float | None:
    ps = (
        "$x=Get-CimInstance Win32_PerfFormattedData_GPUPerformanceCounters_GPUEngine "
        "| Where-Object { $_.Name -like '*engtype_3D*' } "
        "| Measure-Object -Property UtilizationPercentage -Sum; "
        "if ($x) { $x.Sum } else { -1 }"
    )
    try:
        out = subprocess.run(
            ["powershell", "-NoProfile", "-Command", ps],
            capture_output=True, text=True, timeout=20,
        )
        val = float(out.stdout.strip().splitlines()[-1])
        return val if val >= 0 else None
    except Exception:
        return None


def _nvidia_smi() -> float | None:
    if not shutil.which("nvidia-smi"):
        return None
    try:
        out = subprocess.run(
            ["nvidia-smi", "--query-gpu=utilization.gpu", "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=15,
        )
        vals = [float(x) for x in out.stdout.split() if x.strip()]
        return max(vals) if vals else None
    except Exception:
        return None


def _rocm_smi() -> float | None:
    if not shutil.which("rocm-smi"):
        return None
    try:
        out = subprocess.run(
            ["rocm-smi", "--showuse", "--json"],
            capture_output=True, text=True, timeout=15,
        )
        data = json.loads(out.stdout)
        vals = []
        for card in data.values():
            if isinstance(card, dict):
                for k, v in card.items():
                    if "GPU use" in k or "gpu_use" in k.lower():
                        try:
                            vals.append(float(str(v).rstrip("%")))
                        except ValueError:
                            pass
        return max(vals) if vals else None
    except Exception:
        return None


def gpu_util_pct() -> float | None:
    """Best-effort GPU utilization percentage for this machine, or None."""
    order = []
    if os.name == "nt":
        order.append(_windows_perf_counter)
    order += [_nvidia_smi, _rocm_smi]
    for fn in order:
        val = fn()
        if val is not None:
            return val
    return None


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--samples", type=int, default=1)
    ap.add_argument("--interval-sec", type=float, default=30.0)
    args = ap.parse_args(argv)
    ok = 0
    for i in range(max(1, args.samples)):
        val = gpu_util_pct()
        if val is None:
            print("gpu3d_total=unknown")
        else:
            ok += 1
            print(f"gpu3d_total={val:.1f}")
        if i + 1 < args.samples:
            time.sleep(max(0.0, args.interval_sec))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
