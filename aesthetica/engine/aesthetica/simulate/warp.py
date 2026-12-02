"""Smooth landmark-driven image warps (brow position/arch, educational geometry visualisations).

Displacement field: normalised Gaussian-kernel interpolation (Shepard / partition of unity) of control-point
displacements, with zero-displacement anchor points and a constant background weight:
    d(p) = sum_i w_i(p) d_i / (sum_i w_i(p) + sum_j a_j(p) + w_bg),   w = exp(-|p - c|^2 / 2 sigma^2).
Every d(p) is a convex combination of the control displacements (and zeros), so the field never overshoots the
prescribed displacements; with displacements small relative to the kernel width the warp is a diffeomorphism
(checked: Jacobian determinant > 0, reported). The image is resampled backwards (q -> q - d(q - d(q)), two
fixed-point iterations of the inverse) with bicubic interpolation; pixels whose displacement is < 0.02 px are
copied unchanged, so everything outside the deformed zone stays bit-identical.
"""
from __future__ import annotations

import numpy as np


def displacement_field(shape: tuple[int, int], ctrl: np.ndarray, disp: np.ndarray, sigma,
                       anchors: np.ndarray | None = None, anchor_sigma: float | None = None,
                       w_bg: float = 0.02, step: int = 4) -> np.ndarray:
    """Dense (H, W, 2) displacement field (x, y in px) evaluated on a coarse grid and upsampled."""
    import cv2
    H, W = shape
    gh, gw = (H + step - 1) // step + 1, (W + step - 1) // step + 1
    ys = np.arange(gh, dtype=np.float32) * step
    xs = np.arange(gw, dtype=np.float32) * step
    X, Y = np.meshgrid(xs, ys)
    ctrl = np.asarray(ctrl, np.float32)
    disp = np.asarray(disp, np.float32)
    sig = np.broadcast_to(np.asarray(sigma, np.float32), (len(ctrl),))
    num = np.zeros((gh, gw, 2), np.float32)
    den = np.full((gh, gw), w_bg, np.float32)
    for (cx, cy), (dx, dy), s in zip(ctrl, disp, sig):
        w = np.exp(-((X - cx) ** 2 + (Y - cy) ** 2) / (2 * s * s))
        num[..., 0] += w * dx
        num[..., 1] += w * dy
        den += w
    if anchors is not None and len(anchors):
        sa = anchor_sigma if anchor_sigma is not None else float(np.mean(sig))
        for ax, ay in np.asarray(anchors, np.float32):
            den += np.exp(-((X - ax) ** 2 + (Y - ay) ** 2) / (2 * sa * sa))
    d = num / den[..., None]
    full = cv2.resize(d, (gw * step, gh * step), interpolation=cv2.INTER_CUBIC)[:H, :W]
    return full.astype(np.float32)


def jacobian_min(field: np.ndarray) -> float:
    """Minimum Jacobian determinant of x -> x + d(x) (> 0 means no fold-over)."""
    gx = np.gradient(field[..., 0], axis=1)
    gy = np.gradient(field[..., 1], axis=0)
    gxy = np.gradient(field[..., 0], axis=0)
    gyx = np.gradient(field[..., 1], axis=1)
    det = (1 + gx) * (1 + gy) - gxy * gyx
    return float(det.min())


def apply_warp(rgb: np.ndarray, field: np.ndarray, thresh: float = 0.02) -> tuple[np.ndarray, np.ndarray]:
    """Warp ``rgb`` by the forward displacement ``field``. Returns (warped uint8, edit mask float)."""
    import cv2
    H, W = field.shape[:2]
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    mx, my = xx - field[..., 0], yy - field[..., 1]
    for _ in range(2):   # fixed-point inverse: p = q - d(p)
        dx = cv2.remap(field[..., 0], mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        dy = cv2.remap(field[..., 1], mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        mx, my = xx - dx, yy - dy
    out = cv2.remap(rgb, mx, my, cv2.INTER_CUBIC, borderMode=cv2.BORDER_REFLECT)
    mag = np.hypot(mx - xx, my - yy)
    moved = mag >= thresh
    res = rgb.copy()
    res[moved] = out[moved]
    return res, moved.astype(np.float32)


def warp_points(pts: np.ndarray, field: np.ndarray) -> np.ndarray:
    """Forward-map points by the field (bilinear lookup)."""
    import cv2
    p = np.asarray(pts, np.float32)
    dx = cv2.remap(field[..., 0], p[:, 0:1].copy(), p[:, 1:2].copy(), cv2.INTER_LINEAR,
                   borderMode=cv2.BORDER_REPLICATE)[:, 0]
    dy = cv2.remap(field[..., 1], p[:, 0:1].copy(), p[:, 1:2].copy(), cv2.INTER_LINEAR,
                   borderMode=cv2.BORDER_REPLICATE)[:, 0]
    return p + np.column_stack([dx, dy])
