"""Face resolution and landmark-precision expectation.

Measured: inter-pupillary (iris-centre) distance, inter-canthal and outer-canthal distances, face width/height in
image px, face area fraction. The Face Landmarker resamples a ~1.5x face-size crop to 256x256 internally, so above
~170 px face size the native resolution no longer limits landmark precision (the model does).

Landmark-precision expectation: the RMS displacement of landmarks (in % of IPD) relative to a high-resolution
reference, measured on the validation-harness renders and synthetic dev faces after controlled downscaling and
Gaussian blur (quality/calibration/sweep_landmarks.py). The table in thresholds.yaml
(``resolution.landmark_rms_table``) is interpolated in log(IPD) and blur; it is an *additional* error on top of the
model's intrinsic error (MediaPipe Face Mesh V2 model card: IPD-normalised mean error 2.6-3.2 %).
"""
from __future__ import annotations
import numpy as np

from .common import Context
from .report import DetectorResult, TAG_H, TAG_V, TAG_ANGLE, TAG_CONTOUR, TAG_TEXTURE, TAG_PROFILE


def landmark_rms_expectation(iod_px: float, sigma_excess: float, cfg: dict) -> float:
    """Interpolate the calibrated table {iod_px: [...], blur_excess_canon: [...], rms_pct: [[...]]} (bilinear).
    sigma_excess = blur beyond the resolution floor (canonical px, from the sharpness detector)."""
    t = cfg.get("landmark_rms_table")
    if not t or not np.isfinite(iod_px):
        return float("nan")
    iods = np.log(np.asarray(t["iod_px"], float))
    sigs = np.asarray(t["blur_excess_canon"], float)
    Z = np.asarray(t["rms_pct"], float)          # shape (len(iod), len(sigma))
    x = np.clip(np.log(iod_px), iods[0], iods[-1])
    y = np.clip(sigma_excess if np.isfinite(sigma_excess) else sigs[0], sigs[0], sigs[-1])
    i = int(np.clip(np.searchsorted(iods, x) - 1, 0, len(iods) - 2))
    j = int(np.clip(np.searchsorted(sigs, y) - 1, 0, len(sigs) - 2))
    fx = (x - iods[i]) / (iods[i + 1] - iods[i])
    fy = (y - sigs[j]) / (sigs[j + 1] - sigs[j])
    z = (Z[i, j] * (1 - fx) * (1 - fy) + Z[i + 1, j] * fx * (1 - fy) + Z[i, j + 1] * (1 - fx) * fy
         + Z[i + 1, j + 1] * fx * fy)
    return float(z)


def assess_resolution(ctx: Context, sigma_excess: float = float("nan")) -> DetectorResult:
    cfg = ctx.cfg["resolution"]
    res = DetectorResult("resolution", "measured")
    vals = {"image_width": ctx.W, "image_height": ctx.H, "megapixels": ctx.W * ctx.H / 1e6}
    if ctx.face is None:
        res.values = vals
        return res
    s = ctx.scale
    vals.update(s)
    vals["face_size_px"] = ctx.face_size
    vals["face_area_fraction"] = float((ctx.face_size ** 2) / (ctx.W * ctx.H))
    vals["px_per_mm_approx"] = ctx.iod / 63.0     # adult mean IPD ~63 mm (approximation, for orientation only)
    vals["model_input_px_per_face_px"] = 256.0 / (1.5 * ctx.face_size)
    rms = landmark_rms_expectation(ctx.iod, sigma_excess, cfg)
    vals["expected_extra_landmark_rms_iod_pct"] = rms
    vals["expected_landmark_error_note"] = ("additional RMS landmark displacement vs. a sharp high-resolution capture "
                                            "(calibrated on synthetic sweeps); add to the model's intrinsic ~2.6-3.2% IPD error")
    res.values = vals
    iod = ctx.iod
    # (1) landmark precision (geometry): combined effect of face size and blur, from the calibrated table
    if np.isfinite(rms):
        g = float(np.clip((rms - cfg["rms_minor_pct"]) / (cfg["rms_unusable_pct"] - cfg["rms_minor_pct"]), 0, 1))
    else:
        g = float(np.clip((cfg["iod_geometry_min"] - iod) / cfg["iod_geometry_min"], 0, 1))
    if g > 0:
        causes = []
        if iod < cfg["iod_small_for_landmarks"]:
            causes.append(f"small face (pupil distance {iod:.0f} px)")
        if np.isfinite(sigma_excess) and sigma_excess >= 1.0:
            causes.append(f"blur (edge SD +{sigma_excess:.1f} px at 100 px IPD)")
        pen = {r: 0.9 * g for r in ("eyes", "brows", "lips", "nose", "periorbital", "philtrum", "chin", "jaw",
                                    "overall", "midface", "lower_face", "upper_face", "mouth", "cheekbones",
                                    "forehead", "temples", "hairline", "profile", "smile", "ears")}
        res.add_issue(id="landmarks.reduced_precision", type="integrity.landmark_precision", detection="measured",
                      penalty_by_region=pen,
                      evidence={"iod_px": iod, "blur_excess_canon_px": sigma_excess,
                                "expected_extra_landmark_rms_iod_pct": rms, "causes": causes},
                      affected_measurements=[TAG_H, TAG_V, TAG_ANGLE, TAG_CONTOUR, TAG_PROFILE],
                      impact=(f"Expected additional landmark scatter ~{rms:.1f}% of the pupil distance"
                              + (f" ({'; '.join(causes)})" if causes else "")
                              + " on top of the model's own ~3%: small features (eye aperture, lip heights, canthal "
                                "tilt) lose precision first; large proportions are less affected."))
    # (2) skin-texture resolution (pixels per mm)
    if iod < cfg["iod_texture_coarse"]:
        tex = float(np.clip((cfg["iod_texture_coarse"] - iod) / (cfg["iod_texture_coarse"] - cfg["iod_texture_zero"]), 0, 1))
        p = 0.3 + 0.6 * tex
        txt = (f"Face too small for skin assessment ({iod / 63:.1f} px/mm): even coarse texture (wrinkles, blemishes) "
               "is not resolved.") if tex > 0.5 else (f"Face resolution ({iod / 63:.1f} px/mm) resolves only coarse "
                                                       "skin features; pores/fine texture are not visible.")
    elif iod < cfg["iod_texture_fine"]:
        p = 0.15
        txt = f"Fine skin texture (pores) is under-resolved at {iod / 63:.1f} px/mm; coarse skin features are visible."
    else:
        p = 0.0
    if p > 0:
        res.add_issue(id="resolution.low_texture", type="resolution.low", detection="measured",
                      penalty_by_region={"skin": p, "hair": 0.5 * p, "facial_hair": 0.5 * p},
                      evidence={"iod_px": iod, "px_per_mm_approx": iod / 63.0}, affected_measurements=[TAG_TEXTURE],
                      impact=txt, severity="info" if iod >= cfg["iod_texture_coarse"] else None)
    return res
