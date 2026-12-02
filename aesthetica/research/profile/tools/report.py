"""Aggregate development results into tables, the SD calibration and the ear-yaw calibration.

    python research/profile/tools/report.py calibrate --tag main     # writes engine/aesthetica/profile/sd_calibration.json
    python research/profile/tools/report.py tables --tag main        # prints markdown tables (README)

SD calibration: per measurement, factor = RMS(err / sd) over 'nominal-like' render conditions of the CALIBRATION
identities (base, id01), clipped to [1, 6] (never shrinks the reported spread); coverage of the calibrated 95 % CI is
then reported on the OTHER dev identities (id02, id03). Ear-yaw reference: median and robust SD of the ear depth
ratio over the London neutral profile photos (assumed near-lateral, studio protocol).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "engine"))
OUT = ROOT / "validation" / "out" / "profile_dev"
RES = ROOT / "research" / "profile" / "results"
CAL_PATH = ROOT / "engine" / "aesthetica" / "profile" / "sd_calibration.json"
CAL_IDS = ("base", "id01")
TEST_IDS = ("id02", "id03")


def load(tag):
    return [json.loads(l) for l in open(OUT / f"eval_{tag}.jsonl")]


def nominal_like(r):
    g, x = r["group"], r["x"]
    if g == "yaw":
        return 80 <= x <= 100
    if g == "yaw_left":
        return abs(x) == 90
    if g == "pitch":
        return abs(x) <= 10
    if g in ("lighting", "distance", "yaw_pitch"):
        return True
    if g == "background":
        return not str(x).startswith("clutter")
    if g == "resolution":
        return x >= 0.4
    return False


def calibrate(tag):
    recs = [r for r in load(tag) if nominal_like(r)]
    mids = sorted(set(m for r in recs for m in r["measures"]))
    infl, stats = {"_default": 1.0}, {}
    for mid in mids:
        z, zt, et, sdt = [], [], [], []
        for r in recs:
            m = r["measures"].get(mid)
            if not m or m["err"] is None or not m["sd"]:
                continue
            if r["identity"] in CAL_IDS:
                z.append(m["err"] / m["sd"])
            else:
                zt.append(m["err"] / m["sd"]); et.append(m["err"]); sdt.append(m["sd"])
        if len(z) < 5:
            continue
        z = np.clip(np.asarray(z), -10, 10)
        f = float(np.clip(np.sqrt(np.mean(z ** 2)), 1.0, 6.0))
        infl[mid] = round(f, 3)
        zt = np.asarray(zt)
        stats[mid] = {"n_cal": len(z), "rms_z_cal": float(np.sqrt(np.mean(z ** 2))), "factor": f,
                      "n_test": len(zt),
                      "coverage95_test_raw": float(np.mean(np.abs(zt) <= 1.96)) if len(zt) else None,
                      "coverage95_test_calibrated": float(np.mean(np.abs(zt) <= 1.96 * f)) if len(zt) else None,
                      "mae_test": float(np.mean(np.abs(et))) if et else None,
                      "mean_sd_test_calibrated": float(np.mean(sdt) * f) if sdt else None}
    cal = json.loads(CAL_PATH.read_text()) if CAL_PATH.exists() else {}
    cal["inflation"] = infl
    cal["inflation_note"] = (f"RMS(err/sd) on nominal-like development renders of {CAL_IDS} (eval tag '{tag}'), "
                             "clipped to [1, 6]; coverage reported on " + ", ".join(TEST_IDS))
    # ear-yaw reference from the London neutral profiles
    lp = OUT / "london.jsonl"
    if lp.exists():
        L = [json.loads(l) for l in open(lp)]
        r = np.array([x["ear_depth_ratio"] for x in L if x.get("expr") == "neutral" and x.get("ear_depth_ratio") is not None])
        if len(r) > 20:
            med = float(np.median(r)); mad = float(1.4826 * np.median(np.abs(r - med)))
            cal["ear_yaw"] = {"ratio_ref": round(med, 4), "ratio_ref_sd": round(mad, 4), "n": int(len(r)),
                              "source": "London neutral profiles (assumed ~lateral); median and 1.4826*MAD",
                              "p05": float(np.percentile(r, 5)), "p95": float(np.percentile(r, 95))}
    CAL_PATH.write_text(json.dumps(cal, indent=1))
    RES.mkdir(parents=True, exist_ok=True)
    (RES / "sd_calibration.json").write_text(json.dumps({"calibration": cal, "per_measure": stats}, indent=1))
    return cal, stats


def _fmt(v, d=2):
    return "-" if v is None or (isinstance(v, float) and not np.isfinite(v)) else f"{v:.{d}f}"


def tables(tag):
    from aesthetica.profile import LANDMARK_ORDER
    S = json.loads((RES / f"eval_{tag}_summary.json").read_text())
    out = []
    # landmark error by yaw
    g = S["groups"]["yaw"]
    xs = sorted(g["by_x"], key=float)
    out.append("| yaw (deg) | " + " | ".join(xs) + " |")
    out.append("|---" * (len(xs) + 1) + "|")
    out.append("| median landmark error (mm) | " + " | ".join(_fmt(g["by_x"][x]["lm_median_mm"]) for x in xs) + " |")
    for mid in ("facial_convexity_angle_deg", "nasofrontal_angle_deg", "nasolabial_angle_deg", "mentolabial_angle_deg",
                "cervicomental_angle", "e_line_lower_lip_ratio"):
        out.append(f"| MAE {mid} | " + " | ".join(_fmt(g["by_x"][x]["measure_mae"].get(mid), 1) for x in xs) + " |")
    out.append("| statuses | " + " | ".join("/".join(s[0] for s in g["by_x"][x]["status"]) for x in xs) + " |")
    print("\n".join(out)); out = []
    for grp in ("pitch", "distance", "lighting", "background", "resolution", "yaw_left", "yaw_pitch"):
        if grp not in S["groups"]:
            continue
        g = S["groups"][grp]
        print(f"\n**{grp}**")
        print("| x | n | median lm err (mm) | pitch MAE (deg) | " + " | ".join(
            ["convexity", "nasofrontal", "nasolabial", "mentolabial", "cervicomental", "E-line lower %"]) + " |")
        print("|---|---|---|---|---|---|---|---|---|---|")
        for x in sorted(g["by_x"], key=lambda s: (len(s), s)):
            b = g["by_x"][x]
            mm = b["measure_mae"]
            print(f"| {x} | {b['n']} | {_fmt(b['lm_median_mm'])} | {_fmt(b['pitch_mae'], 1)} | " + " | ".join(
                _fmt(mm.get(k), 1) for k in ("facial_convexity_angle_deg", "nasofrontal_angle_deg", "nasolabial_angle_deg",
                                              "mentolabial_angle_deg", "cervicomental_angle", "e_line_lower_lip_ratio")) + " |")
    g = S["groups"]["_nominal_like"]
    print("\n**Landmarks, nominal-like conditions (yaw 85-95, |pitch|<=10, lighting set)**")
    print("| landmark | n | median (mm) | p90 (mm) | missing |")
    print("|---|---|---|---|---|")
    for k in LANDMARK_ORDER:
        v = g["landmarks"].get(k)
        if v:
            print(f"| {k} | {v['n']} | {_fmt(v['median_mm'])} | {_fmt(v['p90_mm'])} | {v['missing']} |")
    print("\n**Measurements, nominal-like conditions**")
    print("| measurement | n | MAE | median abs | bias | p90 abs | mean SD | 95% CI coverage |")
    print("|---|---|---|---|---|---|---|---|")
    for mid, v in sorted(g["measures"].items()):
        print(f"| {mid} | {v['n']} | {_fmt(v['mae'])} | {_fmt(v['median_abs'])} | {_fmt(v['bias'])} | {_fmt(v['p90_abs'])} | "
              f"{_fmt(v['mean_sd'])} | {_fmt(v['ci95_coverage'])} |")
    if "pitch_err" in g:
        print("\npitch (nominal-like):", g["pitch_err"])
    print("silhouette error (nominal-like) px / mm:", g.get("silhouette_err_px_median"), g.get("silhouette_err_mm_median"))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["calibrate", "tables"])
    ap.add_argument("--tag", default="main")
    a = ap.parse_args()
    if a.cmd == "calibrate":
        cal, st = calibrate(a.tag)
        print(json.dumps(cal, indent=1))
        for k, v in st.items():
            print(f"{k:38s} f={v['factor']:.2f} cov_raw={_fmt(v['coverage95_test_raw'])} cov_cal={_fmt(v['coverage95_test_calibrated'])}")
    else:
        tables(a.tag)
