"""Iris-based absolute scale (validation v1 corrections applied).

Prior: horizontal visible iris diameter HVID = 11.7 +- 0.5 mm (Rufer 2005, Hashemi 2015, Wei 2021, MediaPipe Iris;
see geometry/calibration.py). Measurement: MediaPipe horizontal iris diameter |p(+x) - p(-x)| (469-471, 474-476),
**divided by 1.06**: VAL-v1 found MediaPipe's iris 6.2 % larger than manually annotated irises on 204 real eyes
(calibration.MP_IRIS_CALIBRATION).

Eye-open / iris-visible gate (EVERY condition must hold for BOTH eyes; otherwise no iris scale is used):
  1. eyeBlink blendshape < 0.4;
  2. palpebral aperture (lid gap / eye width, eye width de-foreshortened by cos yaw) > 0.18;
  3. corrected iris diameter >= 12 px; all eye-contour landmarks inside the image; eye visibility >= 0.5;
     |yaw| <= 45 deg; iris centre inside the palpebral fissure polygon;
  4. image contrast: (75th percentile of L* in the visible sclera, i.e. inside the eye polygon outside 1.15 x the
     iris radius) minus (median L* inside 0.8 x the iris radius) >= 8 L* units (0-100 scale).
  Dev evidence (VALIDATION DEV split + London smiling subjects <= 040 + GAN faces): with the earlier gate 41/972
  closed-eye renders passed (hard side/top light, glasses, sunglasses, pitch -30, yaw -40); with this gate 0/972,
  while 116/116 open-eye faces pass (open eyes: contrast min 9.0, p5 19.2; closed: <= 7.1 in at least one eye).
  The pipeline additionally disables the iris scale when the quality module reports glasses/sunglasses or poor
  lighting (refraction by spectacle lenses changes the apparent iris size; shading biases the contour).
Per-eye uncertainty: max(TTA SD of the diameter x landmark-SD inflation, 4.4 % per-eye calibration scatter); combined
over eyes; plus 2 % calibration-factor uncertainty, 4.3 % HVID prior and a gaze term (1 - cos yaw) / 2.
``validated`` stays False: the iris metric scale is not yet re-validated (VAL-v1 verdict DISABLE).
"""
from __future__ import annotations

from typing import Optional

import cv2
import numpy as np

from .calibration import HVID_MM, HVID_SD_MM, MP_IRIS_CALIBRATION, MP_IRIS_OVER_ANATOMICAL

MIN_IRIS_PX = 12.0
MIN_APERTURE = 0.18
MAX_BLINK = 0.4
MIN_CONTRAST_L = 8.0
MAX_YAW = 45.0

# eye contour polygons (MediaPipe FACE_LANDMARKS_RIGHT/LEFT_EYE, ordered around the fissure)
_RIGHT_EYE_POLY = (33, 7, 163, 144, 145, 153, 154, 155, 133, 173, 157, 158, 159, 160, 161, 246)
_LEFT_EYE_POLY = (263, 249, 390, 373, 374, 380, 381, 382, 362, 398, 384, 385, 386, 387, 388, 466)
_EYES = {
    "right": {"iris": (468, 469, 470, 471, 472), "corners": (33, 133), "lids": (159, 145), "blink": "eyeBlinkRight",
              "poly": _RIGHT_EYE_POLY},
    "left": {"iris": (473, 474, 475, 476, 477), "corners": (263, 362), "lids": (386, 374), "blink": "eyeBlinkLeft",
             "poly": _LEFT_EYE_POLY},
}


def fit_circle(pts: np.ndarray) -> tuple[np.ndarray, float]:
    """Algebraic (Kasa) least-squares circle through 2D points; returns centre, radius."""
    pts = np.asarray(pts, float)
    A = np.column_stack([2 * pts[:, 0], 2 * pts[:, 1], np.ones(len(pts))])
    b = (pts ** 2).sum(1)
    sol, *_ = np.linalg.lstsq(A, b, rcond=None)
    c = sol[:2]
    r = float(np.sqrt(max(sol[2] + c @ c, 0.0)))
    return c, r


def _diam_h(L: np.ndarray, ids) -> np.ndarray:
    L = np.asarray(L)
    return np.linalg.norm(L[..., ids[1], :2] - L[..., ids[3], :2], axis=-1)


def eye_contrast(lstar: np.ndarray, L: np.ndarray, eye: dict) -> dict:
    """Sclera-vs-iris lightness contrast inside the palpebral fissure (L* 0-100)."""
    H, W = lstar.shape
    P = L[list(eye["poly"]), :2]
    x0, y0 = np.floor(P.min(0)).astype(int) - 2
    x1, y1 = np.ceil(P.max(0)).astype(int) + 3
    x0, y0, x1, y1 = max(x0, 0), max(y0, 0), min(x1, W), min(y1, H)
    out = {"contrast": float("nan"), "sclera_L": float("nan"), "iris_L": float("nan"), "eye_L": float("nan")}
    if x1 - x0 < 3 or y1 - y0 < 3:
        return out
    m = np.zeros((y1 - y0, x1 - x0), np.uint8)
    cv2.fillPoly(m, [np.round(P - [x0, y0]).astype(np.int32)], 1)
    ids = eye["iris"]
    ctr = L[ids[0], :2]
    r = float(np.linalg.norm(L[ids[1], :2] - L[ids[3], :2])) / 2.0
    yy, xx = np.mgrid[y0:y1, x0:x1]
    rr = np.hypot(xx + 0.5 - ctr[0], yy + 0.5 - ctr[1])
    patch = lstar[y0:y1, x0:x1]
    inside = m > 0
    iris = inside & (rr < 0.8 * r)
    scl = inside & (rr > 1.15 * r)
    if inside.any():
        out["eye_L"] = float(np.median(patch[inside]))
    if iris.sum() >= 3 and scl.sum() >= 3:
        out["iris_L"] = float(np.median(patch[iris]))
        out["sclera_L"] = float(np.percentile(patch[scl], 75))
        out["contrast"] = out["sclera_L"] - out["iris_L"]
    out["n_sclera_px"] = int(scl.sum())
    return out


def iris_observation(face, yaw_deg: Optional[float] = None, rgb: Optional[np.ndarray] = None) -> dict:
    """Per-eye corrected iris diameters (px), uncertainties and gate results. JSON-friendly dict.
    ``rgb`` is required for the contrast check; without it the gate fails ("no image for contrast check")."""
    L = face.landmarks
    S = face.landmark_samples if face.landmark_samples is not None and len(face.landmark_samples) > 1 else None
    infl = (face.meta or {}).get("landmark_sd_inflation")
    infl = infl if isinstance(infl, dict) else {}
    k_sd = float((infl.get("factors") or {}).get("iris", 1.0))
    samples_inflated = bool(infl.get("applied_to_samples"))
    lstar = None
    H = W = None
    if rgb is not None:
        H, W = rgb.shape[:2]
        lstar = cv2.cvtColor(np.ascontiguousarray(rgb), cv2.COLOR_RGB2LAB)[..., 0].astype(np.float32) * (100.0 / 255.0)
    corr = MP_IRIS_OVER_ANATOMICAL
    out = {"eyes": {}, "valid": False, "diameter_px": None, "diameter_sd_px": None, "reasons": [],
           "correction_factor": corr, "gate": "both eyes must pass", "validated": False}
    vals, vars_ = [], []
    all_ok = True
    for name, e in _EYES.items():
        ids = e["iris"]
        d_mp = float(_diam_h(L, ids))
        d = d_mp / corr
        dv = float(np.linalg.norm(L[ids[2], :2] - L[ids[4], :2])) / corr
        sd = None
        if S is not None:
            sd_s = float(np.std(_diam_h(S, ids), ddof=1)) / corr
            sd = sd_s if samples_inflated else sd_s * k_sd
        width = float(np.linalg.norm(L[e["corners"][0], :2] - L[e["corners"][1], :2])) + 1e-9
        cosy = float(np.cos(np.radians(min(abs(yaw_deg or 0.0), 60.0))))
        aperture = float(np.linalg.norm(L[e["lids"][0], :2] - L[e["lids"][1], :2])) / width * cosy
        blink = face.blendshapes.get(e["blink"]) if face.blendshapes else None
        vis = float(np.mean(face.visibility[list(ids)])) if face.visibility is not None else 1.0
        reasons = []
        if blink is not None and blink >= MAX_BLINK:
            reasons.append(f"eye closed (eyeBlink {blink:.2f})")
        if aperture < MIN_APERTURE:
            reasons.append(f"eye aperture {aperture:.2f} < {MIN_APERTURE}")
        if d < MIN_IRIS_PX:
            reasons.append(f"iris {d:.1f}px < {MIN_IRIS_PX:.0f}px")
        if vis < 0.5:
            reasons.append(f"eye region self-occluded (visibility {vis:.2f})")
        if yaw_deg is not None and abs(yaw_deg) > MAX_YAW:
            reasons.append(f"|yaw| {abs(yaw_deg):.0f} > {MAX_YAW:.0f} deg")
        poly = L[list(e["poly"]), :2].astype(np.float32)
        if cv2.pointPolygonTest(poly.reshape(-1, 1, 2), (float(L[ids[0], 0]), float(L[ids[0], 1])), False) < 0:
            reasons.append("iris centre outside the palpebral fissure")
        con = {"contrast": float("nan")}
        if lstar is None:
            reasons.append("no image for contrast check")
        else:
            if poly[:, 0].min() < 0 or poly[:, 1].min() < 0 or poly[:, 0].max() > W or poly[:, 1].max() > H:
                reasons.append("eye outside the image")
            else:
                con = eye_contrast(lstar, L, e)
                if not np.isfinite(con["contrast"]):
                    reasons.append("no visible sclera/iris pixels")
                elif con["contrast"] < MIN_CONTRAST_L:
                    reasons.append(f"no iris/sclera contrast ({con['contrast']:.1f} < {MIN_CONTRAST_L:.0f} L*; closed eye, "
                                   "tinted lens or poor light)")
        ok = not reasons
        all_ok = all_ok and ok
        out["eyes"][name] = {"diameter_px": d, "diameter_mp_px": d_mp, "vertical_px": dv, "sd_px": sd,
                             "aperture": aperture, "blink": blink, "visibility": vis, "contrast_L": con.get("contrast"),
                             "valid": ok, "reasons": reasons}
        if ok:
            rel_tta = (sd / d) if sd else 0.0
            rel = max(rel_tta, MP_IRIS_CALIBRATION["per_eye_rel_sd"])
            vals.append(d)
            vars_.append((rel * d) ** 2 + (0.5 / np.sqrt(3)) ** 2)
        else:
            out["reasons"] += [f"{name}: {r_}" for r_ in reasons]
    if vals and all_ok:
        w = 1.0 / np.asarray(vars_)
        out["diameter_px"] = float(np.sum(w * vals) / w.sum())
        out["diameter_sd_px"] = float(np.sqrt(1.0 / w.sum()))
        rel = abs(vals[0] - vals[1]) / np.mean(vals)
        out["eye_disagreement_rel"] = float(rel)
        out["diameter_sd_px"] = float(max(out["diameter_sd_px"], abs(vals[0] - vals[1]) / 2.0))
        out["valid"] = True
        out["n_eyes"] = len(vals)
    return out


def iris_depth_mm(obs: dict, f_px: float, yaw_deg: float = 0.0) -> Optional[dict]:
    """Depth (mm, along the optical axis) of the iris plane and its relative SD (excluding focal SD)."""
    if not obs.get("valid"):
        return None
    d = obs["diameter_px"]
    rel_meas = obs["diameter_sd_px"] / d
    rel_hvid = HVID_SD_MM / HVID_MM
    rel_cal = MP_IRIS_CALIBRATION["rel_sd"]
    rel_gaze = (1.0 - np.cos(np.deg2rad(yaw_deg or 0.0))) / 2.0
    z = f_px * HVID_MM / d
    return {"z_mm": float(z), "rel_sd": float(np.sqrt(rel_meas ** 2 + rel_hvid ** 2 + rel_cal ** 2 + rel_gaze ** 2)),
            "rel_sd_components": {"measurement": float(rel_meas), "hvid_prior": float(rel_hvid),
                                  "mp_iris_calibration": float(rel_cal), "gaze_foreshortening": float(rel_gaze)}}
