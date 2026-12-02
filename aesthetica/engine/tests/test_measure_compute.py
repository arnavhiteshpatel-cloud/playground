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


def test_absolute_measures_use_iris_scale_and_are_estimated():
    res = by_id(compute_all(IMG, make_face(K=8, blend=NEUTRAL), None, None, None))
    r = res["mouth_width_mm"]
    assert r.status == "estimated"
    assert any("iris" in x for x in r.reasons)
    # closed eyes -> no iris scale -> not measurable
    res2 = by_id(compute_all(IMG, make_face(K=8, blend={**NEUTRAL, "eyeBlinkLeft": 0.9, "eyeBlinkRight": 0.9}), None, None, None))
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


def test_view_gating_and_normalized_frames():
    L = canonical_face()
    # simulate a strongly yawed raw view by compressing the subject's left half and giving depth asymmetry
    Y = L.copy()
    Y[:, 0] = 500 + (Y[:, 0] - 500) * np.where(Y[:, 0] > 500, 0.55, 0.95)
    Y[:, 2] += (Y[:, 0] - 500) * 0.8
    face = make_face(K=6, landmarks=Y, blend=NEUTRAL)
    pose = {"yaw": 35.0, "pitch": 0.0, "roll": 0.0, "view_class": "oblique"}
    raw = by_id(compute_all(IMG, face, pose, None, None))
    assert raw["intercanthal_index"].status == "not_measurable"   # frontal measurement, oblique view, no correction
    # unvalidated frontalisation -> estimated + low
    nf = NormalizedFace(landmarks_frontal=L, samples=np.stack([L] * 4), scale_known=False, units="ipd", method="test", validated=False)
    est = by_id(compute_all(IMG, face, pose, nf, None))
    assert est["intercanthal_index"].status == "estimated" and est["intercanthal_index"].reliability == "low"
    # validated frontalisation -> corrected
    nf2 = copy.copy(nf)
    nf2.validated = True
    cor = by_id(compute_all(IMG, face, pose, nf2, None))
    assert cor["intercanthal_index"].status == "corrected"
    assert cor["facial_asymmetry_index"].value == pytest.approx(0.0, abs=1e-6)   # mirrored canonical in normalised frame
    assert any(p["method"] == "normalized" and p["weight"] == 1.0 for p in cor["intercanthal_index"].per_input)


def test_profile_measures_are_estimated_low():
    res = by_id(compute_all(IMG, make_face(K=6, blend=NEUTRAL), None, None, None))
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
