"""Tests for aesthetica.recommend: observation mapping, uncertainty propagation, design-rule enforcement
(opt-ins, well-being override, cultural constraints, no sex inference, no weight advice from photos, educational
separation), prioritisation, contradiction resolution and personalisation. Synthetic inputs only."""
from __future__ import annotations

import copy
import json
import re

import pytest
import yaml

from aesthetica import guidance, recommend
from aesthetica.paths import registry_dir, repo_root
from aesthetica.recommend import engine as eng
from aesthetica.recommend.observe import Obs, compute
from aesthetica.recommend.text import BANNED

REQUIRED = ("rule_id", "title", "domain", "category", "priority_tier", "observation_basis", "proposed_change",
            "rationale", "evidence", "limitations", "cost", "effort", "maintenance", "reversibility", "risks",
            "confidence", "steps", "stylist_script", "section", "visible", "rank")


def R():
    return recommend.load_registries()


def meas(mid, value, sd, reliability="moderate", status="measured", iid="img0"):
    return {"id": mid, "name": mid, "value": value, "sd": sd, "unit": "ratio", "status": status,
            "reliability": reliability, "ci95": [value - 1.96 * sd, value + 1.96 * sd] if value is not None else None,
            "reasons": [],
            "per_input": [{"input_id": iid, "value": value, "sd": sd, "method": "raw2d", "weight": 1.0}]}


def inp(iid="img0", dist=2.0, yaw=0.0, pitch=0.0, issues=(), metrics=None, exif_f35=77):
    m = {"lighting": {"detection": "measured", "values": {"elevation_deg": 10.0, "lr_asymmetry_stops": 0.1,
                                                          "tb_asymmetry_stops": 0.2, "shading_contrast_stops": 1.5,
                                                          "specular_fraction": 0.0, "cast_method": "sclera"}},
         "exposure": {"detection": "measured", "values": {"skin_L_median": 60.0, "skin_clip_high_frac": 0.0}},
         "resolution": {"detection": "measured", "values": {"iod_px": 250.0, "face_height_px": 900.0}},
         "expression": {"detection": "reliable_detection", "values": {"scores": {"smile": 0.0, "squint": 0.1}}},
         "occlusion": {"detection": "reliable_detection",
                       "values": {"hair_cov_multiclass": {"forehead": 0.0, "hairline_band": 0.5, "brow_r": 0.0, "brow_l": 0.0,
                                                          "eye_r": 0.0, "eye_l": 0.0, "temple_r": 0.1, "temple_l": 0.1},
                                  "hair_cov_hairseg": {"forehead": 0.0, "hairline_band": 0.5, "brow_r": 0.0, "brow_l": 0.0,
                                                       "eye_r": 0.0, "eye_l": 0.0, "temple_r": 0.1, "temple_l": 0.1},
                                  "facial_hair_coverage": {"jaw_zone": 0.02, "chin": 0.02, "upper_lip": 0.02, "jawline_band": 0.02}}},
         "sharpness": {"detection": "measured", "values": {"sigma_excess_canon_px": 0.0}}}
    m.update(metrics or {})
    return {"input_id": iid, "kind": "image", "face_detected": True, "width": 3000, "height": 4000,
            "exif": {"focal_35mm": exif_f35, "flash_fired": False},
            "pose": {"yaw": yaw, "pitch": pitch, "roll": 0.0, "sd": [2.0, 2.0, 1.0], "view_yaw": yaw, "view_pitch": pitch},
            "camera": {"f35": exif_f35, "f35_source": "exif" if exif_f35 else "prior",
                       "distance_m": {"est": dist, "lo": dist * 0.9, "hi": dist * 1.1, "log_sd": 0.05, "method": "iris+exif"}},
            "expression": {"state": "neutral", "blendshapes_top": {"eyeBlinkLeft": 0.1}},
            "quality": {"issues": list(issues), "metrics": m}, "region_reliability": {}, "selected": True,
            "landmarks": None}


def explain(measurements=(), inputs=(), prefs=None, sex="unspecified", assessment=None):
    return recommend.explain(list(measurements), [], assessment, {"sex_presentation": sex, "user_prefs": prefs or {}},
                             list(inputs))


def ids(ex, section=None):
    return [r["rule_id"] for r in ex["recommendations"] if section is None or r["section"] == section]


# ------------------------------------------------------------------------------------------------ mapping file
def test_mapping_covers_vocabulary_with_valid_levels():
    voc, mp = R()["vocab"], R()["mapping"]["keys"]
    assert set(voc) == set(mp)
    for k, spec in mp.items():
        vals = [str(v) for v in voc[k]["values"]]
        for lv in spec.get("levels") or []:
            assert lv in vals, (k, lv)
        for f in ("present", "absent"):
            if f in spec:
                assert str(spec[f]) in vals, (k, spec[f])
        assert spec["status"] in ("implemented", "implemented_proxy", "pending_upstream", "user_input", "unmappable",
                                  "display_only")
        if spec["status"] in ("implemented", "implemented_proxy"):
            assert spec.get("provenance") or spec.get("note"), k


def test_cutpoints_match_real_calibration():
    """Structure cutpoints are the 10th/90th percentiles of real 3DSK faces (calibration set; London = verification),
    as stored by `python -m aesthetica.recommend.calibrate --write` (reviewer F-05: not quartiles)."""
    from aesthetica.recommend.calibrate import CAL_PATH
    if not CAL_PATH.exists():
        pytest.skip("no calibration file")
    cal = json.loads(CAL_PATH.read_text())
    assert cal["quantiles"] == [10, 90]
    mk = R()["mapping"]["keys"]
    n = 0
    for k, c in cal["keys"].items():
        if c.get("cutpoints"):
            assert mk[k]["cutpoints"] == pytest.approx(c["cutpoints"]), k
            assert "real-calibration" in mk[k]["provenance"]
            n += 1
    assert n >= 4


def test_no_key_infers_sex_weight_or_ethnicity():
    mp = R()["mapping"]["keys"]
    used = {s.get("measurement") for s in mp.values()}
    assert "shape_dimorphism_index" not in used and "shape_typicality_distance" not in used
    assert mp["sex_presentation"]["method"] == "option"
    assert mp["user.weight_goal_opt_in"]["status"] == "user_input"
    assert mp["eyes.upper_lid_show"]["status"] == "user_input"        # fairness: self-described only


# ------------------------------------------------------------------------------------------------ never fire on unknown
def test_nothing_fires_without_data_or_answers():
    ex = explain()
    assert ex["recommendations"] == []
    assert ex["counts"]["observations"]["confident"] <= 6     # only defaults (makeup none, procedures none, sex...)


def test_user_answer_rule_is_personalised():
    ex = explain(prefs={"sunscreen_use": "never"})
    r = next(r for r in ex["recommendations"] if r["rule_id"] == "skin.daily_broad_spectrum_sunscreen")
    assert "your answer for sunscreen use: never" in r["rationale"]
    assert r["observation_basis"][0]["answer"] == "never"
    for k in REQUIRED:
        assert k in r


# ------------------------------------------------------------------------------------------------ uncertainty
def test_reliable_anatomy_far_camera_fires_and_cites_value():
    m = [meas("facial_index", 93.0, 1.0)]
    ex = explain(m, [inp(dist=2.0)], prefs={"wears_glasses": "yes", "goal": "everyday"})
    o = ex["observations"]["face.length_to_width"]
    assert o["state"] == "confident" and o["level"] == "high"
    r = next(r for r in ex["recommendations"] if r["rule_id"] == "glasses.long_face_deeper_frames")
    assert "93.0" in r["rationale"] and "1 photo" in r["rationale"]
    b = next(b for b in r["observation_basis"] if b["key"] == "face.length_to_width")
    assert b["measurements"][0]["measurement_id"] == "facial_index" and b["state"] == "confident"


def test_near_threshold_is_not_confident():
    m = [meas("facial_index", 89.0, 1.0)]       # 90th pct cutpoint 88.67: CI includes the boundary
    ex = explain(m, [inp(dist=2.0)], prefs={"wears_glasses": "yes", "goal": "everyday"})
    assert ex["observations"]["face.length_to_width"]["state"] != "confident"
    assert "glasses.long_face_deeper_frames" not in ids(ex)


def test_low_reliability_measurement_never_fires():
    m = [meas("facial_index", 95.0, 1.0, reliability="low")]
    ex = explain(m, [inp(dist=2.0)], prefs={"wears_glasses": "yes", "goal": "everyday"})
    o = ex["observations"]["face.length_to_width"]
    assert o["low_reliability"] and o["state"] != "confident"
    assert "glasses.long_face_deeper_frames" not in ids(ex)


def test_close_camera_bias_interval_blocks_borderline_but_not_extreme():
    """Perspective bias is an interval: at 0.4 m facial index reads ~8 units high (dev drift curve), so 95 is not
    confidently 'high' close up, but is from 2 m; an extreme value clears the cutpoint even close up."""
    prefs = {"wears_glasses": "yes", "goal": "everyday"}
    close = explain([meas("facial_index", 95.0, 1.0)], [inp(dist=0.4)], prefs=prefs)["observations"]["face.length_to_width"]
    far = explain([meas("facial_index", 95.0, 1.0)], [inp(dist=2.0)], prefs=prefs)["observations"]["face.length_to_width"]
    assert far["state"] == "confident" and far["level"] == "high"
    assert not (close["state"] == "confident" and close["level"] == "high")
    b = close["basis"][0]["perspective_bias_interval"]
    assert b[0] > 4 and b[1] > b[0]
    extreme = explain([meas("facial_index", 103.0, 1.0)], [inp(dist=0.4)], prefs=prefs)["observations"]["face.length_to_width"]
    assert extreme["state"] == "confident" and extreme["level"] == "high"
    # no EXIF: prior-dominated interval -> wider bias interval -> needs a clearer value
    noexif = explain([meas("facial_index", 95.0, 1.0)], [inp(dist=1.5, exif_f35=None)], prefs=prefs)["observations"]["face.length_to_width"]
    assert noexif["basis"][0]["perspective_bias_basis"][0]["source"].startswith("no EXIF")


def test_fusion_tightens():
    """Two photos (fused, smaller SD) clear a cutpoint that one photo does not."""
    prefs = {"wears_glasses": "yes", "goal": "everyday"}
    # place the value relative to the ACTIVE upper cutpoint (dev or real-face calibration) - same margin as originally
    from aesthetica.recommend import load_registries
    v = float(load_registries()["mapping"]["keys"]["face.length_to_width"]["cutpoints"][-1]) + 3.33
    one = meas("facial_index", v, 2.0)
    two = meas("facial_index", v, 1.2)
    two["per_input"] = [{"input_id": "img0", "value": v, "weight": 0.5}, {"input_id": "img1", "value": v, "weight": 0.5}]
    o1 = explain([one], [inp("img0", dist=2.0)], prefs=prefs)["observations"]["face.length_to_width"]
    o2 = explain([two], [inp("img0", dist=2.0), inp("img1", dist=2.2)], prefs=prefs)["observations"]["face.length_to_width"]
    assert o2["certainty"] > o1["certainty"] and o2["state"] == "confident"


def test_not_measurable_is_unknown_not_unfavourable():
    m = [meas("facial_index", None, None, status="not_measurable", reliability="unavailable")]
    m[0]["value"] = None
    ex = explain(m, [inp()], prefs={"wears_glasses": "yes", "goal": "everyday"})
    assert ex["observations"]["face.length_to_width"]["state"] == "unknown"


def test_photo_observation_uncertain_fires_only_low_confidence():
    over = {"id": "light.overhead", "type": "light.overhead", "severity": "moderate", "detection": "measured", "evidence": {}}
    lit = {"lighting": {"detection": "measured", "values": {"elevation_deg": 42.0, "lr_asymmetry_stops": 0.0,
                                                            "tb_asymmetry_stops": 0.2, "shading_contrast_stops": 1.5}}}
    ex = explain([], [inp(issues=[over], metrics=lit)])
    r = next(r for r in ex["recommendations"] if r["rule_id"] == "photo.overhead_shadows_fix")
    assert r["priority_tier"] == "low_confidence" and r["fired_on_uncertain_observation"]
    lit["lighting"]["values"]["elevation_deg"] = 70.0
    ex = explain([], [inp(issues=[over], metrics=lit)])
    r = next(r for r in ex["recommendations"] if r["rule_id"] == "photo.overhead_shadows_fix")
    assert r["priority_tier"] in ("high", "optional") and not r["fired_on_uncertain_observation"]


def test_multi_photo_aggregation_counts_photos():
    near = inp("img0", dist=0.4)
    near2 = inp("img1", dist=0.45)
    far = inp("img2", dist=2.0)
    ex = explain([], [near, near2, far])
    o = ex["observations"]["photo.camera_distance"]
    assert o["level"] == "near" and o["n_photos"] == 2 and o["n_inputs"] == 3
    r = next(r for r in ex["recommendations"] if r["rule_id"] == "photo.step_back_and_zoom")
    assert "2 of 3 photos" in r["rationale"]


# ------------------------------------------------------------------------------------------------ design rules
def _rule(rid):
    return copy.deepcopy(next(r for r in R()["rules"] if r["id"] == rid))


def test_makeup_requires_opt_in():
    ex = explain(prefs={"age_band": "45_54"})
    assert "makeup.age_aware_contrast_45plus" not in ids(ex)
    ex = explain(prefs={"age_band": "45_54", "makeup_interest": "curious"})
    assert "makeup.age_aware_contrast_45plus" in ids(ex)
    # defence in depth: a makeup-domain rule without an opt-in trigger is still blocked by the policy
    rule = _rule("makeup.age_aware_contrast_45plus")
    rule["triggers"] = ["sex_presentation: any", "user.age_band: 45_54|55_plus"]
    obs = compute(R()["mapping"], R()["vocab"], [], [], {"user_prefs": {"age_band": "45_54"}})
    assert "opt-in" in recommend._policy_block(rule, obs, {}, R()["policy"], R()["mapping"], {})


def test_facial_hair_rules_need_openness_even_with_beard():
    beard = {"id": "occlusion.beard", "type": "occlusion.facial_hair", "severity": "moderate",
             "detection": "reliable_detection", "evidence": {"coverage": 0.6}}
    m = [meas("facial_index", 93.0, 1.0)]
    ex = explain(m, [inp(issues=[beard])], prefs={"goal": "everyday"})
    sup = {s["rule_id"]: s["reason"] for s in ex["suppressed"]}
    assert "facial_hair.longer_face_beard_shape" not in ids(ex)
    ex = explain(m, [inp(issues=[beard])], prefs={"goal": "everyday", "facial_hair_openness": "yes"})
    assert "facial_hair.longer_face_beard_shape" in ids(ex) or any(
        s["rule_id"] == "facial_hair.longer_face_beard_shape" for s in ex["suppressed"] + ex["withheld"])


def test_face_shape_rules_need_goal_opt_in():
    m = [meas("facial_index", 93.0, 1.0)]
    ex = explain(m, [inp()], prefs={"wears_glasses": "yes"})
    assert "glasses.long_face_deeper_frames" not in ids(ex)
    assert any(s["rule_id"] == "glasses.long_face_deeper_frames" and "everyday" in s["reason"] for s in ex["suppressed"])


def test_procedures_only_on_opt_in_and_educational_section():
    p = {"procedure_topic_requested": "rhinoplasty"}
    assert "edu.rhinoplasty" not in ids(explain(prefs=p))
    ex = explain(prefs={**p, "interest_in_procedures": "educational"})
    r = next(r for r in ex["recommendations"] if r["rule_id"] == "edu.rhinoplasty")
    assert r["section"] == "learn_more" and not r["visible"]


def test_wellbeing_override():
    prefs = {"appearance_distress": "high", "interest_in_procedures": "educational", "procedure_topic_requested": "fillers",
             "sunscreen_use": "never", "photo_purpose": "analysis_capture", "sleep_hours": "lt_6"}
    ex = explain([], [inp(dist=0.4)], prefs=prefs)
    recs = ex["recommendations"]
    assert recs[0]["rule_id"] == "health.appearance_distress_support" and recs[0]["visible"]
    assert "edu.dermal_fillers" not in ids(ex)
    vis = [r for r in recs if r["visible"] and r["section"] == "suggested" and r["rule_id"] != "health.appearance_distress_support"]
    assert len(vis) <= 3
    assert all(r["category"] == "photo_presentation" and r["effort"] == "low" for r in vis)
    assert "skin.daily_broad_spectrum_sunscreen" not in ids(ex)       # everyday item hidden under the override


def test_cultural_constraints_suppress():
    beard = {"id": "occlusion.beard", "type": "occlusion.facial_hair", "severity": "moderate",
             "detection": "reliable_detection", "evidence": {}}
    prefs = {"cultural_grooming_constraints": "present", "facial_hair_openness": "yes", "facial_hair_growth": "full",
             "makeup_interest": "regular", "age_band": "45_54", "goal": "everyday"}
    ex = explain([meas("facial_index", 93.0, 1.0)], [inp(issues=[beard])], prefs=prefs)
    assert not [r for r in ex["recommendations"] if r["domain"] in ("facial_hair", "brows", "makeup")]


def test_sex_presentation_is_user_selected_only():
    p = {"photo_purpose": "profile_dating"}
    assert "expression.offer_both_smile_and_neutral" not in ids(explain(prefs=p, sex="unspecified"))
    assert "expression.offer_both_smile_and_neutral" in ids(explain(prefs=p, sex="male"))
    assert "expression.offer_both_smile_and_neutral" in ids(explain(prefs={**p, "show_all_styling_options": True}))


def test_weight_rules_only_from_user_answers():
    assert "health.weight_management_general" not in ids(explain())
    assert "health.weight_management_general" in ids(explain(prefs={"weight_goal_opt_in": "yes"}))
    # a (hypothetical) photo-triggered weight rule is blocked by policy
    rule = _rule("health.weight_management_general")
    rule["triggers"] = ["sex_presentation: any", "photo.camera_distance: near"]
    obs = compute(R()["mapping"], R()["vocab"], [], [inp(dist=0.4)], {"user_prefs": {}})
    assert "only be triggered by your own answers" in (recommend._policy_block(rule, obs, {}, R()["policy"], R()["mapping"], {}) or "")


def test_fairness_keys_not_computed_from_population():
    ex = explain([meas("brow_to_lid_distance_ratio", 0.05, 0.002)], [inp()], prefs={"makeup_interest": "regular"})
    assert ex["observations"]["eyes.upper_lid_show"]["state"] == "unknown"
    assert "makeup.low_upper_lid_show_technique" not in ids(ex)
    assert "fairness" in (ex["observations"]["brows.contrast_with_skin"]["reason"] or "") or \
        ex["observations"]["brows.contrast_with_skin"]["state"] == "unknown"
    ex = explain(prefs={"makeup_interest": "regular", "upper_lid_show": "low"})       # self-described -> fine
    assert "makeup.low_upper_lid_show_technique" in ids(ex)


# ------------------------------------------------------------------------------------------------ ranking
def test_educational_never_in_suggestions_and_visible_cap():
    prefs = {"photo_purpose": "profile_dating", "sunscreen_use": "never", "sleep_hours": "lt_6", "smoking": "yes",
             "fruit_veg_intake": "low", "tight_hairstyles": "yes", "wants_tan_look": "yes", "colour_analysis_interest": "yes",
             "reported_practices": ["bone_smashing"], "budget": "medium"}
    near = inp(dist=0.4)
    ex = explain([], [near], prefs=prefs)
    recs = ex["recommendations"]
    assert all(r["section"] in ("learn_more", "safety") for r in recs if r["category"] == "educational_only")
    vis = [r for r in recs if r["visible"] and r["section"] == "suggested"]
    assert 5 <= len(vis) <= 7
    assert any(r["rule_id"] == "warn.bone_smashing" and r["section"] == "safety" for r in recs)
    assert [r["rank"] for r in recs] == list(range(1, len(recs) + 1))
    tiers = {"high": 0, "optional": 1, "low_confidence": 2}
    vt = [tiers[r["priority_tier"]] for r in vis]
    assert vt == sorted(vt)


def test_budget_preference_caps_tier():
    prefs = {"wears_glasses": "yes", "rx_strength": "strong_minus", "budget": "low"}
    r = next(r for r in explain(prefs=prefs)["recommendations"] if r["rule_id"] == "glasses.strong_prescription_options")
    assert r["priority_tier"] != "high" and any("budget" in n for n in r["preference_notes"])
    r2 = next(r for r in explain(prefs={**prefs, "budget": "high"})["recommendations"]
              if r["rule_id"] == "glasses.strong_prescription_options")
    assert not r2["preference_notes"] and r2["score"] > r["score"]


def test_contradictions_resolved():
    rules = [{"rule_id": "facial_hair.longer_face_beard_shape", "score": 4.0, "confidence": 0.5},
             {"rule_id": "facial_hair.chin_length_for_profile_balance", "score": 3.0, "confidence": 0.5},
             {"rule_id": "skin.daily_broad_spectrum_sunscreen", "score": 7.0, "confidence": 0.9}]
    kept, sup = eng.resolve_contradictions(rules, R()["policy"]["effects"])
    assert [k["rule_id"] for k in kept] == ["facial_hair.longer_face_beard_shape", "skin.daily_broad_spectrum_sunscreen"]
    assert sup[0]["rule_id"] == "facial_hair.chin_length_for_profile_balance" and "contradicts" in sup[0]["reason"]
    assert kept[0]["conflicts_resolved"]


def test_trigger_parsing_and_when_not_to_apply():
    assert eng.parse_trigger("facial_hair.coverage: short_beard|full_beard") == ("facial_hair.coverage", ["short_beard", "full_beard"])
    obs = {"pref.jawline_emphasis": Obs("pref.jawline_emphasis", probs={"accentuate": 1.0}, source="user")}
    rule = {"when_not_to_apply": ["pref.jawline_emphasis: accentuate - user may want the opposite",
                                  "user.skin_concern_reported: acne_or_breakouts - discuss", "Free text caveat"]}
    sup, cav = eng.when_not_to_apply(rule, obs)
    assert sup and "Free text caveat" in cav


def test_no_banned_words_and_no_numeric_promises():
    prefs = {"photo_purpose": "analysis_capture", "sunscreen_use": "sometimes", "budget": "low"}
    ex = explain([meas("facial_index", 93.0, 1.0)], [inp(dist=0.4, yaw=12.0)], prefs=prefs)
    for r in ex["recommendations"]:
        txt = (r["rationale"] + " " + r["title"]).lower()
        assert not any(b in txt for b in BANNED), (r["rule_id"], txt)
        assert not re.search(r"\d+\s*(points?|%)\s*(more )?attractive", txt)


# ------------------------------------------------------------------------------------------------ pipeline bridge
def test_inputs_bridge_from_guidance():
    m = [meas("facial_index", 93.0, 1.0)]
    i = [inp(dist=0.4)]
    guidance.generate(i, m, None)          # registers the inputs for the same measurements object
    recs = recommend.generate(m, [], None, {"sex_presentation": "unspecified", "user_prefs": {}})
    assert any(r["rule_id"] == "photo.step_back_and_zoom" for r in recs)
    recs2 = recommend.generate(list(m), [], None, {"sex_presentation": "unspecified", "user_prefs": {}})
    assert not any(r["rule_id"] == "photo.step_back_and_zoom" for r in recs2)   # other object -> no stale inputs


def test_attenuated_measurements():
    """Measure-team contract (pending): attenuated + not_graded -> no observation; widen -> wider interval."""
    prefs = {"wears_glasses": "yes", "goal": "everyday"}
    ng = meas("facial_index", 99.0, 1.0)
    ng.update(attenuated=True, attenuation_policy="not_graded")
    o = explain([ng], [inp(dist=2.0)], prefs=prefs)["observations"]["face.length_to_width"]
    assert o["state"] == "unknown" and "attenuated" in o["reason"]
    base = explain([meas("facial_index", 93.0, 1.0)], [inp(dist=2.0)], prefs=prefs)["observations"]["face.length_to_width"]
    wd = meas("facial_index", 93.0, 1.0)
    wd.update(attenuated=True, attenuation_policy="widen", gain=0.4)
    o2 = explain([wd], [inp(dist=2.0)], prefs=prefs)["observations"]["face.length_to_width"]
    assert base["state"] == "confident" and o2["certainty"] < base["certainty"]
    assert o2["basis"][0]["attenuation_widen_factor"] == pytest.approx(2.5)
