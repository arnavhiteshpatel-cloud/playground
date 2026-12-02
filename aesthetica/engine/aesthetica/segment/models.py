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


_INFO_CACHE: dict = {}


def model_info(name: str) -> dict:
    """Model id, path and SHA-256. The hash is cached per (path, size, mtime): it used to be recomputed for every
    segment() call (16 MB multiclass model: ~30 ms per input, twice per input with the hair model)."""
    p = find_model(name)
    st = p.stat()
    key = (str(p), st.st_size, st.st_mtime_ns)
    with _LOCK:
        if key not in _INFO_CACHE:
            _INFO_CACHE[key] = hashlib.sha256(p.read_bytes()).hexdigest()
        sha = _INFO_CACHE[key]
    return {"id": name, "path": str(p), "sha256": sha}


def _get(name: str):
    with _LOCK:
        if name not in _SEGMENTERS:
            from mediapipe.tasks.python import vision, BaseOptions
            opts = vision.ImageSegmenterOptions(base_options=BaseOptions(model_asset_path=str(find_model(name))),
                                                output_confidence_masks=True, output_category_mask=False)
            _SEGMENTERS[name] = vision.ImageSegmenter.create_from_options(opts)
        return _SEGMENTERS[name]


def run(name: str, rgb: np.ndarray, max_side: int | None = None) -> np.ndarray:
    """Run a segmenter on an RGB uint8 image; returns HxWxC float32 confidence maps at the input resolution, or -
    with ``max_side`` - at the input area-downscaled so that its long side is <= max_side. The models work at
    256 / 512 px internally and MediaPipe returns one float32 map per class at the input size, so a 12 MP crop used
    to cost ~6 x 48 MB of maps (+0.7 GB peak RSS, ~1 s) for no gain in precision (docs/PERFORMANCE.md)."""
    import mediapipe as mp
    if max_side and max(rgb.shape[:2]) > max_side and rgb.dtype == np.uint8 and rgb.ndim == 3:
        import cv2      # resize straight from the (possibly strided) crop view: no full-size contiguous copy
        h, w = rgb.shape[:2]
        k = max_side / max(h, w)
        rgb = cv2.resize(rgb[..., :3], (max(1, round(w * k)), max(1, round(h * k))), interpolation=cv2.INTER_AREA)
    rgb = np.ascontiguousarray(rgb[..., :3], dtype=np.uint8)
    with _LOCK:
        res = _get(name).segment(mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb))
        maps = []
        for m in res.confidence_masks:
            a = np.asarray(m.numpy_view(), dtype=np.float32)
            maps.append(a[..., 0] if a.ndim == 3 else a)
    return np.stack(maps, axis=-1)
