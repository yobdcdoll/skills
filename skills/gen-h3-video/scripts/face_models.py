"""Shared InsightFace model loader for the video QC scripts.

InsightFace's ``FaceAnalysis`` treats an existing *directory* as the model
package. Any other string goes down ``<root>/models/<name>.zip`` and calls
GitHub — which hangs on a blocked network. So every script here passes the
directory, never a bare package name.

Model directory: ``$H3_INSIGHTFACE_DIR`` (or ``$FILMY_INSIGHTFACE_DIR``),
default ``<project root>/artifacts/_shared/models/face-swap/buffalo_l``.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
OPS_DIR = Path(os.environ.get("OPS_COMFYUI_DIR")
               or HERE.parents[1] / "ops-comfyui" / "scripts")
if str(OPS_DIR) not in sys.path:
    sys.path.insert(0, str(OPS_DIR))
import machine  # noqa: E402


def model_dir() -> Path:
    return machine.model_dir()


def face_app(det_size: tuple[int, int] = (640, 640),
             providers: tuple[str, ...] = ("CPUExecutionProvider",)):
    """Build a download-free ``FaceAnalysis`` on the project's buffalo_l package."""
    try:
        from insightface.app import FaceAnalysis
    except ImportError as exc:
        raise SystemExit(
            f"insightface is not available in this python ({exc}); "
            "run the QC script with a python that has insightface, opencv and numpy") from exc
    buffalo = model_dir()
    if not buffalo.is_dir():
        raise FileNotFoundError(
            f"buffalo_l not found: {buffalo}\n"
            "Expected the shared models at artifacts/_shared/models/face-swap/buffalo_l "
            "under the project root, or set H3_INSIGHTFACE_DIR."
        )
    app = FaceAnalysis(name=str(buffalo), providers=list(providers))
    app.prepare(ctx_id=-1, det_size=det_size)
    return app
