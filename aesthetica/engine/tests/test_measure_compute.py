"""compute_all tests (Team 3): graceful degradation, uncertainty propagation and validity gating."""
from __future__ import annotations

import copy

import numpy as np
import pytest

from aesthetica.measure import compute_all, measurement_specs
from aesthetica.types import FaceObservation, ImageInput, NormalizedFace, QualityIssue

from test_measure_formulas import canonical_face, place

STATUSES = {"measured", "corrected", "estimated", "not_measurable"}
RELIAB = {"high", "moderate", "low", "unavailable"}


def make_face(K=0, noise=0.6, blend=None, seed=0, landmarks=None):
    L = canonical_face() if landmarks is None else landmarks
    rng = np.random.default_rng(seed)
    if K:
        S = np.stack([L + np.concatenate([rng.normal(0, noise, (478, 2)), np.zeros((478, 1))], axis=1) for _ in range(K)])
    else:
        S = L[None].copy()
    return FaceObservation(input_id="t0", face_index=0, n_faces_in_image=1, bbox=(0, 0, 1000, 1000), landmarks=L,
                           landmark_sd=np.full((478, 2), np.nan), landmark_samples=S, visibility=None,
                           blendshapes=dict(blend or {}), mp_transform=np.eye(4))


IMG = ImageInput(input_id="t0", kind="image", source_path="synthetic", rgb=np.zeros((1200, 1000, 3), np.uint8))
NEUTRAL = {"eyeBlinkLeft": 0.05, "eyeBlinkRight": 0.05, "jawOpen": 0.01, "mouthSmileLeft": 0.0, "mouthSmileRight": 0.0}


def by_id(results):
    return {r.id: r for r in results}


def test_standalone_raw_face_only_graceful():
    res = compute_all(IMG, make_face(), None, None, None)
    assert len(res) == len(measurement_specs())
    for r in res:
        assert r.status in STATUSES and r.reliability in RELIAB
        if r.status == "not_measurable":
            assert r.value is None and r.sd is None and r.reasons, r.id
        else:
            assert np.isfinite(r.value), r.id
    R = by_id(res)
    assert R["intercanthal_index"].status == "measured"
    # missing inputs -> not_measurable, never imputed
    assert R["upper_third_proportion"].status == "not_measurable"
    assert R["shape_typicality_distance"].status == "not_measurable"
    assert R["skin_texture_index"].status == "not_measurable"
    # without TTA samples precision is unknown -> reliability capped at moderate
    assert R["intercanthal_index"].sd is None and R["intercanthal_index"].reliability in ("moderate", "low")


def test_no_face_all_not_measurable():
    res = compute_all(IMG, None, None, None, None)
    assert all(r.status == "not_measurable" and r.reliability == "unavailable" for r in res)


def test_uncertainty_from_samples():
    res = by_id(compute_all(IMG, make_face(K=16, noise=0.8, blend=NEUTRAL), None, None, None))
    r = res["intercanthal_index"]
    assert r.sd is not None and r.sd > 0
    lo, hi = r.ci95
    assert lo < r.value < hi
    # asymmetry CI is clipped at zero (unsigned index)
    a = res["facial_asymmetry_index"]
    assert a.ci95[0] >= 0.0


def test_absolute_measures_withheld_until_iris_scale_validated():
    # validation v1: iris metric scale DISABLED -> mm values are not_measurable, estimate kept in per_input only
    res = by_id(compute_all(IMG, make_face(K=8, blend=NEUTRAL), None, None, None))
    r = res["mouth_width_mm"]
    assert r.status == "not_measurable" and r.value is None
    withheld = [p for p in r.per_input if p["value"] is not None]
    assert withheld and withheld[0]["weight"] == 0.0 and "withheld" in withheld[0]["excluded_reason"]
    # a scale flagged validated by the core re-enables absolute values (status estimated)
    pose = {"yaw": 0.0, "pitch": 0.0, "roll": 0.0, "view_class": "frontal", "f35_source": "prior",
            "meta": {"iris_scale": {"validated": True}}}
    res_v = by_id(compute_all(IMG, make_face(K=8, blend=NEUTRAL), pose, None, None))
    assert res_v["mouth_width_mm"].status == "estimated"
    assert any("1.062" in x for x in res_v["mouth_width_mm"].reasons)   # MediaPipe iris bias corrected
    assert res_v["mouth_width_mm"].value == pytest.approx(withheld[0]["value"], rel=1e-9)
    # closed eyes -> no iris scale at all
    res2 = by_id(compute_all(IMG, make_face(K=8, blend={**NEUTRAL, "eyeBlinkLeft": 0.9, "eyeBlinkRight": 0.9}), pose, None, None))
    assert res2["mouth_width_mm"].status == "not_measurable"
    assert res2["nose_to_mouth_width_ratio"].status != "not_measurable"   # ratio needs no scale
    assert res2["intercanthal_index"].status == "not_measurable"         # canthi invalid with closed eyes


def test_expression_gating():
    res = by_id(compute_all(IMG, make_face(K=8, blend={**NEUTRAL, "jawOpen": 0.5}), None, None, None))
    assert res["lip_height_ratio"].status == "not_measurable"
    assert any("jawOpen" in x for x in res["lip_height_ratio"].reasons)
    assert res["intercanthal_index"].status != "not_measurable"
    smile = by_id(compute_all(IMG, make_face(K=8, blend={**NEUTRAL, "mouthSmileLeft": 0.8, "mouthSmileRight": 0.8}), None, None, None))
    assert smile["smile_width_ratio"].status != "not_measurable"
    assert smile["mouth_width_mm"].status == "not_measurable"
    neutral = by_id(compute_all(IMG, make_face(K=8, blend=NEUTRAL), None, None, None))
    assert neutral["smile_width_ratio"].status == "not_measurable"


def test_quality_issue_gating():
    q = {"issues": [QualityIssue(id="q1", type="occlusion.glasses", severity="major", detection="reliable_detection",
                                 evidence={}, affected_regions=["eyes", "brows"], affected_measurements=[])],
         "region_reliability": {}, "metrics": {}}
    res = by_id(compute_all(IMG, make_face(K=8, blend=NEUTRAL), None, None, q))
    assert res["canthal_tilt_deg"].status == "not_measurable"            # occlusion sensitivity high
    assert res["nose_to_mouth_width_ratio"].status != "not_measurable"   # unrelated region
    q2 = {"issues": [QualityIssue(id="q2", type="integrity.edited", severity="critical", detection="measured",
                                  evidence={}, affected_regions=[], affected_measurements=["all"])]}
    res2 = by_id(compute_all(IMG, make_face(K=8, blend=NEUTRAL), None, None, q2))
    assert res2["intercanthal_index"].status == "not_measurable"
    q3 = {"issues": [QualityIssue(id="q3", type="pose.yaw", severity="moderate", detection="suspected",
                                  evidence={}, affected_regions=[], affected_measurements=["frontal_horizontal_ratio"])]}
    res3 = by_id(compute_all(IMG, make_face(K=8, blend=NEUTRAL), None, None, q3))
    assert res3["nose_to_mouth_width_ratio"].status == "measured"       # suspected moderate -> at most a cap


def test_region_reliability_gating():
    q = {"issues": [], "region_reliability": {"nose": {"score": 0.0, "label": "unusable", "reasons": ["hand over nose"]},
                                              "lips": {"score": 0.3, "label": "low", "reasons": ["shadow"]}}}
    res = by_id(compute_all(IMG, make_face(K=8, blend=NEUTRAL), None, None, q))
    assert res["nasal_index"].status == "not_measurable"
    assert res["lip_height_ratio"].reliability in ("low",)
    assert res["intercanthal_index"].status == "measured"


def test_low_resolution_gating():
    small = canonical_face(scale=1.0)   # outer-eye distance ~ a few px
    res = by_id(compute_all(IMG, make_face(landmarks=small, blend=NEUTRAL), None, None, None))
    assert res["intercanthal_index"].status == "not_measurable"
    assert any("resolution" in x for x in res["intercanthal_index"].reasons)


def _yawed_face():
    L = canonical_face()
    Y = L.copy()
    Y[:, 0] = 500 + (Y[:, 0] - 500) * np.where(Y[:, 0] > 500, 0.55, 0.95)
    Y[:, 2] += (Y[:, 0] - 500) * 0.8
    return L, make_face(K=6, landmarks=Y, blend=NEUTRAL)


def _nf(L, inside=None, validated=False, **env):
    meta = {} if inside is None else {"validated_envelope": {"inside": inside, "reasons": [] if inside else ["test: outside"], **env}}
    return NormalizedFace(landmarks_frontal=L, samples=np.stack([L] * 4), scale_known=False, units="ipd", method="test",
                          validated=validated, meta=meta)


EXIF_POSE = {"yaw": 35.0, "pitch": 0.0, "roll": 0.0, "view_class": "oblique", "f35_source": "exif",
             "distance_m": {"est": 1.0, "method": "iris+exif"}, "meta": {}}


def test_view_gating_and_normalization_policy():
    L, face = _yawed_face()
    noexif = {**EXIF_POSE, "f35_source": "prior", "distance_m": {"est": 0.5}}
    raw = by_id(compute_all(IMG, face, noexif, None, None))
    assert raw["chin_height_proportion"].status == "not_measurable"   # frontal measurement, oblique view, no correction
    # enabled measurement, inside the core envelope, trusted EXIF -> corrected
    cor = by_id(compute_all(IMG, face, EXIF_POSE, _nf(L, inside=True), None))
    assert cor["chin_height_proportion"].status == "corrected"
    assert any(p["method"] == "normalized" and p["weight"] == 1.0 for p in cor["chin_height_proportion"].per_input)
    assert cor["facial_asymmetry_index"].value == pytest.approx(0.0, abs=1e-6)   # mirrored canonical in the normalised frame
    # same but without trusted EXIF -> labelled fallback (estimated, low)
    fb = by_id(compute_all(IMG, face, noexif, _nf(L, inside=True), None))
    assert fb["chin_height_proportion"].status == "estimated" and fb["chin_height_proportion"].reliability == "low"
    # outside the envelope -> not corrected
    out = by_id(compute_all(IMG, face, EXIF_POSE, _nf(L, inside=False), None))
    assert out["chin_height_proportion"].status != "corrected"
    # no envelope from the core and not validated -> not corrected
    leg = by_id(compute_all(IMG, face, EXIF_POSE, _nf(L), None))
    assert leg["chin_height_proportion"].status != "corrected"
    # disabled measurement (normalisation makes it worse) -> never from normalised landmarks, no fallback
    assert cor["intercanthal_index"].status == "not_measurable"
    assert any("disabled" in x for x in cor["intercanthal_index"].reasons)
    # envelope saying EXIF is not trusted overrides the pose
    env_untrusted = by_id(compute_all(IMG, face, EXIF_POSE, _nf(L, inside=True, exif_trusted=False), None))
    assert env_untrusted["chin_height_proportion"].status != "corrected"


def test_outline_width_policy_needs_trusted_exif_and_short_distance():
    L = canonical_face()
    face = make_face(K=6, landmarks=L, blend=NEUTRAL)
    frontal = {"yaw": 0.0, "pitch": 0.0, "roll": 0.0, "view_class": "frontal", "f35_source": "exif", "meta": {}}
    near = by_id(compute_all(IMG, face, {**frontal, "distance_m": {"est": 0.55}}, _nf(L, inside=True), None))
    assert near["facial_index"].status == "corrected"
    far = by_id(compute_all(IMG, face, {**frontal, "distance_m": {"est": 1.2}}, _nf(L, inside=True), None))
    assert far["facial_index"].status == "measured"                      # raw 2D kept at >= 0.7 m
    assert any(p["method"] == "normalized" and p["weight"] == 0.0 for p in far["facial_index"].per_input)
    stale = by_id(compute_all(IMG, face, {**frontal, "distance_m": {"est": 0.55}, "meta": {"exif_stale": True}}, _nf(L, inside=True), None))
    assert stale["facial_index"].status == "measured"                    # stale EXIF -> no width normalisation
    # interior measurement at selfie distance: corrected but widened interval and reliability <= moderate
    selfie = by_id(compute_all(IMG, face, {**frontal, "distance_m": {"est": 0.3}}, _nf(L, inside=True), None))
    r = selfie["chin_height_proportion"]
    assert r.status == "corrected" and r.reliability in ("moderate", "low")
    assert any("selfie-distance" in x for x in r.reasons) and r.sd > 0


def test_sd_inflation_applied_once():
    face = make_face(K=12, noise=0.8, blend=NEUTRAL)
    base = by_id(compute_all(IMG, face, None, None, None))["intercanthal_index"].sd
    face2 = make_face(K=12, noise=0.8, blend=NEUTRAL)
    face2.meta = {"landmark_sd_inflation": {"applied_to_samples": True}}
    core = by_id(compute_all(IMG, face2, None, None, None))["intercanthal_index"]
    assert core.sd < base                                  # core-inflated samples are not re-inflated
    assert any("not re-inflated" in x for x in core.reasons)
    assert base / core.sd > 2.0                            # eyes region factor ~3.2


def test_smile_gating_from_london_drift():
    smile = by_id(compute_all(IMG, make_face(K=4, blend={**NEUTRAL, "mouthSmileLeft": 0.6, "mouthSmileRight": 0.6}), None, None, None))
    for mid in ("nasal_index", "nose_to_face_width_ratio", "gonion_vertical_position", "nose_to_mouth_width_ratio"):
        assert smile[mid].status == "not_measurable", mid


def test_profile_measures_are_estimated_low():
    res = by_id(compute_all(IMG, make_face(K=6, blend=NEUTRAL), None, None, None))
    assert res["nasolabial_angle_deg"].per_input
    r = res["nasolabial_angle_deg"]
    assert r.status == "estimated" and r.reliability == "low"


def test_visibility_gating():
    face = make_face(K=6, blend=NEUTRAL)
    vis = np.ones(478)
    vis[[61, 291]] = 0.1     # mouth corners hidden
    face.visibility = vis
    res = by_id(compute_all(IMG, face, None, None, None))
    assert res["nose_to_mouth_width_ratio"].status == "not_measurable"
    assert res["intercanthal_index"].status == "measured"


def test_quality_metric_passthrough_nested():
    q = {"issues": [], "metrics": {"skin": {"detection": "measured", "values": {"texture_index": 0.42}}}}
    res = by_id(compute_all(IMG, make_face(blend=NEUTRAL), None, None, q))
    assert res["skin_texture_index"].value == pytest.approx(0.42)


def test_hairline_from_quality_metrics():
    L = canonical_face()
    q = {"issues": [], "metrics": {"hairline.trichion_px": [500.0, 380.0]}}
    res = by_id(compute_all(IMG, make_face(K=4, landmarks=L, blend=NEUTRAL), None, None, q))
    assert res["upper_third_proportion"].status == "measured"
    assert 0.1 < res["upper_third_proportion"].value < 0.6
