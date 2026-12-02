"""Registry-driven facial measurements (Team 3).

Entry points (docs/ARCHITECTURE.md section 8):
    compute_all(img, face, pose, normalized, quality_report) -> list[MeasurementResult]
    compute_from_landmarks(measure_id, landmarks, frame="frontal"|"image") -> float | np.ndarray

Methodology data: registry/measurements.yaml and registry/landmark_map.yaml.
"""
from .compute import compute_all, compute_from_landmarks, estimate_pose_from_landmarks, pose_from_mp_transform, result_to_dict
from .registry import load_registry, measurement_specs, get_spec, validate_registry, RegistryError
from .landmarks import FaceFrame, load_landmark_map, LandmarkUnavailable
from .profile_merge import merge_profile_measurements, profile_fusion_input

__all__ = ["compute_all", "compute_from_landmarks", "estimate_pose_from_landmarks", "pose_from_mp_transform", "result_to_dict",
           "load_registry", "measurement_specs", "get_spec", "validate_registry", "RegistryError",
           "FaceFrame", "load_landmark_map", "LandmarkUnavailable", "merge_profile_measurements", "profile_fusion_input"]
