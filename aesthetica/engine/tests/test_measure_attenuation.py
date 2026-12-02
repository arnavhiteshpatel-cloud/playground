"""Validation-v2 landmark gain: registry gain field, attenuated flags, interpretation widening, residual SD factors."""
from __future__ import annotations

import copy

import numpy as np
import pytest

from aesthetica.measure import annotate_attenuation, attenuation_info, compute_all, load_registry, merge_profile_measurements, result_to_dict
from aesthetica.measure.attenuation import interpretation_interval

from test_measure_compute import IMG, NEUTRAL, make_face

NOT_GRADED = {"bigonial_bizygomatic_ratio", "bitemporal_bizygomatic_ratio", "chin_height_proportion", "forehead_width_ratio",
              "jaw_contour_angle_frontal_deg", "lower_face_proportion", "nasal_height_proportion", "nasal_index",
              "nose_to_face_width_ratio", "nose_to_mouth_width_ratio", "nose_width_to_intercanthal_ratio"}
WIDEN = {"chin_contour_angle_deg", "chin_philtrum_ratio", "chin_width_ratio", "eye_aspect_ratio", "eye_width_to_intercanthal_ratio",
         "facial_index", "fwhr", "interbrow_distance_ratio", "intercanthal_index", "lip_fullness_ratio",
         "lower_third_lip_chin_ratio", "thirds_mid_to_lower_ratio"}


def _by(res):
    return {r.id: r for r in res}


def test_registry_gain_fields_match_validation_v2():
    doc = load_registry()
    g = {m["id"]: m["gain"] for m in doc["measurements"] if m.get("gain")}
    assert {k for k, v in g.items() if v["policy"] == "not_graded"} == NOT_GRADED
    assert {k for k, v in g.items() if v["policy"] == "widen"} == WIDEN
    for k, v in g.items():
        assert v["source"].startswith("validation/results/engine_validation_v2")
        lo, hi = v["ci95"]
        assert lo <= v["value"] <= hi and v["n"] >= 10
        if v["policy"] == "not_graded":
            assert v["value"] < 0.45
        if v["policy"] == "widen":
            assert 0.45 <= v["value"] < 0.85 and v["population_center"]["value"] is not None
    assert g["nasal_index"]["value"] == pytest.approx(0.2877, abs=1e-3)       # v2 table: 0.29
    assert g["fwhr"]["value"] == pytest.approx(0.8437, abs=1e-3)              # v2 table: 0.84
    res = doc["conventions"]["landmark_sd_inflation"]["residual_v2"]
    assert res["factors"] == {"brows": 1.15, "face_oval": 1.05, "face_oval_noncore": 1.24}
    assert 234 in res["face_oval_noncore_indices"] and 152 not in res["face_oval_noncore_indices"]


def test_compute_all_flags_attenuated_measures():
    res = _by(compute_all(IMG, make_face(K=6, blend=NEUTRAL), None, None, None))
    for mid in NOT_GRADED:
        r = res[mid]
        assert r.attenuated and r.attenuation["policy"] == "not_graded" and r.role == "descriptive"
        assert r.attenuation["interpretation_ci95"] is None
        assert any("Not graded" in x for x in r.reasons)
    for mid in WIDEN:
        r = res[mid]
        assert r.attenuated and r.attenuation["policy"] == "widen"
        if r.value is not None and r.ci95:
            lo, hi = r.attenuation["interpretation_ci95"]
            assert lo <= r.ci95[0] and hi >= r.ci95[1]                    # never narrower than ci95
            assert r.value == res[mid].value                               # value not rescaled
    for mid in ("eye_separation_ratio", "midface_ratio", "canthal_tilt_deg"):
        assert not res[mid].attenuated and res[mid].attenuation is None
    d = result_to_dict(res["nasal_index"])
    assert d["attenuated"] is True and d["attenuation"]["policy"] == "not_graded"


def test_interpretation_interval_widens_away_from_population_centre():
    # above the centre: upper end pushed up by 1/g_lo, lower end kept
    assert interpretation_interval(1.2, [1.1, 1.3], 1.0, 0.5) == pytest.approx([1.1, 1.6])
    # straddling the centre: both ends pushed outward
    assert interpretation_interval(1.0, [0.9, 1.1], 1.0, 0.5) == pytest.approx([0.8, 1.2])
    # below the centre
    assert interpretation_interval(0.8, [0.7, 0.9], 1.0, 0.5) == pytest.approx([0.4, 0.9])
    assert interpretation_interval(None, None, 1.0, 0.5) is None


def test_annotate_is_idempotent_and_works_on_dicts_and_after_fusion_like_rebuild():
    r = _by(compute_all(IMG, make_face(blend=NEUTRAL), None, None, None))["facial_index"]
    d = result_to_dict(r)
    d.pop("attenuated"), d.pop("attenuation")                 # e.g. a result rebuilt by fusion
    d["reasons"] = [x for x in d["reasons"] if not x.startswith("Attenuated")]
    annotate_attenuation([d])
    annotate_attenuation(d)
    assert d["attenuated"] and sum(x.startswith("Attenuated") for x in d["reasons"]) == 1
    assert attenuation_info("facial_index")["policy"] == "widen" and attenuation_info("canthal_tilt_deg") is None


def test_profile_merge_keeps_flags():
    res = compute_all(IMG, make_face(blend=NEUTRAL), None, None, None)
    dicts = [result_to_dict(r) for r in res]
    for x in dicts:
        x.pop("attenuated", None), x.pop("attenuation", None)
    out = merge_profile_measurements(dicts, [])
    assert {m["id"]: m for m in out}["nasal_index"]["attenuated"] is True


def test_residual_sd_factors_applied_once():
    base = make_face(K=8, noise=0.8, blend=NEUTRAL)
    core = copy.deepcopy(base)
    core.meta = {"landmark_sd_inflation": {"applied_to_samples": True, "source": "core VAL-v1"}}
    core_v2 = copy.deepcopy(core)
    core_v2.meta["landmark_sd_inflation"]["residual_v2_applied"] = True
    a = _by(compute_all(IMG, core, None, None, None))
    b = _by(compute_all(IMG, core_v2, None, None, None))
    # brow measure: wider with the residual factor (x1.15 on brow landmarks), never more than that
    r1, r2 = a["brow_slope_deg"].sd, b["brow_slope_deg"].sd
    assert r1 is not None and r2 is not None and r2 < r1 <= 1.15 * r2 * (1 + 1e-9)
    # jaw (non-core face-oval, x1.24) widened more than brows; lip-only measure unaffected
    assert a["bigonial_bizygomatic_ratio"].sd > 1.15 * b["bigonial_bizygomatic_ratio"].sd
    assert a["lip_height_ratio"].sd == pytest.approx(b["lip_height_ratio"].sd, rel=1e-4)   # only via roll alignment
