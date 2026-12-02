"""Landmark 'gain' on real faces: known, smooth 2D warps of London neutral-front photos (every 3rd subject).

For each image: engine landmarks L0 on the original (detect_faces, TTA 8). A warp is a forward map F(x) = x + d(x)
(Gaussian-weighted local scaling / band stretch defined from L0); the warped image samples the original at F^-1(x')
(fixed-point inverse, 6 iterations, cv2.remap bicubic). The TRUE warped landmarks are F(L0) (anatomical points move
with the tissue); the DETECTED ones are the engine's landmarks L1 on the warped image. For every measurement m:
    gain = (m(L1) - m(L0)) / (m(F(L0)) - m(L0))
computed with the engine's own registry formulas (compute_from_landmarks, frame="image") and the harness ratios.
Warped images (real faces) stay in validation/out/v2/london_warps/.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

import cv2
import numpy as np

from validation.harness.geometry import OUT_DIR, VALIDATION_ROOT
from validation.harness.landmark_sets import ratio_values
from validation.scripts.engine_run_heldout import registry_values

from aesthetica.io import load_image
from aesthetica.detect import detect_faces

LON = VALIDATION_ROOT.parent / "data" / "face_research_lab_london" / "images" / "neutral_front"
OUTW = OUT_DIR / "v2" / "london_warps"


def gauss(v, s):
    return np.exp(-0.5 * (v / s) ** 2)


def smoothstep(e0, e1, x):
    t = np.clip((x - e0) / (e1 - e0), 0, 1)
    return t * t * (3 - 2 * t)


def make_warp(kind, L, s):
    """Return d(x, y) -> (dx, dy) arrays for pixel coordinate arrays. L = engine landmarks (478,3) on the original;
    s = relative magnitude. Distances scale with ipd = |468-473|."""
    ipd = float(np.linalg.norm(L[468, :2] - L[473, :2]))
    mid_x = float(np.mean(L[[1, 4, 2, 0, 17, 152], 0]))

    def xscale(cx, cy, sx, sy):
        def d(x, y):
            w = gauss(x - cx, sx) * gauss(y - cy, sy)
            return s * (x - cx) * w, np.zeros_like(y)
        return d

    def yband(y_top, y_bot, sx):
        """stretch the band [y_top, y_bot] (image y down) by (1+s); everything below shifts down; smooth edges."""
        Lb = y_bot - y_top
        e = 0.08 * ipd
        def d(x, y):
            g = smoothstep(y_top - e, y_top + e, y)          # 0 above band, 1 inside/below
            inside = np.clip((y - y_top) / Lb, 0, 1)
            shift = s * Lb * np.where(y > y_bot, 1.0, inside) * g
            return np.zeros_like(x), shift * gauss(x - mid_x, sx)
        return d

    if kind == "nose_width":
        al = (L[129, :2] + L[358, :2]) / 2
        return xscale(mid_x, al[1], 0.30 * ipd, 0.22 * ipd)
    if kind == "mouth_width":
        c = (L[61, :2] + L[291, :2]) / 2
        return xscale(c[0], c[1], 0.55 * ipd, 0.20 * ipd)
    if kind == "jaw_width":
        gy = float((L[172, 1] + L[397, 1]) / 2)
        return xscale(mid_x, gy, 2.0 * ipd, 0.30 * ipd)
    if kind == "face_width":
        zy = float((L[234, 1] + L[454, 1]) / 2)
        return xscale(mid_x, zy, 2.0 * ipd, 0.45 * ipd)
    if kind == "intercanthal":
        ey = float(np.mean(L[[133, 362], 1]))
        return xscale(mid_x, ey, 0.55 * ipd, 0.18 * ipd)
    if kind == "chin_height":
        return yband(float(L[17, 1]), float(L[152, 1]), 1.2 * ipd)
    if kind == "midface_length":
        return yband(float(L[168, 1]), float(L[2, 1]), 1.5 * ipd)
    raise ValueError(kind)


WARPS = {"nose_width": 0.08, "mouth_width": 0.08, "jaw_width": 0.06, "face_width": 0.05, "intercanthal": 0.08,
         "chin_height": 0.10, "midface_length": 0.06}


def apply_warp(rgb, d):
    H, W = rgb.shape[:2]
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    xc, yc = xx + 0.5, yy + 0.5                       # continuous pixel centres
    sx, sy = xc.copy(), yc.copy()
    for _ in range(6):                                # solve F(s) = x' for s
        dx, dy = d(sx, sy)
        sx, sy = xc - dx, yc - dy
    return cv2.remap(rgb, (sx - 0.5).astype(np.float32), (sy - 0.5).astype(np.float32), cv2.INTER_CUBIC,
                     borderMode=cv2.BORDER_REFLECT)


def measures(L):
    v = {f"ratio:{k}": x for k, x in ratio_values(L).items()}
    v.update({f"reg:{k}": x for k, x in registry_values(L, "image").items()})
    return v


def main():
    OUTW.mkdir(parents=True, exist_ok=True)
    rows = []
    t0 = time.time()
    files = sorted(LON.glob("*.jpg"))[::3]
    for jp in files:
        img = load_image(str(jp))
        f0 = detect_faces(img, tta=8)
        if not f0:
            continue
        L0 = f0[0].landmarks
        m0 = measures(L0)
        for kind, s in WARPS.items():
            d = make_warp(kind, L0, s)
            warped = apply_warp(img.rgb, d)
            p = OUTW / f"{jp.stem}__{kind}.png"
            cv2.imwrite(str(p), cv2.cvtColor(warped, cv2.COLOR_RGB2BGR))
            dx, dy = d(L0[:, 0], L0[:, 1])
            Lt = L0.copy(); Lt[:, 0] += dx; Lt[:, 1] += dy
            img2 = load_image(str(p))
            f1 = detect_faces(img2, tta=8)
            if not f1:
                rows.append({"image": jp.stem, "warp": kind, "detected": False}); continue
            L1 = f1[0].landmarks
            mt, m1 = measures(Lt), measures(L1)
            rows.append({"image": jp.stem, "warp": kind, "s": s, "detected": True,
                         "m0": m0, "m_true": mt, "m_det": m1,
                         "max_true_disp_pct_ipd": float(100 * np.max(np.hypot(dx, dy)) / np.linalg.norm(L0[468, :2] - L0[473, :2]))})
        print(jp.stem, f"{time.time()-t0:.0f}s", flush=True)
    with open(OUT_DIR / "v2" / "gain_london_warps.jsonl", "w") as fo:
        for r in rows:
            fo.write(json.dumps(r) + "\n")
    print("done", len(rows))


if __name__ == "__main__":
    main()
