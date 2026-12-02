"""Educational geometry visualisation: small, bounded, landmark-driven smooth warps of facial proportions.

Every output is labelled "Educational visualisation - not a prediction of any treatment" and is a 2D image warp
of the photo (no 3D surgery model): soft tissue, lighting and shadows are only moved, never re-simulated.

Features (``feature``, ``amount`` = relative change of the named distance, bounded):
  jaw_width        bigonial width (jaw-angle contour points moved laterally, chin/menton anchored)      +-8 %
  face_width       facial width at the cheekbones/temples (face-oval points moved laterally)          +-6 %
  nose_width       alar width (ala/nostril points moved laterally about the nasal midline)           +-10 %
  lip_fullness     vermilion heights (outer lip contour moved away from the closed inner contour)    +-25 %
  eye_spacing      intercanthal distance (each eye region translated laterally, iris included)        +-6 %
  chin_projection  frontal approximation: chin height (menton region moved down/up, lips anchored)   +-10 %
The app may instead pass ``measurement_id`` (registry/measurements.yaml) + ``relative_change``; the id is mapped
to the closest feature (with sign for inverse ratios such as facial_index). Values outside the bound raise an
error (never silently clamped). The displacement field is a normalised Gaussian-kernel interpolation with
anchored landmarks (eyes, nose, mouth corners ... depending on the feature) - see ``warp.py``.
"""
from __future__ import annotations

import numpy as np

from .errors import SimulationParamError
from .params import Param

FEATURES = {"jaw_width": 0.08, "face_width": 0.06, "nose_width": 0.10, "lip_fullness": 0.25, "eye_spacing": 0.06,
            "chin_projection": 0.10}

# measurement id -> (feature, sign)
MEASUREMENT_MAP = {
    "bigonial_width_mm": ("jaw_width", 1), "bigonial_bizygomatic_ratio": ("jaw_width", 1),
    "jaw_contour_angle_frontal_deg": ("jaw_width", 1),
    "face_width_mm": ("face_width", 1), "fwhr": ("face_width", 1), "face_width_level": ("face_width", 1),
    "facial_index": ("face_width", -1), "bitemporal_bizygomatic_ratio": ("face_width", 1),
    "nasal_width_mm": ("nose_width", 1), "nasal_index": ("nose_width", 1),
    "nose_width_to_intercanthal_ratio": ("nose_width", 1), "nose_to_mouth_width_ratio": ("nose_width", 1),
    "nose_to_face_width_ratio": ("nose_width", 1),
    "upper_vermilion_height_mm": ("lip_fullness", 1), "lower_vermilion_height_mm": ("lip_fullness", 1),
    "lip_height_ratio": ("lip_fullness", 1), "lip_fullness_ratio": ("lip_fullness", 1),
    "intercanthal_width_mm": ("eye_spacing", 1), "intercanthal_index": ("eye_spacing", 1),
    "eye_separation_ratio": ("eye_spacing", 1), "interpupillary_distance_mm": ("eye_spacing", 1),
    "eye_width_to_intercanthal_ratio": ("eye_spacing", -1),
    "chin_height_mm": ("chin_projection", 1), "chin_height_proportion": ("chin_projection", 1),
    "chin_philtrum_ratio": ("chin_projection", 1), "lower_third_lip_chin_ratio": ("chin_projection", 1),
}

SPECS = (
    Param("feature", "enum", None, choices=tuple(FEATURES), nullable=True,
          choice_aliases={"jaw": "jaw_width", "nose": "nose_width", "lips": "lip_fullness", "chin": "chin_projection",
                          "eyes": "eye_spacing", "face": "face_width", "chin_height": "chin_projection"}),
    Param("amount", "float", None, -0.25, 0.25, nullable=True, aliases=("relative_change",),
          help="Relative change of the feature's distance (bounded per feature, see docs)."),
    Param("measurement_id", "str", None, nullable=True, help="Alternative to feature (mapped, see module docs)."),
)

EYE_R = [33, 246, 161, 160, 159, 158, 157, 173, 133, 155, 154, 153, 145, 144, 163, 7, 468, 469, 470, 471, 472]
EYE_L = [263, 466, 388, 387, 386, 385, 384, 398, 362, 382, 381, 380, 374, 373, 390, 249, 473, 474, 475, 476, 477]
PERI_R = [130, 25, 110, 24, 23, 22, 26, 112, 243, 190, 56, 28, 27, 29, 30, 247, 226, 31, 228, 229, 230, 231, 232]
INNER_LIP = [78, 191, 80, 81, 82, 13, 312, 311, 310, 415, 308, 324, 318, 402, 317, 14, 87, 178, 88, 95]


def _sym(idx):
    from ..detect.topology import SYMMETRY_PERM
    return [int(SYMMETRY_PERM[i]) for i in idx]


def resolve(p: dict) -> tuple[str, float, list[str]]:
    notes = []
    feat, amt = p["feature"], p["amount"]
    if p["measurement_id"] is not None:
        mid = p["measurement_id"]
        if mid not in MEASUREMENT_MAP:
            raise SimulationParamError(
                f"geometry_warp: measurement '{mid}' has no educational visualisation. Supported measurements: "
                f"{', '.join(sorted(MEASUREMENT_MAP))}; or pass feature = {', '.join(FEATURES)}",
                kind="geometry_warp", param="measurement_id", valid=sorted(MEASUREMENT_MAP))
        f2, sign = MEASUREMENT_MAP[mid]
        if feat is not None and feat != f2:
            raise SimulationParamError(f"geometry_warp: measurement '{mid}' maps to '{f2}', not '{feat}'",
                                       kind="geometry_warp", param="feature")
        feat = f2
        if amt is not None:
            amt = sign * amt
        notes.append(f"Measurement '{mid}' is visualised as '{f2.replace('_', ' ')}'"
                     + (" (inverse ratio: sign flipped)" if sign < 0 else "") + ".")
    if feat is None:
        raise SimulationParamError(f"geometry_warp: give 'feature' ({', '.join(FEATURES)}) or 'measurement_id'",
                                   kind="geometry_warp", param="feature", valid=list(FEATURES))
    if amt is None:
        raise SimulationParamError("geometry_warp: give 'amount' (relative change, e.g. 0.05 = +5 %)",
                                   kind="geometry_warp", param="amount")
    lim = FEATURES[feat]
    if abs(amt) > lim + 1e-9:
        raise SimulationParamError(f"geometry_warp: {feat} change {amt:+.3f} exceeds the educational bound "
                                   f"+-{lim:.2f} (larger changes are not shown)", kind="geometry_warp",
                                   param="amount", valid=[-lim, lim])
    if feat == "chin_projection":
        notes.append("Chin projection is a profile feature; in a frontal photo it is approximated by chin height.")
    return feat, float(amt), notes


def controls(P: np.ndarray, feat: str, amt: float, up: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray, float]:
    """Control points, displacements, anchors and kernel sigma (px) for a feature."""
    right = np.array([-up[1], up[0]])
    if np.dot(right, P[454] - P[234]) < 0:
        right = -right
    mid = P[[168, 6, 197, 195, 5, 4, 1, 2, 0, 17, 152]].mean(0)
    face_h = float(np.linalg.norm(P[10] - P[152]))

    def lateral(idx_r, wts, half_width):
        c, d = [], []
        for side, idx in ((-1, idx_r), (1, _sym(idx_r))):
            for i, wgt in zip(idx, wts):
                s = np.sign((P[i] - mid) @ right) or side
                c.append(P[i])
                d.append(right * s * amt * half_width * wgt)
        return c, d

    if feat == "jaw_width":
        idx = [172, 136, 58, 150, 132, 149, 138, 135, 215]
        wts = [1.0, 0.9, 0.8, 0.6, 0.4, 0.3, 0.6, 0.6, 0.5]
        half = float(np.linalg.norm(P[172] - P[397])) / 2
        c, d = lateral(idx, wts, half)
        anchors = [P[i] for i in [152, 175, 199, 61, 291, 1, 4, 33, 263, 133, 362, 234, 454, 127, 356, 17, 0]]
        sig = 0.07 * face_h
    elif feat == "face_width":
        idx = [234, 93, 127, 132, 162, 58, 137, 227, 123]
        wts = [1.0, 0.95, 0.85, 0.75, 0.6, 0.5, 0.8, 0.7, 0.5]
        half = float(np.linalg.norm(P[234] - P[454])) / 2
        c, d = lateral(idx, wts, half)
        anchors = [P[i] for i in [1, 4, 2, 0, 17, 152, 61, 291, 168, 10, 133, 362]]
        sig = 0.09 * face_h
    elif feat == "nose_width":
        idx = [129, 49, 64, 48, 98, 102, 219, 115, 220, 59, 240, 235]
        wts = [1.0, 1.0, 1.0, 0.6, 0.7, 0.8, 0.7, 0.6, 0.5, 0.5, 0.7, 0.8]
        half = float(np.linalg.norm(P[129] - P[358])) / 2
        c, d = lateral(idx, wts, half)
        anchors = [P[i] for i in [1, 4, 5, 2, 168, 6, 197, 195, 0, 37, 267, 61, 291, 205, 425, 50, 280, 133, 362]]
        sig = 0.022 * face_h
    elif feat == "lip_fullness":
        upper = [185, 40, 39, 37, 0, 267, 269, 270, 409]
        lower = [146, 91, 181, 84, 17, 314, 405, 321, 375]
        hu = float(np.linalg.norm(P[0] - P[13]))
        hl = float(np.linalg.norm(P[17] - P[14]))
        wu = [0.45, 0.8, 0.95, 1.0, 1.0, 1.0, 0.95, 0.8, 0.45]
        c = [P[i] for i in upper + lower]
        d = [up * amt * hu * w for w in wu] + [-up * amt * hl * w for w in wu]
        anchors = [P[i] for i in INNER_LIP + [61, 291, 2, 164, 18, 200, 57, 287]]
        sig = 0.03 * face_h
    elif feat == "eye_spacing":
        icd = float(np.linalg.norm(P[133] - P[362]))
        c, d = [], []
        for side, eye, peri in ((-1, EYE_R, PERI_R), (1, EYE_L, _sym(PERI_R))):
            s = np.sign((P[eye[0]] - mid) @ right)
            for i in eye:
                c.append(P[i]); d.append(right * s * amt * icd / 2)
            for i in peri:
                c.append(P[i]); d.append(right * s * amt * icd / 2 * 0.7)
        anchors = [P[i] for i in [168, 6, 197, 195, 1, 9, 8, 151, 108, 337, 70, 300, 234, 454, 2]]
        sig = 0.03 * face_h
    elif feat == "chin_projection":
        idx = [152, 148, 377, 176, 400, 175, 199, 171, 396, 208, 428, 149, 378, 140, 369, 200]
        wts = [1.0, 0.9, 0.9, 0.75, 0.75, 0.95, 0.7, 0.75, 0.75, 0.6, 0.6, 0.5, 0.5, 0.5, 0.5, 0.4]
        ch = float(np.linalg.norm(P[17] - P[152]))
        c = [P[i] for i in idx]
        d = [-up * amt * ch * w for w in wts]
        anchors = [P[i] for i in [17, 84, 314, 61, 291, 14, 13, 172, 397, 136, 365, 1, 2]]
        sig = 0.05 * face_h
    else:  # pragma: no cover
        raise AssertionError(feat)
    return np.array(c), np.array(d), np.array(anchors), sig


def run(ctx, p: dict) -> dict:
    from .warp import apply_warp, displacement_field, jacobian_min, warp_points
    feat, amt, notes = resolve(p)
    warnings = []
    yaw = abs(ctx.yaw_deg())
    if yaw > 20:
        warnings.append(f"Head turned ~{yaw:.0f} deg: frontal proportions are distorted by the view; use a frontal "
                        "photo for this visualisation.")
    fx0, fy0, fx1, fy1, S = ctx.face_box()
    m = 0.25 * S
    box = (int(max(0, fx0 - m)), int(max(0, fy0 - m)), int(min(ctx.W, fx1 + m)), int(min(ctx.H, fy1 + m)))
    x0, y0, x1, y1 = box
    off = np.array([x0, y0])
    P = ctx.P - off
    up = ctx.up_vector()
    c, d, anchors, sig = controls(P, feat, amt, up)
    rgb = np.asarray(ctx.rgb[y0:y1, x0:x1])
    pairs = {"jaw_width": (172, 397), "face_width": (234, 454), "nose_width": (129, 358), "eye_spacing": (133, 362),
             "lip_fullness": (0, 17), "chin_projection": (17, 152)}

    def achieved_change(fld):
        Pw = warp_points(P, fld)
        if feat == "lip_fullness":
            b0 = float(np.linalg.norm(P[0] - P[13]) + np.linalg.norm(P[17] - P[14]))
            b1 = float(np.linalg.norm(Pw[0] - Pw[13]) + np.linalg.norm(Pw[17] - Pw[14]))
        else:
            a_, b_ = pairs[feat]
            b0 = float(np.linalg.norm(P[a_] - P[b_]))
            b1 = float(np.linalg.norm(Pw[a_] - Pw[b_]))
        return b1 / max(b0, 1e-6) - 1, Pw

    field = displacement_field(rgb.shape[:2], c, d, sig, anchors=anchors, anchor_sigma=sig * 0.8, w_bg=0.01)
    # calibrate: the kernel interpolation attenuates the prescribed displacements; rescale once so the 2D change
    # of the target distance matches the requested amount
    ach, _ = achieved_change(field)
    if abs(ach) > 1e-4 and abs(amt) > 1e-4:
        k = float(np.clip(amt / ach, 0.5, 2.5))
        field = displacement_field(rgb.shape[:2], c, d * k, sig, anchors=anchors, anchor_sigma=sig * 0.8, w_bg=0.01)
    jmin = jacobian_min(field)
    if jmin <= 0.05:
        raise SimulationParamError("geometry_warp: this change would fold the image locally; use a smaller amount",
                                   kind="geometry_warp", param="amount")
    res, moved = apply_warp(rgb, field)
    img = np.array(ctx.rgb)
    img[y0:y1, x0:x1] = res
    mask = np.zeros((ctx.H, ctx.W), np.float32)
    mask[y0:y1, x0:x1] = moved
    # achieved change of the target distance (landmarks warped by the same field)
    achieved, Pw = achieved_change(field)
    # landmark displacement outside the edited feature (preservation check)
    moved_lm = np.linalg.norm(Pw - P, axis=1)
    notes.append(f"Educational visualisation of {feat.replace('_', ' ')} {amt * 100:+.0f} % (2D image warp; "
                 "skin, bone and lighting are not simulated). Not a prediction of any treatment outcome.")
    return {"image": img, "edit_mask": mask, "notes": notes, "warnings": warnings,
            "info": {"feature": feat, "requested_change": amt, "achieved_change_2d": round(achieved, 4)},
            "diagnostics": {"jacobian_min": round(jmin, 3), "max_landmark_shift_px": round(float(moved_lm.max()), 2),
                            "achieved_change_2d": round(achieved, 4), "kernel_sigma_px": round(sig, 1)}}
