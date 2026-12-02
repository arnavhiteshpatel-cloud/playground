"""Ear (auricle) localisation in a lateral view - an indicator-level heuristic (no learned ear model is available
offline). Used for (a) the ear-visible / ear-covered-by-hair flag and (b) a coarse residual-yaw cue.

Method: in a window behind the face defined from the profile landmarks (head frame, mm-normalised), the auricle is
the skin region with the strongest edge structure (helix rim, concha, cast shadow): gradient magnitude at a 0.6 mm
scale, restricted to skin that is not scalp hair (multiclass model), integrated over an ear-sized window
(25 x 45 mm). The concha is the darkest skin blob inside the detected ear box; ``ear_pt`` (tragion proxy) is the
anterior border of that dark blob at its centre height. Accuracy on development renders is reported in
research/profile/README.md; it is NOT accurate enough for a Frankfort-horizontal pitch estimate.
"""
from __future__ import annotations

from typing import Optional

import cv2
import numpy as np

from . import curve as C

RES_PX_PER_MM = 3.0


def _grid(lm_hits: dict, unit: float):
    n = lm_hits["n"].xy; sn = lm_hits["sn"].xy
    x0, x1 = n[0] - 145 * unit, n[0] - 55 * unit
    y0, y1 = n[1] - 25 * unit, sn[1] + 45 * unit
    nx = int((x1 - x0) / unit * RES_PX_PER_MM); ny = int((y1 - y0) / unit * RES_PX_PER_MM)
    xs = np.linspace(x0, x1, nx); ys = np.linspace(y0, y1, ny)
    X, Y = np.meshgrid(xs, ys)
    return X, Y


def detect(rgb: np.ndarray, sil, lm, pitch_deg: float, ctr: np.ndarray, unit: float) -> Optional[dict]:
    """lm: ProfileLandmarks in the head frame (needs n, sn). Returns dict with head-frame and image points or
    None when no ear-like structure is found."""
    if not all(k in lm.hits for k in ("n", "sn")):
        return None
    H, W = rgb.shape[:2]
    X, Y = _grid(lm.hits, unit)
    P = np.c_[X.ravel(), Y.ravel()]
    Pc = C.rotate(P, np.radians(pitch_deg), ctr)
    if sil.facing < 0:
        Pc[:, 0] = W - Pc[:, 0]
    mx = (Pc[:, 0] - 0.5).reshape(X.shape).astype(np.float32)
    my = (Pc[:, 1] - 0.5).reshape(X.shape).astype(np.float32)
    lab = cv2.cvtColor(rgb, cv2.COLOR_RGB2LAB)[..., 0]
    L = cv2.remap(lab, mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0).astype(np.float32)
    x0, y0 = sil.crop_box[0], sil.crop_box[1]
    ws = sil.crop_scale
    gx = ((mx + 0.5 - x0) * ws - 0.5).astype(np.float32); gy = ((my + 0.5 - y0) * ws - 0.5).astype(np.float32)

    def samp(name):
        m = sil.masks.get(name)
        if m is None:
            return np.zeros_like(L)
        return cv2.remap(m.astype(np.float32), gx, gy, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
    person = samp("person"); hair = samp("hair_multiclass")
    skin = (person > 0.5) & (hair < 0.5)
    inside = (mx >= 0) & (mx < W - 1) & (my >= 0) & (my < H - 1)
    skin &= inside
    if skin.mean() < 0.15:
        return {"detected": False, "reason": "ear region not visible (hair, crop or segmentation)",
                "skin_fraction": float(skin.mean()), "hair_fraction": float(((hair > 0.5) & inside).mean())}
    r = RES_PX_PER_MM
    Lb = cv2.GaussianBlur(L, (0, 0), 0.6 * r)
    ex = cv2.Sobel(Lb, cv2.CV_32F, 1, 0, ksize=3); ey = cv2.Sobel(Lb, cv2.CV_32F, 0, 1, ksize=3)
    E = np.hypot(ex, ey)
    sk = cv2.erode(skin.astype(np.uint8), np.ones((3, 3), np.uint8)).astype(np.float32)
    E = E * sk
    kw, kh = int(25 * r) | 1, int(45 * r) | 1
    S = cv2.boxFilter(E, -1, (kw, kh), normalize=True)
    norm = cv2.boxFilter(sk, -1, (kw, kh), normalize=True)
    S = np.where(norm > 0.5, S / np.maximum(norm, 1e-3), 0)
    j = int(np.argmax(S))
    cy, cx = np.unravel_index(j, S.shape)
    med = float(np.median(S[norm > 0.5])) if (norm > 0.5).any() else 0.0
    contrast = float(S[cy, cx] / max(med, 1e-3))
    # concha: darkest skin blob in the ear box
    bx0, bx1 = max(0, cx - kw // 2), min(S.shape[1], cx + kw // 2 + 1)
    by0, by1 = max(0, cy - kh // 2), min(S.shape[0], cy + kh // 2 + 1)
    Ld = cv2.GaussianBlur(L, (0, 0), 2.0 * r)
    box = np.where(skin[by0:by1, bx0:bx1], Ld[by0:by1, bx0:bx1], 1e9)
    k = int(np.argmin(box))
    ky, kx = np.unravel_index(k, box.shape)
    ky += by0; kx += bx0
    # anterior border of the dark blob at its centre row: first column (anterior) where L rises above the midpoint
    row = Ld[ky, kx:bx1]
    thr = 0.5 * (Ld[ky, kx] + np.median(Ld[by0:by1, bx0:bx1][skin[by0:by1, bx0:bx1]]))
    up = np.nonzero(row > thr)[0]
    ax_ = kx + (int(up[0]) if len(up) else 0)
    pts = {"ear_center": (X[cy, cx], Y[cy, cx]), "concha": (X[ky, kx], Y[ky, kx]), "ear_pt": (X[ky, ax_], Y[ky, ax_])}
    out = {"detected": bool(contrast > 1.6), "contrast": contrast, "skin_fraction": float(skin.mean()),
           "hair_fraction": float(((hair > 0.5) & inside).mean())}
    for name, (hx, hy) in pts.items():
        q = np.array([hx, hy])
        out[name + "_head"] = q
        img = C.rotate(q[None], np.radians(pitch_deg), ctr)[0]
        if sil.facing < 0:
            img = np.array([W - img[0], img[1]])
        out[name + "_img"] = img
    n = lm.hits["n"].xy; sn = lm.hits["sn"].xy
    hn = abs(sn[1] - n[1])          # nasal height n'-sn (robustly located; yaw-invariant)
    out["ear_depth_ratio"] = float((n[0] - out["ear_pt_head"][0]) / max(hn, 1e-6))
    out["ear_height_ratio"] = float((out["ear_pt_head"][1] - n[1]) / max(hn, 1e-6))
    return out
