"""Independent MediaPipe Face Landmarker runner for the validation harness (NOT the engine's wrapper).

IMAGE running mode, num_faces=2 (so multi-face false positives are visible), default confidences 0.5.
Landmarks are returned in corner-convention pixels: (x_norm * W, y_norm * H).
"""
from __future__ import annotations

import hashlib
from pathlib import Path

import numpy as np

MODEL = Path(__file__).resolve().parents[2] / "models" / "face_landmarker.task"


def model_sha256() -> str:
    return hashlib.sha256(MODEL.read_bytes()).hexdigest()


class MPLandmarker:
    def __init__(self, num_faces: int = 2, min_det: float = 0.5, min_presence: float = 0.5, min_track: float = 0.5,
                 blendshapes: bool = False):
        import mediapipe as mp
        from mediapipe.tasks import python as mpp
        from mediapipe.tasks.python import vision
        self.mp = mp
        opts = vision.FaceLandmarkerOptions(
            base_options=mpp.BaseOptions(model_asset_path=str(MODEL)),
            running_mode=vision.RunningMode.IMAGE, num_faces=num_faces,
            min_face_detection_confidence=min_det, min_face_presence_confidence=min_presence,
            min_tracking_confidence=min_track, output_face_blendshapes=blendshapes,
            output_facial_transformation_matrixes=True)
        self.lm = vision.FaceLandmarker.create_from_options(opts)

    def detect(self, rgb: np.ndarray) -> dict:
        """rgb: HxWx3 uint8. Returns {'n_faces', 'faces': [{'lm': (478,3) px (z scaled by W), 'transform': 4x4}]}
        faces sorted by bbox area (largest first)."""
        H, W = rgb.shape[:2]
        img = self.mp.Image(image_format=self.mp.ImageFormat.SRGB, data=np.ascontiguousarray(rgb))
        res = self.lm.detect(img)
        faces = []
        for i, lms in enumerate(res.face_landmarks):
            a = np.array([[p.x * W, p.y * H, p.z * W] for p in lms], dtype=np.float64)
            T = np.array(res.facial_transformation_matrixes[i]) if res.facial_transformation_matrixes else None
            bs = None
            if res.face_blendshapes:
                bs = {c.category_name: float(c.score) for c in res.face_blendshapes[i]}
            faces.append({"lm": a, "transform": T, "blendshapes": bs})
        faces.sort(key=lambda f: -np.prod(f["lm"][:, :2].max(0) - f["lm"][:, :2].min(0)))
        return {"n_faces": len(faces), "faces": faces}

    def close(self):
        self.lm.close()

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()


def read_rgb(path) -> np.ndarray:
    import cv2
    bgr = cv2.imread(str(path), cv2.IMREAD_COLOR)
    if bgr is None:
        raise FileNotFoundError(path)
    return cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
