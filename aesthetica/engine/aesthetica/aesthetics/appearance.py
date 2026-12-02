"""Holistic appearance features: image embedding of a landmark-aligned face crop, run with onnxruntime (CPU;
macOS arm64 wheels available).  Identical crop/pre-processing to the methodology experiments
(research/methodology/embed.py; verified to reproduce the cached research embeddings exactly).

Selected model (research/methodology, docs/METHODOLOGY.md §6): SigLIP-B/16 vision tower (google/siglip-base-
patch16-224, Apache-2.0; ONNX export Xenova/siglip-base-patch16-224 onnx/vision_model.onnx, fp32, 372 MB),
pooled output (768-d).  DINOv2-small is kept as an evaluated alternative.

The model file is optional: if it (or onnxruntime) is missing, ``available()`` is False and the assessment
falls back to the geometry-only model with its wider, separately validated uncertainty.
"""
from __future__ import annotations

import hashlib
import os
from pathlib import Path

import numpy as np

MODELS = {
    "siglip_b16_vision": {"file": "siglip_b16_vision.onnx", "mean": (0.5, 0.5, 0.5), "std": (0.5, 0.5, 0.5),
                          "pool": "pooler_output",
                          "sha256": "f89d41bac7f4d4b87e010a467d93f98689d708916ed22f5a07f96fdfa26f475f",
                          "url": "https://huggingface.co/Xenova/siglip-base-patch16-224/resolve/main/onnx/vision_model.onnx"},
    "dinov2_small": {"file": "dinov2_small.onnx", "mean": (0.485, 0.456, 0.406), "std": (0.229, 0.224, 0.225),
                     "pool": "cls_meanpatch",
                     "sha256": "83141175ec78b4ff9a2bb58a4c7c264ba0054d1c2e122e5a8114b79a8d4179ea",
                     "url": "https://huggingface.co/Xenova/dinov2-small/resolve/main/onnx/model.onnx"},
}
MODEL_ID = "siglip_b16_vision"     # default; the params file names the model the fitted coefficients belong to
OUT_SIZE = 224
LOOSE_IOD_FRAC = 0.22          # outer-canthal-centre distance as a fraction of the crop width (head incl. hair)
EMB_DIM = 768

_SESSION = {}


def model_path(model_id: str = MODEL_ID) -> Path | None:
    fname = MODELS[model_id]["file"]
    cands = []
    if os.environ.get("AESTHETICA_AESTHETICS_MODEL_DIR"):
        cands.append(Path(os.environ["AESTHETICA_AESTHETICS_MODEL_DIR"]) / fname)
    try:
        from ..paths import models_dir  # type: ignore
        cands.append(Path(models_dir()) / "aesthetics" / fname)
    except Exception:  # noqa: BLE001
        pass
    root = Path(__file__).resolve().parents[3]
    cands += [root / "models" / "aesthetics" / fname,
              root / "data" / "derived" / "models" / fname]       # development cache
    for c in cands:
        if c.is_file():
            return c
    return None


def _sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def available(model_id: str = MODEL_ID) -> bool:
    try:
        import onnxruntime  # noqa: F401
    except Exception:  # noqa: BLE001
        return False
    return model_path(model_id) is not None


def _session(threads: int = 2, model_id: str = MODEL_ID):
    p = model_path(model_id)
    if p is None:
        raise FileNotFoundError(f"appearance model file not installed (models/aesthetics/{MODELS[model_id]['file']})")
    key = str(p)
    if key not in _SESSION:
        if _sha256(p) != MODELS[model_id]["sha256"]:
            raise ValueError(f"appearance model checksum mismatch: {p}")
        import onnxruntime as ort
        so = ort.SessionOptions()
        so.intra_op_num_threads = threads
        so.inter_op_num_threads = 1
        _SESSION[key] = ort.InferenceSession(str(p), so, providers=["CPUExecutionProvider"])
    return _SESSION[key]


def aligned_crop(rgb: np.ndarray, lm: np.ndarray, iod_frac: float = LOOSE_IOD_FRAC, size: int = OUT_SIZE) -> np.ndarray:
    """Similarity-aligned crop: eye centres horizontal, eye-centre distance = iod_frac x size, eye midpoint at
    (0.5, 0.42) of the crop for the loose crop (0.36 for tighter crops)."""
    import cv2
    L = np.asarray(lm)[:, :2]
    er = L[[33, 133]].mean(0)
    el = L[[263, 362]].mean(0)
    eye_c = (er + el) / 2
    d = np.linalg.norm(el - er)
    ang = np.arctan2(el[1] - er[1], el[0] - er[0])
    s = iod_frac * size / d
    ty = 0.42 if iod_frac < 0.3 else 0.36
    c, si = np.cos(-ang) * s, np.sin(-ang) * s
    A = np.array([[c, -si, 0.0], [si, c, 0.0]])
    A[:, 2] = np.array([0.5 * size, ty * size]) - A[:, :2] @ eye_c
    return cv2.warpAffine(rgb, A, (size, size), flags=cv2.INTER_AREA if s < 1 else cv2.INTER_CUBIC,
                          borderMode=cv2.BORDER_REPLICATE)


def embed_crops(crops: np.ndarray, session=None, model_id: str = MODEL_ID) -> np.ndarray:
    """crops: (N,224,224,3) uint8 RGB -> (N,768) embedding (SigLIP pooled output, or DINOv2 [CLS, mean patch])."""
    cfg = MODELS[model_id]
    sess = session or _session(model_id=model_id)
    x = (crops.astype(np.float32) / 255.0 - np.array(cfg["mean"], np.float32)) / np.array(cfg["std"], np.float32)
    x = np.ascontiguousarray(np.transpose(x, (0, 3, 1, 2)))
    names = [o.name for o in sess.get_outputs()]
    res = dict(zip(names, sess.run(None, {sess.get_inputs()[0].name: x})))
    if cfg["pool"] == "pooler_output":
        return res["pooler_output"]
    h = res[names[0]]
    return np.concatenate([h[:, 0], h[:, 1:].mean(1)], 1)


def embed_face(rgb: np.ndarray, landmarks: np.ndarray, session=None, model_id: str = MODEL_ID) -> np.ndarray:
    """Embedding of one face: mean over the original and the horizontally flipped loose crop."""
    cr = aligned_crop(rgb, landmarks, LOOSE_IOD_FRAC)
    return embed_crops(np.stack([cr, cr[:, ::-1]]), session, model_id).mean(0)
