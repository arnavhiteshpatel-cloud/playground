"""3D face shape models for pose fitting, in the engine *head frame* (mm):
X = subject's left (image right when frontal), Y = down (towards chin), Z = into the head (away from a
camera that faces the subject). A frontal upright face then has R = I in the OpenCV camera frame.

* ``canonical``: MediaPipe canonical face model (average adult, IPD between eye-fissure centres 63.0 mm).
* ``person``: the detected landmarks' (x, y, z) treated as a scaled-orthographic 3D shape, aligned to the
  canonical model by a weighted similarity (Umeyama) on the rigid Procrustes landmarks and scaled to the
  canonical size. Captures the person's proportions, but inherits any perspective distortion present in the
  photo and MediaPipe's depth prior.
"""
from __future__ import annotations

import numpy as np

from ..detect.topology import (CANONICAL_CM, N_LANDMARKS, N_MESH, PROCRUSTES_IDS, PROCRUSTES_WEIGHTS,
                               canonical_head_frame_mm)

# Landmark groups (MediaPipe FaceLandmarksConnections) excluded from rigid fitting: they move with
# expression (lips, eyelids, brows) or are silhouette/contour points that slide with pose (face oval).
_LIPS = (0, 13, 14, 17, 37, 39, 40, 61, 78, 80, 81, 82, 84, 87, 88, 91, 95, 146, 178, 181, 185, 191, 267, 269,
         270, 291, 308, 310, 311, 312, 314, 317, 318, 321, 324, 375, 402, 405, 409, 415)
_EYES = (7, 33, 133, 144, 145, 153, 154, 155, 157, 158, 159, 160, 161, 163, 173, 246, 249, 263, 362, 373, 374,
         380, 381, 382, 384, 385, 386, 387, 388, 390, 398, 466)
_BROWS = (46, 52, 53, 55, 63, 65, 66, 70, 105, 107, 276, 282, 283, 285, 293, 295, 296, 300, 334, 336)
_OVAL = (10, 21, 54, 58, 67, 93, 103, 109, 127, 132, 136, 148, 149, 150, 152, 162, 172, 176, 234, 251, 284, 288,
         297, 323, 332, 338, 356, 361, 365, 377, 378, 379, 389, 397, 400, 454)
EYE_CORNERS = (33, 133, 362, 263)


def rigid_ids(min_y_cm: float = -2.5) -> np.ndarray:
    """Mesh indices used for rigid PnP: excludes lips/eyelids/brows/face-oval and everything below the
    subnasale level (canonical y < -2.5 cm: upper lip, mouth, chin, jaw), keeps the four eye corners."""
    ex = set(_LIPS) | set(_EYES) | set(_BROWS) | set(_OVAL)
    keep = [i for i in range(N_MESH) if i not in ex and CANONICAL_CM[i, 1] > min_y_cm]
    return np.array(sorted(set(keep) | set(EYE_CORNERS)), dtype=np.int64)


RIGID_IDS = rigid_ids()


def canonical_shape() -> np.ndarray:
    """(478,3) mm head frame; iris rows (468..477) are approximated from the eye fissures:
    centre = midpoint of the eye corners pushed 2 mm into the head; contour = centre +- 5.85 mm (HVID/2)
    horizontally/vertically (only used for visualisation / back-projection, never for fitting)."""
    C = canonical_head_frame_mm()
    out = np.zeros((N_LANDMARKS, 3))
    out[:N_MESH] = C
    for c0, (a, b) in ((468, (33, 133)), (473, (362, 263))):
        ctr = (C[a] + C[b]) / 2.0 + np.array([0.0, 0.0, 2.0])
        out[c0] = ctr
        r = 11.7 / 2.0
        out[c0 + 1] = ctr + [r, 0, 0]
        out[c0 + 2] = ctr + [0, -r, 0]
        out[c0 + 3] = ctr + [-r, 0, 0]
        out[c0 + 4] = ctr + [0, r, 0]
    return out


def umeyama(src: np.ndarray, dst: np.ndarray, w: np.ndarray | None = None, with_scale: bool = True):
    """Weighted similarity (s, R, t) minimising sum w |s R src + t - dst|^2. Returns s, R(3x3), t(3,)."""
    src = np.asarray(src, float)
    dst = np.asarray(dst, float)
    w = np.ones(len(src)) if w is None else np.asarray(w, float)
    w = w / w.sum()
    ms, md = (w[:, None] * src).sum(0), (w[:, None] * dst).sum(0)
    xs, xd = src - ms, dst - md
    cov = (w[:, None] * xd).T @ xs
    U, D, Vt = np.linalg.svd(cov)
    S = np.eye(3)
    if np.linalg.det(U) * np.linalg.det(Vt) < 0:
        S[2, 2] = -1
    R = U @ S @ Vt
    var_s = (w * (xs ** 2).sum(1)).sum()
    s = float(np.trace(np.diag(D) @ S) / var_s) if with_scale else 1.0
    t = md - s * R @ ms
    return s, R, t


def person_shape(landmarks: np.ndarray) -> np.ndarray:
    """Person-specific (478,3) shape in head-frame mm from MediaPipe (x, y, z) px landmarks."""
    P = np.asarray(landmarks, float)[:, :3]
    C = canonical_head_frame_mm()
    ids = PROCRUSTES_IDS
    s, R, t = umeyama(P[ids], C[ids], PROCRUSTES_WEIGHTS)
    return (s * (R @ P.T)).T + t


def eye_centres(L: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Midpoints of the palpebral fissures (right: 33/133, left: 362/263) — gaze-independent eye centres."""
    L = np.asarray(L)
    return (L[33] + L[133]) / 2.0, (L[362] + L[263]) / 2.0


def ipd_proxy(L: np.ndarray) -> float:
    r, l = eye_centres(L)
    return float(np.linalg.norm(np.asarray(r) - np.asarray(l)))
