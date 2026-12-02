"""Merge the Profile team's proposals (research/profile/proposed_registry_entries.yaml) into registry/measurements.yaml
and attach their measured accuracy (research/profile/results/*.json) to new and existing profile entries.

Idempotent. Numbers come only from the profile team's development renders (Lee Perry-Smith scan + 3 deformations) and
the London profile left/right agreement; levels use the same rule as the frontal entries (drift / between-subject SD:
< 0.15 low, < 0.5 medium, else high; between-subject SD = London profiles).
Run: .venv/bin/python research/anatomy/tools/merge_profile_entries.py
"""
from __future__ import annotations

import json
import re
from collections import OrderedDict
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[3]
REG = ROOT / "registry" / "measurements.yaml"
PROP = ROOT / "research" / "profile" / "proposed_registry_entries.yaml"
EVAL = ROOT / "research" / "profile" / "results" / "eval_main_t1_summary.json"
LON = ROOT / "research" / "profile" / "results" / "london_summary.json"
SDC = ROOT / "engine" / "aesthetica" / "profile" / "sd_calibration.json"
SRC = "research/profile/README.md (sections 4.3-4.9) + research/profile/results/*.json"
PRODUCER = "aesthetica.profile.analyze_profile"
LMAP = {"c": "c_prime"}       # profile landmark ids -> landmark_map ids

# profile ids whose true-profile value is preferred over the frontal MediaPipe-depth estimate
PROFILE_PREFERRED_EXISTING = ["nasofrontal_angle_deg", "nasolabial_angle_deg", "mentolabial_angle_deg", "facial_convexity_angle_deg",
                              "nasomental_angle_deg", "nasofacial_angle_deg", "e_line_upper_lip_mm", "e_line_lower_lip_mm",
                              "cervicomental_angle"]
FRONTAL_PREFERRED_SHARED = ["lower_face_proportion", "thirds_mid_to_lower_ratio", "lower_third_lip_chin_ratio",
                            "nasal_height_proportion", "chin_height_proportion"]
# London left/right reliability ratio < 0.5 -> not reproducible between two photos of the same person
IRREPRODUCIBLE_R = 0.5

GROUPS = {"total_facial_convexity_angle_deg": "profile_convexity", "e_line_upper_lip_ratio": "lip_profile", "e_line_lower_lip_ratio": "lip_profile",
          "s_line_upper_lip_ratio": "lip_profile", "s_line_lower_lip_ratio": "lip_profile", "s_line_upper_lip_mm": "lip_profile",
          "s_line_lower_lip_mm": "lip_profile", "chin_projection_zero_meridian_ratio": "profile_convexity",
          "chin_projection_sn_vertical_ratio": "profile_convexity", "nasal_dorsum_convexity_ratio": "nose_profile",
          "nasal_tip_projection_sn_ratio": "nose_profile", "lower_face_throat_angle_deg": "neck_profile",
          "lower_vertical_height_depth_ratio": "neck_profile", "forehead_inclination_deg": "forehead_profile"}
REGION_DEPS = {"lips": ["lips", "profile", "nose", "chin"], "chin": ["chin", "profile"], "nose": ["nose", "profile"],
               "neck": ["neck", "chin", "profile"], "forehead": ["forehead", "profile", "hairline"], "profile": ["profile", "nose", "chin"]}

# evidence grades by analogy to the independent reviewer's grades (research/reviews/proposed_measurement_evidence_grades.yaml)
# and Team 2 findings (research/science/evidence.yaml)
GRADES = {
    "total_facial_convexity_angle_deg": (1, "No attractiveness test of this construction (g-prn-pg, includes the nose). Related: facial convexity "
                                         "g-sn-pg was graded class 2 (low) by the reviewer from silhouette tolerance bands (Johnston 2005); the "
                                         "n-prn-pg variant (nasomental) class 4.", ["facial_convexity_angle_deg", "nasomental_angle_deg", "PROF-01"]),
    "e_line_upper_lip_ratio": (3, "Scale-free form of e_line_upper_lip_mm (reviewer class 3: preferred lip position vs the E-line depends on judge "
                                  "and target ethnicity; broad plateau - Nomura 2009, Naini 2021).", ["e_line_upper_lip_mm", "PROF-02"]),
    "e_line_lower_lip_ratio": (3, "Scale-free form of e_line_lower_lip_mm (reviewer class 3).", ["e_line_lower_lip_mm", "PROF-02"]),
    "s_line_upper_lip_ratio": (3, "Lip protrusion vs the Steiner S-line: no direct test located; graded like the E-line lip position (class 3, "
                                  "rater/target-ethnicity dependent preference). Steiner's 'lips touch the S-line' is an orthodontic convention.",
                               ["e_line_upper_lip_mm", "PROF-02"]),
    "s_line_lower_lip_ratio": (3, "As s_line_upper_lip_ratio.", ["e_line_lower_lip_mm", "PROF-02"]),
    "s_line_upper_lip_mm": (3, "As s_line_upper_lip_ratio (mm form).", ["e_line_upper_lip_mm", "PROF-02"]),
    "s_line_lower_lip_mm": (3, "As s_line_lower_lip_ratio (mm form).", ["e_line_lower_lip_mm", "PROF-02"]),
    "chin_projection_zero_meridian_ratio": (2, "Team 2 CHIN-01 (class 2): sagittal chin prominence has an inverted-U relationship with "
                                               "attractiveness centred near the soft-tissue norm (tolerance-band studies; confidence low).", ["CHIN-01"]),
    "chin_projection_sn_vertical_ratio": (2, "As chin_projection_zero_meridian_ratio (CHIN-01, confidence low).", ["CHIN-01"]),
    "nasal_dorsum_convexity_ratio": (1, "No attractiveness study of dorsal convexity located (NOSE-01 concerns nose size).", ["NOSE-01"]),
    "nasal_tip_projection_sn_ratio": (2, "Silhouette proxy of nasal prominence; graded like nasal_tip_projection_ratio (reviewer class 2, low: "
                                         "single-model profile manipulation, Rezaei 2021). Tolerance band, not a population effect size.",
                                      ["nasal_tip_projection_ratio"]),
    "lower_face_throat_angle_deg": (1, "No direct attractiveness test; overlaps the adiposity/youth families like the cervicomental angle "
                                       "(reviewer class 2 low for that angle from one silhouette tolerance band, Naini 2016).",
                                    ["cervicomental_angle", "ADI-01"]),
    "lower_vertical_height_depth_ratio": (1, "No direct attractiveness test (Legan & Burstone clinical ratio).", ["cervicomental_angle"]),
    "forehead_inclination_deg": (1, "No attractiveness study located.", []),
}


def lvl(r):
    if r is None:
        return None
    return "low" if r < 0.15 else ("medium" if r < 0.5 else "high")


def r4(x):
    return None if x is None else float(f"{x:.4g}")


def S(level, reason, observed=None):
    d = OrderedDict([("level", level), ("reason", reason)])
    if observed:
        d["observed"] = observed
    return d


def profile_observed(mid, ev, lon):
    """Per-dimension observed numbers for a profile measurement from the render suite and London L/R."""
    g = ev["groups"]
    between = (lon.get(mid) or {}).get("between_subject_sd")

    def mae(group, key):
        return (g[group]["by_x"].get(key, {}).get("measure_mae") or {}).get(mid)

    yaw = {k: r4(mae("yaw", k)) for k in g["yaw"]["by_x"]}
    off15 = [v for k, v in yaw.items() if v is not None and abs(float(k) - 90) == 15]
    dist = {k: r4(mae("distance", k)) for k in g["distance"]["by_x"]}
    far = [v for k, v in dist.items() if v is not None and float(k) >= 0.8]
    near = [v for k, v in dist.items() if v is not None and float(k) <= 0.45]
    pit = {k: r4(mae("pitch", k)) for k in g["pitch"]["by_x"]}
    lig = {k: r4(mae("lighting", k)) for k in g["lighting"]["by_x"]}
    res = {k: r4(mae("resolution", k)) for k in g["resolution"]["by_x"]}
    nom = (g["_nominal_like"]["measures"].get(mid) or {})
    out = {}
    if any(v is not None for v in yaw.values()):
        worst15 = max(off15) if off15 else None
        out["yaw"] = OrderedDict([("mae_by_head_yaw_deg", yaw), ("mae_at_15deg_off_lateral", r4(worst15)),
                                  ("over_between_subject_sd", r4(worst15 / between) if (worst15 and between) else None),
                                  ("observed_level", lvl(worst15 / between) if (worst15 and between) else None)])
    if any(v is not None for v in pit.values()):
        w = max(v for v in pit.values() if v is not None)
        out["pitch"] = OrderedDict([("mae_by_pitch_deg", pit), ("over_between_subject_sd", r4(w / between) if between else None),
                                    ("observed_level", lvl(w / between) if between else None)])
    if any(v is not None for v in dist.values()):
        dn = max(near) if near else None
        out["perspective_distance"] = OrderedDict([("mae_by_distance_m", dist), ("mae_le_0_45m", r4(dn)),
                                                   ("mae_ge_0_8m_max", r4(max(far)) if far else None),
                                                   ("observed_level", lvl(dn / between) if (dn and between) else None)])
    if any(v is not None for v in lig.values()):
        out["lighting"] = OrderedDict([("mae_by_setup", lig),
                                       ("observed_level", lvl(max(v for k, v in lig.items() if v is not None and k != "from_behind_rim") / between) if between else None)])
    if any(v is not None for v in res.values()):
        out["resolution"] = OrderedDict([("mae_by_scale_factor", res),
                                         ("note", "scale factor x 430 px = n'-me' height; 0.18 (~77 px) mostly refused by the 90 px size gate")])
    nom_d = OrderedDict([("n", nom.get("n")), ("mae", r4(nom.get("mae"))), ("bias", r4(nom.get("bias"))), ("p90_abs", r4(nom.get("p90_abs")))]) if nom else None
    return out, nom_d, between


def apply_levels(sens, obs):
    for dim, o in obs.items():
        ol = o.get("observed_level")
        sens[dim]["observed"] = OrderedDict(list(o.items()) + [("source", SRC)])
        if ol and ["low", "medium", "high"].index(ol) > ["low", "medium", "high"].index(sens[dim]["level"]):
            sens[dim]["reason"] += f" [level raised from {sens[dim]['level']} to {ol} by profile render observation]"
            sens[dim]["level"] = ol


def base_sensitivity(mid, frame_dependent, unit):
    lips = mid.startswith(("e_line", "s_line")) or "lip" in mid
    neck = mid in ("lower_face_throat_angle_deg", "lower_vertical_height_depth_ratio", "cervicomental_angle")
    return OrderedDict([
        ("lighting", S("medium", "silhouette extraction needs face/background contrast; rim light from behind fails (lips/chin), cluttered or "
                                 "skin-coloured backgrounds degrade it")),
        ("yaw", S("high" if neck or "mentolabial" in mid else "medium",
                  "residual head yaw away from a true 90-deg profile lets off-midline structures form the outline (not corrected by default; "
                  "60-75 deg views are NOT refused by the silhouette gates)")),
        ("pitch", S("medium" if frame_dependent else "low",
                    "frame-dependent: pitch comes from the facial-line prior (Holdaway 91 deg; between-person SD ~4-5 deg)" if frame_dependent
                    else "intrinsic angle / distance to a line: invariant to the head frame; pitch changes neck posture only")),
        ("roll", S("low", "in-plane rotation is removed by the head frame / irrelevant for intrinsic angles")),
        ("perspective_distance", S("medium", "close range acts like a local yaw of atan(0.1 m / distance) at the face front; take profiles from >= 0.8 m")),
        ("lens_distortion", S("medium", "wide-angle distortion of an off-centre profile bends the outline; not modelled in the renders")),
        ("expression", OrderedDict([("level", "high" if (lips or "chin" in mid or neck) else "low"),
                                    ("reason", "open mouth / smiling changes lip, labiomental and chin outlines (profile open_mouth flag); "
                                               "neck measures change with posture" if (lips or "chin" in mid or neck) else
                                    "nasal/forehead outline little affected by expression"),
                                    ("invalidate_if", []), ("degrade_if", []),
                                    ("note", "profile photos usually have no MediaPipe blendshapes; gating uses the profile module's flags "
                                             "(open_mouth, beard_over_chin_neck, hair_over_forehead)"),
                                    ("thresholds_status", "provisional_to_be_validated")])),
        ("occlusion", S("high", "hair over the forehead, beards over chin/neck, collars and glasses change the outline (flagged/withheld by the "
                                "profile module, never corrected)")),
        ("resolution", S("medium", "landmarks degrade below ~110 px n'-me' height; < 90 px refused")),
    ])


def main():
    prop = yaml.safe_load(open(PROP))
    ev = json.load(open(EVAL))
    lon = json.load(open(LON))["left_right_agreement_neutral"]
    sdc = json.load(open(SDC))["inflation"]
    doc = yaml.safe_load(open(REG))
    M = {m["id"]: m for m in doc["measurements"]}
    added, updated = [], []
    # --------------------------------------------------------------------------------------- new entries
    for p in prop["proposed_measurements"]:
        mid = p["id"]
        frame_dep = mid in ("chin_projection_zero_meridian_ratio", "chin_projection_sn_vertical_ratio", "nasal_tip_projection_sn_ratio",
                            "forehead_inclination_deg")
        obs, nom, between = profile_observed(mid, ev, lon)
        sens = base_sensitivity(mid, frame_dep, p["unit"])
        apply_levels(sens, obs)
        L = lon.get(mid) or {}
        cls, note, refs = GRADES[mid]
        lms = [LMAP.get(x, x) for x in p.get("anatomical_landmarks", [])]
        if mid.startswith("s_line"):
            lms = lms + ["s_pt"]
        if mid == "forehead_inclination_deg":
            lms = lms + ["fh_pt"]
        if mid.startswith("lower_face_throat") or mid.startswith("lower_vertical"):
            lms = [x for x in lms]
        reliab_cap = "low" if (L.get("reliability_ratio") is not None and L["reliability_ratio"] < IRREPRODUCIBLE_R) else None
        e = OrderedDict()
        e["id"] = mid
        e["name"] = p["name"]
        e["region"] = p["region"]
        e["definition"] = p["definition"]
        e["anatomical_landmarks"] = lms
        e["mediapipe_construction"] = "n/a - soft-tissue silhouette landmarks located by aesthetica.profile (see landmark_map profile_silhouette_definition)"
        e["formula"] = p["formula"]
        e["compute"] = "profile_silhouette_only"
        e["compute_params"] = {"producer": PRODUCER}
        e["view"] = "profile"
        e["dims"] = "2d"
        e["absolute_scale_required"] = bool(p.get("absolute_scale_required"))
        e["unit"] = p["unit"]
        q = OrderedDict([("min_iod_px", 0), ("profile_min_n_me_px", 110), ("profile_refused_below_n_me_px", 90),
                         ("max_abs_yaw_offset_from_lateral_deg", 10), ("max_abs_pitch_deg", 20), ("recommended_min_distance_m", 0.8),
                         ("mouth_closed", bool(mid.startswith(("e_line", "s_line", "chin", "lower_")))), ("neutral_expression", True),
                         ("status", "provisional_to_be_validated"),
                         ("notes", "true lateral photo (camera at eye height, ear canal and lower orbital rim level); "
                                   + ("needs an independent true vertical (options.assume_nhp or a known pitch); otherwise not_measurable"
                                      if p.get("requires") else "") + ("needs an absolute scale (mm_per_px)" if p.get("absolute_scale_required") else ""))])
        e["required_image_quality"] = q
        e["expected_measurement_error"] = OrderedDict([
            ("profile_v1", OrderedDict([
                ("nominal_render", nom), ("nominal_note", "40 renders yaw 85-95, |pitch| <= 10, six lighting set-ups, 4 identities; error vs exact "
                                                          "midsagittal-section GT with the same operational definitions"),
                ("london_left_right", OrderedDict([(k, r4(L.get(k))) for k in ("n_pairs", "median_abs_LR_diff", "per_photo_sd_from_LR",
                                                                                 "between_subject_sd", "reliability_ratio", "neutral_to_smiling_change_median")])
                 if L else None),
                ("sd_calibration_factor", r4(sdc.get(mid, sdc.get("_default", 1.0)))),
                ("source", SRC)])),
            ("status", "development data only (one scan + 3 deformations; London left/right agreement without landmark GT)")])
        e["sensitivity"] = sens
        e["validation_datasets_available"] = ["lee_perry_smith_head", "face_research_lab_london"]
        e["academic_sources"] = list(p.get("academic_sources") or [])
        e["community_sources"] = []
        e["aesthetic_association_evidence"] = OrderedDict([
            ("class", cls), ("note", note),
            ("source_ids", [("research/science/evidence.yaml#" + r) if re.match(r"^[A-Z]+-\d+$", r) else ("registry/measurements.yaml#" + r)
                            for r in refs] + ["research/reviews/proposed_measurement_evidence_grades.yaml"]),
            ("graded_by", "Team 3 (profile merge) by analogy to the independent reviewer's grades and Team 2 findings - to be confirmed by the reviewer")])
        e["role"] = "descriptive"
        e["interpretation_confidence"] = "low" if (reliab_cap or p.get("requires") or mid == "nasal_dorsum_convexity_ratio") else "moderate"
        e["population_limitations"] = ("Soft-tissue profile norms differ strongly by population (e.g. lip protrusion vs the E-line; see "
                                       "e_line_*_mm norms) and with age; no population norm adopted for this construction yet (to_be_sourced).")
        e["redundancy_group"] = GROUPS[mid]
        e["reference_norms"] = []
        tags = ["profile", "view:profile", "dims:2d", p["region"], "profile_silhouette"] + (["angle"] if p["unit"] == "deg" else ["ratio"])
        if p.get("absolute_scale_required"):
            tags.append("absolute_scale")
        e["tags"] = sorted(set(tags))
        e["depends_on_regions"] = REGION_DEPS.get(p["region"], [p["region"], "profile"])
        e["preferred_source"] = OrderedDict([("method", "profile_silhouette"), ("producer", PRODUCER),
                                             ("frontal_fallback", "none (not computable from frontal landmarks)")])
        if reliab_cap:
            e["profile_reliability_cap"] = OrderedDict([("cap", "low"), ("reason", f"not reproducible between two profile photos of the same person "
                                                                                   f"(London left/right reliability ratio {L['reliability_ratio']:.2f}, "
                                                                                   f"per-photo SD {L['per_photo_sd_from_LR']:.3g})")])
        e["normalization_policy"] = OrderedDict([("mode", "disable"), ("fallback_when_raw_unusable", False),
                                                 ("notes", ["lateral-view measurement: frontal normalisation does not apply"])])
        notes = [p.get("notes") or "", "Proposed by the Profile Analysis team (research/profile/proposed_registry_entries.yaml); measured only from true "
                 "lateral photos by aesthetica.profile."]
        if p.get("requires"):
            notes.append("Requires: " + p["requires"])
        e["notes"] = " ".join(x for x in notes if x)
        if mid in M:
            doc["measurements"][[m["id"] for m in doc["measurements"]].index(mid)] = e
        else:
            doc["measurements"].append(e)
        M[mid] = e
        added.append(mid)
    # --------------------------------------------------------------------------------------- existing entries
    ex_notes = prop.get("existing_entry_notes") or {}
    for mid in PROFILE_PREFERRED_EXISTING + FRONTAL_PREFERRED_SHARED + ["nasal_tip_projection_ratio", "gonial_angle_softtissue_deg"]:
        m = M.get(mid)
        if m is None:
            continue
        obs, nom, between = profile_observed(mid, ev, lon)
        L = lon.get(mid) or {}
        eme = m.get("expected_measurement_error")
        if not isinstance(eme, dict):
            eme = OrderedDict([("status", eme)])
        if nom or L:
            eme["profile_v1"] = OrderedDict([
                ("method", "profile_silhouette (true lateral photo)"), ("nominal_render", nom),
                ("london_left_right", OrderedDict([(k, r4(L.get(k))) for k in ("n_pairs", "median_abs_LR_diff", "per_photo_sd_from_LR",
                                                                                 "between_subject_sd", "reliability_ratio", "neutral_to_smiling_change_median")])
                 if L else None),
                ("sd_calibration_factor", r4(sdc.get(mid, sdc.get("_default", 1.0)))),
                ("observed_by_condition", OrderedDict((k, v) for k, v in obs.items())), ("source", SRC)])
        m["expected_measurement_error"] = eme
        if mid in PROFILE_PREFERRED_EXISTING:
            m["preferred_source"] = OrderedDict([
                ("method", "profile_silhouette"), ("producer", PRODUCER),
                ("frontal_fallback", "MediaPipe-depth estimate from a frontal photo (status estimated, reliability low) only when no lateral "
                                     "view was analysed; never averaged with the profile value")])
        elif mid in FRONTAL_PREFERRED_SHARED:
            m["preferred_source"] = OrderedDict([
                ("method", "frontal"), ("producer", "aesthetica.measure.compute_all"),
                ("profile_values", "secondary (per_input, weight 0): the profile module's head-frame vertical distances use the silhouette "
                                   "menton (chin turning point) - different definition from frontal MediaPipe 152; used only when no "
                                   "frontal value exists")])
        if L.get("reliability_ratio") is not None and L["reliability_ratio"] < IRREPRODUCIBLE_R:
            m["profile_reliability_cap"] = OrderedDict([("cap", "low"), ("reason", f"profile value not reproducible between two photos of the same "
                                                                                   f"person (London left/right R {L['reliability_ratio']:.2f}, per-photo "
                                                                                   f"SD {L['per_photo_sd_from_LR']:.3g})")])
        if mid == "nasofrontal_angle_deg":
            m["profile_caveats"] = [OrderedDict([("condition", "camera distance <= 0.45 m"), ("effect", "reliability_cap low"),
                                                 ("evidence", "render MAE 7.8 deg at 0.3 m and 5.4 deg at 0.45 m vs 0.8-3.2 deg at >= 0.8 m")])]
        if mid == "cervicomental_angle":
            m["compute"] = "profile_silhouette_only"
            m["compute_params"] = {"producer": PRODUCER}
            m["view"] = "profile"
            m["dims"] = "2d"
            m["anatomical_landmarks"] = ["me", "cer", "nk"]
            m["mediapipe_construction"] = "n/a - silhouette landmarks me (turning point), cer, nk located by aesthetica.profile"
            m["formula"] = "angle(me - cer, nk - cer)"
            m["definition"] = ("Angle at the cervical point between the submental line (to soft-tissue menton) and the anterior neck tangent, "
                               "measured on the silhouette of a true lateral photo.")
            m["academic_sources"] = list(dict.fromkeys(list(m.get("academic_sources") or []) + ["ellenbogen_karlin_1980", "legan_burstone_1980"]))
            m["redundancy_group"] = "neck_profile"
            m["tags"] = sorted(set(m.get("tags", []) + ["profile", "profile_silhouette", "angle"]) - {"upstream", "non_geometric", "view:any"} | {"view:profile"})
            m["depends_on_regions"] = ["neck", "chin", "profile"]
            sens = base_sensitivity(mid, False, "deg")
            apply_levels(sens, obs)
            m["sensitivity"] = sens
            m["required_image_quality"] = OrderedDict([("min_iod_px", 0), ("profile_min_n_me_px", 110), ("max_abs_yaw_offset_from_lateral_deg", 10),
                                                       ("max_abs_pitch_deg", 20), ("neutral_expression", True), ("status", "provisional_to_be_validated"),
                                                       ("notes", "withheld under a beard; low reliability with a collar < 30 mm below the cervical point")])
            m["interpretation_confidence"] = "low"
            m["notes"] = ("Profile-only (aesthetica.profile). NOT reproducible between two photos of the same person (London per-photo SD 9.9 deg vs "
                          "between-subject 13.4 deg) -> reliability capped low; sensitive to neck posture, submental fat, collars and beards. "
                          "105-120 deg is often quoted in secondary sources for Ellenbogen & Karlin 1980 (not verified).")
        if mid == "nasal_tip_projection_ratio":
            m["notes"] = (m.get("notes") or "") + " Not measurable from a lateral silhouette (needs the alar crease); see nasal_tip_projection_sn_ratio " \
                                                   "(silhouette proxy, different definition, same redundancy group)."
        if mid == "gonial_angle_softtissue_deg":
            m["notes"] = (m.get("notes") or "") + " The profile module does not compute it (the jaw angle is an internal edge in lateral photos)."
        if mid in ("e_line_upper_lip_mm", "e_line_lower_lip_mm"):
            m["notes"] = (m.get("notes") or "") + (" From a lateral photo: needs an absolute scale (mm_per_px); otherwise see the scale-free "
                                                   "e_line_*_ratio (same redundancy group). Profile ls/li are the most ANTERIOR lip points.")
        if mid in PROFILE_PREFERRED_EXISTING and mid != "cervicomental_angle":
            for dim, o in obs.items():
                m["sensitivity"][dim]["observed_profile_silhouette"] = OrderedDict(list(o.items()) + [("source", SRC)])
        updated.append(mid)
    conv = doc.setdefault("conventions", {})
    conv["profile_source_policy"] = OrderedDict([
        ("producer", PRODUCER),
        ("rule", "For ids with preferred_source.method == profile_silhouette the true-profile MeasurementResult (per_input method "
                 "'profile_silhouette') is the reported value whenever it has a value; the frontal MediaPipe-depth estimate is kept only as a "
                 "weight-0 per_input entry (never averaged). For ids with preferred_source.method == frontal the profile value is secondary and "
                 "used only when no frontal value exists. Implemented in aesthetica.measure.merge_profile_measurements; for fusion, "
                 "aesthetica.measure.profile_fusion_input() builds a per-input record with view_override {view_class: profile, yaw: 90} so that "
                 "fusion's view tiers rank it first for view: profile ids."),
        ("registry_caps", "profile_reliability_cap (London left/right reliability ratio < 0.5) and profile_caveats are applied to the profile "
                          "results by the merge"),
        ("source", "research/profile/README.md; research/profile/proposed_registry_entries.yaml")])

    class D(yaml.SafeDumper):
        def ignore_aliases(self, data):
            return True
    D.add_representer(OrderedDict, lambda dumper, data: dumper.represent_dict(data.items()))
    REG.write_text(yaml.dump(doc, Dumper=D, sort_keys=False, allow_unicode=True, width=140, default_flow_style=False))
    print("added", len(added), added)
    print("updated", len(updated), updated)


if __name__ == "__main__":
    main()
