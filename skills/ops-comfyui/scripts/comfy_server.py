#!/usr/bin/env python3
"""Start and stop the local ComfyUI server around a job.

Why: an idle ComfyUI can deadlock on the first job it is given (it takes the
prompt, stages the VAE, then sits in queue_running with 0 CPU, 0 disk I/O and
no new log line). The reliable pattern is to start the server right before a
job and stop it after, instead of leaving it up for hours.

ComfyUI has no shutdown endpoint, so `down` interrupts the running prompt,
asks the server to unload models, then terminates the process tree.

Usage (from the project repo root):
  python <skill>/scripts/comfy_server.py status        # port, pid, queue, vram
  python <skill>/scripts/comfy_server.py up            # start if not listening
  python <skill>/scripts/comfy_server.py down          # interrupt, free, terminate
  python <skill>/scripts/comfy_server.py down --force  # stop even if the queue is busy

Runners get the same behaviour with --server auto (start before the job, stop
afterwards only if they started it) or --server stop. Default is `auto`;
pass --server keep to keep the server up across several jobs.

Machine paths come from the machine profile (see machine.py), overridden by
COMFY_EXE / COMFY_CWD / COMFY_ARGS / COMFY_HOST / COMFY_RESERVE_VRAM.
"""
from __future__ import annotations

import argparse
import json
import os
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent))
import artifacts as layout  # noqa: E402
import machine  # noqa: E402

HOST = machine.host()
_HOST = urlparse(HOST)
HOSTNAME = _HOST.hostname or "127.0.0.1"
PORT = _HOST.port or 8188
READY_TIMEOUT = machine.ready_timeout()


def tmp_dir() -> Path:
    return Path(str(layout.shared("tmp")))


def pidfile() -> Path:
    return tmp_dir() / "comfy-server.json"


def outlog() -> Path:
    return tmp_dir() / "comfy-server.out.log"


def http_json(path: str, payload: dict | None = None, timeout: float = 10):
    data = None if payload is None else json.dumps(payload).encode()
    req = urllib.request.Request(HOST + path, data=data,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        body = r.read()
    return json.loads(body) if body else None


def port_open(timeout: float = 0.5) -> bool:
    try:
        with socket.create_connection((HOSTNAME, PORT), timeout=timeout):
            return True
    except OSError:
        return False


def read_pidfile() -> dict:
    try:
        return json.loads(pidfile().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def pid_alive(pid: int) -> bool:
    if os.name != "nt":
        try:
            os.kill(int(pid), 0)
            return True
        except OSError:
            return False
    import ctypes
    h = ctypes.windll.kernel32.OpenProcess(0x1000, False, int(pid))
    if not h:
        return False
    ctypes.windll.kernel32.CloseHandle(h)
    return True


def find_comfy_pids() -> list[int]:
    """Pids of the server we know about: the one we started, and whoever holds the port.

    The venv launcher re-execs into a different interpreter on some installs
    (Windows `standalone-env/python.exe`), so the pid in the pidfile can differ
    from the process that owns the port; netstat/lsof gives the real owner.
    """
    pids: list[int] = []
    pid = read_pidfile().get("pid")
    if pid and pid_alive(int(pid)):
        pids.append(int(pid))
    owner = port_owner()
    if owner and owner not in pids:
        pids.append(owner)
    return pids


def port_owner() -> int | None:
    """Pid listening on our port (netstat on Windows, lsof elsewhere)."""
    try:
        if os.name == "nt":
            out = subprocess.run(["netstat", "-ano", "-p", "tcp"],
                                 capture_output=True, text=True, timeout=15).stdout
            for line in out.splitlines():
                parts = line.split()
                if (len(parts) >= 5 and parts[0].upper() == "TCP"
                        and parts[1].endswith(f":{PORT}") and parts[3].upper() == "LISTENING"):
                    try:
                        return int(parts[4])
                    except ValueError:
                        continue
        else:
            out = subprocess.run(["lsof", "-ti", f"tcp:{PORT}", "-sTCP:LISTEN"],
                                 capture_output=True, text=True, timeout=15).stdout
            lines = [x.strip() for x in out.splitlines() if x.strip().isdigit()]
            if lines:
                return int(lines[0])
    except Exception:
        return None
    return None


def queue_busy() -> bool:
    try:
        q = http_json("/queue", timeout=5)
    except Exception:
        return False
    return bool(q.get("queue_running") or q.get("queue_pending"))


def wait_ready(timeout: float = READY_TIMEOUT) -> bool:
    deadline = time.time() + timeout
    last = 0.0
    while time.time() < deadline:
        if port_open(0.3):
            try:
                http_json("/system_stats", timeout=5)
            except Exception:
                time.sleep(1)
                continue
            return True
        if time.time() - last > 15:
            print("  waiting for ComfyUI to listen ...", flush=True)
            last = time.time()
        time.sleep(2)
    return False


def _kill_pid(pid: int) -> None:
    if os.name == "nt":
        subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True)
    else:
        try:
            os.kill(pid, 15)
        except OSError:
            pass


def up(wait: float = READY_TIMEOUT) -> int:
    """Start the server if it is not listening. 1 = started now, 0 = already up, -1 fail."""
    if port_open():
        pid = read_pidfile().get("pid")
        print(f"comfy: already up (pid {pid or '?'})", flush=True)
        return 0
    exe, cwd, args_str = machine.exe(), machine.cwd(), machine.args()
    if not exe or not Path(exe).exists():
        print(f"comfy: python not found: {exe or '(comfy.exe unset)'} — run machine.py doctor", flush=True)
        return -1
    tmp = tmp_dir()
    tmp.mkdir(parents=True, exist_ok=True)
    # Everything the server writes stays inside the project workspace: the
    # agent's python may not be able to write to the ComfyUI install dir
    # (upload, manager cache and temp all fail with PermissionError).
    runtime = tmp / "comfy"
    dirs = {name: runtime / name for name in ("input", "output", "temp", "user")}
    cache = runtime / "cache"
    for d in [*dirs.values(), cache, cache / "miopen", cache / "torchinductor", cache / "triton", cache / "hf"]:
        d.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ)
    for k, v in machine.extra_env().items():
        env.setdefault(k, v)
    env.update(
        PYTHONUNBUFFERED="1", PYTHONDONTWRITEBYTECODE="1",
        TMP=str(dirs["temp"]), TEMP=str(dirs["temp"]), TMPDIR=str(dirs["temp"]),
        MIOPEN_USER_DB_PATH=str(cache / "miopen"),
        MIOPEN_CUSTOM_CACHE_DIR=str(cache / "miopen"),
        TORCH_HOME=str(cache / "torch"),
        TORCHINDUCTOR_CACHE_DIR=str(cache / "torchinductor"),
        TRITON_CACHE_DIR=str(cache / "triton"),
        HF_HOME=str(cache / "hf"))
    # Reserving headroom makes ComfyUI evict the UNET before a large VAE decode.
    args = args_str.split() + [
        "--reserve-vram", machine.reserve_vram(),
        "--input-directory", str(dirs["input"]),
        "--output-directory", str(dirs["output"]),
        "--temp-directory", str(runtime),
        "--user-directory", str(dirs["user"]),
    ]
    flags = (subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS) if os.name == "nt" else 0
    log_path = outlog()
    log = open(log_path, "ab", buffering=0)
    log.write(f"\n=== {time.strftime('%Y-%m-%d %H:%M:%S')} start ===\n".encode())
    proc = subprocess.Popen(
        [exe, *args],
        cwd=cwd, env=env, stdin=subprocess.DEVNULL,
        stdout=log, stderr=subprocess.STDOUT, creationflags=flags, close_fds=True,
    )
    pidfile().write_text(json.dumps({
        "pid": proc.pid, "started": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "exe": exe, "cwd": cwd, "output_dir": str(dirs["output"]),
    }, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"comfy: starting pid {proc.pid} (log {log_path})", flush=True)
    if not wait_ready(wait):
        print(f"comfy: not ready after {wait:.0f}s; stopping pid {proc.pid}", flush=True)
        _kill_pid(proc.pid)
        try:
            tail = log_path.read_text(encoding="utf-8", errors="replace").splitlines()[-15:]
            print("\n".join(tail), flush=True)
        except OSError:
            pass
        return -1
    print(f"comfy: ready (pid {proc.pid})", flush=True)
    return 1


def down(force: bool = False) -> int:
    if queue_busy() and not force:
        print("comfy: the queue is not empty; refusing to stop a running job "
              "(use --force if you really mean it)", flush=True)
        return 2
    pids = find_comfy_pids()
    if not pids:
        print("comfy: nothing to stop", flush=True)
        pidfile().unlink(missing_ok=True)
        return 0
    if port_open():
        for path, payload in (("/interrupt", {}),
                              ("/free", {"unload_models": True, "free_memory": True})):
            try:
                http_json(path, payload, timeout=5)
            except Exception:
                pass
    for pid in pids:
        _kill_pid(pid)
        print(f"comfy: terminated pid {pid}", flush=True)
    deadline = time.time() + 20
    while time.time() < deadline and port_open(0.3):
        time.sleep(1)
    pidfile().unlink(missing_ok=True)
    if port_open():
        print("comfy: port still open after 20s", flush=True)
        return 1
    print("comfy: stopped", flush=True)
    return 0


def status() -> int:
    up_now = port_open()
    info = read_pidfile()
    pid = info.get("pid")
    print(f"comfy: {'listening' if up_now else 'down'} on {HOSTNAME}:{PORT}")
    if pid:
        print(f"  pid {pid} {'alive' if pid_alive(int(pid)) else 'dead'}  started {info.get('started', '?')}")
    if up_now:
        try:
            st = http_json("/system_stats", timeout=5)
            dev = (st.get("devices") or [{}])[0]
            print(f"  vram free {dev.get('vram_free', 0)/2**30:.1f} GiB of {dev.get('vram_total', 0)/2**30:.1f}")
            q = http_json("/queue", timeout=5)
            print(f"  running {len(q.get('queue_running', []))} pending {len(q.get('queue_pending', []))}")
        except Exception as exc:
            print(f"  cannot read /system_stats: {exc}")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["up", "down", "status"])
    ap.add_argument("--root", default=None, help="project repo root (default: cwd/FILMY_ROOT)")
    ap.add_argument("--wait", type=float, default=READY_TIMEOUT,
                    help="seconds to wait for the server to answer /system_stats")
    ap.add_argument("--force", action="store_true",
                    help="on down: stop even if the queue still has a running or pending job")
    args = ap.parse_args(argv)
    layout.set_root(args.root)
    if args.cmd == "up":
        return 0 if up(args.wait) >= 0 else 1
    if args.cmd == "down":
        return down(force=args.force)
    return status()


if __name__ == "__main__":
    sys.exit(main())
