"""Annotated landmark overlay images (PNG) for the app / report."""
from __future__ import annotations

from typing import Optional

import cv2
import numpy as np

from .topology import N_MESH, TRIANGLES

_CONTOURS = None


def _contours():
    global _CONTOURS
    if _CONTOURS is None:
        from mediapipe.tasks.python.vision import FaceLandmarksConnections as C
        _CONTOURS = {
            "oval": [(c.start, c.end) for c in C.FACE_LANDMARKS_FACE_OVAL],
            "eyes": [(c.start, c.end) for c in C.FACE_LANDMARKS_LEFT_EYE + C.FACE_LANDMARKS_RIGHT_EYE],
            "brows": [(c.start, c.end) for c in C.FACE_LANDMARKS_LEFT_EYEBROW + C.FACE_LANDMARKS_RIGHT_EYEBROW],
            "lips": [(c.start, c.end) for c in C.FACE_LANDMARKS_LIPS],
            "nose": [(c.start, c.end) for c in C.FACE_LANDMARKS_NOSE],
        }
    return _CONTOURS


def draw_overlay(rgb: np.ndarray, faces: list, poses: Optional[list] = None, max_side: int = 1600) -> np.ndarray:
    """Return an RGB image with mesh, feature contours, iris circles, bbox and pose text for each face."""
    H, W = rgb.shape[:2]
    k = min(1.0, max_side / max(H, W))
    img = cv2.resize(rgb, (int(round(W * k)), int(round(H * k))), interpolation=cv2.INTER_AREA) if k < 1 else rgb.copy()
    img = np.ascontiguousarray(img)
    sh = 4  # fixed-point subpixel bits
    colors = {"oval": (255, 255, 255), "eyes": (80, 220, 255), "brows": (255, 200, 60), "lips": (255, 90, 120),
              "nose": (120, 255, 120)}
    lw = max(1, int(round(max(img.shape[:2]) / 800)))
    for fi, face in enumerate(faces):
        L = face.landmarks[:, :2] * k
        P = np.round(L * (1 << sh)).astype(np.int64)
        vis = face.visibility if face.visibility is not None else np.ones(len(L))
        mesh = img.copy()
        for t in TRIANGLES:
            if min(vis[t]) < 0.3:
                continue
            cv2.polylines(mesh, [P[t].reshape(-1, 1, 2).astype(np.int32)], True, (200, 200, 200), 1, cv2.LINE_AA, sh)
        img = cv2.addWeighted(mesh, 0.35, img, 0.65, 0)
        for name, edges in _contours().items():
            for a, b in edges:
                cv2.line(img, tuple(int(v) for v in P[a]), tuple(int(v) for v in P[b]), colors[name], lw, cv2.LINE_AA, sh)
        for c0 in (468, 473):
            ctr = L[c0]
            r = np.linalg.norm(L[c0 + 1] - L[c0 + 3]) / 2.0
            cv2.circle(img, (int(round(ctr[0] * (1 << sh))), int(round(ctr[1] * (1 << sh)))),
                       max(1, int(round(r * (1 << sh)))), (255, 255, 0), lw, cv2.LINE_AA, sh)
        x0, y0, x1, y1 = [int(round(v * k)) for v in face.bbox]
        cv2.rectangle(img, (x0, y0), (x1, y1), (0, 255, 0) if fi == 0 else (255, 160, 0), lw)
        label = f"face {fi}"
        if poses and fi < len(poses) and poses[fi] is not None:
            p = poses[fi]
            label += f"  yaw {p.yaw:+.0f} pitch {p.pitch:+.0f} roll {p.roll:+.0f} ({p.view_class})"
        fs = max(0.4, img.shape[1] / 1600)
        cv2.putText(img, label, (x0, max(12, y0 - 6)), cv2.FONT_HERSHEY_SIMPLEX, fs, (0, 0, 0), 3 * lw, cv2.LINE_AA)
        cv2.putText(img, label, (x0, max(12, y0 - 6)), cv2.FONT_HERSHEY_SIMPLEX, fs, (255, 255, 255), lw, cv2.LINE_AA)
    return img


def draw_normalized(nf, size: int = 512) -> np.ndarray:
    """Scatter plot of normalised frontal landmarks (x right, y down) on a white canvas."""
    P = np.asarray(nf.landmarks_frontal)[:N_MESH, :2]
    img = np.full((size, size, 3), 255, np.uint8)
    lo, hi = P.min(0), P.max(0)
    s = 0.85 * size / max(hi - lo)
    c = (lo + hi) / 2
    Q = (P - c) * s + size / 2
    S = getattr(nf, "samples", None)
    if S is not None and len(S) > 1:
        for smp in S:
            for q in ((np.asarray(smp)[:N_MESH, :2] - c) * s + size / 2):
                cv2.circle(img, (int(q[0]), int(q[1])), 1, (190, 190, 255), -1)
    for q in Q:
        cv2.circle(img, (int(round(q[0])), int(round(q[1]))), 1, (40, 40, 40), -1)
    cv2.putText(img, f"{nf.method} [{nf.units}]", (8, 18), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 0, 0), 1, cv2.LINE_AA)
    return img
