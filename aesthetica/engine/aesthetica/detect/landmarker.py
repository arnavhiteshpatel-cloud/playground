"""Thin, thread-safe wrapper around MediaPipe Tasks FaceLandmarker (IMAGE mode)."""
from __future__ import annotations

import atexit
import os
import threading
from dataclasses import dataclass
from typing import Optional

import numpy as np

from ..errors import ModelError
from ..paths import model_path

MODEL_FILE = "face_landmarker.task"
_LOCK = threading.Lock()
_CACHE: dict = {}


@dataclass
class RawFace:
    landmarks: np.ndarray        # (478,3) px in the *input* image: x = nx*W, y = ny*H, z = nz*W (continuous coords)
    blendshapes: dict
    transform: Optional[np.ndarray]


def _resolve_model() -> str:
    env = os.environ.get("AESTHETICA_FACE_LANDMARKER")
    if env:
        return env
    try:
        return str(model_path(MODEL_FILE))
    except FileNotFoundError:
        return str(model_path("mediapipe/" + MODEL_FILE))


def _create(num_faces: int, min_det: float, min_presence: float):
    try:
        import mediapipe as mp  # noqa: F401
        from mediapipe.tasks.python import BaseOptions, vision
    except Exception as e:  # pragma: no cover
        raise ModelError(f"MediaPipe not importable: {e}", "mediapipe_missing") from e
    path = _resolve_model()
    if not os.path.exists(path):
        raise ModelError(f"Face landmarker model not found at {path}", "model_missing", {"path": path})
    opts = vision.FaceLandmarkerOptions(
        base_options=BaseOptions(model_asset_path=path), running_mode=vision.RunningMode.IMAGE,
        num_faces=num_faces, output_face_blendshapes=True, output_facial_transformation_matrixes=True,
        min_face_detection_confidence=min_det, min_face_presence_confidence=min_presence,
        min_tracking_confidence=0.5)
    try:
        return vision.FaceLandmarker.create_from_options(opts)
    except Exception as e:
        raise ModelError(f"Cannot initialise FaceLandmarker: {e}", "model_init_failed", {"path": path}) from e


_HOOKED = False


def get_landmarker(num_faces: int = 5, min_det: float = 0.5, min_presence: float = 0.5):
    global _HOOKED
    key = (int(num_faces), float(min_det), float(min_presence))
    with _LOCK:
        lm = _CACHE.get(key)
        if lm is None:
            lm = _create(*key)
            _CACHE[key] = lm
            if not _HOOKED:
                # MediaPipe closes its tasks through a concurrent.futures executor that is shut down by
                # threading._shutdown; hooks registered there run in reverse order, so registering *after*
                # MediaPipe has been imported closes our landmarkers first (no noisy __del__ errors at exit).
                try:
                    threading._register_atexit(close_all)  # type: ignore[attr-defined]
                except Exception:
                    pass
                _HOOKED = True
        return lm


@atexit.register
def close_all() -> None:
    """Close cached landmarkers explicitly (avoids noisy MediaPipe __del__ errors at interpreter exit)."""
    if not _CACHE:
        return
    with _LOCK:
        for lm in _CACHE.values():
            try:
                lm.close()
            except Exception:
                pass
        _CACHE.clear()


def run_landmarker(rgb: np.ndarray, num_faces: int = 5, min_det: float = 0.5, min_presence: float = 0.5) -> list[RawFace]:
    """Run FaceLandmarker on an RGB uint8 image; returns faces in MediaPipe order (landmarks in px)."""
    import mediapipe as mp
    lm = get_landmarker(num_faces, min_det, min_presence)
    rgb = np.ascontiguousarray(rgb, dtype=np.uint8)
    H, W = rgb.shape[:2]
    image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
    with _LOCK:  # MediaPipe task objects are not re-entrant
        res = lm.detect(image)
    out = []
    for i, L in enumerate(res.face_landmarks or []):
        a = np.array([[p.x * W, p.y * H, p.z * W] for p in L], dtype=np.float64)
        bs = {}
        if res.face_blendshapes and i < len(res.face_blendshapes):
            bs = {c.category_name: float(c.score) for c in res.face_blendshapes[i]}
        T = None
        if res.facial_transformation_matrixes and i < len(res.facial_transformation_matrixes):
            T = np.asarray(res.facial_transformation_matrixes[i], dtype=np.float64).reshape(4, 4)
        out.append(RawFace(a, bs, T))
    return out


def model_info() -> dict:
    path = _resolve_model()
    info = {"id": "mediapipe_face_landmarker", "path": os.path.basename(path), "exists": os.path.exists(path)}
    return info
