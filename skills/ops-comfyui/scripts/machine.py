#!/usr/bin/env python3
"""Machine profile and shared path helpers for local H3 / ComfyUI skills.

Machine-specific facts (ComfyUI install paths, launch args, GPU sampler,
python/ffmpeg) live in ONE profile file outside git:

    $H3_MACHINE  or  ~/.config/h3/machine.json

Copy `skills/ops-comfyui/references/machine.example.json` there once per machine.

Project root (the working repo that holds artifacts/, docs/content/, shotlists/):

    --root  >  $FILMY_ROOT  >  $PROJECT_ROOT  >  current directory, when it
    looks like a project (has artifacts/ or docs/content/ or shotlists/)

CLI:
    python scripts/machine.py doctor    # check profile, binaries, server, assets
    python scripts/machine.py paths     # print every resolved path/value
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import shutil
import subprocess
import sys
import urllib.request
from pathlib import Path

ROOT_ENV_NAMES = ("FILMY_ROOT", "PROJECT_ROOT")
_log_cache: tuple[str, dict] | None = None


# ------------------------------------------------------------------ profile

def profile_path() -> Path:
    env = os.environ.get("H3_MACHINE") or os.environ.get("COMFY_MACHINE")
    if env:
        return Path(env).expanduser()
    return Path.home() / ".config" / "h3" / "machine.json"


def load_profile() -> dict:
    """Read the machine profile (cached by path + mtime). Missing file -> {}."""
    global _log_cache
    path = profile_path()
    try:
        key = f"{path}:{path.stat().st_mtime_ns}"
    except OSError:
        return {}
    if _log_cache and _log_cache[0] == key:
        return _log_cache[1]
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except ValueError:
        data = {}
    _log_cache = (key, data)
    return data


def _profile_get(data: dict, dotted: str, default=None):
    cur = data
    for part in dotted.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return default
        cur = cur[part]
    return cur


def value(dotted: str, env: str | None = None, default=None):
    """Environment override first, then profile, then default."""
    if env:
        v = os.environ.get(env)
        if v not in (None, ""):
            return v
    v = _profile_get(load_profile(), dotted)
    if v is None or v == "":
        return default
    return v


# ------------------------------------------------------------------ machine values

def host() -> str:
    return str(value("comfy.host", "COMFY_HOST", "http://127.0.0.1:8188"))


def exe() -> str:
    return str(value("comfy.exe", "COMFY_EXE", ""))


def cwd() -> str:
    return str(value("comfy.cwd", "COMFY_CWD", ""))


def args() -> str:
    return str(value("comfy.args", "COMFY_ARGS", ""))


def log_glob() -> str:
    raw = value("comfy.log_glob", "COMFY_LOG_GLOB", "")
    if raw:
        return str(raw)
    wd = cwd()
    return str(Path(wd) / "logs" / "*.log") if wd else ""


def output_root() -> str | None:
    v = value("comfy.output_root", "COMFY_OUTPUT_ROOT", None)
    return str(v) if v else None


def reserve_vram() -> str:
    return str(value("comfy.reserve_vram", "COMFY_RESERVE_VRAM", "6"))


def ready_timeout() -> float:
    return float(value("comfy.ready_timeout_s", "COMFY_READY_TIMEOUT", 420))


def extra_env() -> dict[str, str]:
    env = _profile_get(load_profile(), "comfy.env", {})
    return {str(k): str(v) for k, v in (env or {}).items()}


def gpu_vendor() -> str:
    return str(value("gpu.vendor", None, "auto")).lower()


def python_exe() -> str:
    return str(value("python", "H3_PYTHON", sys.executable))


def ffmpeg() -> str:
    return str(value("ffmpeg", "FFMPEG", "ffmpeg"))


def ffprobe() -> str:
    return str(value("ffprobe", "FFPROBE", "ffprobe"))


# ------------------------------------------------------------------ paths

def ops_dir() -> Path:
    """This skill's scripts directory."""
    return Path(__file__).resolve().parent


def skills_dir() -> Path:
    """The skills/ directory containing ops-comfyui and its siblings."""
    return ops_dir().parent.parent


def skill_dir(name: str) -> Path:
    return skills_dir() / name


def sibling_scripts(skill: str, extra_parents: int = 0) -> Path | None:
    """Scripts dir of a sibling skill.

    Skill scripts run from `<skills>/<skill>/scripts/`. Pass
    `extra_parents=2` when called as `Path(__file__).resolve().parents[2]`.
    Set `OPS_COMFYUI_DIR` (or `H3_OPS_DIR`) when installs are split.
    """
    env = os.environ.get("OPS_COMFYUI_DIR") or os.environ.get("H3_OPS_DIR")
    if env:
        p = Path(env).expanduser()
        return p if p.exists() else None
    p = skills_dir() / skill / "scripts"
    return p if p.exists() else None


def project_root(explicit: str | None = None) -> Path:
    """The user's project repo root (holds artifacts/, docs/content/, ...)."""
    if explicit:
        p = Path(explicit).expanduser().resolve()
        if not p.is_dir():
            raise RuntimeError(f"project root not found: {p}")
        return p
    for name in ROOT_ENV_NAMES:
        env = os.environ.get(name)
        if env:
            return Path(env).expanduser().resolve()
    cwd_path = Path.cwd().resolve()
    if any((cwd_path / d).is_dir() for d in ("artifacts", "docs/content", "shotlists")):
        return cwd_path
    raise RuntimeError(
        "project root not found: run from the project repo "
        "(one holding artifacts/ or docs/content/), pass --root, or set FILMY_ROOT")


# ------------------------------------------------------------------ doctor

def _http(path: str, timeout: float = 5.0):
    with urllib.request.urlopen(host() + path, timeout=timeout) as r:
        body = r.read()
    return json.loads(body) if body else None


def _module_ok(mod: str) -> bool:
    """Importable in the configured python (profile `python` / H3_PYTHON), else this one."""
    py = python_exe()
    try:
        same = Path(py).resolve() == Path(sys.executable).resolve()
    except OSError:
        same = False
    if not same and (Path(py).is_file() or shutil.which(py)):
        try:
            r = subprocess.run([py, "-c", f"import {mod}"], capture_output=True, timeout=60)
            return r.returncode == 0
        except Exception:
            return False
    try:
        __import__(mod)
        return True
    except Exception:
        return False


def doctor() -> int:
    hard_fails = 0
    warns = 0

    def line(kind: str, label: str, detail: str = ""):
        nonlocal hard_fails, warns
        if kind == "FAIL":
            hard_fails += 1
        elif kind == "WARN":
            warns += 1
        print(f"{kind:<5} {label}" + (f": {detail}" if detail else ""))

    pp = profile_path()
    if pp.is_file():
        line("PASS", "machine profile", str(pp))
    else:
        line("FAIL", "machine profile", f"missing {pp} — copy references/machine.example.json and edit it")

    print("\n-- machine values --")
    for key, val in (
        ("host", host()), ("exe", exe()), ("cwd", cwd()), ("args", args()),
        ("log_glob", log_glob()), ("output_root", output_root()),
        ("reserve_vram", reserve_vram()), ("gpu.vendor", gpu_vendor()),
        ("python", python_exe()), ("ffmpeg", ffmpeg()), ("ffprobe", ffprobe()),
    ):
        print(f"  {key}: {val}")

    print("\n-- checks --")
    if exe() and Path(exe()).is_file():
        line("PASS", "comfy python exists")
    else:
        line("FAIL", "comfy python", exe() or "not set (comfy.exe)")
    if cwd() and Path(cwd()).is_dir():
        line("PASS", "comfy cwd exists")
    else:
        line("FAIL", "comfy cwd", cwd() or "not set (comfy.cwd)")

    lg = log_glob()
    logs = glob.glob(lg) if lg else []
    if logs:
        line("PASS", "comfy logs found", f"{len(logs)} under {lg}")
    else:
        line("WARN", "comfy logs", f"no files match {lg or '(unset)'}")

    for label, tool in (("ffmpeg", ffmpeg()), ("ffprobe", ffprobe())):
        if shutil.which(tool):
            line("PASS", label, tool)
        else:
            line("WARN", label, f"{tool!r} not found (needed for video postflight); install it or set \"{label}\" in the machine profile")

    req_hint = skills_dir() / "gen-h3-video" / "requirements.txt"
    for mod, why in (("cv2", "video postflight"), ("numpy", "video postflight"),
                     ("insightface", "video identity check")):
        if _module_ok(mod):
            line("PASS", f"python module {mod}", python_exe())
        else:
            line("WARN", f"python module {mod}",
                 f"missing ({why}); pip install -r {req_hint} or set \"python\" in the machine profile")

    for name in ("minimax_h3_image_t2i.json", "minimax_h3_image_edit.json"):
        p = skill_dir("gen-h3-image") / "assets" / "workflows" / name
        line("PASS" if p.is_file() else "FAIL", f"workflow {name}", str(p))
    for name in ("minimax_h3_r2v.json", "minimax_h3_i2v_continuation.json"):
        p = skill_dir("gen-h3-video") / "assets" / "workflows" / name
        line("PASS" if p.is_file() else "FAIL", f"workflow {name}", str(p))

    try:
        print(f"  project root: {project_root()}")
    except RuntimeError as exc:
        print(f"  project root: not detected ({exc})")

    try:
        st = _http("/system_stats")
        q = _http("/queue")
        dev = (st.get("devices") or [{}])[0]
        running = len(q.get("queue_running", []))
        pending = len(q.get("queue_pending", []))
        line("PASS", "server reachable",
             f"{host()} vram_free={dev.get('vram_free', 0)/2**30:.1f} GiB running={running} pending={pending}")
    except Exception as exc:
        line("WARN", "server not reachable", f"{host()} ({type(exc).__name__}); --server auto starts it")

    try:
        sys.path.insert(0, str(ops_dir()))
        import gpu_util
        pct = gpu_util.gpu_util_pct()
        if pct is None:
            line("WARN", "gpu utilization", "no sampler worked (needs PowerShell/perf counters, nvidia-smi or rocm-smi)")
        else:
            line("PASS", "gpu utilization", f"{pct:.1f}%")
    except Exception as exc:
        line("WARN", "gpu utilization", f"{exc}")

    print()
    if hard_fails:
        print(f"doctor: FAIL ({hard_fails} hard failure(s), {warns} warning(s))")
        return 1
    print(f"doctor: OK ({warns} warning(s))")
    return 0


def paths() -> int:
    try:
        pr = project_root()
    except RuntimeError as exc:
        pr = f"(not detected: {exc})"
    print(f"machine profile : {profile_path()}")
    print(f"ops scripts     : {ops_dir()}")
    print(f"skills dir      : {skills_dir()}")
    print(f"project root    : {pr}")
    try:
        md = model_dir()
    except RuntimeError as exc:
        md = f"(not detected: {exc})"
    print(f"model dir       : {md}")
    return 0


def model_dir() -> Path:
    """Shared InsightFace model package (buffalo_l) under the project root."""
    env = os.environ.get("H3_INSIGHTFACE_DIR") or os.environ.get("FILMY_INSIGHTFACE_DIR")
    if env:
        return Path(env).expanduser()
    return project_root() / "artifacts" / "_shared" / "models" / "face-swap" / "buffalo_l"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["doctor", "paths"])
    args = ap.parse_args(argv)
    if args.cmd == "paths":
        return paths()
    return doctor()


if __name__ == "__main__":
    raise SystemExit(main())
