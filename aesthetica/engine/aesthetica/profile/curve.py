"""Polyline utilities for the lateral (profile) contour.

All functions work on open polylines P (N,2) in a 2D frame where x = anterior (towards the face direction) and
y = down (image-like). Units are arbitrary (px for images, mm for ground truth); callers pass a scale hint
``unit`` = length of 1 mm in curve units where a physical window size is needed.
"""
from __future__ import annotations

import numpy as np


def arclength(P: np.ndarray) -> np.ndarray:
    d = np.linalg.norm(np.diff(P, axis=0), axis=1)
    return np.r_[0.0, np.cumsum(d)]


def resample(P: np.ndarray, step: float) -> np.ndarray:
    """Uniform arc-length resampling (keeps both end points)."""
    P = np.asarray(P, float)
    if len(P) < 2:
        return P.copy()
    s = arclength(P)
    if s[-1] <= 0:
        return P[:1].copy()
    n = max(2, int(np.ceil(s[-1] / step)) + 1)
    t = np.linspace(0.0, s[-1], n)
    return np.c_[np.interp(t, s, P[:, 0]), np.interp(t, s, P[:, 1])]


def smooth(P: np.ndarray, sigma_samples: float) -> np.ndarray:
    """Gaussian smoothing along the curve (reflect-padded ends; end points kept fixed in expectation)."""
    if sigma_samples <= 0.3 or len(P) < 5:
        return P.copy()
    r = int(np.ceil(3 * sigma_samples))
    k = np.exp(-0.5 * (np.arange(-r, r + 1) / sigma_samples) ** 2)
    k /= k.sum()
    pad = np.r_[2 * P[0] - P[r:0:-1], P, 2 * P[-1] - P[-2:-r - 2:-1]] if len(P) > r + 1 else P
    if len(pad) == len(P):
        return P.copy()
    out = np.c_[np.convolve(pad[:, 0], k, mode="valid"), np.convolve(pad[:, 1], k, mode="valid")]
    return out[: len(P)]


def tangent_angle(P: np.ndarray) -> np.ndarray:
    """Direction angle (rad) of the curve at each sample (central differences), unwrapped."""
    d = np.gradient(P, axis=0)
    return np.unwrap(np.arctan2(d[:, 1], d[:, 0]))


def curvature(P: np.ndarray) -> np.ndarray:
    """Signed curvature (1/unit) for a uniformly resampled curve (sign: + = turning towards +angle)."""
    th = tangent_angle(P)
    ds = np.linalg.norm(np.gradient(P, axis=0), axis=1) + 1e-12
    return np.gradient(th) / ds


def rotate(P: np.ndarray, angle_rad: float, center=(0.0, 0.0)) -> np.ndarray:
    """Rotate points by +angle (counter-clockwise in a y-up frame = clockwise on screen for y-down)."""
    c, s = np.cos(angle_rad), np.sin(angle_rad)
    R = np.array([[c, -s], [s, c]])
    C = np.asarray(center, float)
    return (np.asarray(P, float) - C) @ R.T + C


def point_line_signed(P: np.ndarray, a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Signed perpendicular distance of points P from the infinite line a->b (positive = to the right of a->b in a
    y-down frame = cross(b-a, p-a) > 0)."""
    a = np.asarray(a, float); b = np.asarray(b, float)
    u = b - a
    n = np.linalg.norm(u) + 1e-12
    P = np.atleast_2d(P)
    return (u[0] * (P[:, 1] - a[1]) - u[1] * (P[:, 0] - a[0])) / n


def angle_at(a, v, b) -> float:
    """Interior angle a-v-b in degrees."""
    a = np.asarray(a, float); v = np.asarray(v, float); b = np.asarray(b, float)
    u1 = a - v; u2 = b - v
    c = np.dot(u1, u2) / (np.linalg.norm(u1) * np.linalg.norm(u2) + 1e-12)
    return float(np.degrees(np.arccos(np.clip(c, -1.0, 1.0))))


def line_angle(a1, b1, a2, b2) -> float:
    """Acute-or-obtuse angle (deg, 0..180) between directions a1->b1 and a2->b2."""
    u = np.asarray(b1, float) - np.asarray(a1, float)
    v = np.asarray(b2, float) - np.asarray(a2, float)
    c = np.dot(u, v) / (np.linalg.norm(u) * np.linalg.norm(v) + 1e-12)
    return float(np.degrees(np.arccos(np.clip(c, -1.0, 1.0))))


def local_extrema(f: np.ndarray, kind: str, prominence: float, i0: int = 0, i1: int | None = None) -> list[int]:
    """Indices of local maxima (kind='max') or minima ('min') of f in [i0, i1) with at least `prominence` drop on
    both sides before a higher (lower) value is reached (or the interval end)."""
    i1 = len(f) if i1 is None else min(i1, len(f))
    g = f[i0:i1] if kind == "max" else -f[i0:i1]
    out = []
    n = len(g)
    if n < 3:
        return out
    # candidate plateaus/peaks
    for i in range(1, n - 1):
        if g[i] >= g[i - 1] and g[i] > g[i + 1] or (g[i] > g[i - 1] and g[i] >= g[i + 1]):
            # left prominence
            j = i - 1; lm = g[i]
            while j >= 0 and g[j] <= g[i]:
                lm = min(lm, g[j]); j -= 1
            k = i + 1; rm = g[i]
            while k < n and g[k] <= g[i]:
                rm = min(rm, g[k]); k += 1
            if g[i] - lm >= prominence and g[i] - rm >= prominence:
                out.append(i + i0)
    return out


def tangent_point(P: np.ndarray, origin: np.ndarray, idx: np.ndarray, side: str) -> int:
    """Index (into P) of the tangent point from `origin` to the curve samples `idx`: the sample whose direction from
    the origin has the minimal ('min') or maximal ('max') polar angle. Angles are unwrapped relative to the mean
    direction so the result is rotation invariant."""
    idx = np.asarray(idx)
    D = P[idx] - np.asarray(origin, float)
    ang = np.arctan2(D[:, 1], D[:, 0])
    ref = np.arctan2(D[:, 1].mean(), D[:, 0].mean())
    rel = (ang - ref + np.pi) % (2 * np.pi) - np.pi
    j = int(np.argmin(rel) if side == "min" else np.argmax(rel))
    return int(idx[j])


def flat_interval(f: np.ndarray, i: int, tol: float, i0: int = 0, i1: int | None = None) -> tuple[int, int]:
    """Contiguous index interval around i where |f - f[i]| <= tol (used as an extremum-flatness uncertainty)."""
    i1 = len(f) if i1 is None else i1
    a = i
    while a - 1 >= i0 and abs(f[a - 1] - f[i]) <= tol:
        a -= 1
    b = i
    while b + 1 < i1 and abs(f[b + 1] - f[i]) <= tol:
        b += 1
    return a, b


def nearest_index(P: np.ndarray, q) -> int:
    return int(np.argmin(np.sum((P - np.asarray(q, float)) ** 2, axis=1)))


def project_onto_polyline(Q: np.ndarray, P: np.ndarray) -> np.ndarray:
    """Distance of each point in Q to the polyline P (segment-wise exact)."""
    Q = np.atleast_2d(np.asarray(Q, float))
    A = P[:-1]; B = P[1:]
    AB = B - A
    L2 = np.sum(AB ** 2, axis=1) + 1e-18
    out = np.empty(len(Q))
    for k, q in enumerate(Q):
        t = np.clip(np.sum((q - A) * AB, axis=1) / L2, 0, 1)
        C = A + t[:, None] * AB
        out[k] = np.sqrt(np.min(np.sum((C - q) ** 2, axis=1)))
    return out
