"""Result types of the lateral-view (profile) analysis."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

import numpy as np

from aesthetica.types import MeasurementResult, QualityIssue


@dataclass
class ProfileLandmark:
    id: str                         # g, n, prn, c, sn, ls, sto, li, sl, pg, gn, me, cer, nk, ear (approx. tragion)
    name: str
    xy: Optional[np.ndarray]        # image px (corner convention), None if not located
    sd_px: Optional[np.ndarray]     # (2,) localisation SD in image px (TTA scatter + extremum flatness, calibrated)
    sd_along_px: float              # SD along the contour (definition flatness) before calibration
    fidelity: str                   # good | approximate | poor | not_available   (see README for the basis)
    method: str
    on_silhouette: bool             # True: lies on the extracted occluding contour
    occluded_by: Optional[str] = None   # "hair" | "beard" | "clothing" | None
    reason: str = ""                # why it is missing / low fidelity

    def to_dict(self) -> dict:
        return {"id": self.id, "name": self.name,
                "xy": None if self.xy is None else [float(v) for v in self.xy],
                "sd_px": None if self.sd_px is None else [float(v) for v in self.sd_px],
                "sd_along_px": float(self.sd_along_px), "fidelity": self.fidelity, "method": self.method,
                "on_silhouette": self.on_silhouette, "occluded_by": self.occluded_by, "reason": self.reason}


@dataclass
class ProfileResult:
    input_id: str
    status: str                     # analyzed | partial | not_a_profile (no measurements) | failed (too small / no result)
    facing: Optional[str]           # "right" | "left" (direction the face points in the image) | None
    facing_confidence: float
    view: dict                      # {"lateral": bool, "yaw_offset_deg": est|None, "yaw_sd_deg", "evidence": {...}}
    head_pitch: dict                # {"deg": chin-down +, "sd", "source": "facial_line_prior"|..., "frame_source"}
    silhouette_px: np.ndarray       # (N,2) anterior profile contour, image px, vertex -> neck
    landmarks: dict                 # id -> ProfileLandmark
    measurements: list              # list[MeasurementResult]
    quality_issues: list            # list[QualityIssue]
    flags: dict                     # flag id -> {"value": bool|float, "evidence": {...}}
    scale: dict                     # {"mm_per_px": float|None, "source": ..., "known": bool}
    reasons: list = field(default_factory=list)       # global reasons (not measurable / refused)
    meta: dict = field(default_factory=dict)

    def measurement(self, mid: str) -> Optional[MeasurementResult]:
        for m in self.measurements:
            if m.id == mid:
                return m
        return None

    def to_dict(self) -> dict:
        def md(m: MeasurementResult):
            return {"id": m.id, "name": m.name, "region": m.region, "value": m.value, "unit": m.unit, "sd": m.sd,
                    "ci95": list(m.ci95) if m.ci95 else None, "status": m.status, "reliability": m.reliability,
                    "reasons": list(m.reasons), "per_input": list(m.per_input), "role": m.role}
        return {"input_id": self.input_id, "status": self.status, "facing": self.facing,
                "facing_confidence": self.facing_confidence, "view": self.view, "head_pitch": self.head_pitch,
                "silhouette_px": np.asarray(self.silhouette_px).round(2).tolist(),
                "landmarks": {k: v.to_dict() for k, v in self.landmarks.items()},
                "measurements": [md(m) for m in self.measurements],
                "quality_issues": [q.to_dict() if isinstance(q, QualityIssue) else q for q in self.quality_issues],
                "flags": self.flags, "scale": self.scale, "reasons": list(self.reasons), "meta": self.meta}
