"""Synthetic identity variation: smooth, documented non-rigid deformations of the head scan (texture unchanged).

Every operator is a C1-smooth displacement field defined in the head frame (metres; x = subject's left,
y = up, z = towards camera), anchored on base-identity GT landmarks so that the meaning is anatomical:

  face_width   {s}      x-scaling (1+s) about the facial midline, Gaussian-weighted in y around the zygion level
                        (sigma_y 35 mm)                                        -> bizygomatic width x (1+s)
  jaw_width    {s}      x-scaling (1+s) about the midline, Gaussian in y around the gonion level (sigma_y 20 mm),
                        faded out above the mouth                              -> bigonial width ~ x (1+s)
  midface_length {s}    vertical stretch (1+s) of the band nasion..subnasale; everything below shifts down
  lower_face_length {s} vertical stretch (1+s) of the band subnasale..menton; everything below shifts down
  forehead_height {s}   vertical stretch (1+s) of the band glabella..glabella+60 mm; skull above shifts up
  nose_projection {s}   z-scaling (1+s) of the part of the nose in front of the alar-base plane, Gaussian in x/y
                        around the nose (sigma 14 x 22 mm)                    -> nasal tip projection x (1+s)
  chin_projection {mm}  forward translation of the chin (Gaussian 22 x 18 mm around pogonion, front surface only)

Edges of vertical bands are smoothed over +-6 mm (C1). Operators are applied sequentially. Vertex normals are
updated as n_new = normalize(n_glb + (n_area(deformed) - n_area(base))) so shading stays consistent with the
original GLB normals. GT 3D landmarks of each identity are known exactly (barycentric transport of the base GT) and
are additionally re-defined by the canonical MediaPipe procedure (gt_landmarks.py) -- both are stored.

CLI: python -m validation.harness.identities --spec validation/experiments/identities.yaml [--preview]
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import yaml

from .geometry import (IDENTITY_DIR, GT_DIR, load_base_mesh, mesh_to_head, head_to_mesh, vertex_normals)


def _anchors() -> dict:
    d = np.load(GT_DIR / "base_landmarks.npz")
    p = d["p_head_m"]
    from .landmark_sets import MIDLINE
    stable = d["stable_core"] if "stable_core" in d else np.ones(len(p), bool)
    mid = [i for i in MIDLINE if stable[i]] or MIDLINE
    return {
        "x_mid": float(np.median(p[mid, 0])),
        "y_nasion": float(p[168, 1]), "y_subnasale": float(p[2, 1]), "y_menton": float(p[152, 1]),
        "y_glabella": float(p[9, 1]), "y_zygion": float((p[234, 1] + p[454, 1]) / 2),
        "y_gonion": float((p[172, 1] + p[397, 1]) / 2), "y_stomion": float((p[13, 1] + p[14, 1]) / 2),
        "pronasale": p[1].tolist(), "alar_base_z": float((p[129, 2] + p[358, 2] + p[64, 2] + p[294, 2]) / 4),
        "pogonion": p[175].tolist(),
    }


def smoothstep(e0, e1, x):
    t = np.clip((x - e0) / (e1 - e0), 0, 1)
    return t * t * (3 - 2 * t)


def _band_integral(y, y_lo, y_hi, edge=0.006):
    """Integral from y_lo-ish of a smoothed band indicator: returns G(y) = int_{-inf}^{y} g(t) dt, g = soft 1 on
    [y_lo, y_hi] with smoothstep edges of half-width `edge`."""
    grid = np.linspace(min(y.min(), y_lo) - 0.05, max(y.max(), y_hi) + 0.05, 20001)
    g = smoothstep(y_lo - edge, y_lo + edge, grid) * (1 - smoothstep(y_hi - edge, y_hi + edge, grid))
    G = np.concatenate([[0], np.cumsum((g[1:] + g[:-1]) / 2 * np.diff(grid))])
    return np.interp(y, grid, G), G[-1]


def op_x_scale(P, A, s, y_c, sigma_y, upper_fade=None):
    w = np.exp(-0.5 * ((P[:, 1] - y_c) / sigma_y) ** 2)
    if upper_fade is not None:           # fade out above y=upper_fade (smooth over 10 mm)
        w *= 1 - smoothstep(upper_fade - 0.005, upper_fade + 0.005, P[:, 1])
    d = np.zeros_like(P)
    d[:, 0] = s * (P[:, 0] - A["x_mid"]) * w
    return d


def op_vertical_band(P, s, y_lo, y_hi, anchor="top"):
    """Stretch the band [y_lo,y_hi] by (1+s). anchor='top': points above y_hi fixed, below shift down.
    anchor='bottom': points below y_lo fixed, above shift up."""
    G, Gtot = _band_integral(P[:, 1], y_lo, y_hi)
    d = np.zeros_like(P)
    if anchor == "top":
        d[:, 1] = -s * (Gtot - G)
    else:
        d[:, 1] = s * G
    return d


def deform_head(P: np.ndarray, ops: list[dict], A: dict | None = None) -> np.ndarray:
    A = A or _anchors()
    Q = P.copy()
    for op in ops:
        kind = op["op"]
        if kind == "face_width":
            Q = Q + op_x_scale(Q, A, op["s"], A["y_zygion"], 0.035)
        elif kind == "jaw_width":
            Q = Q + op_x_scale(Q, A, op["s"], A["y_gonion"], 0.020, upper_fade=A["y_stomion"])
        elif kind == "midface_length":
            Q = Q + op_vertical_band(Q, op["s"], A["y_subnasale"], A["y_nasion"], anchor="top")
        elif kind == "lower_face_length":
            Q = Q + op_vertical_band(Q, op["s"], A["y_menton"], A["y_subnasale"], anchor="top")
        elif kind == "forehead_height":
            Q = Q + op_vertical_band(Q, op["s"], A["y_glabella"], A["y_glabella"] + 0.060, anchor="bottom")
        elif kind == "nose_projection":
            px, py, _ = A["pronasale"]; zb = A["alar_base_z"]
            w = np.exp(-0.5 * (((Q[:, 0] - px) / 0.014) ** 2 + ((Q[:, 1] - py) / 0.022) ** 2))
            dz = op["s"] * (Q[:, 2] - zb) * smoothstep(zb, zb + 0.004, Q[:, 2]) * w
            Q = Q + np.c_[np.zeros(len(Q)), np.zeros(len(Q)), dz]
        elif kind == "chin_projection":
            cx, cy, cz = A["pogonion"]
            w = np.exp(-0.5 * (((Q[:, 0] - cx) / 0.022) ** 2 + ((Q[:, 1] - cy) / 0.018) ** 2))
            w *= smoothstep(cz - 0.035, cz - 0.015, Q[:, 2])
            Q = Q + np.c_[np.zeros(len(Q)), np.zeros(len(Q)), op["mm"] / 1000.0 * w]
        else:
            raise ValueError(f"unknown deformation op {kind}")
    return Q


def build_identity(name: str, ops: list[dict]) -> dict:
    v, f, _ = load_base_mesh()
    import trimesh
    sc = trimesh.load(str(Path(__file__).parent / "assets" / "LeePerrySmith.glb"), process=False)
    g = list(sc.geometry.values())[0]
    n_glb = np.asarray(g.vertex_normals if g.vertex_normals is not None else vertex_normals(v, f), float)
    P = mesh_to_head(v)
    Q = deform_head(P, ops)
    v2 = head_to_mesh(Q)
    n_base = vertex_normals(v, f); n_def = vertex_normals(v2, f)
    n2 = n_glb + (n_def - n_base)
    n2 /= np.linalg.norm(n2, axis=1, keepdims=True)
    IDENTITY_DIR.mkdir(parents=True, exist_ok=True)
    buf = np.concatenate([v2.astype(np.float32).ravel(), n2.astype(np.float32).ravel()])
    buf.tofile(IDENTITY_DIR / f"{name}.bin")
    disp = np.linalg.norm(Q - P, axis=1) * 1000
    # edge-length distortion as a plausibility check
    e = np.r_[f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]]
    l0 = np.linalg.norm(P[e[:, 0]] - P[e[:, 1]], axis=1); l1 = np.linalg.norm(Q[e[:, 0]] - Q[e[:, 1]], axis=1)
    strain = l1 / np.maximum(l0, 1e-9) - 1
    return {"name": name, "ops": ops, "max_disp_mm": float(disp.max()), "p95_disp_mm": float(np.percentile(disp, 95)),
            "edge_strain_p1_p99": [float(np.percentile(strain, 1)), float(np.percentile(strain, 99))],
            "edge_strain_max_abs": float(np.abs(strain).max())}


def load_spec(path) -> dict:
    return yaml.safe_load(Path(path).read_text())


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--spec", default=str(Path(__file__).resolve().parents[1] / "experiments" / "identities.yaml"))
    ap.add_argument("--preview", action="store_true")
    a = ap.parse_args(argv)
    spec = load_spec(a.spec)
    info = []
    for name, d in spec["identities"].items():
        if name == "base":
            continue
        r = build_identity(name, d["ops"])
        r["split"] = d.get("split")
        info.append(r)
        print(json.dumps(r))
    (GT_DIR / "identities_build.json").write_text(json.dumps(info, indent=1))
    if a.preview:
        preview(spec)


def preview(spec):
    """Frontal + 3/4 + profile renders of every identity -> results/identities_preview.png"""
    import cv2
    from .render import Renderer
    from .geometry import VALIDATION_ROOT
    outdir = VALIDATION_ROOT / "renders" / "identity_preview"
    rows = []
    with Renderer() as r:
        for name in spec["identities"]:
            tiles = []
            for yaw in (0, 35, 80):
                view = {"W": 480, "H": 560, "f35": 85, "dist": 1.2, "yaw": yaw, "identity": name,
                        "light": {"az": 20, "el": 25}}
                r.render(view, outdir / f"{name}_y{yaw}.png", write_sidecar=False, write_mask=False)
                im = cv2.imread(str(outdir / f"{name}_y{yaw}.png"))
                im = im[60:500, 60:420]
                cv2.putText(im, f"{name} yaw{yaw}", (5, 18), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1)
                tiles.append(im)
            rows.append(np.hstack(tiles))
    grid = []
    for i in range(0, len(rows), 3):
        grid.append(np.hstack(rows[i:i + 3] + [np.zeros_like(rows[0])] * (3 - len(rows[i:i + 3]))))
    img = np.vstack(grid)
    cv2.imwrite(str(VALIDATION_ROOT / "results" / "identities_preview.jpg"), img, [cv2.IMWRITE_JPEG_QUALITY, 85])


if __name__ == "__main__":
    main()
