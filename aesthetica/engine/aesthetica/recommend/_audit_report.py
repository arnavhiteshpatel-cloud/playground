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


def render_md(an: dict) -> str:  # pragma: no cover - formatting only
    from aesthetica import recommend
    pol = recommend.load_registries()["policy"]
    L = []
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
    L.append(f"\nGeneral-tip rules (data-driven, firing > {pol.get('general_tip_threshold')} in a profile): "
             f"{general_tips(an, pol.get('general_tip_threshold', 0.5)) or 'none'}.\n")
    return "\n".join(L) + "\n"
