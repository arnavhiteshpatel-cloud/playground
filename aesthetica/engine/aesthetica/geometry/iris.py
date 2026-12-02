"""Iris-based absolute scale.

The horizontal visible iris diameter (HVID, "white-to-white") is nearly constant across adults:
Rufer 2005 11.71 +- 0.42 mm, Hashemi 2015 11.80 mm, Wei 2021 11.69 +- 0.46 mm; MediaPipe Iris uses
11.7 +- 0.5 mm (sources verified by the photography team, research/photography/PROGRESS.md). We use
HVID = 11.7 +- 0.5 mm.

Measurement: MediaPipe iris contour points (per eye: centre, +x, up, -x, down). The *horizontal* diameter
|p(+x) - p(-x)| is used (HVID is a horizontal quantity; MediaPipe's vertical iris extent is systematically
~10 % smaller, partly eyelid-covered). Per-eye uncertainty from the TTA samples.

Gating (all must hold for an eye to be used):
  * eye open: blendshape eyeBlink < 0.4 and palpebral aperture (upper-lower lid / eye width, eye width de-foreshortened
    by cos(yaw)) > 0.18. Dev evidence: 22 open eyes on 11 synthetic GAN faces had eyeBlink 0.04-0.30 and aperture
    0.22-0.39; the closed-eye head scan (248 renders, yaw 0-40) had eyeBlink 0.45-0.95 and aperture <= 0.22
    (median 0.04). With the earlier threshold eyeBlink < 0.5, 3/248 closed-eye renders (yaw 40) passed the gate;
    with the current thresholds 0/248 do. Small samples: thresholds are provisional.
  * resolution: iris diameter >= 12 px (+-0.5 px quantisation -> <= 4 %);
  * the eye region is visible (self-occlusion visibility >= 0.5);
  * |yaw| <= 45 deg.
Distance along the optical axis to the iris plane: Z = f_px * HVID / d_px (fronto-parallel disk). If gaze is
not towards the camera the horizontal diameter is foreshortened by cos(gaze angle); with unknown gaze we add
a relative SD of (1 - cos(yaw)) / 2 (assumes the gaze is somewhere between "straight ahead" and "at camera").
"""
from __future__ import annotations

import numpy as np

HVID_MM = 11.7
HVID_SD_MM = 0.5
# Systematic uncertainty of MediaPipe's iris contour vs the anatomical limbus (relative). Dev evidence: on 71 open-eye
# faces (60 real faces from data/face_research_lab_london neutral_front, 11 synthetic GAN faces) the ratio
# horizontal-iris-diameter / fissure-centre distance implies HVID = 13.1-13.2 mm if the canonical model's
# 63.0 mm fissure-centre spacing is taken as the population mean; visual inspection shows the +x/-x iris points
# on or slightly outside the limbus. Whether the iris points or the canonical eye spacing are biased cannot be
# resolved without metric ground truth, so no correction is applied and this 6 % term (about half the 12 %
# discrepancy) is added to the iris-scale uncertainty instead.
IRIS_DEFINITION_REL_SD = 0.06
MIN_IRIS_PX = 12.0
MIN_APERTURE = 0.18
MAX_BLINK = 0.4

_EYES = {
    "right": {"iris": (468, 469, 470, 471, 472), "corners": (33, 133), "lids": (159, 145), "blink": "eyeBlinkRight"},
    "left": {"iris": (473, 474, 475, 476, 477), "corners": (263, 362), "lids": (386, 374), "blink": "eyeBlinkLeft"},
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


def iris_observation(face, yaw_deg: float | None = None) -> dict:
    """Per-eye iris diameters (px), uncertainties, gates. Returns a JSON-friendly dict."""
    L = face.landmarks
    S = face.landmark_samples if face.landmark_samples is not None and len(face.landmark_samples) > 1 else None
    out = {"eyes": {}, "valid": False, "diameter_px": None, "diameter_sd_px": None, "reasons": []}
    vals, vars_ = [], []
    for name, e in _EYES.items():
        ids = e["iris"]
        d = float(_diam_h(L, ids))
        dv = float(np.linalg.norm(L[ids[2], :2] - L[ids[4], :2]))
        _, r = fit_circle(L[list(ids[1:]), :2])
        sd = float(np.std(_diam_h(S, ids), ddof=1)) if S is not None else None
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
        if yaw_deg is not None and abs(yaw_deg) > 45:
            reasons.append(f"|yaw| {abs(yaw_deg):.0f} > 45 deg")
        ok = not reasons
        out["eyes"][name] = {"diameter_px": d, "vertical_px": dv, "circle_fit_diameter_px": 2 * r, "sd_px": sd,
                             "aperture": aperture, "blink": blink, "visibility": vis, "valid": ok, "reasons": reasons}
        if ok:
            var = (sd if sd is not None else 0.0) ** 2 + (0.5 / np.sqrt(3)) ** 2  # + quantisation
            vals.append(d)
            vars_.append(var)
        else:
            out["reasons"] += [f"{name}: {r_}" for r_ in reasons]
    if vals:
        w = 1.0 / np.asarray(vars_)
        out["diameter_px"] = float(np.sum(w * vals) / w.sum())
        out["diameter_sd_px"] = float(np.sqrt(1.0 / w.sum()))
        if len(vals) == 2:
            rel = abs(vals[0] - vals[1]) / np.mean(vals)
            out["eye_disagreement_rel"] = float(rel)
            # disagreement beyond what the SDs explain -> inflate (e.g. one eye partly turned away)
            out["diameter_sd_px"] = float(max(out["diameter_sd_px"], abs(vals[0] - vals[1]) / 2.0))
        out["valid"] = True
        out["n_eyes"] = len(vals)
    return out


def iris_depth_mm(obs: dict, f_px: float, yaw_deg: float = 0.0) -> dict | None:
    """Depth (mm, along the optical axis) of the iris plane and its relative SD (excluding focal SD)."""
    if not obs.get("valid"):
        return None
    d = obs["diameter_px"]
    rel_meas = obs["diameter_sd_px"] / d
    rel_hvid = HVID_SD_MM / HVID_MM
    rel_gaze = (1.0 - np.cos(np.deg2rad(yaw_deg or 0.0))) / 2.0
    z = f_px * HVID_MM / d
    rel_def = IRIS_DEFINITION_REL_SD
    return {"z_mm": float(z), "rel_sd": float(np.sqrt(rel_meas ** 2 + rel_hvid ** 2 + rel_gaze ** 2 + rel_def ** 2)),
            "rel_sd_components": {"measurement": float(rel_meas), "hvid_prior": float(rel_hvid),
                                  "gaze_foreshortening": float(rel_gaze), "landmark_definition": float(rel_def)}}
