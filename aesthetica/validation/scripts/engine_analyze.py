"""Analyse the engine's held-out synthetic outputs (engine_run_heldout.py) and the London real-face outputs
(london_eval.py); write validation/results/engine_validation_v1.{md,json}.

Every number in the outputs is computed here from the stored per-item rows.
"""
from __future__ import annotations

import json
import os
import re
import time
from collections import defaultdict
from pathlib import Path

import numpy as np
from scipy.stats import wilcoxon, spearmanr

os.environ.setdefault("AESTHETICA_VALIDATION_TEAM", "1")
from validation.harness.dataset import Dataset
from validation.harness.geometry import OUT_DIR, VALIDATION_ROOT
from validation.harness.landmark_sets import regions, RATIOS

OUTE = OUT_DIR / "engine_eval"
OUTL = OUT_DIR / "london"
RES = VALIDATION_ROOT / "results"
RATIO_KEYS = list(RATIOS)
LATERAL_CONTOUR = {"face_width_height", "jaw_width_face_width", "mouth_width_face_width", "biocular_face_width"}
INTERIOR = [k for k in RATIO_KEYS if k not in LATERAL_CONTOUR]
POSE_EXPS = ("yaw_sweep", "pitch_sweep", "roll_sweep", "camera_height")
DIST_EXPS = ("distance_dolly", "distance_fixed_26mm", "distance_fixed_77mm", "focal_sweep")


def q(v, p):
    v = [x for x in v if x is not None and np.isfinite(x)]
    return float(np.percentile(v, p)) if v else None


def med(v):
    return q(v, 50)


def load_rows(path):
    return [json.loads(l) for l in Path(path).read_text().splitlines() if l.strip()]


# ------------------------------------------------------------------------------------------------ (a) pose

def pose_analysis(rows):
    out = {}
    def summarize(sel, variant):
        e = {"yaw": [], "pitch": [], "roll": []}; cov = {"yaw": [], "pitch": [], "roll": []}; z = {"yaw": [], "pitch": [], "roll": []}
        for r in sel:
            p = r.get(f"pose_{variant}")
            if not p:
                continue
            for i, k in enumerate(("yaw", "pitch", "roll")):
                d = p[k] - r["gt_pose"][k]
                e[k].append(d); cov[k].append(abs(d) <= 1.96 * p["sd"][i]); z[k].append(d / p["sd"][i])
        res = {}
        for k in e:
            a = np.array(e[k])
            if len(a) == 0:
                continue
            res[k] = {"n": int(len(a)), "mae": float(np.mean(np.abs(a))), "median_abs": float(np.median(np.abs(a))),
                      "bias_median": float(np.median(a)), "p90_abs": float(np.percentile(np.abs(a), 90)),
                      "max_abs": float(np.abs(a).max()), "coverage95": float(np.mean(cov[k])),
                      "z_abs_p95": float(np.percentile(np.abs(z[k]), 95)),
                      "mae_after_median_offset": float(np.mean(np.abs(a - np.median(a))))}
        return res
    groups = {
        "all_localized": [r for r in rows if r.get("localized")],
        "pose_sweeps": [r for r in rows if r.get("localized") and r["experiment"] in POSE_EXPS],
        "yaw_abs_le15": [r for r in rows if r.get("localized") and r["experiment"] == "yaw_sweep" and abs(r["gt_pose"]["yaw"]) <= 15],
        "yaw_abs_25_35": [r for r in rows if r.get("localized") and r["experiment"] == "yaw_sweep" and 25 <= abs(r["gt_pose"]["yaw"]) <= 35],
        "yaw_abs_45_55": [r for r in rows if r.get("localized") and r["experiment"] == "yaw_sweep" and 45 <= abs(r["gt_pose"]["yaw"]) <= 55],
        "pitch_sweep": [r for r in rows if r.get("localized") and r["experiment"] == "pitch_sweep"],
        "roll_sweep": [r for r in rows if r.get("localized") and r["experiment"] == "roll_sweep"],
        "camera_height": [r for r in rows if r.get("localized") and r["experiment"] == "camera_height"],
        "distance_and_focal": [r for r in rows if r.get("localized") and r["experiment"] in DIST_EXPS],
        "degradations": [r for r in rows if r.get("localized") and r["experiment"] in ("resolution", "compression", "blur", "noise_exposure_colour", "occlusion")],
        "lighting": [r for r in rows if r.get("localized") and r["experiment"].startswith("light_")],
        "scenarios": [r for r in rows if r.get("localized") and r["experiment"].startswith("scenario_")],
        "mirrored": [r for r in rows if r.get("localized") and r.get("mirrored")],
    }
    for g, sel in groups.items():
        out[g] = {v: summarize(sel, v) for v in ("noexif", "exif")}
    # yaw signed error by true yaw (exif)
    by = defaultdict(list)
    for r in rows:
        if r.get("localized") and r["experiment"] == "yaw_sweep" and r.get("pose_exif"):
            by[r["params"]["yaw"]].append(r["pose_exif"]["yaw"] - r["gt_pose"]["yaw"])
    out["yaw_signed_error_by_true_yaw_exif"] = {str(k): float(np.median(v)) for k, v in sorted(by.items())}
    return out


# ------------------------------------------------------------------------------------------------ (b) focal & distance

def focal_distance_analysis(rows):
    out = {}
    def summ(sel, variant):
        fe, fc, de, dc, meth = [], [], [], [], defaultdict(int)
        for r in sel:
            p = r.get(f"pose_{variant}")
            if not p or not r.get("gt_f35"):
                continue
            fe.append(np.log(p["f35"] / r["gt_f35"])); fc.append(p["f35_lo95"] <= r["gt_f35"] <= p["f35_hi95"])
            de.append(100 * (p["dist_est"] / r["gt_dist_lm4_m"] - 1)); dc.append(p["dist_lo"] <= r["gt_dist_lm4_m"] <= p["dist_hi"])
            meth[p["dist_method"]] += 1
        if not fe:
            return None
        fe, de = np.array(fe), np.array(de)
        return {"n": int(len(fe)), "f35_abs_log_err_median": float(np.median(np.abs(fe))),
                "f35_ratio_median": float(np.exp(np.median(fe))), "f35_interval_coverage": float(np.mean(fc)),
                "dist_err_pct_median": float(np.median(de)), "dist_abs_err_pct_median": float(np.median(np.abs(de))),
                "dist_abs_err_pct_p90": float(np.percentile(np.abs(de), 90)), "dist_interval_coverage": float(np.mean(dc)),
                "dist_methods": dict(meth)}
    loc = [r for r in rows if r.get("localized")]
    for g, sel in {"all": loc,
                   "dist_le_0.5m": [r for r in loc if r["gt_dist_lm4_m"] <= 0.55],
                   "dist_0.5_1.2m": [r for r in loc if 0.55 < r["gt_dist_lm4_m"] <= 1.25],
                   "dist_gt_1.2m": [r for r in loc if r["gt_dist_lm4_m"] > 1.25],
                   **{e: [r for r in loc if r["experiment"] == e] for e in DIST_EXPS}}.items():
        out[g] = {v: summ(sel, v) for v in ("noexif", "exif")}
    # crop equivalence: claimed (wrong) EXIF vs true EXIF vs direct
    ce = [r for r in rows if r["experiment"] == "crop_equivalence"]
    out["crop_equivalence"] = []
    for r in ce:
        d = {"identity": r["identity"], "condition": r["condition"], "gt_f35": r["gt_f35"], "claimed": r.get("exif_claimed")}
        for v in ("noexif", "exif", "exif_claimed"):
            p = r.get(f"pose_{v}")
            if p:
                d[v] = {"f35": p["f35"], "dist_err_pct": 100 * (p["dist_est"] / r["gt_dist_lm4_m"] - 1),
                        "dist_covered": p["dist_lo"] <= r["gt_dist_lm4_m"] <= p["dist_hi"],
                        "ratio_abs_err_pct_median": med([abs(100 * (r[f"ratio_norm_{v}"][k] / r["ratio_ref"][k] - 1)) for k in RATIO_KEYS])}
        out["crop_equivalence"].append(d)
    return out


# ------------------------------------------------------------------------------------------------ (c) normalisation

def cond_bins(r):
    e, p = r["experiment"], r["params"]
    if e == "yaw_sweep":
        a = abs(p["yaw"]); b = "0" if a == 0 else "5-15" if a <= 15 else "25-35" if a <= 35 else "45-55"
        return "frontal reference (0,0,0)" if a == 0 else f"yaw |{b}|"
    if e in ("pitch_sweep", "roll_sweep") and p.get(e.split("_")[0]) == 0:
        return None          # identical render to yaw_sweep yaw=0 (cached view) -> counted once
    if e == "pitch_sweep":
        a = p["pitch"]; return "pitch 0" if a == 0 else f"pitch {'+' if a > 0 else '-'}{'5-15' if abs(a) <= 15 else '25'}"
    if e == "roll_sweep":
        return f"roll |{'0' if p['roll'] == 0 else '5-15' if abs(p['roll']) <= 15 else '25'}|"
    if e == "camera_height":
        return f"camera pitch {'-20..-10' if p['cam_pitch'] < 0 else '+10..+20'}"
    if e in ("distance_dolly", "distance_fixed_26mm", "distance_fixed_77mm"):
        d = p["dist"]; b = "<0.4" if d < 0.4 else "0.4-0.7" if d < 0.75 else "0.75-1.3" if d < 1.3 else ">=1.3"
        return f"{e.replace('distance_', '')} d {b} m"
    if e == "focal_sweep":
        return f"focal f35 {'<=28' if p['f35'] <= 28 else '40-77' if p['f35'] <= 77 else '120'} @1m"
    if e.startswith("scenario_"):
        return e
    if e.startswith("light_"):
        return "lighting (all)"
    if e == "crop_equivalence":
        return "crop_equivalence"
    return f"degradation:{e} ({p.get('source')})"


def ratio_err(val, ref):
    return abs(100 * (val / ref - 1))


def paired_stats(raw, new):
    raw, new = np.asarray(raw), np.asarray(new)
    if len(raw) < 6:
        return None
    try:
        p = float(wilcoxon(raw, new).pvalue) if np.any(raw != new) else 1.0
    except ValueError:
        p = 1.0
    d = new - raw
    res = {"n": int(len(raw)), "median_raw": float(np.median(raw)), "median_new": float(np.median(new)),
           "p90_raw": float(np.percentile(raw, 90)), "p90_new": float(np.percentile(new, 90)),
           "max_raw": float(raw.max()), "max_new": float(new.max()),
           "frac_worse": float(np.mean(d > 0)), "frac_worse_by_1pp": float(np.mean(d > 1.0)),
           "frac_better_by_1pp": float(np.mean(d < -1.0)), "wilcoxon_p": p}
    floor = 1.0   # pp: below this raw median, "no increase > 0.25 pp" rule applies
    if res["median_raw"] > floor:
        med_ok = res["median_new"] <= 0.9 * res["median_raw"]
    else:
        med_ok = res["median_new"] <= res["median_raw"] + 0.25
    tail_ok = res["p90_new"] <= 1.05 * res["p90_raw"]
    sig_ok = p < 0.05 and res["median_new"] < res["median_raw"]
    res["accept"] = bool(med_ok and tail_ok and (sig_ok or res["median_raw"] <= floor))
    res["verdict"] = "ENABLE" if res["accept"] else ("NEUTRAL" if abs(res["median_new"] - res["median_raw"]) <= 0.25 and tail_ok else "DISABLE")
    return res


def normalization_analysis(rows, base_rows):
    base = {b["item_id"]: b for b in base_rows}
    groups = defaultdict(lambda: defaultdict(lambda: defaultdict(list)))
    per_ratio = defaultdict(lambda: defaultdict(lambda: defaultdict(list)))
    for r in rows:
        if not r.get("localized") or "ratio_norm_exif" not in r or "ratio_norm_noexif" not in r:
            continue
        g = cond_bins(r)
        if g is None:
            continue
        b = base.get(r["item_id"])
        for k in RATIO_KEYS:
            ref = r["ratio_ref"][k]
            vals = {"raw_tta": ratio_err(r["ratio_raw_tta"][k], ref), "norm_exif": ratio_err(r["ratio_norm_exif"][k], ref),
                    "norm_noexif": ratio_err(r["ratio_norm_noexif"][k], ref)}
            if r.get("ratio_mp3d"):
                vals["mp3d"] = ratio_err(r["ratio_mp3d"][k], ref)
            vals["mp_raw_baseline"] = abs(b["drift_raw_pct"][k]) if b and b.get("drift_raw_pct") else None
            sub = "interior" if k in INTERIOR else "lateral_contour"
            for vn, v in vals.items():
                groups[g][sub][vn].append(v)
                per_ratio[k][g][vn].append(v)
    out = {"by_condition": {}, "by_ratio": {}}
    for g in sorted(groups):
        out["by_condition"][g] = {}
        for sub in ("interior", "lateral_contour"):
            d = groups[g][sub]
            o = {}
            for vn in ("norm_exif", "norm_noexif", "mp3d"):
                if d.get(vn):
                    o[f"{vn}_vs_raw_tta"] = paired_stats(d["raw_tta"], d[vn])
            bl = [x for x in d["mp_raw_baseline"] if x is not None]
            o["mp_raw_baseline_median"] = med(bl)
            out["by_condition"][g][sub] = o
    for k in RATIO_KEYS:
        out["by_ratio"][k] = {}
        allraw, allex, allno = [], [], []
        for g, d in per_ratio[k].items():
            if g.startswith("degradation") or g.startswith("lighting"):
                continue
            allraw += d["raw_tta"]; allex += d["norm_exif"]; allno += d["norm_noexif"]
        out["by_ratio"][k]["geometry_conditions_pooled"] = {"exif": paired_stats(allraw, allex), "noexif": paired_stats(allraw, allno)}
    return out


def absolute_unit(spec) -> bool:
    """Angles, asymmetry/difference indices and positions are compared as absolute differences in their own unit
    (their GT values can be ~0, so relative errors are meaningless); ratios as relative % error."""
    u = str(spec.get("unit"))
    return ("deg" in u) or ("% of" in u) or ("fraction" in u) or ("asymmetry" in spec["id"]) or ("deviation" in spec["id"]) \
        or ("difference" in spec["id"])


def registry_analysis(rows):
    from aesthetica.measure import get_spec
    eye_pat = re.compile(r"^(ps_|pi_|p_|iris_|sci_|eyelid_crease)|at_pupil")
    per = defaultdict(lambda: {"raw": [], "exif": [], "noexif": []})
    for r in rows:
        if not r.get("localized") or r["experiment"] not in POSE_EXPS + DIST_EXPS or "reg_norm_exif" not in r:
            continue
        for mid, gv in r["reg_gt"].items():
            if gv is None:
                continue
            spec = get_spec(mid)
            absolute = absolute_unit(spec)
            def err(v):
                if v is None:
                    return None
                return abs(v - gv) if absolute else (abs(100 * (v / gv - 1)) if abs(gv) > 1e-9 else None)
            e = (err(r["reg_raw"].get(mid)), err(r["reg_norm_exif"].get(mid)), err(r["reg_norm_noexif"].get(mid)))
            if None in e:
                continue
            for k, v in zip(("raw", "exif", "noexif"), e):
                per[mid][k].append(v)
    out = {}
    for mid, d in sorted(per.items()):
        spec = get_spec(mid)
        eye = any(eye_pat.search(l) for l in spec.get("anatomical_landmarks", []))
        st = paired_stats(d["raw"], d["exif"])
        st2 = paired_stats(d["raw"], d["noexif"])
        out[mid] = {"unit": spec.get("unit"), "error_unit": f"absolute ({spec.get('unit')})" if absolute_unit(spec) else "% of GT",
                    "eye_dependent_not_validatable": bool(eye), "exif": st, "noexif": st2}
    return out


# ------------------------------------------------------------------------------------------------ (d) landmark SD

def landmark_sd_analysis(split="heldout"):
    ds = Dataset(split)
    recs = {r.item_id: r for r in ds.records()}
    items = {json.loads(l)["item_id"]: json.loads(l) for l in (OUTE / f"{split}_items.jsonl").read_text().splitlines()}
    reg = regions()
    reg_of = np.full(478, "other_mesh", dtype=object)
    for name in ("face_oval", "nose", "lips", "brows", "eyes", "iris"):
        reg_of[reg[name]] = name
    acc = defaultdict(lambda: {"e": [], "s": []})
    fam_acc = defaultdict(lambda: {"e": [], "s": []})
    for line in (OUTE / f"{split}_landmarks_partial.jsonl").read_text().splitlines():
        d = json.loads(line)
        it = items.get(d["item_id"])
        if not it or not it.get("localized"):
            continue
        gt = recs[d["item_id"]].gt()
        e = np.abs(np.asarray(d["err"]))            # (478,2) px
        s = np.asarray(d["sd"])                     # (478,2) px, -1 = NaN
        ok = (gt["vis_class"] == 2) & np.all(s > 0, axis=1)
        core = ok & gt["stable_core"].astype(bool)
        scale = float(gt["scale_px"])
        fam = "pose" if it["experiment"] in POSE_EXPS else "distance_focal" if it["experiment"] in DIST_EXPS else \
            "scenario" if it["experiment"].startswith("scenario") else "lighting" if it["experiment"].startswith("light") else "degradation"
        for i in np.where(ok)[0]:
            key = reg_of[i] + ("" if core[i] else "_noncore")
            acc[key]["e"] += list(e[i] / scale); acc[key]["s"] += list(s[i] / scale)
            if core[i]:
                acc["ALL_CORE"]["e"] += list(e[i] / scale); acc["ALL_CORE"]["s"] += list(s[i] / scale)
                fam_acc[fam]["e"] += list(e[i] / scale); fam_acc[fam]["s"] += list(s[i] / scale)
    def summ(d):
        e, s = np.array(d["e"]), np.array(d["s"])
        if len(e) < 20:
            return None
        r = e / s
        return {"n_axis_values": int(len(e)), "median_abs_err_pct_iod": float(100 * np.median(e)),
                "median_sd_pct_iod": float(100 * np.median(s)), "coverage_2sd": float(np.mean(r <= 2.0)),
                "coverage_1sd": float(np.mean(r <= 1.0)), "spearman_sd_vs_abs_err": float(spearmanr(s, e).statistic),
                "inflation_k95": float(np.percentile(r, 95) / 1.96), "inflation_k_for_2sd_95cov": float(np.percentile(r, 95) / 2.0),
                "median_err_over_sd": float(np.median(r))}
    return {"by_region": {k: summ(v) for k, v in sorted(acc.items())},
            "core_by_family": {k: summ(v) for k, v in sorted(fam_acc.items())},
            "note": "per-axis |error| vs per-axis TTA SD (K=8, ddof=1), clearly visible landmarks; error normalised by "
                    "frontal-equivalent outer-canthal px; inflation_k95 = Q95(|e|/sd)/1.96: multiply the SD by k so that "
                    "+-1.96 k SD covers 95 % of axis errors"}


# ------------------------------------------------------------------------------------------------ London

def london_analysis():
    out = {}
    tp = OUTL / "london_template_rows.jsonl"
    if tp.exists():
        T = load_rows(tp)
        from validation.scripts.london_eval import TEMPLATE_MAP, TEMPLATE_NOTES
        acc = {}
        for tag in ("mp", "eng"):
            per = {}
            for k in TEMPLATE_MAP:
                e = [np.array(r[f"{tag}_err_px"][k]) / r["ipd_manual_px"] * 100 for r in T if r.get(f"{tag}_detected")]
                if not e:
                    continue
                e = np.array(e)
                per[k] = {"n": int(len(e)), "median_err_pct_ipd": float(np.median(np.linalg.norm(e, axis=1))),
                          "p90_err_pct_ipd": float(np.percentile(np.linalg.norm(e, axis=1), 90)),
                          "bias_x_pct_ipd": float(np.median(e[:, 0])), "bias_y_pct_ipd": float(np.median(e[:, 1])),
                          "median_err_mm_at_ipd63": float(np.median(np.linalg.norm(e, axis=1)) * 0.63)}
            acc[tag] = per
            acc[f"{tag}_detection_rate"] = float(np.mean([bool(r.get(f"{tag}_detected")) for r in T]))
        # TTA SD calibration on real faces (engine)
        rs, cov = [], []
        for r in T:
            if not r.get("eng_detected"):
                continue
            for k in TEMPLATE_MAP:
                e = np.abs(np.array(r["eng_err_px"][k])); s = np.array(r["eng_sd_px"][k])
                if np.all(s > 0):
                    rs += list(e / s)
        rs = np.array(rs)
        acc["eng_tta_sd_vs_manual"] = {"n_axis_values": int(len(rs)), "median_err_over_sd": float(np.median(rs)),
                                       "coverage_2sd": float(np.mean(rs <= 2)), "inflation_k95": float(np.percentile(rs, 95) / 1.96)}
        acc["mapping"] = {k: {"template": v[0], "mediapipe": v[1]} for k, v in TEMPLATE_MAP.items()}
        acc["mapping_notes"] = TEMPLATE_NOTES
        out["template_accuracy"] = acc
        out["iris"] = iris_analysis(T)
    ep = OUTL / "london_engine_rows.jsonl"
    if ep.exists():
        E = load_rows(ep)
        out.update(london_consistency(E))
    return out


def iris_analysis(T):
    import csv
    info = {r["face_id"]: r for r in csv.DictReader(open(VALIDATION_ROOT.parent / "data" / "face_research_lab_london" / "london_faces_info.csv"))}
    res = {}
    def stats(vals):
        v = np.array([x for x in vals if x is not None and np.isfinite(x)])
        return {"n": int(len(v)), "median": float(np.median(v)), "mean": float(v.mean()), "sd": float(v.std(ddof=1))}
    # direct: MediaPipe iris diameter vs manual iris diameter (same images)
    for tag in ("mp", "eng"):
        rat = []
        for r in T:
            if r.get(f"{tag}_detected"):
                for a, b in zip(r[f"{tag}_iris_px"], r["iris_manual_px"]):
                    rat.append(a / b)
        res[f"{tag}_iris_over_manual_iris"] = stats(rat)
    # implied HVID from IPD (population mean 63 mm, Dodgson 2004) and en-en (Farkas 2005 NA White, sex-specific)
    ENEN = {"male": 32.9, "female": 31.6}
    rows = {"manual": [], "mp": [], "eng": []}
    for r in T:
        sid = r["image"].split("_")[0]
        sex = info.get(sid, {}).get("face_gender"); eth = info.get(sid, {}).get("face_eth")
        iris_m = np.mean(r["iris_manual_px"])
        rows["manual"].append({"sex": sex, "eth": eth, "iris_ipd": iris_m / r["ipd_manual_px"], "iris_enen": iris_m / r["enen_manual_px"]})
        for tag in ("mp", "eng"):
            if r.get(f"{tag}_detected"):
                ir = np.mean(r[f"{tag}_iris_px"])
                rows[tag].append({"sex": sex, "eth": eth, "iris_ipd": ir / r[f"{tag}_ipd_px"], "iris_enen": ir / r[f"{tag}_enen_px"],
                                  "iris_fissure": ir / r[f"{tag}_fissure_ctr_px"]})
    for tag, rr in rows.items():
        d = {"iris_over_ipd": stats([x["iris_ipd"] for x in rr]),
             "implied_hvid_mm_from_ipd63": stats([x["iris_ipd"] * 63.0 for x in rr]),
             "implied_hvid_mm_from_enen_sex_specific": stats([x["iris_enen"] * ENEN[x["sex"]] for x in rr if x["sex"] in ENEN]),
             "implied_hvid_mm_from_enen_white_only": stats([x["iris_enen"] * ENEN[x["sex"]] for x in rr if x["sex"] in ENEN and x["eth"] == "white"])}
        if tag != "manual":
            d["implied_hvid_mm_from_fissure_centre_63"] = stats([x["iris_fissure"] * 63.0 for x in rr])
        res[tag] = d
    res["norms"] = {"hvid_mm": "11.71 +- 0.42 (Rufer et al. 2005, Cornea 24:259, doi:10.1097/01.ico.0000148312.01805.53; "
                               "M 11.77, F 11.64); 11.80 (Hashemi et al. 2015, J Curr Ophthalmol 27:21, doi:10.1016/j.joco.2015.09.001)",
                    "ipd_mm": "adult mean ~63 mm, most adults 50-75 mm (Dodgson 2004, Proc SPIE 5291:36, doi:10.1117/12.529999; abstract)",
                    "en_en_mm": "North American White M 32.9, F 31.6 (Farkas et al. 2005 J Craniofac Surg 16:615, via Staka et al. 2017 "
                                "Tables 6-7; research/anatomy/norms/farkas2005_via_staka2017.csv)"}
    return res


def london_consistency(E):
    by = defaultdict(dict)
    for r in E:
        by[r["subject"]][r["folder"]] = r
    out = {}
    det = defaultdict(list); yaw = defaultdict(list); vclass = defaultdict(lambda: defaultdict(int))
    for r in E:
        det[r["folder"]].append(bool(r.get("n_faces")))
        if r.get("pose"):
            yaw[r["folder"]].append(r["pose"]["yaw"]); vclass[r["folder"]][r["pose"]["view_class"]] += 1
    out["london_detection"] = {f: {"rate": float(np.mean(v)), "n": len(v), "yaw_median": med(yaw[f]),
                                   "view_classes": dict(vclass[f])} for f, v in det.items()}
    # between-subject SD of each measurement (neutral front, normalised) for scaling
    def collect(folder, kind, key):
        return {s: d[folder][kind].get(key) for s, d in by.items() if folder in d and d[folder].get(kind)}
    from aesthetica.measure import get_spec
    meas = [("ratio", k) for k in RATIO_KEYS]
    reg_keys = sorted({k for r in E if r.get("reg_norm") for k in r["reg_norm"]})
    meas += [("reg", k) for k in reg_keys]
    def val(r, src, kind, key):
        d = r.get(f"{kind}_{src}") if kind == "ratio" else r.get(f"reg_{src}")
        return None if d is None else d.get(key)
    def diff(a, b, key, kind):
        if a is None or b is None:
            return None
        if kind == "reg" and absolute_unit(get_spec(key)):
            return abs(a - b)
        return abs(100 * (a / b - 1)) if abs(b) > 1e-9 else None
    cons = {}
    for kind, key in meas:
        unit = get_spec(key).get("unit") if kind == "reg" and absolute_unit(get_spec(key)) else "%"
        front_vals = [val(d["neutral_front"], "norm", kind, key) for d in by.values() if "neutral_front" in d and d["neutral_front"].get("n_faces")]
        front_vals = [v for v in front_vals if v is not None]
        if len(front_vals) < 10:
            continue
        sd_between = float(np.std(front_vals, ddof=1)); mean_between = float(np.mean(front_vals))
        sd_between_unit = sd_between if unit != "%" else 100 * sd_between / abs(mean_between) if mean_between else None
        entry = {"unit": unit, "between_subject_sd": sd_between_unit}
        for comp, (fa, fb) in {"smile_vs_neutral_front": ("smiling_front", "neutral_front"),
                               "left34_vs_front": ("neutral_left_3quarter", "neutral_front"),
                               "right34_vs_front": ("neutral_right_3quarter", "neutral_front")}.items():
            for src in ("raw", "norm"):
                ds_ = []
                for s, d in by.items():
                    if fa in d and fb in d and d[fa].get("n_faces") and d[fb].get("n_faces"):
                        x = diff(val(d[fa], src, kind, key), val(d[fb], src, kind, key), key, kind)
                        if x is not None:
                            ds_.append(x)
                entry[f"{comp}_{src}_median_absdiff"] = med(ds_)
                entry[f"{comp}_{src}_n"] = len(ds_)
            r_, n_ = entry[f"{comp}_raw_median_absdiff"], entry[f"{comp}_norm_median_absdiff"]
            if sd_between_unit:
                entry[f"{comp}_norm_over_between_sd"] = n_ / sd_between_unit if n_ is not None else None
        cons[f"{kind}:{key}"] = entry
    out["london_consistency"] = cons
    return out


# ------------------------------------------------------------------------------------------------ report

def main():
    rows = load_rows(OUTE / "heldout_items.jsonl")
    base_rows = load_rows(OUT_DIR / "baseline" / "per_item_heldout.jsonl")
    meta = json.loads((OUTE / "heldout_run_meta.json").read_text())
    res = {"meta": {**meta, "analysis_date": time.strftime("%Y-%m-%d %H:%M"), "split": "heldout",
                    "n_items": len(rows), "n_detected": sum(1 for r in rows if r.get("n_faces")),
                    "n_localized": sum(1 for r in rows if r.get("localized"))}}
    res["landmarks_tta_vs_baseline"] = {
        "nme_core_tta_median": med([r.get("nme_core_tta") for r in rows if r.get("localized")]),
        "mp_raw_baseline_nme_core_median_same_items": med([b.get("nme_core_visible") for b in base_rows
                                                          if b.get("localized") and b["item_id"] in {r["item_id"] for r in rows if r.get("localized")}]),
        "engine_detection_rate": float(np.mean([bool(r.get("n_faces")) for r in rows])),
        "baseline_detection_rate": float(np.mean([bool(b.get("detected")) for b in base_rows])),
        "engine_detection_by_experiment": {e: float(np.mean([bool(r.get("n_faces")) for r in rows if r["experiment"] == e]))
                                           for e in sorted({r["experiment"] for r in rows})}}
    res["pose"] = pose_analysis(rows)
    res["focal_distance"] = focal_distance_analysis(rows)
    res["normalization"] = normalization_analysis(rows, base_rows)
    res["registry_measurements"] = registry_analysis(rows)
    res["landmark_sd_calibration"] = landmark_sd_analysis()
    res["london"] = london_analysis()
    RES.mkdir(exist_ok=True)
    (RES / "engine_validation_v1.json").write_text(json.dumps(res, indent=1, default=float))
    print("written", RES / "engine_validation_v1.json")


if __name__ == "__main__":
    main()
