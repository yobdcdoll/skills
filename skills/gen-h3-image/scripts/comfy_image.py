#!/usr/bin/env python3
"""Run a ComfyUI image workflow from the CLI.

Handles both shapes used by the H3 image workflows:
  - UI workflow with one subgraph (minimax_h3_image_t2i.json)
  - flat UI workflow (minimax_h3_image_edit.json)
The terminal node is SaveImage. Optional --image uploads a reference and wires
it into every LoadImage node (image edit).

Run from the project repo root (artifacts/ and docs/content/ live there):
  python <skill>/scripts/comfy_image.py --prompt-file p.txt --seed 20251125 \
      --aspect "9:16 (Portrait Widescreen)" --megapixels 4 --prefix mv/plateA
  python <skill>/scripts/comfy_image.py --workflow <edit.json> \
      --image references/head-shoulder-1024x1024.png \
      --prompt-file uniform.txt --width 1760 --height 2368 --prefix mv/uniform

Shared ComfyUI scripts (comfy_run, comfy_server, preflight, artifacts, machine)
come from the sibling `ops-comfyui` skill; set OPS_COMFYUI_DIR when installed
separately.
"""
from __future__ import annotations

import argparse
import atexit
import json
import os
import sys
import urllib.parse
import urllib.request
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
OPS_DIR = Path(os.environ.get("OPS_COMFYUI_DIR")
               or Path(__file__).resolve().parents[2] / "ops-comfyui" / "scripts")
if not OPS_DIR.is_dir():
    raise SystemExit(f"ops-comfyui scripts not found: {OPS_DIR} — install the full bundle or set OPS_COMFYUI_DIR")
sys.path.insert(0, str(OPS_DIR))
import artifacts as layout  # noqa: E402
import comfy_run as cr  # noqa: E402
import machine  # noqa: E402

DEFAULT_WORKFLOW = SKILL_DIR / "assets" / "workflows" / "minimax_h3_image_t2i.json"


def set_prompt(api: dict, prompt: str, flat) -> None:
    if flat is not None and cr.set_param(flat, "replace", prompt):
        return
    for node in api.values():
        if node["class_type"] != "StringReplace":
            continue
        link = node["inputs"].get("replace")
        if isinstance(link, list) and str(link[0]) in api:
            api[str(link[0])]["inputs"]["value"] = prompt
            return
    raise SystemExit("could not locate the user prompt node")


def resolve_path(value: str | None) -> str | None:
    if not value:
        return value
    p = Path(value)
    if p.is_absolute() or p.exists():
        return str(p)
    cand = layout.root() / p
    return str(cand) if cand.exists() else value


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", default=None, help="project repo root (default: cwd/FILMY_ROOT)")
    ap.add_argument("--workflow", default=str(DEFAULT_WORKFLOW))
    ap.add_argument("--prompt", default=None)
    ap.add_argument("--prompt-file", default=None)
    ap.add_argument("--image", default=None, help="reference image for image-edit workflows")
    ap.add_argument("--image2", default=None,
                    help="second reference; wired as <Picture 2> on the H3 conditioning node")
    ap.add_argument("--image3", default=None,
                    help="third reference; wired as <Picture 3> on the H3 conditioning node")
    ap.add_argument("--seed", type=int, default=20251125)
    ap.add_argument("--aspect", default=None)
    ap.add_argument("--width", type=int, default=None)
    ap.add_argument("--height", type=int, default=None)
    ap.add_argument("--megapixels", type=float, default=4.0)
    ap.add_argument("--multiple", type=int, default=32)
    ap.add_argument("--prefix", default="mv/image")
    ap.add_argument("--project", default=None, help="artifacts/<project>; defaults to FILMY_PROJECT")
    ap.add_argument("--version", type=int, default=1)
    ap.add_argument("--out", default=None,
                    help="output dir; defaults to artifacts/<project>/gen/<prefix>/v<version>")
    ap.add_argument("--timeout-min", type=float, default=30.0)
    ap.add_argument("--server", choices=("keep", "auto", "stop"), default="auto",
                    help="auto: start ComfyUI before the job and stop it afterwards "
                         "if we started it; keep: leave the server alone; "
                         "stop: always stop after the job")
    ap.add_argument("--dry", action="store_true")
    args = ap.parse_args()
    layout.set_root(args.root)
    args.project = args.project or layout.default_project()
    args.workflow = resolve_path(args.workflow)
    args.prompt_file = resolve_path(args.prompt_file)
    args.image = resolve_path(args.image)
    args.image2 = resolve_path(args.image2)
    args.image3 = resolve_path(args.image3)

    # One job at a time: hold the queue lock for the whole session
    # (start server -> render -> stop server), so a second caller blocks here
    # until the GPU is released instead of racing the same server.
    if args.server != "keep":
        import comfy_server as srv
        cr.acquire()
        atexit.register(cr.release)          # runs last
        started = srv.up()
        if started < 0:
            cr.release()
            return 1
        if args.server == "stop" or started == 1:
            atexit.register(srv.down)        # runs first

    if not args.out:
        args.out = str(layout.gen_dir(args.project, args.prefix.replace("/", "-"), args.version))

    if args.prompt_file:
        prompt = Path(args.prompt_file).read_text(encoding="utf-8").strip()
    elif args.prompt:
        prompt = args.prompt.strip()
    else:
        raise SystemExit("need --prompt or --prompt-file")

    wf = json.loads(Path(args.workflow).read_text(encoding="utf-8"))
    has_subgraph = bool((wf.get("definitions") or {}).get("subgraphs"))
    if has_subgraph:
        flat = cr.flatten(wf, ("SaveImage",))
        api = flat.api
        save_id = flat.save_node
    else:
        flat = None
        api = cr.build_flat_api(wf)
        save_id = next((k for k, v in api.items() if v["class_type"] == "SaveImage"), None)
        if save_id is None:
            raise SystemExit("no SaveImage node found")

    set_prompt(api, prompt, flat)
    # Short-circuit the prompt-enhancer switch: both branches get the raw prompt,
    # so the PE branch becomes unreachable and is pruned.
    for node in api.values():
        if node["class_type"] == "ComfySwitchNode":
            node["inputs"]["on_true"] = prompt
            node["inputs"]["on_false"] = prompt
            node["inputs"]["switch"] = False
    print(f"prompt {len(prompt)} chars")

    if args.image:
        name = cr.upload_image(args.image)
        for node in api.values():
            if node["class_type"] == "LoadImage":
                node["inputs"]["image"] = name
        print(f"reference image {name}")

    if args.image2:
        name2 = cr.upload_image(args.image2)
        conds = [k for k, v in api.items()
                 if v["class_type"] == "MiniMaxH3ImageConditioning"]
        if not conds:
            raise SystemExit("--image2 needs a MiniMaxH3ImageConditioning node")
        new_id = str(max(int(k) for k in api if k.isdigit()) + 101)
        api[new_id] = {"class_type": "LoadImage", "inputs": {"image": name2}}
        for k in conds:
            api[k]["inputs"]["images.image_2"] = [new_id, 0]
        print(f"reference image 2 {name2} -> <Picture 2>")

    if args.image3:
        name3 = cr.upload_image(args.image3)
        conds = [k for k, v in api.items()
                 if v["class_type"] == "MiniMaxH3ImageConditioning"]
        if not conds:
            raise SystemExit("--image3 needs a MiniMaxH3ImageConditioning node")
        new_id = str(max(int(k) for k in api if k.isdigit()) + 101)
        api[new_id] = {"class_type": "LoadImage", "inputs": {"image": name3}}
        for k in conds:
            api[k]["inputs"]["images.image_3"] = [new_id, 0]
        print(f"reference image 3 {name3} -> <Picture 3>")

    for node in api.values():
        if node["class_type"] == "ResolutionSelector":
            if args.aspect:
                node["inputs"]["aspect_ratio"] = args.aspect
            node["inputs"]["megapixels"] = args.megapixels
            node["inputs"]["multiple"] = args.multiple
            print(f"resolution {node['inputs']['aspect_ratio']} / {args.megapixels} MP")
        if node["class_type"] == "MiniMaxH3ImageConditioning" and args.width and args.height:
            node["inputs"]["width"] = args.width
            node["inputs"]["height"] = args.height
            print(f"conditioning size {args.width}x{args.height}")

    seeded = 0
    for node in api.values():
        if "seed" in node["inputs"]:
            node["inputs"]["seed"] = args.seed
            seeded += 1
    print(f"seed {args.seed} on {seeded} node(s)")

    api[save_id]["inputs"]["filename_prefix"] = args.prefix
    print(f"save {args.prefix}")

    api, problems = cr.prepare(cr.prune(api, save_id))
    if problems:
        for p in problems:
            print("  PROBLEM", p)
        return 1

    import preflight  # noqa: E402
    pf_fails, pf_notes, _ = preflight.check(api, {"width": args.width, "height": args.height})
    for note in pf_notes:
        print(f"  preflight note: {note}")
    if pf_fails:
        print("  preflight failed (not submitting):")
        for f in pf_fails:
            print(f"    - {f}")
        return 1
    print("  preflight passed")

    if args.dry:
        out = layout.shared("tmp") / "comfy_image-dry_api.json"
        out.write_text(json.dumps(api, ensure_ascii=False, indent=2), encoding="utf-8")
        try:
            shown = out.relative_to(layout.root())
        except ValueError:
            shown = out
        print("dry run ok ->", shown)
        return 0

    pid = cr.submit(api)
    print("prompt_id", pid)
    entry = cr.wait(pid, args.timeout_min)
    status = (entry.get("status") or {}).get("status_str")
    print("status", status)
    if status == "error":
        print(json.dumps(entry.get("status"), ensure_ascii=False)[:2000])
        return 1

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    saved = 0
    for v in cr.outputs_of(entry):
        query = urllib.parse.urlencode({
            "filename": v["filename"],
            "subfolder": v.get("subfolder", ""),
            "type": v.get("type", "output"),
        })
        with urllib.request.urlopen(f"{cr.HOST}/view?{query}", timeout=120) as r:
            blob = r.read()
        dest = out_dir / v["filename"]
        dest.write_bytes(blob)
        print(f"  saved {dest}  {len(blob)/1e6:.2f} MB")
        saved += 1
    layout.write_run(out_dir, tool="comfy_image", model="minimax_h3", seed=args.seed,
                     prompt=prompt, refs=[p for p in (args.image, args.image2) if p],
                     width=args.width, height=args.height, files=saved)
    return 0 if saved else 1


if __name__ == "__main__":
    raise SystemExit(main())
