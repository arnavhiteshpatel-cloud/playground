"""Validation v2 analysis -> validation/results/engine_validation_v2.json (numbers) ; engine_validation_v2.md is written
by v2_report.py from that JSON."""
from __future__ import annotations

import csv
import json
import os
import re
import time
from collections import defaultdict
from pathlib import Path

import numpy as np

os.environ.setdefault("AESTHETICA_VALIDATION_TEAM", "1")
from validation.harness.dataset import Dataset
from validation.harness.geometry import OUT_DIR, VALIDATION_ROOT
from validation.harness.landmark_sets import regions
from validation.scripts.engine_run_heldout import gt_engine_frame, SPECS
from validation.scripts.v2_guidance_fusion import abs_unit, EYE

from aesthetica.measure import compute_from_landmarks, get_spec

V2 = OUT_DIR / "v2"
RES = VALIDATION_ROOT / "results"
LON_INFO = VALIDATION_ROOT.parent / "data" / "face_research_lab_london" / "london_faces_info.csv"


def rows(path):
    p = Path(path)
    return [json.loads(l) for l in p.read_text().splitlines() if l.strip()] if p.exists() else []


def dedupe(rs, key="job_id"):
    d = {}
    for r in rs:
        d[r[key]] = r
    return list(d.values())


def med(v):
    v = [x for x in v if x is not None and np.isfinite(x)]
    return float(np.median(v)) if v else None


def pct(v, q):
    v = [x for x in v if x is not None and np.isfinite(x)]
    return float(np.percentile(v, q)) if v else None


def mean(v):
    v = [x for x in v if x is not None]
    return float(np.mean(v)) if v else None


# ------------------------------------------------------------------------------------------------ T1 component

def band(a):
    a = abs(a)
    return "0-15" if a <= 15 else "15-30" if a <= 30 else "30-35" if a <= 35 else "35-53" if a <= 53 else ">53"


def component_analysis():
    out = {}
    for split in ("heldout", "heldout_v2"):
        R = [r for r in rows(V2 / f"component_{split}.jsonl") if r.get("localized")]
        if not R:
            continue
        s = {"n_localized": len(R)}
        # pose by true yaw band
        pb = {}
        for v in ("noexif", "exif"):
            g = defaultdict(lambda: {"e": defaultdict(list), "c": defaultdict(list)})
            for r in R:
                p = r.get(f"pose_{v}")
                if not p:
                    continue
                b = band(r["gt_pose"]["yaw"])
                for i, k in enumerate(("yaw", "pitch", "roll")):
                    d = p[k] - r["gt_pose"][k]
                    g[b]["e"][k].append(d); g[b]["c"][k].append(abs(d) <= 1.96 * p["sd"][i])
            pb[v] = {b: {k: {"n": len(d["e"][k]), "mae": float(np.mean(np.abs(d["e"][k]))), "bias": float(np.median(d["e"][k])),
                             "coverage95": float(np.mean(d["c"][k]))} for k in ("yaw", "pitch", "roll")} for b, d in sorted(g.items())}
        s["pose_by_true_yaw_band"] = pb
        # frontal exclusion & view class by band (exif)
        fx = defaultdict(lambda: defaultdict(int))
        for r in R:
            p = r.get("pose_exif")
            if p:
                b = band(r["gt_pose"]["yaw"])
                fx[b]["n"] += 1; fx[b]["frontal_excluded"] += int(p["frontal_allowed"] is False)
                fx[b]["yaw_lower_bound"] += int(bool(p.get("yaw_lower_bound"))); fx[b][f"view_{p['view_class']}"] += 1
        s["frontal_exclusion_by_true_yaw_band"] = {b: dict(v) for b, v in sorted(fx.items())}
        # distance
        dd = {}
        for v in ("noexif", "exif", "stale"):
            sel = [r for r in R if r.get(f"pose_{v}")]
            if not sel:
                continue
            num = [r for r in sel if r[f"pose_{v}"]["dist"].get("numeric")]
            errs = [100 * (r[f"pose_{v}"]["dist"]["est"] / r["gt_dist_lm4_m"] - 1) for r in num]
            cov = [r[f"pose_{v}"]["dist"]["lo"] <= r["gt_dist_lm4_m"] <= r[f"pose_{v}"]["dist"]["hi"] for r in sel
                   if r[f"pose_{v}"]["dist"].get("lo") is not None]
            width = [r[f"pose_{v}"]["dist"]["hi"] / r[f"pose_{v}"]["dist"]["lo"] for r in sel if r[f"pose_{v}"]["dist"].get("lo")]
            dd[v] = {"n": len(sel), "numeric_fraction": len(num) / len(sel), "err_pct_median": med(errs),
                     "abs_err_pct_median": med([abs(e) for e in errs]), "abs_err_pct_p90": pct([abs(e) for e in errs], 90),
                     "bounds_coverage": mean(cov), "bounds_hi_over_lo_median": med(width),
                     "flagged_untrusted": mean(["camera.exif_focal_untrusted" in (r[f"pose_{v}"]["flags"] or []) for r in sel]),
                     "f35_interval_coverage": mean([r[f"pose_{v}"]["f35_lo95"] <= r["gt_f35"] <= r[f"pose_{v}"]["f35_hi95"] for r in sel
                                                     if r[f"pose_{v}"].get("f35_lo95") is not None])}
        s["distance"] = dd
        s["iris_scale_used_on_closed_eyes"] = {v: int(sum(bool((r.get(f"pose_{v}") or {}).get("iris_used")) for r in R)) for v in ("noexif", "exif")}
        s["envelope_inside_fraction"] = {v: mean([bool((r.get(f"envelope_{v}") or {}).get("inside")) for r in R]) for v in ("noexif", "exif")}
        out[split] = s
        out[split]["landmark_sd"] = landmark_sd(split, R)
    return out


def landmark_sd(split, R):
    ds = Dataset(split)
    recs = {r.item_id: r for r in ds.records()}
    ok_items = {r["item_id"] for r in R}
    reg = regions()
    reg_of = np.full(478, "other_mesh", dtype=object)
    for name in ("face_oval", "nose", "lips", "brows", "eyes", "iris"):
        reg_of[reg[name]] = name
    acc = defaultdict(lambda: {"cal": [], "tta": []})
    for d in rows(V2 / f"component_{split}_lm.jsonl"):
        if d["item_id"] not in ok_items:
            continue
        gt = recs[d["item_id"]].gt()
        e = np.abs(np.asarray(d["err"])); s = np.asarray(d["sd"])
        st = np.asarray(d["sd_tta"]) if d.get("sd_tta") is not None else None
        ok = (gt["vis_class"] == 2) & np.all(s > 0, axis=1)
        core = ok & gt["stable_core"].astype(bool)
        for i in np.where(ok)[0]:
            for key in (reg_of[i] + ("" if core[i] else "_noncore"),) + (("ALL_CORE",) if core[i] else ()):
                acc[key]["cal"] += list(e[i] / s[i])
                if st is not None and np.all(st[i] > 0):
                    acc[key]["tta"] += list(e[i] / st[i])
    out = {}
    for k, v in sorted(acc.items()):
        c = np.array(v["cal"]); t = np.array(v["tta"])
        if len(c) < 20:
            continue
        out[k] = {"n_axis_values": int(len(c)), "coverage_2sd_calibrated": float(np.mean(c <= 2)),
                  "coverage_1.96sd_calibrated": float(np.mean(c <= 1.96)), "median_err_over_sd_calibrated": float(np.median(c)),
                  "coverage_2sd_raw_tta": float(np.mean(t <= 2)) if len(t) else None,
                  "extra_factor_for_95": float(np.percentile(c, 95) / 1.96)}
    return out


# ------------------------------------------------------------------------------------------------ T1b measurement intervals

_GTV = {}


def gt_values_item(split, item_id, mirrored=False):
    key = (split, item_id)
    if key not in _GTV:
        rec = next(r for r in Dataset(split).records() if r.item_id == item_id) if split not in _DS else _DS[split][item_id]
        gt = rec.gt()
        pts = gt_engine_frame(gt, bool(rec.d.get("mirrored")))
        out = {}
        for mid in SPECS:
            spec = get_spec(mid)
            if any(EYE.search(l) for l in spec.get("anatomical_landmarks", [])):
                continue
            try:
                out[mid] = float(compute_from_landmarks(mid, pts, frame="frontal"))
            except Exception:
                pass
        _GTV[key] = (out, rec)
    return _GTV[key]


_DS = {}


def err_of(mid, v, g):
    if v is None or g is None:
        return None
    spec = get_spec(mid)
    if abs_unit(spec):
        return abs(v - g)
    return abs(100 * (v / g - 1)) if abs(g) > 1e-9 else None


def measurement_calibration():
    for s in ("heldout", "heldout_v2"):
        _DS[s] = {r.item_id: r for r in Dataset(s).records()}
    J = dedupe(rows(V2 / "res_heldout_0.jsonl"))
    per = defaultdict(lambda: defaultdict(list))   # (group) -> lists
    per_meas = defaultdict(lambda: defaultdict(list))
    oblique = defaultdict(lambda: defaultdict(int))
    for j in J:
        if j.get("error"):
            continue
        m = j["meta"]; split = m["split"]
        gtv, rec = gt_values_item(split, m["item_id"])
        yaw = abs(rec.pose_rel_deg["yaw"])
        grp0 = f"{split}/{'exif' if m.get('exif') else 'noexif'}"
        b = band(yaw)
        n_front = 0; n_prof = 0
        for x in j["measurements"]:
            mid = x["id"]
            if mid not in gtv or x.get("value") is None or x.get("status") not in ("measured", "corrected", "estimated"):
                continue
            is_prof = any(str(t[1]).startswith("profile") and (t[2] or 0) > 0 for t in (x.get("methods") or []))
            grp = grp0 + ("/profile_module" if is_prof else "")
            if is_prof:
                n_prof += 1
            else:
                n_front += 1
            g = gtv[mid]; e = err_of(mid, x["value"], g)
            if e is None:
                continue
            cov = (x["ci95"][0] <= g <= x["ci95"][1]) if x.get("ci95") else None
            per[grp]["err"].append(e); per[grp]["cov"].append(cov)
            per[grp + f"/yaw{b}"]["err"].append(e); per[grp + f"/yaw{b}"]["cov"].append(cov)
            per_meas[mid][grp + "_cov"].append(cov); per_meas[mid][grp + "_err"].append(e)
            # policy check: reported value vs raw2d candidate vs normalized candidate
            cand = {meth: val for (_iid, meth, _w, val, _ex) in (x.get("methods") or []) if val is not None}
            for meth in ("raw2d", "normalized"):
                if meth in cand:
                    per_meas[mid][grp + f"_err_{meth}"].append(err_of(mid, cand[meth], g))
            per_meas[mid][grp + "_err_reported_paired"].append(e if cand else None)
        oblique[f"{split}/yaw{b}"]["items"] += 1
        oblique[f"{split}/yaw{b}"]["frontal_measures_reported"] += n_front
        oblique[f"{split}/yaw{b}"]["items_with_any_frontal"] += int(n_front > 0)
        oblique[f"{split}/yaw{b}"]["profile_module_values"] += n_prof
        oblique[f"{split}/yaw{b}"]["score_given"] += int(j["assessment"].get("score") is not None)
    summ = {g: {"n": len(d["err"]), "abs_err_median": med(d["err"]), "abs_err_p90": pct(d["err"], 90),
                "ci95_coverage": mean([c for c in d["cov"] if c is not None])} for g, d in sorted(per.items())}
    pm = {}
    for mid, d in sorted(per_meas.items()):
        e = {"unit": get_spec(mid).get("unit"), "error_unit": "absolute" if abs_unit(get_spec(mid)) else "% of GT"}
        for grp in ("heldout/noexif", "heldout_v2/noexif", "heldout_v2/exif"):
            c = [x for x in d.get(grp + "_cov", []) if x is not None]
            if c:
                e[grp] = {"n": len(c), "ci95_coverage": float(np.mean(c)), "abs_err_median": med(d[grp + "_err"]),
                          "raw2d_candidate_err_median": med(d.get(grp + "_err_raw2d", [])),
                          "normalized_candidate_err_median": med(d.get(grp + "_err_normalized", []))}
        pm[mid] = e
    return {"by_group": summ, "per_measurement": pm, "oblique_band": {k: dict(v) for k, v in sorted(oblique.items())},
            "n_jobs": len(J)}


# ------------------------------------------------------------------------------------------------ London (T1 routing, T2 scale, T4 score)

def top_tier(a):
    """Most likely tier = argmax of tier_probabilities of the first framework (the 'tier' field is a sentence)."""
    fw = (a or {}).get("frameworks") or []
    tp = (fw[0].get("tier_probabilities") if fw else None) or {}
    return max(tp, key=tp.get) if tp else None


def london():
    info = {r["face_id"]: r for r in csv.DictReader(open(LON_INFO))}
    L = dedupe(rows(V2 / "res_london_0.jsonl") + rows(V2 / "res_london_1.jsonl"))
    L = [j for j in L if not j.get("error")]
    out = {"n_jobs": len(L)}
    frontal_ids = set(SPECS)
    # routing per folder
    rt = defaultdict(lambda: defaultdict(int))
    for j in L:
        fd = j["meta"]["folder"]; inp = (j["inputs"] or [{}])[0]
        n_front = sum(1 for m in j["measurements"] if m.get("value") is not None
                      and m.get("status") in ("measured", "corrected", "estimated")
                      and any(x[1] in ("raw2d", "normalized") and (x[2] or 0) > 0 for x in (m.get("methods") or [])))
        n_prof = sum(1 for m in j["measurements"] if m.get("value") is not None
                     and any(str(x[1]).startswith("profile") and (x[2] or 0) > 0 for x in (m.get("methods") or [])))
        pv = (inp.get("pose") or {}).get("view_class")
        rt[fd]["n"] += 1
        rt[fd]["face_detected"] += int(bool(inp.get("face_detected")))
        rt[fd]["frontal_landmark_measurements_reported"] += int(n_front > 0)
        rt[fd]["profile_measurements_reported"] += int(n_prof > 0)
        rt[fd]["profile_module_used"] += int(bool((inp.get("profile") or {}).get("used")))
        rt[fd][f"view_{pv}"] += 1
        rt[fd]["score_given"] += int(j["assessment"].get("score") is not None)
        rt[fd]["status_" + str(j["status"])] += 1
    out["routing_by_folder"] = {k: dict(v) for k, v in sorted(rt.items())}
    # absolute scale: iris-scaled mm measurements on fronts
    mm = defaultdict(lambda: defaultdict(dict))
    for j in L:
        fd = j["meta"]["folder"]; sid = j["meta"]["subject"]
        for m in j["measurements"]:
            if m["id"] in ("interpupillary_distance_mm", "intercanthal_width_mm", "biocular_width_mm", "face_width_mm",
                           "mouth_width_mm", "nasal_width_mm") and m.get("value") is not None:
                mm[m["id"]][fd][sid] = (m["value"], m.get("ci95"))
    sc = {}
    for mid, fds in mm.items():
        e = {}
        for fd, d in fds.items():
            vals = [v for v, _ in d.values()]
            by_sex = defaultdict(list)
            for sid, (v, _) in d.items():
                by_sex[info.get(sid, {}).get("face_gender")].append(v)
            e[fd] = {"n": len(vals), "median": med(vals), "sd": float(np.std(vals, ddof=1)) if len(vals) > 1 else None,
                     "by_sex_median": {k: med(v) for k, v in by_sex.items()},
                     "ci95_width_median": med([c[1] - c[0] for _, c in d.values() if c])}
        # test-retest: neutral front vs smiling front, same subject
        a, b = fds.get("neutral_front", {}), fds.get("smiling_front", {})
        common = sorted(set(a) & set(b))
        if common:
            diffs = [100 * (b[s][0] / a[s][0] - 1) for s in common]
            e["retest_smiling_vs_neutral_front"] = {"n": len(common), "median_pct": med(diffs), "abs_median_pct": med([abs(x) for x in diffs]),
                                                    "sd_pct": float(np.std(diffs, ddof=1)) if len(diffs) > 1 else None}
        sc[mid] = e
    out["absolute_scale"] = sc
    # mm availability on fronts
    out["mm_reported_fraction_front"] = {fd: mean([any(m["id"].endswith("_mm") and m.get("value") is not None for m in j["measurements"])
                                                   for j in L if j["meta"]["folder"] == fd]) for fd in ("neutral_front", "smiling_front")}
    # score consistency
    by_sub = defaultdict(dict)
    for j in L:
        by_sub[j["meta"]["subject"]][j["meta"]["folder"]] = j["assessment"]
    cons = {"n_subjects": len(by_sub)}
    pairs = defaultdict(list); withheld = defaultdict(int); n_f = defaultdict(int); widths = defaultdict(list)
    for sid, d in by_sub.items():
        for fd, a in d.items():
            n_f[fd] += 1
            if a.get("score") is None:
                withheld[fd] += 1
            elif a.get("interval"):
                widths[fd].append(a["interval"][1] - a["interval"][0])
        nf = d.get("neutral_front")
        if nf and nf.get("score") is not None:
            for fd, a in d.items():
                if fd != "neutral_front" and a.get("score") is not None:
                    diff = a["score"] - nf["score"]
                    half = (nf["interval"][1] - nf["interval"][0]) / 2 if nf.get("interval") else None
                    inside = (nf["interval"][0] <= a["score"] <= nf["interval"][1]) if nf.get("interval") else None
                    t1, t2 = top_tier(nf), top_tier(a)
                    pairs[fd].append({"diff": diff, "half_width": half, "inside_neutral_interval": inside, "tier_same": (t1 == t2) if (t1 and t2) else None})
    cons["withheld_fraction_by_folder"] = {fd: withheld[fd] / n_f[fd] for fd in sorted(n_f)}
    cons["interval_width_median_by_folder"] = {fd: med(v) for fd, v in sorted(widths.items())}
    cons["vs_neutral_front"] = {fd: {"n": len(p), "abs_diff_median": med([abs(x["diff"]) for x in p]), "diff_median": med([x["diff"] for x in p]),
                                     "abs_diff_p90": pct([abs(x["diff"]) for x in p], 90),
                                     "within_neutral_interval": mean([x["inside_neutral_interval"] for x in p if x["inside_neutral_interval"] is not None]),
                                     "tier_same": mean([x["tier_same"] for x in p if x["tier_same"] is not None])}
                                for fd, p in sorted(pairs.items())}
    out["score_consistency"] = cons
    # profile left vs right (same person): test-retest of profile-module measurements
    prof = defaultdict(dict)
    for j in L:
        fd = j["meta"]["folder"]
        if fd in ("neutral_left_profile", "neutral_right_profile"):
            prof[j["meta"]["subject"]][fd] = {m["id"]: m["value"] for m in j["measurements"] if m.get("value") is not None
                                             and any(str(x[1]).startswith("profile") for x in (m.get("methods") or []))}
    pr = defaultdict(list); allv = defaultdict(list)
    for sid, d in prof.items():
        for fd, v in d.items():
            for k, x in v.items():
                allv[k].append(x)
        if len(d) == 2:
            a, b = d["neutral_left_profile"], d["neutral_right_profile"]
            for k in set(a) & set(b):
                pr[k].append(abs(a[k] - b[k]))
    out["profile_left_right"] = {k: {"n_pairs": len(v), "abs_diff_median": med(v), "between_value_sd": float(np.std(allv[k], ddof=1)) if len(allv[k]) > 2 else None}
                                 for k, v in sorted(pr.items())}
    # degraded copies
    D = dedupe(rows(V2 / "res_london_degraded_0.jsonl") + rows(V2 / "res_london_degraded_1.jsonl"))
    base_by = {sid: d.get("neutral_front") for sid, d in by_sub.items()}
    dg = defaultdict(list)
    for j in D:
        if j.get("error"):
            continue
        sid = j["meta"]["subject"]; a = j["assessment"]; b0 = base_by.get(sid)
        if not b0:
            continue
        dg[j["meta"]["condition"]].append({
            "withheld": a.get("score") is None, "base_withheld": b0.get("score") is None,
            "diff": (a["score"] - b0["score"]) if (a.get("score") is not None and b0.get("score") is not None) else None,
            "width_ratio": ((a["interval"][1] - a["interval"][0]) / (b0["interval"][1] - b0["interval"][0]))
            if (a.get("interval") and b0.get("interval")) else None,
            "inside_base_interval": (b0["interval"][0] <= a["score"] <= b0["interval"][1]) if (a.get("score") is not None and b0.get("interval")) else None,
            "confidence": a.get("confidence_label"), "base_confidence": b0.get("confidence_label"),
            "tier_same": (top_tier(a) == top_tier(b0)) if (top_tier(a) and top_tier(b0)) else None})
    out["degraded"] = {c: {"n": len(v), "withheld_fraction": mean([x["withheld"] for x in v]),
                           "abs_diff_median": med([abs(x["diff"]) for x in v if x["diff"] is not None]),
                           "diff_median": med([x["diff"] for x in v if x["diff"] is not None]),
                           "abs_diff_max": max([abs(x["diff"]) for x in v if x["diff"] is not None], default=None),
                           "interval_width_ratio_median": med([x["width_ratio"] for x in v if x["width_ratio"] is not None]),
                           "inside_base_interval": mean([x["inside_base_interval"] for x in v if x["inside_base_interval"] is not None]),
                           "tier_same": mean([x["tier_same"] for x in v if x["tier_same"] is not None]),
                           "confidence_labels": dict(sorted({k: sum(1 for x in v if x["confidence"] == k) for k in {x["confidence"] for x in v}}.items(), key=lambda t: str(t[0])))}
                       for c, v in sorted(dg.items())}
    return out


# ------------------------------------------------------------------------------------------------ T3 gain

def gain():
    out = {}
    S = rows(V2 / "gain_synthetic.jsonl")
    if S:
        base = {r["view"]: r for r in S if r["identity"] == "base"}
        g = defaultdict(list)
        for r in S:
            if r["identity"] == "base" or r["view"] not in base:
                continue
            b = base[r["view"]]
            for mid, v in r["engine"].items():
                if mid not in b["engine"]:
                    continue
                spec = get_spec(mid)
                t1, t0 = r["truth"]["transported"].get(mid), b["truth"]["transported"].get(mid)
                if t1 is None or t0 is None:
                    continue
                dt = t1 - t0; de = v - b["engine"][mid]
                thr = 0.5 if abs_unit(spec) else 0.015 * abs(t0)
                if abs(dt) < thr:
                    continue
                g[mid].append({"identity": r["identity"], "view": r["view"], "gain": de / dt, "true_delta": dt,
                               "rel_true_delta_pct": None if abs_unit(spec) else 100 * dt / t0})
        out["synthetic"] = {mid: {"n": len(v), "gain_median": med([x["gain"] for x in v]), "gain_p25": pct([x["gain"] for x in v], 25),
                                  "gain_p75": pct([x["gain"] for x in v], 75),
                                  "slope_through_origin": float(sum(x["gain"] * x["true_delta"] ** 2 for x in v) / sum(x["true_delta"] ** 2 for x in v)),
                                  "identities": sorted({x["identity"] for x in v})} for mid, v in sorted(g.items())}
        # MediaPipe-canonical (frontal ortho) gain: what the GT definition itself captures
        gm = defaultdict(list)
        for r in S:
            if r["identity"] == "base" or r["view"] != "frontal_50mm_0.8m":
                continue
            b = base["frontal_50mm_0.8m"]
            for mid in r["truth"]["mp"]:
                t1, t0 = r["truth"]["transported"].get(mid), b["truth"]["transported"].get(mid)
                m1, m0 = r["truth"]["mp"].get(mid), b["truth"]["mp"].get(mid)
                if None in (t1, t0, m1, m0):
                    continue
                spec = get_spec(mid)
                thr = 0.5 if abs_unit(spec) else 0.015 * abs(t0)
                if abs(t1 - t0) >= thr:
                    gm[mid].append((m1 - m0) / (t1 - t0))
        out["synthetic_mediapipe_canonical"] = {mid: {"n": len(v), "gain_median": med(v)} for mid, v in sorted(gm.items())}
    W = rows(V2 / "gain_london_warps.jsonl")
    if W:
        g = defaultdict(lambda: defaultdict(list))
        det = defaultdict(list)
        for r in W:
            det[r["warp"]].append(r["detected"])
            if not r["detected"]:
                continue
            for mid, t in r["m_true"].items():
                v0, v1 = r["m0"].get(mid), r["m_det"].get(mid)
                if None in (t, v0, v1):
                    continue
                key = mid.split(":", 1)[1]
                spec = get_spec(key) if mid.startswith("reg:") else {"unit": "ratio", "id": key}
                dt = t - v0
                thr = 0.5 if (mid.startswith("reg:") and abs_unit(spec)) else 0.015 * abs(v0)
                if abs(dt) < thr:
                    continue
                g[mid][r["warp"]].append({"gain": (v1 - v0) / dt, "rel_true_delta_pct": 100 * dt / v0 if v0 else None})
        out["london_warps"] = {mid: {w: {"n": len(v), "gain_median": med([x["gain"] for x in v]), "gain_p25": pct([x["gain"] for x in v], 25),
                                         "gain_p75": pct([x["gain"] for x in v], 75),
                                         "true_delta_pct_median": med([x["rel_true_delta_pct"] for x in v])}
                                     for w, v in d.items()} for mid, d in sorted(g.items())}
        out["london_warps_detection"] = {w: mean(v) for w, v in det.items()}
    return out


# ------------------------------------------------------------------------------------------------ T5 / T6

def guidance():
    G = rows(V2 / "guidance_loop.jsonl")
    if not G:
        return None
    out = {"n": len(G), "items": []}
    agg = defaultdict(lambda: defaultdict(list))
    for r in G:
        e0 = r["before"]["errors"]; e1 = (r.get("after") or {}).get("errors") or {}
        common = sorted(set(e0) & set(e1))
        rec = {"identity": r["identity"], "distortion": r["distortion"], "top_literal": r["top_literal"],
               "chosen_factor": (r.get("chosen") or {}).get("factor"), "targets_dominant": r["targets_dominant"],
               "dominant_rank": r["dominant_rank_among_adjustments"],
               "err_before_median": med([e0[k] for k in common]) if common else med(list(e0.values())),
               "err_after_median": med([e1[k] for k in common]) if common else None,
               "n_common": len(common),
               "frac_measures_improved": mean([e1[k] < e0[k] for k in common]) if common else None,
               "n_high_mod_before": r["before"]["n_high_mod"], "n_high_mod_after": (r.get("after") or {}).get("n_high_mod"),
               "width_before_median": med([r["before"]["widths"][k] for k in common if k in r["before"]["widths"]]) if common else None,
               "width_after_median": med([r["after"]["widths"][k] for k in common if k in (r.get("after") or {}).get("widths", {})]) if common else None,
               "remaining_adjustments_after": (r.get("after") or {}).get("guidance_factors")}
        out["items"].append(rec)
        a = agg[r["distortion"]]
        for k in ("targets_dominant", "err_before_median", "err_after_median", "frac_measures_improved", "n_high_mod_before", "n_high_mod_after"):
            a[k].append(rec[k])
        a["chosen"].append(rec["chosen_factor"]); a["top_literal"].append((rec["top_literal"] or {}).get("factor"))
    out["by_distortion"] = {d: {"n": len(v["chosen"]), "targets_dominant": mean(v["targets_dominant"]),
                                "chosen_factors": dict(sorted({str(x): v["chosen"].count(x) for x in set(v["chosen"])}.items())),
                                "top_literal_factors": dict(sorted({str(x): v["top_literal"].count(x) for x in set(v["top_literal"])}.items())),
                                "err_before_median": med(v["err_before_median"]), "err_after_median": med(v["err_after_median"]),
                                "frac_measures_improved_median": med(v["frac_measures_improved"]),
                                "n_high_mod_before_median": med(v["n_high_mod_before"]), "n_high_mod_after_median": med(v["n_high_mod_after"])}
                            for d, v in sorted(agg.items())}
    return out


def fusion():
    F = rows(V2 / "fusion.jsonl")
    if not F:
        return None
    out = defaultdict(lambda: defaultdict(list))
    for r in F:
        ef = r["fused"]["errors"]
        for mid, e in ef.items():
            singles = [s["errors"].get(mid) for s in r["singles"] if s["errors"].get(mid) is not None]
            if not singles:
                continue
            o = out[r["set"]]
            o["fused"].append(e); o["best_single"].append(min(singles)); o["median_single"].append(float(np.median(singles)))
            o["fused_le_median_single"].append(e <= np.median(singles))
            if mid in r["fused"]["coverage"]:
                o["fused_cov"].append(r["fused"]["coverage"][mid])
            for s in r["singles"]:
                if mid in s["coverage"]:
                    o["single_cov"].append(s["coverage"][mid])
            fw = r["fused"]["widths"].get(mid); sw = [s["widths"].get(mid) for s in r["singles"] if s["widths"].get(mid) is not None]
            if fw is not None and sw:
                o["fused_width_over_median_single"].append(fw / np.median(sw))
    return {s: {"n_pairs": len(d["fused"]), "fused_err_median": med(d["fused"]), "best_single_err_median": med(d["best_single"]),
                "median_single_err_median": med(d["median_single"]), "fused_p90": pct(d["fused"], 90),
                "median_single_p90": pct(d["median_single"], 90),
                "fraction_fused_le_median_single": mean(d["fused_le_median_single"]),
                "fused_ci95_coverage": mean(d["fused_cov"]), "single_ci95_coverage": mean(d["single_cov"]),
                "fused_width_over_median_single_median": med(d["fused_width_over_median_single"])} for s, d in out.items()}


def iris_scale():
    R = rows(V2 / "iris_scale.jsonl")
    if not R:
        return None
    out = {}
    for fd in ("neutral_front", "smiling_front"):
        v = [r for r in R if r["folder"] == fd and r.get("implied_ipd_mm")]
        e = {"n": len(v), "implied_ipd_mm_median": med([r["implied_ipd_mm"] for r in v]),
             "implied_ipd_mm_sd": float(np.std([r["implied_ipd_mm"] for r in v], ddof=1)) if len(v) > 2 else None}
        for sx in ("male", "female"):
            w = [r["implied_ipd_mm"] for r in v if r["sex"] == sx]
            e[f"{sx}_median"] = med(w); e[f"{sx}_n"] = len(w)
        e["iris_left_right_ratio_sd_pct"] = float(100 * np.std([np.log(r["iris_lr_ratio"]) for r in v], ddof=1)) if len(v) > 2 else None
        if fd == "neutral_front":
            m = [r["manual_implied_ipd_mm"] for r in v if r.get("manual_implied_ipd_mm")]
            for sx in ("male", "female"):
                e[f"manual_{sx}_median"] = med([r["manual_implied_ipd_mm"] for r in v if r.get("manual_implied_ipd_mm") and r["sex"] == sx])
            e["manual_implied_ipd_mm_median"] = med(m); e["manual_implied_ipd_mm_sd"] = float(np.std(m, ddof=1)) if len(m) > 2 else None
            d = [np.log(r["implied_ipd_mm"] / r["manual_implied_ipd_mm"]) for r in v if r.get("manual_implied_ipd_mm")]
            e["engine_vs_manual_scale_log_sd_pct"] = float(100 * np.std(d, ddof=1)) if len(d) > 2 else None
            e["engine_vs_manual_scale_median_ratio"] = float(np.exp(np.median(d))) if d else None
        out[fd] = e
    a = {r["subject"]: r for r in R if r["folder"] == "neutral_front" and r.get("implied_ipd_mm")}
    b = {r["subject"]: r for r in R if r["folder"] == "smiling_front" and r.get("implied_ipd_mm")}
    common = sorted(set(a) & set(b))
    d = [np.log(b[s_]["implied_ipd_mm"] / a[s_]["implied_ipd_mm"]) for s_ in common]
    px = [np.log(b[s_]["ipd_px"] / a[s_]["ipd_px"]) for s_ in common]
    out["retest_neutral_vs_smiling"] = {"n": len(common), "log_ratio_sd_pct": float(100 * np.std(d, ddof=1)) if len(d) > 2 else None,
                                        "per_image_scale_noise_pct": float(100 * np.std(d, ddof=1) / np.sqrt(2)) if len(d) > 2 else None,
                                        "median_ratio": float(np.exp(np.median(d))) if d else None,
                                        "ipd_px_log_ratio_sd_pct": float(100 * np.std(px, ddof=1)) if len(px) > 2 else None}
    return out


def gain_classes(g):
    """Per measurement: class from the LEAST faithful London warp that changes it by >= 2 % (limiting component)."""
    out = {}
    for mid, d in (g.get("london_warps") or {}).items():
        # the least faithful substantially-affected component decides (|true change| >= 2 %, n >= 10)
        cands = [(v["gain_median"], w, v) for w, v in d.items() if v["n"] >= 10 and abs(v["true_delta_pct_median"] or 0) >= 2]
        if not cands:
            cands = [(v["gain_median"], w, v) for w, v in d.items() if v["n"] >= 10]
        if not cands:
            continue
        _, w, v = min(cands)
        iqr = v["gain_p75"] - v["gain_p25"]
        gm = v["gain_median"]
        if iqr > 0.35:
            cls = "unstable"
        elif 0.85 <= gm <= 1.15:
            cls = "faithful"
        elif gm >= 0.45:
            cls = "attenuated_stable"
        else:
            cls = "strongly_attenuated"
        allg = [x["gain_median"] for x in d.values() if x["n"] >= 10 and abs(x["true_delta_pct_median"] or 0) >= 2]
        out[mid] = {"limiting_warp": w, "gain_median": gm, "gain_iqr": iqr, "class": cls,
                    "gain_range_over_warps": [min(allg), max(allg)] if allg else None,
                    "synthetic_gain_median": ((g.get("synthetic") or {}).get(mid.split(":", 1)[1]) or {}).get("gain_median")}
    return out


def main():
    res = {"date": time.strftime("%Y-%m-%d %H:%M")}
    try:
        res["iris_scale"] = iris_scale()
    except Exception as e:
        res["iris_scale"] = {"error": str(e)}
    for name, fn in (("component", component_analysis), ("measurement_calibration", measurement_calibration), ("london", london),
                     ("gain", gain), ("guidance", guidance), ("fusion", fusion)):
        try:
            res[name] = fn()
        except Exception as e:
            import traceback
            res[name] = {"error": f"{type(e).__name__}: {e}", "trace": traceback.format_exc()[-1200:]}
        print(name, "done", flush=True)
    try:
        res["gain_classes"] = gain_classes(res["gain"])
    except Exception as e:
        res["gain_classes"] = {"error": str(e)}
    RES.mkdir(exist_ok=True)
    (RES / "engine_validation_v2.json").write_text(json.dumps(res, indent=1, default=float))
    print("written")


if __name__ == "__main__":
    main()
