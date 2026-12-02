"""Tiny z-buffered, supersampled triangle rasterizer (numpy) used by the 3D try-on renderers.

Screen coordinates are work-image pixels (continuous; pixel (c, r) centre at (c + 0.5, r + 0.5)). A raster covers
an integer box of the work image at ``ss`` samples per pixel per axis. Depth is interpolated linearly in screen
space (adequate for the small triangles used here). Attributes are interpolated per vertex.
"""
from __future__ import annotations

import numpy as np


class Raster:
    def __init__(self, box: tuple[int, int, int, int], ss: int = 3, n_attr: int = 0):
        self.box = tuple(int(v) for v in box)
        x0, y0, x1, y1 = self.box
        self.ss = int(ss)
        self.w, self.h = (x1 - x0) * self.ss, (y1 - y0) * self.ss
        self.z = np.full((self.h, self.w), np.inf, np.float32)
        self.attr = np.zeros((self.h, self.w, max(1, n_attr)), np.float32) if n_attr else None
        self.id = np.full((self.h, self.w), -1, np.int32)

    def to_raster(self, uv: np.ndarray) -> np.ndarray:
        x0, y0 = self.box[0], self.box[1]
        return (np.asarray(uv, np.float64) - [x0, y0]) * self.ss - 0.5   # sample centres at integer coords

    def draw(self, tri_uv: np.ndarray, tri_z: np.ndarray, tri_attr: np.ndarray | None = None,
             tri_id: np.ndarray | None = None, ztest: np.ndarray | None = None, z_margin: float = 0.0) -> None:
        """tri_uv (T,3,2) work px, tri_z (T,3), tri_attr (T,3,K). ``ztest``: optional occluder depth buffer
        (same raster) - samples farther than ztest + z_margin are rejected."""
        P = self.to_raster(tri_uv.reshape(-1, 2)).reshape(-1, 3, 2)
        T = len(P)
        for t in range(T):
            p = P[t]
            xmin = max(int(np.floor(p[:, 0].min())), 0)
            xmax = min(int(np.ceil(p[:, 0].max())), self.w - 1)
            ymin = max(int(np.floor(p[:, 1].min())), 0)
            ymax = min(int(np.ceil(p[:, 1].max())), self.h - 1)
            if xmin > xmax or ymin > ymax:
                continue
            (ax, ay), (bx, by), (cx, cy) = p
            den = (by - cy) * (ax - cx) + (cx - bx) * (ay - cy)
            if abs(den) < 1e-9:
                continue
            xs = np.arange(xmin, xmax + 1, dtype=np.float64)
            ys = np.arange(ymin, ymax + 1, dtype=np.float64)[:, None]
            w0 = ((by - cy) * (xs - cx) + (cx - bx) * (ys - cy)) / den
            w1 = ((cy - ay) * (xs - cx) + (ax - cx) * (ys - cy)) / den
            w2 = 1.0 - w0 - w1
            inside = (w0 >= -1e-7) & (w1 >= -1e-7) & (w2 >= -1e-7)
            if not inside.any():
                continue
            zt = tri_z[t]
            z = (w0 * zt[0] + w1 * zt[1] + w2 * zt[2]).astype(np.float32)
            zb = self.z[ymin:ymax + 1, xmin:xmax + 1]
            ok = inside & (z < zb)
            if ztest is not None:
                ok &= z <= ztest[ymin:ymax + 1, xmin:xmax + 1] + z_margin
            if not ok.any():
                continue
            zb[ok] = z[ok]
            if tri_id is not None:
                self.id[ymin:ymax + 1, xmin:xmax + 1][ok] = tri_id[t]
            if self.attr is not None and tri_attr is not None:
                a = tri_attr[t]
                val = (w0[..., None] * a[0] + w1[..., None] * a[1] + w2[..., None] * a[2]).astype(np.float32)
                self.attr[ymin:ymax + 1, xmin:xmax + 1][ok] = val[ok]

    def coverage(self) -> np.ndarray:
        return np.isfinite(self.z)

    def downsample(self, a: np.ndarray) -> np.ndarray:
        """Box-filter a raster-resolution array (H,W[,C]) to work-image resolution of the box."""
        import cv2
        x0, y0, x1, y1 = self.box
        return cv2.resize(np.ascontiguousarray(a, np.float32), (x1 - x0, y1 - y0), interpolation=cv2.INTER_AREA)


def strip_triangles(A: np.ndarray, B: np.ndarray, closed: bool = False) -> np.ndarray:
    """Triangles (index pairs) of a quad strip between polylines A[i] and B[i] (same length N).
    Returns (M,3) indices into the concatenation [A; B]."""
    n = len(A)
    idx = []
    rng = range(n) if closed else range(n - 1)
    for i in rng:
        j = (i + 1) % n
        idx.append((i, j, n + i))
        idx.append((j, n + j, n + i))
    return np.asarray(idx, np.int64)
