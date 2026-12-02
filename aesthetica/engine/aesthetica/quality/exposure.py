"""Exposure on facial skin: clipping, under/over-exposure, dynamic range, backlighting.

All statistics are computed on the canonical-scale face crop over the soft 'clean skin' weight
(face oval minus eyes/brows/lips/nostrils, times P(face_skin) and 1-P(hair) when segmentation is available).
Skin lightness differs strongly between people, so under-exposure is NOT inferred from skin lightness alone:
it additionally requires that the whole frame lacks highlights (or that shadows clip), and over-exposure requires
highlight clipping on skin. Backlighting compares background luminance with the light on the face, probed by the
sclera (eye whites) when the eyes are open - skin-based ratios are confounded by skin tone.
"""
from __future__ import annotations
import numpy as np

from .common import Context, weighted_quantile, rel_luminance
from .report import DetectorResult, TAG_TEXTURE, TAG_COLOUR, TAG_CONTOUR, TAG_H, TAG_V


def assess_exposure(ctx: Context) -> DetectorResult:
    cfg = ctx.cfg["exposure"]
    res = DetectorResult("exposure", "measured")
    rgb_all = ctx.rgb
    import cv2
    s = min(1.0, 1024 / max(ctx.H, ctx.W))
    small = cv2.resize(rgb_all, (max(1, int(ctx.W * s)), max(1, int(ctx.H * s))), interpolation=cv2.INTER_AREA) if s < 1 else rgb_all
    Yimg = rel_luminance(small)
    mx_img = small.max(axis=2)
    img_vals = {"image_p01_Y": float(np.percentile(Yimg, 1)), "image_p99_Y": float(np.percentile(Yimg, 99)),
                "image_mean_Y": float(Yimg.mean()),
                "image_clip_high_frac": float(np.mean(mx_img >= 250)), "image_clip_low_frac": float(np.mean(mx_img <= 5)),
                "image_dynamic_range_stops": float(np.log2((np.percentile(Yimg, 99.5) + 1e-3) / (np.percentile(Yimg, 0.5) + 1e-3)))}
    if ctx.face is None:
        res.values = img_vals
        return res
    v = ctx.canon
    w = v.skin_weight
    if w.sum() < 50:
        res.values = img_vals
        res.detection = "not_assessable"
        res.notes = "too little visible facial skin"
        return res
    rgb = v.rgb
    Y = v.Y
    mx = rgb.max(axis=2)
    mn = rgb.min(axis=2)
    lab = v.lab
    wsum = float(w.sum())
    clip_hi = float((w * (mx >= cfg["clip_high_level"])).sum() / wsum)
    clip_lo = float((w * (mx <= cfg["clip_low_level"])).sum() / wsum)
    q = weighted_quantile(Y, w, [0.05, 0.5, 0.95])
    Lq = weighted_quantile(lab[..., 0], w, [0.05, 0.5, 0.95])
    vals = dict(img_vals)
    vals.update({"skin_clip_high_frac": clip_hi, "skin_clip_low_frac": clip_lo,
                 "skin_Y_p05": q[0], "skin_Y_median": q[1], "skin_Y_p95": q[2],
                 "skin_L_p05": Lq[0], "skin_L_median": Lq[1], "skin_L_p95": Lq[2],
                 "skin_contrast_stops": float(np.log2((q[2] + 1e-3) / (q[0] + 1e-3))),
                 "skin_any_channel_clip_frac": float((w * ((mx >= 254) | (mn <= 1))).sum() / wsum)})
    # backlighting: background ring vs face. Skin-based ratios are confounded by skin tone (London studio set:
    # r = -0.98 between skin L* and the skin-based ratio), so the primary probe is the sclera (eye whites).
    bg = v.seg("background")
    if bg is not None:
        oval = v.region("face_oval")
        k = max(3, int(0.6 * v.s * ctx.iod))
        ring = cv2.dilate((oval > 0.5).astype(np.uint8), np.ones((k, k), np.uint8)).astype(np.float32) * (bg > 0.7)
        if ring.sum() > 100:
            bgY = float(weighted_quantile(Y, ring, 0.5))
            vals["background_Y_median"] = bgY
            vals["backlight_ratio_stops"] = float(np.log2((bgY + 1e-3) / (q[1] + 1e-3)))
            from .eyes import sclera_luminance
            ys = sclera_luminance(ctx)
            if ys is not None:
                vals["sclera_Y"] = ys
                vals["backlight_sclera_stops"] = float(np.log2((bgY + 1e-3) / (ys + 1e-3)))
    res.values = vals
    L_med = Lq[1]

    # over-exposure: highlight clipping on skin
    if clip_hi >= cfg["clip_high_minor"]:
        t = float(np.clip((clip_hi - cfg["clip_high_minor"]) / (cfg["clip_high_major"] - cfg["clip_high_minor"]), 0, 1))
        pen = {"skin": 0.25 + 0.6 * t, "cheekbones": 0.1 + 0.3 * t, "forehead": 0.1 + 0.3 * t, "nose": 0.1 + 0.2 * t,
               "jaw": 0.2 * t, "profile": 0.1 * t}
        res.add_issue(id="exposure.highlight_clipping", type="exposure.over", detection="measured", penalty_by_region=pen,
                      evidence={"skin_clip_high_frac": clip_hi, "skin_L_median": L_med},
                      affected_measurements=[TAG_COLOUR, TAG_TEXTURE, TAG_CONTOUR],
                      impact=f"{100 * clip_hi:.1f}% of facial skin is clipped to white: skin colour/texture is lost "
                             "there and shading-based contour cues (cheekbones, jaw) are flattened.")
    # crushed shadows
    if clip_lo >= cfg["clip_low_minor"]:
        t = float(np.clip((clip_lo - cfg["clip_low_minor"]) / (cfg["clip_low_major"] - cfg["clip_low_minor"]), 0, 1))
        pen = {"skin": 0.25 + 0.5 * t, "jaw": 0.15 + 0.4 * t, "cheekbones": 0.1 + 0.3 * t, "periorbital": 0.1 + 0.3 * t,
               "eyes": 0.3 * t, "nose": 0.2 * t, "profile": 0.2 * t}
        res.add_issue(id="exposure.shadow_clipping", type="exposure.under", detection="measured", penalty_by_region=pen,
                      evidence={"skin_clip_low_frac": clip_lo, "skin_L_median": L_med},
                      affected_measurements=[TAG_COLOUR, TAG_TEXTURE, TAG_CONTOUR],
                      impact=f"{100 * clip_lo:.1f}% of facial skin is crushed to black: features inside those shadows "
                             "(eye contours, jaw edge) cannot be located precisely.")
    # global under-exposure: dark skin AND the whole frame lacks highlights (not explained by skin tone)
    if L_med < cfg["under_L_max"] and img_vals["image_p99_Y"] < cfg["under_image_p99_Y"]:
        t = float(np.clip((cfg["under_L_max"] - L_med) / cfg["under_L_max"], 0, 1))
        pen = {"skin": 0.3 + 0.4 * t, "eyes": 0.1 + 0.2 * t, "brows": 0.1 + 0.2 * t, "jaw": 0.1 + 0.3 * t,
               "overall": 0.1 * t, "periorbital": 0.2 * t}
        res.add_issue(id="exposure.underexposed", type="exposure.under", detection="measured", penalty_by_region=pen,
                      evidence={"skin_L_median": L_med, "image_p99_Y": img_vals["image_p99_Y"]},
                      affected_measurements=[TAG_COLOUR, TAG_TEXTURE, TAG_CONTOUR],
                      impact="The whole photo is underexposed (no highlights anywhere, dark face): noise rises and low-"
                             "contrast edges (jawline, lid margins) become uncertain; skin colour is unreliable.")
    if L_med > cfg["over_L_min"] and clip_hi >= 0.5 * cfg["clip_high_minor"]:
        pen = {"skin": 0.4, "cheekbones": 0.2, "jaw": 0.15, "nose": 0.15}
        res.add_issue(id="exposure.overexposed", type="exposure.over", detection="measured", penalty_by_region=pen,
                      evidence={"skin_L_median": L_med, "skin_clip_high_frac": clip_hi},
                      affected_measurements=[TAG_COLOUR, TAG_TEXTURE, TAG_CONTOUR],
                      impact="The face is overexposed: skin tone and shading cues are washed out.")
    # backlighting (sclera-based when eyes are open, else skin-based with a stricter threshold, suspected only)
    bls = vals.get("backlight_sclera_stops")
    blk = vals.get("backlight_ratio_stops")
    bl, det, thr = None, None, None
    if bls is not None:
        bl, det, thr = bls, "measured", cfg["backlight_sclera_stops"]
    elif blk is not None:
        bl, det, thr = blk, "suspected", cfg["backlight_skin_stops"]
    if bl is not None and bl >= thr:
        t = float(np.clip((bl - thr) / 2.0, 0, 1))
        pen = {"skin": 0.15 + 0.3 * t, "jaw": 0.1 + 0.3 * t, "profile": 0.1 + 0.3 * t, "hair": 0.1 + 0.2 * t,
               "hairline": 0.1 + 0.2 * t, "facial_hair": 0.1 * t}
        res.add_issue(id="light.backlit", type="light.backlit", detection=det, penalty_by_region=pen,
                      evidence={"backlight_stops": bl, "probe": "sclera" if bls is not None else "skin",
                                "background_Y_median": vals.get("background_Y_median"), "skin_Y_median": q[1],
                                "sclera_Y": vals.get("sclera_Y")},
                      affected_measurements=[TAG_CONTOUR, TAG_COLOUR, TAG_TEXTURE],
                      impact=f"Background is {bl:.1f} stops brighter than the light falling on the face (backlit): "
                             "flare/halo at the face outline makes jawline/hairline contours and skin colour less reliable.")
    return res
