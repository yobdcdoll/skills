"""Where generated files live. One layout, one function.

    artifacts/
      _shared/{models,loras,refs,tmp}    cross-project inputs; tmp is purgeable
      <project>/{ref,gen,qc,edit,final}  <project> == docs/content/<project>
      <project>/gen/<shot>/v<N>/         model output + api.json + run.json
      <project>/final/                   deliverables + MANIFEST.md

Rules: the first level is always a project, the second always a stage, the
tool name only goes into run.json. Version numbers only increase. Nothing is
ever written to artifacts/ root.

The project root is resolved by machine.project_root(): --root, FILMY_ROOT /
PROJECT_ROOT, or the current directory when it looks like a project.
"""
from __future__ import annotations

import json
import os
import re
from datetime import datetime
from pathlib import Path

import machine

STAGES = ("ref", "gen", "qc", "edit", "final")
SHARED = ("models", "loras", "refs", "tmp")
_RESERVED = ("_shared", "_archive")

_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
_VERSION = re.compile(r"^v[1-9][0-9]*$")
_ROOT_OVERRIDE: str | None = None


def set_root(path: str | None) -> None:
    """Pin the project root for this process (used by scripts' --root flag)."""
    global _ROOT_OVERRIDE
    _ROOT_OVERRIDE = path


def root() -> Path:
    """Project root (see machine.project_root)."""
    return machine.project_root(_ROOT_OVERRIDE)


def artifacts_dir() -> Path:
    return root() / "artifacts"


def _check(value: str, what: str) -> str:
    if (not isinstance(value, str) or not value or value in (".", "..")
            or "/" in value or "\\" in value or not _NAME.match(value)):
        raise ValueError(f"invalid {what}: {value!r}")
    return value


def project_dir(project: str, create: bool = True) -> Path:
    """artifacts/<project>/; the name must be the docs/content slug."""
    _check(project, "project")
    if project in _RESERVED:
        raise ValueError(f"{project} is reserved, not a project")
    path = artifacts_dir() / project
    if create:
        path.mkdir(parents=True, exist_ok=True)
    return path


def stage_dir(project: str, stage: str, create: bool = True) -> Path:
    """artifacts/<project>/<stage>/; stage is one of ref|gen|qc|edit|final."""
    if stage not in STAGES:
        raise ValueError(f"invalid stage {stage!r}; expected one of {', '.join(STAGES)}")
    path = project_dir(project, create) / stage
    if create:
        path.mkdir(parents=True, exist_ok=True)
    return path


def gen_dir(project: str, shot: str, version: int = 1, create: bool = True) -> Path:
    """artifacts/<project>/gen/<shot>/v<version>/."""
    _check(shot, "shot")
    if not isinstance(version, int) or not _VERSION.match(f"v{version}"):
        raise ValueError(f"invalid version: {version!r}; expected int >= 1")
    path = stage_dir(project, "gen", create) / shot / f"v{version}"
    if create:
        path.mkdir(parents=True, exist_ok=True)
    return path


def shared(kind: str, create: bool = True) -> Path:
    """artifacts/_shared/<kind>/; kind is one of models|loras|refs|tmp."""
    if kind not in SHARED:
        raise ValueError(f"invalid shared kind {kind!r}; expected one of {', '.join(SHARED)}")
    path = artifacts_dir() / "_shared" / kind
    if create:
        path.mkdir(parents=True, exist_ok=True)
    return path


def project_of(path) -> str:
    """Infer the project slug from a path under docs/content/ or artifacts/."""
    target = Path(path).resolve()
    for base in (root() / "docs" / "content", artifacts_dir()):
        try:
            parts = target.relative_to(base).parts
        except ValueError:
            continue
        if parts and parts[0] not in _RESERVED + ("roles",):
            return parts[0]
    raise ValueError(f"cannot infer project from {path}; pass --project")


def default_project() -> str:
    """FILMY_PROJECT, else the only project dir under docs/content/."""
    env = os.environ.get("FILMY_PROJECT")
    if env:
        return _check(env, "FILMY_PROJECT")
    content = root() / "docs" / "content"
    projects = sorted(
        p.name for p in content.iterdir()
        if p.is_dir() and p.name not in ("roles",) and not p.name.startswith(("_", "."))
    ) if content.is_dir() else []
    if len(projects) != 1:
        raise ValueError(f"set --project or FILMY_PROJECT; candidates: {', '.join(projects) or '(none)'}")
    return projects[0]


def runs_log(project: str) -> Path:
    """artifacts/<project>/runs.jsonl, the append-only run index."""
    return project_dir(project) / "runs.jsonl"


def write_run(directory, **meta) -> Path:
    """Write run.json next to the output; returns its path."""
    path = Path(directory)
    path.mkdir(parents=True, exist_ok=True)
    data = {"created_at": datetime.now().isoformat(timespec="seconds"), **meta}
    target = path / "run.json"
    target.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return target
