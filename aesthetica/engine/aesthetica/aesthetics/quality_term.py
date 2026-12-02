"""Input-quality uncertainty term (validation v2: the estimate shifted on degraded copies of the same photo while
the interval did not widen).

E[shift^2] = scale^2 * (s0^2 + sum_k b_k * f_k), with f_k = hinge features of the quality module's MEASURED
degradation metrics beyond the range seen on the studio reference photos.  Coefficients are fitted (non-negative)
on degraded copies of reference photos by research/methodology/quality_fit.py and stored in the params file
(`quality_model`).  Shared by the research fit and the runtime so both use identical features.
"""
from __future__ import annotations

import math

# name -> ((detector, value), direction, transform)
FEATURES = {
    "blur": (("sharpness", "sigma_excess_canon_px"), "high", "lin"),
    "jpeg": (("compression", "jpeg_quality_from_pixels"), "low", "lin10"),
    "lowres": (("resolution", "iod_px"), "low", "log2"),
    "noise": (("noise", "noise_sd_native_equiv"), "high", "lin100"),
    # frame highlights, NOT skin lightness: skin_L_median of darker-skinned reference faces overlaps darkened copies
    # (fairness), whereas the frame's 99th-percentile luminance separates under-exposure from skin tone
    "dark": (("exposure", "image_p99_Y"), "low", "x10"),
    "overexposed": (("exposure", "skin_Y_p95"), "high", "x10"),       # skin highlights near clipping: information lost
    "light_asym": (("lighting", "lr_asymmetry_stops"), "high_abs", "lin"),
    "cast_cool": (("lighting", "cast_b"), "low", "lin10"),            # signed casts (blue / yellow) - the unsigned
    "cast_warm": (("lighting", "cast_b"), "high", "lin10"),           # magnitude missed cool casts
    "cast_tint": (("lighting", "cast_a"), "high_abs", "lin10"),
}
RETAKE = {
    "blur": "the photo is blurred: hold the camera steady, tap to focus on the face and use more light",
    "jpeg": "the photo is heavily compressed: use the original camera file, not a copy from a messaging app or a screenshot",
    "lowres": "the face is too small in the image: move closer (rear camera, about 1.2 m or more, 2x zoom) or crop less",
    "noise": "the photo is noisy: use more light so the camera needs less amplification",
    "dark": "the face is under-exposed: face a window or a bright, diffuse light",
    "overexposed": "parts of the face are over-exposed (clipped): avoid direct sun or flash, use softer light",
    "light_asym": "the lighting is uneven across the face: face the light source so both sides are evenly lit",
    "cast_cool": "the photo has a strong blue colour cast: use daylight and avoid coloured lights or filters",
    "cast_warm": "the photo has a strong yellow/orange colour cast: use daylight and avoid warm artificial light or filters",
    "cast_tint": "the photo has a green/magenta tint: use daylight and avoid coloured lights or filters",
}


def metric(metrics: dict, path):
    det, name = path
    node = (metrics or {}).get(det) or {}
    vals = node.get("values") if isinstance(node, dict) and isinstance(node.get("values"), dict) else node
    v = (vals or {}).get(name) if isinstance(vals, dict) else None
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def transform(v, direction, tr):
    if v is None:
        return None
    if direction == "high_abs":
        v = abs(v)
    if tr == "log2":
        return math.log2(max(v, 1.0))
    if tr == "lin10":
        return v / 10.0
    if tr == "lin100":
        return v * 100.0
    if tr == "x10":
        return v * 10.0
    return v


def features(metrics: dict, ref: dict) -> dict:
    """Hinge features (excess beyond the reference-photo range); None when the metric is missing."""
    out = {}
    for k, (path, direction, tr) in FEATURES.items():
        v = transform(metric(metrics, path), direction, tr)
        if v is None or k not in ref:
            out[k] = None
            continue
        thr = ref[k]
        out[k] = max(0.0, v - thr) if direction in ("high", "high_abs") else max(0.0, thr - v)
    return out


def quality_sd(metrics: dict, qm: dict, mode: str) -> dict:
    """Predicted RMS same-person shift caused by measured input degradation, for model mode
    'appearance' | 'geometry'.  Returns {sd, sd_degradation (beyond the clean-photo floor), contributions, missing}."""
    m = (qm or {}).get("modes", {}).get(mode)
    if not m:
        return {"sd": None, "sd_degradation": None, "contributions": {}, "missing": list(FEATURES)}
    f = features(metrics or {}, qm.get("reference_thresholds") or {})
    contrib = {k: m["b"].get(k, 0.0) * v for k, v in f.items() if v is not None}
    deg_var = sum(contrib.values())
    sc = m.get("scale", 1.0)
    return {"sd": sc * math.sqrt(m["s0"] ** 2 + deg_var), "sd_degradation": sc * math.sqrt(deg_var),
            "contributions": {k: sc * sc * v for k, v in contrib.items()},
            "missing": [k for k, v in f.items() if v is None]}
