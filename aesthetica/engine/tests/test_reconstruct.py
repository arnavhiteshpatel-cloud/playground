"""Tests for aesthetica.reconstruct: mesh topology/export validity, multi-view bundle adjustment on synthetic
projections with known ground truth, flags, and the pipeline-facing build_reconstruction()."""
from __future__ import annotations

import collections
import json

import numpy as np
import pytest

from aesthetica.geometry.pose import R_from_euler
from aesthetica.geometry.shape import canonical_shape, ipd_proxy, umeyama
from aesthetica.reconstruct import build_reconstruction, refine
from aesthetica.reconstruct.mesh import (FLAG_OBSERVED_2D, FLAG_OBSERVED_3D, HEAD_TO_VIEWER, TESSELLATION,
                                         build_mesh_record, faces_478, validate_mesh_record, write_mesh_json,
                                         write_obj)
from aesthetica.reconstruct.multiview import ViewObs


# ------------------------------------------------------------------------------------------------ topology
def test_tessellation_topology_and_orientation():
    F = faces_478()
    assert F.shape == (860, 3) and TESSELLATION.shape == (852, 3)
    assert set(np.unique(F)) == set(range(478))
    directed = collections.Counter()
    for t in F:
        for a, b in ((t[0], t[1]), (t[1], t[2]), (t[2], t[0])):
            directed[(int(a), int(b))] += 1
    assert max(directed.values()) == 1                    # consistently oriented manifold
    V = canonical_shape() @ HEAD_TO_VIEWER.T
    n = np.cross(V[F[:, 1]] - V[F[:, 0]], V[F[:, 2]] - V[F[:, 0]])
    assert np.mean(n[:, 2] > 0) > 0.97                    # CCW front faces (normals towards the viewer)


def test_tessellation_matches_mediapipe():
    vision = pytest.importorskip("mediapipe.tasks.python.vision")
    E = [(c.start, c.end) for c in vision.FaceLandmarksConnections.FACE_LANDMARKS_TESSELATION]
    tris = {tuple(sorted((E[k][0], E[k][1], E[k + 1][1]))) for k in range(0, len(E), 3)}
    assert tris == {tuple(sorted(map(int, t))) for t in TESSELLATION}


# ------------------------------------------------------------------------------------------------ export
def _record(flags=None):
    X = canonical_shape()
    flags = np.full(478, FLAG_OBSERVED_2D, np.int8) if flags is None else flags
    return build_mesh_record(X, np.full(478, 1.5), flags, method="test", scale_source="canonical", n_views=1)


def test_mesh_record_valid_and_json_obj_export(tmp_path):
    flags = np.zeros(478, np.int8)
    flags[:200] = FLAG_OBSERVED_3D
    flags[200:400] = FLAG_OBSERVED_2D
    rec = _record(flags)
    assert validate_mesh_record(rec) == []
    assert rec["medical_grade"] is False and rec["caveats"]
    assert rec["flag_counts"] == {"inferred": 78, "observed_2d": 200, "observed_3d": 200}
    assert sum(rec["observed_vertex_mask"]) == 400 and sum(rec["depth_observed_mask"]) == 200
    V = np.asarray(rec["vertices"])
    o = (V[33] + V[133] + V[362] + V[263]) / 4
    assert np.allclose(o, 0, atol=1e-3)                  # origin at the eye-fissure midpoint
    assert V[4, 2] > V[234, 2] + 20                      # nose tip towards the viewer (+z), y-up frame
    assert V[10, 1] > V[152, 1]                          # forehead above chin
    p = write_mesh_json(rec, tmp_path / "m.json")
    back = json.loads(p.read_text())
    assert back["faces"] == rec["faces"] and len(back["vertices"]) == 478
    o = write_obj(rec, tmp_path / "m.obj").read_text().splitlines()
    assert sum(1 for l in o if l.startswith("v ")) == 478 and sum(1 for l in o if l.startswith("f ")) == 860
    assert any("NOT a medical-grade" in l for l in o)
    fidx = np.array([[int(x) for x in l.split()[1:]] for l in o if l.startswith("f ")])
    assert fidx.min() == 1 and fidx.max() == 478


def test_invalid_record_detected():
    rec = _record()
    rec["vertices"][0][0] = float("nan")
    rec["vertex_flags"] = rec["vertex_flags"][:-1]
    errs = validate_mesh_record(rec)
    assert any("non-finite" in e for e in errs) and any("vertex_flags" in e for e in errs)


# ------------------------------------------------------------------------------------------------ bundle adjustment
def _truth():
    C = canonical_shape()
    # smooth, anatomically plausible deformation: nose projects 4 mm more, chin 3 mm, face 4 % narrower
    X = C.copy()
    X[:, 0] *= 0.96
    for idx, amp, rad in ((4, -4.0, 18.0), (152, -3.0, 20.0)):
        d = np.linalg.norm(C - C[idx], axis=1)
        X[:, 2] += amp * np.exp(-0.5 * (d / rad) ** 2)
    return X * (63.0 / ipd_proxy(X))


def _views(X, yaws, f=1500.0, noise=0.4, seed=0, f_init=None, f_log_sd=0.03):
    rng = np.random.default_rng(seed)
    out = []
    for k, y in enumerate(yaws):
        R = R_from_euler(y, 2.0 * (k % 2), 0.0)
        t = np.array([0.0, 0.0, 650.0])
        Xc = X @ R.T + t
        uv = np.c_[f * Xc[:, 0] / Xc[:, 2] + 500, f * Xc[:, 1] / Xc[:, 2] + 500] + rng.normal(0, noise, (478, 2))
        # visibility: facing test with the canonical normals approximated by the direction from the head centre
        from aesthetica.detect import estimate_visibility
        vis = estimate_visibility(np.c_[uv, Xc[:, 2] * 1500.0 / 650.0])
        Rn = R_from_euler(y + rng.normal(0, 2), rng.normal(0, 2), rng.normal(0, 1))
        out.append(ViewObs(input_id=f"v{k}", uv=uv, sd=np.full((478, 2), noise), vis=vis, f_px=f_init or f,
                           f_log_sd=f_log_sd, cx=500.0, cy=500.0, R=Rn, t=t + rng.normal(0, 5, 3), group="cam",
                           width=1000, height=1000, meta={"yaw": y}))
    return out


def _err(Xe, Xt):
    s, R, t = umeyama(Xe[:468], Xt[:468])
    E = (s * (R @ Xe.T)).T + t - Xt
    return float(np.median(np.linalg.norm(E[:468], axis=1))), float(np.median(np.abs(E[:468, 2])))


def test_multiview_ba_recovers_known_shape_better_than_single_view():
    Xt = _truth()
    single = refine(_views(Xt, [0.0]))
    multi = refine(_views(Xt, [-30.0, 0.0, 30.0]))
    e1, z1 = _err(single["X"], Xt)
    e3, z3 = _err(multi["X"], Xt)
    assert e3 < 0.8 and z3 < 0.6
    assert z3 < 0.6 * z1                                   # depth is what multiple views add
    assert abs(ipd_proxy(multi["X"]) - 63.0) < 0.05         # scale gauge
    assert set(np.unique(single["flags"])) <= {0, 1}        # one view: never "observed_3d"
    assert (multi["flags"] == FLAG_OBSERVED_3D).mean() > 0.8
    for v in multi["views"]:
        assert v["reproj_rmse_px"] < 1.5
    assert multi["vertex_sd_mm"].shape == (478,) and np.all(np.isfinite(multi["vertex_sd_mm"]))
    # posterior depth SD shrinks with more views
    assert np.median(multi["depth_sd_mm"][:468]) < np.median(single["depth_sd_mm"][:468])


def test_multiview_ba_refines_unknown_focal():
    Xt = _truth()
    vs = _views(Xt, [-35.0, -15.0, 0.0, 15.0, 35.0], f=1500.0, f_init=1100.0, f_log_sd=0.4, noise=0.3)
    res = refine(vs)
    f = res["focal"][0]["f_px"]
    assert abs(np.log(f / 1500.0)) < abs(np.log(1100.0 / 1500.0))   # moved towards the truth
    assert _err(res["X"], Xt)[0] < 1.0


def test_ba_is_deterministic():
    Xt = _truth()
    a = refine(_views(Xt, [-20.0, 10.0], seed=3))
    b = refine(_views(Xt, [-20.0, 10.0], seed=3))
    assert np.array_equal(a["X"], b["X"])


# ------------------------------------------------------------------------------------------------ pipeline-facing
class _Face:
    def __init__(self, uv, vis, sd):
        self.landmarks = np.c_[uv, np.zeros(478)]
        self.landmark_sd = sd
        self.visibility = vis
        self.meta = {"iod_px": float(np.linalg.norm(uv[33] - uv[263]))}


class _Pose:
    def __init__(self, v: ViewObs, yaw):
        self.R, self.t, self.f_px, self.cx, self.cy = v.R, v.t, v.f_px, v.cx, v.cy
        self.f_px_sd = 0.03 * v.f_px
        self.yaw, self.pitch, self.roll = yaw, 0.0, 0.0
        self.distance_m = {"method": "fit", "scale_factor_vs_canonical": 1.0}
        self.meta = {"focal": {"posterior": {"log_sd": 0.03}}}
        self.f35, self.f35_source = 50.0, "exif"


class _Img:
    width = height = 1000


def test_build_reconstruction_writes_mesh(tmp_path):
    Xt = _truth()
    vs = _views(Xt, [-30.0, 0.0, 30.0])
    recs = [{"input_id": v.input_id, "img": _Img(), "face": _Face(v.uv, v.vis, v.sd), "pose": _Pose(v, y), "kind": "image"}
            for v, y in zip(vs, (-30.0, 0.0, 30.0))]
    summ, pseudo = build_reconstruction(recs, tmp_path)
    assert summ["available"] and summ["multi_view"] and summ["n_views"] == 3
    assert summ["medical_grade"] is False and len(summ["observed_vertex_mask"]) == 478
    mesh = json.loads((tmp_path / summ["mesh_path"]).read_text())
    assert validate_mesh_record(mesh) == []
    assert (tmp_path / summ["obj_path"]).exists()
    # profile measurements offered to fusion (yaw span 60 deg >= 30): close to the truth of the synthetic shape
    from aesthetica.measure import compute_from_landmarks
    from aesthetica.reconstruct import MV3D_MEASUREMENTS
    assert pseudo is not None and pseudo["kind"] == "reconstruction"
    got = {m.id: m for m in pseudo["measurements"] if m.value is not None}
    assert set(got) == set(MV3D_MEASUREMENTS) and set(summ["measurements_offered"]) == set(got)
    for mid, m in got.items():
        truth = float(compute_from_landmarks(mid, Xt, frame="frontal"))
        assert m.status == "estimated" and m.sd >= MV3D_MEASUREMENTS[mid]
        assert abs(m.value - truth) < 3 * m.sd, (mid, m.value, truth, m.sd)
    # one input only -> single-view prior mesh, explicitly labelled
    summ1, _ = build_reconstruction(recs[1:2], None)
    assert summ1["available"] and not summ1["multi_view"] and summ1["mesh_path"] is None
    assert summ1["vertex_flag_counts"]["observed_3d"] == 0
    assert any("prior" in c for c in summ1["caveats"])
    # no pose -> unavailable, not an exception
    summ0, _ = build_reconstruction([{"input_id": "x", "face": None, "pose": None}], None)
    assert summ0["available"] is False
