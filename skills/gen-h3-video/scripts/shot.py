#!/usr/bin/env python3
"""Run one shot from a spec: preflight -> render -> postflight -> copy.

The spec is the contract; project defaults come from
`docs/content/<project>/shot-config.json`. Nothing here is tied to a character,
a size or an aspect.

    python <skill>/scripts/shot.py plan  --spec shotlists/shots/<project>/<shot>.json
    python <skill>/scripts/shot.py run   --spec shotlists/shots/<project>/<shot>.json
    python <skill>/scripts/shot.py check --spec shotlists/shots/<project>/<shot>.json --clip <mp4>

Run from the project repo root (artifacts/ and docs/content/ live there).
Default workflows come from this skill's assets/workflows/.
Exit: 0 pass, 1 gate failed, 2 bad spec / environment.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILL_DIR = HERE.parent
OPS_DIR = Path(os.environ.get("OPS_COMFYUI_DIR")
               or HERE.parents[1] / "ops-comfyui" / "scripts")
if not OPS_DIR.is_dir():
    raise SystemExit(f"ops-comfyui scripts not found: {OPS_DIR} — install the full bundle or set OPS_COMFYUI_DIR")
sys.path.insert(0, str(OPS_DIR))
import artifacts as layout  # noqa: E402
import comfy_run as cr  # noqa: E402
import comfy_server as srv  # noqa: E402
import machine  # noqa: E402
import preflight  # noqa: E402

FIRST_REF_SIZE = "max"
DEFAULT_WORKFLOWS = {
    "r2v": SKILL_DIR / "assets" / "workflows" / "minimax_h3_r2v.json",
    "i2v": SKILL_DIR / "assets" / "workflows" / "minimax_h3_i2v_continuation.json",
}


def resolve_workflow(spec: dict, shot_type: str) -> Path:
    wf = spec.get("workflow")
    if wf:
        p = Path(wf)
        if p.is_absolute():
            candidates = [p]
        else:
            candidates = [layout.root() / p, p, SKILL_DIR / "assets" / "workflows" / p.name]
        for cand in candidates:
            if cand.is_file():
                return cand
        raise SystemExit(
            f"workflow not found: {wf} (looked in project root and {SKILL_DIR / 'assets' / 'workflows'})")
    return DEFAULT_WORKFLOWS[shot_type]


def load_spec(path: Path) -> dict:
    spec = json.loads(path.read_text(encoding="utf-8-sig"))
    root = layout.root()
    if spec.get("config"):
        config_path = Path(spec["config"])
        if not config_path.is_absolute():
            config_path = root / config_path
    else:
        config_path = root / "docs" / "content" / spec["project"] / "shot-config.json"
    spec["_config"] = json.loads(config_path.read_text(encoding="utf-8-sig")) if config_path.exists() else {}
    if "size" not in spec:
        refs = spec.get("refs") or []
        is_face = any(r.get("role") in ("front", "3q", "profile", "lowhead") for r in refs)
        sizes = (spec.get("_config") or {}).get("size") or {}
        fallback = sizes.get("face" if is_face else "other") or ([768, 1344] if is_face else [576, 1024])
        spec["size"] = list(fallback)
    for key in ("project", "shot", "type", "seed", "prompt_file"):
        if key not in spec:
            raise SystemExit(f"spec {path} is missing {key!r}")
    return spec


def prompt_of(spec: dict) -> str:
    return (layout.root() / spec["prompt_file"]).read_text(encoding="utf-8").strip()


def delivery(spec: dict) -> dict:
    d = dict((spec.get("_config") or {}).get("delivery") or {})
    d.update(spec.get("delivery") or {})
    return d


def panel_for(spec: dict) -> str | None:
    acc = spec.get("acceptance") or {}
    root = layout.root()
    if acc.get("panel"):
        return str(root / acc["panel"])
    ident = (spec.get("_config") or {}).get("identity") or {}
    name = (ident.get("refs") or {}).get(acc.get("angle", ""))
    if name and ident.get("roles_dir"):
        return str(root / ident["roles_dir"] / name)
    return None


def build_r2v(spec: dict) -> dict:
    root = layout.root()
    wf = json.loads(resolve_workflow(spec, "r2v").read_text(encoding="utf-8"))
    api = cr.build_flat_api(wf)
    models = spec.get("models") or {}
    for node in api.values():
        if node["class_type"] == "UNETLoader" and models.get("unet"):
            node["inputs"]["unet_name"] = models["unet"]
        if node["class_type"] == "LoraLoaderModelOnly" and models.get("lora"):
            node["inputs"]["lora_name"] = models["lora"]

    refs = spec.get("refs") or []
    if not refs:
        raise SystemExit("r2v spec has no refs")
    slots = sorted((k for k, v in api.items() if v["class_type"] == "LoadImage"), key=int)
    cond = next(k for k, v in api.items() if v["class_type"] == "MiniMaxH3ReferenceToVideo")
    for i, ref in enumerate(refs):
        name = cr.upload_image(str(root / ref["path"]))
        if i < len(slots):
            api[slots[i]]["inputs"]["image"] = name
        else:
            nid = str(max(int(k) for k in api if k.isdigit()) + 1)
            api[nid] = {"class_type": "LoadImage", "inputs": {"image": name}}
            api[cond]["inputs"][f"ref_images.ref_image_{i}"] = [nid, 0]
    for i in range(len(refs), max(len(slots), len(refs))):
        api[cond]["inputs"][f"ref_images.ref_image_{i}"] = None

    prompt = prompt_of(spec)
    for node in api.values():
        if node["class_type"] == "PrimitiveStringMultiline":
            node["inputs"]["value"] = prompt
        elif node["class_type"] == "PrimitiveFloat":
            node["inputs"]["value"] = float(spec.get("seconds", 3.0))
        elif node["class_type"] == "RandomNoise":
            node["inputs"]["noise_seed"] = int(spec["seed"])
        elif node["class_type"] == "MiniMaxH3ReferenceToVideo":
            node["inputs"]["width"] = int(spec["size"][0])
            node["inputs"]["height"] = int(spec["size"][1])
            node["inputs"]["ref_image_size"] = spec.get("ref_image_size") or FIRST_REF_SIZE

    save = next(k for k, v in api.items() if v["class_type"] == "SaveVideo")
    api[save]["inputs"]["filename_prefix"] = f"h3/{spec['project']}_{spec['shot']}"
    api, problems = cr.prepare(api)
    if problems:
        raise SystemExit(f"invalid graph: {problems}")
    return api


def gate_preflight(api: dict, spec: dict) -> bool:
    fails, notes, checks = preflight.check(
        api, {"seconds": spec.get("seconds"), "width": spec["size"][0], "height": spec["size"][1],
              "faces": (spec.get("acceptance") or {}).get("faces", 0)})
    for name, fs in checks:
        print(("FAIL  " if fs else "PASS  ") + name)
        for f in fs:
            print("      - " + f)
    for note in notes:
        print("NOTE  " + note)
    return not fails


def postflight_cli(spec: dict, clip: Path) -> int:
    acc = spec.get("acceptance") or {}
    d = delivery(spec)
    root = layout.root()
    duration = (spec.get("trim") or [None, spec.get("seconds", 0)])[1]
    cmd = [machine.python_exe(), str(HERE / "postflight.py"), "--clip", str(clip),
           "--angle", acc.get("angle", "front"), "--faces", str(acc.get("faces", 1)),
           "--seconds", str(duration)]
    panel = panel_for(spec)
    if panel:
        cmd += ["--panel", panel]
    if acc.get("front"):
        cmd += ["--front", str(root / acc["front"])]
    aspect = d.get("aspect")
    if aspect:
        cmd += ["--aspect", f"{aspect[0]}:{aspect[1]}"]
    if d.get("max_crop_pct") is not None:
        cmd += ["--max-crop", str(d["max_crop_pct"])]
    if d.get("min_width") is not None:
        cmd += ["--min-width", str(d["min_width"])]
    if acc.get("camera_roi"):
        cmd += ["--static-roi", ",".join(str(v) for v in acc["camera_roi"])]
    if acc.get("reflection_roi"):
        cmd += ["--reflection-roi", ",".join(str(v) for v in acc["reflection_roi"])]
    if acc.get("min_face_px") is not None:
        cmd += ["--min-face-px", str(acc["min_face_px"])]
    if acc.get("faces_max") is not None:
        cmd += ["--max-faces", str(acc["faces_max"])]
    if acc.get("moving_camera"):
        cmd += ["--allow-camera-move"]
    json_out = layout.stage_dir(spec["project"], "qc") / "postflight" / f"{spec['shot']}.json"
    sheet = json_out.with_suffix(".jpg")
    json_out.parent.mkdir(parents=True, exist_ok=True)
    cmd += ["--json", str(json_out), "--sheet", str(sheet)]
    return subprocess.run(cmd).returncode


def trim_clip(clip: Path, trim, dest: Path) -> Path:
    start, dur = float(trim[0]), float(trim[1])
    out = dest / (clip.stem + "_trim.mp4")
    subprocess.run(
        [machine.ffmpeg(), "-loglevel", "error", "-y", "-ss", str(start), "-t", str(dur), "-i", str(clip),
         "-c:v", "libx264", "-crf", "16", "-preset", "slow", "-c:a", "aac", "-b:a", "128k", str(out)],
        check=True)
    return out


def latest_clip(directory: Path) -> Path | None:
    clips = sorted(directory.glob("*.mp4"), key=lambda p: p.stat().st_mtime, reverse=True)
    return clips[0] if clips else None


def run_r2v(spec: dict, dry: bool) -> tuple[Path | None, bool]:
    api = build_r2v(spec)
    if not gate_preflight(api, spec):
        return None, False
    version = int(spec.get("version", 1))
    dest = Path(str(layout.gen_dir(spec["project"], spec["shot"], version)))
    layout.write_run(dest, tool="shot_r2v",
                     workflow=spec.get("workflow") or "workflows/minimax_h3_r2v.json",
                     shot=spec["shot"], version=version, seed=spec["seed"],
                     width=spec["size"][0], height=spec["size"][1],
                     seconds=spec.get("seconds"), prompt=prompt_of(spec),
                     refs=[r["path"] for r in spec.get("refs", [])])
    if dry:
        dest.mkdir(parents=True, exist_ok=True)
        (dest / "api.json").write_text(json.dumps(api, ensure_ascii=False, indent=1), encoding="utf-8")
        print("plan: api saved to", dest / "api.json")
        return None, True
    pid = cr.submit(api)
    print("queued", pid)
    entry = cr.wait(pid, 45.0)
    status = (entry.get("status") or {}).get("status_str")
    print("status", status)
    if status != "success":
        return None, False
    cr.collect(entry, str(dest))
    clip = latest_clip(dest)
    if clip and spec.get("trim"):
        clip = trim_clip(clip, spec["trim"], dest)
    return clip, True


def run_i2v(spec: dict, dry: bool) -> tuple[Path | None, bool]:
    wf = json.loads(resolve_workflow(spec, "i2v").read_text(encoding="utf-8"))
    shot = {
        "ep": spec["shot"],
        "shot": spec.get("name", "take"),
        "version": int(spec.get("version", 1)),
        "seconds": float(spec.get("seconds", 4.4)),
        "seed": int(spec["seed"]),
        "first_frame": spec["first_frame"],
        "prompt": prompt_of(spec),
    }
    if spec.get("last_frame"):
        shot["last_frame"] = spec["last_frame"]
    defaults = {"width": spec["size"][0], "height": spec["size"][1], "timeout_min": 45, "value": False}
    record = cr.run_shot(shot, defaults, wf, dry, spec["project"])
    if record.get("status") not in ("success", "dry"):
        return None, False
    version = int(spec.get("version", 1))
    dest = Path(str(layout.gen_dir(spec["project"], f"{spec['shot']}-{shot['shot']}", version)))
    clip = latest_clip(dest)
    if clip and spec.get("trim"):
        clip = trim_clip(clip, spec["trim"], dest)
    return clip, True


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["plan", "run", "check"])
    ap.add_argument("--spec", required=True)
    ap.add_argument("--clip", default=None)
    ap.add_argument("--root", default=None, help="project repo root (default: cwd/FILMY_ROOT)")
    ap.add_argument("--server", choices=("keep", "auto", "stop"), default="auto")
    args = ap.parse_args()
    layout.set_root(args.root)

    spec = load_spec(Path(args.spec))
    if args.cmd == "check":
        clip = Path(args.clip) if args.clip else None
        if clip is None:
            raise SystemExit("check needs --clip")
        return postflight_cli(spec, clip)

    started = 0
    if args.server != "keep":
        started = srv.up()
        if started < 0:
            return 2
    cr.acquire()
    try:
        dry = args.cmd == "plan"
        if spec["type"] == "r2v":
            clip, ok = run_r2v(spec, dry)
        elif spec["type"] == "i2v":
            clip, ok = run_i2v(spec, dry)
        else:
            raise SystemExit(f"type {spec['type']!r} is not wired in shot.py yet")
        if dry:
            return 0 if ok else 1
        if not ok or clip is None:
            return 1
        print("clip", clip)
        rc = postflight_cli(spec, clip)
        if rc == 0 and spec.get("output"):
            dst = layout.root() / spec["output"]
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(clip, dst)
            print("copied to", dst)
        return rc
    finally:
        cr.release()
        if args.server == "stop" or started == 1:
            srv.down()


if __name__ == "__main__":
    sys.exit(main())
