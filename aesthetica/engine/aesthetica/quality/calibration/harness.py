"""Thin Python wrapper around the validation harness renderer (read-only use of validation/harness/).

Renders the CC-BY Lee Perry-Smith head scan with a known directional light, pose and camera so that
lighting-direction, exposure and pose-related quality detectors can be checked against ground truth.
Ground-truth light direction (camera frame: x right, y up, z towards camera) = normalize(light) because the
harness camera looks down -z with no rotation and the directional light targets the origin.
"""
from __future__ import annotations
import contextlib
import functools
import http.server
import json
import os
import socket
import subprocess
import tempfile
import threading
from pathlib import Path

import numpy as np

from aesthetica.paths import repo_root

VALIDATION = repo_root() / "validation"
HARNESS = VALIDATION / "harness"
DRIVER = Path(__file__).with_name("harness_render.cjs")
NODE_PATH = os.environ.get("AESTHETICA_NODE_PATH", "/opt/node-tools/node_modules")


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@contextlib.contextmanager
def _serve(directory: Path):
    port = _free_port()
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(directory))

    class _Quiet(handler.func):  # type: ignore[misc]
        def log_message(self, *a):
            pass

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", port), functools.partial(_Quiet, directory=str(directory)))
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    try:
        yield port
    finally:
        srv.shutdown()


def light_from_angles(azimuth_deg: float, elevation_deg: float) -> list[float]:
    """Unit vector towards the light in camera frame. azimuth + = from image right; elevation + = from above."""
    a, e = np.radians(azimuth_deg), np.radians(elevation_deg)
    return [float(np.cos(e) * np.sin(a)), float(np.sin(e)), float(np.cos(e) * np.cos(a))]


def render(views: list[dict], outdir: str | Path, timeout: int = 900) -> list[Path]:
    """Render views (dicts with name, W, H, f35, dist, yaw, pitch, roll, light, keyI, ambI) to PNGs in outdir."""
    outdir = Path(outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    todo = [v for v in views if not (outdir / f"{v['name']}.png").exists()]
    if todo:
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as fh:
            json.dump(todo, fh)
            vpath = fh.name
        try:
            with _serve(VALIDATION) as port:
                env = dict(os.environ, NODE_PATH=NODE_PATH)
                r = subprocess.run(["node", str(DRIVER), vpath, str(outdir), str(port)], env=env,
                                   capture_output=True, text=True, timeout=timeout)
                if r.returncode != 0:
                    raise RuntimeError(f"harness render failed: {r.stdout[-2000:]} {r.stderr[-2000:]}")
        finally:
            os.unlink(vpath)
    return [outdir / f"{v['name']}.png" for v in views]


def load_rgb(path, background=(150, 150, 150)) -> np.ndarray:
    """Load a harness render (RGBA, transparent background) composited over a background.

    background: RGB tuple or an HxWx3 uint8 array of the same size.
    """
    import cv2
    a = cv2.imread(str(path), cv2.IMREAD_UNCHANGED)
    if a.ndim == 3 and a.shape[2] == 4:
        rgb = cv2.cvtColor(a[..., :3], cv2.COLOR_BGR2RGB).astype(np.float32)
        al = a[..., 3:4].astype(np.float32) / 255.0
        bg = np.broadcast_to(np.asarray(background, np.float32), rgb.shape)
        return np.clip(rgb * al + bg * (1 - al) + 0.5, 0, 255).astype(np.uint8)
    return cv2.cvtColor(a, cv2.COLOR_BGR2RGB)


def load_alpha(path) -> np.ndarray:
    import cv2
    a = cv2.imread(str(path), cv2.IMREAD_UNCHANGED)
    return a[..., 3].astype(np.float32) / 255.0 if a.ndim == 3 and a.shape[2] == 4 else np.ones(a.shape[:2], np.float32)
