"""Shared helpers for the guidance stage: input normalisation, issue parsing, factor vocabulary."""
from __future__ import annotations

import math
import re
from typing import Any, Iterable, Optional

from ..jsonutil import to_jsonable

# ------------------------------------------------------------------------------------------------ factor vocabulary
# factor -> (priority class P0..P4 from ROBUSTNESS_SPEC_DRAFT e.2, sensitivity dimension in registry/measurements.yaml,
#            short label). P0 blocks all analysis, P1 corrupts geometry broadly, P2 specific regions, P3 skin/colour,
#            P4 cosmetic/protocol.
FACTORS = {
    "no_face": (0, None, "no usable face"),
    "unreadable": (0, None, "file could not be read"),
    "multiple_faces": (0, None, "several faces"),
    "resolution": (1, "resolution", "face too small in the image"),
    "blur": (1, "resolution", "blur"),
    "distance": (1, "perspective_distance", "camera distance / perspective"),
    "lens": (1, "perspective_distance", "lens choice"),
    "off_centre": (1, "lens_distortion", "face off-centre in a wide frame"),
    "edited": (1, "resolution", "edited / reshaped photo"),
    "yaw": (1, "yaw", "head turned"),
    "pitch": (1, "pitch", "camera height / head tilt"),
    "cropped": (2, "occlusion", "face cut off by the frame"),
    "smile": (2, "expression", "smile"),
    "open_mouth": (2, "expression", "mouth open"),
    "eyes_closed": (2, "expression", "eyes closed"),
    "squint": (2, "expression", "squint / partly closed eyes"),
    "brow": (2, "expression", "raised or lowered brows"),
    "gaze": (2, "expression", "gaze away from the lens"),
    "asymmetric_expression": (2, "expression", "one-sided expression"),
    "lips": (2, "expression", "pursed lips"),
    "hair": (2, "occlusion", "hair covering the face"),
    "glasses": (2, "occlusion", "glasses"),
    "object": (2, "occlusion", "hand / object in front of the face"),
    "facial_hair": (4, "occlusion", "facial hair over the jaw outline"),
    "ears": (4, "occlusion", "ears hidden"),
    "backlit": (2, "lighting", "backlight"),
    "exposure": (2, "lighting", "exposure"),
    "light_harsh": (3, "lighting", "harsh / one-sided light"),
    "light_overhead": (3, "lighting", "overhead light"),
    "light_below": (3, "lighting", "light from below"),
    "light_under_eye": (3, "lighting", "under-eye shadow"),
    "specular": (3, "lighting", "shine / specular highlights"),
    "colour_cast": (3, "lighting", "colour cast"),
    "colour_processing": (3, "lighting", "colour processing"),
    "compression": (3, "resolution", "compressed / re-shared file"),
    "noise": (3, "resolution", "image noise"),
    "filter": (3, "resolution", "beauty filter / retouching"),
    "resolution_texture": (3, "resolution", "too little detail for skin texture"),
    "intrinsics": (4, "perspective_distance", "lens information missing"),
    "roll": (4, "roll", "head tilted sideways"),
    # analysis-level
    "view_profile": (2, None, "profile view missing"),
    "view_oblique": (3, None, "three-quarter view missing"),
    "view_frontal": (0, None, "frontal view missing"),
    "smile_photo": (4, "expression", "smiling photo missing"),
    "video": (4, None, "video for averaging"),
    "protocol": (4, None, "standard setup"),
}

ISSUE_FACTOR_EXACT = {
    "pose.yaw": "yaw", "pose.pitch": "pitch", "pose.roll": "roll", "camera.close_distance": "distance",
    "view.no_profile": "view_profile", "view.profile_not_visible": "view_profile",
    "light.harsh": "light_harsh", "light.harsh_side": "light_harsh", "light.overhead": "light_overhead",
    "light.from_below": "light_below", "light.backlit": "backlit", "light.colour_cast": "colour_cast",
    "light.specular": "specular", "light.under_eye_shadow": "light_under_eye",
    "expression.smile": "smile", "expression.broad_smile": "smile", "expression.open_mouth": "open_mouth",
    "expression.eyes_closed": "eyes_closed", "expression.squint": "squint", "expression.brow_raise": "brow",
    "expression.frown": "brow", "expression.gaze_off": "gaze", "expression.asymmetric": "asymmetric_expression",
    "expression.lips_pursed": "lips",
    "occlusion.beard": "facial_hair", "occlusion.moustache": "facial_hair", "occlusion.facial_hair": "facial_hair",
    "occlusion.glasses": "glasses", "occlusion.sunglasses": "glasses", "occlusion.ears": "ears",
    "framing.tight": "cropped", "framing.multiple_faces": "multiple_faces", "face.not_detected": "no_face",
    "integrity.blur": "blur", "integrity.motion_blur": "blur", "landmarks.reduced_precision": "resolution",
    "integrity.landmark_precision": "resolution", "resolution.low": "resolution", "resolution.low_texture": "resolution_texture",
    "integrity.noise": "noise", "integrity.jpeg_compression": "compression", "integrity.compression": "compression",
    "integrity.recompression": "compression", "integrity.screenshot": "compression", "integrity.upscaled": "compression",
    "integrity.upscaling": "compression", "integrity.beauty_app_metadata": "filter", "integrity.skin_smoothing": "filter",
    "integrity.retouch": "filter", "integrity.edited_metadata": "edited", "integrity.edited": "edited",
    "integrity.warp": "edited", "colour.oversaturated": "colour_processing", "colour.desaturated": "colour_processing",
    "colour.saturation": "colour_processing", "colour.grayscale": "colour_processing",
}
ISSUE_FACTOR_PREFIX = [("occlusion.hair", "hair"), ("occlusion.object", "object"), ("occlusion.cropped", "cropped"),
                       ("occlusion.self", "yaw"), ("exposure.", "exposure"), ("expression.", "asymmetric_expression"),
                       ("light.", "light_harsh"), ("integrity.", "compression"), ("colour.", "colour_processing")]

DETECTION_P = {"measured": 1.0, "reliable_detection": 0.85, "suspected": 0.5}
LEVEL_W = {"high": 1.0, "medium": 0.6, "low": 0.2}
ROLE_W = {"scored": 1.0, "descriptive": 0.8, "community": 0.6}
SEVERITY_RANK = {"info": 0, "minor": 1, "moderate": 2, "major": 3, "critical": 4}

# reasons of not_measurable that no retake can fix (engine/model limitations) -> excluded from benefits
ENGINE_LIMIT_PATTERNS = ("upstream metric", "no ear landmarks", "no population reference", "no validated population",
                         "requires teeth", "requires dentition", "landmark 'tr' not available", "internal error",
                         "sex is never inferred", "requires upstream hairline", "not computable",
                         "absolute scale unavailable", "formula returned a non-finite")


def factor_for_issue(issue_id: str, issue_type: str = "") -> Optional[str]:
    for key in (issue_id, issue_type):
        if key in ISSUE_FACTOR_EXACT:
            return ISSUE_FACTOR_EXACT[key]
    for key in (issue_id, issue_type):
        for pre, f in ISSUE_FACTOR_PREFIX:
            if key and key.startswith(pre):
                return f
    return None


def as_dict(o: Any) -> Any:
    """Deep JSON-able copy (dataclasses such as QualityIssue -> dict, numpy -> lists)."""
    return to_jsonable(o)


def get(d: Any, *path, default=None):
    cur = d
    for k in path:
        if cur is None:
            return default
        if isinstance(cur, dict):
            cur = cur.get(k)
        else:
            cur = getattr(cur, k, None)
    return default if cur is None else cur


def finite(x) -> Optional[float]:
    try:
        f = float(x)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


_REASON_RX = re.compile(r"([A-Za-z_]+\.[A-Za-z0-9_.]+) \((measured|reliable_detection|suspected), -([0-9.]+)\)")


def region_penalties(inp: dict) -> dict:
    """{issue_id: {region: penalty}} parsed from the quality report's region_reliability reasons
    (format '<issue_id> (<detection>, -<penalty>): <impact>'). Falls back to {} when not parseable."""
    out: dict = {}
    rr = inp.get("region_reliability") or {}
    for region, entry in rr.items():
        for reason in (get(entry, "reasons") or []):
            m = _REASON_RX.match(str(reason))
            if m:
                out.setdefault(m.group(1), {})[region] = float(m.group(3))
    # quality team's proposed contract addition: explicit penalties (used when present)
    q = inp.get("quality") or {}
    for iid, pen in (q.get("region_penalties") or {}).items():
        if isinstance(pen, dict):
            out[iid] = {k: float(v) for k, v in pen.items()}
    return out


def issues_of(inp: dict) -> list[dict]:
    return [as_dict(i) for i in (get(inp, "quality", "issues") or [])]


def metric(inp: dict, detector: str, key: str, default=None):
    v = get(inp, "quality", "metrics", detector, "values", key)
    return default if v is None else v


def round_to(x: float, step: float) -> float:
    return step * round(float(x) / step)


def fmt_m(d: float) -> str:
    """Distance phrase rounded to 10 cm steps (spec e.1 rule 4)."""
    if d < 1.0:
        return f"{int(round_to(d * 100, 10))} cm"
    return f"{round_to(d, 0.1):.1f} m"


def uniq(seq: Iterable) -> list:
    return list(dict.fromkeys(x for x in seq if x is not None))
