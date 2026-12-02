"""Camera geometry (Core Engine): intrinsics (EXIF or prior), PnP head pose with focal search and uncertainty,
iris-based distance, perspective strength, frontal normalisation.

Entry points (ARCHITECTURE §8):
    estimate_camera_pose(img, face) -> CameraPose
    normalize_face(img, face, pose) -> NormalizedFace
"""
from .intrinsics import focal_prior, f35_to_fpx, fpx_to_f35, FocalPrior  # noqa: F401
from .pose import estimate_camera_pose, euler_from_R, R_from_euler, view_class  # noqa: F401
from .normalize import normalize_face, normalize_roll_2d, normalize_mp3d  # noqa: F401
