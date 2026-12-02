"""Perspective- and pose-normalised ("frontalised") landmarks.

``normalize_face`` (method ``persp_backproject_v1``):
  1. Camera rays r_i = ((u_i - cx)/f, (v_i - cy)/f, 1) through the *observed* 2D landmarks.
  2. Depth along each ray from the rigid fit. ``depth_source``:
       "model"     - depth of the fitted 3D shape model point (default; canonical model at the fitted pose);
       "mp_affine" - MediaPipe's per-landmark relative depth z, mapped to metric depth by a per-face affine fit
                     (Z_model ~ a + b z over the rigid landmarks), i.e. person-specific relative depths.
  3. X_cam = Z r  ->  head frame X_head = R^T (X_cam - t)  (removes pose); orthographic frontal projection =
     simply dropping Z of the head frame (perspective removed).
  4. Units: mm if an absolute scale is known (iris gate passed: scale = iris-derived), else divided by the IPD
     proxy (distance between the palpebral-fissure midpoints 33/133 and 362/263; gaze-independent). Origin at the
     midpoint of the two fissure centres; axes X = subject's left (image right), Y = down, Z = into the head.
  5. Monte Carlo: one reconstruction per (TTA landmark sample k, focal draw f_k, pose refit R_k, t_k) taken from
     ``pose.meta['mc_fits']``.
  Observed x/y positions carry the person-specific information; only the *depth* comes from the model, so errors in
  model depth leak into frontal x proportionally to sin(yaw) and, through the perspective term, to depth error / distance.
  Face-oval (silhouette) landmarks have no fixed 3D point (occluding contour); their normalised positions are listed in
  ``meta['silhouette_ids']`` and should be treated as approximate. Landmarks with low visibility (far side at large yaw)
  are hallucinated by the detector and are not made more reliable by normalisation (see ``visibility``).
  ``validated`` stays False until the validation team shows a reduction in error.

``normalize_roll_2d`` (method ``roll2d_v1``): in-plane only: rotate about the eye midpoint so the fissure-centre line
is horizontal, divide by the IPD proxy. z = MediaPipe z / IPD proxy. No pose or perspective correction.

``normalize_mp3d`` (method ``mp3d_rotate_v1``): MediaPipe's own (x, y, z) shape rotated to frontal by a similarity
alignment to the canonical model (weak-perspective: no perspective removal), for comparison.
"""
from __future__ import annotations

from typing import Optional

import numpy as np

from ..types import CameraPose, FaceObservation, NormalizedFace
from .shape import _OVAL, RIGID_IDS, eye_centres, ipd_proxy, person_shape
from .pose import shape_points


def _frame(Xh: np.ndarray, scale: Optional[float]) -> np.ndarray:
    """Re-centre on the eye midpoint; scale to mm (scale given) or IPD units."""
    r, l = eye_centres(Xh)
    origin = (r + l) / 2.0
    out = Xh - origin
    if scale is not None:
        return out * scale
    return out / (ipd_proxy(Xh) + 1e-12)


def backproject(L: np.ndarray, f: float, cx: float, cy: float, R: np.ndarray, t: np.ndarray, Xmodel: np.ndarray,
                depth_source: str = "model") -> np.ndarray:
    """Head-frame 3D points (model units) for observed landmarks L (478,3)."""
    L = np.asarray(L, float)
    rays = np.column_stack([(L[:, 0] - cx) / f, (L[:, 1] - cy) / f, np.ones(len(L))])
    Zm = (Xmodel @ R.T + t)[:, 2]
    if depth_source == "model":
        Z = Zm
    elif depth_source == "mp_affine":
        ids = RIGID_IDS
        A = np.column_stack([np.ones(len(ids)), L[ids, 2]])
        coef, *_ = np.linalg.lstsq(A, Zm[ids], rcond=None)
        Z = coef[0] + coef[1] * L[:, 2]
    else:
        raise ValueError(depth_source)
    Xc = rays * Z[:, None]
    return (Xc - t) @ R  # R^T (Xc - t) for row vectors


def normalize_face(img, face: FaceObservation, pose: CameraPose, depth_source: str = "model") -> NormalizedFace:
    shape = pose.meta.get("shape_model", "canonical") if pose.meta else "canonical"
    Xmodel = shape_points(face, shape)
    k_scale = (pose.distance_m or {}).get("scale_factor_vs_canonical")
    scale_known = bool((pose.distance_m or {}).get("method", "").startswith("iris"))
    scale = float(k_scale) if (scale_known and k_scale) else None
    Xh = backproject(face.landmarks, pose.f_px, pose.cx, pose.cy, pose.R, pose.t, Xmodel, depth_source)
    main = _frame(Xh, scale)
    samples = []
    S = face.landmark_samples if face.landmark_samples is not None else face.landmarks[None]
    for k, (fk, Rk, tk) in enumerate((pose.meta or {}).get("mc_fits") or []):
        Xk = backproject(S[k % len(S)], fk, pose.cx, pose.cy, Rk, tk, Xmodel, depth_source)
        samples.append(_frame(Xk, scale))
    if not samples:
        samples = [main]
    meta = {"depth_source": depth_source, "shape_model": shape, "origin": "midpoint of palpebral-fissure centres",
            "axes": "X subject-left (image right), Y down, Z into head",
            "unit_definition": ("mm (iris-scaled)" if scale is not None else
                                "IPD proxy = distance between fissure centres (33/133, 362/263)"),
            "n_samples": len(samples), "low_visibility_ids": [int(i) for i in np.where(face.visibility < 0.5)[0]],
            # face-oval landmarks lie on the occluding contour: their 3D point moves with viewpoint, so model depth is
            # only approximate for them (dev renders: oval-based widths over-expanded by ~3-6 % at 0.3-2 m).
            "silhouette_ids": [int(i) for i in _OVAL]}
    return NormalizedFace(landmarks_frontal=main, samples=np.stack(samples), scale_known=scale is not None,
                          units="mm" if scale is not None else "ipd", method=f"persp_backproject_v1/{depth_source}",
                          validated=False, meta=meta)


def roll_2d(L: np.ndarray) -> np.ndarray:
    L = np.asarray(L, float)
    r, l = eye_centres(L)
    c = (r[:2] + l[:2]) / 2.0
    d = l[:2] - r[:2]
    ang = np.arctan2(d[1], d[0])
    ca, sa = np.cos(-ang), np.sin(-ang)
    xy = (L[:, :2] - c) @ np.array([[ca, sa], [-sa, ca]])
    ipd = float(np.hypot(*d)) + 1e-12
    return np.column_stack([xy / ipd, (L[:, 2] - (r[2] + l[2]) / 2.0) / ipd])


def normalize_roll_2d(face: FaceObservation) -> NormalizedFace:
    S = face.landmark_samples if face.landmark_samples is not None else face.landmarks[None]
    return NormalizedFace(landmarks_frontal=roll_2d(face.landmarks), samples=np.stack([roll_2d(s) for s in S]),
                          scale_known=False, units="ipd", method="roll2d_v1", validated=False,
                          meta={"unit_definition": "IPD proxy (fissure centres)", "pose_corrected": False,
                                "perspective_corrected": False})


def normalize_mp3d(face: FaceObservation) -> NormalizedFace:
    S = face.landmark_samples if face.landmark_samples is not None else face.landmarks[None]
    f = lambda L: _frame(person_shape(L), None)
    return NormalizedFace(landmarks_frontal=f(face.landmarks), samples=np.stack([f(s) for s in S]),
                          scale_known=False, units="ipd", method="mp3d_rotate_v1", validated=False,
                          meta={"unit_definition": "IPD proxy (fissure centres)", "perspective_corrected": False})
