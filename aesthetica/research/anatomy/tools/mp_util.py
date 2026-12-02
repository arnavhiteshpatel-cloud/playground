"""Research helper (Team 3): MediaPipe Face Landmarker wrapper + simple TTA for anatomy/measurement experiments.

Not part of the engine (core-engine team owns aesthetica.detect). Used only by research/anatomy/tools scripts.
"""
from __future__ import annotations
import numpy as np, cv2
from pathlib import Path
import mediapipe as mp
from mediapipe.tasks import python as mp_python
from mediapipe.tasks.python import vision

MODEL = Path(__file__).resolve().parents[3] / "models" / "face_landmarker.task"
_LM = None


def landmarker():
    global _LM
    if _LM is None:
        opts = vision.FaceLandmarkerOptions(
            base_options=mp_python.BaseOptions(model_asset_path=str(MODEL)),
            running_mode=vision.RunningMode.IMAGE, num_faces=2,
            output_face_blendshapes=True, output_facial_transformation_matrixes=True,
            min_face_detection_confidence=0.3, min_face_presence_confidence=0.3)
        _LM = vision.FaceLandmarker.create_from_options(opts)
    return _LM


def detect(rgb: np.ndarray):
    """rgb HxWx3 uint8 -> dict(landmarks (478,3) px [z scaled by width], blendshapes, transform) or None."""
    h, w = rgb.shape[:2]
    res = landmarker().detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=np.ascontiguousarray(rgb)))
    if not res.face_landmarks:
        return None
    # largest face
    best, area = 0, -1
    for i, f in enumerate(res.face_landmarks):
        xs = [p.x for p in f]; ys = [p.y for p in f]
        a = (max(xs) - min(xs)) * (max(ys) - min(ys))
        if a > area:
            best, area = i, a
    f = res.face_landmarks[best]
    L = np.array([[p.x * w, p.y * h, p.z * w] for p in f], dtype=np.float64)
    bs = {c.category_name: float(c.score) for c in res.face_blendshapes[best]} if res.face_blendshapes else {}
    T = np.array(res.facial_transformation_matrixes[best]) if res.facial_transformation_matrixes else None
    return {"landmarks": L, "blendshapes": bs, "transform": T}


def tta(rgb: np.ndarray, k: int = 8, seed: int = 0, max_rot=3.0, max_scale=0.04, max_shift=0.02):
    """Random similarity-transform TTA. Returns (K,478,3) samples in original px (sample 0 = identity)."""
    rng = np.random.default_rng(seed)
    h, w = rgb.shape[:2]
    out = []
    for i in range(k):
        if i == 0:
            ang, sc, tx, ty = 0.0, 1.0, 0.0, 0.0
        else:
            ang = rng.uniform(-max_rot, max_rot); sc = 1 + rng.uniform(-max_scale, max_scale)
            tx = rng.uniform(-max_shift, max_shift) * w; ty = rng.uniform(-max_shift, max_shift) * h
        M = cv2.getRotationMatrix2D((w / 2, h / 2), ang, sc); M[:, 2] += (tx, ty)
        warped = cv2.warpAffine(rgb, M, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
        d = detect(warped)
        if d is None:
            continue
        L = d["landmarks"].copy()
        Mi = cv2.invertAffineTransform(M)
        xy = L[:, :2] @ Mi[:, :2].T + Mi[:, 2]
        L[:, :2] = xy; L[:, 2] = L[:, 2] / sc
        out.append(L)
    return np.stack(out) if out else None


def load_rgb(path):
    bgr = cv2.imread(str(path), cv2.IMREAD_COLOR)
    return cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
