"""Tests for aesthetica.aesthetics (Team 9).

Most tests use a SYNTHETIC parameter set written to a temporary registry directory, so that the score math,
withholding rules, monotonicity and missing-data behaviour are tested independently of the fitted values.
A final group checks that the committed registry (aesthetic_model.yaml + aesthetic_model_params.json) loads and
produces a valid assessment.
"""
from __future__ import annotations

import json
import math
import shutil
from pathlib import Path

import numpy as np
import pytest
import yaml

from aesthetica.aesthetics import assess, input_features, load_model
from aesthetica.aesthetics import shape as S
from aesthetica.aesthetics import tiers as T
from aesthetica.aesthetics.assess import FAMILY_TEXT

REPO = Path(__file__).resolve().parents[2]
CANON = np.load(REPO / "engine" / "aesthetica" / "measure" / "data" / "mediapipe_canonical_face_468.npy")


# ---------------------------------------------------------------------------------------------- fixtures
def canonical_landmarks(scale=14.0, cx=600.0, cy=650.0) -> np.ndarray:
    """MediaPipe canonical face mapped to image pixels (y down), 478 points (iris points at the eye centres)."""
    L = np.zeros((478, 3))
    L[:468, 0] = cx + scale * CANON[:, 0]
    L[:468, 1] = cy - scale * CANON[:, 1]
    L[:468, 2] = -scale * CANON[:, 2]
    er = L[[33, 133]].mean(0)
    el = L[[263, 362]].mean(0)
    L[468:473] = er
    L[473:478] = el
    return L


FAMILIES = {
    "typicality": ["typ"], "sex_typicality": ["dimorph", "dimorph^2"],
    "skin_evenness": ["skin:L_mid_sd", "skin:a_coarse_sd", "skin:b_coarse_sd", "skin:L_fine_sd"],
    # a measurement-based family is kept in the SYNTHETIC params only to test measurement handling / missing data
    "feature_proportions": ["m:lip_fullness_ratio"],
}


def synthetic_params(rng_seed=0) -> dict:
    rng = np.random.default_rng(rng_seed)
    L = canonical_landmarks()
    xy = L[S.SHAPE_IDX, :2]
    mean = S._center_scale(xy)
    axis = rng.normal(size=mean.size)
    axis /= np.linalg.norm(axis)
    raw = {"typ": 0.0, "dimorph": 0.0, **{f"adi:{k}": v for k, v in S.adiposity_proxies(L).items()}}
    stats = {}
    for s in ("female", "male"):
        st = {"typ": [3.0, 1.0], "dimorph": [0.0, 0.02]}
        for k in ("whr", "cjwr", "par", "lfw"):
            st[f"adi:{k}"] = [raw[f"adi:{k}"], 0.05 * raw[f"adi:{k}"]]
        st.update({"skin:L_mid_sd": [1.0, 0.2], "skin:a_coarse_sd": [0.6, 0.1], "skin:b_coarse_sd": [0.8, 0.1],
                   "skin:L_fine_sd": [0.5, 0.1], "m:facial_asymmetry_index": [0.5, 0.2],
                   "m:eye_to_face_width_ratio": [0.21, 0.01], "m:lip_fullness_ratio": [0.35, 0.03]})
        stats[s] = st
    geo_cols = [c for c in sum(FAMILIES.values(), []) if not c.startswith("skin:")]
    geo_cols = [c for c in geo_cols if c != "dimorph^2"]
    all_cols = sum(FAMILIES.values(), [])

    def model(cols, female=True):
        coef = {c: 0.0 for c in cols}
        coef.update({"typ": -0.3, "m:lip_fullness_ratio": -0.15})
        if female:
            coef["dimorph"] = -0.2
        if "skin:L_mid_sd" in cols:
            coef["skin:L_mid_sd"] = -0.25
        return {"alpha": 10.0, "intercept": 0.0, "coef": coef}

    q = np.sort(np.array([math.sqrt(2) * _erfinv(2 * (i + 0.5) / 50 - 1) for i in range(50)]))
    ho = lambda lo: {"r": lo + 0.2, "r_ci": [lo, lo + 0.4], "mae": 0.7}  # noqa: E731
    coef = rng.normal(size=768) * 0.01
    return {
        "version": "test", "families": FAMILIES,
        "shape": {"landmark_index": S.SHAPE_IDX.tolist(),
                  "models": {"2d": {"mean_all": mean.tolist(), "mean_female": mean.tolist(), "mean_male": mean.tolist(),
                                    "dimorph_axis": axis.tolist(), "ref3d": None}}},
        "geometry_model": {"shape_mode": "2d", "component_stats": stats, "columns": geo_cols + ["dimorph^2"],
                           "by_sex": {"female": model(geo_cols), "male": model(geo_cols, False)},
                           "resid_sd": {"female": 0.9, "male": 0.95},
                           "heldout": {"female": ho(0.25), "male": ho(0.05)}},
        "explanatory_model": {"shape_mode": "2d", "component_stats": stats, "columns": all_cols,
                              "by_sex": {"female": model(all_cols), "male": model(all_cols, False)}},
        "appearance_model": {"alpha": 100.0, "intercept": 0.0, "coef": coef.tolist(), "male_indicator_coef": 0.0,
                             "emb_mean": [0.0] * 768, "emb_sd": [1.0] * 768, "model_id": "siglip_b16_vision",
                             "resid_sd": {"female": 0.7, "male": 0.75}, "heldout": {"female": ho(0.45), "male": ho(0.35)}},
        "n_faces": {"female": {"london": 48, "3dsk": 50}, "male": {"london": 52, "3dsk": 50}},
        "reference_z": {s: {"london": q.tolist(), "3dsk": q.tolist()} for s in ("female", "male")},
        "rater_band": {s: {"q10": {"intercept": 4.13, "slope": 0.40}, "q50": {"intercept": 5.0, "slope": 0.5},
                           "q90": {"intercept": 5.94, "slope": 0.57}} for s in ("female", "male")},
        "norms": {"female": {"lip_fullness_ratio": {"n": 98, "mean": 0.35, "sd": 0.03, "q": [0.30, 0.33, 0.35, 0.37, 0.40]}},
                  "male": {}},
        "family_support": {"female": {f: "supported" for f in FAMILIES}, "male": {"typicality": "weak"}},
        "jitter": {"appearance_pred_sd": 0.1},
        "quality_model": {"reference_thresholds": {"blur": 0.5, "jpeg": 8.0, "lowres": 7.0},
                          "modes": {m: {"s0": 0.2, "b": {"blur": 0.2, "jpeg": 0.1, "lowres": 0.15}, "scale": 1.0}
                                    for m in ("appearance", "geometry")}},
        "conditions": {"smiling_sd": {"appearance": 0.3, "geometry": 0.5},
                       "photo_domain_sd": {"appearance": 0.5, "geometry": 0.2}},
    }


def _erfinv(y):
    # Giles' approximation is enough for test quantiles
    w = -math.log((1.0 - y) * (1.0 + y))
    if w < 5:
        w -= 2.5
        p = 2.81022636e-08
        for c in (3.43273939e-07, -3.5233877e-06, -4.39150654e-06, 0.00021858087, -0.00125372503, -0.00417768164,
                  0.246640727, 1.50140941):
            p = c + p * w
    else:
        w = math.sqrt(w) - 3
        p = -0.000200214257
        for c in (0.000100950558, 0.00134934322, -0.00367342844, 0.00573950773, -0.0076224613, 0.00943887047,
                  1.00167406, 2.83297682):
            p = c + p * w
    return p * y


@pytest.fixture()
def reg(tmp_path):
    shutil.copy(REPO / "registry" / "aesthetic_model.yaml", tmp_path / "aesthetic_model.yaml")
    (tmp_path / "aesthetic_model_params.json").write_text(json.dumps(synthetic_params()))
    load_model.cache_clear() if hasattr(load_model, "cache_clear") else None
    return str(tmp_path)


def qmetrics(blur=0.0, jpeg_q=95.0, iod=220.0):
    return {"sharpness": {"values": {"sigma_excess_canon_px": blur}}, "compression": {"values": {"jpeg_quality_from_pixels": jpeg_q}},
            "resolution": {"values": {"iod_px": iod}}}


def make_input(landmarks=None, yaw=1.0, pitch=2.0, expr="neutral", emb=None, skin=None, issues=None, metrics=None):
    L = canonical_landmarks() if landmarks is None else landmarks
    inp = {"input_id": "img0", "face_detected": True, "selected": True, "landmarks": L.tolist(),
           "landmark_sd": np.full((478, 2), 1.0).tolist(),
           "pose": {"yaw": yaw, "pitch": pitch, "roll": 0.0, "view_class": "frontal"},
           "expression": {"state": expr},
           "quality": {"issues": issues or [], "overall_label": "good", "metrics": metrics if metrics is not None else qmetrics()}}
    feats = {}
    if emb is not None:
        feats["embedding"] = list(map(float, emb))
    if skin is not None:
        feats["skin"] = {"ok": True, **skin}
    if feats:
        inp["aesthetic_features"] = feats
    return inp


def meas(lip=0.35, asym=0.5):
    out = []
    if lip is not None:
        out.append({"id": "lip_fullness_ratio", "name": "Lip fullness", "region": "lips", "value": lip, "sd": 0.005,
                    "status": "measured", "reliability": "moderate", "unit": "ratio"})
    if asym is not None:
        out.append({"id": "facial_asymmetry_index", "name": "Asymmetry", "region": "overall", "value": asym, "sd": 0.1,
                    "status": "measured", "reliability": "low", "unit": "%"})
    return out


def run(reg, sex="female", measurements=None, **kw):
    return assess(meas() if measurements is None else measurements, [make_input(**kw)],
                  {"sex_presentation": sex, "_registry_dir": reg})


# ---------------------------------------------------------------------------------------------- tier math
def test_tier_probabilities_sum_and_known_values():
    cfg = yaml.safe_load((REPO / "registry" / "aesthetic_model.yaml").read_text())
    bands = cfg["tiers"]["bands"]
    for m, s in [(5.0, 0.5), (3.2, 0.9), (6.9, 0.3), (8.5, 1.5)]:
        p = T.tier_probabilities(m, s, bands)
        assert abs(sum(p.values()) - 1) < 1e-9
        assert all(v >= 0 for v in p.values())
    p = T.tier_probabilities(5.0, 0.5, bands)
    assert p["average"] == pytest.approx(T._phi(1.0) - T._phi(-1.0), abs=1e-9)        # 0.6827
    assert p["below_average"] == pytest.approx(p["above_average"], abs=1e-9)        # symmetric around 5
    p = T.tier_probabilities(9.0, 0.2, bands)
    assert p["above_range"] > 0.99                                                    # no extrapolated top tiers


def test_tier_display_kinds():
    cfg = yaml.safe_load((REPO / "registry" / "aesthetic_model.yaml").read_text())
    bands, rules = cfg["tiers"]["bands"], cfg["tiers"]["rules"]
    d = T.tier_display(T.tier_probabilities(5.0, 0.2, bands), (4.75, 5.25), bands, rules)
    assert d["kind"] == "single" and d["tier_ids"] == ["average"]
    d = T.tier_display(T.tier_probabilities(5.5, 0.3, bands), (5.1, 5.9), bands, rules)
    assert d["kind"] == "boundary" and d["tier_ids"] == ["average", "above_average"]
    d = T.tier_display(T.tier_probabilities(5.0, 0.8, bands), (3.97, 6.03), bands, rules)
    assert d["kind"] == "most_likely_with_range" and d["most_likely"] == "average"
    assert "indeterminate" not in d["text"].lower()                                  # D-011: never blanket indeterminate
    assert d["plausible_range"] == ["below_average", "average", "above_average"]


def test_display_and_percentile_caps():
    assert T.display_score(7.6)["beyond"] == "above" and T.display_score(7.6)["value"] == 7.0
    assert T.display_score(2.1)["beyond"] == "below" and T.display_score(2.1)["value"] == 3.0
    assert T.display_score(5.44)["value"] == 5.4
    ref = np.linspace(-2.5, 2.5, 50)
    assert T.reference_percentile(3.0, ref)["beyond"] == "above"
    assert T.reference_percentile(0.0, ref)["value"] == 50
    assert T.reference_percentile(-3.0, ref)["value"] == 2.0


# ---------------------------------------------------------------------------------------------- withheld cases
def test_unspecified_sex_withheld(reg):
    r = run(reg, sex="unspecified")
    assert r["overall"]["score"] is None and r["overall"]["withheld_reason"]
    assert "never inferred" in r["overall"]["withheld_reason"]
    assert r["frameworks"] == []


def test_no_landmarks_withheld(reg):
    inp = make_input()
    inp["landmarks"] = None
    r = assess(meas(), [inp], {"sex_presentation": "female", "_registry_dir": reg})
    assert r["overall"]["score"] is None and r["overall"]["withheld_reason"]


def test_profile_and_expression_withheld(reg):
    r = run(reg, yaw=45.0)
    assert r["overall"]["score"] is None and "frontal" in r["overall"]["withheld_reason"]
    r = run(reg, expr="eyes_closed")  # not a scored state
    assert r["overall"]["score"] is None


def test_validity_gate_withholds_unvalidated_mode(reg):
    r = run(reg, sex="male")                    # synthetic male geometry model: held-out r CI lower bound 0.05
    assert r["overall"]["score"] is None and "held-out validity" in r["overall"]["withheld_reason"]
    assert r["components"], "qualitative components still returned"
    r = run(reg, sex="male", emb=np.zeros(768))  # appearance mode is validated for male faces
    assert r["overall"]["score"] is not None


def test_empty_inputs_never_raise(reg):
    for inputs in ([], [{}], [{"face_detected": False}]):
        r = assess([], inputs, {"sex_presentation": "female", "_registry_dir": reg})
        assert r["overall"]["score"] is None


# ---------------------------------------------------------------------------------------------- scored output
def test_scored_output_contract(reg):
    r = run(reg)
    ov = r["overall"]
    assert r["status"] == "complete" and ov["withheld_reason"] is None
    assert T.DISPLAY_MIN <= ov["score"] <= T.DISPLAY_MAX
    assert ov["interval"][0] <= ov["score"] <= ov["interval"][1]
    fw = r["frameworks"][0]
    assert abs(sum(fw["tier_probabilities"].values()) - 1) < 1e-2
    assert fw["most_likely_tier"] in fw["tier_probabilities"]
    for k in ("components", "strengths", "weaker_points", "interactions", "explanation_trace", "sensitivity", "limitations"):
        assert k in r
    for w in r["weaker_points"]:
        assert w["category"] in ("anatomy", "grooming", "expression", "styling", "photography")
    # rater disagreement is reported separately and is NOT part of the panel-average interval
    band = ov["individual_rater_range"]
    assert band["q10"] < band["q90"]
    assert "model" in ov["uncertainty"]["components_sd"] and "rater" not in json.dumps(ov["uncertainty"]["components_sd"])
    json.dumps(r)                                                  # JSON-serialisable


def test_deterministic(reg):
    a = json.dumps(run(reg), sort_keys=True)
    b = json.dumps(run(reg), sort_keys=True)
    assert a == b


def test_no_measurements_robust_and_wider(reg):
    with_m = run(reg)
    no_m = run(reg, measurements=[])
    assert no_m["overall"]["score"] is not None
    w1 = with_m["overall"]["uncertainty"]["sd_total"]
    w2 = no_m["overall"]["uncertainty"]["sd_total"]
    assert w2 > w1                                                   # missing data widens, never shifts down
    assert no_m["overall"]["uncertainty"]["components_sd"]["missing_components"] > 0


def test_missing_measurement_not_unfavourable(reg):
    bad = run(reg, measurements=meas(lip=0.45))       # lip coefficient negative in the synthetic model -> penalised
    miss = run(reg, measurements=meas(lip=None))
    good = run(reg, measurements=meas(lip=0.35))      # reference mean -> zero contribution
    assert bad["overall"]["estimate_z"] < miss["overall"]["estimate_z"]
    assert miss["overall"]["estimate_z"] == pytest.approx(good["overall"]["estimate_z"], abs=0.02)


def test_monotonic_typicality(reg):
    P = synthetic_params()
    ref = np.asarray(P["shape"]["models"]["2d"]["mean_female"])
    base = canonical_landmarks()
    distorted = base.copy()
    # stretch the lower face (y below the nose) by 12 % -> more distinctive
    nose_y = base[4, 1]
    distorted[:, 1] = np.where(base[:, 1] > nose_y, nose_y + 1.12 * (base[:, 1] - nose_y), base[:, 1])
    zs = []
    for t in (0.0, 0.5, 1.0):
        L = (1 - t) * distorted + t * base          # t = 1 -> exactly the reference shape
        zs.append(run(reg, landmarks=L)["overall"]["estimate_z"])
    assert zs[0] < zs[1] < zs[2]
    assert S.typicality(base[S.SHAPE_IDX, :2], ref) < 1e-4


def _comp(r, cid):
    return next(c for c in r["components"] if c["id"] == cid)


def test_monotonic_skin_and_embedding(reg):
    sk = {"L_mid_sd": 1.0, "a_coarse_sd": 0.6, "b_coarse_sd": 0.8, "L_fine_sd": 0.5}
    P = synthetic_params()
    coef = np.asarray(P["appearance_model"]["coef"])
    e0 = np.zeros(768)
    lo = run(reg, emb=e0, skin={**sk, "L_mid_sd": 1.6})
    hi = run(reg, emb=e0, skin=sk)
    # skin is explanatory in appearance mode: it moves its component, never the score
    assert _comp(hi, "skin_evenness")["score"] > _comp(lo, "skin_evenness")["score"]
    assert _comp(hi, "skin_evenness")["weight"] == 0.0
    assert hi["overall"]["estimate_z"] == lo["overall"]["estimate_z"]
    zs = [run(reg, emb=e0 + t * coef / np.linalg.norm(coef) * 30, skin=sk)["overall"]["estimate_z"] for t in (-1, 0, 1)]
    assert zs[0] < zs[1] < zs[2]                                     # along the model direction -> higher
    assert hi["overall"]["model_mode"] == "appearance"


def test_wrong_embedding_model_ignored(reg):
    inp = make_input(emb=np.ones(768))
    inp["aesthetic_features"]["appearance_model"] = "some_other_model"
    r = assess(meas(), [inp], {"sex_presentation": "female", "_registry_dir": reg})
    assert r["overall"]["model_mode"] == "geometry"


def test_skin_tone_never_used(reg):
    sk = {"L_mid_sd": 1.0, "a_coarse_sd": 0.6, "b_coarse_sd": 0.8, "L_fine_sd": 0.5}
    a = run(reg, emb=np.zeros(768), skin={**sk, "audit_mean_L": 30.0})
    b = run(reg, emb=np.zeros(768), skin={**sk, "audit_mean_L": 80.0})
    assert a["overall"]["estimate_z"] == b["overall"]["estimate_z"]
    assert a["components"] == b["components"]


def test_smiling_widens_interval(reg):
    n = run(reg)
    s = run(reg, expr="smile")
    wn = n["overall"]["uncertainty"]["sd_total"]
    ws = s["overall"]["uncertainty"]["sd_total"]
    assert ws > wn
    assert any(w["category"] == "expression" for w in s["weaker_points"])


def test_photography_weaker_points(reg):
    iss = [{"id": "camera.close_distance", "severity": "major", "detection": "measured", "impact": "x"}]
    r = run(reg, issues=iss)
    assert any(w["category"] == "photography" and "camera.close_distance" in w["basis"] for w in r["weaker_points"])


def test_input_features_without_model(monkeypatch):
    from aesthetica.aesthetics import appearance as A

    class Img:
        rgb = np.full((900, 900, 3), 150, np.uint8)

    class Face:
        landmarks = canonical_landmarks(scale=20.0, cx=450, cy=450)

    monkeypatch.setattr(A, "available", lambda *a, **k: False)
    f = input_features(Img(), Face())
    assert f["embedding"] is None and any("not installed" in e for e in f["errors"])
    assert f["skin"] is not None and not any(k.startswith("audit_") for k in f["skin"])


def test_family_texts_cover_scored_families():
    for fam in ("typicality", "sex_typicality", "skin_evenness", "holistic_appearance"):
        assert fam in FAMILY_TEXT
    # D-015: adiposity / symmetry are never scored families
    assert not any(k in FAMILY_TEXT for k in ("adiposity_cues", "symmetry"))


# ---------------------------------------------------------------------------------------------- committed registry
@pytest.mark.skipif(not (REPO / "registry" / "aesthetic_model_params.json").exists(), reason="params not fitted")
def test_committed_registry_runs():
    cfg, P = load_model(str(REPO / "registry"))
    assert P is not None and cfg["score"]["scale_id"]
    for sex in ("female", "male"):
        r = assess(meas(), [make_input()], {"sex_presentation": sex, "_registry_dir": str(REPO / "registry")})
        assert r["overall"]["score"] is not None or r["overall"]["withheld_reason"]
        json.dumps(r)
    # appearance model dimension matches the embedding produced by aesthetics.appearance
    assert len(P["appearance_model"]["coef"]) == 768


def test_strengths_always_reported_and_honest(reg):
    # strongly distinctive shape -> every geometry component below the median; strengths still name the least
    # unfavourable component, framed as relative, never as praise
    base = canonical_landmarks()
    L = base.copy()
    nose_y = base[4, 1]
    L[:, 1] = np.where(base[:, 1] > nose_y, nose_y + 1.25 * (base[:, 1] - nose_y), base[:, 1])
    r = run(reg, landmarks=L, measurements=meas(lip=0.45))
    assert r["strengths"], "strengths must never be empty when components exist"
    s0 = r["strengths"][0]
    assert s0["rank"] == 1 and s0["evidence_class"] == 2 and s0["confidence"] in ("low", "moderate")
    if s0["contribution_points"] < 0.12:
        assert s0["relative_strength"] and "Relatively strongest" in s0["title"]
    comps_in_both = {s["component"] for s in r["strengths"]} & {w.get("component") for w in r["weaker_points"]}
    assert not comps_in_both
    good = run(reg)
    assert good["strengths"] and all(s["rank"] for s in good["strengths"])


def test_skin_not_attributed_to_person_under_noncomparable_photo(reg):
    sk = {"L_mid_sd": 2.0, "a_coarse_sd": 0.6, "b_coarse_sd": 0.8, "L_fine_sd": 0.5}     # very uneven
    ok = run(reg, emb=np.zeros(768), skin=sk)
    assert any(w.get("component") == "skin_evenness" and w["category"] == "grooming" for w in ok["weaker_points"])
    iss = [{"id": "light.harsh_side", "severity": "moderate", "detection": "measured"}]
    bad = run(reg, emb=np.zeros(768), skin=sk, issues=iss)
    sk_items = [w for w in bad["weaker_points"] if w.get("component") == "skin_evenness"]
    assert sk_items and all(w["category"] == "photography" for w in sk_items)
    assert not any(s.get("component") == "skin_evenness" for s in bad["strengths"])


def test_input_quality_widens_then_withholds(reg):
    e0 = np.zeros(768)
    sds = []
    for blur in (0.5, 0.8, 1.0):
        r = run(reg, emb=e0, metrics=qmetrics(blur=blur))
        assert r["overall"]["score"] is not None
        sds.append(r["overall"]["uncertainty"]["sd_total"])
    assert sds[0] < sds[1] < sds[2]                                   # worse evidence -> less certain
    r = run(reg, emb=e0, metrics=qmetrics(blur=3.0, jpeg_q=20.0))
    assert r["overall"]["score"] is None and "Photo quality too low" in r["overall"]["withheld_reason"]
    assert "blur" in r["overall"]["withheld_reason"] and "Retake" in r["overall"]["withheld_reason"]
    assert any(w["category"] == "photography" for w in r["weaker_points"])
    assert r["components"]                                             # qualitative output kept


def test_expression_explicit_in_basis(reg):
    r = run(reg, emb=np.zeros(768), expr="smile")
    assert "smiling" in r["overall"]["basis"].lower() or "smile" in r["overall"]["basis"].lower()
    assert r["overall"]["expression"]["smiling"] is True
    assert r["overall"]["uncertainty"]["components_sd"]["photo_conditions"] > 0


def test_exposure_normalisation_removes_global_gain():
    from aesthetica.aesthetics import appearance as A
    rng = np.random.default_rng(0)
    L = canonical_landmarks(scale=20.0, cx=450, cy=450)
    img = np.clip(rng.normal(150, 20, (900, 900, 3)), 0, 255).astype(np.uint8)
    lin = A._srgb_to_lin(img.astype(np.float64) / 255.0)
    dark = (np.round(A._lin_to_srgb(lin * 0.3) * 255)).astype(np.uint8)
    c1, g1 = A.exposure_normalise(A.aligned_crop(img, L), L)
    c2, g2 = A.exposure_normalise(A.aligned_crop(dark, L), L)
    assert g2 > 2.5 * g1                                                # darker input -> larger gain
    assert np.median(np.abs(c1.astype(int) - c2.astype(int))) <= 3       # same normalised crop up to quantisation


def test_region_positions_respect_attenuation_flags():
    """validation v3 LIMIT: not_graded measures must not get reference-percentile positions; 'widen' ones are low
    certainty and say they are approximate."""
    from aesthetica.aesthetics.assess import describe_regions
    P = {"norms": {"female": {"a": {"q": [1, 2, 3, 4, 5], "n": 50}, "b": {"q": [1, 2, 3, 4, 5], "n": 50},
                              "c": {"q": [1, 2, 3, 4, 5], "n": 50}}}}
    base = {"status": "measured", "reliability": "high", "unit": "ratio", "region": "nose"}
    meas = {"a": dict(base, id="a", name="A", value=3.0, attenuated=True, attenuation={"policy": "not_graded", "gain": 0.2}),
            "b": dict(base, id="b", name="B", value=3.0, attenuated=True, attenuation={"policy": "widen", "gain": 0.6}),
            "c": dict(base, id="c", name="C", value=3.0)}
    regs = describe_regions(meas, "female", P)
    obs = {o["basis_measurements"][0]: o for r in regs for o in r["observations"]}
    assert "a" not in obs
    assert obs["b"]["certainty"] == "low" and "Approximate" in obs["b"]["text"]
    assert obs["c"]["certainty"] == "high"
