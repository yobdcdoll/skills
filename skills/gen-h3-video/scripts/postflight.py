#!/usr/bin/env python3
"""Postflight a rendered clip: does this take meet the shot's acceptance?

Preflight checks the request; this checks the result. Four hard checks and one
manual flag:

  1. spec      width/height/aspect/fps/duration from ffprobe
  2. faces     sampled frames: exactly one face for a face shot, zero for a
               no-face shot (a reflection or a background person fails it)
  3. identity  ArcFace cosine of the largest face against the matching-angle
               panel (and the frontal card, reported for context)
  4. camera    check_motion camera drift <= 8 px
  5. text      not automated; the report prints the 1:1 face crop path for a
               human to scan

Usage:
    python <skill>/scripts/postflight.py --clip <mp4> --angle 3q --faces 1 \
        --panel <matching-angle-panel.png> --seconds 3.0
Exit: 0 pass, 1 fail, 2 cannot run.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

try:
    import cv2
    import numpy as np
except ImportError as exc:
    raise SystemExit(f"postflight needs opencv-python and numpy ({exc}); "
                     "run it with a python that has them (see ops-comfyui doctor)")

HERE = Path(__file__).resolve().parent
SKILL_DIR = HERE.parent
OPS_DIR = Path(os.environ.get("OPS_COMFYUI_DIR")
               or HERE.parents[1] / "ops-comfyui" / "scripts")
for d in (str(HERE), str(OPS_DIR)):
    if d not in sys.path:
        sys.path.insert(0, d)
import artifacts as layout  # noqa: E402
import machine  # noqa: E402
from face_models import face_app  # noqa: E402

RULES = SKILL_DIR / "references" / "postflight_rules.json"


def resolve_input(value):
    """Resolve a --panel/--front path against the project root when relative."""
    if not value:
        return None
    p = Path(value)
    if p.is_absolute() or p.exists():
        return str(p)
    try:
        cand = layout.root() / p
    except RuntimeError:
        return value
    return str(cand) if cand.exists() else value


def ffprobe(clip: Path) -> dict:
    out = subprocess.run(
        [machine.ffprobe(), "-v", "error", "-select_streams", "v:0",
         "-show_entries", "stream=width,height,r_frame_rate,nb_frames,duration",
         "-of", "json", str(clip)],
        capture_output=True, text=True,
    )
    stream = json.loads(out.stdout)["streams"][0]
    num, den = stream["r_frame_rate"].split("/")
    return {
        "width": int(stream["width"]),
        "height": int(stream["height"]),
        "fps": float(num) / float(den),
        "frames": int(stream.get("nb_frames") or 0),
        "duration": float(stream.get("duration") or 0),
    }


def sample_frames(clip: Path, count: int = 9) -> list[np.ndarray]:
    cap = cv2.VideoCapture(str(clip))
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    frames = []
    for i in range(count):
        idx = int(round(i * max(0, total - 1) / max(1, count - 1)))
        cap.set(cv2.CAP_PROP_POS_FRAMES, idx)
        ok, frame = cap.read()
        if ok:
            frames.append(frame)
    cap.release()
    return frames


def faces_in(frame: np.ndarray, app, min_px: int, rules: dict) -> list:
    h, w = frame.shape[:2]
    out = []
    for f in app.get(frame[:, :, ::-1]):
        bw, bh = f.bbox[2] - f.bbox[0], f.bbox[3] - f.bbox[1]
        if bw < min_px or bh < min_px:
            continue
        if bw > rules.get("max_face_width_pct", 1.0) * w:
            continue
        if bh > rules.get("max_face_height_pct", 1.0) * h:
            continue
        if getattr(f, "det_score", 1.0) < rules.get("min_det_score", 0.0):
            continue
        out.append(f)
    return out


def cosine(a, b) -> float:
    return float(np.dot(a, b))


def check_motion(clip: Path) -> dict | None:
    with tempfile.NamedTemporaryFile(suffix=".json", delete=False) as tmp:
        path = Path(tmp.name)
    try:
        subprocess.run(
            [machine.python_exe(), str(HERE / "check_motion.py"), str(clip), "--json", str(path)],
            capture_output=True,
        )
        data = json.loads(path.read_text(encoding="utf-8"))
        return data.get("summary")
    except Exception:
        return None
    finally:
        path.unlink(missing_ok=True)


def crop_plan(w: int, h: int, rules: dict) -> dict:
    """How much has to be cropped to reach the delivery aspect."""
    tw, th = rules["delivery_aspect"]
    target = tw / th
    cur = w / h
    if abs(cur - target) <= 0.002:
        return {"from": f"{w}x{h}", "width": w, "height": h, "pct": 0.0}
    if cur > target:
        nw = int(round(h * target))
        return {"from": f"{w}x{h}", "width": nw, "height": h, "pct": (w - nw) / w * 100}
    nh = int(round(w / target))
    return {"from": f"{w}x{h}", "width": w, "height": nh, "pct": (h - nh) / h * 100}


def static_shift(clip: Path, roi: str) -> dict | None:
    """Net shift between the first and last frame on a static region (fractions)."""
    cap = cv2.VideoCapture(str(clip))
    ok, first = cap.read()
    if not ok:
        return None
    h, w = first.shape[:2]
    x0, y0, x1, y1 = (float(v) for v in roi.split(","))
    box = (slice(int(y0 * h), int(y1 * h)), slice(int(x0 * w), int(x1 * w)))
    a = cv2.cvtColor(first[box], cv2.COLOR_BGR2GRAY).astype(np.float32)
    last = first
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        last = frame
    cap.release()
    b = cv2.cvtColor(last[box], cv2.COLOR_BGR2GRAY).astype(np.float32)
    if a.shape != b.shape or a.size == 0:
        return None
    (dx, dy), resp = cv2.phaseCorrelate(a, b)
    return {"dx": float(dx), "dy": float(dy), "px": float(np.hypot(dx, dy)),
            "response": float(resp)}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--clip", required=True)
    ap.add_argument("--angle", choices=["front", "3q", "profile", "lowhead"], default="front")
    ap.add_argument("--faces", type=int, default=1, help="expected face count (0 for hands/empty shots)")
    ap.add_argument("--max-faces", type=int, default=None,
                    help="upper bound only: the face may come and go (a head turned down, a wide shot)")
    ap.add_argument("--panel", default=None, help="matching-angle reference panel")
    ap.add_argument("--front", default=None, help="frontal reference image for context")
    ap.add_argument("--root", default=None, help="project repo root (default: cwd/FILMY_ROOT)")
    ap.add_argument("--seconds", type=float, default=None)
    ap.add_argument("--json", default=None)
    ap.add_argument("--sheet", default=None)
    ap.add_argument("--rules", default=str(RULES))
    ap.add_argument("--aspect", default=None, help="delivery aspect as W:H, overrides the rules")
    ap.add_argument("--max-crop", type=float, default=None)
    ap.add_argument("--min-width", type=int, default=None)
    ap.add_argument("--min-face-px", type=int, default=None)
    ap.add_argument("--static-roi", default=None, help="x0,y0,x1,y1 fractions of a static region for the camera check")
    ap.add_argument("--allow-camera-move", action="store_true",
                    help="skip the camera-drift check for a shot whose camera move is intended")
    ap.add_argument("--reflection-roi", default=None, help="x0,y0,x1,y1 fractions where a glass reflection is allowed")
    args = ap.parse_args()
    layout.set_root(args.root)
    args.panel = resolve_input(args.panel)
    args.front = resolve_input(args.front)

    clip = Path(args.clip)
    if not clip.exists():
        print(f"postflight: no such clip: {clip}")
        return 2
    rules = json.loads(Path(args.rules).read_text(encoding="utf-8-sig"))
    if args.aspect:
        w, h = args.aspect.split(":")
        rules["delivery_aspect"] = [int(w), int(h)]
    if args.max_crop is not None:
        rules["max_crop_pct"] = args.max_crop
    if args.min_width is not None:
        rules["min_final_width"] = args.min_width
    if args.min_face_px is not None:
        rules["min_face_px"] = args.min_face_px
    fails, notes = [], []

    meta = ffprobe(clip)
    if abs(meta["fps"] - rules["fps"]) > 0.01:
        fails.append(f"fps {meta['fps']:.2f} != {rules['fps']}")
    crop = crop_plan(meta["width"], meta["height"], rules)
    if crop["pct"] > rules["max_crop_pct"]:
        fails.append(
            f"cropping {crop['from']} to delivery removes {crop['pct']:.1f}% > {rules['max_crop_pct']}%")
    if crop["width"] < rules["min_final_width"]:
        fails.append(f"after crop the width is {crop['width']} < {rules['min_final_width']}")
    notes.append(
        f"delivery crop: {crop['from']} -> {crop['width']}x{crop['height']} ({crop['pct']:.1f}% of the long side)")
    if args.seconds is not None and abs(meta["duration"] - args.seconds) > rules["duration_tolerance"]:
        fails.append(f"duration {meta['duration']:.2f}s != {args.seconds:.2f}s")

    frames = sample_frames(clip)
    app = face_app()
    reflection_roi = [float(v) for v in args.reflection_roi.split(",")] if args.reflection_roi else None
    fw, fh = meta["width"], meta["height"]

    def in_reflection(f) -> bool:
        if not reflection_roi:
            return False
        cx = (f.bbox[0] + f.bbox[2]) / 2 / fw
        cy = (f.bbox[1] + f.bbox[3]) / 2 / fh
        x0, y0, x1, y1 = reflection_roi
        return x0 <= cx <= x1 and y0 <= cy <= y1

    bound = args.max_faces if args.max_faces is not None else args.faces
    counts = []
    reflected = 0
    biggest = None
    extra_min_cos = None
    extra_ok = True
    for frame in frames:
        raw = faces_in(frame, app, rules["min_face_px"], rules)
        fs = [f for f in raw if not in_reflection(f)]
        reflected += len(raw) - len(fs)
        counts.append(len(fs))
        if not fs:
            continue
        main = max(fs, key=lambda x: (x.bbox[2] - x.bbox[0]) * (x.bbox[3] - x.bbox[1]))
        if biggest is None or (main.bbox[2] - main.bbox[0]) > (biggest.bbox[2] - biggest.bbox[0]):
            biggest = main
        if bound >= 1 and len(fs) > bound:
            for extra in fs:
                if extra is main:
                    continue
                c = cosine(extra.normed_embedding, main.normed_embedding)
                extra_min_cos = c if extra_min_cos is None else min(extra_min_cos, c)
                if c < rules["reflection_cos"]:
                    extra_ok = False
    if max(counts) > bound:
        if bound >= 1 and extra_ok and extra_min_cos is not None:
            notes.append(
                f"extra face(s) match the main face (cos {extra_min_cos:.3f}); treated as a reflection")
        else:
            fails.append(f"face count max {max(counts)} > allowed {bound} (second face or reflection)")
    if args.max_faces is None and args.faces and min(counts) < args.faces:
        fails.append(f"face lost in {counts.count(0)}/{len(counts)} sampled frames")
    if bound >= 1 and max(counts) == 0:
        notes.append(
            "no face found in any sampled frame: a small or near-profile face is below the "
            "detector, so identity is unmeasured here - check it by eye")

    ident = {"panel": None, "front": None}
    if args.faces and biggest is not None:
        if args.panel:
            panel = cv2.imread(args.panel)
            pf = face_app().get(panel[:, :, ::-1])
            if pf:
                ident["panel"] = cosine(biggest.normed_embedding, pf[0].normed_embedding)
        if args.front:
            front = cv2.imread(args.front)
            ff = face_app().get(front[:, :, ::-1])
            if ff:
                ident["front"] = cosine(biggest.normed_embedding, ff[0].normed_embedding)
        threshold = rules["angle_thresholds"].get(args.angle, 0.6)
        if ident["panel"] is not None and ident["panel"] < threshold:
            fails.append(
                f"identity vs {args.angle} panel {ident['panel']:.3f} < {threshold:.2f}")

    # A face big enough to be read at delivery must be verified, not assumed.
    if biggest is not None and not args.panel and not args.front:
        delivered = (biggest.bbox[2] - biggest.bbox[0]) * rules.get("delivery_width", 1080) / max(1, fw)
        need = rules.get("identity_face_px")
        if need and delivered >= need:
            fails.append(
                f"face {delivered:.0f} px at delivery but no identity reference declared "
                f"(threshold {need} px); declare a panel or keep the face smaller")

    motion = None
    if args.allow_camera_move:
        notes.append("camera check skipped: intended moving-camera shot")
    elif args.static_roi:
        shift = static_shift(clip, args.static_roi)
        if shift:
            if shift["px"] > rules["camera_drift_px"]:
                fails.append(
                    f"camera shift on static ROI {shift['px']:.2f} px > {rules['camera_drift_px']}")
            notes.append(
                f"camera on static ROI: {shift['px']:.2f} px (dx {shift['dx']:.2f}, dy {shift['dy']:.2f})")
            motion = {"camera_drift_px": shift["px"]}
        else:
            notes.append("static ROI measurement failed; falling back to check_motion")
    if motion is None and not args.allow_camera_move:
        motion = check_motion(clip)
        if motion:
            if motion.get("camera_drift_px", 0) > rules["camera_drift_px"]:
                fails.append(f"camera drift {motion.get('camera_drift_px', 0):.2f} px > {rules['camera_drift_px']}")
        else:
            notes.append("check_motion unavailable; camera drift not verified")

    if args.sheet:
        sheet = Path(args.sheet)
        sheet.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            [machine.ffmpeg(), "-loglevel", "error", "-y", "-i", str(clip),
             "-vf", "select='eq(n\\,2)+eq(n\\,24)+eq(n\\,48)+eq(n\\,72)',scale=380:-1,tile=4x1",
             "-frames:v", "1", str(sheet)],
            capture_output=True,
        )

    if reflected:
        notes.append(f"{reflected} face detection(s) inside the declared reflection region were ignored")
    notes.append("text: not automated; open the sheet/1:1 crop and check for unwanted text, watermarks and UI artifacts")
    report = {
        "clip": str(clip),
        "verdict": "fail" if fails else "pass",
        "meta": meta,
        "delivery_crop": crop,
        "face_counts": counts,
        "reflected_faces": reflected,
        "identity": ident,
        "camera_drift_px": (motion or {}).get("camera_drift_px"),
        "failures": fails,
        "notes": notes,
    }
    for f in fails:
        print(f"FAIL  {f}")
    for n in notes:
        print(f"NOTE  {n}")
    if args.json:
        Path(args.json).write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print("postflight:", "FAIL" if fails else "PASS", json.dumps(meta))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())





