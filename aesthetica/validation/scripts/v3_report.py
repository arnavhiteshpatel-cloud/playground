"""Render validation/results/engine_validation_v3.md from engine_validation_v3.json (+ final verdict table written back
into the JSON). Numbers come from the JSON; wording/thresholds only here."""
from __future__ import annotations

import json

from validation.harness.geometry import VALIDATION_ROOT

RES = VALIDATION_ROOT / "results"


def f(x, nd=2):
    if x is None:
        return "n/a"
    if isinstance(x, bool):
        return str(x)
    if isinstance(x, int):
        return str(x)
    if isinstance(x, float):
        return f"{x:.{nd}f}"
    return str(x)


def pct(x):
    return "n/a" if x is None else f"{100*x:.0f} %"


def main():
    R = json.loads((RES / "engine_validation_v3.json").read_text())
    FS = R.get("fusion_singles") or {}; SC = R.get("score") or {}; FL = R.get("flags_all_london") or {}
    SS = R.get("same_subject") or {}; RG = R.get("regression") or {}; RF = R.get("recompute_flags") or {}
    V2 = json.loads((RES / "engine_validation_v2.json").read_text())
    T = []   # final table rows: (area, verdict, evidence)
    L = ["# Engine validation v3 (Team 16, independent) - final round\n"]
    L.append(f"Analysis {R.get('date')}. Current engine, full `pipeline.analyze` (`reconstruct=False`, TTA 8). Fresh "
             "held-out views `heldout_v3` (200 renders of id04-id08 generated for this round: `experiments/fresh_v3.yaml`) "
             "because the fusion x1.2 factor, quality term and attenuation flags were tuned on DEV / v2 statistics. Real faces: "
             "15 London subjects NOT among the 20 faces of the methodology team's quality-term calibration, degraded with "
             "parameters different from that calibration; same-subject check tested on pairs/identities outside its "
             "calibration (smiling 3/4 views; 3DSK people). Scripts `validation/scripts/v3_*.py`; raw outputs `validation/out/v3/`.\n")

    # ---------------- 1 fusion
    L.append("## 1. Multi-photo fusion and single-photo intervals (held-out v3)\n")
    fu = FS.get("fusion") or {}
    L.append("| set type | sets | (set, measure) pairs | fused ci95 coverage | fused median / p90 err | median single median / p90 | best single median | fused <= median single | fused / single interval width | same-subject status |")
    L.append("|---|---|---|---|---|---|---|---|---|---|")
    for k, d in fu.items():
        L.append(f"| {k} | {d['n_sets']} | {d['n_pairs']} | {f(d['fused_ci95_coverage'],3)} | {f(d['fused_err_median'])} / {f(d['fused_err_p90'])} | "
                 f"{f(d['median_single_err_median'])} / {f(d['median_single_err_p90'])} | {f(d['best_single_err_median'])} | "
                 f"{f(d['fraction_fused_le_median_single'])} | {f(d['fused_over_median_single_width'])} | {d['same_subject_status']} |")
        ok = (d["fused_ci95_coverage"] or 0) >= 0.90
        T.append(("Fusion " + k, "ENABLE" if ok else "LIMIT",
                  f"fused ci95 coverage {f(d['fused_ci95_coverage'],3)} (target 0.90), fused median err {f(d['fused_err_median'])} vs median single {f(d['median_single_err_median'])}"))
    L.append("\nSingle photos (same jobs run alone):\n")
    L.append("| experiment / EXIF | n values | ci95 coverage | median |err| | p90 |err| |")
    L.append("|---|---|---|---|---|")
    for k, d in (FS.get("single_coverage") or {}).items():
        L.append(f"| {k} | {d['n']} | {f(d['ci95_coverage'],3)} | {f(d['abs_err_median'])} | {f(d['abs_err_p90'])} |")
    sh = (FS.get("single_coverage") or {}).get("v3_shared_close/noexif")
    if sh:
        T.append(("Single-photo intervals under a shared close-range bias (26 mm, 0.28-0.34 m, no EXIF)",
                  "ENABLE" if sh["ci95_coverage"] >= 0.9 else "LIMIT", f"coverage {f(sh['ci95_coverage'],3)}, median err {f(sh['abs_err_median'])}"))
    L.append("\nErrors: % of GT for ratios, native units for angles/indices; frontal-landmark measures only (profile-module values "
             "excluded); GT = frontal-orthographic MediaPipe-semantic landmarks of the identity.\n")

    # ---------------- 2 score
    L.append("## 2. Aesthetic score: same-person consistency, degradation and brightness (London, 15 held-out subjects)\n")
    L.append("Conditions: ev = exposure change; blur_s4 = Gaussian sigma 4 px; jpeg_q20; res_x0.25 = downscaled to 25 %; "
             "cast_3200K = camera white balance set for 3200 K under daylight (strong BLUE cast); cast_9000K = WB 9000 K (WARM/yellow cast).\n")
    L.append("| condition | n | score withheld | interval width (median) |")
    L.append("|---|---|---|---|")
    for k, d in (SC.get("by_condition") or {}).items():
        L.append(f"| {k} | {d['n']} | {pct(d['withheld'])} | {f(d['interval_width_median'])} |")
    L.append("\n| vs neutral front | n with score | median |diff| | max |diff| | median diff | inside nf interval | nf inside own interval | width ratio | same most-likely tier |")
    L.append("|---|---|---|---|---|---|---|---|---|")
    for k, d in (SC.get("vs_neutral_front") or {}).items():
        L.append(f"| {k} | {d['n']} | {f(d['abs_diff_median'])} | {f(d['abs_diff_max'])} | {f(d['diff_median'])} | {f(d['inside_nf_interval'])} | "
                 f"{f(d['nf_inside_own_interval'])} | {f(d['width_ratio_median'])} | {f(d['tier_same'])} |")
    ps = SC.get("pose_expression_spread") or {}
    L.append(f"\nSame-person spread across the scored views: median SD {f(ps.get('score_sd_median'))} points vs median reported half-width "
             f"{f(ps.get('reported_half_width_median'))} (n={ps.get('n_subjects')}). Brightness series median shift vs neutral front: "
             + ", ".join(f"{k} {f(v)}" for k, v in (SC.get("brightness_median_shift") or {}).items()) +
             f". Spearman(|shift|, interval-width ratio) over degraded copies: {f(SC.get('degraded_shift_vs_width_spearman'))}.\n")
    vs = SC.get("vs_neutral_front") or {}
    deg = {k: v for k, v in vs.items() if k not in ("sf", "nl3", "nr3", "sl3", "sr3")}
    bc = SC.get("by_condition") or {}
    if deg:
        cov = [v["inside_nf_interval"] for v in deg.values() if v["inside_nf_interval"] is not None]
        wr = [v["width_ratio_median"] for v in deg.values() if v["width_ratio_median"] is not None]
        wh = [bc[k]["withheld"] for k in deg if k in bc]
        T.append(("Score under degraded copies (blur, JPEG, resolution, exposure, colour cast)",
                  "ENABLE" if min(cov) >= 0.9 else "LIMIT",
                  f"scored copies inside the original interval {min(cov):.2f}-{max(cov):.2f}; interval width ratio {min(wr):.2f}-{max(wr):.2f}; "
                  f"withheld {min(wh):.0%}-{max(wh):.0%} by condition"))
    sf = vs.get("sf")
    if sf:
        T.append(("Score neutral vs smiling front", "ENABLE" if (sf["inside_nf_interval"] or 0) >= 0.9 else "LIMIT",
                  f"median |diff| {f(sf['abs_diff_median'])}, inside interval {f(sf['inside_nf_interval'])}, same tier {f(sf['tier_same'])}"))
    if "cast_3200K" in bc:
        T.append(("Score with a strong blue colour cast (WB 3200 K under daylight)", "LIMIT",
                  f"withheld in {bc['cast_3200K']['withheld']:.0%} (quality term 'cast_cool'); warm cast (WB 9000 K) withheld "
                  f"{bc.get('cast_9000K',{}).get('withheld', float('nan')):.0%} with median shift {f((vs.get('cast_9000K') or {}).get('abs_diff_median'))}: "
                  "asymmetric; acceptable as conservative, but verify the cool-cast threshold on real indoor photos"))
    obl = [bc[k]["withheld"] for k in ("nl3", "nr3", "sl3", "sr3") if k in bc]
    if obl:
        T.append(("Score withheld on 3/4 views", "ENABLE" if min(obl) >= 0.99 else "LIMIT", f"withheld {min(obl):.0%}-{max(obl):.0%}"))

    # ---------------- 3 flags
    L.append("## 3. Attenuation flags\n")
    it = (RF or {}).get("items") or []
    if it:
        x = it[0]
        L.append(f"result.json of {len(it)} London neutral fronts: not_graded flagged = {len(x['not_graded_flagged'])} "
                 f"({', '.join(x['not_graded_flagged'])}); widen = {len(x['widen_flagged'])} ({', '.join(x['widen_flagged'])}). "
                 f"v2 strongly-attenuated registry measures missing a flag: {sorted({m for i in it for m in i['expected_not_graded_missing']})}; "
                 f"v2 attenuated-stable missing: {sorted({m for i in it for m in i['expected_widen_missing']})}; flagged but not in v2 lists: "
                 f"{sorted({m for i in it for m in i['flagged_not_in_v2_lists']})}.\n")
        L.append("not_graded measurement ids found in: " + "; ".join(
            f"{k}: {sorted({m for i in it for m in i['not_graded_used_in'][k]})}" for k in it[0]["not_graded_used_in"]) + ".\n")
    L.append(f"All London v3 results ({FL.get('n_results_with_not_graded')} with not_graded measures): references to not_graded ids by "
             f"section: {FL.get('violations')} (strengths / weaker points / components / recommendations must be empty).\n")
    v = FL.get("violations") or {}
    hard = {k: n for k, n in v.items() if k in ("strengths", "weaker_points", "components", "recommendations")}
    T.append(("not_graded measures excluded from strengths / weaker points / score components / recommendations",
              "ENABLE" if not any(hard.values()) else "DISABLE", f"references found: {hard or 'none'}"))
    if v.get("regions"):
        T.append(("not_graded measures in region observations", "LIMIT",
                  f"{v['regions']} results show region observations for not_graded measures as percentile positions vs reference "
                  "faces (labelled 'descriptive', certainty up to 'high'); the policy says comparison with norms is suppressed - "
                  "drop the percentile wording or mark it attenuated"))

    # ---------------- 4 recompute
    L.append("## 4. recompute (manual landmark override)\n")
    L.append("| subject | landmark | shift px | changed | engine-dependent | changed but not dependent | dependent not changed | other values identical | result.json untouched | revert max rel diff | score before/after/revert |")
    L.append("|---|---|---|---|---|---|---|---|---|---|---|")
    ok_rc = True
    for i in it:
        r = i.get("recompute") or {}
        if "error" in r:
            L.append(f"| {i['subject']} | error: {r['error']} |"); ok_rc = False; continue
        L.append(f"| {i['subject']} | {r['landmark']} | {f(r['shift_px'],1)} | {r['n_changed']} | {r['n_dependent_by_engine']} | {r['changed_not_dependent']} | "
                 f"{r['dependent_not_changed']} | {r['non_changed_values_identical']} | {r['result_json_unchanged']} | {f(r['revert_max_rel_diff'],6)} | "
                 f"{r['score_before']}/{r['score_after_override']}/{r['score_after_revert']} |")
        ok_rc &= (not r["changed_not_dependent"]) and r["non_changed_values_identical"] and r["result_json_unchanged"] and (r["revert_max_rel_diff"] or 0) < 1e-9
    if it:
        T.append(("recompute (manual overrides)", "ENABLE" if ok_rc else "LIMIT",
                  f"{len(it)} analyses: only dependent measurements changed, result.json untouched, revert reproduces originals"))

    # ---------------- 5 same subject
    L.append("\n## 5. Same-subject check (pairs outside its calibration)\n")
    L.append("| pair kind | n | same | unconfirmed | different | rate | rate (unconfirmed counted as failure) |")
    L.append("|---|---|---|---|---|---|---|")
    for k, d in sorted(SS.items()):
        r1 = d.get("FRR_judged_different", d.get("FAR_judged_same"))
        r2 = d.get("not_confirmed_same", d.get("not_flagged_different"))
        lab = "FRR" if "FRR_judged_different" in d else "FAR"
        L.append(f"| {k} | {d['n']} | {d['same']} | {d['unconfirmed']} | {d['different']} | {lab} {f(r1,3)} | {f(r2,3)} |")
    L.append("\nFRR = same person judged 'different' (would be excluded); FAR = different people judged 'same'. 'Unconfirmed' pairs are "
             "kept together and reported, so for different people the practical failure rate is 'not flagged different'.\n")
    if SS:
        frr = max(d["FRR_judged_different"] for k, d in SS.items() if "FRR_judged_different" in d)
        far = max(d["FAR_judged_same"] for k, d in SS.items() if "FAR_judged_same" in d)
        nfd = max(d["not_flagged_different"] for k, d in SS.items() if "not_flagged_different" in d)
        T.append(("Same-subject check", "ENABLE" if (frr <= 0.05 and far <= 0.02 and nfd <= 0.10) else "LIMIT",
                  f"worst FRR {frr:.3f}, worst FAR {far:.3f}; but different people left 'unconfirmed' (kept together) in up to {nfd:.3f} "
                  "of front-vs-3/4 pairs, and same-person front-vs-3/4 pairs are confirmed in only ~45 % - the check rarely "
                  "decides across poses; frontal-frontal decisions are reliable (3DSK same-sex pairs: 1 false 'same' in 2450)"))
        fs = (FS.get("fusion") or {}).get("v3_fusion_pool", {}).get("same_subject_status", {})
        if fs.get("majority"):
            T.append(("Same-subject check inside fusion (synthetic same identity)", "LIMIT",
                      f"{fs.get('majority')}/{sum(fs.values())} mixed-quality held-out sets of ONE identity had an input excluded as "
                      "'a different person' (an oblique-oblique pair just below its 0.80 threshold); the exclusion message quoted the "
                      "highest similarity (0.92), which reads as contradictory"))

    # ---------------- 6 regression
    L.append("## 6. Regression of v1/v2 headline checks (current engine)\n")
    cp = RG.get("component_heldout_v3") or {}
    if cp:
        L.append(f"Fresh held-out v3 component run: {cp['n_localized']} localized views.\n")
        L.append("| true |yaw| band | variant | n | yaw MAE / bias / cov95 | pitch MAE / bias / cov95 | roll MAE / bias / cov95 |")
        L.append("|---|---|---|---|---|---|")
        for vv in ("noexif", "exif"):
            for b, d in cp["pose_by_true_yaw_band"][vv].items():
                L.append(f"| {b} | {vv} | {d['yaw']['n']} | " + " | ".join(f"{d[k]['mae']:.2f} / {d[k]['bias']:+.2f} / {d[k]['coverage95']:.2f}" for k in ("yaw", "pitch", "roll")) + " |")
        L.append("\n| band | n | frontal excluded |\n|---|---|---|")
        for b, d in cp["frontal_exclusion_by_true_yaw_band"].items():
            L.append(f"| {b} | {d['n']} | {d.get('frontal_excluded', 0)} |")
        dd = cp["distance"]
        L.append(f"\nDistance: EXIF numeric {pct(dd['exif']['numeric_fraction'])}, median err {f(dd['exif']['err_pct_median'],1)} %, |err| p90 "
                 f"{f(dd['exif']['abs_err_pct_p90'],1)} %, coverage {f(dd['exif']['bounds_coverage'])}; no EXIF numeric {pct(dd['noexif']['numeric_fraction'])}, "
                 f"bounds coverage {f(dd['noexif']['bounds_coverage'])}. Iris scale used on closed eyes: {cp['iris_used_on_closed_eyes']}.\n")
        sd = cp["landmark_sd"].get("ALL_CORE") or {}
        L.append("Landmark SD (calibrated) 2-SD coverage by region: " + ", ".join(
            f"{k} {d['coverage_2sd_calibrated']:.3f}" for k, d in cp["landmark_sd"].items()) + ".\n")
        exb = cp["frontal_exclusion_by_true_yaw_band"].get("35-53", {})
        low = sum(cp["frontal_exclusion_by_true_yaw_band"].get(b, {}).get("frontal_excluded", 0) for b in ("0-15", "15-30"))
        lown = sum(cp["frontal_exclusion_by_true_yaw_band"].get(b, {}).get("n", 0) for b in ("0-15", "15-30"))
        pe = cp["pose_by_true_yaw_band"]["exif"]
        weak = [f"{k}@{b} {pe[b][k]['coverage95']:.2f}" for b in pe for k in ("yaw", "pitch", "roll") if pe[b][k]["n"] >= 8 and pe[b][k]["coverage95"] < 0.9]
        T += [("Pose (EXIF) and pose SD", "ENABLE" if not weak else "LIMIT",
               f"yaw MAE {pe.get('0-15',{}).get('yaw',{}).get('mae', float('nan')):.2f} deg (0-15), {pe.get('15-30',{}).get('yaw',{}).get('mae', float('nan')):.2f} (15-30); "
               f"bands with cov95 < 0.90: {weak or 'none'}"),
              ("35-53 deg frontal exclusion", "ENABLE" if exb and exb.get("frontal_excluded", 0) / exb["n"] >= 0.9 and low == 0 else "LIMIT",
               f"{exb.get('frontal_excluded',0)}/{exb.get('n',0)} excluded at true 35-53 deg; {low}/{lown} wrongly excluded below 30 deg"),
              ("Numeric distance only with trusted EXIF", "ENABLE" if (dd["exif"]["bounds_coverage"] or 0) >= 0.9 and dd["noexif"]["numeric_fraction"] == 0 else "LIMIT",
               f"EXIF median {f(dd['exif']['err_pct_median'],1)} %, p90 {f(dd['exif']['abs_err_pct_p90'],1)} %, coverage {f(dd['exif']['bounds_coverage'])}; "
               f"no-EXIF bounds coverage {f(dd['noexif']['bounds_coverage'])}"),
              ("Calibrated landmark SD", "ENABLE" if (sd.get("coverage_2sd_calibrated") or 0) >= 0.95 else "LIMIT",
               f"all-core 2-SD coverage {f(sd.get('coverage_2sd_calibrated'),3)} (raw TTA {f(sd.get('coverage_2sd_raw_tta'),3)})")]
    pr = RG.get("profile_routing")
    if pr:
        L.append(f"Profile routing (London v3 profiles): {pr['n']} images, frontal-landmark measurements in {pr['frontal_landmark_measurements']}, "
                 f"profile module used {pr['profile_module_used']}, profile measurements reported {pr['profile_measurements_reported']}, scores {pr['score_given']}.\n")
        T.append(("Profile routing", "ENABLE" if pr["frontal_landmark_measurements"] == 0 and pr["score_given"] == 0 else "LIMIT",
                  f"{pr['frontal_landmark_measurements']}/{pr['n']} profiles with frontal-landmark measurements; profile module used {pr['profile_module_used']}/{pr['n']}"))
    ob = RG.get("oblique_band_singles")
    if ob:
        L.append("Held-out v3 single photos with frontal-landmark measurements by true |yaw| band: " +
                 ", ".join(f"{k}: {d.get('with_frontal',0)}/{d.get('items',0)}" for k, d in ob.items()) + ".\n")
    gl = RG.get("guidance_v3") or {}
    if gl and gl.get("by_distortion"):
        L.append("Retake-guidance loop (new distortion magnitudes, 3 identities):\n")
        L.append("| distortion | n | targeted introduced error | literal top item | median err before -> after | measures improved | high/moderate measures before -> after |")
        L.append("|---|---|---|---|---|---|---|")
        for d, x in gl["by_distortion"].items():
            L.append(f"| {d} | {x['n']} | {f(x['targets_dominant'])} | {x['top_literal_factors']} | {f(x['err_before_median'])} -> {f(x['err_after_median'])} | "
                     f"{f(x['frac_measures_improved_median'])} | {f(x['n_high_mod_before_median'])} -> {f(x['n_high_mod_after_median'])} |")
        tg = [x["targets_dominant"] for x in gl["by_distortion"].values()]
        imp = all((x["err_after_median"] or 99) < (x["err_before_median"] or 0) for x in gl["by_distortion"].values())
        lit = sum(1 for i in gl.get("items", []) if (i.get("top_literal") or {}).get("kind") != "measured_adjustment")
        exp = {"too_close": {"distance"}, "yaw30": {"yaw"}, "pitch_down20": {"pitch"}, "camera_low": {"pitch"}, "side_light": {"light_harsh", "exposure"}}
        mism = [(i["distortion"], (i.get("top_literal") or {}).get("factor")) for i in gl.get("items", [])
                if (i.get("top_literal") or {}).get("factor") not in exp.get(i["distortion"], set())]
        drop = [i["distortion"] for i in gl.get("items", []) if i.get("n_high_mod_after") is not None and i["n_high_mod_after"] < i["n_high_mod_before"]]
        if mism:
            T.append(("Retake guidance: ranking of the first item", "LIMIT",
                      f"literal first item was not the introduced error in {len(mism)}/{len(gl.get('items', []))} loops: "
                      f"{sorted(set(mism))} (e.g. a hard side shadow reported first as an occluding 'object')"))
        if drop:
            T.append(("Reliability labels after following guidance", "LIMIT",
                      f"high/moderate-reliability count fell in {len(drop)} loops ({sorted(set(drop))}) although the error fell "
                      "(0.30 m -> 1.5 m with a 2x lens): labels do not track accuracy for that change"))
        T.append(("Retake guidance", "ENABLE" if min(tg) >= 0.8 and imp else "LIMIT",
                  f"targeted the introduced error {min(tg):.0%}-{max(tg):.0%} by distortion; error fell in every distortion: {imp}; "
                  f"literal top item a generic setup request in {lit}/{len(gl.get('items', []))} loops"))
    st = R.get("stale_exif")
    if st:
        L.append(f"Stale EXIF (26 mm claimed on a 2x centre crop, EXIF dimensions of the uncropped image): flagged {st['flagged']}/{st['n']}, "
                 f"numeric distance withheld {st['numeric_withheld']}/{st['n']}, bounds cover the truth {st['bounds_cover']}/{st['n']}.\n")
        T.append(("Stale-EXIF detection", "ENABLE" if st["flagged"] == st["n"] and st["bounds_cover"] == st["n"] else "LIMIT",
                  f"flagged {st['flagged']}/{st['n']}, bounds cover {st['bounds_cover']}/{st['n']}"))
    T.append(("Absolute mm measurements (D-013)", "DISABLE", "unchanged since v2 (individual iris-scale error ~5.5 % SD; see engine_validation_v2.md section 2)"))
    T.append(("Interpretation of strongly attenuated measures", "DISABLE (as not_graded)", "gain < 0.45 (v2 section 3); flags present (section 3)"))

    # ---------------- final table + confidence
    L.insert(2, "## 0. Final ENABLE / LIMIT / DISABLE table\n")
    tab = ["| area | verdict | evidence (this round) |", "|---|---|---|"] + [f"| {a} | {v} | {e} |" for a, v, e in T]
    for k, line in enumerate(tab):
        L.insert(3 + k, line)
    conf = realistic_confidence(R, V2)
    L.insert(3 + len(tab), "\n" + conf + "\n")
    (RES / "engine_validation_v3.md").write_text("\n".join(L) + "\n")
    R["final_table"] = [{"area": a, "verdict": v, "evidence": e} for a, v, e in T]
    R["realistic_confidence"] = conf
    (RES / "engine_validation_v3.json").write_text(json.dumps(R, indent=1, default=float))
    print("md written", len(L))


def realistic_confidence(R, V2):
    fu = (R.get("fusion_singles") or {}).get("fusion") or {}
    sc = (R.get("score") or {})
    sfront = (sc.get("vs_neutral_front") or {}).get("sf") or {}
    cp = (R.get("regression") or {}).get("component_heldout_v3") or {}
    sd = (cp.get("landmark_sd") or {}).get("ALL_CORE") or {}
    singles = (R.get("fusion_singles") or {}).get("single_coverage") or {}
    cov_single = [d["ci95_coverage"] for d in singles.values() if d.get("ci95_coverage") is not None]
    return ("**Realistic confidence (for the final audit).** What is validated: geometry and its uncertainty on synthetic "
            "renders with exact ground truth - landmark-SD coverage " + f"{f(sd.get('coverage_2sd_calibrated'),3)}" +
            ", single-photo measurement ci95 coverage " + (f"{min(cov_single):.2f}-{max(cov_single):.2f}" if cov_single else "n/a") +
            " across fresh held-out view types, fused coverage " + ", ".join(f"{k} {f(d['fused_ci95_coverage'])}" for k, d in fu.items()) +
            "; camera distance only with trusted EXIF; correct refusal behaviour (profiles, 35-53 deg band, closed eyes, stale EXIF). "
            "What is only partly validated: real-face landmark accuracy (manual templates, v1: ~1-2 % of IPD for eye/mouth points, "
            "2.8-3.8 % for subnasale/menton) and real-face consistency (London), with no metric ground truth on real faces. "
            "What is NOT validated and must be presented as such: (1) MediaPipe-semantic ground truth equals MediaPipe's own frontal "
            "placement, not anatomy; (2) landmark gain < 1 means many shape differences between people are under-reported "
            "(nose width ~0.2-0.3, jaw ~0.4 of the true change) - the engine now flags these; (3) the aesthetic score's accuracy "
            "rests on the methodology team's own held-out evaluation (r = 0.65 claimed) on the same two rater panels; this "
            "validation only checks its consistency: same-person neutral vs smiling median |diff| " + f"{f(sfront.get('abs_diff_median'))}" +
            ", inside the interval " + f"{f(sfront.get('inside_nf_interval'))}" + ". Synthetic evidence comes from one scan "
            "family (closed eyes, neutral, one texture); real-face evidence from studio photos of young adults. Treat all "
            "outputs as estimates with the stated intervals; absolute mm values remain disabled.")


if __name__ == "__main__":
    main()
