"""Face-mesh export (MediaPipe 478-point topology) for the SwiftUI SceneKit viewer: JSON + OBJ.

Topology
--------
* 852 triangles over vertices 0..467 = MediaPipe ``FACE_LANDMARKS_TESSELATION`` (see ``_tessellation.py``);
* + 8 iris-disc triangles (fan from each iris centre 468 / 473 over its 4 contour points), so all 478 vertices are
  referenced: 860 faces in total. Holes stay open at the eyes and mouth (as in MediaPipe).

Export frame ("viewer frame", right-handed, y-up - the SceneKit / OpenGL convention)
--------------------------------------------------------------------------------------
x = subject's LEFT (viewer's right when looking at the face), y = UP, z = OUT of the face towards the viewer.
Origin = midpoint of the two palpebral-fissure centres (33/133, 362/263). Units = millimetres. The engine head frame
(X subject-left, Y down, Z into the head) maps to it by diag(1, -1, -1). Triangles are counter-clockwise when seen
from the front (outward normals point to +z on the front of the face) - SceneKit's default front face.

Per-vertex flags (``vertex_flags``; codes in ``FLAG_LEGEND``)
------------------------------------------------------------
* 2 ``observed_3d``  - seen (visibility >= 0.5) in >= 2 views whose viewing rays differ by >= ``MIN_BASELINE_DEG``:
  position triangulated from image evidence (still a landmark-model estimate, not a scan).
* 1 ``observed_2d``  - seen in >= 1 view; the position across the image plane is observed but the depth comes from
  the statistical shape prior (single view, or too little baseline).
* 0 ``inferred``     - not visible in any view (self-occluded / out of frame): position statistically inferred by
  the landmark model and the shape prior only.
``contour_vertex`` marks face-oval (silhouette) landmarks whose surface point is view-dependent.
``observed_vertex_mask`` = flag >= 1 (image evidence in at least one view); ``depth_observed_mask`` = flag == 2.

Never a medical-grade scan: a 478-point landmark model fitted to photographs; see ``CAVEATS``.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Optional

import numpy as np

from ._tessellation import TRIANGLES as _TRI

N_VERTS = 478
TESSELLATION = np.asarray(_TRI, dtype=np.int64)                    # (852, 3)
IRIS_TRIANGLES = np.array([[468, 469, 470], [468, 470, 471], [468, 471, 472], [468, 472, 469],
                           [473, 474, 475], [473, 475, 476], [473, 476, 477], [473, 477, 474]], dtype=np.int64)
HEAD_TO_VIEWER = np.diag([1.0, -1.0, -1.0])
FLAG_INFERRED, FLAG_OBSERVED_2D, FLAG_OBSERVED_3D = 0, 1, 2
FLAG_LEGEND = {FLAG_INFERRED: "inferred (not visible in any view: statistical shape prior / landmark model only)",
               FLAG_OBSERVED_2D: "observed_2d (seen in at least one view; depth from the statistical prior)",
               FLAG_OBSERVED_3D: "observed_3d (seen in >= 2 views with enough angular baseline: triangulated)"}
FLAG_COLORS = {FLAG_INFERRED: (0.62, 0.62, 0.66), FLAG_OBSERVED_2D: (0.93, 0.76, 0.30), FLAG_OBSERVED_3D: (0.30, 0.72, 0.45)}
MIN_BASELINE_DEG = 10.0
FACE_OVAL = (10, 338, 297, 332, 284, 251, 389, 356, 454, 323, 361, 288, 397, 365, 379, 378, 400, 377, 152, 148,
             176, 149, 150, 136, 172, 58, 132, 93, 234, 127, 162, 21, 54, 103, 67, 109)
CAVEATS = [
    "Not a medical-grade or metrically certified 3D scan: a 478-point face-landmark model fitted to photographs/video "
    "frames; fine surface detail (skin, wrinkles, exact nose/chin profile between landmarks) is not captured.",
    "Grey vertices are statistically inferred (never seen in any input); yellow vertices were seen, but their depth "
    "comes from an average-face prior; only green vertices are triangulated from several views.",
    "Absolute size depends on a scale assumption (iris diameter or an average eye spacing) unless stated otherwise.",
    "Face-outline (silhouette) points are view-dependent contour points and are approximate in 3D.",
]


def faces_478() -> np.ndarray:
    """(860, 3) triangles: MediaPipe tessellation + iris discs, CCW from the front in the viewer frame."""
    return np.vstack([TESSELLATION, _oriented_iris()])


def _oriented_iris() -> np.ndarray:
    """Iris fans oriented like the surrounding mesh (checked on the canonical face)."""
    from ..geometry.shape import canonical_shape
    V = canonical_shape() @ HEAD_TO_VIEWER.T
    out = IRIS_TRIANGLES.copy()
    n = np.cross(V[out[:, 1]] - V[out[:, 0]], V[out[:, 2]] - V[out[:, 0]])
    flip = n[:, 2] < 0
    out[flip] = out[flip][:, [0, 2, 1]]
    return out


def edges_468() -> np.ndarray:
    """Unique undirected edges of the 852-triangle tessellation (for Laplacian priors)."""
    e = np.vstack([TESSELLATION[:, [0, 1]], TESSELLATION[:, [1, 2]], TESSELLATION[:, [2, 0]]])
    e = np.sort(e, axis=1)
    return np.unique(e, axis=0)


def head_to_viewer(X_head: np.ndarray) -> np.ndarray:
    return np.asarray(X_head, float) @ HEAD_TO_VIEWER.T


def recentre(X_head: np.ndarray) -> np.ndarray:
    """Origin at the midpoint of the palpebral-fissure centres (same as geometry.normalize)."""
    X = np.asarray(X_head, float)
    o = (X[33] + X[133] + X[362] + X[263]) / 4.0
    return X - o


def vertex_flags(n_obs: np.ndarray, max_baseline_deg: np.ndarray) -> np.ndarray:
    n_obs = np.asarray(n_obs)
    b = np.nan_to_num(np.asarray(max_baseline_deg, float), nan=0.0)
    f = np.full(len(n_obs), FLAG_INFERRED, np.int8)
    f[n_obs >= 1] = FLAG_OBSERVED_2D
    f[(n_obs >= 2) & (b >= MIN_BASELINE_DEG)] = FLAG_OBSERVED_3D
    return f


def build_mesh_record(X_head_mm: np.ndarray, vertex_sd_mm: np.ndarray, flags: np.ndarray, *, method: str,
                      scale_source: str, n_views: int, views: Optional[list] = None, depth_sd_mm=None,
                      extra_caveats: Optional[list] = None, diagnostics: Optional[dict] = None) -> dict:
    """JSON-ready mesh record (viewer frame, mm). ``X_head_mm`` (478,3) in the engine head frame."""
    X = recentre(np.asarray(X_head_mm, float))
    V = head_to_viewer(X)
    sd = np.asarray(vertex_sd_mm, float).reshape(-1)
    flags = np.asarray(flags, np.int8).reshape(-1)
    if V.shape != (N_VERTS, 3) or sd.shape != (N_VERTS,) or flags.shape != (N_VERTS,):
        raise ValueError(f"mesh arrays must have 478 rows; got {V.shape}, {sd.shape}, {flags.shape}")
    F = faces_478()
    contour = np.zeros(N_VERTS, bool)
    contour[list(FACE_OVAL)] = True
    counts = {FLAG_LEGEND[k].split(" ")[0]: int((flags == k).sum()) for k in FLAG_LEGEND}
    rec = {
        "format": "aesthetica.face_mesh/1",
        "frame": {"x": "subject's left (viewer's right)", "y": "up", "z": "out of the face, towards the viewer",
                  "origin": "midpoint of the palpebral-fissure centres", "handedness": "right",
                  "winding": "counter-clockwise front faces", "units": "mm"},
        "topology": "MediaPipe Face Mesh 478 (852 tessellation triangles + 8 iris-disc triangles)",
        "method": method, "scale_source": scale_source, "n_views": int(n_views), "views": views or [],
        "vertices": np.round(V, 3).tolist(), "faces": F.tolist(),
        "vertex_flags": flags.astype(int).tolist(), "flag_legend": {str(k): v for k, v in FLAG_LEGEND.items()},
        "flag_colors_rgb": {str(k): list(v) for k, v in FLAG_COLORS.items()},
        "vertex_sd_mm": np.round(np.nan_to_num(sd, nan=-1.0), 3).tolist(),
        "vertex_depth_sd_mm": (np.round(np.nan_to_num(np.asarray(depth_sd_mm, float), nan=-1.0), 3).tolist()
                               if depth_sd_mm is not None else None),
        "contour_vertex": contour.tolist(),
        "observed_vertex_mask": (flags >= FLAG_OBSERVED_2D).tolist(),
        "depth_observed_mask": (flags == FLAG_OBSERVED_3D).tolist(),
        "flag_counts": counts,
        "medical_grade": False,
        "caveats": list(CAVEATS) + list(extra_caveats or []),
        "diagnostics": diagnostics or {},
    }
    return rec


def validate_mesh_record(rec: dict) -> list[str]:
    """Return a list of problems (empty = valid)."""
    errs = []
    V = np.asarray(rec.get("vertices"), float)
    F = np.asarray(rec.get("faces"), int)
    if V.shape != (N_VERTS, 3):
        errs.append(f"vertices shape {V.shape}")
    if not np.isfinite(V).all():
        errs.append("non-finite vertices")
    if F.ndim != 2 or F.shape[1] != 3:
        errs.append(f"faces shape {F.shape}")
    elif F.min() < 0 or F.max() >= len(V):
        errs.append("face index out of range")
    elif len(np.unique(F)) != N_VERTS:
        errs.append("not all vertices referenced")
    for k in ("vertex_flags", "vertex_sd_mm", "observed_vertex_mask", "contour_vertex"):
        if len(rec.get(k) or []) != N_VERTS:
            errs.append(f"{k} length")
    if set(np.unique(rec.get("vertex_flags", []))) - {0, 1, 2}:
        errs.append("unknown vertex flag")
    if rec.get("medical_grade") is not False:
        errs.append("medical_grade must be False")
    return errs


def _atomic_write(path: Path, text: str):
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def write_mesh_json(rec: dict, path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    _atomic_write(path, json.dumps(rec, separators=(",", ":"), allow_nan=False))
    return path


def write_obj(rec: dict, path) -> Path:
    """Wavefront OBJ (viewer frame, mm) with per-vertex colours by flag (``v x y z r g b`` extension, read by
    Blender/MeshLab; ignored elsewhere) and the caveats as comments."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    V = np.asarray(rec["vertices"], float)
    flags = np.asarray(rec["vertex_flags"], int)
    lines = ["# Aesthetica face mesh (MediaPipe 478 topology) - NOT a medical-grade scan",
             f"# method: {rec.get('method')}; scale: {rec.get('scale_source')}; views: {rec.get('n_views')}",
             "# frame: x = subject's left, y = up, z = towards viewer; units mm",
             "# vertex colours: green = observed_3d (triangulated), yellow = observed_2d (depth from prior), "
             "grey = inferred (not visible in any input)"]
    lines += [f"# caveat: {c}" for c in rec.get("caveats", [])]
    lines.append("o aesthetica_face")
    for v, f in zip(V, flags):
        c = FLAG_COLORS.get(int(f), (0.5, 0.5, 0.5))
        lines.append(f"v {v[0]:.4f} {v[1]:.4f} {v[2]:.4f} {c[0]:.3f} {c[1]:.3f} {c[2]:.3f}")
    for t in np.asarray(rec["faces"], int):
        lines.append(f"f {t[0] + 1} {t[1] + 1} {t[2] + 1}")
    _atomic_write(path, "\n".join(lines) + "\n")
    return path
