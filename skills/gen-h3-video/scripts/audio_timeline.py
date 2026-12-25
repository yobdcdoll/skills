#!/usr/bin/env python3
"""Print an RMS timeline of a clip's audio track.

The point is to check that generated sound events line up with the visual
timeline: a draw hiss in the draw window, near-silence while the smoke is
held, an exhale in the exhale window.

Usage:
  python <skill>/scripts/audio_timeline.py clip.mp4 [--step 0.2] [--json out.json]
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

HERE = Path(__file__).resolve().parent
OPS_DIR = Path(os.environ.get("OPS_COMFYUI_DIR")
               or HERE.parents[1] / "ops-comfyui" / "scripts")
if str(OPS_DIR) not in sys.path:
    sys.path.insert(0, str(OPS_DIR))
import machine  # noqa: E402

import numpy as np


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("video")
    ap.add_argument("--step", type=float, default=0.2)
    ap.add_argument("--json", default=None)
    args = ap.parse_args()

    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
        wav_path = tmp.name
    subprocess.run([machine.ffmpeg(), "-y", "-v", "error", "-i", args.video, "-ac", "1", "-ar", "16000", wav_path], check=False)
    try:
        with wave.open(wav_path, "rb") as w:
            rate = w.getframerate()
            data = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0
    except Exception:
        print("no audio track")
        if args.json:
            Path(args.json).write_text("[]", encoding="utf-8")
        Path(wav_path).unlink(missing_ok=True)
        return 1
    Path(wav_path).unlink(missing_ok=True)
    if len(data) == 0:
        print("empty audio")
        if args.json:
            Path(args.json).write_text("[]", encoding="utf-8")
        return 1

    win = max(1, int(rate * args.step))
    rows = []
    for start in range(0, len(data) - win + 1, win):
        chunk = data[start:start + win]
        rms = float(np.sqrt(np.mean(chunk ** 2)))
        rows.append({"t": round(start / rate, 2), "rms": round(rms, 4)})

    if not rows:
        print("no audio")
        return 1
    peak = max(rows, key=lambda r: r["rms"])
    print(f"audio {len(data)/rate:.2f}s, peak {peak['rms']:.4f} at {peak['t']:.2f}s")
    for r in rows:
        bar = "#" * int(min(60, r["rms"] * 600))
        print(f'{r["t"]:5.2f}s {r["rms"]:.4f} {bar}')
    if args.json:
        Path(args.json).write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
