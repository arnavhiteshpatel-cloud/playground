"""Development-only face detection helper for quality/segment calibration and tests.

Uses aesthetica.detect.detect_faces when the core team's module provides it; otherwise falls back to calling the
MediaPipe Face Landmarker directly and packing the result into the contract FaceObservation type (no TTA:
landmark_sd = NaN, a single landmark sample). Not used by the production quality/segment code paths.
"""
from __future__ import annotations
import threading
import numpy as np

from aesthetica.types import FaceObservation, ImageInput
from aesthetica.paths import models_dir

_LOCK = threading.RLock()
_LM = None


def _landmarker():
    global _LM
    with _LOCK:
        if _LM is None:
            from mediapipe.tasks.python import vision, BaseOptions
            p = models_dir() / "face_landmarker.task"
            if not p.exists():
                p = models_dir() / "mediapipe" / "face_landmarker.task"
            opts = vision.FaceLandmarkerOptions(base_options=BaseOptions(model_asset_path=str(p)),
                                                output_face_blendshapes=True,
                                                output_facial_transformation_matrixes=True, num_faces=4,
                                                min_face_detection_confidence=0.3, min_face_presence_confidence=0.3)
            _LM = vision.FaceLandmarker.create_from_options(opts)
        return _LM


def detect(img: ImageInput | np.ndarray, input_id: str = "dev") -> list[FaceObservation]:
    if isinstance(img, np.ndarray):
        img = ImageInput(input_id=input_id, kind="image", source_path="", rgb=img)
    try:  # prefer the core implementation when available
        from aesthetica.detect import detect_faces  # type: ignore
        return detect_faces(img, tta=0)
    except Exception:
        pass
    import mediapipe as mp
    rgb = np.ascontiguousarray(img.rgb[..., :3])
    with _LOCK:
        res = _landmarker().detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb))
    H, W = rgb.shape[:2]
    faces = []
    for i, lms in enumerate(res.face_landmarks):
        L = np.array([[p.x * W, p.y * H, p.z * W] for p in lms], dtype=np.float64)
        bs = {c.category_name: float(c.score) for c in res.face_blendshapes[i]} if res.face_blendshapes else {}
        tr = np.array(res.facial_transformation_matrixes[i]) if res.facial_transformation_matrixes else None
        x0, y0 = L[:, 0].min(), L[:, 1].min()
        x1, y1 = L[:, 0].max(), L[:, 1].max()
        faces.append(FaceObservation(input_id=img.input_id, face_index=i, n_faces_in_image=len(res.face_landmarks),
                                     bbox=(float(x0), float(y0), float(x1), float(y1)), landmarks=L,
                                     landmark_sd=np.full((478, 2), np.nan), landmark_samples=L[None],
                                     visibility=np.ones(478), blendshapes=bs, mp_transform=tr))
    faces.sort(key=lambda f: -(f.bbox[2] - f.bbox[0]) * (f.bbox[3] - f.bbox[1]))
    for k, f in enumerate(faces):
        f.face_index = k
    return faces
