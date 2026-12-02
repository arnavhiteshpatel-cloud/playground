"""Face-mesh topology helpers: consistently oriented triangles and per-vertex / per-pixel normals.

The triangle list is taken from MediaPipe's FACE_LANDMARKS_TESSELATION (2556 edges = 852 closed triangles over the
468 mesh vertices). Winding is made consistent by propagating orientation across shared edges (BFS) and the global
sign is chosen so that normals of a frontal face point towards the camera.

Coordinate frame used for normals ("camera frame"): X = image right, Y = image UP, Z = towards the camera.
MediaPipe landmark z is relative depth in px-scale where smaller = closer, so Z = -z.
"""
from __future__ import annotations
from collections import deque
from functools import lru_cache

import numpy as np


@lru_cache(maxsize=1)
def triangles() -> np.ndarray:
    from mediapipe.tasks.python import vision
    T = vision.FaceLandmarksConnections.FACE_LANDMARKS_TESSELATION
    e = np.array([[c.start, c.end] for c in T], dtype=np.int64).reshape(-1, 3, 2)
    tri = e[:, :, 0].copy()
    return _orient(tri)


def _orient(tri: np.ndarray) -> np.ndarray:
    tri = tri.copy()
    edge_map: dict[tuple[int, int], list[int]] = {}
    for t, (a, b, c) in enumerate(tri):
        for u, v in ((a, b), (b, c), (c, a)):
            edge_map.setdefault((min(u, v), max(u, v)), []).append(t)
    seen = np.zeros(len(tri), bool)
    for start in range(len(tri)):
        if seen[start]:
            continue
        seen[start] = True
        q = deque([start])
        while q:
            t = q.popleft()
            a, b, c = tri[t]
            directed = {(a, b), (b, c), (c, a)}
            for u, v in ((a, b), (b, c), (c, a)):
                for n in edge_map[(min(u, v), max(u, v))]:
                    if n == t or seen[n]:
                        continue
                    na, nb, nc = tri[n]
                    nd = {(na, nb), (nb, nc), (nc, na)}
                    if (u, v) in nd:          # same direction -> flip neighbour
                        tri[n] = [na, nc, nb]
                    seen[n] = True
                    q.append(n)
    return tri


def to_camera_frame(landmarks: np.ndarray) -> np.ndarray:
    L = np.asarray(landmarks, dtype=np.float64)[:468, :3]
    return np.stack([L[:, 0], -L[:, 1], -L[:, 2]], axis=1)


def face_normals(landmarks: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Return (tri (F,3), face_normals (F,3) unit, face_areas (F,)) in the camera frame (see module doc)."""
    V = to_camera_frame(landmarks)
    tri = triangles()
    n = np.cross(V[tri[:, 1]] - V[tri[:, 0]], V[tri[:, 2]] - V[tri[:, 0]])
    area = 0.5 * np.linalg.norm(n, axis=1)
    # global sign: area-weighted mean normal should point towards the camera (+Z) for a face that is visible
    # (the face as a whole always faces the camera hemisphere when MediaPipe detects it)
    if np.sum(n[:, 2]) < 0:
        n = -n
    nn = n / (np.linalg.norm(n, axis=1, keepdims=True) + 1e-12)
    return tri, nn, area


def vertex_normals(landmarks: np.ndarray) -> np.ndarray:
    tri, fn, area = face_normals(landmarks)
    vn = np.zeros((468, 3))
    for k in range(3):
        np.add.at(vn, tri[:, k], fn * area[:, None])
    vn /= np.linalg.norm(vn, axis=1, keepdims=True) + 1e-12
    return vn


def rasterize_normals(landmarks: np.ndarray, roi: tuple[int, int, int, int], scale: float,
                      shape: tuple[int, int]) -> tuple[np.ndarray, np.ndarray]:
    """Per-pixel interpolated normals over the ROI grid (barycentric interpolation of vertex normals).

    Returns (normals HxWx3 float32 (0 where no mesh), triangle_id HxW int32 (-1 = none)).
    Only triangles facing the camera (normal Z > 0) are drawn; nearer triangles win (z-buffer on mean depth).
    """
    import cv2
    L = np.asarray(landmarks, dtype=np.float64)
    tri, fn, _ = face_normals(L)
    vn = vertex_normals(L)
    P = (L[:468, :2] - [roi[0], roi[1]]) * scale
    depth = -L[:468, 2]  # larger = closer
    h, w = shape
    tid = np.full((h, w), -1, np.int32)
    order = np.argsort(depth[tri].mean(axis=1))  # far to near, near overwrites
    for t in order:
        if fn[t, 2] <= 0:
            continue
        pts = np.round(P[tri[t]] * 16).astype(np.int32)
        cv2.fillConvexPoly(tid, pts, int(t), lineType=cv2.LINE_8, shift=4)
    nrm = np.zeros((h, w, 3), np.float32)
    ys, xs = np.nonzero(tid >= 0)
    if len(xs):
        t = tid[ys, xs]
        A, B, C = P[tri[t, 0]], P[tri[t, 1]], P[tri[t, 2]]
        q = np.stack([xs + 0.0, ys + 0.0], 1)
        v0, v1, v2 = B - A, C - A, q - A
        d00 = np.sum(v0 * v0, 1); d01 = np.sum(v0 * v1, 1); d11 = np.sum(v1 * v1, 1)
        d20 = np.sum(v2 * v0, 1); d21 = np.sum(v2 * v1, 1)
        den = d00 * d11 - d01 * d01
        den[np.abs(den) < 1e-9] = 1e-9
        bv = (d11 * d20 - d01 * d21) / den
        bw = (d00 * d21 - d01 * d20) / den
        bu = 1 - bv - bw
        bary = np.clip(np.stack([bu, bv, bw], 1), 0, 1)
        n = (bary[:, :, None] * vn[tri[t]]).sum(1)
        n /= np.linalg.norm(n, axis=1, keepdims=True) + 1e-12
        nrm[ys, xs] = n.astype(np.float32)
    return nrm, tid
