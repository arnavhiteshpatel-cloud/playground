"""Filter / retouch / manipulation INDICATORS. Never conclusive: everything here is "suspected" except metadata
facts (an EXIF Software tag naming a beauty app is reported as metadata, still not proof of what was changed).

* skin smoothing: fine-scale skin texture energy compared with (a) the noise/texture level of non-skin areas of the
  same photo (background, clothes) and (b) the image's own sharpness (crisp brows/eyelids). Selective smoothing
  (beauty filters) leaves skin cleaner than the rest of the frame while edges stay sharp. Only assessed when the
  face is large enough to resolve skin texture.
* colour saturation: skin chroma (CIELAB C*ab) far outside the range of natural skin.
* geometric warp (liquify / face slimming): NOT implemented - the bent-line prototypes failed validation
  (see calibration/warp_experimental.py and README); no warp issue is emitted.
"""
from __future__ import annotations
import numpy as np

from .common import Context, weighted_quantile
from .report import DetectorResult, TAG_TEXTURE, TAG_COLOUR, TAG_H, TAG_CONTOUR, TAG_V


def texture_energy(gray: np.ndarray, weight: np.ndarray, sigma_px: float, edge_q: float = 0.8) -> float:
    """Robust SD of the band-pass residual (gray - G_sigma * gray) over weighted pixels, excluding the
    strongest-gradient (1-edge_q) fraction (feature edges)."""
    import cv2
    g = gray.astype(np.float32)
    r = g - cv2.GaussianBlur(g, (0, 0), max(sigma_px, 0.3))
    gx = cv2.Sobel(cv2.GaussianBlur(g, (0, 0), 1.0), cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(cv2.GaussianBlur(g, (0, 0), 1.0), cv2.CV_32F, 0, 1, ksize=3)
    gm = np.hypot(gx, gy)
    m = weight > 0.5
    if m.sum() < 100:
        return float("nan")
    m &= gm <= np.quantile(gm[m], edge_q)
    v = r[m]
    return float(np.median(np.abs(v - np.median(v))) * 1.4826)


def assess_integrity(ctx: Context, sharp_values: dict | None = None, noise_values: dict | None = None) -> DetectorResult:
    cfg = ctx.cfg["integrity"]
    res = DetectorResult("integrity", "suspected")
    ex = ctx.img.exif if isinstance(ctx.img.exif, dict) else {}
    vals: dict = {"editing_software": ex.get("editing_software"), "beauty_app": ex.get("beauty_app"),
                  "software": ex.get("software")}
    if ex.get("beauty_app"):
        res.add_issue(id="integrity.beauty_app_metadata", type="integrity.retouch", detection="reliable_detection",
                      penalty_by_region={"skin": 0.6, "overall": 0.2, "jaw": 0.2, "eyes": 0.15, "nose": 0.15, "lips": 0.15},
                      evidence={"software": ex.get("software"), "beauty_app": ex.get("beauty_app")},
                      affected_measurements=[TAG_TEXTURE, TAG_COLOUR, TAG_H, TAG_CONTOUR],
                      impact=f"Metadata names a face-retouching app ({ex.get('beauty_app')}): skin and possibly face "
                             "shape may have been altered; what was changed cannot be determined.")
    elif ex.get("editing_software"):
        res.add_issue(id="integrity.edited_metadata", type="integrity.edited", detection="reliable_detection",
                      penalty_by_region={"skin": 0.1}, evidence={"software": ex.get("software")},
                      affected_measurements=[TAG_COLOUR, TAG_TEXTURE], severity="info",
                      impact=f"Metadata names editing software ({ex.get('editing_software')}); edits may be global "
                             "(colour/exposure) and are not assumed to be facial retouching.")
    if ctx.face is None:
        res.values = vals
        return res

    # ---------------- skin smoothing ----------------
    v = ctx.fine
    iod_f = ctx.iod * v.s
    vals["texture_grid_iod_px"] = iod_f
    if ctx.iod >= cfg["smoothing_min_iod_px"]:
        sig = cfg["texture_band_mm"] * iod_f / 63.0
        skin = v.skin_weight * np.clip(v.region("cheeks") + v.region("forehead"), 0, 1)
        e_skin = texture_energy(v.gray * 255, skin, sig)
        brows = np.clip(v.region("brows"), 0, 1)
        e_brow = texture_energy(v.gray * 255, brows, sig, edge_q=1.0)
        bgm = v.seg("background")
        clo = v.seg("clothes")
        nonskin = None
        if bgm is not None:
            nonskin = np.maximum(bgm, clo if clo is not None else 0) * (1 - v.region("face_oval"))
        e_bg = texture_energy(v.gray * 255, nonskin, sig) if nonskin is not None else float("nan")
        Ls = weighted_quantile(v.gray * 255, skin, 0.5) if skin.sum() > 10 else float("nan")
        vals.update({"skin_texture_sd": e_skin, "brow_texture_sd": e_brow, "nonskin_texture_sd": e_bg,
                     "skin_texture_rel": e_skin / max(Ls, 1) if np.isfinite(Ls) else float("nan"),
                     "skin_to_nonskin_ratio": e_skin / e_bg if np.isfinite(e_bg) and e_bg > 0 else float("nan"),
                     "skin_to_brow_ratio": e_skin / e_brow if np.isfinite(e_brow) and e_brow > 0 else float("nan"),
                     "texture_band_px": sig})
        sharp_ok = True
        if sharp_values:
            se = sharp_values.get("sigma_excess_canon_px", 0.0)
            sharp_ok = (not np.isfinite(se)) or se <= cfg["smoothing_max_blur_excess"]
        r_ns = vals["skin_to_nonskin_ratio"]
        r_br = vals["skin_to_brow_ratio"]
        # glasses frames / other accessories over the brows add non-brow edges -> brow reference invalid
        oth = v.seg("other")
        brow_ok = not (oth is not None and brows.sum() > 0 and float((oth * brows).sum() / brows.sum()) > 0.2)
        # (A) relative to the photo's own hair-edge energy at the same band-pass scale: brows keep their texture under
        #     skin-only smoothing, so skin/brow falls (retouch sweep: 0.34-0.36 -> 0.24 -> 0.13-0.15 -> 0.09-0.10 at
        #     strength 0/0.35/0.7/1.0; global denoising 0.25-0.40; unfiltered real studio photos: see README)
        cue_a = brow_ok and np.isfinite(r_br) and r_br <= cfg["smoothing_skin_brow_ratio"]
        # (B) relative to the noise/texture floor of non-skin areas of the same photo (only when that floor is
        #     measurable: plain or heavily compressed backgrounds carry no noise to compare against)
        cue_b = np.isfinite(r_ns) and r_ns <= cfg["smoothing_skin_nonskin_ratio"] and e_bg >= cfg["smoothing_min_nonskin_sd"]
        cues = []
        if cue_a:
            cues.append(f"skin band-pass texture is {r_br:.2f}x the eyebrow-hair texture (brows crisp, skin flat)")
        if cue_b:
            cues.append(f"skin texture {e_skin:.2f} is {r_ns:.2f}x the noise/texture floor of non-skin areas")
        vals["smoothing_cues"] = cues
        vals["smoothing_brow_reference_valid"] = bool(brow_ok)
        if sharp_ok and cues:
            # downgraded to an info note: studio-photo false positives 0/152 (London) and 2/100 (3DSK), but only
            # moderate sensitivity on synthetic skin-only smoothing (see README) -> small penalty, severity info
            res.add_issue(id="integrity.skin_smoothing", type="integrity.retouch", detection="suspected",
                          severity="info",
                          penalty_by_region={"skin": 0.1},
                          evidence={"cues": cues, "skin_texture_sd": e_skin, "nonskin_texture_sd": e_bg,
                                    "brow_texture_sd": e_brow, "skin_to_brow_ratio": r_br,
                                    "skin_to_nonskin_ratio": r_ns},
                          affected_measurements=[TAG_TEXTURE],
                          impact="Skin looks smoother than the rest of this photo would allow (beauty filter, "
                                 "retouching, heavy noise reduction or makeup): skin-texture evaluation is not "
                                 "trustworthy. This is an indicator, not proof of editing.")
    else:
        vals["smoothing"] = "not_assessable: face too small to resolve skin texture"

    # ---------------- colour saturation ----------------
    cv = ctx.canon
    sw = cv.skin_weight
    if sw.sum() > 50 and not ctx.is_grayscale:
        lab = cv.lab
        C = np.hypot(lab[..., 1], lab[..., 2])
        c_med = float(weighted_quantile(C, sw, 0.5))
        vals["skin_chroma_median"] = c_med
        hsv_s = (cv.rgb.max(2).astype(np.float32) - cv.rgb.min(2)) / np.maximum(cv.rgb.max(2).astype(np.float32), 1)
        vals["image_saturation_p95"] = float(np.percentile(hsv_s, 95))
        if c_med >= cfg["skin_chroma_high"]:
            res.add_issue(id="colour.oversaturated", type="colour.saturation", detection="suspected",
                          penalty_by_region={"skin": 0.4, "lips": 0.2, "hair": 0.15},
                          evidence={"skin_chroma_median": c_med}, affected_measurements=[TAG_COLOUR],
                          impact=f"Skin chroma (C*={c_med:.0f}) is above the range of natural skin under neutral light: "
                                 "a saturation filter, colour grading or strongly coloured light is likely; colour "
                                 "evaluations are unreliable.")
        elif c_med <= cfg["skin_chroma_low"]:
            res.add_issue(id="colour.desaturated", type="colour.saturation", detection="suspected",
                          penalty_by_region={"skin": 0.4, "lips": 0.2, "hair": 0.15},
                          evidence={"skin_chroma_median": c_med}, affected_measurements=[TAG_COLOUR],
                          impact=f"Skin chroma is very low (C*={c_med:.0f}): desaturation filter or mixed lighting; "
                                 "colour evaluations are unreliable.")
    elif ctx.is_grayscale:
        vals["grayscale"] = True
        res.add_issue(id="colour.grayscale", type="colour.grayscale", detection="measured",
                      penalty_by_region={"skin": 0.5, "lips": 0.3, "hair": 0.3, "eyes": 0.05},
                      evidence={"grayscale": True}, affected_measurements=[TAG_COLOUR],
                      impact="Black-and-white image: no colour information (skin tone, lip/hair colour, redness).")

    # Geometric warp (liquify / face slimming): NOT IMPLEMENTED. Two bent-background-line detectors were tried
    # (quality/calibration/warp_experimental.py): edge chains 0/36 warped renders detected; LSD chains 3/12 at the
    # strongest warp but 28/34 false positives on natural backgrounds. No warp issue is ever emitted.
    vals["warp"] = "not_implemented"
    res.values = vals
    return res
