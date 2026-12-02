"""Hairstyle (limited): silhouette warps of the subject's OWN hair - volume on top / at the sides and length.

What it does: the outer hair boundary (soft hair matte, ``hair_colour.hair_matte``) is sampled; boundary points
above the eye line move outward (volume) and boundary points below the ears move down (length); the face oval,
hairline and eyes are anchored so the face does not move. The image is warped with the smooth kernel warp of
``warp.py``: the hair texture is stretched/compressed and the background next to the hair is compressed/stretched
accordingly (works best on plain backgrounds).

What it cannot do (and is therefore NOT offered): new haircuts, fringes, colour-independent restyling, removing
hair (shorter/shaved looks need the scalp and background invented). Those require a generative model; the
optional Stable Diffusion path (``sd_coreml.py``) is designed but untested and disabled. Results here are
"more / less volume, a bit longer" previews of the same hairstyle.
"""
from __future__ import annotations

import numpy as np

from .errors import SimulationParamError
from .params import Param

SPECS = (
    Param("top_volume_mm", "float", 0.0, -8.0, 15.0, aliases=("volume_mm", "volume"),
          help="Height added (+) / removed (-) on top of the head."),
    Param("side_volume_mm", "float", 0.0, -8.0, 12.0, help="Width added (+) / removed (-) at the sides."),
    Param("length_mm", "float", 0.0, 0.0, 40.0, help="Extra length of hair hanging below the ears."),
    Param("generative_style", "str", None, nullable=True,
          help="New cut/fringe via the optional Stable Diffusion Core ML path (untested, disabled by default)."),
)


def availability() -> dict:
    from .sd_coreml import availability as sd
    return {"warp_volume_length": True, "experimental": True, **sd()}


def run(ctx, p: dict) -> dict:
    import cv2
    from .hair_colour import hair_matte
    from .warp import apply_warp, displacement_field, jacobian_min
    if p["generative_style"] is not None:
        from .sd_coreml import generate
        generate(ctx, p)
    if abs(p["top_volume_mm"]) < 1e-6 and abs(p["side_volume_mm"]) < 1e-6 and p["length_mm"] < 1e-6:
        raise SimulationParamError("hairstyle: set top_volume_mm, side_volume_mm and/or length_mm",
                                   kind="hairstyle", param="top_volume_mm")
    notes, warnings = [], []
    fx0, fy0, fx1, fy1, S = ctx.face_box()
    box = ctx.roi(3.4, 0.05)
    x0, y0, x1, y1 = box
    off = np.array([x0, y0])
    alpha, diag = hair_matte(ctx, box)
    if diag["matte_area_rel_face"] < 0.1:
        raise SimulationParamError("hairstyle: too little hair detected to restyle (bald/shaved/covered head)",
                                   kind="hairstyle", param="top_volume_mm")
    mm = ctx.iod / 63.0
    P = ctx.P - off
    up = ctx.up_vector()
    right = np.array([-up[1], up[0]])
    if np.dot(right, P[454] - P[234]) < 0:
        right = -right
    eye_y = (P[33] + P[263]) / 2
    centre = eye_y + up * 0.25 * S
    hm = (alpha > 0.5).astype(np.uint8)
    cnts, _ = cv2.findContours(hm, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    if not cnts:
        raise SimulationParamError("hairstyle: hair outline not found", kind="hairstyle", param="top_volume_mm")
    cnt = max(cnts, key=cv2.contourArea)[:, 0, :].astype(np.float64)
    step = max(1, len(cnt) // 160)
    B = cnt[::step]
    h, w = hm.shape
    on_border = (B[:, 0] <= 1) | (B[:, 0] >= w - 2) | (B[:, 1] <= 1) | (B[:, 1] >= h - 2)
    # keep only the OUTER boundary: points farther from the face centre than the face oval in that direction
    from ..segment.regions import FACE_OVAL
    oval = P[FACE_OVAL]
    vec = B - centre
    dist = np.linalg.norm(vec, axis=1)
    dirs = vec / (dist[:, None] + 1e-9)
    ang_b = np.arctan2(dirs[:, 1], dirs[:, 0])
    ov = oval - centre
    ang_o = np.arctan2(ov[:, 1], ov[:, 0])
    r_o = np.linalg.norm(ov, axis=1)
    order = np.argsort(ang_o)
    r_face = np.interp(ang_b, ang_o[order], r_o[order], period=2 * np.pi)
    outer = (dist > r_face + 3 * mm) & ~on_border
    height = (B - eye_y) @ up                       # + above the eyes
    lateral = (B - centre) @ right
    ctrl, disp = [], []
    for b, d, hgt, lat, ok in zip(B, dirs, height, lateral, outer):
        if not ok:
            continue
        v = np.zeros(2)
        if hgt > 0:
            top_w = np.clip(hgt / (0.6 * S), 0, 1) ** 1.5
            side_w = np.clip(abs(lat) / (0.5 * S), 0, 1) * (1 - 0.5 * top_w)
            v += d * (p["top_volume_mm"] * top_w + p["side_volume_mm"] * side_w) * mm
        else:
            side_w = np.clip(abs(lat) / (0.45 * S), 0, 1)
            v += right * np.sign(lat) * p["side_volume_mm"] * side_w * mm * np.clip(1 + hgt / (0.5 * S), 0, 1)
            below = np.clip(-hgt / (0.3 * S), 0, 1)
            v += -up * p["length_mm"] * mm * below
        if np.linalg.norm(v) > 0.05:
            ctrl.append(b)
            disp.append(v)
    if not ctrl:
        raise SimulationParamError("hairstyle: no outer hair outline in the requested area (e.g. no hair below "
                                   "the ears for length_mm)", kind="hairstyle", param="length_mm")
    anchors = list(oval) + [P[i] for i in (33, 263, 1, 152, 61, 291)]
    # also anchor the hair near the face (hairline) so it does not slide over the forehead
    sig = 0.09 * S
    field = displacement_field((h, w), np.array(ctrl), np.array(disp), sig, anchors=np.array(anchors),
                               anchor_sigma=0.05 * S, w_bg=0.005)
    jmin = jacobian_min(field)
    if jmin <= 0.15:
        raise SimulationParamError("hairstyle: change too large for a smooth warp; use smaller values",
                                   kind="hairstyle", param="top_volume_mm")
    rgb = np.asarray(ctx.rgb[y0:y1, x0:x1])
    res, moved = apply_warp(rgb, field)
    img = np.array(ctx.rgb)
    img[y0:y1, x0:x1] = res
    mask = np.zeros((ctx.H, ctx.W), np.float32)
    mask[y0:y1, x0:x1] = moved
    notes.append("Hairstyle preview by stretching your own hair outline (volume/length only). New cuts, fringes "
                 "or shorter styles are not simulated.")
    notes.append("The background next to the hair is stretched or compressed too; plain backgrounds work best.")
    return {"image": img, "edit_mask": mask, "notes": notes, "warnings": warnings,
            "diagnostics": {"control_points": len(ctrl), "jacobian_min": round(jmin, 3), **diag}}
