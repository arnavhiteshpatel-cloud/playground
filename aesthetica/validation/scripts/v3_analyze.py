"""Validation v3 analysis -> validation/results/engine_validation_v3.json (all numbers computed from stored rows)."""
from __future__ import annotations

import json
import os
import time
from collections import defaultdict
from pathlib import Path

import numpy as np
from scipy.stats import spearmanr

os.environ.setdefault("AESTHETICA_VALIDATION_TEAM", "1")
import validation.scripts.v2_analyze as A2
from validation.harness.dataset import Dataset
from validation.harness.geometry import OUT_DIR, VALIDATION_ROOT

V3 = OUT_DIR / "v3"
RES = VALIDATION_ROOT / "results"
rows, dedupe, med, pct, mean = A2.rows, A2.dedupe, A2.med, A2.pct, A2.mean


def load_res(prefix):
    out = []
    for p in sorted(V3.glob(f"res_{prefix}_*.jsonl")):
        out += rows(p)
    return [r for r in dedupe(out) if not r.get("error")]


# ------------------------------------------------------------------------------------------------ helpers (GT)
def gtv(item_id):
    if "heldout_v3" not in A2._DS:
        A2._DS["heldout_v3"] = {r.item_id: r for r in Dataset("heldout_v3").records()}
    return A2.gt_values_item("heldout_v3", item_id)[0]


def meas_errors(job, g, which_input=None):
    """{mid: (err, covered, width)} for frontal-landmark-derived measurements of one job vs GT values g."""
    out = {}
    for x in job["measurements"]:
        mid = x["id"]
        if mid not in g or x.get("value") is None or x.get("status") not in ("measured", "corrected", "estimated"):
            continue
        if any(str(t[1]).startswith("profile") and (t[2] or 0) > 0 for t in (x.get("methods") or [])):
            continue
        e = A2.err_of(mid, x["value"], g[mid])
        if e is None:
            continue
        cov = (x["ci95"][0] <= g[mid] <= x["ci95"][1]) if x.get("ci95") else None
        w = (x["ci95"][1] - x["ci95"][0]) if x.get("ci95") else None
        out[mid] = (e, cov, w)
    return out


# ------------------------------------------------------------------------------------------------ 1 fusion + singles
def fusion_and_singles():
    J = load_res("heldout")
    singles = {j["meta"]["item_ids"][0]: j for j in J if j["meta"]["kind"] == "single"}
    res = {"n_singles": len(singles), "n_fused": sum(1 for j in J if j["meta"]["kind"] == "fused")}
    # single coverage by experiment
    sc = defaultdict(lambda: {"cov": [], "err": []})
    for iid, j in singles.items():
        g = gtv(iid)
        for mid, (e, c, w) in meas_errors(j, g).items():
            k = f"{j['meta']['experiment']}/{'exif' if j['meta']['exif'] else 'noexif'}"
            sc[k]["err"].append(e)
            if c is not None:
                sc[k]["cov"].append(c)
    res["single_coverage"] = {k: {"n": len(v["cov"]), "ci95_coverage": mean(v["cov"]), "abs_err_median": med(v["err"]),
                                  "abs_err_p90": pct(v["err"], 90)} for k, v in sorted(sc.items())}
    # fused vs singles
    fu = defaultdict(lambda: defaultdict(list))
    for j in J:
        if j["meta"]["kind"] != "fused":
            continue
        ids = j["meta"]["item_ids"]
        g = gtv(ids[0])
        fe = meas_errors(j, g)
        se = [meas_errors(singles[i], g) for i in ids if i in singles]
        key = j["meta"]["experiment"]
        for mid, (e, c, w) in fe.items():
            s_e = [s[mid][0] for s in se if mid in s]
            s_w = [s[mid][2] for s in se if mid in s and s[mid][2] is not None]
            if not s_e:
                continue
            d = fu[key]
            d["fused"].append(e); d["median_single"].append(float(np.median(s_e))); d["best_single"].append(min(s_e))
            d["le_median"].append(e <= np.median(s_e))
            if c is not None:
                d["cov"].append(c)
            if w is not None and s_w:
                d["width_ratio"].append(w / np.median(s_w))
        d = fu[key]
        d["status"].append(j["status"])
        ssc = j.get("same_subject_check") or {}
        d["same_subject_status"].append(ssc.get("status"))
    res["fusion"] = {k: {"n_pairs": len(d["fused"]), "fused_ci95_coverage": mean(d["cov"]), "fused_err_median": med(d["fused"]),
                         "fused_err_p90": pct(d["fused"], 90), "median_single_err_median": med(d["median_single"]),
                         "median_single_err_p90": pct(d["median_single"], 90), "best_single_err_median": med(d["best_single"]),
                         "fraction_fused_le_median_single": mean(d["le_median"]),
                         "fused_over_median_single_width": med(d["width_ratio"]),
                         "n_sets": len(d["status"]), "same_subject_status": dict(sorted({str(x): d["same_subject_status"].count(x) for x in set(d["same_subject_status"])}.items()))}
                     for k, d in fu.items()}
    return res


# ------------------------------------------------------------------------------------------------ 2 score
def score():
    L = load_res("london")
    by = defaultdict(dict)
    for j in L:
        m = j["meta"]
        key = m.get("view") if m["set"] == "london" else m["condition"]
        by[m["subject"]][key] = j["assessment"]
    out = {"n_jobs": len(L), "n_subjects": len(by)}
    views = ["nf", "sf", "nl3", "nr3", "sl3", "sr3"]
    wd = {}
    for v in views + ["ev-1.5", "ev-0.75", "ev+0.75", "ev+1.5", "blur_s4", "jpeg_q20", "res_x0.25", "cast_3200K", "cast_9000K"]:
        a = [d[v] for d in by.values() if v in d]
        if not a:
            continue
        wd[v] = {"n": len(a), "withheld": mean([x.get("score") is None for x in a]),
                 "interval_width_median": med([x["interval"][1] - x["interval"][0] for x in a if x.get("interval")]),
                 "withheld_reasons": sorted({(x.get("withheld_reason") or "")[:90] for x in a if x.get("withheld_reason")})[:4]}
    out["by_condition"] = wd
    pairs = defaultdict(list)
    for sid, d in by.items():
        b = d.get("nf")
        if not b or b.get("score") is None or not b.get("interval"):
            continue
        for k, a in d.items():
            if k == "nf" or a.get("score") is None:
                continue
            diff = a["score"] - b["score"]
            w0 = b["interval"][1] - b["interval"][0]
            w1 = (a["interval"][1] - a["interval"][0]) if a.get("interval") else None
            pairs[k].append({"diff": diff, "inside": b["interval"][0] <= a["score"] <= b["interval"][1],
                             "inside_own": (a["interval"][0] <= b["score"] <= a["interval"][1]) if a.get("interval") else None,
                             "width_ratio": (w1 / w0) if w1 else None,
                             "tier_same": (A2.top_tier(a) == A2.top_tier(b)) if (A2.top_tier(a) and A2.top_tier(b)) else None})
    out["vs_neutral_front"] = {k: {"n": len(v), "abs_diff_median": med([abs(x["diff"]) for x in v]), "diff_median": med([x["diff"] for x in v]),
                                   "abs_diff_max": max(abs(x["diff"]) for x in v), "inside_nf_interval": mean([x["inside"] for x in v]),
                                   "nf_inside_own_interval": mean([x["inside_own"] for x in v if x["inside_own"] is not None]),
                                   "width_ratio_median": med([x["width_ratio"] for x in v if x["width_ratio"] is not None]),
                                   "tier_same": mean([x["tier_same"] for x in v if x["tier_same"] is not None])}
                               for k, v in sorted(pairs.items())}
    # does worse evidence widen/withhold? (degraded only): |shift| vs width ratio; withheld vs shift unavailable
    deg = [x for k, v in pairs.items() if k not in views for x in v]
    if len(deg) >= 6:
        rho = spearmanr([abs(x["diff"]) for x in deg if x["width_ratio"] is not None],
                        [x["width_ratio"] for x in deg if x["width_ratio"] is not None]).statistic
        out["degraded_shift_vs_width_spearman"] = float(rho)
    # brightness series
    bs = {}
    for v in ("ev-1.5", "ev-0.75", "ev+0.75", "ev+1.5"):
        if v in out["vs_neutral_front"]:
            bs[v] = out["vs_neutral_front"][v]["diff_median"]
    out["brightness_median_shift"] = bs
    # same-person spread across poses vs reported half-width
    spread, halfw = [], []
    for sid, d in by.items():
        sc = [a["score"] for k, a in d.items() if k in views and a.get("score") is not None]
        hw = [(a["interval"][1] - a["interval"][0]) / 2 for k, a in d.items() if k in views and a.get("interval")]
        if len(sc) >= 2:
            spread.append(float(np.std(sc, ddof=1))); halfw.append(float(np.median(hw)))
    out["pose_expression_spread"] = {"n_subjects": len(spread), "score_sd_median": med(spread), "reported_half_width_median": med(halfw)}
    return out


# ------------------------------------------------------------------------------------------------ 3 flags (all London results)
def flags_all():
    L = load_res("london")
    viol = defaultdict(int); n = 0; flagged_ids = defaultdict(set)
    for j in L:
        ng = {m["id"] for m in j["measurements"] if m.get("attenuated") and m.get("attenuation_policy") == "not_graded"}
        wd = {m["id"] for m in j["measurements"] if m.get("attenuated") and m.get("attenuation_policy") == "widen"}
        flagged_ids["not_graded"] |= ng; flagged_ids["widen"] |= wd
        if not ng:
            continue
        n += 1
        a = j["assessment"]
        for key, obj in (("strengths", a.get("strengths")), ("weaker_points", a.get("weaker_points")),
                         ("components", a.get("components")), ("recommendations", j.get("recommendations")),
                         ("regions", j.get("regions_obs_basis"))):
            if obj and A2_ids(obj, ng):
                viol[key] += 1
    return {"n_results_with_not_graded": n, "violations": dict(viol),
            "not_graded_ids_seen": sorted(flagged_ids["not_graded"]), "widen_ids_seen": sorted(flagged_ids["widen"])}


def A2_ids(obj, ids):
    found = set()
    def walk(o):
        if isinstance(o, dict):
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
        elif isinstance(o, str) and o in ids:
            found.add(o)
    walk(obj)
    return found


# ------------------------------------------------------------------------------------------------ 5 same subject
def same_subject():
    P = rows(V3 / "same_subject_pairs.jsonl")
    if not P:
        return None
    out = defaultdict(lambda: defaultdict(int))
    for p in P:
        o = out[p["kind"]]
        o["n"] += 1; o[p["decision"]] += 1
    res = {}
    for k, o in out.items():
        n = o["n"]
        same = k.startswith("london_same")
        res[k] = {"n": n, "same": o["same"], "unconfirmed": o["unconfirmed"], "different": o["different"], "unchecked": o["unchecked"],
                  ("FRR_judged_different" if same else "FAR_judged_same"): (o["different"] if same else o["same"]) / n,
                  ("not_confirmed_same" if same else "not_flagged_different"): ((n - o["same"]) if same else (n - o["different"])) / n}
    return res


# ------------------------------------------------------------------------------------------------ 6 regression
def regression():
    out = {}
    A2.V2 = V3                                   # component files written to validation/out/v3/
    R = [r for r in rows(V3 / "component_heldout_v3.jsonl") if r.get("localized")]
    if R:
        comp = {}
        orig_band = A2.band
        # reuse v2 component analysis on the v3 split
        tmp = {}
        for split in ("heldout_v3",):
            s = {"n_localized": len(R)}
            pb = {}
            for v in ("noexif", "exif"):
                g = defaultdict(lambda: {"e": defaultdict(list), "c": defaultdict(list)})
                for r in R:
                    p = r.get(f"pose_{v}")
                    if not p:
                        continue
                    b = orig_band(r["gt_pose"]["yaw"])
                    for i, k in enumerate(("yaw", "pitch", "roll")):
                        d = p[k] - r["gt_pose"][k]
                        g[b]["e"][k].append(d); g[b]["c"][k].append(abs(d) <= 1.96 * p["sd"][i])
                pb[v] = {b: {k: {"n": len(d["e"][k]), "mae": float(np.mean(np.abs(d["e"][k]))), "bias": float(np.median(d["e"][k])),
                                 "coverage95": float(np.mean(d["c"][k]))} for k in ("yaw", "pitch", "roll")} for b, d in sorted(g.items())}
            s["pose_by_true_yaw_band"] = pb
            fx = defaultdict(lambda: defaultdict(int))
            for r in R:
                p = r.get("pose_exif")
                if p:
                    b = orig_band(r["gt_pose"]["yaw"])
                    fx[b]["n"] += 1; fx[b]["frontal_excluded"] += int(p["frontal_allowed"] is False)
            s["frontal_exclusion_by_true_yaw_band"] = {b: dict(v) for b, v in sorted(fx.items())}
            dd = {}
            for v in ("noexif", "exif"):
                sel = [r for r in R if r.get(f"pose_{v}")]
                num = [r for r in sel if r[f"pose_{v}"]["dist"].get("numeric")]
                errs = [100 * (r[f"pose_{v}"]["dist"]["est"] / r["gt_dist_lm4_m"] - 1) for r in num]
                cov = [r[f"pose_{v}"]["dist"]["lo"] <= r["gt_dist_lm4_m"] <= r[f"pose_{v}"]["dist"]["hi"] for r in sel if r[f"pose_{v}"]["dist"].get("lo") is not None]
                dd[v] = {"n": len(sel), "numeric_fraction": len(num) / len(sel) if sel else None, "err_pct_median": med(errs),
                         "abs_err_pct_p90": pct([abs(e) for e in errs], 90), "bounds_coverage": mean(cov)}
            s["distance"] = dd
            s["iris_used_on_closed_eyes"] = {v: int(sum(bool((r.get(f"pose_{v}") or {}).get("iris_used")) for r in R)) for v in ("noexif", "exif")}
            s["landmark_sd"] = A2.landmark_sd("heldout_v3", R)
            out["component_heldout_v3"] = s
    # profile routing (London profiles in v3 London run)
    L = load_res("london")
    prof = [j for j in L if "profile" in str(j["meta"].get("view"))]
    if prof:
        out["profile_routing"] = {"n": len(prof),
                                  "frontal_landmark_measurements": sum(1 for j in prof if any(
                                      m.get("value") is not None and any(t[1] in ("raw2d", "normalized") and (t[2] or 0) > 0 for t in (m.get("methods") or []))
                                      for m in j["measurements"])),
                                  "profile_module_used": sum(1 for j in prof if (j["inputs"][0].get("profile") or {}).get("used")),
                                  "profile_measurements_reported": sum(1 for j in prof if any(
                                      any(str(t[1]).startswith("profile") and (t[2] or 0) > 0 for t in (m.get("methods") or []))
                                      for m in j["measurements"] if m.get("value") is not None)),
                                  "score_given": sum(1 for j in prof if j["assessment"].get("score") is not None)}
    # oblique band on held-out singles
    J = load_res("heldout")
    ob = defaultdict(lambda: defaultdict(int))
    for j in J:
        if j["meta"]["kind"] != "single":
            continue
        rec = A2._DS.get("heldout_v3", {}).get(j["meta"]["item_ids"][0]) or next(r for r in Dataset("heldout_v3").records() if r.item_id == j["meta"]["item_ids"][0])
        b = A2.band(rec.pose_rel_deg["yaw"])
        nfm = sum(1 for m in j["measurements"] if m.get("value") is not None and any(t[1] in ("raw2d", "normalized") and (t[2] or 0) > 0 for t in (m.get("methods") or [])))
        ob[b]["items"] += 1; ob[b]["with_frontal"] += int(nfm > 0)
    out["oblique_band_singles"] = {k: dict(v) for k, v in sorted(ob.items())}
    # guidance loop v3
    A2.V2 = V3
    gl = A2.guidance()
    out["guidance_v3"] = gl
    return out


def main():
    res = {"date": time.strftime("%Y-%m-%d %H:%M")}
    for name, fn in (("fusion_singles", fusion_and_singles), ("score", score), ("flags_all_london", flags_all),
                     ("same_subject", same_subject), ("regression", regression)):
        try:
            res[name] = fn()
        except Exception as e:
            import traceback
            res[name] = {"error": f"{type(e).__name__}: {e}", "trace": traceback.format_exc()[-1500:]}
        print(name, "done", flush=True)
    se = V3 / "stale_exif_check.json"
    if se.exists():
        x = json.loads(se.read_text())
        res["stale_exif"] = {"n": len(x), "flagged": sum(i["flagged"] for i in x), "numeric_withheld": sum(not i["numeric"] for i in x),
                             "bounds_cover": sum(i["covered"] for i in x)}
    rf = V3 / "recompute_flags.json"
    res["recompute_flags"] = json.loads(rf.read_text()) if rf.exists() else None
    RES.mkdir(exist_ok=True)
    (RES / "engine_validation_v3.json").write_text(json.dumps(res, indent=1, default=float))
    print("written")


if __name__ == "__main__":
    main()
