"""Face detection & landmarking (Core Engine): MediaPipe FaceLandmarker wrapper, two-pass refinement, TTA
landmark uncertainty, left/right symmetry permutation, self-occlusion visibility.

Entry point (ARCHITECTURE §8):
    detect_faces(img: ImageInput, tta: int = 8) -> list[FaceObservation]   # sorted by face size desc
"""
from .faces import detect_faces, estimate_visibility, DEFAULT_TTA  # noqa: F401
from .topology import SYMMETRY_PERM, TRIANGLES, CANONICAL_CM, mirror_landmarks, symmetry_diagnostics  # noqa: F401
