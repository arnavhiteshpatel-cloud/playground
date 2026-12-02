"""Profile (lateral-view) integration tests (Team 3): registry entries for aesthetica.profile ids, preference of
true-profile values over frontal MediaPipe-depth estimates (merge + fusion), registry reliability caps."""
from __future__ import annotations

import numpy as np
import pytest

from aesthetica.measure import compute_all, load_registry, merge_profile_measurements, profile_fusion_input
from aesthetica.types import MeasurementResult

from test_measure_compute import IMG, NEUTRAL, make_face

NEW = ["total_facial_convexity_angle_deg", "e_line_upper_lip_ratio", "e_line_lower_lip_ratio", "s_line_upper_lip_ratio",
       "s_line_lower_lip_ratio", "s_line_upper_lip_mm", "s_line_lower_lip_mm", "chin_projection_zero_meridian_ratio",
       "chin_projection_sn_vertical_ratio", "nasal_dorsum_convexity_ratio", "nasal_tip_projection_sn_ratio",
       "lower_face_throat_angle_deg", "lower_vertical_height_depth_ratio", "forehead_inclination_deg"]


def prof(mid, value, sd=0.5, rel="high", status="measured", iid="side1"):
    return MeasurementResult(id=mid, name=mid, region="profile", value=value, unit="deg", sd=sd, ci95=(value - 1, value + 1),
                             status=status, reliability=rel, reasons=["profile"],
                             per_input=[{"input_id": iid, "value": value, "sd": sd, "method": "profile_silhouette", "weight": 1.0,
                                         "excluded_reason": None, "registry_id": True}], role="descriptive")


def by_id(xs):
    return {m.id: m for m in xs}


def test_registry_has_profile_entries():
    ms = {m["id"]: m for m in load_registry()["measurements"]}
    for mid in NEW:
        m = ms[mid]
        assert m["view"] == "profile" and m["compute"] == "profile_silhouette_only"
        assert m["preferred_source"]["method"] == "profile_silhouette"
        assert m["role"] == "descriptive"
        assert m["aesthetic_association_evidence"]["class"] in (1, 2, 3)
        assert m["expected_measurement_error"]["profile_v1"]["nominal_render"] or mid.startswith(("s_line_upper_lip_mm", "s_line_lower_lip_mm", "chin_proj"))
    # same quantity in two forms shares a redundancy group (no double counting)
    assert ms["e_line_upper_lip_ratio"]["redundancy_group"] == ms["e_line_upper_lip_mm"]["redundancy_group"]
    assert ms["nasal_tip_projection_sn_ratio"]["redundancy_group"] == ms["nasal_tip_projection_ratio"]["redundancy_group"]
    assert ms["cervicomental_angle"]["profile_reliability_cap"]["cap"] == "low"
    assert ms["nasolabial_angle_deg"]["preferred_source"]["method"] == "profile_silhouette"
    assert ms["lower_face_proportion"]["preferred_source"]["method"] == "frontal"


def test_frontal_compute_all_reports_profile_only_ids_not_measurable():
    res = by_id(compute_all(IMG, make_face(K=4, blend=NEUTRAL), None, None, None))
    for mid in NEW + ["cervicomental_angle"]:
        assert res[mid].status == "not_measurable"
        assert any("lateral" in r for r in res[mid].reasons)


def test_profile_value_preferred_over_frontal_estimate():
    front = compute_all(IMG, make_face(K=4, blend=NEUTRAL), None, None, None)
    f = by_id(front)["nasolabial_angle_deg"]
    assert f.status == "estimated"
    merged = by_id(merge_profile_measurements(front, [prof("nasolabial_angle_deg", 101.0)]))
    m = merged["nasolabial_angle_deg"]
    assert m.value == 101.0 and m.status == "measured"
    assert any(e["method"] != "profile_silhouette" and e["weight"] == 0.0 and "superseded" in e["excluded_reason"] for e in m.per_input)
    # profile-only id appears from the lateral photo
    merged2 = by_id(merge_profile_measurements(front, [prof("e_line_upper_lip_ratio", -6.0)]))
    assert merged2["e_line_upper_lip_ratio"].value == -6.0


def test_frontal_preferred_for_shared_vertical_proportions():
    front = compute_all(IMG, make_face(K=4, blend=NEUTRAL), None, None, None)
    fval = by_id(front)["lower_face_proportion"].value
    m = by_id(merge_profile_measurements(front, [prof("lower_face_proportion", 0.70)]))["lower_face_proportion"]
    assert m.value == pytest.approx(fval)
    assert any(e["method"] == "profile_silhouette" and e["weight"] == 0.0 for e in m.per_input)
    # without a frontal value the lateral value is used, with a definition note
    m2 = by_id(merge_profile_measurements([], [prof("lower_face_proportion", 0.70)]))["lower_face_proportion"]
    assert m2.value == 0.70 and any("differs" in r for r in m2.reasons)


def test_registry_caps_and_best_of_two_profiles():
    out = by_id(merge_profile_measurements([], [prof("cervicomental_angle", 120.0, rel="high")]))
    assert out["cervicomental_angle"].reliability == "low"
    out = by_id(merge_profile_measurements([], [prof("nasofrontal_angle_deg", 140.0, rel="high", iid="p1")],
                                           context={"p1": {"distance_m": 0.4}}))
    assert out["nasofrontal_angle_deg"].reliability == "low"
    two = by_id(merge_profile_measurements([], [prof("nasomental_angle_deg", 130.0, sd=2.0, rel="moderate", iid="L"),
                                                prof("nasomental_angle_deg", 132.0, sd=0.5, rel="high", iid="R")]))
    m = two["nasomental_angle_deg"]
    assert m.value == 132.0 and any(e["input_id"] == "L" and e["weight"] == 0.0 for e in m.per_input)


def test_fusion_ranks_lateral_photo_first_for_profile_ids():
    fusion = pytest.importorskip("aesthetica.fusion")
    face = make_face(K=4, blend=NEUTRAL)
    front = compute_all(IMG, face, None, None, None)
    frontal_rec = {"input_id": "front", "measurements": front, "face": face,
                   "pose": {"yaw": 0.0, "pitch": 0.0, "roll": 0.0, "view_class": "frontal"}, "normalized": None, "quality": None,
                   "kind": "image", "summary": {}}
    lat = profile_fusion_input("side", [prof("nasolabial_angle_deg", 101.0, iid="side"), prof("lower_face_proportion", 0.70, iid="side")])
    fused, _ = fusion.fuse_with_report([frontal_rec, lat])
    F = by_id(fused)
    assert F["nasolabial_angle_deg"].value == pytest.approx(101.0)
    assert F["lower_face_proportion"].value == pytest.approx(by_id(front)["lower_face_proportion"].value)
