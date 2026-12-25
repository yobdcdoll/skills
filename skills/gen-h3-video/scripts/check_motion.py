#!/usr/bin/env python3
"""Objective motion check for a generated clip.

Measures, per second:
  - camera drift      median optical flow outside the face ROI
  - head drift        mean flow inside the ROI minus camera drift
  - warp              std of the ROI flow after removing its mean (non-rigid deformation)
  - flicker           mean abs difference of the ROI after motion compensation

The ROI defaults to the central face area of a 9:16 close-up; override with
--roi x0,y0,x1,y1 in fractions.

Usage:
  python <skill>/scripts/check_motion.py clip.mp4 [--roi 0.30,0.05,0.70,0.45] [--json out.json]
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

import cv2
import numpy as np


def read_gray(path: Path, scale: float = 0.5) -> list[np.ndarray]:
    cap = cv2.VideoCapture(str(path))
    frames = []
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        if scale != 1.0:
            gray = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
        frames.append(gray)
    cap.release()
    return frames


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("video")
    ap.add_argument("--roi", default="0.30,0.05,0.70,0.45")
    ap.add_argument("--scale", type=float, default=0.5)
    ap.add_argument("--json", default=None)
    args = ap.parse_args()

    path = Path(args.video)
    frames = read_gray(path, args.scale)
    if len(frames) < 3:
        raise SystemExit("need at least 3 frames")
    h, w = frames[0].shape
    x0, y0, x1, y1 = (float(v) for v in args.roi.split(","))
    rx0, ry0, rx1, ry1 = int(x0 * w), int(y0 * h), int(x1 * w), int(y1 * h)
    mask = np.zeros((h, w), np.uint8)
    mask[ry0:ry1, rx0:rx1] = 255
    bg = cv2.bitwise_not(mask)

    flow_params = dict(pyr_scale=0.5, levels=2, winsize=15, iterations=3, poly_n=5, poly_sigma=1.2, flags=0)
    rows = []
    head_dx = head_dy = 0.0
    warps = []
    nonrigids = []
    rolls = []
    scales = []
    flicks = []
    cams = []

    for i in range(1, len(frames)):
        prev, cur = frames[i - 1], frames[i]
        flow = cv2.calcOpticalFlowFarneback(prev, cur, None, **flow_params)
        flow *= 1.0 / args.scale

        bg_vals = flow[bg > 0]
        cam_x, cam_y = (float(np.median(bg_vals[:, 0])), float(np.median(bg_vals[:, 1]))) if len(bg_vals) else (0.0, 0.0)
        roi_vals = flow[mask > 0]
        roi_x, roi_y = float(np.mean(roi_vals[:, 0])), float(np.mean(roi_vals[:, 1]))
        rel_x, rel_y = roi_x - cam_x, roi_y - cam_y
        head_dx += rel_x
        head_dy += rel_y

        residual = roi_vals - np.array([roi_x, roi_y])
        warp = float(np.std(residual))
        warps.append(warp)

        # Non-rigid residual: fit a similarity transform to the ROI flow, then
        # measure what is left. A rigid head move fits; a stretching mouth does not.
        ys, xs = np.nonzero(mask)
        src = np.stack([xs, ys], axis=1).astype(np.float64)
        dst = src + roi_vals.astype(np.float64)
        n = len(src)
        A = np.zeros((2 * n, 4))
        b = np.zeros(2 * n)
        A[0::2, 0] = src[:, 0]
        A[0::2, 1] = -src[:, 1]
        A[0::2, 2] = 1
        A[1::2, 0] = src[:, 1]
        A[1::2, 1] = src[:, 0]
        A[1::2, 3] = 1
        b[0::2] = dst[:, 0]
        b[1::2] = dst[:, 1]
        sol, *_ = np.linalg.lstsq(A, b, rcond=None)
        a, bb, tx, ty = sol
        pred = np.stack([a * src[:, 0] - bb * src[:, 1] + tx, bb * src[:, 0] + a * src[:, 1] + ty], axis=1)
        nonrigid = float(np.std(pred - dst)) if n else 0.0
        nonrigids.append(nonrigid)
        rolls.append(float(np.arctan2(bb, a)))
        scales.append(float(np.hypot(a, bb)))
        cams.append(float(np.hypot(cam_x, cam_y)))

        # Motion-compensated difference inside the ROI.
        m = np.float32([[1, 0, -roi_x], [0, 1, -roi_y]])
        shifted = cv2.warpAffine(cur, m, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        diff = np.abs(shifted[ry0:ry1, rx0:rx1].astype(np.float32) - prev[ry0:ry1, rx0:rx1].astype(np.float32))
        flicks.append(float(np.mean(diff) / 255.0))

        fps = 24.0
        t = i / fps
        rows.append({
            "t": round(t, 2),
            "cam_px": round(float(np.hypot(cam_x, cam_y)), 2),
            "head_rel_px": round(float(np.hypot(rel_x, rel_y)), 2),
            "warp": round(warp, 2),
            "nonrigid": round(nonrigid, 3),
            "flicker": round(flicks[-1], 4),
        })

    n = len(rows)
    summary = {
        "video": str(path),
        "frames": len(frames),
        "fps": 24.0,
        "camera_drift_px": round(float(np.sum(cams)), 2),
        "head_drift_px": round(float(np.hypot(head_dx, head_dy)), 2),
        "warp_mean": round(float(np.mean(warps)), 2),
        "warp_max": round(float(np.max(warps)), 2),
        "nonrigid_mean": round(float(np.mean(nonrigids)), 3),
        "nonrigid_max": round(float(np.max(nonrigids)), 3),
        "head_roll_deg": round(float(np.degrees(np.sum(rolls))), 2),
        "head_scale_pct": round(float((np.prod(scales) - 1.0) * 100.0), 2),
        "flicker_mean": round(float(np.mean(flicks)), 4),
        "flicker_max": round(float(np.max(flicks)), 4),
    }
    summary["verdict"] = {
        "camera_locked": summary["camera_drift_px"] <= 6.0,
        "head_locked": summary["head_drift_px"] <= 10.0,
        "face_stable": summary["nonrigid_max"] <= 1.0 and summary["flicker_max"] <= 0.12,
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    for r in rows:
        print(f'{r["t"]:5.2f}s  cam {r["cam_px"]:5.2f}  head {r["head_rel_px"]:5.2f}  warp {r["warp"]:5.2f}  nonrigid {r["nonrigid"]:5.3f}  flick {r["flicker"]:.4f}')

    if args.json:
        Path(args.json).write_text(json.dumps({"summary": summary, "rows": rows}, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
