"""Anatomical landmark resolution and aligned face frames.

A :class:`FaceFrame` holds landmark samples (K,478,3) expressed in an aligned face frame:

* x: subject's right -> left transverse axis, estimated per sample as the mean direction of well-localised
  bilateral landmark pairs (so roll is removed without forcing any single feature, e.g. the eyes, to be level);
* y: downward (2D: perpendicular to x in the image plane; 3D: nasion->menton orthogonalised against x);
* z: depth (MediaPipe convention: smaller = closer to the camera). In 2D frames z is carried along but only
  rotated about the depth axis (it is a learned estimate, see registry/landmark_map.yaml).

Anatomical landmark ids (Farkas abbreviations, registry/landmark_map.yaml) are resolved lazily per frame.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Optional

import numpy as np
import yaml

from .. import paths
from . import topology as topo

CONSTRUCTION_TYPES = ("index", "midpoint", "mean", "extreme", "widest_pair", "contour_at", "not_available")
FIDELITY = ("good", "approximate", "poor", "not_available")
_DIR = {"-x": (0, -1.0), "+x": (0, 1.0), "-y": (1, -1.0), "+y": (1, 1.0), "-z": (2, -1.0), "+z": (2, 1.0)}


class LandmarkUnavailable(Exception):
    """Raised when an anatomical landmark has no MediaPipe construction (or needs external input)."""

    def __init__(self, lid: str, reason: str):
        super().__init__(f"landmark '{lid}' not available: {reason}")
        self.lid = lid
        self.reason = reason


def landmark_map_path() -> Path:
    return paths.registry_dir() / "landmark_map.yaml"


@lru_cache(maxsize=4)
def _load_map_cached(path_str: str, mtime: float) -> dict:
    with open(path_str, "r", encoding="utf-8") as f:
        data = yaml.load(f, Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader))
    lms = data.get("landmarks") or {}
    validate_landmark_map(lms)
    return lms


def load_landmark_map(path: Optional[Path] = None) -> dict:
    p = Path(path) if path else landmark_map_path()
    return _load_map_cached(str(p), p.stat().st_mtime)


def validate_landmark_map(lms: dict) -> None:
    errs = []
    for lid, spec in lms.items():
        c = spec.get("mediapipe_construction")
        if not isinstance(c, dict) or c.get("type") not in CONSTRUCTION_TYPES:
            errs.append(f"{lid}: bad construction {c!r}")
            continue
        t = c["type"]
        if spec.get("fidelity") not in FIDELITY:
            errs.append(f"{lid}: bad fidelity {spec.get('fidelity')!r}")
        idx = []
        if t == "index":
            idx = [c.get("index")]
        elif t in ("midpoint", "mean", "extreme", "widest_pair"):
            idx = list(c.get("indices") or [])
            if t == "widest_pair" and c.get("side") not in ("r", "l"):
                errs.append(f"{lid}: widest_pair needs side r|l")
            if t == "midpoint" and len(idx) != 2:
                errs.append(f"{lid}: midpoint needs 2 indices")
            if t == "extreme" and c.get("direction") not in _DIR:
                errs.append(f"{lid}: bad direction {c.get('direction')!r}")
        elif t == "contour_at":
            idx = list(c.get("contour") or [])
            if c.get("at") not in lms:
                errs.append(f"{lid}: contour_at references unknown landmark {c.get('at')!r}")
        for i in idx:
            if not isinstance(i, int) or not (0 <= i < topo.N_LANDMARKS):
                errs.append(f"{lid}: index {i!r} out of range")
        if t == "not_available" and not c.get("reason"):
            errs.append(f"{lid}: not_available needs a reason")
    if errs:
        raise ValueError("landmark_map.yaml invalid:\n  " + "\n  ".join(errs))


# ----------------------------------------------------------------------------------------------- frames
def _as_samples(landmarks: np.ndarray) -> np.ndarray:
    a = np.asarray(landmarks, dtype=np.float64)
    if a.ndim == 2:
        a = a[None]
    if a.ndim != 3 or a.shape[1] < 468 or a.shape[2] not in (2, 3):
        raise ValueError(f"landmarks must be (478,3) or (K,478,3); got {a.shape}")
    if a.shape[2] == 2:
        a = np.concatenate([a, np.zeros(a.shape[:2] + (1,))], axis=2)
    if a.shape[1] < topo.N_LANDMARKS:  # 468-point mesh without iris
        pad = np.full((a.shape[0], topo.N_LANDMARKS - a.shape[1], 3), np.nan)
        a = np.concatenate([a, pad], axis=1)
    return a


def transverse_axis(samples: np.ndarray, dims: int = 2) -> np.ndarray:
    """(K,dims) unit vectors from subject's right to left, mean over alignment pairs."""
    r, l = topo.mirror_pairs(topo.ALIGN_PAIRS_RIGHT)
    v = samples[:, l, :dims] - samples[:, r, :dims]
    v = np.nanmean(v, axis=1)
    return v / np.linalg.norm(v, axis=1, keepdims=True)


def align_2d(samples: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Rotate each sample about the depth axis so the transverse axis is +x. Returns (aligned, roll_deg).

    Origin = mean midpoint of the alignment pairs (facial midline centroid)."""
    u = transverse_axis(samples, 2)                              # (K,2)
    roll = np.degrees(np.arctan2(u[:, 1], u[:, 0]))
    r, l = topo.mirror_pairs(topo.ALIGN_PAIRS_RIGHT)
    o = np.nanmean(0.5 * (samples[:, r, :2] + samples[:, l, :2]), axis=1)  # (K,2)
    c, s = u[:, 0], u[:, 1]
    xy = samples[:, :, :2] - o[:, None, :]
    x = xy[..., 0] * c[:, None] + xy[..., 1] * s[:, None]
    y = -xy[..., 0] * s[:, None] + xy[..., 1] * c[:, None]
    z = samples[:, :, 2] - np.nanmean(samples[:, :topo.N_LANDMARKS, 2], axis=1, keepdims=True)
    return np.stack([x, y, z], axis=-1), roll


def align_3d(samples: np.ndarray) -> np.ndarray:
    """Full 3D head frame per sample: x transverse, y = nasion->menton orthogonalised, z = x cross y."""
    u = transverse_axis(samples, 3)
    d = samples[:, 152, :] - samples[:, 168, :]
    d = d - np.sum(d * u, axis=1, keepdims=True) * u
    v = d / np.linalg.norm(d, axis=1, keepdims=True)
    w = np.cross(u, v)
    r, l = topo.mirror_pairs(topo.ALIGN_PAIRS_RIGHT)
    o = np.nanmean(0.5 * (samples[:, r, :] + samples[:, l, :]), axis=1)
    p = samples - o[:, None, :]
    return np.stack([np.einsum("knd,kd->kn", p, u), np.einsum("knd,kd->kn", p, v),
                     np.einsum("knd,kd->kn", p, w)], axis=-1)


class FaceFrame:
    """Aligned landmark samples + metadata for measurement functions.

    kind: "image" (raw 2D, roll-aligned; z = MediaPipe relative depth), "frontal" (normalised/frontalised landmarks,
          roll-aligned in their x-y plane only, so the frontalisation's own pitch/yaw definition is kept),
          "image3d" / "frontal3d" (raw or normalised landmarks rotated into the 3D head frame: x transverse,
          y = nasion->menton orthogonalised; used for sagittal/profile quantities and 3D symmetry).
    mm_per_unit: (K,) array or None - multiply a distance in frame units to get millimetres (estimated).
    """

    def __init__(self, landmarks, kind: str = "image", mm_per_unit=None, mm_rel_sd: float = 0.0,
                 lmap: Optional[dict] = None, external: Optional[dict] = None, scale_note: str = "",
                 extra_points: Optional[dict] = None):
        raw = _as_samples(landmarks)
        # extra_points: {landmark_id: (x, y[, z])} in the SAME coordinates as `landmarks` (e.g. an upstream
        # hairline estimate in image px). They are appended as extra columns so they receive the same alignment.
        self._extra_idx: dict = {}
        if extra_points:
            cols = []
            for j, (lid, xyz) in enumerate(extra_points.items()):
                v = np.zeros(3)
                xyz = np.asarray(xyz, dtype=np.float64).reshape(-1)
                v[:min(3, xyz.size)] = xyz[:3]
                cols.append(np.broadcast_to(v, (raw.shape[0], 3)))
                self._extra_idx[lid] = raw.shape[1] + j
            raw = np.concatenate([raw, np.stack(cols, axis=1)], axis=1)
        self.kind = kind
        self._raw = raw
        if kind in ("frontal3d", "image3d"):
            self.L = align_3d(raw)
            self.roll_deg = None
        else:
            self.L, self.roll_deg = align_2d(raw)
        self.K = self.L.shape[0]
        if mm_per_unit is not None:
            mm = np.asarray(mm_per_unit, dtype=np.float64).reshape(-1)
            mm_per_unit = np.broadcast_to(mm, (self.K,)) if mm.size in (1, self.K) else None
        self.mm_per_unit = mm_per_unit
        self.mm_rel_sd = float(mm_rel_sd)
        self.scale_note = scale_note
        self.lmap = lmap if lmap is not None else load_landmark_map()
        self.external = external or {}
        self._cache: dict = {}
        self.accessed: list = []          # anatomical landmark ids used by a computation (for drawing geometry)

    def raw_point(self, lid: str) -> np.ndarray:
        """(K,3) position of an anatomical landmark in the ORIGINAL input coordinates (e.g. image px), with any
        data-dependent choice (extreme / contour interpolation) made in the aligned frame. For overlays."""
        return self.to_raw(self(lid))

    def to_raw(self, a: np.ndarray) -> np.ndarray:
        """Map aligned-frame points (K,3) back to the original input coordinates. The alignment is rigid, so the
        least-squares affine map fitted on the 468 mesh landmarks of each sample is exact up to rounding."""
        a = np.asarray(a, dtype=np.float64).reshape(self.K, -1, 3) if np.ndim(a) == 3 else np.asarray(a, dtype=np.float64).reshape(self.K, 1, 3)
        out = np.empty_like(a)
        if not hasattr(self, "_affine"):
            self._affine = []
            for k in range(self.K):
                X = np.concatenate([self.L[k, :468, :], np.ones((468, 1))], axis=1)
                Y = self._raw[k, :468, :]
                ok = np.isfinite(X).all(1) & np.isfinite(Y).all(1)
                A, *_ = np.linalg.lstsq(X[ok], Y[ok], rcond=None)
                self._affine.append(A)
        for k in range(self.K):
            out[k] = np.concatenate([a[k], np.ones((a.shape[1], 1))], axis=1) @ self._affine[k]
        return out[:, 0, :] if out.shape[1] == 1 else out

    # -- index / named access ------------------------------------------------------------------------
    def idx(self, i) -> np.ndarray:
        return self.L[:, i, :]

    def __call__(self, lid: str) -> np.ndarray:
        """(K,3) coordinates of anatomical landmark `lid` in this frame."""
        if lid not in self.accessed:
            self.accessed.append(lid)
        if lid in self._cache:
            return self._cache[lid]
        if lid in self._extra_idx:
            val = self.L[:, self._extra_idx[lid], :]
            self._cache[lid] = val
            return val
        if lid in self.external:
            val = np.broadcast_to(np.asarray(self.external[lid], dtype=np.float64), (self.K, 3))
            self._cache[lid] = val
            return val
        spec = self.lmap.get(lid)
        if spec is None:
            raise KeyError(f"unknown anatomical landmark '{lid}' (not in landmark_map.yaml)")
        val = self._construct(lid, spec["mediapipe_construction"])
        self._cache[lid] = val
        return val

    def _construct(self, lid: str, c: dict) -> np.ndarray:
        t = c["type"]
        L = self.L
        if t == "index":
            return L[:, c["index"], :]
        if t == "midpoint":
            a, b = c["indices"]
            return 0.5 * (L[:, a, :] + L[:, b, :])
        if t == "mean":
            return np.nanmean(L[:, c["indices"], :], axis=1)
        if t == "extreme":
            ax, sgn = _DIR[c["direction"]]
            pts = L[:, c["indices"], :]                     # (K,m,3)
            j = np.nanargmax(sgn * pts[:, :, ax], axis=1)
            return pts[np.arange(self.K), j, :]
        if t == "widest_pair":
            r = np.asarray(c["indices"], dtype=np.int64)          # subject-right candidates
            l = topo.SYMMETRY_PERM[r]
            w = L[:, l, 0] - L[:, r, 0]                           # bilateral width at each candidate level
            j = np.nanargmax(w, axis=1)
            src = r if c["side"] == "r" else l
            return L[np.arange(self.K), src[j], :]
        if t == "contour_at":
            ax = {"x": 0, "y": 1}[c.get("axis", "x")]
            at = self(c["at"])[:, ax]                       # (K,)
            poly = L[:, c["contour"], :]                    # (K,m,3)
            out = np.empty((self.K, 3))
            for k in range(self.K):
                q = poly[k]
                order = np.argsort(q[:, ax])
                xs = q[order, ax]
                for d in range(3):
                    out[k, d] = np.interp(at[k], xs, q[order, d]) if d != ax else at[k]
            return out
        if t == "not_available":
            raise LandmarkUnavailable(lid, c.get("reason", ""))
        raise ValueError(f"unknown construction type {t}")

    def available(self, lid: str) -> tuple[bool, str]:
        if lid in self.external or lid in self._extra_idx:
            return True, ""
        spec = self.lmap.get(lid)
        if spec is None:
            return False, f"unknown landmark {lid}"
        c = spec["mediapipe_construction"]
        if c["type"] == "not_available":
            return False, c.get("reason", "not available")
        return True, ""

    def indices_for(self, lid: str) -> list[int]:
        """MediaPipe indices a landmark construction depends on (for visibility gating)."""
        spec = self.lmap.get(lid)
        if spec is None:
            return []
        c = spec["mediapipe_construction"]
        if c["type"] == "index":
            return [c["index"]]
        if c["type"] in ("midpoint", "mean", "extreme"):
            return list(c["indices"])
        if c["type"] == "widest_pair":
            r = list(c["indices"])
            return r + [int(i) for i in topo.SYMMETRY_PERM[r]]
        if c["type"] == "contour_at":
            return list(c["contour"]) + self.indices_for(c["at"])
        return []
