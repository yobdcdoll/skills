#!/usr/bin/env python3
"""Run the three objective QC checks on one clip and write a pass/fail report.

Usage:
  python <skill>/scripts/qc_shot.py clip.mp4 --name p17hold
  # report -> artifacts/<project>/qc/p17hold.md
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
OPS_DIR = Path(os.environ.get("OPS_COMFYUI_DIR")
               or HERE.parents[1] / "ops-comfyui" / "scripts")
for d in (str(HERE), str(OPS_DIR)):
    if d not in sys.path:
        sys.path.insert(0, d)
import artifacts as layout  # noqa: E402
import machine  # noqa: E402

PY = machine.python_exe()


def run_json(script: str, video: str, extra: list[str] | None = None) -> dict:
    tmp = layout.shared("tmp") / (Path(script).stem + "_" + Path(video).stem + ".json")
    cmd = [PY, str(HERE / script), video, "--json", str(tmp)] + (extra or [])
    subprocess.run(cmd, capture_output=True, text=True)
    return json.loads(tmp.read_text(encoding="utf-8"))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("video")
    ap.add_argument("--audio-source", default=None, help="clip that still has the H3 audio track")
    ap.add_argument("--name", default=None)
    ap.add_argument("--project", default=None, help="artifacts/<project>; inferred from the clip path")
    ap.add_argument("--out", default=None)
    ap.add_argument("--root", default=None, help="project repo root (default: cwd/FILMY_ROOT)")
    args = ap.parse_args()
    layout.set_root(args.root)

    name = args.name or Path(args.video).stem
    if args.out:
        out = Path(args.out)
    else:
        try:
            project = args.project or layout.project_of(args.video)
        except ValueError:
            project = args.project or layout.default_project()
        out = layout.stage_dir(project, "qc") / f"{name}.md"
    out.parent.mkdir(parents=True, exist_ok=True)

    motion = run_json("audit_motion.py", args.video)["summary"]
    camera = run_json("check_motion.py", args.video)["summary"]
    audio = run_json("audio_timeline.py", args.audio_source or args.video, ["--step", "0.2"])

    peak = max(audio, key=lambda r: r["rms"]) if audio else {"t": -1, "rms": 0}
    motion_ok = motion["frozen_pct"] <= 20 and motion["mean_total"] >= 1.5 and motion["longest_frozen_frames"] <= 8
    camera_ok = camera["camera_drift_px"] <= 8 and abs(camera["head_scale_pct"]) <= 5 and abs(camera["head_roll_deg"]) <= 4
    audio_ok = peak["rms"] >= 0.0015

    lines = [
        f"# QC · {name}",
        "",
        f"- 文件：`{args.video}`",
        f"- 帧数：{motion['frames']} @ {motion['fps']} fps",
        "",
        "| 项 | 值 | 通过 |",
        "| --- | --- | --- |",
        f"| 近静止帧 | {motion['frozen_pct']}% | {'是' if motion['frozen_pct'] <= 20 else '否'} |",
        f"| 平均帧差 | {motion['mean_total']} | {'是' if motion['mean_total'] >= 1.5 else '否'} |",
        f"| 最长冻结 | {motion['longest_frozen_frames']} 帧 | {'是' if motion['longest_frozen_frames'] <= 8 else '否'} |",
        f"| 机位漂移 | {camera['camera_drift_px']} px | {'是' if camera['camera_drift_px'] <= 8 else '否'} |",
        f"| 头部缩放 | {camera['head_scale_pct']}% | {'是' if abs(camera['head_scale_pct']) <= 5 else '否'} |",
        f"| 头部旋转 | {camera['head_roll_deg']}° | {'是' if abs(camera['head_roll_deg']) <= 4 else '否'} |",
        f"| 音频峰值 | {peak['rms']:.4f} @ {peak['t']:.2f}s | {'是' if audio_ok else '否'} |",
        "",
        f"**结论：{'PASS' if (motion_ok and camera_ok and audio_ok) else 'FAIL'}**",
        "",
        "> 仍需人工/抽帧确认：嘴唇开合时刻、视线目标、连戏（香烟位置、名牌、发型）、身份。",
    ]
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
