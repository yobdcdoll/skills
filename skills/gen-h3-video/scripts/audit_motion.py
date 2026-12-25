#!/usr/bin/env python3
"""Audit how much actually moves in a generated clip.

Reports per-second frame-difference energy in four regions (background, face,
smoke side, body) and the longest run of near-identical frames. A clip that
scores near zero everywhere is a still with a video wrapper.

Usage:
  python <skill>/scripts/audit_motion.py clip.mp4 [--face x0,y0,x1,y1] [--json out.json]
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import cv2
import numpy as np


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("video")
    ap.add_argument("--json", default=None)
    ap.add_argument("--fps", type=float, default=24.0)
    args = ap.parse_args()

    cap = cv2.VideoCapture(args.video)
    prev = None
    rows = []
    frozen = 0
    longest = 0
    run = 0
    idx = 0
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY).astype(np.float32)
        h, w = gray.shape
        if prev is not None:
            diff = np.abs(gray - prev)
            face = diff[int(0.10 * h):int(0.55 * h), int(0.30 * w):int(0.70 * w)].mean()
            smoke = diff[int(0.05 * h):int(0.55 * h), int(0.00 * w):int(0.30 * w)].mean()
            body = diff[int(0.55 * h):int(1.00 * h), int(0.20 * w):int(0.80 * w)].mean()
            bg = diff[int(0.00 * h):int(0.10 * h), :].mean()
            total = float(diff.mean())
            rows.append({
                "t": round(idx / args.fps, 2),
                "total": round(total, 3),
                "face": round(float(face), 3),
                "smoke": round(float(smoke), 3),
                "body": round(float(body), 3),
                "bg": round(float(bg), 3),
            })
            if total < 0.35:
                frozen += 1
                run += 1
                longest = max(longest, run)
            else:
                run = 0
        prev = gray
        idx += 1
    cap.release()

    n = max(len(rows), 1)
    summary = {
        "video": args.video,
        "frames": idx,
        "fps": args.fps,
        "mean_total": round(float(np.mean([r["total"] for r in rows])), 3),
        "mean_face": round(float(np.mean([r["face"] for r in rows])), 3),
        "mean_smoke": round(float(np.mean([r["smoke"] for r in rows])), 3),
        "mean_body": round(float(np.mean([r["body"] for r in rows])), 3),
        "frozen_pct": round(100.0 * frozen / n, 1),
        "longest_frozen_frames": longest,
        "motionless": bool(np.mean([r["total"] for r in rows]) < 0.5),
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    if args.json:
        Path(args.json).write_text(json.dumps({"summary": summary, "rows": rows}, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
