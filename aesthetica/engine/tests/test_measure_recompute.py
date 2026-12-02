"""measure.recompute (manual landmark overrides; JSON-RPC ``recompute``) - Team 3."""
from __future__ import annotations

import hashlib
import inspect
import io as pyio
import json
import shutil

import numpy as np
import pytest

from aesthetica.jsonutil import dumps
from aesthetica.measure import OverrideError, compute_all, measurement_dependencies, measurement_specs, recompute, result_to_dict
from aesthetica.measure.recompute import MANUAL_SD_FRAC_IOD
from aesthetica.types import FaceObservation

from test_measure_compute import IMG, NEUTRAL
from test_measure_formulas import canonical_face

W, H = 1000, 1200
CORE_INFL = {"applied_to_samples": True, "applied_to_sd": True, "source": "test: core-inflated samples"}


def _face(L, K=6, seed=0):
    rng = np.random.default_rng(seed)
    S = np.stack([L + np.concatenate([rng.normal(0, 0.8, (478, 2)), np.zeros((478, 1))], axis=1) for _ in range(K)])
    sd = S[:, :, :2].std(axis=0, ddof=1)
    return FaceObservation(input_id="img0", face_index=0, n_faces_in_image=1, bbox=(300, 300, 700, 900), landmarks=L,
                           landmark_sd=sd, landmark_samples=S, visibility=np.ones(478), blendshapes=dict(NEUTRAL),
                           mp_transform=None, meta={"landmark_sd_inflation": CORE_INFL})


def _write_analysis(d, L=None):
    """A minimal saved analysis in the pipeline's on-disk format (result.json + inputs/<id>_geometry.npz), built with
    compute_all on a synthetic face: no detection model needed."""
    L = canonical_face() if L is None else L
    face = _face(L)
    pose = {"yaw": 0.0, "pitch": 0.0, "roll": 0.0, "view_class": "frontal", "f35_source": "prior", "distance_m": {},
            "meta": {}}
    ms = compute_all(IMG, face, pose, None, {"issues": [], "metrics": {}, "region_reliability": {}})
    entry = {"input_id": "img0", "kind": "image", "source_name": "face.jpg", "width": W, "height": H, "face_detected": True,
             "n_faces": 1, "bbox": list(face.bbox), "landmarks": L.tolist(), "landmark_sd": face.landmark_sd.tolist(),
             "visibility": face.visibility.tolist(),
             "pose": {"yaw": 0.0, "pitch": 0.0, "roll": 0.0, "view_class": "frontal", "frontal_measurements_allowed": True},
             "camera": {"f35_source": "prior", "distance_m": {}, "flags": []},
             "expression": {"state": "neutral", "blendshapes_top": dict(NEUTRAL)},
             "quality": {"issues": [], "metrics": {}}, "region_reliability": {}, "selected": True}
    res = {"schema_version": "1.0", "analysis_id": "test", "options": {"sex_presentation": "unspecified"},
           "status": "qualitative_only", "inputs": [entry], "measurements": [result_to_dict(m) for m in ms],
           "regions": [], "assessment": {}, "guidance": [], "recommendations": [], "limitations": [],
           "artifacts": {"geometry": [{"input_id": "img0", "path": "inputs/img0_geometry.npz"}]}}
    (d / "inputs").mkdir(parents=True, exist_ok=True)
    np.savez_compressed(d / "inputs" / "img0_geometry.npz", landmarks=L, landmark_sd=face.landmark_sd,
                        landmark_samples=face.landmark_samples, visibility=face.visibility, bbox=np.asarray(face.bbox))
    (d / "result.json").write_text(dumps(res, indent=1))
    return res


def _sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


@pytest.fixture
def analysis(tmp_path):
    d = tmp_path / "analysis"
    res = _write_analysis(d)
    return d, res


@pytest.mark.parametrize("bad, needle", [
    ({"nope": {"1": [1, 1]}}, "unknown input_id"),
    ({"img0": {"478": [10, 10]}}, "outside 0..477"),
    ({"img0": {"-1": [10, 10]}}, "not a non-negative integer"),
    ({"img0": {"abc": [10, 10]}}, "not a non-negative integer"),
    ({"img0": {"33": [float("nan"), 10]}}, "finite"),
    ({"img0": {"33": [10, float("inf")]}}, "finite"),
    ({"img0": {"33": [-1, 10]}}, "outside the image"),
    ({"img0": {"33": [10, 1201]}}, "outside the image"),
    ({"img0": {"33": [10]}}, "expected [x, y]"),
    ({"img0": {"33": ["10", "20"]}}, "expected [x, y]"),
    ({"img0": {"33": [1, 2], 33: [3, 4]}}, "more than once"),
    ({"img0": {}}, "non-empty"),
    ({}, "non-empty"),
    ([], "non-empty"),
])
def test_bad_overrides_rejected_without_writing(analysis, bad, needle):
    d, _ = analysis
    before = _sha(d / "result.json")
    with pytest.raises(OverrideError) as ei:
        recompute(str(d), bad)
    assert ei.value.code == "invalid_landmark_override"
    assert needle in ei.value.message
    assert _sha(d / "result.json") == before
    assert not (d / "result_manual.json").exists() and not (d / "overrides.json").exists()


def test_all_problems_reported_together(analysis):
    d, _ = analysis
    with pytest.raises(OverrideError) as ei:
        recompute(str(d), {"img0": {"999": [1, 1], "33": [-5, 1]}, "x": {"1": [1, 1]}})
    assert len(ei.value.details["problems"]) == 3


def test_missing_analysis(tmp_path):
    with pytest.raises(OverrideError) as ei:
        recompute(str(tmp_path / "nothing"), {"img0": {"1": [1, 1]}})
    assert ei.value.code == "not_found"


def test_override_recomputes_dependents_only(analysis):
    d, orig = analysis
    before = _sha(d / "result.json")
    L = np.asarray(orig["inputs"][0]["landmarks"])
    new_me = [float(L[152, 0]), float(L[152, 1] + 25.0)]          # menton moved down 25 px
    out = recompute(str(d), {"img0": {"152": new_me}})
    assert _sha(d / "result.json") == before                        # original never modified
    disk = json.loads((d / "result_manual.json").read_text())
    assert disk["manual_overrides"]["changed_measurements"] == out["manual_overrides"]["changed_measurements"]
    ov = json.loads((d / "overrides.json").read_text())
    assert ov["landmark_overrides"] == {"img0": {"152": new_me}}
    by = {m["id"]: m for m in out["measurements"]}
    old = {m["id"]: m for m in orig["measurements"]}
    changed = set(out["manual_overrides"]["changed_measurements"])
    specs = {s["id"]: s for s in measurement_specs()}
    assert "lower_face_proportion" in changed and "intercanthal_index" not in changed
    for mid, m in by.items():
        if mid in changed:
            assert m["manual_override"] is True
            assert m["original"]["value"] == old[mid]["value"] and m["original"]["status"] == old[mid]["status"]
        else:
            assert not m.get("manual_override") and m["value"] == old[mid]["value"]
    # every measurement whose construction reads landmark 152 is recomputed
    for mid in changed | {k for k in old if 152 in measurement_dependencies(specs[k], L)}:
        if specs[mid]["compute"] not in ("profile_silhouette_only",):
            assert mid in changed, mid
    lf = by["lower_face_proportion"]
    assert lf["value"] > old["lower_face_proportion"]["value"]      # longer lower face
    g = lf["geometry"]
    assert g["points"][g["point_ids"].index("me")] == pytest.approx(new_me)
    assert out["inputs"][0]["landmarks"][152][:2] == pytest.approx(new_me)
    assert out["inputs"][0]["manual_landmarks"] == {"152": new_me}
    diag = out["manual_overrides"]["per_input"]["img0"]
    assert diag["baseline_reproduction"]["max_rel_diff"] == 0.0     # rebuilt state reproduces the original values


def test_zero_displacement_keeps_values_and_sets_manual_precision(analysis):
    d, orig = analysis
    L = np.asarray(orig["inputs"][0]["landmarks"])
    out = recompute(str(d), {"img0": {133: [float(L[133, 0]), float(L[133, 1])]}})   # int key, same position
    old = {m["id"]: m for m in orig["measurements"]}
    ch = out["manual_overrides"]["changed_measurements"]
    assert "intercanthal_index" in ch
    for m in out["measurements"]:
        if m.get("manual_override") and m["value"] is not None:
            assert m["value"] == pytest.approx(old[m["id"]]["value"], rel=1e-9)
    iod = np.linalg.norm(0.5 * (L[263, :2] + L[362, :2]) - 0.5 * (L[33, :2] + L[133, :2]))
    assert out["manual_overrides"]["per_input"]["img0"]["manual_sd_px"] == pytest.approx(max(0.5, MANUAL_SD_FRAC_IOD * iod), abs=1e-3)
    assert out["inputs"][0]["landmark_sd"][133] == pytest.approx([max(0.5, MANUAL_SD_FRAC_IOD * iod)] * 2, abs=1e-6)


def test_recompute_without_stored_samples(analysis):
    d, orig = analysis
    (d / "inputs" / "img0_geometry.npz").unlink()
    L = np.asarray(orig["inputs"][0]["landmarks"])
    out = recompute(str(d), {"img0": {"152": [float(L[152, 0]), float(L[152, 1] + 10)]}})
    m = {x["id"]: x for x in out["measurements"]}["lower_face_proportion"]
    assert m["manual_override"] and m["value"] is not None and m["sd"] is not None
    assert any("rebuilt from the stored per-landmark SD" in r for r in m["reasons"])


def test_server_dispatches_recompute(analysis):
    from aesthetica.server import Server
    import time
    d, orig = analysis
    assert list(inspect.signature(recompute).parameters)[:2] == ["analysis_dir", "landmark_overrides"]
    L = np.asarray(orig["inputs"][0]["landmarks"])
    out = pyio.StringIO()
    srv = Server(rx=pyio.StringIO(""), tx=out)
    srv.handle_line(json.dumps({"jsonrpc": "2.0", "id": 1, "method": "recompute", "params": {
        "analysis_dir": str(d), "landmark_overrides": {"img0": {"152": [float(L[152, 0]), float(L[152, 1] + 5)]}}}}))
    srv.handle_line(json.dumps({"jsonrpc": "2.0", "id": 2, "method": "recompute", "params": {
        "analysis_dir": str(d), "landmark_overrides": {"img0": {"500": [1, 1]}}}}))
    t0 = time.time()
    while srv._jobs and time.time() - t0 < 60:
        time.sleep(0.05)
    srv._pool.shutdown(wait=True)
    msgs = {m.get("id"): m for m in (json.loads(x) for x in out.getvalue().splitlines() if x.strip())}
    assert "lower_face_proportion" in msgs[1]["result"]["manual_overrides"]["changed_measurements"]
    assert msgs[2]["error"]["code"] == -32001 and msgs[2]["error"]["data"]["code"] == "invalid_landmark_override"


def _model_ok():
    try:
        import os
        from aesthetica.detect.landmarker import _resolve_model
        return os.path.exists(_resolve_model())
    except Exception:
        return False


@pytest.mark.skipif(not _model_ok(), reason="face_landmarker.task not installed")
def test_recompute_on_real_pipeline_analysis(tmp_path):
    from PIL import Image
    from aesthetica.detect._selftest_image import jpeg_bytes
    from aesthetica.pipeline import analyze
    src = tmp_path / "face.jpg"
    Image.open(pyio.BytesIO(jpeg_bytes())).convert("RGB").save(src, "JPEG", quality=92)
    d = tmp_path / "out"
    res = analyze([str(src)], {"output_dir": str(d), "tta": 2, "reconstruct": False, "sex_presentation": "female"})
    before = _sha(d / "result.json")
    L = np.asarray(res["inputs"][0]["landmarks"])
    same = recompute(str(d), {"img0": {"152": [float(L[152, 0]), float(L[152, 1])]}})
    rep = same["manual_overrides"]["per_input"]["img0"]["baseline_reproduction"]
    assert rep["n_compared"] > 0 and rep["n_rel_diff_over_1e-6"] == 0 and rep["n_status_or_reliability_differs"] == 0
    moved = recompute(str(d), {"img0": {"152": [float(L[152, 0]), float(min(L[152, 1] + 6, res["inputs"][0]["height"]))]}})
    assert _sha(d / "result.json") == before
    assert moved["manual_overrides"]["changed_measurements"]
    assert isinstance(moved["assessment"], dict) and "guidance" in moved and "recommendations" in moved
    json.loads((d / "result_manual.json").read_text(), parse_constant=lambda x: (_ for _ in ()).throw(ValueError(x)))
    # with the original photo stored next to the analysis, appearance features are recomputed
    shutil.copy(src, d / "inputs" / "face.jpg")
    again = recompute(str(d), {"img0": {"152": [float(L[152, 0]), float(L[152, 1])]}})
    assert any("recomputed from the stored original photo" in x for x in again["limitations"]) or \
        not any("reused from the original analysis" in x for x in again["limitations"])


def test_multi_input_refusion(tmp_path):
    """Two inputs fused by aesthetica.fusion: an override on one input re-fuses the changed measurements."""
    from aesthetica.fusion import fuse_with_report
    from test_measure_formulas import rot2d
    d = tmp_path / "multi"
    (d / "inputs").mkdir(parents=True)
    inputs, per = [], []
    for k, ang in enumerate((0.0, 4.0)):
        iid = f"img{k}"
        L = rot2d(canonical_face(), ang)
        L[:, 0] += 7 * k
        f = _face(L, seed=k)
        f.input_id = iid
        pose = {"yaw": 0.0, "pitch": 0.0, "roll": ang, "view_class": "frontal", "f35_source": "prior", "distance_m": {}, "meta": {}}
        ms = compute_all(IMG, f, pose, None, {"issues": [], "metrics": {}, "region_reliability": {}})
        e = {"input_id": iid, "kind": "image", "source_name": f"f{k}.jpg", "width": W, "height": H, "face_detected": True,
             "n_faces": 1, "bbox": list(f.bbox), "landmarks": L.tolist(), "landmark_sd": f.landmark_sd.tolist(),
             "visibility": f.visibility.tolist(), "pose": {"yaw": 0.0, "pitch": 0.0, "roll": ang, "view_class": "frontal",
                                                         "frontal_measurements_allowed": True},
             "camera": {"f35_source": "prior", "distance_m": {}, "flags": []},
             "expression": {"blendshapes_top": dict(NEUTRAL)}, "quality": {"issues": [], "metrics": {}}, "region_reliability": {}}
        inputs.append(e)
        per.append({"input_id": iid, "measurements": ms, "face": f, "pose": pose, "normalized": None, "quality": None,
                    "kind": "image", "summary": e})
        np.savez_compressed(d / "inputs" / f"{iid}_geometry.npz", landmarks=L, landmark_sd=f.landmark_sd,
                            landmark_samples=f.landmark_samples, visibility=f.visibility)
    fused, _ = fuse_with_report(per)
    res = {"schema_version": "1.0", "analysis_id": "m", "options": {"sex_presentation": "unspecified"},
           "status": "qualitative_only", "inputs": inputs, "measurements": [json.loads(dumps(m)) for m in fused],
           "regions": [], "assessment": {}, "guidance": [], "recommendations": [], "limitations": []}
    (d / "result.json").write_text(dumps(res, indent=1))
    L0 = np.asarray(inputs[0]["landmarks"])
    out = recompute(str(d), {"img0": {"152": [float(L0[152, 0]), float(L0[152, 1] + 25)]}})
    m = {x["id"]: x for x in out["measurements"]}["lower_face_proportion"]
    vals = {p["input_id"]: p["value"] for p in m["per_input"] if p.get("value") is not None and (p.get("weight") or 0) > 0}
    assert set(vals) == {"img0", "img1"}
    old = {x["id"]: x for x in res["measurements"]}["lower_face_proportion"]
    img1_old = next(p["value"] for p in old["per_input"] if p["input_id"] == "img1" and (p.get("weight") or 0) > 0)
    assert vals["img1"] == pytest.approx(img1_old)                     # untouched input kept
    assert vals["img0"] > img1_old and min(vals.values()) < m["value"] < max(vals.values())   # re-fused
    assert m["manual_override"] and m["original"]["value"] == pytest.approx(old["value"])
    assert m["geometry"]["input_id"] == "img0"
