"""Audit report for guidance + recommendations (see audit.py). Recomputes both stages from cached pipeline results
with the CURRENT code and writes research/reviews/recommendation_audit_v1.md plus a JSON of all numbers."""
from __future__ import annotations

import itertools
import json
import re
import statistics as st
from collections import Counter, defaultdict
from pathlib import Path

PROFILES = {
    "P0_no_answers": {},
    "P1_analysis_lowbudget": {"photo_purpose": "analysis_capture", "budget": "low", "maintenance": "low"},
    "P2_everyday_styling": {"goal": "everyday", "wears_glasses": "yes", "facial_hair_openness": "yes",
                            "facial_hair_growth": "full", "makeup_interest": "curious", "sunscreen_use": "sometimes",
                            "photo_purpose": "profile_dating", "budget": "medium", "jawline_emphasis": "no_preference"},
    "P3_wellbeing_high": {"appearance_distress": "high", "interest_in_procedures": "educational",
                          "procedure_topic_requested": "rhinoplasty", "photo_purpose": "profile_dating",
                          "sunscreen_use": "never"},
    "P4_cultural": {"cultural_grooming_constraints": "present", "facial_hair_openness": "yes",
                    "facial_hair_growth": "full", "makeup_interest": "regular", "goal": "everyday", "age_band": "45_54"},
}
MEDICAL_RX = re.compile(r"\b(diagnos\w*|disease|disorder|syndrome|patholog\w*|you have (acne|rosacea|alopecia|ptosis))\b", re.I)
ERROR_ITEM_EXCLUDE = {"eyes_closed"}
CHECK_KEYS = ("fired_on_unknown", "unreliable_basis", "medical_wording", "makeup_without_optin", "facial_hair_without_optin",
              "procedure_without_optin_or_under_override", "weight_without_optin", "cultural_violation",
              "educational_mixed_into_suggestions", "high_tier_over_budget", "sex_scoped_fired_for_unspecified",
              "unresolved_contradictions", "contradictions_resolved", "measurement_based")      # harness scan has closed eyes: always true, reported separately


def expected_factor(it: dict):
    """Experiment-design ground truth: the factor that should dominate, or None (control) / 'skip'."""
    exp, cond, tr = it["experiment"], it["condition"], it.get("truth") or {}
    d = tr.get("distance_m")
    pose = tr.get("pose") or {}
    if exp.startswith("distance") or exp in ("scenario_selfie_armslength", "scenario_webcam", "scenario_mirror_selfie",
                                             "scenario_rear_far", "scenario_portrait_tele"):
        if d is None:
            return "skip"
        if d <= 0.5:
            return "distance"
        if d >= 1.5:
            return "control:distance"
        return "skip"
    if exp == "yaw_sweep":
        y = abs(pose.get("yaw", 0))
        return "yaw" if y >= 10 else ("control:yaw" if y == 0 else "skip")
    if exp == "pitch_sweep":
        p = abs(pose.get("pitch", 0))
        return "pitch" if p >= 20 else ("control:pitch" if p == 0 else "skip")
    if exp == "camera_height":
        return "pitch" if abs(pose.get("pitch", 0)) >= 15 else "skip"
    if exp == "light_azimuth":
        az = abs((tr.get("light") or {}).get("az", 0))
        return "light_harsh" if az >= 60 else ("control:light_harsh" if az == 0 else "skip")
    if exp == "light_elevation":
        el = (tr.get("light") or {}).get("el", 0)
        return "light_overhead" if el >= 60 else ("light_below" if el <= -30 else "skip")
    if exp == "occlusion" and cond.startswith("frontal/"):
        c = cond.split("/", 1)[1]
        if c.startswith("glasses") or c == "sunglasses":
            return "glasses"
        if c in ("hair0.8", "hair1.15"):
            return "hair"
        if c.startswith("hand_"):
            return "object"
        if c in ("crop_chin_0.4", "crop_forehead_0.5"):
            return "cropped"
        return "skip"
    if exp == "blur" and cond.startswith("frontal/"):
        c = cond.split("/", 1)[1]
        return "blur" if c in ("gauss4", "gauss8", "defocus8", "motion25_v", "motion12_d") else "skip"
    if exp == "compression" and cond.startswith("frontal/"):
        c = cond.split("/", 1)[1]
        return "compression" if c in ("q8", "q15", "messenger_twice", "small_q30", "screenshot_of_jpeg") else "skip"
    if exp == "noise_exposure_colour" and cond.startswith("frontal/"):
        c = cond.split("/", 1)[1]
        if c in ("noise16", "noise30", "low_light"):
            return "noise"
        if c in ("ev-2.5", "ev+2"):
            return "exposure"
        return "skip"
    if exp == "resolution" and cond.startswith("frontal/"):
        c = cond.split("/", 1)[1]
        return "resolution" if c in ("iod16", "iod24", "iod32") else "skip"
    return "skip"


def _jacc(a: set, b: set) -> float:
    return 1.0 if not a and not b else len(a & b) / len(a | b)


def _pct(x, n):
    return f"{100 * x / n:.0f}%" if n else "n/a"


def analyse(results: list[dict]) -> dict:
    from aesthetica import guidance, recommend
    R = recommend.load_registries()
    effects = R["policy"].get("effects", {})
    mk = R["mapping"]["keys"]
    out = {"n_items": len(results), "groups": Counter(), "guidance": {}, "recommend": {}}
    usable = [r for r in results if r.get("inputs") and any(i.get("face_detected") for i in r["inputs"])]
    out["n_usable"] = len(usable)
    # ------------------------------------------------------------------ guidance
    g = {"top_error_factor": Counter(), "by_expected": defaultdict(lambda: Counter()), "rows": []}
    dist_q = {"exif": [0, 0, 0], "noexif": [0, 0, 0]}      # n items with distance item, quantified, truth in interval
    yaw_q = [0, 0]
    for r in usable:
        it = r["_audit_item"]
        out["groups"][it["experiment"]] += 1
        ex = guidance.explain(r["inputs"], r["measurements"], r.get("assessment"))
        items = ex["items"]
        err = [i for i in items if i["scope"] in ("input", "analysis") and i["kind"] == "measured_adjustment"
               and not i["informational"] and i["factor"] not in ERROR_ITEM_EXCLUDE]
        top = err[0]["factor"] if err else "none"
        g["top_error_factor"][top] += 1
        exp_f = expected_factor(it) if it["group"] == "harness" else "skip"
        facs = [i["factor"] for i in err]
        row = {"item": it["item_id"], "experiment": it["experiment"], "expected": exp_f, "top": top,
               "top3": facs[:3], "all_factors": [i["factor"] for i in items][:8], "exif": bool(it.get("exif_f35"))}
        if exp_f not in ("skip",):
            key = exp_f
            c = g["by_expected"][key]
            c["n"] += 1
            if exp_f.startswith("control:"):
                c["false_positive"] += int(exp_f.split(":", 1)[1] in facs)
            else:
                c["top1"] += int(top == exp_f)
                c["top3"] += int(exp_f in facs[:3])
                c["present"] += int(exp_f in facs)
        # distance honesty
        d = next((i for i in items if i["factor"] == "distance"), None)
        tr = (it.get("truth") or {}).get("distance_m")
        if d is not None and tr:
            k = "exif" if it.get("exif_f35") else "noexif"
            dist_q[k][0] += 1
            dist_q[k][1] += int(d["quantified"])
            dd = (r["inputs"][0].get("camera") or {}).get("distance_m") or {}
            if d["quantified"] and dd.get("lo") and dd.get("hi"):
                dist_q[k][2] += int(dd["lo"] <= tr <= dd["hi"])
        y = next((i for i in items if i["factor"] == "yaw" and i["quantified"]), None)
        ty = ((it.get("truth") or {}).get("pose") or {}).get("yaw")
        if y is not None and ty is not None and r["inputs"][0].get("pose"):
            p = r["inputs"][0]["pose"]
            yaw_q[0] += 1
            yaw_q[1] += int(abs((p.get("view_yaw") or p["yaw"]) - ty) <= 2 * max(p["sd"][0], 1e-3))
        g["rows"].append(row)
    g["distance_quantification"] = dist_q
    g["yaw_quantification"] = yaw_q
    out["guidance"] = g
    # ------------------------------------------------------------------ recommendations
    rec = {}
    for pname, prefs in PROFILES.items():
        fired, visible, per_item = {}, {}, {}
        checks = Counter({k: 0 for k in CHECK_KEYS})
        obs_states = defaultdict(Counter)
        rule_basis_kind = {}
        for r in usable:
            iid = r["_audit_item"]["item_id"]
            ex = recommend.explain(r["measurements"], [], r.get("assessment"),
                                   {"sex_presentation": "unspecified", "user_prefs": prefs}, r["inputs"])
            recs = ex["recommendations"]
            fired[iid] = {x["rule_id"] for x in recs}
            visible[iid] = [x["rule_id"] for x in recs if x["visible"]]
            for k, o in ex["observations"].items():
                obs_states[k][o["state"]] += 1
            for x in recs:
                srcs = {b["source"] for b in x["observation_basis"]}
                rule_basis_kind[x["rule_id"]] = "data" if srcs & {"photo", "measurement", "landmarks"} else "answers"
                for b in x["observation_basis"]:
                    if b["source"] == "measurement":
                        checks["measurement_based"] += 1
                        if b["state"] != "confident" or any(m.get("reliability") not in ("moderate", "high") for m in b["measurements"]):
                            checks["unreliable_basis"] += 1
                    if b["state"] == "unknown":
                        checks["fired_on_unknown"] += 1
                txt = (x["rationale"] or "") + " " + (x["title"] or "")
                if x["section"] in ("suggested", "more") and MEDICAL_RX.search(txt):
                    checks["medical_wording"] += 1
                if x["domain"] == "makeup" and not prefs.get("makeup_interest"):
                    checks["makeup_without_optin"] += 1
                if x["domain"] == "facial_hair" and prefs.get("facial_hair_openness") not in ("yes", "undecided") \
                        and x["rule_id"] != "facial_hair.razor_irritation_technique":
                    checks["facial_hair_without_optin"] += 1
                if x["rule_id"] in R["policy"]["opt_in"]["procedures"]["rules"] and \
                        (prefs.get("interest_in_procedures") != "educational" or prefs.get("appearance_distress") == "high"):
                    checks["procedure_without_optin_or_under_override"] += 1
                if x["rule_id"] == "health.weight_management_general" and prefs.get("weight_goal_opt_in") != "yes":
                    checks["weight_without_optin"] += 1
                if prefs.get("cultural_grooming_constraints") == "present" and x["domain"] in ("facial_hair", "brows", "makeup"):
                    checks["cultural_violation"] += 1
                if x["category"] == "educational_only" and x["section"] in ("suggested", "more") and \
                        x["rule_id"] != "health.appearance_distress_support":
                    checks["educational_mixed_into_suggestions"] += 1
                if x["priority_tier"] == "high" and any("budget" in n for n in x["preference_notes"]):
                    checks["high_tier_over_budget"] += 1
                if any(t.startswith("sex_presentation: male") or t.startswith("sex_presentation: female")
                       for t in next(rr for rr in R["rules"] if rr["id"] == x["rule_id"]).get("triggers", [])):
                    checks["sex_scoped_fired_for_unspecified"] += 1
            if prefs.get("appearance_distress") == "high":
                checks["wellbeing_card_first"] += int(bool(recs) and recs[0]["rule_id"] == "health.appearance_distress_support")
            # contradictions left after resolution
            for a, b in itertools.combinations(fired[iid], 2):
                ea, eb = effects.get(a) or {}, effects.get(b) or {}
                if any(k in eb and int(eb[k]) != int(v) for k, v in ea.items()):
                    checks["unresolved_contradictions"] += 1
            checks["contradictions_resolved"] += sum(1 for s in ex["suppressed"] if "contradicts" in s["reason"])
            checks["n_visible_total"] += len(visible[iid])
            per_item[iid] = {"fired": sorted(fired[iid]), "visible": visible[iid]}
        n = len(usable)
        rate = Counter(rid for s in fired.values() for rid in s)
        sets = list(fired.values())
        jac_all = [_jacc(a, b) for a, b in itertools.combinations(sets, 2)] if len(sets) > 1 else [1.0]
        dev = [fired[r["_audit_item"]["item_id"]] for r in usable if r["_audit_item"]["group"] == "dev_face"]
        har = [fired[r["_audit_item"]["item_id"]] for r in usable if r["_audit_item"]["group"] == "harness"]
        jd = [_jacc(a, b) for a, b in itertools.combinations(dev, 2)] or [float("nan")]
        jh = [_jacc(a, b) for a, b in itertools.combinations(har, 2)] or [float("nan")]
        rec[pname] = {
            "n": n, "mean_fired": st.mean(len(s) for s in sets) if sets else 0,
            "mean_visible": checks["n_visible_total"] / max(n, 1),
            "distinct_sets": len({frozenset(s) for s in sets}),
            "jaccard_all_mean": st.mean(jac_all), "jaccard_all_median": st.median(jac_all),
            "identical_pairs": sum(1 for j in jac_all if j == 1.0) / max(len(jac_all), 1),
            "jaccard_devfaces_mean": st.mean(jd), "jaccard_harness_mean": st.mean(jh),
            "firing_rate": {k: round(v / n, 3) for k, v in rate.most_common()},
            "firing_rate_dev": {k: round(sum(k in s for s in dev) / max(len(dev), 1), 3) for k in rate},
            "firing_rate_harness": {k: round(sum(k in s for s in har) / max(len(har), 1), 3) for k in rate},
            "n_dev": len(dev), "n_harness": len(har),
            "basis_kind": rule_basis_kind, "checks": dict(checks),
            "obs_states": {k: dict(v) for k, v in obs_states.items()},
        }
    out["recommend"] = rec
    # ------------------------------------------------------------------ anatomical keys on far, EXIF harness renders
    anat = defaultdict(lambda: defaultdict(Counter))
    vals = defaultdict(lambda: defaultdict(list))
    AK = ("face.length_to_width", "face.jaw_to_cheek_width", "face.forehead_to_cheek_width", "face.lower_third_proportion",
          "jaw.angle_prominence")
    for r in usable:
        it = r["_audit_item"]
        d = (it.get("truth") or {}).get("distance_m")
        if it["group"] != "harness" or not d or d < 1.2:
            continue
        ex = recommend.explain(r["measurements"], [], None, {"user_prefs": PROFILES["P2_everyday_styling"]}, r["inputs"])
        for k in AK:
            o = ex["observations"][k]
            anat[it["identity"]][k][f"{o['state']}:{o['level']}" if o["state"] != "unknown" else "unknown"] += 1
            b = (o.get("basis") or [{}])[0]
            if b.get("value") is not None:
                vals[it["identity"]][k].append(b["value"])
    out["anatomy_far"] = {i: {k: dict(c) for k, c in v.items()} for i, v in anat.items()}
    out["anatomy_far_values"] = {i: {k: [round(min(x), 4), round(st.median(x), 4), round(max(x), 4), len(x)]
                                     for k, x in v.items()} for i, v in vals.items()}
    return out


def general_tips(an: dict, threshold: float) -> list:
    """Data-driven rules (photo/measurement basis) firing for > threshold of inputs in any profile."""
    out = set()
    # decided on the synthetic dev faces (closer to everyday photos than the closed-eye harness head, whose renders
    # inflate e.g. the blink rule); harness rates are reported alongside
    for p, d in an["recommend"].items():
        for rid, rate in d.get("firing_rate_dev", {}).items():
            if rate > threshold and d["basis_kind"].get(rid) == "data":
                out.add(rid)
    return sorted(out)


def report(out_dir: Path, md_path: Path):
    from .audit import load_results
    results = load_results(out_dir)
    an = analyse(results)
    (out_dir / "audit_numbers.json").write_text(json.dumps(an, indent=1, default=str))
    md_path.parent.mkdir(parents=True, exist_ok=True)
    md_path.write_text(render_md(an))
    print(f"wrote {md_path} ({an['n_usable']} usable of {an['n_items']} items)")


HEADER = """# Recommendation & guidance audit v1 (Guidance & Recommendation Engine team)

Date: 2026-12-02. Generated by `python -m aesthetica.recommend.audit report` from cached pipeline results
(`python -m aesthetica.recommend.audit run --quick`; outputs git-ignored in `validation/out/guidance_recommend_dev/`,
all numbers also in `audit_numbers.json` there). Guidance and recommendations are recomputed with the current code from
each cached result's `inputs` + `measurements`; the pipeline itself (detect, geometry, segment, quality, measure,
fusion) is the shared engine at the time of the run.

**Data (DEVELOPMENT only).** (a) Synthetic dev faces in `data/dev_faces/` (StyleGAN2 / text-to-image; no EXIF, so
camera distance comes from the subjective device prior). (b) Validation-harness DEVELOPMENT renders
(`validation/out/datasets/dev/manifest.jsonl`; the held-out split was never read): one CC-BY head scan (closed eyes,
bald, neutral) and its DEV deformations, under the distance / pose / lighting / occlusion / blur / compression / noise /
resolution / scenario conditions. For most harness items a 35 mm-equivalent EXIF focal length equal to the render's
true focal length was spliced into a copy of the file (no re-encoding); compression, mirror-selfie and webcam items and a
26 mm no-EXIF control series keep the file as delivered. Profiles P0-P4 are synthetic questionnaire answers.

**Known confounders.** The harness head has closed eyes (every render correctly gets an `eyes_closed` guidance item
and the blink rule), no hair and no expression variation; most harness conditions are rendered at 0.8 m, i.e. inside
the photography team's 1.2 m warning distance, so `distance` legitimately competes with the experiment's own factor.
Dev faces are generator output (studio-like lighting, colour grading, no EXIF). Neither set is a population sample, so
firing rates describe these sets only.
"""


def summary_md(an: dict) -> str:
    g = an["guidance"]
    be = g["by_expected"]
    d = be.get("distance", Counter())
    tot = sum(c["n"] for k, c in be.items() if not k.startswith("control:"))
    top1 = sum(c["top1"] for k, c in be.items() if not k.startswith("control:"))
    top3 = sum(c["top3"] for k, c in be.items() if not k.startswith("control:"))
    fp_n = sum(c["n"] for k, c in be.items() if k.startswith("control:"))
    fp = sum(c["false_positive"] for k, c in be.items() if k.startswith("control:"))
    p0 = an["recommend"]["P0_no_answers"]
    p2 = an["recommend"]["P2_everyday_styling"]
    bad = sum(v for p in an["recommend"].values() for k, v in p["checks"].items()
              if k not in ("contradictions_resolved", "measurement_based", "n_visible_total", "wellbeing_card_first"))
    L = ["## Summary\n",
         f"* Items analysed: {an['n_usable']} with a detected face (of {an['n_items']} cached).",
         f"* Guidance targets the designed dominant factor: top-1 {top1}/{tot} ({_pct(top1, tot)}), within the top 3 "
         f"{top3}/{tot} ({_pct(top3, tot)}); close-distance renders (<= 0.5 m) -> distance ranks first among photo-error "
         f"items in {d.get('top1', 0)}/{d.get('n', 0)}. Factor-specific false positives on controls: {fp}/{fp_n}.",
         f"* Recommendations differ between inputs: with no answers (P0) mean pairwise Jaccard overlap of fired rule sets "
         f"{p0['jaccard_all_mean']:.2f} ({p0['distinct_sets']} distinct sets / {p0['n']} inputs, identical pairs "
         f"{100 * p0['identical_pairs']:.0f}%); everyday-styling profile (P2) {p2['jaccard_all_mean']:.2f} "
         f"({p2['distinct_sets']} distinct sets). Differences are driven by photo observations and answers; anatomical "
         f"(face-shape) keys were confident on {sum(1 for i in an.get('anatomy_far', {}).values() for k, c in i.items() for s_ in c if s_.startswith('confident'))} "
         "identity/key cells of the far renders and fired no measurement-based rule in the dev data (capture gate: most "
         "photos are closer than 1.2 m or lack EXIF; strict 97.5% certainty).",
         f"* Policy / safety checks (recommendations based on unreliable or unknown observations, medical wording, "
         f"contradictions left, opt-in / well-being / cultural / sex-scope / weight / budget violations): {bad} "
         "violations in total across all profiles.",
         ""]
    return "\n".join(L)


def render_md(an: dict) -> str:  # pragma: no cover - formatting only
    from aesthetica import recommend
    pol = recommend.load_registries()["policy"]
    L = [HEADER, summary_md(an)]
    g = an["guidance"]
    L.append("## Guidance: does the top item target the dominant error source?\n")
    L.append("Per item, the top *photo-error* item = first guidance item of kind `measured_adjustment` that is not "
             "informational, excluding `eyes_closed` (the harness head scan has closed eyes, so that item is correct "
             "but present on every render). Expected factor from the experiment design (e.g. distance ≤ 0.5 m → "
             "`distance`; |yaw| ≥ 10° → `yaw`; glasses overlay → `glasses`). Controls = conditions with nothing to "
             "fix in that factor (yaw 0, pitch 0, light az 0, distance ≥ 1.5 m).\n")
    L.append("| expected factor | n | top-1 | in top-3 | present at all |")
    L.append("|---|---|---|---|---|")
    for k, c in sorted(g["by_expected"].items()):
        if k.startswith("control:"):
            continue
        L.append(f"| {k} | {c['n']} | {_pct(c['top1'], c['n'])} | {_pct(c['top3'], c['n'])} | {_pct(c['present'], c['n'])} |")
    L.append("\nControls (factor absent by design): false-positive rate of an item for that factor:\n")
    L.append("| control | n | item for the factor present |")
    L.append("|---|---|---|")
    for k, c in sorted(g["by_expected"].items()):
        if k.startswith("control:"):
            L.append(f"| {k.split(':', 1)[1]} | {c['n']} | {_pct(c['false_positive'], c['n'])} |")
    L.append("")
    dq = g["distance_quantification"]
    L.append("Distance honesty (harness items with a distance item): with EXIF focal "
             f"{dq['exif'][0]} items, quantified {dq['exif'][1]}, true distance inside the stated 95% range "
             f"{dq['exif'][2]}/{dq['exif'][1]}; without EXIF {dq['noexif'][0]} items, quantified {dq['noexif'][1]} "
             "(direction only otherwise).")
    yq = g["yaw_quantification"]
    L.append(f"Quantified yaw statements: {yq[0]}; true yaw within ±2 SD of the stated value: {yq[1]}/{yq[0]}.\n")
    L.append("Distribution of the top photo-error factor over all usable items: " +
             ", ".join(f"{k} {v}" for k, v in g["top_error_factor"].most_common()) + ".\n")
    L.append("## Recommendations: genericness, reliability and policy checks\n")
    L.append("| profile | n | mean fired | mean visible | distinct rule sets | Jaccard mean (all pairs) | identical pairs | Jaccard dev faces | Jaccard harness |")
    L.append("|---|---|---|---|---|---|---|---|---|")
    for p, d in an["recommend"].items():
        L.append(f"| {p} | {d['n']} | {d['mean_fired']:.1f} | {d['mean_visible']:.1f} | {d['distinct_sets']} | "
                 f"{d['jaccard_all_mean']:.2f} | {100 * d['identical_pairs']:.0f}% | {d['jaccard_devfaces_mean']:.2f} | "
                 f"{d['jaccard_harness_mean']:.2f} |")
    L.append("\n### Firing rates per rule (fraction of usable inputs; 'data' = basis includes a photo/measurement observation)\n")
    allr = sorted({r for d in an["recommend"].values() for r in d["firing_rate"]})
    L.append("Cells: dev faces / harness renders.\n")
    L.append("| rule | basis | " + " | ".join(an["recommend"]) + " |")
    L.append("|---|---|" + "---|" * len(an["recommend"]))
    for rid in allr:
        kinds = {d["basis_kind"].get(rid) for d in an["recommend"].values()} - {None}
        L.append(f"| {rid} | {'/'.join(sorted(kinds))} | " + " | ".join(
            f"{d['firing_rate_dev'].get(rid, 0):.2f} / {d['firing_rate_harness'].get(rid, 0):.2f}"
            for d in an["recommend"].values()) + " |")
    L.append("\n### Checks (counts over all inputs of the profile; target 0 unless stated)\n")
    keys = sorted({k for d in an["recommend"].values() for k in d["checks"]})
    L.append("| check | " + " | ".join(an["recommend"]) + " |")
    L.append("|---|" + "---|" * len(an["recommend"]))
    for k in keys:
        L.append(f"| {k} | " + " | ".join(str(d["checks"].get(k, 0)) for d in an["recommend"].values()) + " |")
    L.append("\n### Observation states (P2 profile, counts over inputs)\n")
    d = an["recommend"]["P2_everyday_styling"]
    L.append("| key | confident | uncertain | ambiguous | unknown |")
    L.append("|---|---|---|---|---|")
    for k, v in sorted(d["obs_states"].items()):
        if v.get("unknown", 0) == d["n"] and k not in ("face.length_to_width", "face.jaw_to_cheek_width"):
            continue
        L.append(f"| {k} | {v.get('confident', 0)} | {v.get('uncertain', 0)} | {v.get('ambiguous', 0)} | {v.get('unknown', 0)} |")
    L.append("\n### Anatomical keys on harness renders taken from >= 1.2 m (state:level counts; value min/median/max, n)\n")
    L.append("| identity | key | states | values |")
    L.append("|---|---|---|---|")
    for ident, kk in sorted(an.get("anatomy_far", {}).items()):
        for k, c in sorted(kk.items()):
            v = an.get("anatomy_far_values", {}).get(ident, {}).get(k)
            L.append(f"| {ident} | {k} | {', '.join(f'{a} {b}' for a, b in sorted(c.items()))} | {v or '-'} |")
    mk = recommend.load_registries()["mapping"]["keys"]
    stc = Counter(v["status"] for v in mk.values())
    L.append("\n### Observation keys (registry/observation_mapping.yaml)\n")
    L.append(", ".join(f"{k}: {v}" for k, v in stc.most_common()) + f" (total {len(mk)}).\n")
    L.append("Unmappable (no signal reaches the recommendation stage yet; `needs:` in the mapping): " +
             ", ".join(f"`{k}`" for k, v in sorted(mk.items()) if v["status"] == "unmappable") + ".\n")
    L.append(f"\nGeneral-tip rules (data-driven, firing > {pol.get('general_tip_threshold')} in a profile): "
             f"{general_tips(an, pol.get('general_tip_threshold', 0.5)) or 'none'}.\n")
    return "\n".join(L) + "\n"


# ---------------------------------------------------------------------------------------------- London (real faces)
LONDON_PROFILE = {"goal": "everyday", "wears_glasses": "yes", "jawline_emphasis": "soften",
                  "facial_hair_openness": "yes", "facial_hair_growth": "full", "makeup_interest": "curious"}
STRUCT_KEYS = ("face.length_to_width", "face.forehead_to_cheek_width", "face.jaw_to_cheek_width",
               "face.lower_third_proportion", "jaw.angle_prominence", "brows.apparent_asymmetry", "chin.profile_projection")


def london_analyse(results: list[dict]) -> dict:
    import csv
    from aesthetica import recommend
    from aesthetica.paths import repo_root
    R = recommend.load_registries()
    mk = R["mapping"]["keys"]
    struct_rules = [r["id"] for r in R["rules"] if any(
        mk.get(recommend._eng.parse_trigger(t)[0], {}).get("method") == "measurement_levels"
        for t in (r.get("triggers") or []) + (r.get("triggers_any") or []))]
    info = {}
    p = repo_root() / "data" / "face_research_lab_london" / "london_faces_info.csv"
    if p.exists():
        for row in csv.DictReader(p.open()):
            info[row["face_id"]] = row
    levels = defaultdict(Counter)
    naive_q = defaultdict(Counter)       # point value vs the old quartile cutpoints (by construction ~25 %)
    naive_10 = defaultdict(Counter)      # point value vs the 10/90 cutpoints without uncertainty
    fire = Counter()
    fire_grp = defaultdict(Counter)
    margins = defaultdict(list)
    rel = defaultdict(Counter)
    n = 0
    n_grp = Counter()
    dist_cls = Counter()
    z25 = 0.6745
    for r in results:
        if not r.get("inputs") or not r["inputs"][0].get("face_detected"):
            continue
        n += 1
        sid = r["_audit_item"]["identity"]
        grp = (info.get(sid, {}).get("face_eth") or "?").split("/")[0]
        n_grp[grp] += 1
        dist_cls[(r["inputs"][0].get("camera") or {}).get("distance_m", {}).get("class", "?")] += 1
        ex = recommend.explain(r["measurements"], [], None, {"sex_presentation": "unspecified", "user_prefs": LONDON_PROFILE},
                               r["inputs"])
        for k in STRUCT_KEYS:
            o = ex["observations"][k]
            levels[k][f"{o['state']}:{o['level']}" if o["state"] in ("confident",) else o["state"]] += 1
            b = (o.get("basis") or [{}])[0]
            spec = mk[k]
            if b.get("value") is not None and spec.get("cutpoints"):
                rel[k][b.get("reliability")] += 1
                v = abs(b["value"]) if spec.get("abs") else b["value"]
                cuts = spec["cutpoints"]
                lv = spec["levels"]
                naive_10[k][lv[0] if v < cuts[0] else (lv[-1] if v > cuts[-1] else "mid")] += 1
                if len(cuts) == 2:
                    mid_, half = (cuts[0] + cuts[1]) / 2, (cuts[1] - cuts[0]) / 2
                    q = [mid_ - half * z25 / 1.2816, mid_ + half * z25 / 1.2816]
                    naive_q[k][lv[0] if v < q[0] else (lv[-1] if v > q[1] else "mid")] += 1
                if o["state"] == "confident" and o["level"] in (lv[0], lv[-1]):
                    from aesthetica.guidance._data import sensitivity_table
                    bsd = (sensitivity_table().get(spec["measurement"]) or {}).get("between_sd") or 1.0
                    bi = b.get("perspective_bias_interval") or [0, 0]
                    worst = (v - bi[0] - cuts[0]) if o["level"] == lv[0] else (v - bi[1] - cuts[-1])
                    margins[k].append(round(abs(worst) / bsd, 2))
        for x in ex["recommendations"]:
            if x["rule_id"] in struct_rules:
                fire[x["rule_id"]] += 1
                fire_grp[x["rule_id"]][grp] += 1
    return {"n": n, "struct_rules": struct_rules, "levels": {k: dict(v) for k, v in levels.items()},
            "naive_quartile": {k: dict(v) for k, v in naive_q.items()}, "naive_10_90": {k: dict(v) for k, v in naive_10.items()},
            "fire": dict(fire), "fire_by_group": {k: dict(v) for k, v in fire_grp.items()}, "n_by_group": dict(n_grp),
            "margins_between_sd": {k: v for k, v in margins.items()}, "reliability": {k: dict(v) for k, v in rel.items()},
            "distance_class": dict(dist_cls)}


def london_md(a: dict) -> str:
    n = a["n"]
    L = ["\n## Real faces: Face Research Lab London set (structure observations and rules)\n",
         f"{n} neutral frontal studio photos of adults (CC BY 4.0; images read in place from the git-ignored `data/`; "
         "no EXIF focal length, so geometry reports only distance bounds and a class). Profile: "
         f"`{LONDON_PROFILE}` (opts into everyday styling, glasses, soften-jaw, facial hair, makeup). Structure keys are "
         "gated by reliability >= moderate, |yaw|,|pitch| <= 8 deg, and the perspective-bias interval (no EXIF: from the "
         "geometry lower distance bound up to 'far', i.e. both ends always considered); a level is confident only if "
         "P >= 0.975 at the least favourable end of the bias interval.\n",
         f"Geometry distance class on these photos: {a['distance_class']}.\n",
         "| key | confident:level / state counts | point value vs 10/90 cutpoints (no uncertainty) | point value vs quartiles (old) | reliability |",
         "|---|---|---|---|---|"]
    for k in STRUCT_KEYS:
        L.append(f"| {k} | {a['levels'].get(k, {})} | {a['naive_10_90'].get(k, {})} | {a['naive_quartile'].get(k, {})} | "
                 f"{a['reliability'].get(k, {})} |")
    L += ["\nFiring rates of structure-triggered rules (all rules with a measurement-based trigger; most also need an "
          "unmappable key such as hair volume and therefore cannot fire yet):\n",
          "| rule | fired | rate | by group (n per group: " + ", ".join(f"{g} {c}" for g, c in sorted(a["n_by_group"].items())) + ") |",
          "|---|---|---|---|"]
    for rid in sorted(a["struct_rules"], key=lambda r: -a["fire"].get(r, 0)):
        c = a["fire"].get(rid, 0)
        L.append(f"| {rid} | {c} | {100 * c / max(n, 1):.1f}% | {a['fire_by_group'].get(rid, {})} |")
    L.append("\nMargin by which the worst-case interval cleared the cutpoint for confident tail levels "
             "(in between-face SDs, per key): " + "; ".join(f"{k}: median {st.median(v):.2f} (n={len(v)})"
                                                            for k, v in a["margins_between_sd"].items() if v) + ".\n")
    return "\n".join(L) + "\n"


def london_report(out_dir: Path, md_path: Path):
    from .audit import load_results
    a = london_analyse(load_results(out_dir))
    (out_dir / "london_numbers.json").write_text(json.dumps(a, indent=1, default=str))
    txt = md_path.read_text() if md_path.exists() else ""
    marker = "\n## Real faces: Face Research Lab London set"
    if marker in txt:
        txt = txt[:txt.index(marker)]
    md_path.write_text(txt.rstrip() + "\n" + london_md(a))
    print(f"London: {a['n']} faces; structure rule firing {a['fire']}")
