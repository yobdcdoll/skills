#!/usr/bin/env python3
"""Preflight a ComfyUI API graph before it is submitted.

Catches the failures that waste whole runs:
  * a model name that is no longer in /object_info (stale workflow saves)
  * a LoRA loaded but bypassed by a switch, so the sampler uses the base UNET
  * a reference shot that forgot ref_image_size=max (identity collapses at "match")
  * a face shot longer than the model's identity window
  * a 4 MP image job on a server started without --reserve-vram

Rules live in references/preflight_rules.json (override with --rules); this script
only enforces them. A project can add "ref_image_size_must_be": "max" etc.

Usage:
    python <skill>/scripts/preflight.py --api artifacts/<project>/gen/<shot>/v<N>/api.json
    python <skill>/scripts/preflight.py --api ... --meta '{"seconds": 3.0}' --json out.json
Exit code: 0 pass, 1 fail, 2 cannot run (server down, bad file).
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import machine  # noqa: E402

HOST = machine.host()
DEFAULT_RULES = Path(__file__).resolve().parent.parent / "references" / "preflight_rules.json"

LOADER_KEYS = {
    "UNETLoader": "unet_name",
    "CLIPLoader": "clip_name",
    "VAELoader": "vae_name",
    "LoraLoaderModelOnly": "lora_name",
}


def http_json(path: str, timeout: float = 30):
    with urllib.request.urlopen(HOST + path, timeout=timeout) as r:
        return json.loads(r.read())


def load_rules(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def _refs(value):
    if isinstance(value, dict):
        for v in value.values():
            yield from _refs(v)
    elif isinstance(value, list):
        if len(value) == 2 and isinstance(value[0], str) and isinstance(value[1], int):
            yield value[0]
        else:
            for v in value:
                yield from _refs(v)


def _input_ids(node: dict) -> list[str]:
    return [rid for rid in _refs(node.get("inputs", {})) if rid.isdigit()]


def _model_inputs(node: dict) -> list[str]:
    out = []
    for key, val in node.get("inputs", {}).items():
        if key == "model" or key == "guider":
            out.extend(rid for rid in _refs(val) if rid.isdigit())
    return out


def walk_model_chain(api: dict, start: str, seen: set[str], lora_hits: set[str]) -> None:
    stack = [start]
    while stack:
        nid = stack.pop()
        if nid in seen or nid not in api:
            continue
        seen.add(nid)
        node = api[nid]
        if node["class_type"] == "LoraLoaderModelOnly":
            lora_hits.add(nid)
        if node["class_type"] == "ComfySwitchNode":
            sw = node["inputs"].get("switch")
            branch = True
            if isinstance(sw, list) and sw and str(sw[0]) in api:
                value = api[str(sw[0])]["inputs"].get("value")
                branch = bool(value) if isinstance(value, bool) else branch
            elif isinstance(sw, bool):
                branch = sw
            target = node["inputs"].get("on_true" if branch else "on_false")
            stack.extend(rid for rid in _refs(target) if rid.isdigit())
            continue
        stack.extend(_model_inputs(node))


def check_models(api: dict, info: dict) -> list[str]:
    fails = []
    for nid, node in api.items():
        cls = node["class_type"]
        key = LOADER_KEYS.get(cls)
        if not key:
            continue
        value = node["inputs"].get(key)
        spec = (info.get(cls) or {}).get("input", {})
        options = spec.get("required", {}).get(key, [None])[0]
        if isinstance(options, list) and value not in options:
            fails.append(f"{cls}.{key} = {value!r} is not in /object_info (valid: {len(options)} options)")
    return fails


def check_lora(api: dict, rules: dict) -> list[str]:
    if not rules.get("lora_must_reach_sampler", True):
        return []
    # The turbo LoRAs sit behind the same switch on purpose and are allowed to be
    # bypassed at 20 steps; only a character LoRA that is loaded but unreachable
    # means the run silently used the base model.
    lora_ids = {
        k for k, v in api.items()
        if v["class_type"] == "LoraLoaderModelOnly"
        and "turbo" not in str(v["inputs"].get("lora_name", "")).lower()
    }
    if not lora_ids:
        return []
    roots = []
    for nid, node in api.items():
        if node["class_type"] == "KSampler":
            roots.extend(rid for rid in _refs(node["inputs"].get("model")) if rid.isdigit())
        elif node["class_type"] == "SamplerCustomAdvanced":
            roots.extend(rid for rid in _refs(node["inputs"].get("guider")) if rid.isdigit())
    seen: set[str] = set()
    hits: set[str] = set()
    for root in roots:
        walk_model_chain(api, root, seen, hits)
    missing = lora_ids - hits
    if missing:
        return [
            "LoraLoaderModelOnly "
            + ", ".join(sorted(missing))
            + " is not on the sampler's model path (a switch is bypassing it); "
            "the run would silently use the base UNET"
        ]
    return []


def check_ref_size(api: dict, rules: dict) -> list[str]:
    want = rules.get("ref_image_size_must_be")
    if not want:
        return []
    fails = []
    for nid, node in api.items():
        if node["class_type"] == "MiniMaxH3ReferenceToVideo":
            got = node["inputs"].get("ref_image_size")
            if got != want:
                fails.append(f"MiniMaxH3ReferenceToVideo {nid}: ref_image_size={got!r}, rules require {want!r}")
    return fails


def graph_size(api: dict) -> tuple[int, int, str] | None:
    """Generation width/height from the conditioning node or the resolution selector."""
    for cls in ("MiniMaxH3ReferenceToVideo", "MiniMaxH3ImageToVideo", "MiniMaxH3ImageConditioning"):
        for nid, node in api.items():
            if node["class_type"] != cls:
                continue
            w, h = node["inputs"].get("width"), node["inputs"].get("height")
            if isinstance(w, int) and isinstance(h, int):
                return w, h, cls
    for nid, node in api.items():
        if node["class_type"] == "ResolutionSelector":
            mp = node["inputs"].get("megapixels")
            if not isinstance(mp, (int, float)):
                continue
            try:
                a, b = str(node["inputs"].get("aspect_ratio", "9:16")).split(":")[:2]
                ratio = float(a) / float(b)
            except ValueError:
                ratio = 9 / 16
            h = int(round(((mp * 1_000_000) / ratio) ** 0.5 / 32) * 32)
            w = int(round(h * ratio / 32) * 32)
            return w, h, "ResolutionSelector"
    return None


def check_face(api: dict, rules: dict, meta: dict) -> tuple[list[str], list[str]]:
    fails, notes = [], []
    images = [v["inputs"].get("image", "") for v in api.values() if v["class_type"] == "LoadImage"]
    keywords = rules.get("face_ref_keywords", [])
    face_refs = [name for name in images if any(k in name for k in keywords)]
    is_face = bool(face_refs) or int(meta.get("faces") or 0) >= 1
    if not is_face:
        return fails, notes
    if face_refs and len(images) < rules.get("face_min_refs", 2):
        fails.append(f"face shot with {len(images)} reference image(s); rules require at least {rules.get('face_min_refs', 2)}")
    seconds = meta.get("seconds")
    if seconds is None:
        notes.append("face shot: seconds not supplied to preflight, duration rule not checked")
    elif float(seconds) > rules.get("face_max_seconds", 3.0):
        fails.append(f"face shot {float(seconds):.1f}s exceeds the {rules.get('face_max_seconds', 3.0):.1f}s identity window")
    size = graph_size(api)
    need = rules.get("face_preferred_short_side", 0)
    if size and need:
        w, h, src = size
        if min(w, h) < need:
            notes.append(
                f"face shot short side {min(w, h)} is below the preferred {need} ({src} {w}x{h}); "
                "608x1056 drifted 35-41 px over 3 s, so check the torso in postflight")
    return fails, notes


def graph_pixels(api: dict) -> tuple[int | None, str]:
    # The conditioning node decides the actual output size; a ResolutionSelector
    # can sit in the graph unused, so it is only the last resort.
    for cls, label in (("MiniMaxH3ImageConditioning", "conditioning"), ("EmptyLatentImage", "latent")):
        for nid, node in api.items():
            if node["class_type"] != cls:
                continue
            w, h = node["inputs"].get("width"), node["inputs"].get("height")
            if isinstance(w, int) and isinstance(h, int):
                return w * h, f"{label} {w}x{h}"
    for nid, node in api.items():
        if node["class_type"] == "ResolutionSelector":
            mp = node["inputs"].get("megapixels")
            if isinstance(mp, (int, float)):
                return int(mp * 1_000_000), f"ResolutionSelector {mp} MP"
    return None, "unknown"


def check_reserve(api: dict, info: dict, rules: dict) -> tuple[list[str], list[str]]:
    fails, notes = [], []
    pixels, label = graph_pixels(api)
    floor = rules.get("image_4mp_floor_pixels", 3_500_000)
    need = rules.get("image_4mp_min_reserve_vram", 6.0)
    if not pixels or pixels < floor:
        return fails, notes
    argv = (info.get("system") or {}).get("argv") or []
    reserve = None
    for i, arg in enumerate(argv):
        if arg == "--reserve-vram" and i + 1 < len(argv):
            try:
                reserve = float(argv[i + 1])
            except ValueError:
                pass
        elif arg.startswith("--reserve-vram="):
            try:
                reserve = float(arg.split("=", 1)[1])
            except ValueError:
                pass
    if reserve is None:
        fails.append(f"{label} is >= the 4 MP floor, but the server was started without --reserve-vram (need {need})")
    elif reserve < need:
        fails.append(f"{label} is >= the 4 MP floor, but --reserve-vram={reserve} < {need}")
    return fails, notes


def check(api: dict, meta: dict | None = None, rules_path: str | None = None):
    """Run every rule against an API graph. Returns (fails, notes, checks)."""
    rules = load_rules(Path(rules_path or DEFAULT_RULES))
    meta = meta or {}
    info = http_json("/object_info")
    stats = http_json("/system_stats")
    checks = [
        ("models resolve in /object_info", check_models(api, info)),
        ("LoRA reaches the sampler", check_lora(api, rules)),
        ("reference size policy", check_ref_size(api, rules)),
    ]
    face_fails, face_notes = check_face(api, rules, meta)
    checks.append(("face-shot budget", face_fails))
    reserve_fails, reserve_notes = check_reserve(api, stats, rules)
    checks.append(("4 MP reserve-vram", reserve_fails))
    fails = [f for _, fs in checks for f in fs]
    return fails, face_notes + reserve_notes, checks


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--api", required=True, help="API-format graph json")
    ap.add_argument("--meta", default="{}", help="JSON with seconds/width/height if known")
    ap.add_argument("--seconds", type=float, default=None)
    ap.add_argument("--width", type=int, default=None)
    ap.add_argument("--height", type=int, default=None)
    ap.add_argument("--rules", default=str(DEFAULT_RULES))
    ap.add_argument("--json", default=None, help="write the report here")
    args = ap.parse_args()

    api_path = Path(args.api)
    if not api_path.exists():
        print(f"preflight: no such file: {api_path}")
        return 2
    api = json.loads(api_path.read_text(encoding="utf-8"))
    meta = json.loads(args.meta) if args.meta else {}
    if args.seconds is not None:
        meta["seconds"] = args.seconds
    if args.width is not None:
        meta["width"] = args.width
    if args.height is not None:
        meta["height"] = args.height

    try:
        fails, notes, checks = check(api, meta, args.rules)
    except Exception as exc:
        print(f"preflight: ComfyUI is not reachable ({exc}); start it before checking")
        return 2

    for name, fs in checks:
        if fs:
            print(f"FAIL  {name}")
            for f in fs:
                print(f"      - {f}")
        else:
            print(f"PASS  {name}")
    for note in notes:
        print(f"NOTE  {note}")

    report = {
        "api": str(api_path),
        "verdict": "fail" if fails else "pass",
        "checks": [{"name": n, "failures": f} for n, f in checks],
        "notes": notes,
    }
    if args.json:
        Path(args.json).write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print("preflight:", "FAIL" if fails else "PASS")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())


