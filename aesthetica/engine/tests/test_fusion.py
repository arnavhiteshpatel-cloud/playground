"""Tests for aesthetica.fusion: fusion math (inverse variance, correlation, Huber/outliers, random effects),
view complementarity gating, explanations and the consistency report. Pure computation - no models needed."""
from __future__ import annotations

import math

import numpy as np
import pytest

from aesthetica.fusion import core
from aesthetica.fusion import correlation_matrix, fuse, fuse_with_report
from aesthetica.types import MeasurementResult


# ------------------------------------------------------------------------------------------------ core math
def test_inverse_variance_weighting_independent():
    x = np.array([10.0, 12.0])
    v = np.array([1.0, 4.0])
    r = core.robust_fuse(x, v, random_effects=False)
    # classical inverse-variance: mu = (10/1 + 12/4) / (1 + 1/4) = 10.4, var = 1 / 1.25 = 0.8
    assert r["mu"] == pytest.approx(10.4, abs=1e-9)
    assert r["var"] == pytest.approx(0.8, abs=1e-9)
    assert r["weights"] == pytest.approx([0.8, 0.2])
    assert r["n_eff"] == pytest.approx(25 / 17, rel=1e-6)   # (sum w)^2 / sum w^2 with w = (0.8, 0.2)


def test_equal_inputs_shrink_by_sqrt_n_when_independent():
    x = np.full(4, 5.0)
    v = np.full(4, 4.0)
    r = core.robust_fuse(x, v, random_effects=False)
    assert r["mu"] == pytest.approx(5.0)
    assert r["sd"] == pytest.approx(1.0)          # 2 / sqrt(4)
    assert r["n_eff"] == pytest.approx(4.0)


def test_perfectly_correlated_duplicates_do_not_shrink_interval():
    """Validation plan 5.7: the same input twice must not halve the interval."""
    x = np.array([3.0, 3.0])
    v = np.array([1.0, 1.0])
    rho = np.ones((2, 2))
    r = core.robust_fuse(x, v, rho)
    assert r["sd"] == pytest.approx(1.0, rel=1e-9)
    assert r["n_eff"] == pytest.approx(1.0, rel=1e-9)
    # partial correlation 0.5: var = (1 + 0.5) / 2
    r2 = core.robust_fuse(x, v, np.array([[1, 0.5], [0.5, 1.0]]))
    assert r2["var"] == pytest.approx(0.75, rel=1e-9)
    assert r2["n_eff"] == pytest.approx(4 / 3, rel=1e-9)


def test_correlated_frames_are_down_weighted():
    """Five near-identical video frames vs one independent photo with equal SD: the cluster must not get 5/6 of the
    weight."""
    x = np.array([1.0, 1.0, 1.0, 1.0, 1.0, 2.0])
    v = np.ones(6)
    rho = np.eye(6)
    rho[:5, :5] = 0.9
    np.fill_diagonal(rho, 1.0)
    r = core.robust_fuse(x, v, rho, random_effects=False)
    w_cluster = r["weights"][:5].sum()
    assert w_cluster < 0.6                    # independent weighting would give 5/6 = 0.83
    assert r["weights"][5] > 0.4
    assert r["n_eff"] < 2.2


def test_correlated_mean_matches_gls_variance_formula():
    rng = np.random.default_rng(1)
    v = rng.uniform(0.5, 2.0, 5)
    A = rng.normal(size=(5, 5))
    C = A @ A.T + 5 * np.eye(5)
    d = np.sqrt(np.diag(C))
    rho = C / np.outer(d, d)
    w = rng.uniform(0.1, 1.0, 5)
    mu, var = core.correlated_mean(np.arange(5.0), v, rho, w)
    S = rho * np.outer(np.sqrt(v), np.sqrt(v))
    assert var == pytest.approx(w @ S @ w / w.sum() ** 2)
    assert mu == pytest.approx(w @ np.arange(5.0) / w.sum())


def test_huber_and_leave_one_out_reject_outlier():
    x = np.array([10.0, 10.2, 9.9, 10.1, 14.0])
    v = np.full(5, 0.04)
    res = core.fuse_with_outliers(x, v)
    assert res["outliers"] == [4]
    assert res["mu"] == pytest.approx(10.05, abs=0.05)
    assert abs(res["z_loo"][4]) > 3
    assert res["weights_all"][4] == 0.0


def test_no_outlier_rejection_with_two_inputs():
    res = core.fuse_with_outliers(np.array([1.0, 5.0]), np.array([0.01, 0.01]))
    assert res["outliers"] == []
    assert abs(res["z_loo"][0]) > 3           # disagreement is visible in z
    # random effects widen the interval to cover the spread
    assert res["sd"] > 1.0


def test_random_effects_widen_interval_for_heterogeneous_inputs():
    x = np.array([0.0, 1.0, 2.0, 3.0])
    v = np.full(4, 0.01)
    fe = core.robust_fuse(x, v, random_effects=False, huber_k=1e9, birge=False)
    re = core.robust_fuse(x, v, random_effects=True, huber_k=1e9)
    assert re["tau2"] > 0.5
    assert re["sd"] > 5 * fe["sd"]
    assert re["I2"] > 0.9


def test_effective_n():
    assert core.effective_n(np.eye(3)) == pytest.approx(3.0)
    assert core.effective_n(np.ones((3, 3))) == pytest.approx(1.0)


# ------------------------------------------------------------------------------------------------ fixtures
class _Pose:
    def __init__(self, yaw=0.0, pitch=0.0, roll=0.0, view_class="frontal", dist=1.0):
        self.yaw, self.pitch, self.roll, self.view_class = yaw, pitch, roll, view_class
        self.distance_m = {"est": dist}


class _Face:
    def __init__(self, bs=None, iod=300.0):
        self.blendshapes = bs or {}
        self.meta = {"iod_px": iod}


def _m(mid, value, sd=0.01, status="measured", reliability="high", name=None, unit="ratio"):
    return MeasurementResult(id=mid, name=name or mid, region="overall", value=value, unit=unit, sd=sd,
                             ci95=(value - 1.96 * sd, value + 1.96 * sd) if value is not None else None,
                             status=status, reliability=reliability, reasons=[f"{mid} computed"],
                             per_input=[{"input_id": "x", "value": value, "sd": sd, "method": "raw2d", "weight": 1.0,
                                         "excluded_reason": None}], role="descriptive")


def _inp(iid, ms, yaw=0.0, pitch=0.0, view_class="frontal", bs=None, kind="image", sha=None, t=None, vid=None):
    return {"input_id": iid, "measurements": ms, "face": _Face(bs), "pose": _Pose(yaw, pitch, 0.0, view_class),
            "normalized": None, "quality": None, "kind": kind, "video_id": vid, "timestamp_s": t,
            "summary": {"source_name": f"{iid}.jpg", "exif": {"file_sha256": sha or iid}}}


# ------------------------------------------------------------------------------------------------ orchestration
def test_fuse_measurement_level_and_per_input_entries():
    ins = [_inp("img0", [_m("fwhr", 1.90, 0.02)]), _inp("img1", [_m("fwhr", 1.94, 0.02)], yaw=40.0, pitch=0.0)]
    ins[1]["pose"].view_class = "frontal"   # pretend both are frontal so both are used
    out, rep = fuse_with_report(ins)
    m = out[0]
    assert m.id == "fwhr" and m.status == "measured"
    assert 1.90 < m.value < 1.94
    assert len(m.per_input) == 2 and abs(sum(e["weight"] for e in m.per_input) - 1) < 1e-9
    assert m.ci95[0] < m.value < m.ci95[1]
    assert rep["n_inputs"] == 2 and "fwhr" in rep["most_informative"]


def test_view_complementarity_frontal_measurement_excludes_oblique_estimate():
    ins = [_inp("img0", [_m("fwhr", 1.90)]),
           _inp("img1", [_m("fwhr", 1.70, status="estimated", reliability="low")], yaw=35.0, view_class="oblique")]
    out, rep = fuse_with_report(ins)
    m = out[0]
    assert m.value == pytest.approx(1.90)
    ex = [e for e in m.per_input if e["input_id"] == "img1"][0]
    assert ex["weight"] == 0.0 and "view complementarity" in ex["excluded_reason"]
    assert rep["inputs"][1]["n_excluded_view"] == 1


def test_view_complementarity_profile_measurement_prefers_profile_view():
    mid = "nasolabial_angle_deg"
    ins = [_inp("img0", [_m(mid, 100.0, sd=3.0, status="estimated", reliability="low", unit="deg")]),
           _inp("img1", [_m(mid, 92.0, sd=3.0, status="estimated", reliability="low", unit="deg")], yaw=70.0,
                view_class="profile")]
    out, _ = fuse_with_report(ins)
    m = out[0]
    assert m.value == pytest.approx(92.0)
    assert "near-frontal" in [e for e in m.per_input if e["input_id"] == "img0"][0]["excluded_reason"]


def test_outlier_explained_by_pitch():
    mid = "lower_face_proportion"
    vals = [0.550, 0.552, 0.549, 0.551, 0.600]
    ins = [_inp(f"img{k}", [_m(mid, v, 0.003)], pitch=(18.0 if k == 4 else 1.0)) for k, v in enumerate(vals)]
    out, rep = fuse_with_report(ins)
    m = out[0]
    assert m.value == pytest.approx(0.5505, abs=0.002)
    assert len(rep["outliers"]) == 1
    o = rep["outliers"][0]
    assert o["input_id"] == "img4" and o["action"] == "excluded"
    assert "pitch +18" in o["explanation"] and "photo 5" in o["explanation"]
    assert mid in [v["id"] for v in rep["vary"]]


def test_outlier_explained_by_smile():
    mid = "mouth_width_mm"
    vals = [50.0, 50.4, 49.8, 57.0]
    neutral = {"mouthSmileLeft": 0.02, "mouthSmileRight": 0.03, "jawOpen": 0.01}
    bss = [neutral, neutral, neutral, {"mouthSmileLeft": 0.7, "mouthSmileRight": 0.65, "jawOpen": 0.01}]
    ins = [_inp(f"img{k}", [_m(mid, v, 0.5, unit="mm")], bs=b) for k, (v, b) in enumerate(zip(vals, bss))]
    _, rep = fuse_with_report(ins)
    assert rep["outliers"] and "smile" in rep["outliers"][0]["explanation"]


def test_correlated_video_frames_vs_photo():
    mid = "fwhr"
    frames = [_inp(f"vid0_f{k:05d}", [_m(mid, 1.80, 0.02)], kind="video_frame", t=k / 30.0, vid="vid0")
              for k in range(5)]
    photo = _inp("img0", [_m(mid, 1.82, 0.02)], yaw=0.0)
    out, rep = fuse_with_report(frames + [photo])
    m = out[0]
    w_photo = [e for e in m.per_input if e["input_id"] == "img0"][0]["weight"]
    assert w_photo > 0.2                      # independent weighting would give 1/6
    assert "effective n = 1.3" in m.reasons[0]
    R = np.array(rep["correlation_model"]["matrix"])
    assert R[0, 1] > 0.9 and R[0, 5] <= 0.5 + 1e-9


def test_correlation_matrix_kernels():
    a = _inp("img0", [], yaw=0.0)
    b = _inp("img1", [], yaw=0.0)
    c = _inp("img2", [], yaw=45.0)
    d = _inp("img3", [], yaw=0.0, sha="img0")       # identical file
    from aesthetica.fusion import input_info
    infos = [input_info(k, p) for k, p in enumerate([a, b, c, d])]
    R = correlation_matrix(infos)
    assert R[0, 1] == pytest.approx(0.5)
    assert R[0, 2] < 0.01
    assert R[0, 3] == 1.0
    assert np.allclose(R, R.T)


def test_not_measurable_everywhere_and_single_input_passthrough():
    nm = MeasurementResult(id="fwhr", name="fwhr", region="overall", value=None, unit="ratio", sd=None, ci95=None,
                           status="not_measurable", reliability="unavailable", reasons=["occluded"])
    out = fuse([_inp("img0", [nm]), _inp("img1", [nm])])
    assert out[0].status == "not_measurable" and out[0].value is None
    out = fuse([_inp("img0", [_m("fwhr", 1.9)]), _inp("img1", [nm])])
    assert out[0].value == pytest.approx(1.9) and out[0].status == "measured"
    assert [e["weight"] for e in out[0].per_input] == [1.0, 0.0]


def test_fusion_is_deterministic_and_order_robust():
    mid = "fwhr"
    vals = [1.80, 1.85, 1.83, 1.95]
    ins = [_inp(f"img{k}", [_m(mid, v, 0.02)], yaw=float(k)) for k, v in enumerate(vals)]
    a = fuse(ins)[0]
    b = fuse(list(reversed(ins)))[0]
    assert a.value == pytest.approx(b.value, abs=1e-12) and a.sd == pytest.approx(b.sd, abs=1e-12)


def test_identity_consistency_flags_systematically_different_input():
    ids = [f"m{k}" for k in range(12)]
    base = np.linspace(1.0, 2.0, 12)
    ins = []
    for k in range(4):
        shift = 0.15 if k == 3 else 0.0
        ins.append(_inp(f"img{k}", [_m(mid, float(v + shift + 0.002 * k), 0.01) for mid, v in zip(ids, base)]))
    _, rep = fuse_with_report(ins)
    flagged = [p["input_id"] for p in rep["identity_check"]["per_input"] if p["flag"]]
    assert flagged == ["img3"]
    assert rep["identity_check"]["warnings"]


def test_reconstruction_pseudo_input_used_only_for_profile_measurements():
    prof, fr = "nasomental_angle_deg", "fwhr"
    photos = [_inp("img0", [_m(prof, 128.0, sd=4.0, status="estimated", reliability="low", unit="deg"), _m(fr, 1.9)]),
              _inp("img1", [_m(prof, 131.0, sd=4.0, status="estimated", reliability="low", unit="deg"), _m(fr, 1.91)],
                   yaw=25.0, view_class="oblique")]
    recon = {"input_id": "mv3d", "kind": "reconstruction", "face": None, "pose": None, "quality": None,
             "measurements": [_m(prof, 122.0, sd=3.8, status="estimated", reliability="moderate", unit="deg"),
                              _m(fr, 2.5)],
             "summary": {"source_name": "3D"}, "label": "multi-view 3D reconstruction (2 views)",
             "view_override": {"view_class": "3d", "yaw": None}}
    out, rep = fuse_with_report(photos + [recon])
    m = {x.id: x for x in out}
    assert m[prof].value == pytest.approx(122.0)
    assert "near-frontal" in [e for e in m[prof].per_input if e["input_id"] == "img0"][0]["excluded_reason"]
    assert m[fr].value == pytest.approx(1.9)               # img1 is oblique -> excluded; reconstruction never used
    e3d = [e for e in m[fr].per_input if e["input_id"] == "mv3d"][0]
    assert e3d["weight"] == 0.0 and "only used for profile" in e3d["excluded_reason"]


# ------------------------------------------------------------------------------------------------ interval calibration
def test_birge_inflation_when_inputs_disagree_beyond_stated_sd():
    r = core.robust_fuse(np.array([0.0, 1.0]), np.array([0.01, 0.01]), random_effects=False, huber_k=1e9)
    assert r["birge2"] == pytest.approx(50.0)
    assert r["sd"] == pytest.approx(0.5, rel=1e-6)          # sqrt(0.005 * 50)
    r0 = core.robust_fuse(np.array([0.0, 1.0]), np.array([0.01, 0.01]), random_effects=False, birge=False, huber_k=1e9)
    assert r0["sd"] == pytest.approx(math.sqrt(0.005))
    # agreeing inputs: no inflation (R_B^2 < 1 is not used to shrink)
    r1 = core.robust_fuse(np.array([0.0, 0.01]), np.array([0.01, 0.01]))
    assert r1["sd"] == pytest.approx(math.sqrt(0.005), rel=1e-6)


def test_systematic_floor_at_best_input():
    ins = [_inp(f"img{k}", [_m("fwhr", 1.90 + 0.001 * k, 0.02)], yaw=float(y)) for k, y in enumerate((-30, -10, 10, 30, 0, 20))]
    out = fuse(ins)
    assert out[0].sd >= math.sqrt(0.5) * 0.02 - 1e-12        # 6 near-independent views cannot beat the systematic part
    assert any("floored" in r for r in out[0].reasons)
    # explicit systematic terms reported by the measurement module are honoured
    m = _m("fwhr", 1.9, 0.02)
    m.reasons.append("pose-drift uncertainty 0.018 ratio from empirical sensitivity at yaw 12, pitch 3 deg")
    from aesthetica.fusion.fuse import systematic_sd
    assert systematic_sd(m)[0] == pytest.approx(0.018)
    out2 = fuse([_inp("img0", [m], yaw=-20.0), _inp("img1", [_m("fwhr", 1.9, 0.02)], yaw=20.0)])
    assert out2[0].sd >= 0.018 - 1e-12


def _coverage(trials, make, opts=None, seed=0):
    rng = np.random.default_rng(seed)
    hit = 0
    for _ in range(trials):
        vals, sds, yaws = make(rng)
        ins = [_inp(f"img{k}", [_m("fwhr", 1.9 + v, s)], yaw=y) for k, (v, s, y) in enumerate(zip(vals, sds, yaws))]
        f = fuse_with_report(ins, opts)[0][0]
        hit += f.ci95[0] <= 1.9 <= f.ci95[1]
    return hit / trials


def test_coverage_with_shared_systematic_error():
    """Validation v2 failure mode: inputs taken 'the same way' share half of their (individually calibrated) error
    variance; independent-looking views must not shrink the interval below the shared part."""
    def make(rng):
        s = 0.02
        shared = rng.normal(0, s * math.sqrt(0.5))
        vals = shared + rng.normal(0, s * math.sqrt(0.5), 4)
        return vals, [s] * 4, [-25.0, 0.0, 15.0, 30.0]
    cov = _coverage(500, make)
    cov_old = _coverage(500, make, {"systematic_floor": False, "birge": False})
    assert cov >= 0.90
    assert cov_old < cov


def test_coverage_with_understated_sds():
    """Stated SDs half the true error: random effects + Birge inflation restore the coverage."""
    def make(rng):
        vals = rng.normal(0, 0.04, 4)
        return vals, [0.02] * 4, [-25.0, -8.0, 8.0, 25.0]
    cov = _coverage(1000, make, seed=1)
    cov_old = _coverage(1000, make, {"systematic_floor": False, "birge": False}, seed=1)
    assert cov >= 0.875 and cov > cov_old       # measured 0.880 vs 0.857 (4 inputs: tau^2 is estimated from 4 values)


def test_calibration_factor_skipped_for_duplicates_and_named_in_reasons():
    ins = [_inp(f"img{k}", [_m("fwhr", 1.90 + 0.002 * k, 0.02)], yaw=float(y)) for k, y in enumerate((-20, 0, 20))]
    out = fuse(ins)[0]
    raw = fuse(ins, {"sd_inflation": 1.0, "systematic_floor": False})[0]
    floor = math.sqrt(0.5) * 0.02
    assert out.sd == pytest.approx(max(1.2 * raw.sd, floor))     # factor first, then the systematic floor
    assert any("empirical calibration" in r for r in out.reasons)
    dup = [_inp("img0", [_m("fwhr", 1.9, 0.02)], sha="same"), _inp("img1", [_m("fwhr", 1.9, 0.02)], sha="same")]
    assert fuse(dup)[0].sd == pytest.approx(0.02)       # rho = 1: n_eff = 1, no factor, no shrinkage


def test_jackknife_widens_two_disagreeing_inputs():
    r = core.fuse_with_outliers(np.array([0.0, 1.0]), np.array([0.01, 0.01]), random_effects=False, birge=False)
    assert r["var_jackknife"] == pytest.approx(0.25, rel=1e-6)       # (x1 - x2)^2 / 4
    assert r["sd"] == pytest.approx(0.5, rel=1e-6)


# ------------------------------------------------------------------------------------------------ same-subject check
def _person(seed, n_views=1, spread=0.15):
    """Synthetic appearance embeddings: cohort mean + a person direction + small view noise."""
    from aesthetica.fusion.identity import cohort_mean
    rng = np.random.default_rng(seed)
    u = rng.normal(size=768)
    u /= np.linalg.norm(u)
    out = []
    for _ in range(n_views):
        e = rng.normal(size=768)
        out.append(cohort_mean() + 10.0 * (u + spread * e / np.linalg.norm(e)))
    return out


def _it(iid, emb, yaw=0.0, q=0):
    return {"input_id": iid, "label": iid, "yaw": yaw, "embedding": emb, "quality_key": (q,)}


def test_same_subject_consistent_majority_and_no_majority():
    from aesthetica.fusion.identity import same_subject_check
    a = _person(1, 3)
    b = _person(2, 2)
    r = same_subject_check([_it("img0", a[0]), _it("img1", a[1]), _it("img2", a[2])])
    assert r["status"] == "consistent" and r["excluded"] == []
    r = same_subject_check([_it("img0", a[0]), _it("img1", a[1]), _it("img2", b[0], q=-1)])
    assert r["status"] == "majority" and [e["input_id"] for e in r["excluded"]] == ["img2"]
    assert "different person" in r["excluded"][0]["reason"]
    r = same_subject_check([_it("img0", a[0]), _it("img1", b[0])])
    assert r["status"] == "no_majority" and len(r["excluded"]) == 2
    r = same_subject_check([_it("img0", a[0]), _it("img1", a[1]), _it("img2", b[0]), _it("img3", b[1])])
    assert r["status"] == "no_majority"                     # 2 vs 2: no clear majority


def test_same_subject_report_is_privacy_safe():
    import json
    from aesthetica.fusion.identity import PRIVACY_NOTE, same_subject_check
    a = _person(3, 2)
    r = same_subject_check([_it("img0", a[0]), _it("img1", a[1])])
    txt = json.dumps(r)
    assert len(txt) < 4000 and "embedding" not in json.dumps(r["pairs"])     # no vectors, only rounded similarities
    assert PRIVACY_NOTE in r["notes"] and "not identity recognition" in PRIVACY_NOTE
    assert all(isinstance(p["appearance_similarity"], float) for p in r["pairs"])


def test_same_subject_profile_pairs_unchecked_and_missing_embeddings():
    from aesthetica.fusion.identity import same_subject_check
    a = _person(4, 1)
    b = _person(5, 1)
    r = same_subject_check([_it("img0", a[0]), _it("img1", b[0], yaw=75.0)])
    assert r["pairs"][0]["verdict"] == "unchecked" and r["status"] == "consistent"
    assert any("not compared" in n for n in r["notes"])
    r = same_subject_check([_it("img0", None), _it("img1", None)])
    assert r["embeddings_available"] == 0 and any("unavailable" in n for n in r["notes"])


def test_identity_thresholds_ordered():
    from aesthetica.fusion.identity import T_DIFF, T_SAME
    for k in ("ff", "fo", "oo"):
        assert T_DIFF[k] < T_SAME[k]


def test_identity_calibration_matches_embedding_pipeline_in_use():
    """Audit V2-10: thresholds must be calibrated on the embedding the pipeline actually compares. Fails whenever the
    model, crop or pre-processing of aesthetics.input_features changes without re-running
    `python -m aesthetica.fusion._dev_identity_calib`."""
    from aesthetica.fusion import _cohort_mean, identity as I
    cur = I.embedding_pipeline()
    rec = I.CALIBRATION.get("embedding_pipeline") or {}
    assert rec.get("id") == cur["id"], f"calibrated for {rec}, in use {cur}"
    assert _cohort_mean.PIPELINE_ID == cur["id"]
    assert I.calibration_matches() == (True, "")
    assert I.T_DIFF == I.CALIBRATION["t_diff"] and I.T_SAME == I.CALIBRATION["t_same"]


def test_identity_calibration_mismatch_is_reported(monkeypatch):
    from aesthetica.fusion import identity as I
    monkeypatch.setitem(I.CALIBRATION, "embedding_pipeline", {"id": "0000000000000000"})
    a = _person(7, 2)
    r = I.same_subject_check([_it("img0", a[0]), _it("img1", a[1])])
    assert r["thresholds"]["calibration_matches_pipeline"] is False
    assert any("calibrated for embedding pipeline" in n for n in r["notes"])
