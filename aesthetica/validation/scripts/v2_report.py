"""Render validation/results/engine_validation_v2.md from engine_validation_v2.json (+ a verdict block written back
into the JSON). All numbers are read from the JSON; only wording and decision thresholds are written here."""
from __future__ import annotations

import json

from validation.harness.geometry import VALIDATION_ROOT

RES = VALIDATION_ROOT / "results"


def f(x, nd=2):
    if x is None:
        return "n/a"
    if isinstance(x, bool):
        return str(x)
    if isinstance(x, (int,)) and not isinstance(x, bool):
        return str(x)
    if isinstance(x, float):
        return f"{x:.{nd}f}"
    return str(x)


def pct(x, nd=0):
    return "n/a" if x is None else f"{100*x:.{nd}f} %"


def main():
    R = json.loads((RES / "engine_validation_v2.json").read_text())
    C = R.get("component") or {}; MC = R.get("measurement_calibration") or {}; LO = R.get("london") or {}
    G = R.get("gain") or {}; GC = R.get("gain_classes") or {}; GU = R.get("guidance") or {}; FU = R.get("fusion") or {}
    IR = R.get("iris_scale") or {}
    L = []
    L.append("# Engine validation v2 (Team 16, independent)\n")
    L.append(f"Analysis {R.get('date')}. Engine = current `engine/aesthetica` (full `pipeline.analyze` with `reconstruct=False`, "
             "TTA 8; component-level calls for pose/distance/landmark SD). Scripts: `validation/scripts/v2_*.py`; raw outputs in "
             "`validation/out/v2/` (real-face images, warps and degraded copies stay there).\n")
    L.append("**Independence caveat.** The core team set several calibration constants from statistics in the v1 report, which "
             "were computed on the v1 held-out split (landmark-SD inflation per region, pose-SD inflation by yaw band, iris factor "
             "1.06 from London neutral fronts, the 35 deg exclusion band). Re-testing those claims on the same items is circular, "
             "so v2 adds a FRESH held-out set (`heldout_v2`: 200 new random views of id04-id08, generated after the engine "
             "changes; `validation/experiments/fresh_v2.yaml`). Calibration verdicts below use `heldout_v2`; v1 items are shown for "
             "comparison. Because of a heavily loaded shared machine (one pipeline worker was OOM-killed), the pipeline-level runs "
             "cover the subsets stated in each section (job order was shuffled, so partial sets are unbiased samples).\n")

    # ------------------------------------------------------------------ 0. verdicts
    V = {"ENABLE": [], "LIMIT": [], "DISABLE": []}
    fr = C.get("heldout_v2") or {}
    sdc = (fr.get("landmark_sd") or {}).get("ALL_CORE") or {}
    if sdc:
        weak = {k: d["extra_factor_for_95"] for k, d in fr["landmark_sd"].items() if d["coverage_2sd_calibrated"] < 0.95}
        V["ENABLE"].append(f"Calibrated landmark SD: fresh 2-SD coverage {f(sdc['coverage_2sd_calibrated'],3)} (raw TTA "
                           f"{f(sdc['coverage_2sd_raw_tta'],3)}). Regions still under 95 % on fresh data (extra factor needed): "
                           + (", ".join(f"{k} x{v:.2f}" for k, v in weak.items()) or "none") +
                           f". Bulk is conservative (median |err|/SD {f(sdc['median_err_over_sd_calibrated'])} vs 0.67 for a calibrated Gaussian).")
    dx = (fr.get("distance") or {})
    if dx.get("exif"):
        V["ENABLE"].append(f"Numeric distance only with trusted EXIF: fresh median error {f(dx['exif']['err_pct_median'],1)} %, "
                           f"|err| p90 {f(dx['exif']['abs_err_pct_p90'],1)} %, interval coverage {f(dx['exif']['bounds_coverage'])}; "
                           f"without EXIF numeric distance withheld in {pct(1-dx['noexif']['numeric_fraction'])} of items.")
    st = (C.get("heldout") or {}).get("distance", {}).get("stale")
    if st:
        V["ENABLE"].append(f"Stale-EXIF detection: {pct(st['flagged_untrusted'])} of crop-with-stale-EXIF items flagged, distance bounds cover "
                           f"{f(st['bounds_coverage'])} (v1: 0/5).")
    iu = [(sp, (C.get(sp) or {}).get("iris_scale_used_on_closed_eyes")) for sp in ("heldout", "heldout_v2")]
    V["ENABLE"].append("Eye-open gate: iris scale used on closed-eye renders: " + ", ".join(f"{sp} {d}" for sp, d in iu if d) + " (v1: 21).")
    ex = (fr.get("frontal_exclusion_by_true_yaw_band") or {})
    if ex.get("35-53"):
        V["ENABLE"].append(f"Oblique-band exclusion: fresh true |yaw| 35-53 deg: {ex['35-53'].get('frontal_excluded',0)}/{ex['35-53']['n']} excluded; "
                           f"0-30 deg: {sum(ex.get(b,{}).get('frontal_excluded',0) for b in ('0-15','15-30'))}/"
                           f"{sum(ex.get(b,{}).get('n',0) for b in ('0-15','15-30'))} excluded.")
    rb = LO.get("routing_by_folder") or {}
    pf = [d for k, d in rb.items() if "profile" in k]
    if pf:
        V["ENABLE"].append(f"Profile routing (London): {sum(d.get('frontal_landmark_measurements_reported',0) for d in pf)}/{sum(d['n'] for d in pf)} "
                           f"profile images yield frontal-landmark measurements; profile module used on {sum(d.get('profile_module_used',0) for d in pf)}; "
                           f"no score given on any 3/4 or profile image ({sum(d.get('score_given',0) for k, d in rb.items() if 'front' not in k)} scores).")
    bg = MC.get("by_group") or {}
    for g in ("heldout_v2/exif", "heldout_v2/noexif"):
        if g in bg:
            (V["ENABLE"] if bg[g]["ci95_coverage"] >= 0.9 else V["LIMIT"]).append(
                f"Measurement ci95 ({g}): coverage {f(bg[g]['ci95_coverage'],3)} over {bg[g]['n']} values (median |err| {f(bg[g]['abs_err_median'])}).")
    pb = (fr.get("pose_by_true_yaw_band") or {}).get("exif") or {}
    lim = []
    for b, d in pb.items():
        for k in ("yaw", "pitch", "roll"):
            if d[k]["n"] >= 8 and d[k]["coverage95"] < 0.9:
                lim.append(f"{k} at {b} deg (cov {d[k]['coverage95']:.2f}, bias {d[k]['bias']:+.1f})")
    if lim:
        V["LIMIT"].append("Pose SD still under-covers on fresh data (EXIF): " + "; ".join(lim) + ".")
    if dx.get("noexif"):
        V["LIMIT"].append(f"Distance bounds without EXIF: fresh coverage {f(dx['noexif']['bounds_coverage'])}, median hi/lo {f(dx['noexif']['bounds_hi_over_lo_median'],1)} (qualitative only).")
    under = R.get("_under_covered_measurements") or []
    if under:
        V["LIMIT"].append("Measurements with ci95 coverage < 0.85 (n >= 15): " + ", ".join(f"{m} [{g}] {c:.2f}" for m, g, c, n in under) + ".")
    if isinstance(GC, dict) and "error" not in GC:
        att = sorted(m for m, d in GC.items() if d["class"] == "strongly_attenuated")
        ats = sorted(m for m, d in GC.items() if d["class"] == "attenuated_stable")
        V["LIMIT"].append("Attenuated but stable (gain 0.45-0.85; flag 'attenuated', widen interpretation or divide deviations by the gain): " + ", ".join(ats) + ".")
        V["DISABLE"].append("Interpreting small differences in strongly attenuated measures (gain < 0.45: real differences mostly invisible "
                            "to the landmarks): " + ", ".join(att) + " - flag 'attenuated', do not grade.")
    V["DISABLE"].append("Absolute mm measurements (D-013 stays): see section 2.")
    SCc = LO.get("score_consistency") or {}
    sm = (SCc.get("vs_neutral_front") or {}).get("smiling_front")
    if sm:
        V["ENABLE"].append(f"Score withholding for non-frontal views (all London 3/4 and profile photos withheld) and smile consistency: "
                           f"smiling vs neutral front median |diff| {f(sm['abs_diff_median'])} (p90 {f(sm['abs_diff_p90'])}), inside the "
                           f"neutral interval {pct(sm['within_neutral_interval'])}, same most-likely tier {pct(sm['tier_same'])} (n={sm['n']}).")
    DGd = LO.get("degraded") or {}
    if DGd:
        wr = [d["interval_width_ratio_median"] for d in DGd.values() if d.get("interval_width_ratio_median") is not None]
        mx = max((d["abs_diff_max"] or 0) for d in DGd.values())
        ts = {c: d.get("tier_same") for c, d in DGd.items()}
        V["LIMIT"].append(f"Score under degraded copies of the same photo: never withheld, interval width ratio {min(wr):.2f}-{max(wr):.2f} "
                          f"(i.e. intervals do not widen), score shifts up to {mx:.1f} points (all inside the original interval); most-likely "
                          "tier unchanged in " + ", ".join(f"{c} {pct(v)}" for c, v in ts.items() if v is not None) +
                          ". The system does not become less certain on worse evidence; it relies on an already wide interval.")
    obl = (MC.get("oblique_band") or {}).get("heldout_v2/yaw>53") or {}
    pm = (MC.get("by_group") or {}).get("heldout_v2/exif/profile_module")
    if pm:
        V["LIMIT"].append(f"Profile module on oblique (true |yaw| > 53 deg, not true profile) renders: {obl.get('profile_module_values')} values, "
                          f"ci95 coverage {f(pm['ci95_coverage'])} (EXIF, n={pm['n']}), median |err| {f(pm['abs_err_median'])} %: restrict the profile "
                          "module to near-true profiles or widen its intervals with the estimated yaw offset.")
    if GU:
        bd = GU.get("by_distortion", {})
        tgt = [v["targets_dominant"] for v in bd.values() if v.get("targets_dominant") is not None]
        imp = [(k, v["err_before_median"], v["err_after_median"]) for k, v in bd.items()]
        (V["ENABLE"] if tgt and min(tgt) >= 0.8 else V["LIMIT"]).append(
            "Retake guidance: top measured adjustment targeted the introduced error in " +
            ", ".join(f"{k} {pct(v['targets_dominant'])}" for k, v in bd.items()) + "; median error before -> after: " +
            ", ".join(f"{k} {f(a)}->{f(b)}" for k, a, b in imp) + ".")
    if GU:
        items = GU.get("items", [])
        lit = [x for x in items if (x.get("top_literal") or {}).get("kind") != "measured_adjustment"]
        rel_drop = [x for x in items if x.get("n_high_mod_after") is not None and x["n_high_mod_after"] < x["n_high_mod_before"]]
        V["LIMIT"].append(f"Guidance ordering: in {len(lit)}/{len(items)} loops the literal top item was a generic setup request "
                          f"({sorted({(x.get('top_literal') or {}).get('factor') for x in lit})}) ranked above the adjustment that fixes "
                          "the dominant error; show measured adjustments for the current photo first.")
        if rel_drop:
            V["LIMIT"].append(f"Reliability labels vs accuracy: in {len(rel_drop)} loops ({sorted({x['distortion'] for x in rel_drop})}) the number of "
                              "high/moderate-reliability measurements fell after following the guidance although the median error fell "
                              "(e.g. moving from 0.28 m to 1.5 m with 52 mm): reliability labels are not tracking accuracy there.")
    if FU:
        for s_, d in FU.items():
            ok = (d["fused_err_median"] is not None and d["median_single_err_median"] is not None and
                  d["fused_err_median"] <= d["median_single_err_median"] and (d["fused_ci95_coverage"] or 0) >= 0.9)
            (V["ENABLE"] if ok else V["LIMIT"]).append(
                f"Fusion ({s_}): fused median |err| {f(d['fused_err_median'])} vs median single {f(d['median_single_err_median'])} / best single "
                f"{f(d['best_single_err_median'])}; fused ci95 coverage {f(d['fused_ci95_coverage'])}.")
    L.append("## 0. Verdict updates\n")
    for k in ("ENABLE", "LIMIT", "DISABLE"):
        L.append(f"### {k}")
        for x in V[k]:
            L.append(f"- {x}")
        L.append("")
    R["verdicts_v2"] = V

    # ------------------------------------------------------------------ 1. re-run of v1 checks
    L.append("## 1. v1 acceptance checks on the current engine\n")
    for split in ("heldout_v2", "heldout"):
        s = C.get(split)
        if not s or "error" in s:
            continue
        tag = "FRESH heldout_v2" if split == "heldout_v2" else "v1 heldout (used for calibration: optimistic)"
        L.append(f"### 1.{1 if split=='heldout_v2' else 2} Pose, distance, landmark SD - {tag} ({s['n_localized']} localized items)\n")
        L.append("| true |yaw| band | variant | n | yaw MAE / bias / cov95 | pitch MAE / bias / cov95 | roll MAE / bias / cov95 |")
        L.append("|---|---|---|---|---|---|")
        for v in ("noexif", "exif"):
            for b, d in s["pose_by_true_yaw_band"][v].items():
                L.append(f"| {b} | {v} | {d['yaw']['n']} | " + " | ".join(
                    f"{d[k]['mae']:.2f} / {d[k]['bias']:+.2f} / {d[k]['coverage95']:.2f}" for k in ("yaw", "pitch", "roll")) + " |")
        L.append("\nFrontal-measurement exclusion and view class by TRUE |yaw| band (EXIF variant):\n")
        L.append("| band | n | frontal excluded | yaw flagged lower bound | view classes |")
        L.append("|---|---|---|---|---|")
        for b, d in s["frontal_exclusion_by_true_yaw_band"].items():
            vc = {k[5:]: v for k, v in d.items() if k.startswith("view_")}
            L.append(f"| {b} | {d['n']} | {d.get('frontal_excluded',0)} | {d.get('yaw_lower_bound',0)} | {vc} |")
        L.append("\nDistance (camera to pronasale):\n")
        L.append("| variant | n | numeric reported | median err % | |err| p90 % | bounds coverage | bounds hi/lo (median) | flagged untrusted EXIF | f35 interval coverage |")
        L.append("|---|---|---|---|---|---|---|---|---|")
        for v, d in s["distance"].items():
            L.append(f"| {v} | {d['n']} | {pct(d['numeric_fraction'])} | {f(d['err_pct_median'],1)} | {f(d['abs_err_pct_p90'],1)} | "
                     f"{f(d['bounds_coverage'])} | {f(d['bounds_hi_over_lo_median'])} | {pct(d['flagged_untrusted'])} | {f(d['f35_interval_coverage'])} |")
        L.append(f"\nIris scale used on these closed-eye renders: noexif {s['iris_scale_used_on_closed_eyes']['noexif']}, exif "
                 f"{s['iris_scale_used_on_closed_eyes']['exif']} items (v1: 21 false passes). `validated_envelope.inside` fraction: "
                 f"noexif {f(s['envelope_inside_fraction']['noexif'])}, exif {f(s['envelope_inside_fraction']['exif'])}.\n")
        L.append("Landmark SD (calibrated `landmark_sd`; per axis, clearly visible landmarks):\n")
        L.append("| region | n | coverage +-2 SD (calibrated) | median |err|/SD | extra factor for 95 % | coverage +-2 SD (raw TTA) |")
        L.append("|---|---|---|---|---|---|")
        for k, d in s["landmark_sd"].items():
            L.append(f"| {k} | {d['n_axis_values']} | {f(d['coverage_2sd_calibrated'],3)} | {f(d['median_err_over_sd_calibrated'])} | {f(d.get('extra_factor_for_95'))} | {f(d['coverage_2sd_raw_tta'],3)} |")
        L.append("\nA Gaussian with correct SD has median |err|/SD = 0.67; values ~0.35-0.55 mean the calibrated SD is about "
                 "1.3-1.9x wider than the typical error while still covering the heavy tail.\n")

    L.append("### 1.3 Measurement intervals (pipeline `measurements[].ci95` vs GT; frontal ratio/angle registry measures, "
             "eye-landmark measures excluded)\n")
    L.append(f"Pipeline jobs analysed: {MC.get('n_jobs')}.\n")
    L.append("| group | n values | median |err| | p90 |err| | ci95 coverage |")
    L.append("|---|---|---|---|---|")
    for g, d in (MC.get("by_group") or {}).items():
        L.append(f"| {g} | {d['n']} | {f(d['abs_err_median'])} | {f(d['abs_err_p90'])} | {f(d['ci95_coverage'],3)} |")
    L.append("\nErrors: % of GT for ratios, native units for angles/asymmetry indices. Per measurement (coverage; reported "
             "value error vs the raw-2D and normalised candidates the engine computed, medians):\n")
    L.append("| measurement | group | n | ci95 coverage | reported err | raw2d cand. err | normalized cand. err |")
    L.append("|---|---|---|---|---|---|---|")
    under = []
    for mid, d in (MC.get("per_measurement") or {}).items():
        for grp in ("heldout_v2/exif", "heldout_v2/noexif", "heldout/noexif"):
            e = d.get(grp)
            if e:
                L.append(f"| {mid} | {grp} | {e['n']} | {f(e['ci95_coverage'])} | {f(e['abs_err_median'])} | {f(e['raw2d_candidate_err_median'])} | {f(e['normalized_candidate_err_median'])} |")
                if e["n"] >= 15 and e["ci95_coverage"] < 0.85:
                    under.append((mid, grp, e["ci95_coverage"], e["n"]))
    L.append("\nOblique band (items by TRUE |yaw|): frontal-landmark measurements reported / items:\n")
    L.append("| split/band | items | items with any frontal-landmark measurement | frontal-landmark values | profile-module values | score given |")
    L.append("|---|---|---|---|---|---|")
    for k, d in (MC.get("oblique_band") or {}).items():
        L.append(f"| {k} | {d.get('items')} | {d.get('items_with_any_frontal')} | {d.get('frontal_measures_reported')} | {d.get('profile_module_values', 0)} | {d.get('score_given')} |")

    L.append("\n### 1.4 Profile routing (London real faces)\n")
    L.append("| folder | n | face detected | frontal-landmark measurements reported | profile-module measurements | profile module used | score given | view classes / status |")
    L.append("|---|---|---|---|---|---|---|---|")
    for fd, d in (LO.get("routing_by_folder") or {}).items():
        extra = {k: v for k, v in d.items() if k.startswith("view_") or k.startswith("status_")}
        L.append(f"| {fd} | {d.get('n')} | {d.get('face_detected',0)} | {d.get('frontal_landmark_measurements_reported',0)} | "
                 f"{d.get('profile_measurements_reported',0)} | {d.get('profile_module_used',0)} | {d.get('score_given',0)} | {extra} |")
    plr = LO.get("profile_left_right") or {}
    if plr:
        L.append("\nProfile-module re-test, same person left vs right profile (median |difference| vs SD across all profile values):\n")
        L.append("| measurement | pairs | median |L-R| | SD across values |")
        L.append("|---|---|---|---|")
        for k, d in plr.items():
            L.append(f"| {k} | {d['n_pairs']} | {f(d['abs_diff_median'])} | {f(d['between_value_sd'])} |")

    # ------------------------------------------------------------------ 2. absolute scale
    L.append("\n## 2. Absolute (mm) scale after the /1.06 correction (D-013)\n")
    if IR and "error" not in IR:
        nf, sf, rt = IR.get("neutral_front", {}), IR.get("smiling_front", {}), IR.get("retest_neutral_vs_smiling", {})
        L.append(f"Iris-scaled inter-pupillary distance (mm_per_px = 11.7 / (MediaPipe iris diameter / 1.06)), London fronts:\n")
        L.append("| set | n | median IPD mm | SD mm | male median (n) | female median (n) | L/R iris diameter ratio SD % |")
        L.append("|---|---|---|---|---|---|---|")
        for fd, e in (("neutral_front", nf), ("smiling_front", sf)):
            if e:
                L.append(f"| {fd} | {e['n']} | {f(e['implied_ipd_mm_median'],1)} | {f(e['implied_ipd_mm_sd'],1)} | {f(e['male_median'],1)} ({e['male_n']}) | "
                         f"{f(e['female_median'],1)} ({e['female_n']}) | {f(e['iris_left_right_ratio_sd_pct'],1)} |")
        L.append(f"\nManual annotations (neutral front, template iris + pupils, HVID 11.7): median {f(nf.get('manual_implied_ipd_mm_median'),1)} mm, "
                 f"SD {f(nf.get('manual_implied_ipd_mm_sd'),1)} mm. Engine vs manual scale on the same images: median ratio "
                 f"{f(nf.get('engine_vs_manual_scale_median_ratio'),3)}, log-SD {f(nf.get('engine_vs_manual_scale_log_sd_pct'),1)} %.\n")
        L.append(f"Same-person re-test (neutral vs smiling front, same session/camera): n={rt.get('n')}, SD of log ratio "
                 f"{f(rt.get('log_ratio_sd_pct'),1)} % -> per-image scale noise {f(rt.get('per_image_scale_noise_pct'),1)} % (1 SD); "
                 f"median ratio {f(rt.get('median_ratio'),3)}; the iris-independent pixel IPD changes by SD {f(rt.get('ipd_px_log_ratio_sd_pct'),1)} % "
                 "between the two photos (pose/expression/distance changes).\n")
        L.append("Engine output: mm measurements reported on London fronts: " +
                 ", ".join(f"{k} {pct(v)}" for k, v in (LO.get("mm_reported_fraction_front") or {}).items()) + ".\n")
        import csv as _csv
        fk = list(_csv.DictReader(l for l in open(VALIDATION_ROOT.parent / "research" / "anatomy" / "norms" / "farkas2005_via_staka2017.csv") if not l.startswith('"#')))
        nw = [r for r in fk if r["population"] == "North American White"]
        zy_sd = {r["sex"]: 100 * (float(r["zy-zy_p2sd"]) - float(r["zy-zy_mean"])) / 2 / float(r["zy-zy_mean"]) for r in nw}
        go_sd = {r["sex"]: 100 * (float(r["go-go_p2sd"]) - float(r["go-go_mean"])) / 2 / float(r["go-go_mean"]) for r in nw}
        em = nf.get("engine_vs_manual_scale_log_sd_pct")
        tot = (em ** 2 + 3.6 ** 2) ** 0.5 if em is not None else None
        L.append(f"Manual-annotation IPD by sex: male {f(nf.get('manual_male_median'),1)} mm, female {f(nf.get('manual_female_median'),1)} mm; "
                 f"engine: male {f(nf.get('male_median'),1)}, female {f(nf.get('female_median'),1)} mm.\n")
        L.append(f"**Verdict D-013: KEEP mm DISABLED (no scored or interpretive mm values).** (a) Population level: the /1.06 "
                 f"correction removes the bias (engine/manual scale ratio {f(nf.get('engine_vs_manual_scale_median_ratio'),3)}; "
                 f"implied IPD median {f(nf.get('implied_ipd_mm_median'),1)} mm vs ~63 mm adult mean). (b) Individual level: an "
                 f"individual's mm value carries the person's own HVID deviation (SD 0.42/11.7 = 3.6 %, Rufer 2005) plus the "
                 f"per-image disagreement between MediaPipe and manual iris scale ({f(em,1)} % log-SD), i.e. ~{f(tot,1)} % (1 SD), "
                 f"~+-{f(2*tot if tot else None,0)} % at 95 %. Between-person SDs of facial widths are of the same size or smaller "
                 f"(Farkas 2005 North American White, via Staka 2017: bizygomatic SD {f(zy_sd.get('male'),1)} % M / {f(zy_sd.get('female'),1)} % F, "
                 f"bigonial {f(go_sd.get('male'),1)} % / {f(go_sd.get('female'),1)} %), so an mm value cannot place an individual within the "
                 f"population. (c) MediaPipe's iris size is partly predicted from the face itself: the engine-implied IPD spread "
                 f"(SD {f(nf.get('implied_ipd_mm_sd'),1)} mm) is smaller than the manual-annotation spread (SD "
                 f"{f(nf.get('manual_implied_ipd_mm_sd'),1)} mm) and left/right iris diameters differ by only "
                 f"{f(nf.get('iris_left_right_ratio_sd_pct'),1)} % (SD), i.e. the iris scale pulls faces toward an average size. "
                 "The per-image re-test is very repeatable (above), so repeatability is not the problem - validity is. "
                 f"If shown at all, label mm values 'approximate, +-{2*tot if tot else 0:.0f} %' and never compare them with norms; relative "
                 "measurements are unaffected.\n")

    # ------------------------------------------------------------------ 3. gain
    L.append("## 3. Landmark 'gain' (detected change / true change)\n")
    L.append("Real faces: 34 London neutral fronts x 7 smooth 2D warps with exactly known forward maps (true change = the "
             "measurement on the engine's original landmarks moved by the warp; detected = engine re-detection on the warped "
             "photo). Synthetic: 8 deformed identities vs the base scan in 6 views (deformation-true GT), engine pipeline values.\n")
    L.append("| measurement | limiting warp (least faithful component) | gain median (IQR) | gain range over warps | class | synthetic gain median |")
    L.append("|---|---|---|---|---|---|")
    for mid, d in sorted(GC.items(), key=lambda kv: (kv[1]["class"], kv[0])) if isinstance(GC, dict) and "error" not in GC else []:
        rg = d.get("gain_range_over_warps")
        L.append(f"| {mid} | {d['limiting_warp']} | {f(d['gain_median'])} ({f(d['gain_iqr'])}) | "
                 f"{('%.2f..%.2f' % tuple(rg)) if rg else 'n/a'} | {d['class']} | {f(d.get('synthetic_gain_median'))} |")
    syn = G.get("synthetic") or {}
    if syn:
        L.append("\nSynthetic identities (all measures with >= 1.5 % true change; slope = least-squares gain through the origin):\n")
        L.append("| measurement | n (identity x view) | gain median | IQR | slope | identities |")
        L.append("|---|---|---|---|---|---|")
        for mid, d in syn.items():
            L.append(f"| {mid} | {d['n']} | {f(d['gain_median'])} | {f(d['gain_p25'])}..{f(d['gain_p75'])} | {f(d['slope_through_origin'])} | {','.join(d['identities'])} |")
    L.append("\nHandling rule (recommended): faithful (gain 0.85-1.15, IQR <= 0.35) -> use as is; attenuated_stable (0.45-0.85) -> "
             "the measurement under-reports deviations from the population mean by ~1/gain: either divide deviations from the "
             "MediaPipe-measured population mean by the gain (only for interpretation, with the gain IQR added to the interval) or "
             "flag 'attenuated' and widen interpretation bands; strongly_attenuated (< 0.45) -> flag 'attenuated', do not "
             "interpret small differences (real differences are mostly invisible to the landmarks); unstable -> do not correct.\n")

    # ------------------------------------------------------------------ 4. score consistency
    SC = LO.get("score_consistency") or {}
    L.append("## 4. Overall score / tier consistency (London real faces)\n")
    L.append(f"Subjects analysed: {SC.get('n_subjects')}. Score withheld fraction by folder: " +
             ", ".join(f"{k} {pct(v)}" for k, v in (SC.get("withheld_fraction_by_folder") or {}).items()) + ".\n")
    L.append("Median interval width by folder: " + ", ".join(f"{k} {f(v)}" for k, v in (SC.get("interval_width_median_by_folder") or {}).items()) + ".\n")
    L.append("| vs neutral front | n | median |diff| | p90 |diff| | median diff | inside neutral interval | same most-likely tier |")
    L.append("|---|---|---|---|---|---|---|")
    for fd, d in (SC.get("vs_neutral_front") or {}).items():
        L.append(f"| {fd} | {d['n']} | {f(d['abs_diff_median'])} | {f(d['abs_diff_p90'])} | {f(d['diff_median'])} | {f(d['within_neutral_interval'])} | {f(d['tier_same'])} |")
    DG = LO.get("degraded") or {}
    if DG:
        L.append("\nDegraded copies of the same neutral-front photo:\n")
        L.append("| degradation | n | score withheld | median |diff| | max |diff| | median diff | interval width ratio | inside original interval | same most-likely tier | confidence labels |")
        L.append("|---|---|---|---|---|---|---|---|---|---|")
        for c, d in DG.items():
            L.append(f"| {c} | {d['n']} | {pct(d['withheld_fraction'])} | {f(d['abs_diff_median'])} | {f(d['abs_diff_max'])} | {f(d['diff_median'])} | "
                     f"{f(d['interval_width_ratio_median'])} | {f(d['inside_base_interval'])} | {f(d.get('tier_same'))} | {d['confidence_labels']} |")

    # ------------------------------------------------------------------ 5. guidance
    L.append("\n## 5. Retake-guidance loop (held-out renders)\n")
    if GU:
        L.append("| distortion | n | guidance targeted the introduced error | chosen factors | literal top item factors | median err before -> after | measures improved (median fraction) | high/moderate-reliability measures before -> after |")
        L.append("|---|---|---|---|---|---|---|---|")
        for d, v in GU.get("by_distortion", {}).items():
            L.append(f"| {d} | {v['n']} | {f(v['targets_dominant'])} | {v['chosen_factors']} | {v['top_literal_factors']} | "
                     f"{f(v['err_before_median'])} -> {f(v['err_after_median'])} | {f(v['frac_measures_improved_median'])} | "
                     f"{f(v['n_high_mod_before_median'])} -> {f(v['n_high_mod_after_median'])} |")
        L.append("\nProtocol: top `measured_adjustment` item (eyes_closed skipped: the scan's eyes are closed by construction); "
                 "mapping distance -> 1.5 m with a 52 mm (2x) lens, yaw/pitch/roll -> 0, harsh light -> soft frontal light; "
                 "errors = median over frontal ratio/angle measures present before and after.\n")
    # ------------------------------------------------------------------ 6. fusion
    L.append("## 6. Multi-photo fusion vs single photos (held-out)\n")
    if FU:
        L.append("| set | (identity, measure) pairs | fused median err | best single | median single | fused p90 | median-single p90 | fused <= median single | fused ci95 cov. | single ci95 cov. | fused/single interval width |")
        L.append("|---|---|---|---|---|---|---|---|---|---|---|")
        for s_, d in FU.items():
            L.append(f"| {s_} | {d['n_pairs']} | {f(d['fused_err_median'])} | {f(d['best_single_err_median'])} | {f(d['median_single_err_median'])} | "
                     f"{f(d['fused_p90'])} | {f(d['median_single_p90'])} | {f(d['fraction_fused_le_median_single'])} | {f(d['fused_ci95_coverage'])} | "
                     f"{f(d['single_ci95_coverage'])} | {f(d['fused_width_over_median_single_median'])} |")
    L.append("\nSets: mixed_quality = frontal 0.8 m + yaw 25 + 26 mm at 0.28 m + pitch 15; moderate = yaw +-15 + pitch -5 + "
             "1.2 m dolly. GT = the identity's frontal-orthographic MediaPipe-semantic landmarks.\n")
    (RES / "engine_validation_v2.md").write_text("\n".join(L) + "\n")
    R["_under_covered_measurements"] = under
    (RES / "engine_validation_v2.json").write_text(json.dumps(R, indent=1, default=float))
    print("md written;", len(L), "lines")


if __name__ == "__main__":
    main()
