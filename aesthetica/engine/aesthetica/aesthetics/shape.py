"""Landmark shape analysis shared by the methodology experiments and the shipped assessment.

* Procrustes alignment (2D similarity on image x,y; or 3D similarity on MediaPipe x,y,z, then the frontal x,y)
* typicality (full Procrustes distance to a sex-specific reference mean shape, x100)
* sex-typicality (projection on the reference male-minus-female mean-shape axis)
* landmark-derived adiposity proxies (Coetzee et al. 2010 family: width-to-height, perimeter-to-area,
  cheek-to-jaw width)

All functions take MediaPipe 478-point landmarks (x, y in image px, y down; z relative depth in px units).
Nothing here infers sex: reference shapes are selected by the caller from the user-chosen sex presentation.
"""
from __future__ import annotations

import numpy as np

# Well-localised mesh points (measure.defs.STABLE_SHAPE_SUBSET: eyes, brows, nose, lips, chin, contour) plus
# the full lower face contour (adiposity / jaw shape).  Fixed list so stored reference shapes stay valid.
_BASE = [33, 133, 159, 145, 70, 105, 107, 55, 46, 52, 129, 64, 98, 61, 37, 0, 17, 13, 14, 168, 6, 4, 2, 9, 152,
         199, 18, 172, 150, 176, 148, 58, 132, 93, 234, 127, 21, 54, 10, 151, 116, 123, 50, 205]
JAW_CONTOUR = [234, 93, 132, 58, 172, 136, 150, 149, 176, 148, 152, 377, 400, 378, 379, 365, 397, 288, 361, 323, 454]


def _mirror_ids(ids):
    from ..detect.topology import SYMMETRY_PERM
    return [int(SYMMETRY_PERM[i]) for i in ids]


def shape_index() -> np.ndarray:
    ids = set(_BASE) | set(JAW_CONTOUR)
    ids |= set(_mirror_ids(sorted(ids)))
    return np.array(sorted(ids), dtype=int)


SHAPE_IDX = shape_index()


def _center_scale(X: np.ndarray) -> np.ndarray:
    X = X - X.mean(0)
    n = np.linalg.norm(X)
    return X / n if n > 0 else X


def procrustes_align(X: np.ndarray, ref: np.ndarray) -> tuple[np.ndarray, float]:
    """Similarity-align X (n x d) onto ref (n x d, centred, unit size). Returns (aligned unit-size X, full
    Procrustes distance sqrt(1 - cos^2 rho))."""
    Xc = _center_scale(np.asarray(X, dtype=np.float64))
    R0 = _center_scale(np.asarray(ref, dtype=np.float64))
    H = Xc.T @ R0
    U, s, Vt = np.linalg.svd(H)
    d = X.shape[1]
    D = np.eye(d)
    D[-1, -1] = np.sign(np.linalg.det(U @ Vt)) or 1.0
    Rm = U @ D @ Vt
    cos_rho = float(np.sum(s * np.diag(D)))
    aligned = cos_rho * (Xc @ Rm)        # full Procrustes fit (scaled by cos rho)
    return aligned, float(np.sqrt(max(0.0, 1.0 - cos_rho ** 2)))


def config(landmarks: np.ndarray, mode: str = "2d") -> np.ndarray:
    L = np.asarray(landmarks, dtype=np.float64)[SHAPE_IDX]
    if mode == "2d":
        return L[:, :2]
    if mode == "3d":
        return L[:, :3]
    raise ValueError(mode)


def gpa(configs: list[np.ndarray], iters: int = 10) -> np.ndarray:
    """Generalised Procrustes mean shape (unit size, centred)."""
    ref = _center_scale(configs[0])
    for _ in range(iters):
        al = [procrustes_align(c, ref)[0] for c in configs]
        new = _center_scale(np.mean(al, axis=0))
        if np.linalg.norm(new - ref) < 1e-10:
            ref = new
            break
        ref = new
    return ref


def frontal_xy(landmarks: np.ndarray, ref3d: np.ndarray | None = None, mode: str = "2d") -> np.ndarray:
    """Shape configuration used for typicality / dimorphism: 2D image x,y (mode '2d'), or 3D-aligned onto a 3D
    reference and projected to the frontal plane (mode '3d')."""
    if mode == "2d" or ref3d is None:
        return config(landmarks, "2d")
    al, _ = procrustes_align(config(landmarks, "3d"), ref3d)
    return al[:, :2]


def typicality(xy: np.ndarray, ref_mean_xy: np.ndarray) -> float:
    """Full Procrustes distance x100 to the reference mean (larger = more distinctive)."""
    return 100.0 * procrustes_align(xy, ref_mean_xy)[1]


def shape_vector(xy: np.ndarray, ref_mean_xy: np.ndarray) -> np.ndarray:
    """Procrustes-aligned (onto the reference) tangent coordinates, flattened."""
    al, _ = procrustes_align(xy, ref_mean_xy)
    return (al - _center_scale(ref_mean_xy)).ravel()


def _roll_aligned_2d(landmarks: np.ndarray) -> np.ndarray:
    L = np.asarray(landmarks, dtype=np.float64)[:, :2]
    v = L[263] - L[33]
    a = -np.arctan2(v[1], v[0])
    R = np.array([[np.cos(a), -np.sin(a)], [np.sin(a), np.cos(a)]])
    return (L - L[168]) @ R.T


def adiposity_proxies(landmarks: np.ndarray) -> dict:
    """Unit-free 2D adiposity proxies (Coetzee et al. 2010 family), in a roll-aligned frame:
    whr  : bizygomatic width / (upper-lip - brow) height   (facial width-to-height)
    cjwr : bizygomatic width / bigonial width               (cheek-to-jaw width)
    par  : lower-face perimeter / area x biocular width     (perimeter-to-area, scale-normalised)
    lfw  : face width at mouth-corner level / bizygomatic   (lower-face fullness)"""
    P = _roll_aligned_2d(landmarks)
    bizyg = abs(P[454, 0] - P[234, 0])
    bigon = abs(P[397, 0] - P[172, 0])
    brow_y = 0.5 * (P[105, 1] + P[334, 1])
    h = abs(P[0, 1] - brow_y)
    poly = P[JAW_CONTOUR]
    closed = np.vstack([poly, poly[:1]])
    per = float(np.sum(np.linalg.norm(np.diff(closed, axis=0), axis=1)))
    x, y = poly[:, 0], poly[:, 1]
    area = 0.5 * abs(float(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1))))
    biocular = float(np.linalg.norm(P[263] - P[33]))
    # face width at mouth-corner level: interpolate the contour at y of the mouth corners
    ym = 0.5 * (P[61, 1] + P[291, 1])
    left = P[[234, 93, 132, 58, 172, 136, 150]]
    right = P[[454, 323, 361, 288, 397, 365, 379]]

    def xat(chain):
        for a, b in zip(chain[:-1], chain[1:]):
            if (a[1] - ym) * (b[1] - ym) <= 0 and a[1] != b[1]:
                t = (ym - a[1]) / (b[1] - a[1])
                return a[0] + t * (b[0] - a[0])
        return np.nan
    wm = abs(xat(right) - xat(left))
    return {"whr": bizyg / h if h > 0 else np.nan, "cjwr": bizyg / bigon if bigon > 0 else np.nan,
            "par": per * biocular / area if area > 0 else np.nan, "lfw": wm / bizyg if bizyg > 0 else np.nan}


def align_batch(Xs: np.ndarray, ref: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Vectorised procrustes_align for a stack (N, n, d). Returns (aligned (N,n,d), distances (N,))."""
    X = np.asarray(Xs, dtype=np.float64)
    X = X - X.mean(1, keepdims=True)
    X = X / np.linalg.norm(X, axis=(1, 2), keepdims=True)
    R0 = _center_scale(np.asarray(ref, dtype=np.float64))
    H = np.einsum("nij,ik->njk", X, R0)
    U, s, Vt = np.linalg.svd(H)
    det = np.sign(np.linalg.det(U @ Vt))
    det[det == 0] = 1.0
    d = X.shape[2]
    D = np.tile(np.eye(d), (len(X), 1, 1))
    D[:, -1, -1] = det
    Rm = U @ D @ Vt
    cos_rho = np.einsum("ni,nii->n", s, D)
    aligned = cos_rho[:, None, None] * np.einsum("nij,njk->nik", X, Rm)
    return aligned, np.sqrt(np.clip(1.0 - cos_rho ** 2, 0, None))


def gpa_batch(Xs: np.ndarray, iters: int = 20) -> np.ndarray:
    X = np.asarray(Xs, dtype=np.float64)
    ref = _center_scale(X[0])
    for _ in range(iters):
        al, _ = align_batch(X, ref)
        new = _center_scale(al.mean(0))
        if np.linalg.norm(new - ref) < 1e-12:
            return new
        ref = new
    return ref
