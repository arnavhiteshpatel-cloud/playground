"""Eyebrows: density fill, thickness, tail extension, arch / position tweaks and tint.

* Geometry from the mesh brow contours (upper 70-63-105-66-107 / lower 46-53-52-65-55 and their mirrors).
* Shape changes (position, arch, thinning) are local smooth warps (``warp.py``) with the eye contours anchored, so
  eyes and lids do not move; the brow hairs move with their skin.
* Fuller / filled / extended brows: hair-stroke synthesis inside the target brow shape (original shape widened
  downward by ``thickness_delta`` x 2.2 mm, tail extended along the brow curve), roots weighted towards sparse
  areas (existing brow hair is estimated from darkness relative to a morphologically closed skin background),
  growth directions follow brow anatomy (head: upward; body: upward-lateral below the mid-line and
  downward-lateral above it; tail: along the brow), colour from the subject's own brow hair (or tint). A faint
  'powder' layer under the strokes reads as a pencil/powder fill.
* Tint: existing brow hair pixels are shifted towards the tint colour (multiplicative, luminance texture kept).
"""
from __future__ import annotations

import numpy as np

from .colour import linear_to_srgb, luminance, smoothstep, srgb_to_linear, to_u8
from .params import Param, parse_hex

UPPER_R = [70, 63, 105, 66, 107]
LOWER_R = [46, 53, 52, 65, 55]
UPPER_L = [300, 293, 334, 296, 336]
LOWER_L = [276, 283, 282, 295, 285]
EYE_R = [33, 246, 161, 160, 159, 158, 157, 173, 133, 155, 154, 153, 145, 144, 163, 7]
EYE_L = [263, 466, 388, 387, 386, 385, 384, 398, 362, 382, 381, 380, 374, 373, 390, 249]

SPECS = (
    Param("thickness_delta", "float", 0.0, -1.0, 1.0, aliases=("thickness",),
          help="-1 thinner (lower edge raised ~1.5 mm) .. +1 fuller (lower edge extended ~2.2 mm)."),
    Param("fill", "float", None, 0.0, 1.0, nullable=True, aliases=("density",),
          help="Fill sparse areas with hair strokes (default 0.5 if fuller, else 0)."),
    Param("tail_extension_mm", "float", 0.0, 0.0, 10.0, help="Extend the brow tail along its curve."),
    Param("arch_lift_mm", "float", 0.0, -3.0, 3.0, help="Raise (+) / lower (-) the arch peak."),
    Param("position_mm", "float", 0.0, -3.0, 3.0, help="Raise (+) / lower (-) the whole brow."),
    Param("tint_color_hex", "color", None, aliases=("tint_colour_hex", "color_hex", "colour_hex"), nullable=True),
    Param("tint_strength", "float", 0.0, 0.0, 1.0, help="Brow tint / tinted gel strength."),
    Param("side", "enum", "both", choices=("both", "right", "left"),
          help="Subject's right/left brow only (e.g. to preview evening out a sparse side)."),
)


def _brow_hair_map(lin: np.ndarray, mm: float) -> np.ndarray:
    """0..1 darkness of hair relative to the closed (hair-removed) skin background."""
    import cv2
    Y = luminance(lin)
    r = max(2, int(round(1.5 * mm)))
    ker = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1, 2 * r + 1))
    bg = cv2.GaussianBlur(cv2.morphologyEx(Y, cv2.MORPH_CLOSE, ker), (0, 0), 1.0 * mm)
    return smoothstep(0.06, 0.30, 1.0 - Y / np.maximum(bg, 1e-4))


def _poly(shape, pts) -> np.ndarray:
    import cv2
    m = np.zeros(shape, np.uint8)
    cv2.fillPoly(m, [np.round(np.asarray(pts) * 4).astype(np.int32)], 255, lineType=cv2.LINE_AA, shift=2)
    return m.astype(np.float32) / 255.0


def run(ctx, p: dict) -> dict:
    import cv2
    from .warp import apply_warp, displacement_field, jacobian_min, warp_points
    notes, warnings = [], []
    mm = ctx.iod / 63.0
    sides = {"right": (UPPER_R, LOWER_R, EYE_R), "left": (UPPER_L, LOWER_L, EYE_L)}
    use = list(sides) if p["side"] == "both" else [p["side"]]
    if any(i.startswith("occlusion.hair") and ("brow" in i or "forehead" in i) for i in ctx.quality_issue_ids()):
        warnings.append("Hair partly covers the brows in this photo; the brow edit may look unnatural there.")
    P = ctx.P
    allb = np.vstack([P[UPPER_R + LOWER_R + UPPER_L + LOWER_L], P[EYE_R + EYE_L]])
    pad = 14 * mm + p["tail_extension_mm"] * mm
    x0 = int(max(0, allb[:, 0].min() - pad)); x1 = int(min(ctx.W, allb[:, 0].max() + pad))
    y0 = int(max(0, allb[:, 1].min() - pad)); y1 = int(min(ctx.H, allb[:, 1].max() + 0.5 * pad))
    box = (x0, y0, x1, y1)
    off = np.array([x0, y0])
    rgb = np.asarray(ctx.rgb[y0:y1, x0:x1]).copy()
    h, w = rgb.shape[:2]
    up = ctx.up_vector()

    # ---------------- warps: position, arch, thinning
    ctrl, disp = [], []
    for s in use:
        U, L, E = sides[s]
        Up, Lp = P[U] - off, P[L] - off
        arch_w = np.array([0.35, 0.8, 1.0, 0.45, 0.0])            # tail .. head
        for k in range(5):
            d_pos = up * p["position_mm"] * mm
            d_arch = up * p["arch_lift_mm"] * mm * arch_w[k]
            ctrl += [Up[k], Lp[k]]
            thin = max(0.0, -p["thickness_delta"]) * 1.5 * mm
            disp += [d_pos + d_arch, d_pos + d_arch + up * thin]
    field = None
    moved = np.zeros((h, w), np.float32)
    if any(np.linalg.norm(d) > 0.05 for d in disp):
        anchors = [P[i] - off for i in EYE_R + EYE_L]
        field = displacement_field((h, w), np.array(ctrl), np.array(disp), sigma=3.0 * mm,
                                   anchors=np.array(anchors), anchor_sigma=1.6 * mm, w_bg=0.01)
        jmin = jacobian_min(field)
        rgb, moved = apply_warp(rgb, field)
        if jmin <= 0.2:
            warnings.append("Large brow shape change: some local stretching may be visible.")
    lin = srgb_to_linear(rgb)
    Pw = {}
    for s in use:
        U, L, E = sides[s]
        Up, Lp = P[U] - off, P[L] - off
        if field is not None:
            Up, Lp = warp_points(Up, field), warp_points(Lp, field)
        Pw[s] = (Up.astype(np.float64), Lp.astype(np.float64))

    # ---------------- existing hair, colour
    hairmap = _brow_hair_map(lin, mm)
    orig_poly = np.zeros((h, w), np.float32)
    for s in use:
        Up, Lp = Pw[s]
        orig_poly = np.maximum(orig_poly, _poly((h, w), np.vstack([Up, Lp[::-1]])))
    k = int(2 * round(1.5 * mm) + 1)
    near = cv2.dilate(orig_poly, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)))
    hm = hairmap * near
    v = lin[(near > 0.5) & (hairmap > 0.3)]
    if len(v) > 20:
        Yv = luminance(v)
        hair_lin = np.median(v[Yv <= np.quantile(Yv, 0.3)], 0)
    else:
        hair_lin = srgb_to_linear(np.array([60, 45, 35], np.uint8))
    tint = None
    if p["tint_color_hex"] is not None:
        tint = srgb_to_linear(np.array(parse_hex(p["tint_color_hex"]), np.uint8))
    out = lin.copy()
    # ---------------- tint existing hair
    if p["tint_strength"] > 0:
        tgt = tint if tint is not None else hair_lin * 0.55
        ratio = np.clip(tgt / np.maximum(hair_lin, 1e-4), 0.2, 3.0)
        a = (p["tint_strength"] * hm)[..., None]
        out = out * (1 - a + a * ratio[None, None])
    stroke_col = (tint if (tint is not None and p["tint_strength"] > 0) else hair_lin)
    # ---------------- strokes
    fill = p["fill"] if p["fill"] is not None else (0.5 if p["thickness_delta"] > 0 else 0.0)
    grow = max(0.0, p["thickness_delta"])
    tail = p["tail_extension_mm"]
    total_cov = np.zeros((h, w), np.float32)
    rng = ctx.rng("brows", p.get("seed", 0))
    if fill > 0 or grow > 0 or tail > 0:
        Yb = luminance(out)
        ref = float(np.median(Yb[(near > 0.5) & (hairmap < 0.1)])) if ((near > 0.5) & (hairmap < 0.1)).sum() > 20 \
            else float(np.median(Yb))
        illum = np.clip(cv2.GaussianBlur(Yb, (0, 0), 4 * mm) / max(ref, 1e-4), 0.5, 1.5)
        ss = 3
        for s in use:
            Up, Lp = Pw[s]
            C = (Up + Lp) / 2
            # target shape: lower edge pushed down (more in the body/head), small upward growth, tail extension
            nrm = np.array([up] * 5)
            taper = np.array([0.45, 0.85, 1.0, 1.0, 0.8])
            Lt = Lp - nrm * (grow * 2.2 * mm * taper)[:, None]
            Ut = Up + nrm * (grow * 0.4 * mm * taper)[:, None]
            tdir = C[0] - C[1]
            tdir /= np.linalg.norm(tdir) + 1e-9
            tdir = tdir - up * 0.25            # tails curve slightly downward
            tdir /= np.linalg.norm(tdir)
            tip = C[0] + tdir * tail * mm
            poly = np.vstack([tip[None], Ut, Lt[::-1]]) if tail > 0 else np.vstack([Ut, Lt[::-1]])
            target = cv2.GaussianBlur(_poly((h, w), poly), (0, 0), 0.6 * mm)
            new_area = np.clip(target - orig_poly, 0, 1)
            wgt = np.clip(new_area + fill * target * (1 - hm), 0, 1)
            # roots
            dens_mm2 = 1.1
            spacing = mm / np.sqrt(dens_mm2)
            ys, xs = np.mgrid[0:h:spacing, 0:w:spacing]
            pts = np.column_stack([xs.ravel(), ys.ravel()]) + rng.uniform(-0.5, 0.5, (xs.size, 2)) * spacing
            pts = pts[(pts[:, 0] >= 0) & (pts[:, 0] < w - 1) & (pts[:, 1] >= 0) & (pts[:, 1] < h - 1)]
            wv = wgt[pts[:, 1].astype(int), pts[:, 0].astype(int)]
            pts = pts[rng.uniform(0, 1, len(pts)) < wv]
            if len(pts) == 0:
                continue
            # position along the brow (0 tail .. 1 head) and across (-1 below .. +1 above)
            seg = np.vstack([tip[None], C]) if tail > 0 else C
            d = np.linalg.norm(pts[:, None] - seg[None], axis=2)
            j = np.argmin(d, axis=1)
            sfrac = j / max(1, len(seg) - 1)
            tang = np.gradient(seg, axis=0)[j]
            tang /= np.linalg.norm(tang, axis=1, keepdims=True) + 1e-9
            lateral = -tang if np.dot(tang[0], C[0] - C[-1]) < 0 else tang     # pointing towards the tail
            lateral = np.where(((lateral @ (C[0] - C[-1])) < 0)[:, None], -lateral, lateral)
            across = ((pts - seg[j]) @ up) / (0.5 * np.linalg.norm(Up - Lp, axis=1).mean() + 1e-6)
            ang = np.where(across < 0, np.radians(25), np.radians(-12))
            ang = np.where(sfrac > 0.8, np.radians(70), ang)            # head: upward
            ang = np.where(sfrac < 0.15, np.radians(-4), ang)           # tail: along the brow
            ang += rng.normal(0, np.radians(7), len(pts))
            # rotate the lateral direction towards 'up' by ang
            dirs = np.cos(ang)[:, None] * lateral + np.sin(ang)[:, None] * up[None]
            if s == "left":
                pass
            Lh = rng.uniform(3.0, 5.2, len(pts)) * mm * np.where(sfrac > 0.8, 0.7, 1.0)
            perp = np.column_stack([-dirs[:, 1], dirs[:, 0]])
            bend = rng.normal(0, 0.08, len(pts)) * Lh
            canvas = [np.zeros((h * ss, w * ss), np.uint8) for _ in range(3)]
            grp = rng.integers(0, 3, len(pts))
            for g in range(3):
                curves = []
                for a, dv, pp, L, b in zip(pts[grp == g], dirs[grp == g], perp[grp == g], Lh[grp == g],
                                           bend[grp == g]):
                    q = np.array([a, a + dv * L * 0.5 + pp * b * 0.6, a + dv * L + pp * b])
                    curves.append(np.round((q * ss + ss / 2 - 0.5) * 16).astype(np.int32))
                if curves:
                    cv2.polylines(canvas[g], curves, False, 255, max(1, int(round(0.09 * mm * ss))),
                                  cv2.LINE_AA, shift=4)
            powder = 0.16 * cv2.GaussianBlur(target, (0, 0), 0.8 * mm) * min(1.0, fill + grow + 0.3 * (tail > 0))
            pw = powder[..., None]
            out = out * (1 - pw) + (stroke_col[None, None] * illum[..., None] * 1.1) * pw
            total_cov = np.maximum(total_cov, powder)
            for g in range(3):
                cov = cv2.resize(canvas[g].astype(np.float32) / 255.0, (w, h), interpolation=cv2.INTER_AREA)
                a = (cov * (0.45 + 0.18 * g))[..., None]
                col = stroke_col[None, None] * (illum * (0.8 + 0.25 * g))[..., None]
                out = out * (1 - a) + col * a
                total_cov = 1 - (1 - total_cov) * (1 - a[..., 0])
        # never draw over the eyes
        eyes = np.zeros((h, w), np.float32)
        for s in use:
            eyes = np.maximum(eyes, _poly((h, w), P[sides[s][2]] - off))
        k = int(2 * round(1.0 * mm) + 1)
        eyes = cv2.dilate(eyes, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)))
        out = out * (1 - eyes[..., None]) + lin * eyes[..., None]
        total_cov *= (1 - eyes)
    res = to_u8(linear_to_srgb(np.clip(out, 0, 1)))
    orig = np.asarray(ctx.rgb[y0:y1, x0:x1])
    edit = np.maximum(np.maximum(moved, total_cov), (p["tint_strength"] * hm) if p["tint_strength"] > 0 else 0)
    keep = edit <= 0.002
    res[keep] = orig[keep]
    img = np.array(ctx.rgb)
    img[y0:y1, x0:x1] = res
    mask = np.zeros((ctx.H, ctx.W), np.float32)
    mask[y0:y1, x0:x1] = edit * (~keep)
    notes.append("Brow edit: shape changes are small local warps (eyes anchored); added hairs are procedural "
                 "strokes in your brow colour. Real results depend on your own hair growth and technique.")
    return {"image": img, "edit_mask": mask, "notes": notes, "warnings": warnings,
            "diagnostics": {"hair_colour_srgb": [int(c) for c in to_u8(linear_to_srgb(hair_lin))],
                            "warp": field is not None}}
