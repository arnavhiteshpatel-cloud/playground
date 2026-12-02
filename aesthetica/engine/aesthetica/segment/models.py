"""Lazy, thread-safe MediaPipe ImageSegmenter instances (multiclass selfie + hair)."""
from __future__ import annotations
import hashlib
import threading
from pathlib import Path

import numpy as np

from aesthetica.paths import models_dir

MULTICLASS_MODEL = "selfie_multiclass_256x256.tflite"
HAIR_MODEL = "hair_segmenter.tflite"
# Official MediaPipe category order for selfie_multiclass_256x256 (verified against the model's label metadata:
# ['background', 'hair', 'body-skin', 'face-skin', 'clothes', 'others'])
MULTICLASS_LABELS = ("background", "hair", "body_skin", "face_skin", "clothes", "other")

_LOCK = threading.RLock()
_SEGMENTERS: dict[str, object] = {}


def find_model(name: str) -> Path:
    for cand in (models_dir() / name, models_dir() / "mediapipe" / name):
        if cand.exists():
            return cand
    raise FileNotFoundError(f"Segmentation model '{name}' not found in {models_dir()} (or its mediapipe/ subfolder). "
                            "Download from https://storage.googleapis.com/mediapipe-models/ (see quality/README.md).")


def model_info(name: str) -> dict:
    p = find_model(name)
    return {"id": name, "path": str(p), "sha256": hashlib.sha256(p.read_bytes()).hexdigest()}


def _get(name: str):
    with _LOCK:
        if name not in _SEGMENTERS:
            from mediapipe.tasks.python import vision, BaseOptions
            opts = vision.ImageSegmenterOptions(base_options=BaseOptions(model_asset_path=str(find_model(name))),
                                                output_confidence_masks=True, output_category_mask=False)
            _SEGMENTERS[name] = vision.ImageSegmenter.create_from_options(opts)
        return _SEGMENTERS[name]


def run(name: str, rgb: np.ndarray) -> np.ndarray:
    """Run a segmenter on an RGB uint8 image; returns HxWxC float32 confidence maps at the input resolution."""
    import mediapipe as mp
    rgb = np.ascontiguousarray(rgb[..., :3], dtype=np.uint8)
    with _LOCK:
        res = _get(name).segment(mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb))
        maps = []
        for m in res.confidence_masks:
            a = np.asarray(m.numpy_view(), dtype=np.float32)
            maps.append(a[..., 0] if a.ndim == 3 else a)
    return np.stack(maps, axis=-1)
