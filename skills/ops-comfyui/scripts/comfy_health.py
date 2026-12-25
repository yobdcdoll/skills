#!/usr/bin/env python3
"""Check whether ComfyUI is actually computing, not just holding a queue slot.

A stuck H3 job stays in queue_running forever while the GPU sits idle. A fixed
wall-clock timeout misses the difference between "slow" and "dead"; this checks
the GPU 3D engine utilization, CPU and the newest ComfyUI log mtime instead.

Usage:
  python scripts/comfy_health.py            # human summary, exit 0 OK / 3 BUSY / 2 STUCK
  python scripts/comfy_health.py --json     # machine-readable
  python scripts/comfy_health.py --watch --interval 10 --idle-samples 6

Host / log path come from machine.py (COMFY_HOST / COMFY_LOG_GLOB override).
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gpu_util  # noqa: E402
import machine  # noqa: E402

HOST = machine.host()


def queue_state() -> tuple[int, int]:
    with urllib.request.urlopen(f"{HOST}/queue", timeout=10) as r:
        q = json.loads(r.read().decode())
    return len(q.get("queue_running", [])), len(q.get("queue_pending", []))


def gpu_3d_util() -> float | None:
    """GPU engine utilization percentage (any vendor), or None if unknown."""
    return gpu_util.gpu_util_pct()


def cpu_total_pct() -> float | None:
    """Total system CPU percentage."""
    if os.name == "nt":
        ps = (
            "(Get-CimInstance Win32_PerfFormattedData_PerfOS_Processor "
            "| Where-Object { $_.Name -eq '_Total' }).PercentProcessorTime"
        )
        try:
            out = subprocess.run(
                ["powershell", "-NoProfile", "-Command", ps],
                capture_output=True, text=True, timeout=20,
            )
            return float(out.stdout.strip().splitlines()[-1])
        except Exception:
            return None
    try:
        load1 = os.getloadavg()[0]
        cores = os.cpu_count() or 1
        return max(0.0, min(100.0, 100.0 * load1 / cores))
    except Exception:
        return None


def newest_log_age_s() -> float | None:
    pattern = machine.log_glob()
    files = glob.glob(pattern) if pattern else []
    if not files:
        return None
    newest = max(files, key=os.path.getmtime)
    return time.time() - os.path.getmtime(newest)


def sample() -> dict:
    running, pending = queue_state()
    util = gpu_3d_util()
    cpu = cpu_total_pct()
    age = newest_log_age_s()
    return {
        "running": running,
        "pending": pending,
        "gpu_3d_pct": util,
        "cpu_pct": cpu,
        "log_age_s": None if age is None else round(age, 1),
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--watch", action="store_true", help="keep sampling until a verdict")
    ap.add_argument("--interval", type=float, default=10.0)
    ap.add_argument("--idle-samples", type=int, default=6,
                    help="consecutive GPU-idle samples with a running task -> STUCK")
    ap.add_argument("--gpu-idle-pct", type=float, default=3.0)
    ap.add_argument("--cpu-idle-pct", type=float, default=10.0)
    ap.add_argument("--log-stale-s", type=float, default=120.0)
    args = ap.parse_args()

    idle = 0
    while True:
        s = sample()
        if s["running"] == 0 and s["pending"] == 0:
            verdict = "IDLE"
            code = 0
        elif (
            s["gpu_3d_pct"] is not None and s["gpu_3d_pct"] < args.gpu_idle_pct
            and s["cpu_pct"] is not None and s["cpu_pct"] < args.cpu_idle_pct
        ):
            idle += 1
            log_stale = s["log_age_s"] is None or s["log_age_s"] > args.log_stale_s
            if idle >= args.idle_samples and log_stale:
                verdict = "STUCK"
                code = 2
            else:
                verdict = "BUSY-OR-LOADING"
                code = 3
        else:
            idle = 0
            verdict = "BUSY"
            code = 3

        s["verdict"] = verdict
        if args.json:
            print(json.dumps(s, ensure_ascii=False), flush=True)
        else:
            print(
                f"{verdict:<16} running={s['running']} pending={s['pending']} "
                f"gpu3d={s['gpu_3d_pct']}% cpu={s['cpu_pct']}% log_age={s['log_age_s']}s "
                f"idle_samples={idle}",
                flush=True,
            )
        if not args.watch:
            return code
        if verdict in ("IDLE", "STUCK"):
            return code
        time.sleep(args.interval)


if __name__ == "__main__":
    raise SystemExit(main())
