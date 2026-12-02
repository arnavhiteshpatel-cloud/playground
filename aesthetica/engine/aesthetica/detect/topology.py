"""MediaPipe 478-point face-mesh topology: canonical model, triangles, left/right symmetry permutation.

Symmetry permutation ``SYMMETRY_PERM`` (length 478): ``SYMMETRY_PERM[i]`` is the index of the anatomical
mirror partner of landmark ``i`` (e.g. right outer eye corner 33 <-> left outer eye corner 263).

Derivation (see ``build_symmetry_perm``):
  * mesh vertices 0..467: nearest neighbour of the x-mirrored canonical vertex (canonical_face_model.obj is
    exactly bilaterally symmetric: max residual 0.0 cm, 28 midline vertices map to themselves, minimum gap to
    the second-nearest candidate 0.117 cm, all 898 triangles map onto triangles);
  * iris 468..477 (not in the canonical OBJ): centres 468<->473; contours ordered (+x, up, -x, down) for both
    eyes in image space, so mirroring maps 469<->476, 470<->475, 471<->474, 472<->477. Verified empirically by
    detecting on an image and its horizontal mirror (mean |L - mirror(L_flipped)[perm]| = 0.9-1.9 % of the
    outer-canthal distance on 4 synthetic faces vs 60 % for the identity mapping).
Verified at import: the permutation is an involution.
"""
from __future__ import annotations

import numpy as np

from . import _canonical_mesh as _cm

N_LANDMARKS = 478
N_MESH = 468

CANONICAL_CM = np.asarray(_cm.VERTICES, dtype=np.float64)          # (468,3) cm, x=subject-left, y=up, z=to viewer
TRIANGLES = np.asarray(_cm.TRIANGLES, dtype=np.int64)              # (898,3)
PROCRUSTES_IDS = np.asarray(_cm.PROCRUSTES_IDS, dtype=np.int64)
PROCRUSTES_WEIGHTS = np.asarray(_cm.PROCRUSTES_WEIGHTS, dtype=np.float64)

# Named landmarks (MediaPipe indices). "right"/"left" = subject's anatomical side.
IDX = {
    "nose_tip": 1, "pronasale": 4, "nasion": 168, "glabella": 9, "forehead_top": 10, "menton": 152,
    "subnasale": 2, "right_eye_outer": 33, "right_eye_inner": 133, "left_eye_inner": 362, "left_eye_outer": 263,
    "right_eye_upper": 159, "right_eye_lower": 145, "left_eye_upper": 386, "left_eye_lower": 374,
    "right_iris": 468, "left_iris": 473, "mouth_right": 61, "mouth_left": 291, "upper_lip": 13, "lower_lip": 14,
    "right_cheek_oval": 234, "left_cheek_oval": 454, "right_alar": 129, "left_alar": 358,
    "right_tragus_oval": 127, "left_tragus_oval": 356,
}
RIGHT_IRIS = (468, 469, 470, 471, 472)   # centre, +x, up, -x, down (image space)
LEFT_IRIS = (473, 474, 475, 476, 477)
FACE_OVAL = (10, 338, 297, 332, 284, 251, 389, 356, 454, 323, 361, 288, 397, 365, 379, 378, 400, 377, 152, 148,
             176, 149, 150, 136, 172, 58, 132, 93, 234, 127, 162, 21, 54, 103, 67, 109)


def build_symmetry_perm() -> np.ndarray:
    V = CANONICAL_CM
    M = V * np.array([-1.0, 1.0, 1.0])
    D = np.linalg.norm(M[:, None, :] - V[None, :, :], axis=2)
    perm = np.empty(N_LANDMARKS, dtype=np.int64)
    perm[:N_MESH] = D.argmin(axis=1)
    iris = {468: 473, 469: 476, 470: 475, 471: 474, 472: 477}
    for a, b in iris.items():
        perm[a] = b
        perm[b] = a
    return perm


def symmetry_diagnostics(perm: np.ndarray) -> dict:
    V = CANONICAL_CM
    M = V * np.array([-1.0, 1.0, 1.0])
    res = np.linalg.norm(M - V[perm[:N_MESH]], axis=1)
    tri = {tuple(sorted(t)) for t in TRIANGLES.tolist()}
    mirrored = sum(tuple(sorted(perm[t])) in tri for t in TRIANGLES)
    return {"involution": bool((perm[perm] == np.arange(N_LANDMARKS)).all()),
            "max_residual_cm": float(res.max()), "n_fixed": int((perm == np.arange(N_LANDMARKS)).sum()),
            "triangles_mirrored": int(mirrored), "n_triangles": int(len(TRIANGLES))}


SYMMETRY_PERM = build_symmetry_perm()
assert (SYMMETRY_PERM[SYMMETRY_PERM] == np.arange(N_LANDMARKS)).all(), "symmetry permutation must be an involution"


def mirror_landmarks(L: np.ndarray, width: float) -> np.ndarray:
    """Map landmarks detected on a horizontally mirrored image back to the original image.

    ``L``: (...,478,C) in mirrored-image px (C>=2). Returns the same shape in original px with indices permuted
    so that index i is again anatomical landmark i. MediaPipe reports continuous coordinates (x_norm * W, pixel
    j spans [j, j+1)), for which the exact mirror is x' = W - x. z (depth) is unchanged by a mirror.
    """
    out = np.array(L, dtype=np.float64, copy=True)
    out[..., 0] = width - out[..., 0]
    return out[..., SYMMETRY_PERM, :]


def canonical_head_frame_mm() -> np.ndarray:
    """Canonical model in the engine's *head frame* (mm): X = subject's left (image right when frontal),
    Y = down (towards chin), Z = into the head (away from a camera facing the subject).
    With this frame a frontal, upright face has rotation R = I in the OpenCV camera frame
    (x right, y down, z forward)."""
    return CANONICAL_CM * np.array([10.0, -10.0, -10.0])


def vertex_normals(P: np.ndarray, tris: np.ndarray = TRIANGLES) -> np.ndarray:
    """Area-weighted vertex normals for mesh points P (468+,3) using the canonical triangle list.
    Orientation follows the OBJ winding (outward in the canonical frame)."""
    P = np.asarray(P, dtype=np.float64)[:N_MESH]
    a, b, c = P[tris[:, 0]], P[tris[:, 1]], P[tris[:, 2]]
    fn = np.cross(b - a, c - a)
    n = np.zeros_like(P)
    for k in range(3):
        np.add.at(n, tris[:, k], fn)
    n /= np.linalg.norm(n, axis=1, keepdims=True) + 1e-12
    return n
