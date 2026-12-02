"""Hair colour / tone simulation.

Pipeline
--------
1. Hair probability: max of the MediaPipe multiclass "hair" class and the dedicated hair segmenter
   (both from ``aesthetica.segment``); the hair segmenter also labels beards, so it is gated out of the lower face
   (face oval below the subnasale, dilated, plus the neck strip). Brows and eyes are excluded (mesh polygons).
2. Soft matte: colour-guided filter (He et al.) of the probability on the photo (radius ~0.9 % of the face size),
   so the matte follows strands and silhouette detail; then a smoothstep to suppress low-confidence haze.
3. Recolour in OKLab: lightness L' = L_t + g (L - L_med) with g = (L_t/L_med)^0.7 (clipped) - the
   hair's own luminance texture (strands, shine, shadows) is kept and rescaled to the target tone; chroma follows
   the target hue with a lightness-dependent profile (desaturated shadows and highlights), soft highlight roll-off.
4. Optional grey blending (salt-and-pepper): a fraction of the brighter strands (high-pass luminance + seeded
   strand noise) turn grey/white.
5. Composite out = orig + alpha * strength * (recoloured - orig); every pixel with alpha = 0 is bit-identical.
"""
from __future__ import annotations

import numpy as np

from .colour import (guided_filter_color, linear_to_oklab, linear_to_srgb, oklab_to_linear, srgb_to_linear,
                     to_u8, smoothstep, hex_to_oklab)
from .params import Param, parse_hex

# Reference mid-tone colours (sRGB) of natural hair shades / greys, picked from typical colour-chart swatches
# (level system 1-10) and checked visually on dev images. They define the target OKLab mid-tone.
PRESETS: dict[str, str] = {
    "jet_black": "#16120F", "soft_black": "#231B17", "dark_brown": "#3A2A20", "medium_brown": "#5A3F2D",
    "light_brown": "#7C5A40", "chestnut": "#6B3A24", "auburn": "#7A3322", "copper": "#A04E28",
    "strawberry_blonde": "#C18660", "dark_blonde": "#8F6E4C", "golden_blonde": "#C49A62", "honey_blonde": "#B88A55",
    "ash_blonde": "#A8987F", "platinum_blonde": "#DCD3C2", "silver_grey": "#A9A9A6", "salt_and_pepper": "#6E6A66",
    "white": "#E6E4DE", "burgundy": "#5E1F2B", "pastel_pink": "#D9A1AC", "denim_blue": "#4A5F80",
}
GREY_PRESETS = {"silver_grey", "white", "salt_and_pepper"}
FASHION = {"burgundy", "pastel_pink", "denim_blue"}

SPECS = (
    Param("preset", "enum", None, choices=tuple(PRESETS), nullable=True,
          help="Natural shade / grey preset. Ignored when color_hex is given."),
    Param("color_hex", "color", None, aliases=("colour_hex", "color", "colour"), nullable=True,
          help="Custom target mid-tone '#RRGGBB'."),
    Param("strength", "float", 1.0, 0.0, 1.0, help="Blend between original (0) and full recolour (1)."),
    Param("grey_fraction", "float", None, 0.0, 1.0, nullable=True,
          help="Fraction of strands turned grey (salt-and-pepper). Default: 0, or 0.45 for 'salt_and_pepper'."),
    Param("gradient", "enum", "none", choices=("none", "ombre", "roots"),
          help="ombre: original at the top, new colour towards the ends; roots: keeps ~1 cm of original roots."),
    Param("include_facial_hair", "bool", False, help="Also recolour beard/moustache (default: head hair only)."),
    Param("include_brows", "bool", False, help="Also recolour eyebrows."),
)


def _poly_mask(shape, polys, dilate_px: float = 0.0) -> np.ndarray:
    import cv2
    m = np.zeros(shape, np.uint8)
    for p in polys:
        cv2.fillPoly(m, [np.round(np.asarray(p) * 4).astype(np.int32)], 255, lineType=cv2.LINE_AA, shift=2)
    m = m.astype(np.float32) / 255.0
    if dilate_px > 0.5:
        k = int(2 * round(dilate_px) + 1)
        m = cv2.dilate(m, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)))
    return m


def facial_hair_zone(ctx, box) -> np.ndarray:
    """Soft mask of the beard-bearing zone (face oval below the subnasale + neck), in box coordinates."""
    import cv2
    from ..segment.regions import FACE_OVAL, derived_polygons
    x0, y0, x1, y1 = box
    P = ctx.P - np.array([x0, y0])
    S = ctx.face_size
    up = ctx.up_vector()
    sub = P[2]
    oval = P[FACE_OVAL]
    c = oval.mean(0)
    oval_d = c + (oval - c) * 1.10
    m_oval = _poly_mask((y1 - y0, x1 - x0), [oval_d])
    yy, xx = np.mgrid[0:y1 - y0, 0:x1 - x0].astype(np.float32)
    below = ((xx - sub[0]) * up[0] + (yy - sub[1]) * up[1]) < 0.0
    neck = derived_polygons(ctx.P)["neck"] - np.array([x0, y0])
    m = np.maximum(m_oval * below, _poly_mask(m_oval.shape, [neck]))
    return cv2.GaussianBlur(m, (0, 0), 0.01 * S + 0.5)


def hair_matte(ctx, box, include_facial_hair=False, include_brows=False) -> tuple[np.ndarray, dict]:
    """Soft hair matte in box coordinates and diagnostics."""
    from ..segment.regions import REGION_POLYGONS
    x0, y0, x1, y1 = box
    S = ctx.face_size
    p_mc = ctx.mask("hair", box)
    try:
        p_hs = ctx.mask("hair_segmenter", box)
    except KeyError:
        p_hs = np.zeros_like(p_mc)
    zone = facial_hair_zone(ctx, box)
    if not include_facial_hair:
        p_hs = p_hs * (1.0 - zone)
        p_mc = p_mc * (1.0 - zone)
    p = np.maximum(p_mc, p_hs)
    P = ctx.P - np.array([x0, y0])
    excl = [P[REGION_POLYGONS[k]] for k in ("eye_r", "eye_l")]
    if not include_brows:
        excl += [P[REGION_POLYGONS[k]] for k in ("brow_r", "brow_l")]
    ex = _poly_mask(p.shape, excl, dilate_px=0.012 * S)
    p = p * (1.0 - ex)
    rgb = np.asarray(ctx.rgb[y0:y1, x0:x1], np.float32) / 255.0
    r = max(2, int(round(0.009 * S)))
    a = guided_filter_color(rgb, p, r, 2e-3)
    a = smoothstep(0.12, 0.88, a) * (p > 0.02)            # no haze far from any hair probability
    a *= (1.0 - ex)
    if not include_facial_hair:
        a *= (1.0 - zone)
    a = np.clip(a, 0.0, 1.0).astype(np.float32)
    a[a < 0.01] = 0.0
    diag = {"hair_prob_mean_mc": float(p_mc.mean()), "hair_prob_mean_hs": float(p_hs.mean()),
            "matte_area_px": float(a.sum()), "matte_area_rel_face": float(a.sum() / max(1.0, S * S))}
    return a, diag


def recolour(rgb_u8: np.ndarray, alpha: np.ndarray, target_rgb: tuple, strength: float = 1.0,
             grey_fraction: float = 0.0, rng: np.random.Generator | None = None,
             grey_rgb: tuple = (200, 200, 198)) -> tuple[np.ndarray, dict]:
    """Recolour pixels under ``alpha`` towards ``target_rgb`` keeping the luminance texture."""
    import cv2
    lin = srgb_to_linear(rgb_u8)
    lab = linear_to_oklab(lin)
    L, A, B = lab[..., 0], lab[..., 1], lab[..., 2]
    w = alpha ** 2 * (alpha > 0.6)
    if w.sum() < 50:
        w = alpha
    if w.sum() < 1:
        return rgb_u8.copy(), {"empty": True}
    order = np.argsort(L[w > 0])
    cw = np.cumsum(w[w > 0][order])
    L_med = float(L[w > 0][order][np.searchsorted(cw, cw[-1] / 2)])
    a_m = float((A * w).sum() / w.sum())
    b_m = float((B * w).sum() / w.sum())
    tl = hex_to_oklab(target_rgb)
    L_t, a_t, b_t = float(tl[0]), float(tl[1]), float(tl[2])
    C_t = float(np.hypot(a_t, b_t))
    h_t = float(np.arctan2(b_t, a_t))
    g = float(np.clip((L_t / max(L_med, 0.05)) ** 0.7, 0.45, 2.4))
    Ln = L_t + g * (L - L_med)
    # soft roll-off near white and black
    hi = 0.86
    Ln = np.where(Ln > hi, hi + (0.985 - hi) * np.tanh((Ln - hi) / (0.985 - hi)), Ln)
    lo = 0.06
    Ln = np.where(Ln < lo, lo * np.exp((Ln - lo) / lo), Ln)
    # chroma profile: full at the target lightness, lower in deep shadows and highlights
    rel = (Ln - L_t)
    prof = np.where(rel < 0, np.clip(1.0 + rel / max(L_t, 0.08), 0.35, 1.0),
                    np.clip(1.0 - rel / max(1.0 - L_t, 0.08), 0.25, 1.0))
    # keep a little of the original chroma variation (strand-to-strand differences)
    dA, dB = (A - a_m) * 0.35, (B - b_m) * 0.35
    Cn = C_t * prof
    An = Cn * np.cos(h_t) + dA
    Bn = Cn * np.sin(h_t) + dB
    lab_n = np.stack([Ln, An, Bn], -1)
    info = {"hair_L_median": L_med, "target_L": L_t, "lightness_gain": g, "target_chroma": C_t}
    if grey_fraction > 0:
        rng = rng or np.random.default_rng(0)
        # brighter strands go grey first (high-pass luminance) + seeded strand noise along the dominant direction
        hp = L - cv2.GaussianBlur(L, (0, 0), 2.0)
        noise = rng.standard_normal(L.shape).astype(np.float32)
        noise = cv2.GaussianBlur(noise, (0, 0), sigmaX=0.8, sigmaY=4.0)
        noise /= noise.std() + 1e-6
        score = hp / (hp[w > 0].std() + 1e-6) + 0.8 * noise
        thr = np.quantile(score[w > 0], 1.0 - grey_fraction)
        gm = smoothstep(thr - 0.35, thr + 0.35, score)
        gl = hex_to_oklab(grey_rgb)
        Lg = np.clip(float(gl[0]) + 0.9 * (L - L_med) * g, 0.25, 0.97)
        lab_g = np.stack([Lg, np.full_like(L, gl[1]) + dA * 0.2, np.full_like(L, gl[2]) + dB * 0.2], -1)
        lab_n = lab_n * (1 - gm[..., None]) + lab_g * gm[..., None]
        info["grey_fraction"] = grey_fraction
    out_lin = oklab_to_linear(lab_n)
    k = (alpha * strength)[..., None]
    mix = lin + k * (np.clip(out_lin, 0, 1) - lin)
    res = to_u8(linear_to_srgb(mix))
    res[alpha <= 0] = rgb_u8[alpha <= 0]
    return res, info


def run(ctx, p: dict) -> dict:
    notes, warnings = [], []
    if p["color_hex"] is not None:
        target = parse_hex(p["color_hex"])
        name = p["color_hex"]
    elif p["preset"] is not None:
        target = parse_hex(PRESETS[p["preset"]])
        name = p["preset"]
    else:
        from .errors import SimulationParamError
        raise SimulationParamError("hair_colour: give either 'preset' or 'color_hex'", kind="hair_colour",
                                   param="preset", valid=sorted(PRESETS))
    grey = p["grey_fraction"]
    if grey is None:
        grey = 0.45 if p["preset"] == "salt_and_pepper" and p["color_hex"] is None else 0.0
    box = ctx.roi(3.4, 0.05)
    x0, y0, x1, y1 = box
    alpha, diag = hair_matte(ctx, box, p["include_facial_hair"], p["include_brows"])
    S = ctx.face_size
    if p["gradient"] != "none":
        up = ctx.up_vector()
        P = ctx.P - np.array([x0, y0])
        yy, xx = np.mgrid[0:y1 - y0, 0:x1 - x0].astype(np.float32)
        d = -((xx - P[10][0]) * up[0] + (yy - P[10][1]) * up[1])     # distance below the mesh top (px)
        if p["gradient"] == "ombre":
            ramp = smoothstep(0.15 * S, 0.75 * S, d)
        else:  # roots: keep ~1 cm of original colour next to the visible scalp/forehead skin (regrowth look)
            import cv2
            cm = ctx.iod / 6.3
            skin = (ctx.mask("face_skin", box) > 0.5).astype(np.uint8)
            skin[(d > 0.25 * S)] = 0                          # only the upper face / hairline
            dist = cv2.distanceTransform(1 - skin, cv2.DIST_L2, 5)
            ramp = smoothstep(0.5 * cm, 1.3 * cm, dist)
        alpha = alpha * ramp
    if diag["matte_area_rel_face"] < 0.03:
        warnings.append("Very little hair was detected (bald or shaved scalp, hat, or a segmentation failure); "
                        "the image is mostly unchanged.")
    rgb = np.asarray(ctx.rgb[y0:y1, x0:x1])
    rec, info = recolour(rgb, alpha, target, p["strength"], grey, ctx.rng("hair_grey", p.get("seed", 0)))
    if not info.get("empty"):
        if info["hair_L_median"] < 0.22 and info["target_L"] > 0.6:
            warnings.append("Lightening very dark hair: the photo holds little strand detail in dark hair, so a "
                            "light shade can look flat or noisy. Real bleaching results also vary.")
    out = np.array(ctx.rgb)
    out[y0:y1, x0:x1] = rec
    full_alpha = np.zeros((ctx.H, ctx.W), np.float32)
    full_alpha[y0:y1, x0:x1] = alpha
    if name in FASHION:
        notes.append("Fashion shade: real results depend on pre-lightening and the starting colour.")
    notes.append("Hair region from MediaPipe hair segmentation; edges are soft-matted. Accuracy is lower on some "
                  "hair textures (e.g. tightly coiled hair) and where hair meets a background of similar colour.")
    return {"image": out, "edit_mask": full_alpha, "notes": notes, "warnings": warnings,
            "diagnostics": {**diag, **{k: v for k, v in info.items() if k != "empty"}, "target": name}}
