"""Core in-memory data types shared by all engine modules (see docs/ARCHITECTURE.md §3).

Coordinates are original-image pixels after EXIF orientation (x right, y down) unless stated.
"""
from __future__ import annotations
from dataclasses import dataclass, field
from typing import Any, Optional
import numpy as np

REGIONS = ("overall", "upper_face", "forehead", "hairline", "temples", "brows", "eyes", "periorbital",
           "midface", "cheekbones", "nose", "philtrum", "lips", "mouth", "chin", "jaw", "lower_face",
           "profile", "skin", "hair", "facial_hair", "ears", "neck", "smile")

SEVERITIES = ("info", "minor", "moderate", "major", "critical")
DETECTION_KINDS = ("measured", "reliable_detection", "suspected")
EVIDENCE_CLASSES = {1: "directly measurable characteristic", 2: "statistically supported association",
                    3: "subjective/variable preference", 4: "community-specific convention",
                    5: "speculative/unsupported/contradicted"}


@dataclass
class ImageInput:
    input_id: str
    kind: str                      # "image" | "video_frame"
    source_path: str
    rgb: np.ndarray                # HxWx3 uint8, EXIF orientation applied
    exif: dict = field(default_factory=dict)
    frame_index: Optional[int] = None
    timestamp_s: Optional[float] = None

    @property
    def height(self) -> int: return int(self.rgb.shape[0])
    @property
    def width(self) -> int: return int(self.rgb.shape[1])


@dataclass
class FaceObservation:
    input_id: str
    face_index: int
    n_faces_in_image: int
    bbox: tuple                    # (x0, y0, x1, y1) px
    landmarks: np.ndarray          # (478,3) x,y px; z relative depth in px scale (smaller = closer to camera)
    landmark_sd: np.ndarray        # (478,2) px localisation SD (TTA)
    landmark_samples: np.ndarray   # (K,478,3)
    visibility: np.ndarray         # (478,) 0..1
    blendshapes: dict              # name -> 0..1
    mp_transform: Optional[np.ndarray] = None  # 4x4
    meta: dict = field(default_factory=dict)   # (added by Core Engine) detection diagnostics: passes, crops, blendshape SD, flags


@dataclass
class CameraPose:
    f_px: float
    f_px_sd: float
    f35: Optional[float]
    f35_source: str                # "exif" | "prior" | "fit"
    cx: float
    cy: float
    yaw: float                     # degrees; sign convention documented in geometry/pose.py
    pitch: float
    roll: float
    pose_sd: tuple
    distance_m: dict               # {"est","lo","hi","method"}
    perspective_strength: dict     # {"depth_to_distance","lo","hi","nose_magnification_pct"}
    view_class: str                # frontal | near_frontal | oblique | profile
    reprojection_rmse_px: float
    R: Optional[np.ndarray] = None  # 3x3 head->camera rotation
    t: Optional[np.ndarray] = None  # 3 translation (model units)
    meta: dict = field(default_factory=dict)   # (added by Core Engine) focal posterior, shape model, iris diagnostics


@dataclass
class NormalizedFace:
    landmarks_frontal: np.ndarray  # (478,3) frontal, perspective removed
    samples: np.ndarray            # (K,478,3)
    scale_known: bool
    units: str                     # "mm" | "ipd"
    method: str
    validated: bool = False
    meta: dict = field(default_factory=dict)   # (added by Core Engine) unit definition, MC settings, diagnostics


@dataclass
class QualityIssue:
    id: str
    type: str
    severity: str
    detection: str
    evidence: dict
    affected_regions: list
    affected_measurements: list
    correction: dict = field(default_factory=lambda: {"performed": False, "method": None, "validated": False, "residual_note": ""})
    impact: str = ""
    region_penalties: dict = field(default_factory=dict)   # {region: 0..1}; region score = prod(1 - penalty)

    def to_dict(self) -> dict[str, Any]:
        return dict(self.__dict__)


@dataclass
class MeasurementResult:
    id: str
    name: str
    region: str
    value: Optional[float]
    unit: str
    sd: Optional[float]
    ci95: Optional[tuple]
    status: str                    # measured | corrected | estimated | not_measurable
    reliability: str               # high | moderate | low | unavailable
    reasons: list = field(default_factory=list)
    per_input: list = field(default_factory=list)
    role: str = "descriptive"      # scored | descriptive | community
    manual_override: bool = False
    geometry: Optional[dict] = None  # (added by Measurement team, coordinator request) what to draw for this measurement on
    #   the primary input: {type, input_id, frame:"image_px", points:[[x,y]..], point_ids, segments:[[i,j]..],
    #   angle_vertex, labels, reference?} - see aesthetica/measure/geometry_draw.py
    attenuated: bool = False         # (Measurement team, coordinator request; validation v2 landmark gain) MediaPipe
    attenuation: Optional[dict] = None  # under-represents individual differences: {policy not_graded|widen, gain,
    #   gain_ci95, population_center, interpretation_ci95, deviation_factor, note} - see aesthetica/measure/README.md
