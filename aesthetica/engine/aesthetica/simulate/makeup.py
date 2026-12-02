"""Simple, subtle colour presentation: lip tint, under-eye correction (concealer-like), brow tint.

* Lip tint: vermilion = outer lip contour minus the mouth aperture (teeth/tongue excluded), feathered ~0.4 mm.
  OKLab blend towards the tint hue/chroma with ``lip_strength``; lightness moves only partly (texture, creases and
  the natural highlight are kept), so the lips read as tinted rather than painted.
* Under-eye correction: the infraorbital crescent (mesh polygon between the lower lid margin and the upper cheek,
  eye opening + lashes excluded, feathered ~1.5 mm). Only the low-frequency difference to the cheek skin colour
  (darkness and blue/purple cast) is reduced by ``under_eye_strength``; fine texture is untouched and the area is
  never lightened beyond the cheek reference.
* Brow tint: delegates to the brows module (tint only).
"""
from __future__ import annotations

import numpy as np

from .colour import linear_to_oklab, oklab_to_linear, linear_to_srgb, smoothstep, srgb_to_linear, to_u8, hex_to_oklab
from .params import Param, parse_hex

LIP_PRESETS = {"nude": "#B57F72", "rose": "#B8606D", "berry": "#8C2F4B", "red": "#A51C2E", "coral": "#D0614F",
               "plum": "#6E2C45", "balm": "#C58E86"}

SPECS = (
    Param("lip_tint", "enum", None, choices=tuple(LIP_PRESETS), nullable=True),
    Param("lip_color_hex", "color", None, aliases=("lip_colour_hex",), nullable=True),
    Param("lip_strength", "float", 0.5, 0.0, 1.0),
    Param("under_eye_strength", "float", 0.0, 0.0, 1.0, aliases=("under_eye",),
          help="Concealer-like correction of under-eye darkness (0 = off)."),
    Param("brow_tint_strength", "float", 0.0, 0.0, 1.0, aliases=("brow_tint",)),
    Param("brow_tint_color_hex", "color", None, nullable=True),
)


def _poly(shape, pts) -> np.ndarray:
    import cv2
    m = np.zeros(shape, np.uint8)
    cv2.fillPoly(m, [np.round(np.asarray(pts) * 4).astype(np.int32)], 255, lineType=cv2.LINE_AA, shift=2)
    return m.astype(np.float32) / 255.0


def lip_tint(ctx, rgb: np.ndarray, colour: tuple, strength: float) -> tuple[np.ndarray, np.ndarray]:
    import cv2
    from ..segment.regions import REGION_POLYGONS
    mm = ctx.iod / 63.0
    P = ctx.P
    outer = _poly(rgb.shape[:2], P[REGION_POLYGONS["lips"]])
    inner = _poly(rgb.shape[:2], P[REGION_POLYGONS["mouth_aperture"]])
    m = np.clip(outer - inner, 0, 1)
    m = cv2.GaussianBlur(m, (0, 0), max(0.6, 0.4 * mm))
    ys, xs = np.nonzero(m > 0.003)
    if len(ys) == 0:
        return rgb, np.zeros(rgb.shape[:2], np.float32)
    y0, y1, x0, x1 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
    sub = rgb[y0:y1, x0:x1]
    ms = m[y0:y1, x0:x1]
    lab = linear_to_oklab(srgb_to_linear(sub))
    t = hex_to_oklab(colour)
    w = ms > 0.5
    Lm = float(np.median(lab[..., 0][w])) if w.any() else float(lab[..., 0].mean())
    new = lab.copy()
    new[..., 0] = lab[..., 0] + 0.45 * (t[0] - Lm)                     # partial lightness change
    hi = smoothstep(0.03, 0.10, lab[..., 0] - cv2.GaussianBlur(lab[..., 0], (0, 0), 1.5 * mm))
    new[..., 1] = t[1] * (1 - 0.5 * hi) + lab[..., 1] * 0.5 * hi       # highlights keep their own colour
    new[..., 2] = t[2] * (1 - 0.5 * hi) + lab[..., 2] * 0.5 * hi
    a = (ms * strength)[..., None]
    out_lab = lab * (1 - a) + new * a
    out = rgb.copy()
    out[y0:y1, x0:x1] = to_u8(linear_to_srgb(oklab_to_linear(out_lab)))
    full = np.zeros(rgb.shape[:2], np.float32)
    full[y0:y1, x0:x1] = ms * strength
    keep = full <= 0.002
    out[keep] = rgb[keep]
    return out, full * (~keep)


def under_eye(ctx, rgb: np.ndarray, strength: float) -> tuple[np.ndarray, np.ndarray]:
    import cv2
    from ..segment.regions import REGION_POLYGONS
    mm = ctx.iod / 63.0
    P = ctx.P
    shape = rgb.shape[:2]
    m = np.maximum(_poly(shape, P[REGION_POLYGONS["under_eye_r"]]), _poly(shape, P[REGION_POLYGONS["under_eye_l"]]))
    eyes = np.maximum(_poly(shape, P[REGION_POLYGONS["eye_open_r"]]), _poly(shape, P[REGION_POLYGONS["eye_open_l"]]))
    k = int(2 * round(1.2 * mm) + 1)
    eyes = cv2.dilate(eyes, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)))
    m = cv2.GaussianBlur(m * (1 - eyes), (0, 0), 1.5 * mm) * (1 - eyes)
    cheeks = np.maximum(_poly(shape, P[REGION_POLYGONS["cheek_r"]]), _poly(shape, P[REGION_POLYGONS["cheek_l"]]))
    ys, xs = np.nonzero((m > 0.003) | (cheeks > 0.5))
    y0, y1, x0, x1 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
    sub = rgb[y0:y1, x0:x1]
    lab = linear_to_oklab(srgb_to_linear(sub))
    cs = cheeks[y0:y1, x0:x1] > 0.5
    if cs.sum() < 30:
        return rgb, np.zeros(shape, np.float32)
    ref = np.median(lab[cs], 0)
    lf = cv2.GaussianBlur(lab, (0, 0), 2.0 * mm)
    diff = ref[None, None] - lf
    diff[..., 0] = np.clip(diff[..., 0], 0, None)                     # only lighten, never beyond the cheek level
    ms = m[y0:y1, x0:x1]
    a = (ms * strength)[..., None]
    out_lab = lab + diff * a * np.array([0.85, 0.7, 0.7])
    out = rgb.copy()
    out[y0:y1, x0:x1] = to_u8(linear_to_srgb(oklab_to_linear(out_lab)))
    full = np.zeros(shape, np.float32)
    full[y0:y1, x0:x1] = ms * strength
    keep = full <= 0.002
    out[keep] = rgb[keep]
    return out, full * (~keep)


def run(ctx, p: dict) -> dict:
    from dataclasses import replace
    from .errors import SimulationParamError
    img = np.array(ctx.rgb)
    mask = np.zeros((ctx.H, ctx.W), np.float32)
    notes, warnings = [], []
    did = False
    if p["lip_tint"] is not None or p["lip_color_hex"] is not None:
        col = parse_hex(p["lip_color_hex"] or LIP_PRESETS[p["lip_tint"]])
        img, m = lip_tint(ctx, img, col, p["lip_strength"])
        mask = np.maximum(mask, m)
        did = True
        notes.append("Lip tint inside the detected lip contour (feathered); lip texture and highlights are kept.")
    if p["under_eye_strength"] > 0:
        img, m = under_eye(ctx, img, p["under_eye_strength"])
        mask = np.maximum(mask, m)
        did = True
        notes.append("Under-eye correction reduces low-frequency darkness/colour cast towards the cheek tone "
                     "(like a light concealer); it cannot show the effect of any treatment.")
    if p["brow_tint_strength"] > 0:
        from . import brows
        bp = {s.name: s.default for s in brows.SPECS}
        bp.update({"tint_strength": p["brow_tint_strength"], "tint_color_hex": p["brow_tint_color_hex"],
                   "seed": p.get("seed", 0)})
        c2 = replace(ctx, rgb=img)
        c2._masks, c2._head = ctx._masks, ctx._head
        r = brows.run(c2, bp)
        img = r["image"]
        mask = np.maximum(mask, r["edit_mask"])
        did = True
        notes.append("Brow tint darkens the existing brow hairs only.")
    if not did:
        raise SimulationParamError("makeup: nothing to do - set lip_tint/lip_color_hex, under_eye_strength or "
                                   "brow_tint_strength", kind="makeup", param="lip_tint")
    return {"image": img, "edit_mask": mask, "notes": notes, "warnings": warnings, "diagnostics": {}}
