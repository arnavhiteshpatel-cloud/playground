"""Render validation/results/engine_validation_v1.md from engine_validation_v1.json (all numbers from the JSON or
from the stored per-item rows; nothing typed by hand except wording and the decision rules)."""
from __future__ import annotations

import json

import numpy as np

from validation.harness.geometry import VALIDATION_ROOT, OUT_DIR

RES = VALIDATION_ROOT / "results"


def f(x, nd=2):
    return "n/a" if x is None else (f"{x:.{nd}f}" if isinstance(x, (float, int)) else str(x))


def main():
    R = json.loads((RES / "engine_validation_v1.json").read_text())
    m = R["meta"]; L = []
    P = R["pose"]; FD = R["focal_distance"]; N = R["normalization"]; REG = R["registry_measurements"]
    SDc = R["landmark_sd_calibration"]; LON = R["london"]; T = R["landmarks_tta_vs_baseline"]
    # ---------------------------------------------------------------- derived quantities for the verdicts
    yaw_hi = P["yaw_abs_45_55"]["exif"]["yaw"]; yaw_mid = P["yaw_abs_25_35"]["exif"]["yaw"]; yaw_lo = P["yaw_abs_le15"]["exif"]["yaw"]
    roll_hi = P["yaw_abs_45_55"]["exif"]["roll"]
    d_ex = FD["all"]["exif"]; d_no = FD["all"]["noexif"]
    iris_rows = [json.loads(l) for l in (OUT_DIR / "engine_eval" / "heldout_items.jsonl").read_text().splitlines()]
    iris_fp = sorted({r["item_id"] for r in iris_rows for v in ("noexif", "exif")
                      if (r.get(f"pose_{v}") or {}).get("dist_method", "").startswith("iris")})
    lon_rows = [json.loads(l) for l in (OUT_DIR / "london" / "london_engine_rows.jsonl").read_text().splitlines()]
    prof = [r for r in lon_rows if "profile" in r["folder"]]
    prof_det = [r for r in prof if r.get("n_faces")]
    prof_nonprofile = [r for r in prof_det if r["pose"]["view_class"] in ("frontal", "near_frontal")]
    tem = [json.loads(l) for l in (OUT_DIR / "london" / "london_template_rows.jsonl").read_text().splitlines()]
    fiss_over_ipd = float(np.median([r["mp_fissure_ctr_px"] / r["mp_ipd_px"] for r in tem if r.get("mp_detected")]))
    mp_ipd_over_manual = float(np.median([r["mp_ipd_px"] / r["ipd_manual_px"] for r in tem if r.get("mp_detected")]))
    IR = LON["iris"]
    reg_accept = sorted(k for k, v in REG.items() if v["exif"] and v["exif"]["verdict"] == "ENABLE" and not v["eye_dependent_not_validatable"])
    reg_accept_eye = sorted(k for k, v in REG.items() if v["exif"] and v["exif"]["verdict"] == "ENABLE" and v["eye_dependent_not_validatable"])
    reg_disable = sorted(k for k, v in REG.items() if v["exif"] and v["exif"]["verdict"] == "DISABLE" and not v["eye_dependent_not_validatable"])
    reg_disable_eye = sorted(k for k, v in REG.items() if v["exif"] and v["exif"]["verdict"] == "DISABLE" and v["eye_dependent_not_validatable"])
    ce = [c["exif_claimed"]["dist_err_pct"] for c in FD["crop_equivalence"] if c.get("exif_claimed")]
    ce_cov = sum(bool(c["exif_claimed"]["dist_covered"]) for c in FD["crop_equivalence"] if c.get("exif_claimed"))
    det_exp = T["engine_detection_by_experiment"]
    reg_neutral = sorted(k for k, v in REG.items() if v["exif"] and v["exif"]["verdict"] == "NEUTRAL")
    byc = N["by_condition"]

    L.append("# Engine validation v1 (Team 16, independent) - held-out synthetic set + London real faces\n")
    L.append(f"Engine `aesthetica` {m['engine_version']} (source sha256[:16] `{m['engine_src_sha256_16']}`), run {m['date']}; "
             f"analysis {m['analysis_date']}. Held-out split: {m['n_items']} items (identities id04-id08), detected "
             f"{m['n_detected']}, localized {m['n_localized']}. TTA K=8, canonical shape model, "
             "`normalize_face` = `persp_backproject_v1/model`. Scripts: `validation/scripts/engine_run_heldout.py`, "
             "`london_eval.py`, `engine_analyze.py`, `engine_report.py`. Raw data: `validation/out/engine_eval/`, "
             "`validation/out/london/` (git-ignored; London images and any overlays stay there).\n")
    L.append("Conditions: **noexif** = image as delivered (renders carry no EXIF -> engine's device-mixture focal prior); "
             "**exif** = the exact effective 35 mm-equivalent focal of the delivered image injected as `exif.focal_35mm`; "
             "**exif_claimed** = crop-equivalence items with the (wrong) pre-crop focal. Ratio errors are |measured/GT - 1| "
             "in %, GT = the identity's frontal-orthographic MediaPipe-semantic landmarks. 'interior' ratios = harness ratios "
             "that do not use lateral face-oval points (nose/mouth, mid/lower face, intercanthal/biocular, nose length/face "
             "height, chin/lower face); 'lateral contour' = face width/height, jaw/face, mouth/face, biocular/face width.\n")
    L.append("Decision rule (VALIDATION_PLAN section 6, paired over items x ratios): ENABLE if median |error| falls >= 10 % "
             "(or, when raw median <= 1 %, rises <= 0.25 pp), p90 <= 1.05 x raw p90 and Wilcoxon p < 0.05; NEUTRAL if the "
             "median changes <= 0.25 pp with the tail not worse; otherwise DISABLE.\n")

    # ---------------------------------------------------------------- verdicts
    L.append("## 1. Verdicts\n")
    L.append("### ENABLE")
    L.append(f"- **Small-face detection path (tiled search)**: engine detection {f(100*T['engine_detection_rate'],1)} % on held-out vs "
             f"{f(100*T['baseline_detection_rate'],1)} % for single-pass MediaPipe (rear-camera-far {f(100*det_exp['scenario_rear_far'],0)} %, "
             f"mirror-selfie {f(100*det_exp['scenario_mirror_selfie'],0)} %; baseline 0-9 %).")
    L.append(f"- **TTA landmarks** (K=8): median core NME {f(T['nme_core_tta_median'])} % vs {f(T['mp_raw_baseline_nme_core_median_same_items'])} % single-pass (same items).")
    L.append(f"- **Pose (yaw/pitch/roll) for |yaw| <= 35 deg**: with EXIF yaw MAE {f(yaw_lo['mae'])} deg (|yaw| <= 15) and "
             f"{f(yaw_mid['mae'])} deg (25-35), 95 % coverage {f(yaw_lo['coverage95'])} / {f(yaw_mid['coverage95'])}.")
    L.append("- **`normalize_face` WITH a trustworthy focal length (EXIF) for interior ratio measurements** in these conditions: " +
             ", ".join(f"{g} ({byc[g]['interior']['norm_exif_vs_raw_tta']['median_raw']:.2f} -> {byc[g]['interior']['norm_exif_vs_raw_tta']['median_new']:.2f} %)"
                       for g in byc if byc[g]["interior"].get("norm_exif_vs_raw_tta") and byc[g]["interior"]["norm_exif_vs_raw_tta"]["verdict"] == "ENABLE"
                       and not g.startswith("degradation") and g != "lighting (all)") + ".")
    L.append("- Registry measurements (pose/distance/focal experiments pooled, EXIF) that pass the rule and do not depend on "
             "eye/iris landmarks: " + ", ".join(f"`{k}`" for k in reg_accept) + ".")
    L.append("### LIMIT")
    L.append(f"- **Pose at |yaw| 45-55 deg**: yaw under-estimated (median signed error by true yaw: " +
             ", ".join(f"{k}: {v:+.1f}" for k, v in P["yaw_signed_error_by_true_yaw_exif"].items() if abs(int(k)) >= 35) +
             f" deg), MAE {f(yaw_hi['mae'])} deg, coverage {f(yaw_hi['coverage95'])}; roll MAE {f(roll_hi['mae'])} deg, "
             f"coverage {f(roll_hi['coverage95'])}. Report yaw > 40 deg only as 'oblique, >= estimate' or inflate pose SD "
             f"(yaw x{f(yaw_hi['z_abs_p95']/1.96,1)} needed for 95 % coverage at 45-55 deg).")
    L.append(f"- **Distance**: with EXIF median error {f(d_ex['dist_err_pct_median'],1)} % (|err| p90 {f(d_ex['dist_abs_err_pct_p90'],1)} %), "
             f"coverage {f(d_ex['dist_interval_coverage'])} - a systematic +bias (canonical face larger than the test heads; see "
             f"iris section). Without EXIF median {f(d_no['dist_err_pct_median'],1)} % (|err| p90 {f(d_no['dist_abs_err_pct_p90'],1)} %); "
             f"intervals cover ({f(d_no['dist_interval_coverage'])}) only because they are very wide. Show distance only "
             "with EXIF; otherwise 'unknown'.")
    L.append("- **`normalize_face` for lateral-contour (face-oval width) measures**: only at close range with EXIF "
             f"(dolly <0.4 m: {f(byc['dolly d <0.4 m']['lateral_contour']['norm_exif_vs_raw_tta']['median_raw'])} -> "
             f"{f(byc['dolly d <0.4 m']['lateral_contour']['norm_exif_vs_raw_tta']['median_new'])} %; 26 mm 0.4-0.7 m: "
             f"{f(byc['fixed_26mm d 0.4-0.7 m']['lateral_contour']['norm_exif_vs_raw_tta']['median_raw'])} -> "
             f"{f(byc['fixed_26mm d 0.4-0.7 m']['lateral_contour']['norm_exif_vs_raw_tta']['median_new'])} %) and at |yaw| 45-55; "
             "keep raw 2D at >= 0.75 m and for |yaw| 5-35, roll >= 25 deg (section 5 table).")
    for g in ("dolly d <0.4 m", "fixed_26mm d <0.4 m"):
        e = byc[g]["interior"]["norm_exif_vs_raw_tta"]
        why = "tail worse" if e["p90_new"] > 1.05 * e["p90_raw"] else f"not significant (Wilcoxon p = {e['wilcoxon_p']:.2f}, n = {e['n']} pairs)"
        L.append(f"- **`normalize_face` at < 0.4 m (interior ratios, EXIF)** [{g}]: median {e['median_raw']:.2f} -> {e['median_new']:.2f} %, "
                 f"p90 {e['p90_raw']:.2f} -> {e['p90_new']:.2f} %, {100*e['frac_worse_by_1pp']:.0f} % of pairs worse by > 1 pp "
                 f"(verdict {e['verdict']}: {why}): enable only with widened intervals and per-measurement gating at selfie distance.")
    L.append(f"- **Landmark SD (TTA)**: under-confident by a factor ~{f(SDc['by_region']['ALL_CORE']['inflation_k95'],1)} "
             f"(2-SD coverage {f(SDc['by_region']['ALL_CORE']['coverage_2sd'])}, Spearman(SD, |err|) "
             f"{f(SDc['by_region']['ALL_CORE']['spearman_sd_vs_abs_err'])}); apply the per-region inflation factors of table 6 "
             f"(real faces vs manual templates need k95 = {f(LON['template_accuracy']['eng_tta_sd_vs_manual']['inflation_k95'],1)}).")
    L.append("### DISABLE")
    L.append("- **`normalize_face` WITHOUT EXIF (device focal prior) for lateral-contour measures**: e.g. dolly >= 1.3 m "
             f"{f(byc['dolly d >=1.3 m']['lateral_contour']['norm_noexif_vs_raw_tta']['median_raw'])} -> "
             f"{f(byc['dolly d >=1.3 m']['lateral_contour']['norm_noexif_vs_raw_tta']['median_new'])} %, 77 mm >= 1.3 m "
             f"{f(byc['fixed_77mm d >=1.3 m']['lateral_contour']['norm_noexif_vs_raw_tta']['median_raw'])} -> "
             f"{f(byc['fixed_77mm d >=1.3 m']['lateral_contour']['norm_noexif_vs_raw_tta']['median_new'])} %, frontal reference "
             f"{f(byc['frontal reference (0,0,0)']['lateral_contour']['norm_noexif_vs_raw_tta']['median_raw'])} -> "
             f"{f(byc['frontal reference (0,0,0)']['lateral_contour']['norm_noexif_vs_raw_tta']['median_new'])} % "
             "(the prior assumes a closer, wider camera and over-corrects).")
    L.append("- Registry measurements (non-eye) for which normalisation fails the rule (EXIF) - keep raw 2D or gate: " +
             ", ".join(f"`{k}`" for k in reg_disable) + ". Eye-landmark-dependent measures that also fail (not validatable on "
             "the closed-eye scan, listed for completeness): " + ", ".join(f"`{k}`" for k in reg_disable_eye) + ".")
    L.append(f"- **Iris-based metric scale**: the eye-open gate passed on {len(iris_fp)} held-out items although the scan's eyes "
             "are CLOSED (tinted glasses, hard side light, strong low light, right-side crop) and MediaPipe's iris diameter is "
             f"{f(100*(IR['mp_iris_over_manual_iris']['median']-1),1)} % larger than the manually annotated iris on real faces. "
             "Disable until the gate rejects these cases and the iris bias is corrected (section 8).")
    L.append(f"- **Profile images**: on London true profiles the engine returns a face for {len(prof_det)}/{len(prof)} images, "
             f"{len(prof_nonprofile)} of them classified frontal/near-frontal (visual check: landmarks fitted to the ear or a "
             "collapsed mesh). Any detection on a profile-like image must be rejected or forced to 'profile/unusable'.")
    L.append(f"- **Crop with stale EXIF**: with the pre-crop focal claimed, distance error {max(ce):+.1f}..{min(ce):+.1f} % and the 95 % "
             f"interval covers the truth in {ce_cov}/{len(ce)} identities; nothing flags the inconsistency (same aspect ratio). Treat EXIF focal as unverified "
             "when the image is smaller than EXIF PixelX/YDimension or when the software tag indicates editing.\n")

    # ---------------------------------------------------------------- tables
    L.append("## 2. Detection and landmarks (held-out)\n")
    L.append("| experiment | engine detection rate |\n|---|---|")
    for k, v in T["engine_detection_by_experiment"].items():
        L.append(f"| {k} | {v:.2f} |")
    L.append("")
    L.append("## 3. Pose (held-out; error = estimate - GT, deg)\n")
    L.append("| group | variant | n | yaw MAE / bias / p90 / cov95 | pitch MAE / bias / p90 / cov95 | roll MAE / bias / p90 / cov95 |")
    L.append("|---|---|---|---|---|---|")
    for g, d in P.items():
        if g == "yaw_signed_error_by_true_yaw_exif":
            continue
        for v in ("noexif", "exif"):
            e = d[v]
            if not e:
                continue
            cells = [f"{e[k]['mae']:.2f} / {e[k]['bias_median']:+.2f} / {e[k]['p90_abs']:.2f} / {e[k]['coverage95']:.2f}" for k in ("yaw", "pitch", "roll")]
            L.append(f"| {g} | {v} | {e['yaw']['n']} | " + " | ".join(cells) + " |")
    L.append("\nMedian signed yaw error by true yaw (EXIF): " + ", ".join(f"{k}: {v:+.2f}" for k, v in P["yaw_signed_error_by_true_yaw_exif"].items()) + ".\n")
    L.append("## 4. Focal length and distance (held-out)\n")
    L.append("| group | variant | n | f35 median abs log err | f35 interval cov. | distance err median % | |err| p90 % | interval cov. |")
    L.append("|---|---|---|---|---|---|---|---|")
    for g, d in FD.items():
        if g == "crop_equivalence":
            continue
        for v in ("noexif", "exif"):
            e = d[v]
            if e:
                L.append(f"| {g} | {v} | {e['n']} | {e['f35_abs_log_err_median']:.3f} | {e['f35_interval_coverage']:.2f} | "
                         f"{e['dist_err_pct_median']:+.1f} | {e['dist_abs_err_pct_p90']:.1f} | {e['dist_interval_coverage']:.2f} |")
    L.append("\nCrop equivalence (26 mm render at 2x resolution centre-cropped = 52 mm view):\n")
    L.append("| identity | item | noexif dist err % | exif (true) dist err % | exif_claimed dist err % (covered) | ratio err median %: exif / claimed |")
    L.append("|---|---|---|---|---|---|")
    for c in FD["crop_equivalence"]:
        cl = c.get("exif_claimed")
        L.append(f"| {c['identity']} | {c['condition']} | {c['noexif']['dist_err_pct']:+.1f} | {c['exif']['dist_err_pct']:+.1f} | "
                 + (f"{cl['dist_err_pct']:+.1f} ({cl['dist_covered']})" if cl else "-") + " | "
                 + f"{c['exif']['ratio_abs_err_pct_median']:.2f} / " + (f"{cl['ratio_abs_err_pct_median']:.2f}" if cl else "-") + " |")
    L.append("")
    L.append("## 5. `normalize_face` vs raw 2D (held-out, ratio |error| %, paired over items x ratios)\n")
    L.append("Columns: raw = engine TTA landmarks in 2D; norm = `normalize_face`; MP-base = single-pass MediaPipe baseline; "
             "worse>1pp = fraction of (item, ratio) pairs made worse by more than 1 percentage point.\n")
    L.append("| condition | ratios | raw med / p90 | norm EXIF med / p90 | worse>1pp | verdict EXIF | norm noEXIF med / p90 | worse>1pp | verdict noEXIF | MP-base med |")
    L.append("|---|---|---|---|---|---|---|---|---|---|")
    for g, d in byc.items():
        for sub in ("interior", "lateral_contour"):
            o = d[sub]; e = o.get("norm_exif_vs_raw_tta"); n = o.get("norm_noexif_vs_raw_tta")
            if not e or not n:
                continue
            L.append(f"| {g} | {sub} | {e['median_raw']:.2f} / {e['p90_raw']:.2f} | {e['median_new']:.2f} / {e['p90_new']:.2f} | "
                     f"{e['frac_worse_by_1pp']:.2f} | {e['verdict']} | {n['median_new']:.2f} / {n['p90_new']:.2f} | "
                     f"{n['frac_worse_by_1pp']:.2f} | {n['verdict']} | {f(o.get('mp_raw_baseline_median'))} |")
    L.append("\nPer ratio, pose + distance + focal + scenario + crop conditions pooled (degradations and lighting excluded):\n")
    L.append("| ratio | n | raw med / p90 | EXIF med / p90 | worse>1pp | better>1pp | verdict | noEXIF med / p90 | verdict |")
    L.append("|---|---|---|---|---|---|---|---|---|")
    for k, d in N["by_ratio"].items():
        e = d["geometry_conditions_pooled"]["exif"]; n = d["geometry_conditions_pooled"]["noexif"]
        L.append(f"| {k} | {e['n']} | {e['median_raw']:.2f} / {e['p90_raw']:.2f} | {e['median_new']:.2f} / {e['p90_new']:.2f} | "
                 f"{e['frac_worse_by_1pp']:.2f} | {e['frac_better_by_1pp']:.2f} | {e['verdict']} | {n['median_new']:.2f} / {n['p90_new']:.2f} | {n['verdict']} |")
    L.append("\n### Registry measurements (frontal, non-mm; pose/distance/focal experiments; raw = `compute_from_landmarks(..., 'image')`, "
             "norm = `(..., 'frontal')` on `landmarks_frontal`; GT = same formula on GT frontal 3D landmarks)\n")
    L.append("| measurement | error unit | eye-dependent (not validatable) | n | raw med / p90 | EXIF med / p90 | worse>1 | verdict EXIF | noEXIF med | verdict noEXIF |")
    L.append("|---|---|---|---|---|---|---|---|---|---|")
    for k, v in sorted(REG.items(), key=lambda kv: (kv[1]["eye_dependent_not_validatable"], kv[1]["exif"]["verdict"] if kv[1]["exif"] else "", kv[0])):
        e, n = v["exif"], v["noexif"]
        if not e:
            continue
        L.append(f"| {k} | {v['error_unit']} | {v['eye_dependent_not_validatable']} | {e['n']} | {e['median_raw']:.2f} / {e['p90_raw']:.2f} | "
                 f"{e['median_new']:.2f} / {e['p90_new']:.2f} | {e['frac_worse_by_1pp']:.2f} | {e['verdict']} | {n['median_new']:.2f} | {n['verdict']} |")
    L.append("\nNEUTRAL (EXIF): " + ", ".join(f"`{k}`" for k in reg_neutral) + ". Eye-dependent measures that pass on the "
             "closed-eye scan (need real-photo validation): " + ", ".join(f"`{k}`" for k in reg_accept_eye) + ".\n")
    L.append("## 6. Landmark uncertainty (TTA `landmark_sd`) calibration (held-out, clearly visible landmarks, per axis)\n")
    L.append("| region | n axis values | median |err| % IOD | median SD % IOD | coverage +-2 SD | Spearman(SD,|err|) | median |err|/SD | inflation k95 |")
    L.append("|---|---|---|---|---|---|---|---|")
    for k, v in list(SDc["by_region"].items()) + [("family: " + a, b) for a, b in SDc["core_by_family"].items()]:
        if v:
            L.append(f"| {k} | {v['n_axis_values']} | {v['median_abs_err_pct_iod']:.2f} | {v['median_sd_pct_iod']:.2f} | {v['coverage_2sd']:.2f} | "
                     f"{v['spearman_sd_vs_abs_err']:.2f} | {v['median_err_over_sd']:.2f} | {v['inflation_k95']:.2f} |")
    L.append(f"\n{SDc['note']}. Real faces (London neutral front, engine TTA vs manual template points, "
             f"{LON['template_accuracy']['eng_tta_sd_vs_manual']['n_axis_values']} axis values): median |err|/SD "
             f"{f(LON['template_accuracy']['eng_tta_sd_vs_manual']['median_err_over_sd'])}, 2-SD coverage "
             f"{f(LON['template_accuracy']['eng_tta_sd_vs_manual']['coverage_2sd'])}, k95 "
             f"{f(LON['template_accuracy']['eng_tta_sd_vs_manual']['inflation_k95'])} (includes manual annotation error).\n")

    # ---------------------------------------------------------------- London
    TA = LON["template_accuracy"]
    L.append("## 7. Real faces: Face Research Lab London Set (CC BY 4.0)\n")
    L.append("### 7a. Landmark accuracy vs manual 189-point templates (neutral front, 102 faces)\n")
    L.append("Mapping (template index -> MediaPipe index; identified on labelled zoom crops, SUBJECT's sides): " +
             "; ".join(f"{k}: {v['template']} -> {v['mediapipe']}" for k, v in TA["mapping"].items()) + ".\n")
    for k, v in TA["mapping_notes"].items():
        L.append(f"- {k}: {v}")
    L.append("\nErrors in % of the manual inter-pupillary distance (median IPD 201 px; 1 % ~ 0.63 mm at IPD 63 mm). Bias = median signed "
             "(MediaPipe - manual); +x = image right, +y = down.\n")
    L.append("| point | MP single-pass median / p90 | MP bias x / y | engine TTA median / p90 | engine bias x / y |")
    L.append("|---|---|---|---|---|")
    for k in TA["mapping"]:
        a, b = TA["mp"][k], TA["eng"][k]
        L.append(f"| {k} | {a['median_err_pct_ipd']:.2f} / {a['p90_err_pct_ipd']:.2f} | {a['bias_x_pct_ipd']:+.2f} / {a['bias_y_pct_ipd']:+.2f} | "
                 f"{b['median_err_pct_ipd']:.2f} / {b['p90_err_pct_ipd']:.2f} | {b['bias_x_pct_ipd']:+.2f} / {b['bias_y_pct_ipd']:+.2f} |")
    L.append(f"\nDetection: MediaPipe {f(TA['mp_detection_rate'])}, engine {f(TA['eng_detection_rate'])}.\n")
    LD = LON["london_detection"]
    L.append("### 7b/c. Same-person consistency across poses and expression (engine, no EXIF)\n")
    L.append("| folder | detection rate | engine yaw median | view classes |")
    L.append("|---|---|---|---|")
    for k, v in LD.items():
        L.append(f"| {k} | {v['rate']:.2f} | {f(v['yaw_median'],1)} | {v['view_classes']} |")
    L.append("\nMedian |difference| between a subject's measurements in two photos (ratios: % of the front value; absolute-unit "
             "measures: their unit). Between-SD = SD across the 102 subjects (neutral front, normalised) in the same unit. "
             "Smile/SD = smile drift (normalised) / between-subject SD.\n")
    L.append("| measurement | unit | between-SD | smile drift raw / norm | smile/SD | left 3/4 vs front raw / norm | right 3/4 vs front raw / norm |")
    L.append("|---|---|---|---|---|---|---|")
    for k, e in LON["london_consistency"].items():
        L.append(f"| {k} | {e['unit']} | {f(e['between_subject_sd'])} | {f(e['smile_vs_neutral_front_raw_median_absdiff'])} / "
                 f"{f(e['smile_vs_neutral_front_norm_median_absdiff'])} | {f(e.get('smile_vs_neutral_front_norm_over_between_sd'))} | "
                 f"{f(e['left34_vs_front_raw_median_absdiff'])} / {f(e['left34_vs_front_norm_median_absdiff'])} | "
                 f"{f(e['right34_vs_front_raw_median_absdiff'])} / {f(e['right34_vs_front_norm_median_absdiff'])} |")
    cons = LON["london_consistency"]
    better = [k for k, e in cons.items() if e["left34_vs_front_norm_median_absdiff"] is not None and
              e["left34_vs_front_norm_median_absdiff"] < e["left34_vs_front_raw_median_absdiff"] and
              e["right34_vs_front_norm_median_absdiff"] < e["right34_vs_front_raw_median_absdiff"]]
    worse = [k for k, e in cons.items() if e["left34_vs_front_norm_median_absdiff"] is not None and
             e["left34_vs_front_norm_median_absdiff"] > e["left34_vs_front_raw_median_absdiff"] and
             e["right34_vs_front_norm_median_absdiff"] > e["right34_vs_front_raw_median_absdiff"]]
    smile_sens = [k for k, e in cons.items() if (e.get("smile_vs_neutral_front_norm_over_between_sd") or 0) >= 1.0]
    L.append(f"\n3/4-vs-front consistency improved by normalisation on both sides for {len(better)}/{len(cons)} measurements and "
             f"worsened on both sides for {len(worse)}: " + ", ".join(f"`{k}`" for k in worse) + ". Expression-sensitive "
             "(smile drift >= 1 between-subject SD): " + ", ".join(f"`{k}`" for k in smile_sens) + ". The London 3/4 views "
             "have no ground-truth yaw; held-out data show the engine under-estimates yaw at >= 45 deg, so the nominal "
             "3/4 views may be more oblique than the engine's ~31 deg.\n")
    L.append("### 7d. Iris scale\n")
    L.append("| quantity (London neutral front, 102 faces) | n | median | mean | SD |")
    L.append("|---|---|---|---|---|")
    for lab, d in (("MediaPipe iris diameter / manual iris diameter (same eye)", IR["mp_iris_over_manual_iris"]),
                   ("engine (TTA) iris diameter / manual iris diameter", IR["eng_iris_over_manual_iris"]),
                   ("manual: iris / manual IPD", IR["manual"]["iris_over_ipd"]),
                   ("manual: implied HVID mm (IPD = 63 mm)", IR["manual"]["implied_hvid_mm_from_ipd63"]),
                   ("manual: implied HVID mm (en-en, Farkas NA White sex-specific), all", IR["manual"]["implied_hvid_mm_from_enen_sex_specific"]),
                   ("manual: implied HVID mm (en-en), white subjects", IR["manual"]["implied_hvid_mm_from_enen_white_only"]),
                   ("MediaPipe: implied HVID mm (MP iris-centre distance = 63 mm)", IR["mp"]["implied_hvid_mm_from_ipd63"]),
                   ("MediaPipe: implied HVID mm (en-en), white subjects", IR["mp"]["implied_hvid_mm_from_enen_white_only"]),
                   ("MediaPipe: implied HVID mm (fissure-centre spacing = 63 mm, engine convention)", IR["mp"]["implied_hvid_mm_from_fissure_centre_63"])):
        L.append(f"| {lab} | {d['n']} | {d['median']:.3f} | {d['mean']:.3f} | {d['sd']:.3f} |")
    L.append(f"\nAlso: MediaPipe fissure-centre spacing / MediaPipe iris-centre distance = {fiss_over_ipd:.3f} (median); MediaPipe "
             f"iris-centre distance / manual pupil distance = {mp_ipd_over_manual:.3f}.\n")
    L.append("Norms: " + "; ".join(f"{k}: {v}" for k, v in IR["norms"].items()) + ".\n")
    L.append(f"**Conclusion.** Manually annotated irises on real faces imply HVID {IR['manual']['implied_hvid_mm_from_ipd63']['median']:.2f} mm "
             f"(IPD route) / {IR['manual']['implied_hvid_mm_from_enen_white_only']['median']:.2f} mm (en-en route, white subjects), consistent "
             f"with the 11.7-11.8 mm population HVID, whereas MediaPipe's iris is {100*(IR['mp_iris_over_manual_iris']['median']-1):.1f} % larger "
             f"than the manual iris in the same eyes. The core team's ~13.2 mm decomposes into this iris-size bias (x{IR['mp_iris_over_manual_iris']['median']:.3f}) "
             f"and the assumption that the fissure-centre spacing equals 63 mm (MediaPipe's fissure-centre spacing is {fiss_over_ipd:.3f} x its "
             f"iris-centre distance, which matches the manual pupil distance to {mp_ipd_over_manual:.3f}; i.e. ~{63*fiss_over_ipd:.1f} mm for a 63 mm IPD): {IR['mp_iris_over_manual_iris']['median']:.3f} / {fiss_over_ipd:.3f} = "
             f"{IR['mp_iris_over_manual_iris']['median']/fiss_over_ipd:.3f}. **A scale correction is needed**: divide MediaPipe horizontal iris "
             f"diameters by ~{IR['mp_iris_over_manual_iris']['median']:.2f} (equivalently use an effective HVID of "
             f"~{11.7*IR['mp_iris_over_manual_iris']['median']:.1f} mm for MediaPipe irises), and do not equate the canonical model's 63 mm "
             "fissure-centre spacing with IPD. Caveats: single manual annotation per face (annotation error unknown), studio photos at "
             "unknown distance (slight convergence), population norms not matched to this sample's ethnicity mix except where stated.\n")

    L.append("## 8. Failures and open issues (factual)\n")
    L.append(f"1. Iris gate false positives on closed eyes: {len(iris_fp)} held-out items: " + ", ".join(iris_fp) + ".")
    L.append(f"2. Profile false positives (London): {len(prof_det)}/{len(prof)} profile images return a face; {len(prof_nonprofile)} "
             "are classified frontal/near_frontal.")
    L.append(f"3. Yaw under-estimation beyond 40 deg (up to ~{max(abs(v) for v in P['yaw_signed_error_by_true_yaw_exif'].values()):.1f} deg at 55 deg) "
             "with over-confident pose SD.")
    L.append(f"4. Distance bias with EXIF {d_ex['dist_err_pct_median']:+.1f} % (median); without EXIF {d_no['dist_err_pct_median']:+.1f} %.")
    L.append("5. Stale-EXIF crops are not detected (crop-equivalence).")
    L.append(f"6. TTA landmark SD is ~{SDc['by_region']['ALL_CORE']['inflation_k95']:.1f}x too small and only weakly related to the actual error.")
    L.append("7. Normalisation without EXIF over-corrects face-oval widths at mid/far range; normalisation worsens 3/4-vs-front "
             "consistency for inter-canthal measures on real faces (table 7b).")
    L.append("8. Partial side crop (60 % of face width) is still not detected (occlusion crop_right/left).\n")
    L.append("## 9. Caveats\n")
    L.append("- Synthetic GT is MediaPipe-semantic on one scan family (closed eyes, neutral, one texture); eye/iris/expression "
             "results come only from the London set (no metric GT there). Held-out identities are deformations of the dev scan.\n"
             "- 'EXIF' runs inject the exact focal; real EXIF has rounding/definition error (~3 %) and stale-crop cases.\n"
             "- Distances are compared with the camera-to-landmark-4 (pronasale) distance of the GT mesh.\n"
             "- The decision rule is applied per condition group; small groups (n pairs 50-150) have limited power.")
    (RES / "engine_validation_v1.md").write_text("\n".join(L) + "\n")
    # verdict summary into JSON
    R["verdicts"] = {"ENABLE": ["small-face tiled detection", "TTA landmarks (K=8)", "pose for |yaw|<=35 deg",
                                "normalize_face with EXIF focal for interior ratio measurements (conditions in md table 5)",
                                *[f"registry:{k}" for k in reg_accept]],
                     "LIMIT": ["pose at |yaw|>40 deg (under-estimated, SD over-confident)", "distance: only with EXIF",
                               "normalize_face for lateral face-oval width measures: only <0.7 m with EXIF and |yaw|>=45",
                               "landmark_sd: inflate per region (table 6)"],
                     "DISABLE": ["normalize_face without EXIF for lateral face-oval width measures",
                                 *[f"registry:{k} (normalised)" for k in reg_disable],
                                 *[f"registry:{k} (normalised; eye-dependent, not validatable on closed eyes)" for k in reg_disable_eye],
                                 "iris-based metric scale (gate false positives on closed eyes; MediaPipe iris +6 % bias)",
                                 "any detection on profile images (false positives on ears)",
                                 "trusting EXIF focal on cropped images"],
                     "landmark_sd_inflation_k95": {k: v["inflation_k95"] for k, v in SDc["by_region"].items() if v},
                     "iris_false_positive_items": iris_fp,
                     "london_profile_false_positives": {"detected": len(prof_det), "n": len(prof), "classified_frontal_or_near": len(prof_nonprofile)},
                     "iris_scale": {"mp_over_manual": IR["mp_iris_over_manual_iris"]["median"], "fissure_over_ipd_mp": fiss_over_ipd,
                                    "mp_ipd_over_manual_ipd": mp_ipd_over_manual}}
    (RES / "engine_validation_v1.json").write_text(json.dumps(R, indent=1, default=float))
    print("written md + verdicts")


if __name__ == "__main__":
    main()
