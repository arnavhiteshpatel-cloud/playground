"""Colour-space utilities (float32, vectorised): sRGB <-> linear RGB <-> OKLab, luminance, guided filter.

OKLab (Ottosson 2020) is used for recolouring because its lightness axis is close to perceptual lightness and hue
stays stable when chroma/lightness are changed (CIELab bends blues towards purple).
"""
from __future__ import annotations

import numpy as np

_M1 = np.array([[0.4122214708, 0.5363325363, 0.0514459929],
                [0.2119034982, 0.6806995451, 0.1073969566],
                [0.0883024619, 0.2817188376, 0.6299787005]], np.float32)
_M2 = np.array([[0.2104542553, 0.7936177850, -0.0040720468],
                [1.9779984951, -2.4285922050, 0.4505937099],
                [0.0259040371, 0.7827717662, -0.8086757660]], np.float32)
_M1i = np.linalg.inv(_M1.astype(np.float64)).astype(np.float32)
_M2i = np.linalg.inv(_M2.astype(np.float64)).astype(np.float32)


_LUT = None


def srgb_to_linear(u8_or_float: np.ndarray) -> np.ndarray:
    global _LUT
    a = np.asarray(u8_or_float)
    if a.dtype == np.uint8:
        if _LUT is None:
            x = np.arange(256, dtype=np.float64) / 255.0
            _LUT = np.where(x <= 0.04045, x / 12.92, ((x + 0.055) / 1.055) ** 2.4).astype(np.float32)
        return _LUT[a]
    x = a.astype(np.float32)
    return np.where(x <= 0.04045, x / 12.92, ((x + 0.055) / 1.055) ** 2.4).astype(np.float32)


def linear_to_srgb(lin: np.ndarray) -> np.ndarray:
    x = np.clip(lin, 0.0, 1.0)
    return np.where(x <= 0.0031308, 12.92 * x, 1.055 * np.power(x, 1 / 2.4) - 0.055).astype(np.float32)


def to_u8(srgb01: np.ndarray) -> np.ndarray:
    return np.clip(np.rint(srgb01 * 255.0), 0, 255).astype(np.uint8)


def _mat3(a: np.ndarray, M: np.ndarray) -> np.ndarray:
    """Per-pixel 3x3 colour transform (cv2.transform is ~100x faster than numpy matmul with K=3)."""
    import cv2
    a = np.ascontiguousarray(a, np.float32)
    shp = a.shape
    return cv2.transform(a.reshape(-1, 1, 3), M).reshape(shp)


def linear_to_oklab(lin: np.ndarray) -> np.ndarray:
    lms = _mat3(np.maximum(lin, 0.0), _M1)
    return _mat3(np.cbrt(lms), _M2)


def oklab_to_linear(lab: np.ndarray) -> np.ndarray:
    lms_ = _mat3(lab, _M2i)
    return _mat3(lms_ * lms_ * lms_, _M1i)


def rgb_u8_to_oklab(rgb: np.ndarray) -> np.ndarray:
    return linear_to_oklab(srgb_to_linear(rgb))


def oklab_to_rgb_u8(lab: np.ndarray) -> np.ndarray:
    return to_u8(linear_to_srgb(oklab_to_linear(lab)))


def hex_to_oklab(rgb: tuple[int, int, int]) -> np.ndarray:
    return rgb_u8_to_oklab(np.array([[rgb]], np.uint8))[0, 0]


def luminance(lin: np.ndarray) -> np.ndarray:
    return (0.2126 * lin[..., 0] + 0.7152 * lin[..., 1] + 0.0722 * lin[..., 2]).astype(np.float32)


def box(a: np.ndarray, r: int) -> np.ndarray:
    import cv2
    k = 2 * int(r) + 1
    return cv2.boxFilter(a, -1, (k, k), normalize=True, borderType=cv2.BORDER_REFLECT)


def guided_filter(guide: np.ndarray, src: np.ndarray, r: int, eps: float) -> np.ndarray:
    """Grey-guide guided filter (He et al. 2010/2013). guide, src: HxW float32. Edge-aware smoothing of ``src``
    that transfers the guide's edges (used to turn coarse segmentation probabilities into soft mattes that follow
    hair strands / silhouette detail)."""
    I = guide.astype(np.float32)
    p = src.astype(np.float32)
    mI, mp = box(I, r), box(p, r)
    cov = box(I * p, r) - mI * mp
    var = box(I * I, r) - mI * mI
    a = cov / (var + eps)
    b = mp - a * mI
    return (box(a, r) * I + box(b, r)).astype(np.float32)


def guided_filter_color(guide_rgb: np.ndarray, src: np.ndarray, r: int, eps: float,
                        subsample: int = 0) -> np.ndarray:
    """Colour-guide guided filter (3x3 covariance per pixel). guide_rgb HxWx3 float32 in [0,1].

    Fast variant (He & Sun 2015): coefficients are computed on a ``subsample``-times smaller grid (auto: 2 for
    images > 0.4 MP) and upsampled; the output keeps full-resolution guide edges."""
    import cv2
    I_full = guide_rgb.astype(np.float32)
    p_full = src.astype(np.float32)
    H, W = p_full.shape
    s = subsample or (2 if H * W > 400_000 else 1)
    if s > 1:
        sz = (max(1, W // s), max(1, H // s))
        I = cv2.resize(I_full, sz, interpolation=cv2.INTER_AREA)
        p = cv2.resize(p_full, sz, interpolation=cv2.INTER_AREA)
        r = max(1, int(round(r / s)))
    else:
        I, p = I_full, p_full
    h, w = p.shape
    mI = np.stack([box(I[..., c], r) for c in range(3)], -1)
    mp = box(p, r)
    cov_Ip = np.stack([box(I[..., c] * p, r) for c in range(3)], -1) - mI * mp[..., None]
    S = np.empty((h, w, 3, 3), np.float32)
    for i in range(3):
        for j in range(i, 3):
            v = box(I[..., i] * I[..., j], r) - mI[..., i] * mI[..., j]
            S[..., i, j] = v
            S[..., j, i] = v
    S += eps * np.eye(3, dtype=np.float32)
    a = np.linalg.solve(S, cov_Ip[..., None])[..., 0]
    b = mp - np.sum(a * mI, axis=-1)
    ma = np.stack([box(a[..., c], r) for c in range(3)], -1)
    mb = box(b, r)
    if s > 1:
        ma = cv2.resize(ma, (W, H), interpolation=cv2.INTER_LINEAR)
        mb = cv2.resize(mb, (W, H), interpolation=cv2.INTER_LINEAR)
    return (np.sum(ma * I_full, axis=-1) + mb).astype(np.float32)


def smoothstep(e0: float, e1: float, x: np.ndarray) -> np.ndarray:
    t = np.clip((x - e0) / max(1e-9, (e1 - e0)), 0.0, 1.0)
    return (t * t * (3 - 2 * t)).astype(np.float32)
