"""Quality flags for lateral views (indicator-level; thresholds documented in research/profile/README.md)."""
from __future__ import annotations

from typing import Optional

import cv2
import numpy as np

from aesthetica.types import QualityIssue

# Thresholds (provisional, chosen on development renders + the London profile photos; not validated on held-out data)
HAIR_FRAC_FOREHEAD = 0.30       # fraction of the forehead contour (g .. 35 mm above) inside hair
BEARD_FRAC_CHIN = 0.35          # fraction of the chin/submental contour inside hair (beard)
PITCH_MINOR, PITCH_MAJOR = 10.0, 20.0
CLUTTER_EDGE_DENSITY = 0.05     # fraction of strong-gradient px in the background band
LOW_CONTRAST = 18.0             # |F-B| below which the edge is weak (0..255 RGB distance)
OPEN_MOUTH_GAP = 0.06           # lip gap (along the contour) / n-me height


def _frac(mask_vals) -> float:
    mask_vals = np.asarray(mask_vals)
    return float(mask_vals.mean()) if len(mask_vals) else 0.0


def segment_between(sil_idx: dict, a: str, b: str):
    if a not in sil_idx or b not in sil_idx:
        return None
    i, j = sorted((sil_idx[a], sil_idx[b]))
    return np.arange(i, j + 1)


def evaluate(rgb: np.ndarray, sil, sil_idx: dict, lm_img: dict, face_h_px: Optional[float], pitch: dict,
             mouth_gap_ratio: Optional[float]) -> tuple[dict, list]:
    """sil: Silhouette; sil_idx: landmark id -> index on sil.anterior_px; lm_img: id -> image xy.
    Returns (flags dict, list[QualityIssue])."""
    flags: dict = {}
    issues: list = []
    A = sil.anterior_px
    # scalp hair (fringe) from the multiclass model (it labels eyebrows and beards as face skin);
    # facial hair from the hair segmenter (fires on beards) excluding thin brow-level runs handled by the chin window
    hair = (sil.hair_multiclass > 0.5) | (sil.labels == "hair") if sil.hair_multiclass is not None else (sil.labels == "hair")
    beard = (sil.hair_model > 0.5) | (sil.labels == "hair") if sil.hair_model is not None else (sil.hair_prob > 0.5)
    N = len(A)
    unit = (face_h_px / 120.0) if face_h_px else sil.px_per_mm_guess   # px per mm (n-me ~ 120 mm)
    s = np.r_[0, np.cumsum(np.linalg.norm(np.diff(A, axis=0), axis=1))]

    # --- hair over the forehead / glabella / nasion
    if "g" in sil_idx:
        ig = sil_idx["g"]
        i0 = int(np.searchsorted(s, s[ig] - 35 * unit))
        seg = np.arange(i0, ig + 1)
        f = _frac(hair[seg])
        at_g = bool(hair[max(0, ig - 2): ig + 3].any())
        flags["hair_over_forehead"] = {"value": bool(f > HAIR_FRAC_FOREHEAD or at_g), "fraction": f, "at_glabella": at_g}
    else:
        top = np.arange(0, min(N, int(0.25 * N)))
        f = _frac(hair[top])
        flags["hair_over_forehead"] = {"value": bool(f > 0.5), "fraction": f, "at_glabella": None}
    at_n = bool("n" in sil_idx and hair[max(0, sil_idx["n"] - 2): sil_idx["n"] + 3].any())
    flags["hair_over_forehead"]["at_nasion"] = at_n
    if flags["hair_over_forehead"]["value"]:
        sev = "major" if (flags["hair_over_forehead"].get("at_glabella") or at_n) else "moderate"
        issues.append(QualityIssue(
            id="profile.hair_forehead", type="occlusion.hair_forehead", severity=sev, detection="reliable_detection",
            evidence={k: v for k, v in flags["hair_over_forehead"].items() if k != "value"},
            affected_regions=["forehead", "hairline", "profile", "nose"],
            affected_measurements=["facial_convexity_angle_deg", "nasofrontal_angle_deg", "nasofacial_angle_deg",
                                   "total_facial_convexity_angle_deg", "thirds_mid_to_lower_ratio",
                                   "forehead_inclination_deg"],
            impact="Hair forms the forehead outline: glabella-based angles and forehead contour are unreliable.",
        ))

    # --- beard / hair over chin and neck
    if "sl" in sil_idx or "pg" in sil_idx:
        start = sil_idx.get("sl", sil_idx.get("pg"))
        end = sil_idx.get("nk", sil_idx.get("cer", min(N - 1, start + int(60 * unit / max(1e-6, s[1] - s[0] + 1e-9)))))
        seg = np.arange(start, max(start + 1, end + 1))
        f = _frac(beard[seg])
        seg_chin = segment_between(sil_idx, "sl", "me")
        fc = _frac(beard[seg_chin]) if seg_chin is not None else f
        flags["beard_over_chin_neck"] = {"value": bool(max(f, fc) > BEARD_FRAC_CHIN), "fraction_chin": fc,
                                         "fraction_chin_neck": f}
        if flags["beard_over_chin_neck"]["value"]:
            issues.append(QualityIssue(
                id="profile.beard", type="occlusion.beard", severity="major", detection="reliable_detection",
                evidence={"fraction_chin": fc, "fraction_chin_neck": f},
                affected_regions=["chin", "neck", "lower_face", "facial_hair", "profile"],
                affected_measurements=["mentolabial_angle_deg", "facial_convexity_angle_deg", "nasomental_angle_deg",
                                       "e_line_lower_lip_mm", "e_line_lower_lip_ratio", "cervicomental_angle",
                                       "lower_face_throat_angle_deg", "chin_projection_zero_meridian_ratio"],
                impact="The chin/neck outline is formed by facial hair, not skin: chin and neck measures are "
                       "withheld or low reliability (flagged rather than guessed).",
            ))
    else:
        flags["beard_over_chin_neck"] = {"value": None}

    # --- glasses: accessory class ('other') near the nasion / eye level, or along the contour near n
    other = sil.masks.get("other")
    gl = None
    if other is not None and "n" in lm_img and "prn" in lm_img:
        x0, y0, x1, y1 = sil.crop_box
        ws = sil.crop_scale
        n_xy = np.asarray(lm_img["n"]); prn_xy = np.asarray(lm_img["prn"])
        u = max(np.linalg.norm(prn_xy - n_xy), 5.0)
        # band from 0.3 to 3 nasal lengths behind the profile at nasion level (temple arm region), image coords
        dirx = -1.0 if sil.facing > 0 else 1.0
        xs = n_xy[0] + dirx * np.linspace(0.2 * u, 3.0 * u, 40)
        ys = n_xy[1] + np.linspace(-0.4 * u, 0.6 * u, 15)
        X, Y = np.meshgrid(xs, ys)
        gx = np.clip(((X - x0 + 0.5) * ws - 0.5).astype(int), 0, other.shape[1] - 1)
        gy = np.clip(((Y - y0 + 0.5) * ws - 0.5).astype(int), 0, other.shape[0] - 1)
        frac_other = float((other[gy, gx] > 0.5).mean())
        on_contour = bool(np.any(sil.labels[max(0, sil_idx.get("g", 0)): sil_idx.get("prn", 0) + 1] == "other"))
        gl = bool(frac_other > 0.03 or on_contour)
        flags["glasses"] = {"value": gl, "accessory_fraction_eye_band": frac_other, "on_nasal_contour": on_contour}
        if gl:
            issues.append(QualityIssue(
                id="profile.glasses", type="occlusion.glasses", severity="moderate" if not on_contour else "major",
                detection="suspected", evidence=flags["glasses"], affected_regions=["nose", "eyes", "profile"],
                affected_measurements=["nasofrontal_angle_deg", "nasofacial_angle_deg"] if on_contour else [],
                impact="Glasses detected (segmentation accessory class): nasion region may be occluded."))
    else:
        flags["glasses"] = {"value": None}

    # --- open mouth / parted lips
    if mouth_gap_ratio is not None:
        om = bool(mouth_gap_ratio > OPEN_MOUTH_GAP)
        flags["open_mouth"] = {"value": om, "lip_gap_ratio": float(mouth_gap_ratio)}
        if om:
            issues.append(QualityIssue(
                id="profile.open_mouth", type="expression.mouth_open", severity="moderate", detection="measured",
                evidence={"lip_gap_ratio": float(mouth_gap_ratio)}, affected_regions=["lips", "mouth", "chin"],
                affected_measurements=["lower_third_lip_chin_ratio", "mentolabial_angle_deg", "e_line_lower_lip_mm",
                                       "e_line_lower_lip_ratio", "s_line_lower_lip_ratio", "lower_face_proportion",
                                       "chin_height_proportion"],
                impact="Lips apart: lower-lip and lower-face measures describe an open-mouth posture."))
    else:
        flags["open_mouth"] = {"value": None}

    # --- head pitch
    p = pitch.get("deg")
    if p is not None:
        sev = None
        if abs(p) > PITCH_MAJOR:
            sev = "major"
        elif abs(p) > PITCH_MINOR:
            sev = "minor"
        flags["head_pitch"] = {"value": bool(sev is not None), "deg": p, "sd": pitch.get("sd"), "source": pitch.get("source")}
        if sev:
            issues.append(QualityIssue(
                id="profile.pitch", type="pose.pitch", severity=sev, detection="measured",
                evidence={"pitch_deg": p, "sd": pitch.get("sd"), "source": pitch.get("source")},
                affected_regions=["profile", "neck", "chin"],
                affected_measurements=["cervicomental_angle", "chin_projection_zero_meridian_ratio",
                                       "chin_projection_sn_vertical_ratio", "forehead_inclination_deg"],
                impact=("Head tilted chin-down" if p > 0 else "Head tilted chin-up") +
                       f" by about {abs(p):.0f} deg relative to the Frankfort-horizontal proxy; the neck angle changes "
                       "with posture and vertical-referenced measures carry the pitch uncertainty."))

    # --- background clutter and edge contrast along the anterior contour
    g = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY).astype(np.float32)
    gx = cv2.Sobel(g, cv2.CV_32F, 1, 0, ksize=3); gy = cv2.Sobel(g, cv2.CV_32F, 0, 1, ksize=3)
    mag = np.hypot(gx, gy)
    d = np.gradient(A, axis=0)
    d /= np.linalg.norm(d, axis=1, keepdims=True) + 1e-9
    nrm = np.c_[d[:, 1], -d[:, 0]]
    # outward normal: the side away from the head box centre
    hb = np.asarray(sil.head_box, float)
    c = np.array([(hb[0] + hb[2]) / 2, (hb[1] + hb[3]) / 2])
    if np.mean(np.sum((A + 5 * nrm - c) ** 2, 1)) < np.mean(np.sum((A - 5 * nrm - c) ** 2, 1)):
        nrm = -nrm
    # evaluate on the facial part of the outline only (g .. cervical point): hair strands at the scalp outline are
    # not background clutter
    i0 = sil_idx.get("g", sil_idx.get("n", 0)); i1 = sil_idx.get("cer", sil_idx.get("me", N - 1))
    sel = np.arange(min(i0, i1), max(i0, i1) + 1)
    if len(sel) < 10:
        sel = np.arange(N)
    A = A[sel]; nrm = nrm[sel]
    vals = []
    for off in np.linspace(4, 16, 4):
        P = A + nrm * off * max(1.0, unit / 2.0) - 0.5
        xi = np.clip(P[:, 0].astype(int), 0, g.shape[1] - 1); yi = np.clip(P[:, 1].astype(int), 0, g.shape[0] - 1)
        vals.append(mag[yi, xi])
    vals = np.concatenate(vals)
    dens = float((vals > 60.0).mean())
    lowc = float((sil.contrast[sel] < LOW_CONTRAST).mean()) if len(sil.contrast) == N else 1.0
    flags["background_clutter"] = {"value": bool(dens > CLUTTER_EDGE_DENSITY), "edge_density": dens,
                                   "low_contrast_fraction": lowc}
    if dens > CLUTTER_EDGE_DENSITY or lowc > 0.25:
        issues.append(QualityIssue(
            id="profile.background", type="background.clutter", severity="moderate" if dens > 2 * CLUTTER_EDGE_DENSITY or lowc > 0.4 else "minor",
            detection="measured", evidence={"edge_density": dens, "low_contrast_fraction": lowc},
            affected_regions=["profile"], affected_measurements=[],
            impact="Busy or low-contrast background next to the profile: silhouette edges are less certain."))
    return flags, issues
