"""Optional LaMa inpainting backend (ONNX Runtime) for removal edits (clean-shaven preview of full beards).

* Model: big-LaMa exported to ONNX (``lama_fp32.onnx``, fixed 512x512 input, ~208 MB, SHA-256 below), from the
  Hugging Face re-host ``Carve/LaMa-ONNX`` of advimman/lama. Code licence Apache-2.0; the weights were trained on
  Places2, whose terms are research-oriented - treated as an OPTIONAL download for this personal, non-commercial
  tool (decision D-010); provenance and terms are recorded in research/simulation/MODELS.md. Not installed by
  default; absent model -> ``FeatureUnavailableError`` ("not available").
* Search order: $AESTHETICA_LAMA, <models>/optional/lama/lama_fp32.onnx, <models>/lama/lama_fp32.onnx.
* Runtime: onnxruntime (CPU; CoreML execution provider is used automatically on macOS when present).
  Measured 38-46 s per 512^2 pass on the shared 4-core x86 dev container under heavy load (load average ~45);
  expected a few seconds on an M4 (not measured here).
* The masked region is cropped with context, resized to 512^2, inpainted, resized back and pasted only inside the
  (feathered) mask; fine film grain matched to the surrounding skin is added (LaMa output is smooth).
"""
from __future__ import annotations

import hashlib
import os
import threading
from pathlib import Path
from typing import Optional

import numpy as np

from .errors import FeatureUnavailableError

LAMA_FILE = "lama_fp32.onnx"
LAMA_SHA256 = "1faef5301d78db7dda502fe59966957ec4b79dd64e16f03ed96913c7a4eb68d6"
LAMA_SIZE = 512
_SESSION = None
_LOCK = threading.Lock()


def find_lama() -> Optional[Path]:
    from ..paths import models_dir
    env = os.environ.get("AESTHETICA_LAMA")
    cands = ([Path(env)] if env else []) + [models_dir() / "optional" / "lama" / LAMA_FILE,
                                             models_dir() / "lama" / LAMA_FILE]
    for c in cands:
        if c.is_file():
            return c
    return None


def lama_available() -> bool:
    if os.environ.get("AESTHETICA_DISABLE_LAMA") == "1":
        return False
    try:
        import onnxruntime  # noqa: F401
    except Exception:
        return False
    return find_lama() is not None


def availability() -> dict:
    p = find_lama()
    try:
        import onnxruntime  # noqa: F401
        ort_ok = True
    except Exception:
        ort_ok = False
    return {"lama": {"installed": bool(p) and ort_ok, "path": str(p) if p else None, "onnxruntime": ort_ok,
                     "optional_download": True, "size_mb": 208,
                     "licence": "code Apache-2.0; weights trained on Places2 (research-oriented dataset terms)"}}


def _session():
    global _SESSION
    with _LOCK:
        if _SESSION is None:
            import onnxruntime as ort
            p = find_lama()
            if p is None:
                raise FeatureUnavailableError("LaMa inpainting model is not available (optional download)")
            h = hashlib.sha256()
            with open(p, "rb") as f:
                for chunk in iter(lambda: f.read(1 << 22), b""):
                    h.update(chunk)
            if h.hexdigest() != LAMA_SHA256:
                raise FeatureUnavailableError(f"LaMa model at {p.name} failed SHA-256 verification; not available",
                                              code="model_verification_failed")
            so = ort.SessionOptions()
            so.intra_op_num_threads = max(1, min(8, os.cpu_count() or 4))
            prov = [x for x in ("CoreMLExecutionProvider", "CPUExecutionProvider") if x in ort.get_available_providers()]
            _SESSION = ort.InferenceSession(str(p), so, providers=prov)
        return _SESSION


def inpaint(rgb: np.ndarray, mask: np.ndarray, rng: np.random.Generator,
            grain_ref: Optional[np.ndarray] = None) -> tuple[np.ndarray, dict]:
    """Inpaint ``mask`` (HxW bool) of ``rgb`` (HxWx3 uint8). Returns the full-size result and info."""
    import cv2
    import time
    t0 = time.perf_counter()
    H, W = mask.shape
    ys, xs = np.nonzero(mask)
    if len(ys) == 0:
        return rgb.copy(), {"inpainted_px": 0}
    bx0, bx1, by0, by1 = xs.min(), xs.max() + 1, ys.min(), ys.max() + 1
    side = int(max(bx1 - bx0, by1 - by0) * 1.5) + 16
    cx, cy = (bx0 + bx1) // 2, (by0 + by1) // 2
    x0, y0 = max(0, cx - side // 2), max(0, cy - side // 2)
    x1, y1 = min(W, x0 + side), min(H, y0 + side)
    crop = rgb[y0:y1, x0:x1]
    cm = mask[y0:y1, x0:x1].astype(np.float32)
    ch, cw = cm.shape
    img512 = cv2.resize(crop, (LAMA_SIZE, LAMA_SIZE), interpolation=cv2.INTER_AREA if max(ch, cw) > LAMA_SIZE
                        else cv2.INTER_CUBIC).astype(np.float32) / 255.0
    m512 = (cv2.resize(cm, (LAMA_SIZE, LAMA_SIZE), interpolation=cv2.INTER_LINEAR) > 0.01).astype(np.float32)
    m512 = cv2.dilate(m512, np.ones((3, 3), np.uint8))
    sess = _session()
    out = sess.run(None, {"image": img512.transpose(2, 0, 1)[None], "mask": m512[None, None]})[0][0]
    out = np.clip(out.transpose(1, 2, 0), 0, 255).astype(np.float32)
    back = cv2.resize(out, (cw, ch), interpolation=cv2.INTER_CUBIC)
    # matched grain (LaMa at 512 px is smoother than the photo)
    if grain_ref is not None:
        g = rgb.astype(np.float32)
        hp = g - cv2.GaussianBlur(g, (0, 0), 1.2)
        ref = grain_ref.astype(bool)
        sd = hp[ref].std(0) if ref.sum() > 100 else np.full(3, 2.0)
        noise = cv2.GaussianBlur(rng.standard_normal((ch, cw)).astype(np.float32), (0, 0), 0.6)
        noise /= noise.std() + 1e-6
        back = back + noise[..., None] * sd[None, None] * 0.8
    res = rgb.copy()
    sub = res[y0:y1, x0:x1].astype(np.float32)
    a = cm[..., None]
    sub = sub * (1 - a) + back * a
    res[y0:y1, x0:x1] = np.clip(np.rint(sub), 0, 255).astype(np.uint8)
    return res, {"inpainted_px": int(mask.sum()), "lama_crop_px": [int(cw), int(ch)],
                 "lama_runtime_s": round(time.perf_counter() - t0, 2)}
