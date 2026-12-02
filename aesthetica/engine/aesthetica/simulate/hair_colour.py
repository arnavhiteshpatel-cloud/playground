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

from .colour import (guided_filter_color, linear_to_oklab, linear_to_srgb, srgb_to_linear,
                     to_u8, smoothstep, hex_to_oklab)
from .params import Param, parse_hex

# Reference mid-tone colours (sRGB) of natural hair shades / greys, picked from typical colour-chart swatches
# (level system 1-10) and checked visually on dev images. They define the target OKLab mid-tone.
PRESETS: dict[str, str] = {
    "jet_black": "#16120F", "soft_black": "#231B17", "dark_brown": "#3A2A20", "medium_brown": "#5A3F2D",
    "light_brown": "#7C5A40", "chestnut": "#6B3A24", "auburn": "#7A3322", "copper": "#99532F",
    "strawberry_blonde": "#C18660", "dark_blonde": "#8F6E4C", "golden_blonde": "#BC9A6C", "honey_blonde": "#B08A5E",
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
          help="Fraction of strands turned grey (salt-and-pepper). Default: 0, or 0.3 for 'salt_and_pepper'."),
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


def _skin_stats(ctx, box, lab: np.ndarray, regions=("cheek_r", "cheek_l", "forehead")) \
        -> tuple[np.ndarray, np.ndarray] | None:
    """Robust OKLab median / spread of the subject's facial skin (mesh polygons x face-skin class)."""
    from ..segment.regions import REGION_POLYGONS
    x0, y0, x1, y1 = box
    P = ctx.P - np.array([x0, y0])
    m = _poly_mask(lab.shape[:2], [P[REGION_POLYGONS[k]] for k in regions])
    m = (m > 0.5) & (ctx.mask("face_skin", box) > 0.5)
    if m.sum() < 50:
        return None
    v = lab[m]
    med = np.median(v, 0)
    mad = np.median(np.abs(v - med), 0) * 1.4826 + np.array([0.012, 0.006, 0.006])
    return med, mad


def _normconv(val: np.ndarray, w: np.ndarray, sigma: float) -> tuple[np.ndarray, np.ndarray]:
    import cv2
    num = cv2.GaussianBlur(val * w[..., None], (0, 0), sigma)
    den = cv2.GaussianBlur(w, (0, 0), sigma)
    return num / np.maximum(den, 1e-6)[..., None], den


def refine_matte(rgb_u8: np.ndarray, lab: np.ndarray, p: np.ndarray, S: float,
                 extra_bg: np.ndarray | None = None) -> tuple[np.ndarray, float]:
    """Trimap + local colour-model matting.

    Known hair = confident probability (eroded); known non-hair = confident background (+ face skin); in the
    unknown band alpha = projection of the pixel colour onto the segment between the local mean non-hair colour B
    and local mean hair colour F (OKLab, normalised convolution over ~3 % of the face size). Where F and B are
    similar (dark hair on a dark background) the colour estimate is unreliable and the segmentation probability is
    used instead. Gaps between fringe strands / curls (skin showing) get alpha ~0, strands against the background
    keep partial alpha. Finished with a light colour-guided filter."""
    import cv2
    h, w = p.shape
    k = 2 if h * w > 300_000 else 1
    small = (max(1, w // k), max(1, h // k))
    ps = cv2.resize(p, small, interpolation=cv2.INTER_AREA)
    ls = cv2.resize(lab, small, interpolation=cv2.INTER_AREA)
    e_fg = max(1, int(round(0.012 * S / k)))
    e_bg = max(1, int(round(0.006 * S / k)))
    ker = lambda r: cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1, 2 * r + 1))  # noqa: E731
    fg = cv2.erode((ps > 0.85).astype(np.uint8), ker(e_fg)).astype(np.float32)
    bgm = (ps < 0.15)
    if extra_bg is not None:
        bgm |= cv2.resize(extra_bg.astype(np.uint8), small, interpolation=cv2.INTER_NEAREST) > 0
    bg = cv2.erode(bgm.astype(np.uint8), ker(e_bg)).astype(np.float32)
    sig = max(2.0, 0.03 * S / k)
    F, dF = _normconv(ls, fg, sig)
    B, dB = _normconv(ls, bg, sig)
    F2, _ = _normconv(ls, fg, 4 * sig)
    B2, _ = _normconv(ls, bg, 4 * sig)
    F = np.where((dF < 0.05)[..., None], F2, F)
    B = np.where((dB < 0.05)[..., None], B2, B)
    F = cv2.resize(F, (w, h), interpolation=cv2.INTER_LINEAR)
    B = cv2.resize(B, (w, h), interpolation=cv2.INTER_LINEAR)
    fg = cv2.resize(fg, (w, h), interpolation=cv2.INTER_NEAREST)
    bg = cv2.resize(bg, (w, h), interpolation=cv2.INTER_NEAREST)
    d = F - B
    dd = (d * d).sum(-1)
    ac = np.clip(((lab - B) * d).sum(-1) / np.maximum(dd, 1e-6), 0.0, 1.0)
    # colour-only alpha is noisy: soften the transfer function
    ac = smoothstep(0.15, 0.85, ac)
    conf = smoothstep(0.05, 0.12, np.sqrt(dd))
    a = conf * ac + (1.0 - conf) * smoothstep(0.2, 0.8, p)
    a = np.where(fg > 0, 1.0, np.where(bg > 0, 0.0, a)).astype(np.float32)
    a *= (p > 0.03)
    rgb = rgb_u8.astype(np.float32) / 255.0
    a = guided_filter_color(rgb, a, max(1, int(round(0.004 * S))), 1e-3)
    unk = (fg == 0) & (bg == 0)
    conf_mean = float(conf[unk].mean()) if unk.any() else 1.0
    return np.clip(a, 0.0, 1.0).astype(np.float32), conf_mean


def hair_matte(ctx, box, include_facial_hair=False, include_brows=False) -> tuple[np.ndarray, dict]:
    """Soft hair matte in box coordinates and diagnostics."""
    from ..segment.regions import REGION_POLYGONS
    from .colour import rgb_u8_to_oklab
    x0, y0, x1, y1 = box
    S = ctx.face_size
    p_mc = ctx.mask("hair", box)
    try:
        p_hs = ctx.mask("hair_segmenter", box)
    except KeyError:
        p_hs = np.zeros_like(p_mc)
    zone = facial_hair_zone(ctx, box)
    if not include_facial_hair:
        # the hair segmenter also fires on beards; inside the beard zone trust it only where the multiclass model
        # (which labels beards as face skin) agrees that the pixel is hair
        p_hs = p_hs * (1.0 - zone) + np.minimum(p_hs, p_mc) * zone
    p = np.maximum(p_mc, p_hs) * ctx.own_person_weight(box)
    P = ctx.P - np.array([x0, y0])
    excl = [P[REGION_POLYGONS[k]] for k in ("eye_r", "eye_l")]
    if not include_brows:
        excl += [P[REGION_POLYGONS[k]] for k in ("brow_r", "brow_l")]
    ex = _poly_mask(p.shape, excl, dilate_px=0.012 * S)
    p = p * (1.0 - ex)
    rgb_u8 = np.asarray(ctx.rgb[y0:y1, x0:x1])
    lab = rgb_u8_to_oklab(rgb_u8)
    skin = ctx.mask("face_skin", box)
    a, conf_mean = refine_matte(rgb_u8, lab, p, S, extra_bg=(skin > 0.6) | (ex > 0.5))
    a *= (1.0 - ex)
    diag = {"hair_prob_mean_mc": float(p_mc.mean()), "hair_prob_mean_hs": float(p_hs.mean()),
            "matte_colour_confidence": conf_mean}
    # suppress skin-coloured pixels (scalp showing through short/sparse hair) when hair and skin colours are well
    # separated (never for e.g. blonde hair on fair skin)
    st = _skin_stats(ctx, box, lab)
    if st is not None and (a > 0.8).sum() > 100:
        med, mad = st
        hv = lab[a > 0.8]
        hm = np.median(hv, 0)
        hmad = np.median(np.abs(hv - hm), 0) * 1.4826 + np.array([0.04, 0.01, 0.01])
        sep = float(np.linalg.norm(hm - med))          # OKLab distance hair vs skin
        diag["hair_skin_separation"] = sep
        if sep > 0.12:
            # a pixel that is closer (in robust units) to the subject's skin - cheeks or forehead - than to the
            # hair colour is skin showing through (sparse hairline, scalp, gaps between curls)
            d_skin = np.sqrt((((lab - med) / mad) ** 2).sum(-1))
            st_f = _skin_stats(ctx, box, lab, ("forehead",))
            if st_f is not None:
                d_skin = np.minimum(d_skin, np.sqrt((((lab - st_f[0]) / st_f[1]) ** 2).sum(-1)))
            d_hair = np.sqrt((((lab - hm) / hmad) ** 2).sum(-1))
            skin_like = smoothstep(0.0, 2.5, d_hair - d_skin) * (1.0 - smoothstep(3.0, 6.0, d_skin))
            a *= (1.0 - 0.9 * skin_like)
    a = np.clip(a, 0.0, 1.0).astype(np.float32)
    a[a < 0.01] = 0.0
    diag.update({"matte_area_px": float(a.sum()), "matte_area_rel_face": float(a.sum() / max(1.0, S * S))})
    return a, diag


def _foreground(rgb_lin: np.ndarray, alpha: np.ndarray, sigma: float) -> np.ndarray:
    """Estimated pure-hair colour F (linear RGB) for every pixel: the pixel itself where the matte is confident,
    a normalised-convolution average of nearby confident hair elsewhere (so soft edges are recoloured as
    alpha * (F' - F) instead of transforming the background/skin colour mixed into them)."""
    import cv2
    w = (alpha > 0.85).astype(np.float32)
    num = cv2.GaussianBlur(rgb_lin * w[..., None], (0, 0), sigma)
    den = cv2.GaussianBlur(w, (0, 0), sigma)[..., None]
    glob = (rgb_lin * w[..., None]).sum((0, 1)) / max(1.0, w.sum())
    smooth = np.where(den > 1e-3, num / np.maximum(den, 1e-6), glob)
    t = smoothstep(0.55, 0.95, alpha)[..., None]
    return (smooth * (1 - t) + rgb_lin * t).astype(np.float32)


def flow_field(L: np.ndarray, sigma: float) -> tuple[np.ndarray, np.ndarray]:
    """Dominant local orientation (unit vectors along strands) from the structure tensor of L."""
    import cv2
    gx = cv2.Sobel(L, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(L, cv2.CV_32F, 0, 1, ksize=3)
    jxx = cv2.GaussianBlur(gx * gx, (0, 0), sigma)
    jyy = cv2.GaussianBlur(gy * gy, (0, 0), sigma)
    jxy = cv2.GaussianBlur(gx * gy, (0, 0), sigma)
    th = 0.5 * np.arctan2(2 * jxy, jxx - jyy) + np.pi / 2       # gradient direction + 90 deg = strand direction
    return np.cos(th).astype(np.float32), np.sin(th).astype(np.float32)


def lic(noise: np.ndarray, vx: np.ndarray, vy: np.ndarray, steps: int = 10, step: float = 1.0) -> np.ndarray:
    """Line-integral convolution: average ``noise`` along the streamlines of (vx, vy) (both directions)."""
    import cv2
    h, w = noise.shape
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    acc = noise.copy()
    for sgn in (1.0, -1.0):
        px, py = xx.copy(), yy.copy()
        dx, dy = vx * sgn, vy * sgn
        for _ in range(steps):
            px += dx * step
            py += dy * step
            acc += cv2.remap(noise, px, py, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
            ndx = cv2.remap(vx, px, py, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
            ndy = cv2.remap(vy, px, py, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
            flip = np.where(ndx * dx + ndy * dy < 0, -1.0, 1.0).astype(np.float32)  # orientation -> direction
            dx, dy = ndx * flip, ndy * flip
    return acc / (2 * steps + 1)


def strand_noise(L: np.ndarray, alpha: np.ndarray, rng: np.random.Generator, face_size: float) -> np.ndarray:
    """Zero-mean, unit-variance strand-like noise following the local hair flow."""
    vx, vy = flow_field(L, max(2.0, 0.012 * face_size))
    n = rng.standard_normal(L.shape).astype(np.float32)
    out = lic(n, vx, vy, steps=max(4, int(0.02 * face_size)), step=1.0)
    m = alpha > 0.3
    return (out - out[m].mean()) / (out[m].std() + 1e-6) if m.any() else out


def _soft_clip(v: np.ndarray, knee: float = 0.8) -> np.ndarray:
    return np.where(v > knee, knee + (1 - knee) * np.tanh((v - knee) / (1 - knee)), v)


def recolour(rgb_u8: np.ndarray, alpha: np.ndarray, target_rgb: tuple | None, strength: float = 1.0,
             grey_fraction: float = 0.0, rng: np.random.Generator | None = None,
             grey_rgb: tuple = (160, 160, 156), face_size: float = 400.0) -> tuple[np.ndarray, dict]:
    """Recolour pixels under ``alpha`` towards ``target_rgb`` keeping the hair's own texture.

    Reflectance model (linear RGB): hair = diffuse (pigment colour x shading) + specular sheen (nearly neutral,
    independent of pigment). Per pixel the local mean luminance Y_lo (strand scale) is the diffuse level; darker
    detail (shadows between strands) is kept *relative* to it, brighter detail (sheen) is kept close to *absolute*
    (so dark->light does not blow highlights to white and light->dark does not keep a washed-out sheen). Broad
    shading (curls, locks, head shape) scales as (Y_lo/Y_med)^gamma around the target luminance.
    ``target_rgb=None`` keeps the original colour (salt-and-pepper: only some strands turn grey). Pixels whose
    estimated hair colour is an outlier of the hair colour distribution are faded out of the matte."""
    import cv2
    from .colour import luminance
    lin = srgb_to_linear(rgb_u8)
    w = alpha ** 2 * (alpha > 0.6)
    if w.sum() < 50:
        w = alpha
    if w.sum() < 1:
        return rgb_u8.copy(), {"empty": True}
    F = _foreground(lin, alpha, max(2.0, 0.012 * face_size))
    lab = linear_to_oklab(F)
    L, A, B = lab[..., 0], lab[..., 1], lab[..., 2]
    sel = w > 0
    # --- outlier suppression in OKLab
    order = np.argsort(L[sel])
    cw = np.cumsum(w[sel][order])
    L_med = float(L[sel][order][np.searchsorted(cw, cw[-1] / 2)])
    a_m = float((A * w).sum() / w.sum())
    b_m = float((B * w).sum() / w.sum())
    q = np.quantile(L[sel], [0.1, 0.9])
    sL = max(0.035, float(q[1] - q[0]) / 2.56)
    sa = max(0.012, float(np.median(np.abs(A[sel] - a_m))) * 1.48)
    sb = max(0.012, float(np.median(np.abs(B[sel] - b_m))) * 1.48)
    dn = np.sqrt(((L - L_med) / sL) ** 2 + ((A - a_m) / sa) ** 2 + ((B - b_m) / sb) ** 2)
    # only the uncertain matte band is pruned: confidently segmented hair keeps every strand (e.g. red highlights
    # in brown hair must be recoloured too)
    keep = 1.0 - smoothstep(5.0, 8.0, dn) * (alpha < 0.95)
    alpha = alpha * keep
    alpha[alpha < 0.01] = 0.0
    out_frac = float(((alpha == 0) & sel).sum() / max(1, sel.sum()))
    # --- luminance decomposition
    Y = np.maximum(luminance(F), 1e-5)
    wa = np.maximum(alpha, 1e-4)
    sig = max(1.5, 0.004 * face_size)
    Y_lo = cv2.GaussianBlur(Y * wa, (0, 0), sig) / np.maximum(cv2.GaussianBlur(wa, (0, 0), sig), 1e-6)
    Y_lo = np.maximum(Y_lo, 1e-4)
    Ys = Y[sel]
    o = np.argsort(Ys)
    cwy = np.cumsum(w[sel][o])
    Y_med = float(Ys[o][np.searchsorted(cwy, cwy[-1] / 2)])
    info = {"hair_L_median": L_med, "hair_Y_median": Y_med, "hair_L_spread": sL, "outlier_fraction": out_frac}
    excess = Y - Y_lo
    if target_rgb is None:                     # keep the base colour (greying only)
        Fn = F.copy()
        info.update({"target_L": L_med, "lightness_gain": 1.0, "target_chroma": float(np.hypot(a_m, b_m))})
        D_new, k_rel = Y_lo, np.ones_like(Y)
    else:
        t_lin = srgb_to_linear(np.array([[target_rgb]], np.uint8))[0, 0]
        Y_t = max(float(luminance(t_lin[None, None])[0, 0]), 1e-4)
        c_t = t_lin / Y_t
        gamma = 0.8 if Y_t > Y_med else 1.0
        ratio = np.clip(Y_lo / max(Y_med, 1e-4), 0.08, 8.0)
        D_new = Y_t * ratio ** gamma
        k_rel = D_new / Y_lo
        # lighter hair is more translucent: shadows between strands get shallower when lightening a lot
        rho = np.clip(k_rel ** -0.3, 0.45, 1.0)
        diffuse = D_new * (1.0 + rho * np.minimum(excess, 0.0) / Y_lo)
        kappa = np.clip(k_rel ** 0.3, 0.5, 1.25)
        spec = np.maximum(excess, 0.0) * kappa
        spec_col = 0.9 + 0.1 * c_t                     # sheen: near-neutral, slightly tinted
        # brightly lit areas of a shade read paler (towards neutral), as on real hair
        pale = (0.55 * smoothstep(Y_t, 3.0 * Y_t, D_new))[..., None]
        chrom = c_t * (1 - pale) + pale
        Fn = diffuse[..., None] * chrom + spec[..., None] * spec_col
        tl = hex_to_oklab(target_rgb)
        info.update({"target_L": float(tl[0]), "lightness_gain": float(np.median(k_rel[sel]) ** (1 / 3)),
                     "target_chroma": float(np.hypot(tl[1], tl[2]))})
    if grey_fraction > 0:
        rng = rng or np.random.default_rng(0)
        # brighter strands go grey first (high-pass luminance) + a little seeded fine noise
        # grey strands: line-integral convolution of seeded noise along the hair's own flow direction gives
        # coherent strand-like streaks; brighter existing strands are slightly preferred
        strands = strand_noise(L, alpha, rng, face_size)
        hp = cv2.GaussianBlur(L, (0, 0), 1.0) - cv2.GaussianBlur(L, (0, 0), max(2.0, 0.004 * face_size))
        score = strands + 0.35 * hp / (hp[sel].std() + 1e-6)
        thr = np.quantile(score[sel], 1.0 - grey_fraction)
        gm = smoothstep(thr - 0.35, thr + 0.35, score)
        g_lin = srgb_to_linear(np.array([[grey_rgb]], np.uint8))[0, 0]
        Yg = float(luminance(g_lin[None, None])[0, 0])
        Yg *= float(np.clip((Y_med / 0.08) ** 0.3, 0.6, 1.0))   # fine grey strands in very dark hair read darker
        ratio = np.clip(Y_lo / max(Y_med, 1e-4), 0.08, 8.0)
        Dg = Yg * ratio ** 0.8
        grey = (Dg * (1.0 + 0.6 * np.minimum(excess, 0.0) / Y_lo))[..., None] * (g_lin / Yg) \
            + (np.maximum(excess, 0.0) * 0.9)[..., None]
        Fn = Fn * (1 - gm[..., None]) + grey * gm[..., None]
        info["grey_fraction"] = grey_fraction
    Fn = _soft_clip(np.maximum(Fn, 0.0))
    k = (alpha * strength)[..., None]
    mix = np.clip(lin + k * (Fn - F), 0, 1)
    res = to_u8(linear_to_srgb(mix))
    res[alpha <= 0] = rgb_u8[alpha <= 0]
    info["alpha"] = alpha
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
    keep_base = p["preset"] == "salt_and_pepper" and p["color_hex"] is None
    if grey is None:
        grey = 0.3 if keep_base else 0.0
    if keep_base:
        target = None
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
    if diag["matte_area_rel_face"] < 0.03:  # noqa: SIM102
        warnings.append("Very little hair was detected (bald or shaved scalp, hat, or a segmentation failure); "
                        "the image is mostly unchanged.")
    rgb = np.asarray(ctx.rgb[y0:y1, x0:x1])
    rec, info = recolour(rgb, alpha, target, p["strength"], grey, ctx.rng("hair_grey", p.get("seed", 0)),
                         face_size=S)
    alpha = info.pop("alpha", alpha)
    if 0.03 <= diag["matte_area_rel_face"] < 0.2:
        warnings.append("Short or sparse hair: scalp and skin show through, so the colour change is approximate.")
    if not info.get("empty"):
        if info["hair_L_median"] < 0.3 and info["target_L"] > 0.6:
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


def availability() -> dict:
    return {"presets": list(PRESETS), "fashion": sorted(FASHION), "greys": sorted(GREY_PRESETS)}
