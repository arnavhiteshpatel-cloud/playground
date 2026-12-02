"""Apply the measurement-level consequences of the independent engine validation v1 to registry/measurements.yaml.

Source: validation/results/engine_validation_v1.{md,json} (Team 16; held-out synthetic split + London real faces).
Writes, per measurement (idempotent; re-running replaces only the fields below):
  * normalization_policy               (mode enable | limit | disable + machine-readable conditions + evidence)
  * expected_measurement_error.validation_v1   (held-out errors raw / normalised, London real-face landmark errors and
                                                same-person consistency: smile and 3/4-vs-front)
  * sensitivity.expression gates for smile (from London smile drift / between-subject SD)
and global conventions: normalization_contract, landmark_sd_inflation, absolute_scale_policy.
Only numbers measured by the validation team are used.
Run: .venv/bin/python research/anatomy/tools/apply_validation_v1.py
"""
from __future__ import annotations

import json
from collections import OrderedDict
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[3]
REG = ROOT / "registry" / "measurements.yaml"
VJ = ROOT / "validation" / "results" / "engine_validation_v1.json"
SRC = "validation/results/engine_validation_v1.md"

OUTLINE_WIDTH = {"facial_index", "nose_to_face_width_ratio", "face_width_level", "hemiface_width_asymmetry"}
# enabled on the held-out set but 3/4-vs-front consistency on real faces got WORSE with normalisation (London 7b)
LONDON_34_WORSE = {"cupids_bow_depth_ratio", "face_width_level", "gonion_vertical_position", "hemiface_width_asymmetry",
                   "interbrow_distance_ratio", "lip_height_ratio", "nose_to_face_width_ratio", "philtrum_to_upper_vermilion_ratio",
                   "bitemporal_bizygomatic_ratio", "eye_width_to_intercanthal_ratio", "forehead_width_ratio", "intercanthal_index",
                   "mouth_corner_height_difference", "mouth_region_asymmetry"}
LONDON_POINT = {"p_r": "pupil_r", "p_l": "pupil_l", "ex_r": "exocanthion_r", "en_r": "endocanthion_r", "en_l": "endocanthion_l",
                "ex_l": "exocanthion_l", "ch_r": "cheilion_r", "ch_l": "cheilion_l", "ls": "labrale_superius",
                "li": "labrale_inferius", "sto": "stomion", "sn": "subnasale", "me": "menton"}


def r4(x):
    return None if x is None else float(f"{x:.4g}")


def both(name, t):
    return [{"blendshape": name + "Left", "gt": t}, {"blendshape": name + "Right", "gt": t}]


def merge_gate(lst, new):
    """Add/strengthen thresholds (lower 'gt' wins); never loosen existing gates."""
    out = {g["blendshape"]: dict(g) for g in (lst or [])}
    for g in new:
        b = g["blendshape"]
        if b not in out or g["gt"] < out[b]["gt"]:
            out[b] = dict(g)
    return list(out.values())


def main():
    V = json.load(open(VJ))
    RM = V["registry_measurements"]
    LC = V["london"]["london_consistency"]
    TA = V["london"]["template_accuracy"]["eng"]
    k95 = V["verdicts"]["landmark_sd_inflation_k95"]
    doc = yaml.safe_load(open(REG))
    counts = {"enable": 0, "limit": 0, "disable": 0}
    smile_changed = []
    for m in doc["measurements"]:
        mid = m["id"]
        r = RM.get(mid)
        ex = (r or {}).get("exif") or {}
        nx = (r or {}).get("noexif") or {}
        eye_dep = bool((r or {}).get("eye_dependent_not_validatable"))
        lc = LC.get(f"reg:{mid}")
        evid = OrderedDict()
        if r:
            evid = OrderedDict([
                ("source", SRC + " section 5 (registry measurements, pose/distance/focal experiments pooled, held-out)"),
                ("error_unit", r.get("error_unit")), ("n_pairs", ex.get("n")),
                ("raw_median", r4(ex.get("median_raw"))), ("raw_p90", r4(ex.get("p90_raw"))),
                ("normalized_exif_median", r4(ex.get("median_new"))), ("normalized_exif_p90", r4(ex.get("p90_new"))),
                ("normalized_exif_frac_worse_by_1pp", r4(ex.get("frac_worse_by_1pp"))),
                ("verdict_exif", ex.get("verdict")),
                ("normalized_noexif_median", r4(nx.get("median_new"))), ("verdict_noexif", nx.get("verdict")),
                ("eye_dependent_not_validatable_on_closed_eye_scan", eye_dep)])
        if lc:
            l34 = (lc.get("left34_vs_front_norm_median_absdiff"), lc.get("right34_vs_front_norm_median_absdiff"))
            r34 = (lc.get("left34_vs_front_raw_median_absdiff"), lc.get("right34_vs_front_raw_median_absdiff"))
            if all(v is not None for v in l34 + r34):
                evid["london_34_vs_front_consistency"] = ("worse_with_normalisation" if (l34[0] > r34[0] and l34[1] > r34[1])
                                                          else "better_with_normalisation" if (l34[0] < r34[0] and l34[1] < r34[1]) else "mixed")
        # ------------------------------------------------------------------ policy
        pol = OrderedDict()
        v_ex = ex.get("verdict")
        if r and v_ex == "ENABLE" and not eye_dep:
            cond = OrderedDict([("requires_trusted_exif", True), ("requires_inside_core_envelope", True)])
            notes = ["held-out: normalisation with trusted EXIF passes the validation decision rule"]
            mode = "enable"
            fallback = True
            if mid in OUTLINE_WIDTH:
                mode = "limit"
                cond["max_distance_m"] = 0.7
                cond["requires_trusted_distance"] = True
                fallback = False
                notes.append("face-oval (outline) width measure: normalise only with trusted EXIF and camera distance < 0.7 m "
                             "(lateral-contour verdicts: ENABLE dolly <0.4 m 8.71 -> 4.80 %, 26 mm 0.4-0.7 m 5.50 -> 2.32 %; "
                             "DISABLE/NEUTRAL at >= 0.75 m; without EXIF over-corrects, e.g. dolly >= 1.3 m 0.57 -> 7.54 %)")
            if mid in LONDON_34_WORSE:
                mode = "limit"
                cond["max_abs_yaw_deg"] = 20.0
                fallback = False
                notes.append("London real faces: 3/4-vs-front consistency worsened with normalisation -> frontal/near-frontal views only")
            pol = OrderedDict([("mode", mode), ("conditions", cond),
                               ("selfie_distance_caveat", OrderedDict([
                                   ("below_m", 0.4), ("reliability_cap", "moderate"),
                                   ("extra_sd", r4((ex.get("p90_new") or 0) / 1.645)),
                                   ("extra_sd_kind", "relative_pct" if str(r.get("error_unit", "")).startswith("%") else "absolute"),
                                   ("reason", "interior ratios at < 0.4 m: median improves (dolly 3.96 -> 2.75 %, 26 mm 4.28 -> 2.67 %) "
                                              "but the tail does not (p90 5.77 -> 6.47 %; 24-30 % of pairs worse by > 1 pp); "
                                              "interval widened by this measurement's held-out EXIF p90 / 1.645")])),
                               ("fallback_when_raw_unusable", fallback), ("notes", notes)])
        elif r and v_ex == "DISABLE":
            pol = OrderedDict([("mode", "disable"), ("fallback_when_raw_unusable", False),
                               ("notes", ["normalisation makes this measurement worse on the held-out set (EXIF)"
                                          + ("; eye-dependent, not validatable on the closed-eye scan" if eye_dep else "")])])
        elif r and v_ex == "NEUTRAL":
            pol = OrderedDict([("mode", "disable"), ("fallback_when_raw_unusable", True),
                               ("notes", ["NEUTRAL on the held-out set: no benefit -> raw 2D stays primary; normalised value only as a "
                                          "labelled fallback (estimated, low) when the raw view is unusable"])])
        elif r and v_ex == "ENABLE" and eye_dep:
            pol = OrderedDict([("mode", "disable"), ("fallback_when_raw_unusable", True),
                               ("notes", ["passes on the closed-eye scan but depends on eye/iris landmarks -> needs real-photo validation "
                                          "before enabling"])])
        else:
            pol = OrderedDict([("mode", "disable"), ("fallback_when_raw_unusable", m["compute"] not in ("from_quality_metric", "not_available")),
                               ("notes", ["not covered by engine validation v1 (absolute-scale, profile/3D or non-geometric measurement)"])])
        pol["evidence"] = evid if evid else OrderedDict([("source", SRC), ("note", "measurement not in the validation table")])
        m["normalization_policy"] = pol
        counts[pol["mode"]] += 1
        # ------------------------------------------------------------------ expected error (validation)
        eme = m.get("expected_measurement_error")
        if not isinstance(eme, dict):
            eme = OrderedDict([("status", eme)])
        vv = OrderedDict([("source", SRC)])
        if r:
            vv["heldout_synthetic"] = OrderedDict([(k, evid[k]) for k in ("error_unit", "n_pairs", "raw_median", "raw_p90",
                                                                         "normalized_exif_median", "normalized_exif_p90",
                                                                         "normalized_noexif_median")])
        lms = [l for l in m.get("anatomical_landmarks", []) if l in LONDON_POINT]
        if lms:
            vv["real_face_landmark_error_pct_ipd"] = OrderedDict(
                (l, {"median": r4(TA[LONDON_POINT[l]]["median_err_pct_ipd"]), "p90": r4(TA[LONDON_POINT[l]]["p90_err_pct_ipd"])})
                for l in lms)
            vv["real_face_note"] = ("engine TTA landmarks vs manual 189-point templates, London neutral front (102 faces); "
                                    "% of manual IPD (1 % ~ 0.63 mm); other landmarks of this measurement have no 1:1 template point")
        if lc:
            vv["london_same_person"] = OrderedDict([
                ("unit", lc.get("unit")), ("between_subject_sd", r4(lc.get("between_subject_sd"))),
                ("smile_drift_raw", r4(lc.get("smile_vs_neutral_front_raw_median_absdiff"))),
                ("smile_drift_norm", r4(lc.get("smile_vs_neutral_front_norm_median_absdiff"))),
                ("smile_drift_over_between_sd", r4(lc.get("smile_vs_neutral_front_norm_over_between_sd"))),
                ("left34_vs_front_raw", r4(lc.get("left34_vs_front_raw_median_absdiff"))),
                ("left34_vs_front_norm", r4(lc.get("left34_vs_front_norm_median_absdiff"))),
                ("right34_vs_front_raw", r4(lc.get("right34_vs_front_raw_median_absdiff"))),
                ("right34_vs_front_norm", r4(lc.get("right34_vs_front_norm_median_absdiff")))])
        eme["validation_v1"] = vv
        m["expected_measurement_error"] = eme
        # ------------------------------------------------------------------ smile gating from London drift
        if lc and lc.get("smile_vs_neutral_front_norm_over_between_sd") is not None:
            s = float(lc["smile_vs_neutral_front_norm_over_between_sd"])
            ex_ = m["sensitivity"]["expression"]
            requires_smile = any(q.get("blendshape", "").startswith("mouthSmile") for q in ex_.get("requires", []) or [])
            if not requires_smile:
                inv, deg = [], []
                if s >= 1.0:
                    inv, deg = both("mouthSmile", 0.5), both("mouthSmile", 0.25)
                elif s >= 0.75:
                    inv, deg = both("mouthSmile", 0.7), both("mouthSmile", 0.3)
                elif s >= 0.5:
                    deg = both("mouthSmile", 0.3)
                before = json.dumps([ex_.get("invalidate_if"), ex_.get("degrade_if")], sort_keys=True)
                ex_["invalidate_if"] = merge_gate(ex_.get("invalidate_if"), inv)
                ex_["degrade_if"] = merge_gate(ex_.get("degrade_if"), deg)
                if s >= 1.0 and ex_.get("level") != "high":
                    ex_["level"] = "high"
                if json.dumps([ex_.get("invalidate_if"), ex_.get("degrade_if")], sort_keys=True) != before:
                    smile_changed.append(mid)
            ex_["smile_evidence"] = OrderedDict([("london_smile_drift_over_between_subject_sd", r4(s)), ("source", SRC + " section 7b/c"),
                                                 ("rule", ">= 1.0 SD: invalidate mouthSmile > 0.5, degrade > 0.25; 0.75-1.0: invalidate > 0.7, "
                                                          "degrade > 0.3; 0.5-0.75: degrade > 0.3 (existing stricter gates kept)")])
    # ---------------------------------------------------------------------- conventions
    conv = doc.setdefault("conventions", {})
    conv["normalization_contract"] = OrderedDict([
        ("source", SRC),
        ("modes", {"enable": "normalised value is primary (status corrected) when all conditions hold",
                   "limit": "as enable but with extra conditions (distance / view)",
                   "disable": "raw 2D primary; normalised value only reported as a secondary per_input entry, or as a labelled "
                              "fallback (estimated, reliability low) when fallback_when_raw_unusable is true and raw is unusable"}),
        ("trusted_exif", "CameraPose.f35_source == 'exif' and not flagged stale/unverified (pose.meta keys 'exif_trusted' / "
                         "'exif_verified' false, 'exif_stale' / 'exif_suspect' true) and not contradicted by "
                         "NormalizedFace.meta envelope 'exif_trusted'"),
        ("trusted_distance", "CameraPose.distance_m['est'] only when trusted_exif (validation: distance without EXIF median -38.5 %)"),
        ("core_envelope", "NormalizedFace.meta['validated_envelope'] (aliases 'operating_envelope', 'envelope'): {inside: bool, "
                          "reasons: [...]} or bool; when absent the legacy NormalizedFace.validated flag is used"),
    ])
    conv["landmark_sd_inflation"] = OrderedDict([
        ("source", SRC + " section 6 (TTA SD under-confident ~3.6x; per-region k95 on held-out renders; real faces k95 4.5)"),
        ("k95_by_region", OrderedDict([("brows", r4(k95["brows"])), ("eyes", r4(k95["eyes_noncore"])), ("iris", r4(k95["iris_noncore"])),
                                       ("lips", r4(k95["lips"])), ("nose", r4(k95["nose"])), ("face_oval", r4(k95["face_oval"])),
                                       ("other_mesh", r4(k95["other_mesh"]))])),
        ("contract", "If FaceObservation.meta['landmark_sd_inflation'] reports applied_to_samples: true (or meta['samples_inflated'] "
                     "is true) the core has already inflated landmark_samples and the measure module applies NO further inflation; "
                     "otherwise the measure module scales each sample's deviation from the point estimate by the region factor "
                     "(also for NormalizedFace.samples unless NormalizedFace.meta says the same)."),
    ])
    conv["absolute_scale_policy"] = OrderedDict([
        ("status", "disabled_pending_revalidation"),
        ("source", SRC + " sections 1 and 7d: iris gate passed on 21 closed-eye items; MediaPipe iris diameter 1.062 x manual "
                         "(London, 204 eyes, SD 0.047)"),
        ("behaviour", "absolute (mm) measurements are not_measurable unless the scale comes from a source flagged validated "
                      "(CameraPose.meta['iris_scale']['validated'] or NormalizedFace.meta['scale_validated']); the measure module's own "
                      "iris estimate (MediaPipe HVID / 1.062, core-equivalent eye-open gate) is reported only as a withheld per_input value"),
        ("mediapipe_iris_bias", 1.062),
    ])

    class Dm(yaml.SafeDumper):
        def ignore_aliases(self, data):
            return True
    Dm.add_representer(OrderedDict, lambda dumper, data: dumper.represent_dict(data.items()))
    REG.write_text(yaml.dump(doc, Dumper=Dm, sort_keys=False, allow_unicode=True, width=140, default_flow_style=False))
    print("policies", counts, "smile gates changed", len(smile_changed), smile_changed)


if __name__ == "__main__":
    main()
