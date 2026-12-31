"""Local ComfyUI batch driver: flatten a saved UI workflow, fill per-shot params, queue, wait, collect.

Why this exists: the saved H3 workflow is UI format (a subgraph node wrapping ~21 nodes).
/prompt only accepts API format, and the API format is not stored on disk. This script
flattens the subgraph, maps promoted inputs to real node inputs, prunes dead branches,
overrides per-shot values, validates against /object_info, then submits and waits.

Usage (from the project repo root, ComfyUI started by --server auto):
    python <skill>/scripts/comfy_run.py check                     # server + workflow sanity
    python <skill>/scripts/comfy_run.py list --shotlist <path>    # show shotlist
    python <skill>/scripts/comfy_run.py plan --shot ep01-s01      # resolve and print, no submit
    python <skill>/scripts/comfy_run.py run  --shot ep01-s01      # submit one shot, wait, collect
    python <skill>/scripts/comfy_run.py run  --all                # run every pending shot in order

Outputs: ComfyUI writes under its own output dir; the driver copies them to
artifacts/<project>/gen/<ep>-<shot>/v<n>/ and appends artifacts/<project>/runs.jsonl.
The project comes from --project, the shotlist's "project" field, or the shotlist
path (docs/content/<project>/... or artifacts/<project>/...).
"""
from __future__ import annotations

import argparse
import atexit
import json
import os
import shutil
import sys
import time
import urllib.error
import urllib.request
import uuid
from datetime import datetime
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import artifacts as layout  # noqa: E402
import machine  # noqa: E402

HOST = machine.host()

NOTE_TYPES = {"MarkdownNote", "Note"}

# One job at a time. H3's queue cannot be cancelled once a hung job starts, so
# a second submission turns into a dead queue and a manual process kill.
# Every runner here goes through submit()/wait(), which hold this file lock.
LOCK_STALE_MIN = float(os.environ.get("COMFY_LOCK_STALE_MIN", "60"))
_lock_fd = None
_lock_depth = 0


def lock_path() -> str:
    return os.path.join(str(layout.shared("tmp")), ".comfy-serial.lock")


def _pid_alive(pid: int) -> bool:
    """Best-effort liveness check for a lock owner (no psutil dependency)."""
    if os.name == "nt":
        import ctypes
        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        h = ctypes.windll.kernel32.OpenProcess(
            PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
        if not h:
            return False
        ctypes.windll.kernel32.CloseHandle(h)
        return True
    try:
        os.kill(int(pid), 0)
        return True
    except OSError:
        return False


def _acquire_lock() -> None:
    """Block until this process owns the ComfyUI submission lock (re-entrant).

    Re-entrant because a caller may hold the lock for a whole server session
    (start -> job -> stop); submit() then re-acquires it without deadlocking.
    """
    global _lock_fd, _lock_depth
    if _lock_fd is not None:
        _lock_depth += 1
        return
    path = lock_path()
    while True:
        try:
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, f"{os.getpid()} {time.time():.0f}\n".encode())
            _lock_fd = fd
            _lock_depth = 1
            return
        except FileExistsError:
            try:
                age_min = (time.time() - os.path.getmtime(path)) / 60
            except OSError:
                age_min = 0
            owner = None
            try:
                with open(path, encoding="utf-8") as fh:
                    owner = int(fh.read().split()[0])
            except (OSError, ValueError, IndexError):
                owner = None
            if owner and not _pid_alive(owner):
                print(f"  taking over dead lock (pid {owner}, {age_min:.1f} min old)",
                      flush=True)
                try:
                    os.remove(path)
                except OSError:
                    pass
                continue
            if age_min > LOCK_STALE_MIN:
                print(f"  stale lock ({age_min:.0f} min), taking over", flush=True)
                try:
                    os.remove(path)
                except OSError:
                    pass
                continue
            print(f"  waiting for the previous ComfyUI job (lock {age_min:.1f} min old)", flush=True)
            time.sleep(5)


def _release_lock() -> None:
    global _lock_fd, _lock_depth
    if _lock_fd is None:
        return
    _lock_depth -= 1
    if _lock_depth > 0:
        return
    _lock_depth = 0

    try:
        os.close(_lock_fd)
    except OSError:
        pass
    _lock_fd = None
    try:
        os.remove(lock_path())
    except OSError:
        pass


def acquire() -> None:
    """Hold the ComfyUI lock for a whole session (re-entrant)."""
    _acquire_lock()


def release() -> None:
    _release_lock()


def _refuse_if_queue_busy() -> None:
    """The lock should make this impossible; refuse rather than stack a second job."""
    q = http_json("/queue", timeout=15)
    running = len(q.get("queue_running", []))
    pending = len(q.get("queue_pending", []))
    if running or pending:
        raise SystemExit(
            f"ComfyUI queue is not empty (running={running}, pending={pending}); "
            "not submitting another job. Wait for the current one to finish."
        )


def output_root() -> str:
    """Where the running server writes its files.

    Order: explicit env override, the launcher's pidfile (agent-launched
    servers keep everything inside the project workspace), the machine profile.
    """
    env = os.environ.get("COMFY_OUTPUT_ROOT")
    if env:
        return env
    try:
        info = json.loads((layout.shared("tmp") / "comfy-server.json").read_text(encoding="utf-8"))
        if info.get("output_dir"):
            return info["output_dir"]
    except (OSError, ValueError):
        pass
    root = machine.output_root()
    if root:
        return root
    raise SystemExit(
        "cannot locate ComfyUI's output dir: start the server with comfy_server.py "
        "or set comfy.output_root in the machine profile / COMFY_OUTPUT_ROOT")


# Promoted input names this workflow exposes, mapped to what each actually controls.
PARAM_DOC = {
    "prompt": "text prompt for the shot",
    "width": "pixels; must be a multiple of 32",
    "height": "pixels; model hard limit is short side 768",
    "value_1": "duration in seconds (frames snap to 17k+5 at 24fps)",
    "noise_seed": "seed",
    "value": "turbo_mode switch (false = base model, 20 steps)",
    "value_2": "turbo steps (only used when turbo_mode is true)",
    "unet_name": "diffusion model file",
    "clip_name": "text encoder file",
    "vae_name": "video VAE file",
    "vae_name_1": "audio VAE file",
    "lora_name": "turbo LoRA file",
    "strength_model_1": "turbo LoRA strength",
}


def http_json(path: str, payload: dict | None = None, timeout: int = 30):
    url = HOST + path
    data = None
    headers = {}
    if payload is not None:
        data = json.dumps(payload).encode()
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            body = r.read()
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "replace")
        raise SystemExit(f"{path} -> HTTP {e.code}\n{detail[:4000]}")
    return json.loads(body.decode()) if body else None


# ---------------------------------------------------------------- flatten

class Flattened:
    """API prompt plus the provenance needed for overrides."""

    def __init__(self, api: dict, by_param: dict, save_node: str, notes: list[str]):
        self.api = api
        self.by_param = by_param      # promoted name -> [(node_id, input_key)]
        self.save_node = save_node
        self.notes = notes


def norm_links(links) -> dict:
    """Links are objects in subgraphs but 6-tuples in some top-level saves."""
    out = {}
    for l in links or []:
        if isinstance(l, dict):
            out[int(l["id"])] = l
        else:
            lid, origin_id, origin_slot, target_id, target_slot, ltype = l[:6]
            out[int(lid)] = {"id": lid, "origin_id": origin_id, "origin_slot": origin_slot,
                             "target_id": target_id, "target_slot": target_slot, "type": ltype}
    return out


def put(inputs: dict, name: str, value) -> None:
    """Dynamic (autogrow) inputs keep their dotted ids; that is what the validator expects."""
    inputs[name] = value


def build_flat_api(wf: dict) -> dict:
    """Turn a flat UI workflow (nodes + widgets_values_named) into an API prompt."""
    links = norm_links(wf.get("links"))
    api: dict[str, dict] = {}
    for n in wf.get("nodes", []):
        if n.get("type") in NOTE_TYPES:
            continue
        node = {"class_type": n["type"], "inputs": {}}
        for k, v in (n.get("widgets_values_named") or {}).items():
            node["inputs"][k] = v
        for inp in n.get("inputs", []):
            lid = inp.get("link")
            if lid is None:
                continue
            link = links.get(lid)
            if link is None:
                continue
            node["inputs"][inp["name"]] = [str(link["origin_id"]), link["origin_slot"]]
        api[str(n["id"])] = node
    return api


def flatten(wf: dict, save_types: tuple[str, ...] = ("SaveVideo",)) -> Flattened:
    notes: list[str] = []
    defs = (wf.get("definitions") or {}).get("subgraphs") or []
    if not defs:
        raise SystemExit("workflow has no subgraph; pass an API-format file instead")
    sg = defs[0]
    inner_links = norm_links(sg["links"])
    in_id = (sg.get("inputNode") or {}).get("id", -10)
    out_id = (sg.get("outputNode") or {}).get("id", -20)

    # promoted input name -> the inner link ids it feeds
    promoted_by_link: dict[int, str] = {}
    for i in sg.get("inputs", []):
        for lid in i.get("linkIds") or []:
            promoted_by_link[lid] = i["name"]

    wrapper = next((n for n in wf["nodes"] if n.get("type") == sg["id"]), None)
    if wrapper is None:
        raise SystemExit("subgraph wrapper node not found in workflow")

    outer_vals = dict(wrapper.get("widgets_values_named") or {})
    outer_links = {i["name"]: i["link"] for i in wrapper.get("inputs", []) if i.get("link") is not None}
    outer_links_by_id = norm_links(wf.get("links"))

    def outer_value(name: str):
        """Literal or [node, slot] for a promoted input, from the wrapper."""
        lid = outer_links.get(name)
        if lid is not None:
            l = outer_links_by_id.get(lid)
            if l and l["origin_id"] != wrapper["id"]:
                return [str(l["origin_id"]), l["origin_slot"]]
            notes.append(f"promoted {name}: outer link {lid} unresolved, falling back to widget value")
        return outer_vals.get(name)

    api: dict[str, dict] = {}
    by_param: dict[str, list] = {}

    for n in sg["nodes"]:
        if n["id"] < 0:
            continue
        mode = n.get("mode", 0)
        if mode in (2, 4):
            notes.append(f"skip inner {n['id']} {n['type']} mode={mode}")
            continue
        node = {"class_type": n["type"], "inputs": {}}
        for k, v in (n.get("widgets_values_named") or {}).items():
            put(node["inputs"], k, v)
        for inp in n.get("inputs", []):
            lid = inp.get("link")
            if lid is None:
                continue
            l = inner_links.get(lid)
            if l is None:
                notes.append(f"node {n['id']} input {inp['name']}: dangling link {lid}")
                continue
            if l["origin_id"] == in_id:
                name = promoted_by_link.get(lid)
                if name is None:
                    notes.append(f"node {n['id']} input {inp['name']}: link {lid} not in promoted map")
                    continue
                put(node["inputs"], inp["name"], outer_value(name))
                by_param.setdefault(name, []).append((str(n["id"]), inp["name"]))
            else:
                put(node["inputs"], inp["name"], [str(l["origin_id"]), l["origin_slot"]])
        api[str(n["id"])] = node

    # subgraph output(s) -> real inner source
    out_sources = []
    for o in sg.get("outputs", []):
        for lid in o.get("linkIds") or []:
            l = inner_links.get(lid)
            if l and l["origin_id"] >= 0:
                out_sources.append([str(l["origin_id"]), l["origin_slot"]])

    for n in wf["nodes"]:
        if n["id"] == wrapper["id"]:
            continue
        if not n.get("widgets_values_named") and not n.get("inputs"):
            notes.append(f"skip outer {n['id']} {n['type']} (no inputs/widgets)")
            continue
        node = {"class_type": n["type"], "inputs": {}}
        for k, v in (n.get("widgets_values_named") or {}).items():
            put(node["inputs"], k, v)
        for inp in n.get("inputs", []):
            lid = inp.get("link")
            if lid is None:
                continue
            l = outer_links_by_id.get(lid)
            if l is None:
                continue
            if l["origin_id"] == wrapper["id"]:
                src = out_sources[l["origin_slot"]] if l["origin_slot"] < len(out_sources) else None
                if src is None:
                    notes.append(f"outer {n['id']} {inp['name']}: no subgraph output for slot {l['origin_slot']}")
                    continue
                put(node["inputs"], inp["name"], src)
            else:
                put(node["inputs"], inp["name"], [str(l["origin_id"]), l["origin_slot"]])
        api[str(n["id"])] = node

    save = next((k for k, v in api.items() if v["class_type"] in save_types), None)
    if save is None:
        raise SystemExit(f"no {'/'.join(save_types)} node found after flattening")
    return Flattened(api, by_param, save, notes)


def _refs(value):
    """Yield node ids referenced by an input value, including inside autogrow dicts."""
    if isinstance(value, dict):
        for v in value.values():
            yield from _refs(v)
    elif isinstance(value, list):
        if len(value) == 2 and isinstance(value[0], str) and isinstance(value[1], int):
            yield value[0]
        else:
            for v in value:
                yield from _refs(v)


def prune(api: dict, save_node: str) -> dict:
    """Keep only nodes reachable from the terminal save node."""
    keep, stack = set(), [save_node]
    while stack:
        nid = stack.pop()
        if nid in keep or nid not in api:
            continue
        keep.add(nid)
        for v in api[nid]["inputs"].values():
            stack.extend(r for r in _refs(v) if r in api)
    dropped = sorted(set(api) - keep, key=lambda s: int(s))
    if dropped:
        print(f"  pruned unreachable nodes: {', '.join(dropped)}")
    return {k: v for k, v in api.items() if k in keep}


def set_param(flat: Flattened, name: str, value) -> int:
    targets = flat.by_param.get(name, [])
    if not targets:
        print(f"  WARN no node consumes promoted input {name!r}")
        return 0
    for nid, key in targets:
        flat.api[nid]["inputs"][key] = value
    return len(targets)


def prepare(api: dict) -> tuple[dict, list[str]]:
    """Drop inputs the class does not declare (stale widget keys) and unset optionals, then validate."""
    info = http_json("/object_info", timeout=120)
    problems = []
    for nid, node in api.items():
        cls = node["class_type"]
        spec = info.get(cls)
        if spec is None:
            problems.append(f"node {nid}: unknown class {cls}")
            continue
        required = spec["input"].get("required") or {}
        optional = spec["input"].get("optional") or {}
        allowed = set(required) | set(optional)
        for key in list(node["inputs"]):
            group = key.split(".", 1)[0]
            if key not in allowed and group not in allowed:
                print(f"  drop {cls}.{key} (not declared by the class)")
                node["inputs"].pop(key)
            elif node["inputs"][key] is None:
                print(f"  omit unset optional {cls}.{key}")
                node["inputs"].pop(key)
        for key in required:
            if key not in node["inputs"] and not any(k.startswith(key + ".") for k in node["inputs"]):
                problems.append(f"node {nid} {cls}: missing required input {key!r}")
    return api, problems


# ---------------------------------------------------------------- run

def submit(api: dict) -> str:
    _acquire_lock()
    try:
        _refuse_if_queue_busy()
        client_id = str(uuid.uuid4())
        res = http_json("/prompt", {"prompt": api, "client_id": client_id})
        if res.get("node_errors"):
            raise SystemExit(f"submit rejected: {json.dumps(res['node_errors'], ensure_ascii=False)[:2000]}")
        return res["prompt_id"]
    except BaseException:
        _release_lock()
        raise


def wait(prompt_id: str, timeout_min: float) -> dict:
    t0 = time.time()
    last = ""
    try:
        while time.time() - t0 < timeout_min * 60:
            try:
                hist = http_json(f"/history/{prompt_id}", timeout=30)
            except Exception as e:  # server hiccup, keep waiting
                print(f"  poll error {type(e).__name__}; waiting", flush=True)
                time.sleep(10)
                continue
            if prompt_id in hist:
                return hist[prompt_id]
            try:
                q = http_json("/queue", timeout=15)
                running = len(q.get("queue_running", []))
                pending = len(q.get("queue_pending", []))
                line = f"  {time.time()-t0:6.0f}s running={running} pending={pending}"
            except Exception:
                line = f"  {time.time()-t0:6.0f}s"
            if line != last:
                print(line, flush=True)
                last = line
            time.sleep(10)
        raise SystemExit(f"timeout after {timeout_min:.0f} min for prompt {prompt_id}")
    finally:
        _release_lock()


def outputs_of(entry: dict) -> list[dict]:
    out = []
    for node_out in (entry.get("outputs") or {}).values():
        for key, vals in node_out.items():
            if not isinstance(vals, list):
                continue
            for v in vals:
                if isinstance(v, dict) and v.get("filename"):
                    out.append(v)
    return out


def collect(entry: dict, dest_dir: str) -> list[str]:
    os.makedirs(dest_dir, exist_ok=True)
    saved = []
    root = output_root()
    for v in outputs_of(entry):
        src = os.path.join(root, v.get("subfolder") or "", v["filename"])
        if not os.path.exists(src):
            print(f"  WARN output missing on disk: {src}")
            continue
        dst = os.path.join(dest_dir, v["filename"])
        shutil.copy2(src, dst)
        saved.append(dst)
        try:
            shown = os.path.relpath(dst, layout.root())
        except Exception:
            shown = dst
        print(f"  saved {shown}  {os.path.getsize(dst)/1e6:.2f} MB")
    return saved


def upload_image(path: str) -> str:
    """POST /upload/image (multipart) and return the server-side image name."""
    boundary = "----comfyrun" + uuid.uuid4().hex
    name = os.path.basename(path)
    with open(path, "rb") as f:
        blob = f.read()
    body = b"".join([
        f"--{boundary}\r\n".encode(),
        f'Content-Disposition: form-data; name="image"; filename="{name}"\r\n'.encode(),
        b"Content-Type: image/png\r\n\r\n", blob, b"\r\n",
        f"--{boundary}\r\n".encode(),
        b'Content-Disposition: form-data; name="overwrite"\r\n\r\ntrue\r\n',
        f"--{boundary}--\r\n".encode(),
    ])
    req = urllib.request.Request(HOST + "/upload/image", data=body,
                                 headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
    with urllib.request.urlopen(req, timeout=120) as r:
        res = json.loads(r.read().decode())
    sub = res.get("subfolder") or ""
    return f"{sub}/{res['name']}" if sub else res["name"]


def attach_frames(flat: Flattened, shot: dict, dry: bool = False) -> int:
    """Wire shot['first_frame'] / shot['last_frame'] as LoadImage nodes feeding the video node."""
    added = 0
    for key, slot in (("first_frame", 0), ("last_frame", 0)):
        src = shot.get(key)
        if not src:
            continue
        if not os.path.exists(src):
            raise SystemExit(f"{key} not found: {src}")
        targets = flat.by_param.get(key, [])
        if not targets:
            raise SystemExit(f"workflow has no promoted {key} input")
        name_placeholder = os.path.basename(src)
        nid = str(9000 + added + 1)
        uploaded = name_placeholder if dry else upload_image(src)
        flat.api[nid] = {"class_type": "LoadImage", "inputs": {"image": uploaded}}
        for tnode, tkey in targets:
            flat.api[tnode]["inputs"][tkey] = [nid, slot]
        print(f"  {key}: {os.path.basename(src)} -> LoadImage {nid} ({uploaded})")
        added += 1
    return added


def run_shot(shot: dict, defaults: dict, wf: dict, dry: bool, project: str) -> dict:
    ep, sid = shot["ep"], shot["shot"]
    version = shot.get("version", 1)
    dest_dir = str(layout.gen_dir(project, f"{ep}-{sid}", version))
    params = {**{k: v for k, v in defaults.items() if k in PARAM_DOC}, **shot}
    flat = flatten(json.loads(json.dumps(wf)))
    flat.api[flat.save_node]["inputs"]["filename_prefix"] = f"h3/{project}_{ep}_{sid}_v{version}"
    seconds = float(params.pop("seconds", params.pop("duration", 2.0)))
    seed = int(params.get("seed") or 0) or int(datetime.now().timestamp() * 1000) % (2**31)
    applied = {}
    for name in PARAM_DOC:
        if name in ("value_1",):
            continue
        if name in params and params[name] is not None:
            applied[name] = set_param(flat, name, params[name])
    applied["value_1"] = set_param(flat, "value_1", seconds)
    if shot.get("first_frame") or shot.get("last_frame"):
        attach_frames(flat, shot, dry)
    applied["noise_seed"] = set_param(flat, "noise_seed", seed)
    api = prune(flat.api, flat.save_node)

    for n in flat.notes:
        print(f"  note: {n}")
    print(f"  {ep}/{sid} v{version}: {len(api)} nodes, {params.get('width')}x{params.get('height')}, "
          f"{seconds}s, seed={seed}")
    api, problems = prepare(api)
    if problems:
        for p in problems:
            print(f"  INVALID {p}")
        raise SystemExit("aborting: graph failed validation")
    print("  graph validated against /object_info")

    import preflight  # noqa: E402
    pf_fails, pf_notes, _ = preflight.check(
        api, {"seconds": seconds, "width": params.get("width"), "height": params.get("height")})
    for note in pf_notes:
        print(f"  preflight note: {note}")
    if pf_fails:
        raise SystemExit("preflight failed (not submitting):\n  " + "\n  ".join(pf_fails))
    print("  preflight passed")

    api_path = os.path.join(dest_dir, "api.json")
    os.makedirs(dest_dir, exist_ok=True)
    with open(api_path, "w", encoding="utf-8") as f:
        json.dump(api, f, ensure_ascii=False, indent=1)
    layout.write_run(dest_dir, tool="comfy_run", workflow=shot.get("workflow"),
                     ep=ep, shot=sid, version=version, seed=seed,
                     width=params.get("width"), height=params.get("height"),
                     seconds=seconds, prompt=shot.get("prompt"),
                     refs=[shot[k] for k in ("first_frame", "last_frame") if shot.get(k)])

    if dry:
        try:
            shown = os.path.relpath(api_path, layout.root())
        except Exception:
            shown = api_path
        print(f"  dry run, api saved to {shown}")
        return {"status": "dry"}

    t0 = time.time()
    prompt_id = submit(api)
    print(f"  queued {prompt_id}")
    entry = wait(prompt_id, float(params.get("timeout_min", 45)))
    status = (entry.get("status") or {}).get("status_str", "unknown")
    elapsed = time.time() - t0
    saved = collect(entry, dest_dir) if status == "success" else []
    record = {
        "ts": datetime.now().isoformat(timespec="seconds"),
        "ep": ep, "shot": sid, "version": version,
        "prompt_id": prompt_id, "status": status,
        "seed": seed, "width": params.get("width"), "height": params.get("height"),
        "seconds": seconds, "wall_s": round(elapsed, 1), "files": saved,
    }
    with open(layout.runs_log(project), "a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")
    print(f"  {status} in {elapsed:.0f}s")
    return record


def load_shotlist(path: str) -> dict:
    if not os.path.exists(path):
        raise SystemExit(f"no shotlist at {path}")
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def resolve_in_root(path: str) -> str:
    """Resolve a path against the project root, falling back to the H3 skill workflows."""
    if os.path.isabs(path) or os.path.exists(path):
        return path
    cand = layout.root() / path
    if cand.exists():
        return str(cand)
    base = os.path.basename(path)
    for skill in ("gen-h3-video", "gen-h3-image"):
        scripts = machine.sibling_scripts(skill)
        if scripts:
            wf = scripts.parent / "assets" / "workflows" / base
            if wf.is_file():
                return str(wf)
    return path


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["check", "list", "plan", "run"])
    ap.add_argument("--root", default=None, help="project repo root (default: cwd/FILMY_ROOT)")
    ap.add_argument("--shotlist", default=None, help="default: <project root>/shotlists/shotlist.json")
    ap.add_argument("--project", help="artifacts/<project>; inferred from the shotlist path if omitted")
    ap.add_argument("--shot", help="shot id, e.g. ep01-s01")
    ap.add_argument("--all", action="store_true", help="run every shot in the list")
    ap.add_argument("--dry", action="store_true", help="resolve and validate, do not submit")
    ap.add_argument("--server", choices=("keep", "auto", "stop"), default="auto",
                    help="auto: start ComfyUI before the batch and stop it afterwards "
                         "if we started it; keep: leave the server alone; "
                         "stop: always stop after the batch")
    args = ap.parse_args(argv)
    layout.set_root(args.root)
    shotlist = args.shotlist or str(layout.root() / "shotlists" / "shotlist.json")

    # One job at a time: hold the queue lock for the whole session so a second
    # caller waits for the GPU to be released instead of sharing the server.
    if args.cmd == "run" and not args.dry and args.server != "keep":
        import comfy_server as srv
        acquire()
        atexit.register(release)             # runs last
        started = srv.up()
        if started < 0:
            release()
            return 1
        if args.server == "stop" or started == 1:
            atexit.register(srv.down)        # runs first

    sl = load_shotlist(shotlist)
    try:
        project = args.project or sl.get("project") or layout.project_of(shotlist)
    except ValueError as exc:
        raise SystemExit(f"{exc}\n  hint: pass --project <docs/content slug> or add \"project\" to the shotlist")
    defaults = sl.get("defaults", {})
    wf_path = resolve_in_root(sl.get("workflow", ""))
    if not os.path.exists(wf_path):
        raise SystemExit(f"workflow not found: {wf_path}")
    with open(wf_path, encoding="utf-8") as f:
        wf = json.load(f)

    if args.cmd == "check":
        st = http_json("/system_stats")
        dev = (st.get("devices") or [{}])[0]
        print(f"server: ComfyUI {st['system']['comfyui_version']} / torch {st['system']['pytorch_version']}")
        print(f"gpu: {dev.get('name')}  vram_free {dev.get('vram_free', 0)/2**30:.1f} GiB")
        flat = flatten(wf)
        print(f"workflow: {len(flat.api)} nodes before prune, save node {flat.save_node}")
        print(f"promoted inputs: {', '.join(sorted(flat.by_param))}")
        for n in flat.notes:
            print(f"note: {n}")
        api = prune(flat.api, flat.save_node)
        api, problems = prepare(api)
        print(f"validation: {'OK' if not problems else problems}")
        return 0 if not problems else 1

    if args.cmd == "list":
        for s in sl["shots"]:
            w = s.get("width") or defaults.get("width")
            h = s.get("height") or defaults.get("height")
            sec = s.get("seconds", defaults.get("seconds"))
            frame = "i2v" if s.get("first_frame") else "t2v"
            print(f"{s['ep']}/{s['shot']} v{s.get('version', 1)}  {w}x{h}  {sec}s  {frame}  {s.get('note', '')}")
        return 0

    shots = sl["shots"]
    if args.shot:
        shots = [s for s in shots if f"{s['ep']}-{s['shot']}" == args.shot or s["shot"] == args.shot]
        if not shots:
            raise SystemExit(f"no shot matching {args.shot}")
    elif not args.all:
        raise SystemExit("pass --shot <id> or --all")

    results = []
    for s in shots:
        print(f"\n=== {s['ep']}/{s['shot']} ===")
        try:
            results.append(run_shot(s, defaults, wf, args.dry or args.cmd == "plan", project))
        except SystemExit as e:
            print(f"  FAILED: {e}")
            results.append({"status": "failed", "error": str(e)})
    bad = [r for r in results if r.get("status") in ("failed", "error")]
    print(f"\n{len(results)-len(bad)}/{len(results)} ok")
    return 0 if not bad else 1


if __name__ == "__main__":
    sys.exit(main())
