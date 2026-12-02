"""Holistic appearance features: image embedding of a landmark-aligned face crop, run with onnxruntime (CPU by
default; Core ML on Apple Silicon only after a per-machine equivalence + speed calibration, see aesthetica/perf.py).  Identical crop/pre-processing to the methodology experiments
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


_STATIC_BATCH: dict = {}        # id(session) -> fixed batch size (Core ML sessions are built with static shapes)
SESSION_INFO: dict = {}         # model path -> {"provider", "config", "reason", "load_s"} (diagnostics/benchmark)


def _session(threads: int | None = None, model_id: str = MODEL_ID):
    """Cached onnxruntime session. Threads follow aesthetica.perf.thread_plan (explicit ``threads`` wins).
    Execution provider: CPU, or Core ML on macOS arm64 only when this machine's calibration record says it
    reproduces the CPU embeddings and is faster (aesthetica.perf.providers_for); Core ML failures fall back to CPU."""
    p = model_path(model_id)
    if p is None:
        raise FileNotFoundError(f"appearance model file not installed (models/aesthetics/{MODELS[model_id]['file']})")
    key = str(p)
    if key not in _SESSION:
        import time as _time
        if _sha256(p) != MODELS[model_id]["sha256"]:
            raise ValueError(f"appearance model checksum mismatch: {p}")
        import onnxruntime as ort
        from .. import perf
        t0 = _time.perf_counter()
        providers, info = perf.providers_for(model_id, MODELS[model_id]["sha256"])
        sess = None
        if info["provider"] == "CoreMLExecutionProvider":
            static = {"batch_size": 2, "num_channels": 3, "height": OUT_SIZE, "width": OUT_SIZE}
            try:
                sess = ort.InferenceSession(str(p), perf.session_options(threads, static_shapes=static),
                                            providers=providers)
                _STATIC_BATCH[id(sess)] = 2
            except Exception as e:  # noqa: BLE001 - Core ML is an optimisation, never a requirement
                info = dict(info, provider="CPUExecutionProvider", reason=f"Core ML session failed ({type(e).__name__}); CPU")
                sess = None
        if sess is None:
            sess = ort.InferenceSession(str(p), perf.session_options(threads), providers=["CPUExecutionProvider"])
        info["load_s"] = round(_time.perf_counter() - t0, 3)
        info["providers"] = sess.get_providers()
        SESSION_INFO[key] = info
        _SESSION[key] = sess
    return _SESSION[key]


def _affine(lm: np.ndarray, iod_frac: float, size: int) -> np.ndarray:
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
    return A


def aligned_crop(rgb: np.ndarray, lm: np.ndarray, iod_frac: float = LOOSE_IOD_FRAC, size: int = OUT_SIZE) -> np.ndarray:
    """Similarity-aligned crop: eye centres horizontal, eye-centre distance = iod_frac x size, eye midpoint at
    (0.5, 0.42) of the crop for the loose crop (0.36 for tighter crops)."""
    import cv2
    A = _affine(lm, iod_frac, size)
    s = float(np.hypot(A[0, 0], A[0, 1]))
    return cv2.warpAffine(rgb, A, (size, size), flags=cv2.INTER_AREA if s < 1 else cv2.INTER_CUBIC,
                          borderMode=cv2.BORDER_REPLICATE)


# ---------------------------------------------------------------------------------------------- exposure normalisation
# Adversarial audit / validation v2: darkening a photo raised the appearance score.  'expnorm_v1' rescales the crop
# in LINEAR light by a single gain so that the median luminance of the cheek + forehead skin equals TARGET_SKIN_Y
# (the median over the reference photos).  This removes exposure AND skin lightness as cues (skin tone is never a
# scoring input); hue, texture and shape are unchanged.
TARGET_SKIN_Y = 0.40            # linear luminance: median cheek+forehead skin over the 200 reference photos (London 0.31, 3DSK 0.50)
GAIN_LIMITS = (0.2, 8.0)


def _srgb_to_lin(x):
    return np.where(x <= 0.04045, x / 12.92, ((x + 0.055) / 1.055) ** 2.4)


def _lin_to_srgb(x):
    x = np.clip(x, 0.0, 1.0)
    return np.where(x <= 0.0031308, 12.92 * x, 1.055 * np.power(x, 1 / 2.4) - 0.055)


def skin_mask_in_crop(lm: np.ndarray, iod_frac: float = LOOSE_IOD_FRAC, size: int = OUT_SIZE) -> np.ndarray:
    import cv2
    from ..segment.regions import REGION_POLYGONS
    A = _affine(lm, iod_frac, size)
    P = np.asarray(lm)[:, :2] @ A[:, :2].T + A[:, 2]
    m = np.zeros((size, size), np.uint8)
    for name in ("cheek_r", "cheek_l", "forehead"):
        cv2.fillPoly(m, [np.round(P[REGION_POLYGONS[name]]).astype(np.int32)], 1)
    return cv2.erode(m, np.ones((3, 3), np.uint8)).astype(bool)


def skin_luminance(crop: np.ndarray, mask: np.ndarray) -> float:
    lin = _srgb_to_lin(crop.astype(np.float64) / 255.0)
    Y = lin @ np.array([0.2126, 0.7152, 0.0722])
    v = Y[mask] if mask.sum() > 50 else Y[Y.shape[0] // 3: 2 * Y.shape[0] // 3, Y.shape[1] // 3: 2 * Y.shape[1] // 3].ravel()
    return float(np.median(v))


def exposure_normalise(crop: np.ndarray, lm: np.ndarray, target: float = TARGET_SKIN_Y) -> tuple[np.ndarray, float]:
    mask = skin_mask_in_crop(lm)
    y = skin_luminance(crop, mask)
    g = float(np.clip(target / max(y, 1e-4), *GAIN_LIMITS))
    lin = _srgb_to_lin(crop.astype(np.float64) / 255.0) * g
    return (np.round(_lin_to_srgb(lin) * 255.0)).astype(np.uint8), g


def embed_crops(crops: np.ndarray, session=None, model_id: str = MODEL_ID) -> np.ndarray:
    """crops: (N,224,224,3) uint8 RGB -> (N,768) embedding (SigLIP pooled output, or DINOv2 [CLS, mean patch])."""
    cfg = MODELS[model_id]
    sess = session or _session(model_id=model_id)
    x = (crops.astype(np.float32) / 255.0 - np.array(cfg["mean"], np.float32)) / np.array(cfg["std"], np.float32)
    x = np.ascontiguousarray(np.transpose(x, (0, 3, 1, 2)))
    names = [o.name for o in sess.get_outputs()]
    nb = _STATIC_BATCH.get(id(sess))
    if nb and x.shape[0] != nb:          # static-shape (Core ML) session: run in chunks of nb, pad the last one
        parts = []
        for i in range(0, x.shape[0], nb):
            xb = x[i:i + nb]
            k = xb.shape[0]
            if k < nb:
                xb = np.concatenate([xb, np.repeat(xb[-1:], nb - k, 0)], 0)
            parts.append([o[:k] for o in sess.run(None, {sess.get_inputs()[0].name: xb})])
        res = dict(zip(names, [np.concatenate([p[j] for p in parts], 0) for j in range(len(names))]))
    else:
        res = dict(zip(names, sess.run(None, {sess.get_inputs()[0].name: x})))
    if cfg["pool"] == "pooler_output":
        return res["pooler_output"]
    h = res[names[0]]
    return np.concatenate([h[:, 0], h[:, 1:].mean(1)], 1)


PREPROC = "plain"                 # "plain" | "expnorm_v1" (set from the params file by assess/input_features)


def embed_face(rgb: np.ndarray, landmarks: np.ndarray, session=None, model_id: str = MODEL_ID,
               preproc: str | None = None) -> np.ndarray:
    """Embedding of one face: mean over the original and the horizontally flipped loose crop (optionally
    exposure-normalised, see exposure_normalise)."""
    cr = aligned_crop(rgb, landmarks, LOOSE_IOD_FRAC)
    if (preproc or PREPROC) == "expnorm_v1":
        cr, _ = exposure_normalise(cr, landmarks)
    return embed_crops(np.stack([cr, cr[:, ::-1]]), session, model_id).mean(0)
