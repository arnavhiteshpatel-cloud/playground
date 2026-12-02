"""Lateral-view / mis-fit detection for MediaPipe face meshes.

MediaPipe's FaceLandmarker always returns a complete, plausible frontal-topology mesh. On true profile photos it
either fits the visible half-face (reporting |yaw| ~40-60 deg instead of ~90) or, frequently via the small-face tiled
search, fits a "face" onto an ear, a hair bun or the chin (often reported as frontal). VAL-v1: 189/408 London profile
images returned a face, 82 classified frontal/near-frontal. These checks use evidence independent of the mesh pose:

* TTA stability: on real faces every augmented pass re-detects the same face (London dev subset: 140/140 front and
  3/4 images had 8/8 successful passes, max pass deviation <= 0.043 IOD); mis-fits are re-detected inconsistently.
* Mirror symmetry of image appearance about the mesh midline: zero-mean NCC between small patches at landmark i and
  the horizontally mirrored patch at its symmetric partner P[i] (roll-aligned crop, gain/offset invariant per patch,
  hence fairly robust to side light). A frontal claim (small |yaw|) on a real face is strongly symmetric.
* Nose-tip silhouette: colour just beyond the nose tip (away from the face centre) compared with cheek skin and the
  image-border background (0 = skin-like, 1 = background-like). In a true profile the nose tip is on the silhouette.
Thresholds and their dev evidence are documented in ``decide`` and engine/README.md.
"""
from __future__ import annotations

from typing import Optional

import cv2
import numpy as np

from .topology import CANONICAL_CM, N_MESH, SYMMETRY_PERM

_PAIRS = np.array([i for i in range(N_MESH) if CANONICAL_CM[i, 0] < -0.8 and SYMMETRY_PERM[i] != i
                   and abs(CANONICAL_CM[i, 1]) < 9.0], dtype=np.int64)


def _eye_centres(L):
    return (L[33] + L[133]) / 2.0, (L[362] + L[263]) / 2.0


def mirror_symmetry(rgb: np.ndarray, L: np.ndarray, half: int = 5) -> tuple[float, int]:
    """Median zero-mean NCC between patch(i) and mirrored patch(P[i]) over ~190 symmetric landmark pairs, on a
    roll-aligned grey crop scaled to 64 px between the fissure centres. Returns (score, n_pairs)."""
    r, l = _eye_centres(L)
    c = (r[:2] + l[:2]) / 2.0
    d = l[:2] - r[:2]
    iod = float(np.hypot(*d))
    if iod < 1e-3:
        return float("nan"), 0
    ang = float(np.degrees(np.arctan2(d[1], d[0])))
    s = 64.0 / iod
    M = cv2.getRotationMatrix2D((float(c[0]), float(c[1])), ang, s)
    M[:, 2] += np.array([128.0, 100.0]) - c
    g = cv2.cvtColor(np.ascontiguousarray(rgb), cv2.COLOR_RGB2GRAY)
    if s < 1.0:
        k = max(1, int(round(1.0 / s)))
        g = cv2.blur(g, (k, k))
    g = cv2.warpAffine(g, M, (256, 256), flags=cv2.INTER_LINEAR).astype(np.float32)
    Q = (M[:, :2] @ L[:, :2].T).T + M[:, 2]
    vals = []
    for i in _PAIRS:
        a, b = Q[i], Q[SYMMETRY_PERM[i]]
        xa, ya, xb, yb = int(round(a[0])), int(round(a[1])), int(round(b[0])), int(round(b[1]))
        if min(xa, ya, xb, yb) < half or max(xa, ya, xb, yb) >= 256 - half:
            continue
        pa = g[ya - half:ya + half + 1, xa - half:xa + half + 1]
        pb = g[yb - half:yb + half + 1, xb - half:xb + half + 1][:, ::-1]
        pa = pa - pa.mean()
        pb = pb - pb.mean()
        den = float(np.sqrt((pa * pa).sum() * (pb * pb).sum()))
        if den < 1e-3:
            continue
        vals.append(float((pa * pb).sum()) / den)
    return (float(np.median(vals)) if vals else float("nan")), len(vals)


def nose_silhouette(rgb: np.ndarray, L: np.ndarray) -> float:
    """0 = region just beyond the nose tip looks like cheek skin, 1 = looks like the image-border background."""
    H, W = rgb.shape[:2]
    lab = cv2.cvtColor(np.ascontiguousarray(rgb), cv2.COLOR_RGB2LAB).astype(np.float32)
    iod = float(np.linalg.norm(L[33, :2] - L[263, :2]))
    ctr = L[:N_MESH, :2].mean(0)
    tip = L[4, :2]
    dv = tip - ctr
    n = float(np.linalg.norm(dv))
    if n < 1e-6 or iod < 1e-6:
        return float("nan")
    p = tip + dv / n * 0.18 * iod
    h = max(2, int(0.04 * iod))
    x, y = int(p[0]), int(p[1])
    if not (h <= x < W - h and h <= y < H - h):
        return 1.0
    patch = lab[y - h:y + h + 1, x - h:x + h + 1].reshape(-1, 3).mean(0)
    sk = []
    for i in (50, 280, 205, 425, 123, 352):
        xx, yy = int(L[i, 0]), int(L[i, 1])
        if h <= xx < W - h and h <= yy < H - h:
            sk.append(lab[yy - h:yy + h + 1, xx - h:xx + h + 1].reshape(-1, 3).mean(0))
    if not sk:
        return float("nan")
    skin = np.median(sk, axis=0)
    b = 10
    border = np.concatenate([lab[:b].reshape(-1, 3), lab[-b:].reshape(-1, 3), lab[:, :b].reshape(-1, 3),
                             lab[:, -b:].reshape(-1, 3)])
    bg = np.median(border, axis=0)
    ds, db = float(np.linalg.norm(patch - skin)), float(np.linalg.norm(patch - bg))
    return ds / (ds + db + 1e-6)


def features(rgb: np.ndarray, face) -> dict:
    tta = (face.meta or {}).get("tta", {})
    nreq = int(tta.get("n_requested") or 1)
    succ = (tta.get("n_succeeded", nreq) / nreq) if nreq > 1 else None
    devs = tta.get("pass_deviation_iod") or []
    sym, npairs = mirror_symmetry(rgb, face.landmarks)
    return {"tta_success": succ, "tta_max_dev_iod": (float(max(devs)) if (devs and nreq > 1) else None),
            "symmetry": sym, "symmetry_pairs": npairs, "nose_silhouette": nose_silhouette(rgb, face.landmarks),
            "strategy": (face.meta or {}).get("strategy")}


# Decision thresholds. Dev evidence (validation DEV split renders 972 detections, London smiling subjects <= 040:
# 105 front/3-4 + 19 profile detections, 11 GAN faces; see engine/README.md):
#  * TTA success: all 1088 true-face detections 8/8 passes; profile mis-fits 0.12-0.88 (14/19 < 0.75).
#  * max pass deviation: true faces p99 0.040 IOD, > 0.06 only for renders at true |yaw| 60 (estimated 49-51 deg);
#    mis-fits with |estimated yaw| < 40: 0.048-0.39 (or a single successful pass).
#  * mirror symmetry for estimated |yaw| < 20: true faces min 0.278 (hard side light), p1 0.40; mis-fits <= 0.078.
#    20-25 deg: true faces min 0.159.
#  * estimated |view yaw| of genuine half-face fits on true profiles 54-67 deg vs <= 51 for renders at true 60 deg
#    and <= 45 for London 3/4 views -> >= 53 deg is classified profile.
TTA_MIN_SUCCESS = 0.75
TTA_MAX_DEV = 0.06
TTA_DEV_MAX_YAW = 40.0
PROFILE_MIN_YAW = 53.0
SYM_FRONTAL_MAX_YAW = 25.0


def symmetry_threshold(abs_yaw: float) -> float:
    """Minimum plausible mirror symmetry for a real face at estimated |yaw| < 25 deg."""
    return 0.20 if abs_yaw < 20.0 else 0.12


def decide(feat: dict, abs_yaw: Optional[float]) -> dict:
    """Returns {profile, misfit_suspected, reasons, ...}. ``misfit_suspected`` => the mesh is not a reliable fit of a
    face (ear / hair / partial profile); ``profile`` => treat as a lateral view (route to the profile module, no
    frontal measurements)."""
    reasons = []
    unstable = False
    if feat.get("tta_success") is not None and feat["tta_success"] < TTA_MIN_SUCCESS:
        unstable = True
        reasons.append(f"detection unstable under test-time augmentation ({feat['tta_success']:.2f} of passes found it)")
    md = feat.get("tta_max_dev_iod")
    if md is not None and md > TTA_MAX_DEV and (abs_yaw is None or abs_yaw < TTA_DEV_MAX_YAW):
        unstable = True
        reasons.append(f"augmented passes disagree by {md:.3f} IOD (> {TTA_MAX_DEV}) at a near-frontal pose")
    asym = False
    sym = feat.get("symmetry")
    if abs_yaw is not None and abs_yaw < SYM_FRONTAL_MAX_YAW and sym is not None and np.isfinite(sym):
        thr = symmetry_threshold(abs_yaw)
        if sym < thr:
            asym = True
            reasons.append(f"near-frontal pose ({abs_yaw:.0f} deg) but the image is not mirror-symmetric about the mesh "
                           f"(NCC {sym:.2f} < {thr:.2f}): mesh probably fitted to an ear/hair/half face")
    steep = bool(abs_yaw is not None and abs_yaw >= PROFILE_MIN_YAW)
    if steep:
        reasons.append(f"estimated |yaw| {abs_yaw:.0f} >= {PROFILE_MIN_YAW:.0f} deg (half-face fit; true view likely "
                       "more lateral - the estimator under-reads large yaw)")
    misfit = unstable or asym
    return {"profile": bool(misfit or steep), "misfit_suspected": bool(misfit), "unstable": unstable,
            "asymmetric": asym, "steep_yaw": steep,
            "nose_on_silhouette": bool(feat.get("nose_silhouette") is not None
                                       and np.isfinite(feat.get("nose_silhouette", np.nan))
                                       and feat["nose_silhouette"] >= 0.7),
            "reasons": reasons}
