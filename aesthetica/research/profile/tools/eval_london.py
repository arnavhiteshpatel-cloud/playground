"""Real-photo check of aesthetica.profile on the Face Research Lab London Set profile photos (DeBruine & Jones 2017,
CC BY 4.0; data/face_research_lab_london, kept local, never committed). No landmark ground truth exists, so this
measures: detection/facing success, flag behaviour (hair, beard, open mouth), and agreement between the subject's
left and right profile photos (same session) and between neutral and smiling photos.

    python research/profile/tools/eval_london.py run [--tta 2] [--limit N]
    python research/profile/tools/eval_london.py summary

Per-image numbers go to validation/out/profile_dev/london.jsonl (git-ignored); only aggregates are written to
research/profile/results/london_summary.json. Images are never copied.
"""
from __future__ import annotations

import argparse
import csv
import glob
import json
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "engine"))
DATA = ROOT / "data" / "face_research_lab_london"
OUT = ROOT / "validation" / "out" / "profile_dev"
RES = ROOT / "research" / "profile" / "results"
VIEWS = {"neutral_left_profile": ("neutral", "left"), "neutral_right_profile": ("neutral", "right"),
         "smiling_left_profile": ("smiling", "left"), "smiling_right_profile": ("smiling", "right")}


def run(tta=2, limit=None):
    from aesthetica.io import load_image
    from aesthetica.profile import analyze_profile
    info = {r["face_id"]: r for r in csv.DictReader(open(DATA / "london_faces_info.csv"))}
    OUT.mkdir(parents=True, exist_ok=True)
    ids = sorted(info)[:limit] if limit else sorted(info)
    with open(OUT / "london.jsonl", "w") as fo:
        for fid in ids:
            for folder, (expr, side) in VIEWS.items():
                ps = glob.glob(str(DATA / "images" / folder / f"{fid}_*.jpg"))
                if not ps:
                    continue
                img = load_image(ps[0])
                t = time.time()
                try:
                    r = analyze_profile(img, options={"tta": tta})
                except Exception as e:  # never expected; recorded
                    fo.write(json.dumps({"id": fid, "expr": expr, "side": side, "error": repr(e)}) + "\n")
                    continue
                rec = {"id": fid, "expr": expr, "side": side, "sex": info[fid]["face_gender"],
                       "status": r.status, "facing": r.facing, "time_s": time.time() - t,
                       "pitch": r.head_pitch.get("deg"), "flags": {k: v.get("value") for k, v in r.flags.items()},
                       "flag_detail": {k: {kk: vv for kk, vv in v.items() if kk != "evidence" and not isinstance(vv, dict)}
                                       for k, v in r.flags.items()},
                       "landmarks_found": [k for k, v in r.landmarks.items() if v.xy is not None],
                       "face_height_px": (abs(r.landmarks["me"].xy[1] - r.landmarks["n"].xy[1])
                                          if r.landmarks.get("me") and r.landmarks["me"].xy is not None
                                          and r.landmarks.get("n") and r.landmarks["n"].xy is not None else None),
                       "view": {k: v for k, v in r.view.items() if k != "evidence"},
                       "ear_depth_ratio": r.view.get("evidence", {}).get("ear_depth_ratio"),
                       "prn_protrusion_mm": r.view.get("evidence", {}).get("prn_protrusion_mm"),
                       "reasons": r.reasons[:6],
                       "measures": {m.id: {"value": m.value, "sd": m.sd, "rel": m.reliability} for m in r.measurements}}
                fo.write(json.dumps(rec) + "\n")
                fo.flush()
                print(fid, expr, side, r.status, r.facing, f"{rec['time_s']:.1f}s",
                      {k: v for k, v in rec["flags"].items() if v is True}, flush=True)


def summary():
    recs = [json.loads(l) for l in open(OUT / "london.jsonl")]
    recs = [r for r in recs if "error" not in r]
    out = {"n_images": len(recs), "n_subjects": len(set(r["id"] for r in recs))}
    out["status"] = {s: sum(r["status"] == s for r in recs) for s in set(r["status"] for r in recs)}
    out["facing_correct"] = float(np.mean([r["facing"] == r["side"] for r in recs]))
    out["facing_wrong_examples"] = sum(r["facing"] != r["side"] for r in recs)
    from aesthetica.profile import LANDMARK_ORDER
    out["landmark_found_rate"] = {k: float(np.mean([k in r["landmarks_found"] for r in recs])) for k in LANDMARK_ORDER}
    fl = {}
    for f in ("hair_over_forehead", "beard_over_chin_neck", "glasses", "open_mouth", "head_pitch", "background_clutter"):
        for expr in ("neutral", "smiling"):
            for sex in ("male", "female"):
                R = [r for r in recs if r["expr"] == expr and r["sex"] == sex]
                v = [r["flags"].get(f) for r in R if r["flags"].get(f) is not None]
                fl.setdefault(f, {})[f"{expr}_{sex}"] = {"rate": float(np.mean(v)) if v else None, "n": len(v)}
    out["flag_rates"] = fl
    pit = [r["pitch"] for r in recs if r["pitch"] is not None]
    out["pitch_deg"] = {"median": float(np.median(pit)), "p05": float(np.percentile(pit, 5)),
                        "p95": float(np.percentile(pit, 95))}
    # left/right agreement (neutral) and neutral/smiling change
    by = {}
    for r in recs:
        by.setdefault(r["id"], {})[(r["expr"], r["side"])] = r
    mids = sorted(set(m for r in recs for m in r["measures"]))
    agree = {}
    for mid in mids:
        lr, ns_d, vals = [], [], []
        for fid, d in by.items():
            a = d.get(("neutral", "left")); b = d.get(("neutral", "right"))
            if a and b:
                va, vb = a["measures"].get(mid, {}).get("value"), b["measures"].get(mid, {}).get("value")
                if va is not None and vb is not None:
                    lr.append(va - vb); vals.append(0.5 * (va + vb))
            for side in ("left", "right"):
                a = d.get(("neutral", side)); b = d.get(("smiling", side))
                if a and b:
                    va, vb = a["measures"].get(mid, {}).get("value"), b["measures"].get(mid, {}).get("value")
                    if va is not None and vb is not None:
                        ns_d.append(vb - va)
        if len(lr) >= 10:
            lr = np.array(lr); vals = np.array(vals)
            within_sd = float(np.std(lr, ddof=1) / np.sqrt(2))          # per-photo SD implied by L-R differences
            between_sd = float(np.std(vals, ddof=1))
            icc_like = float(max(0.0, 1 - within_sd ** 2 / max(between_sd ** 2, 1e-12)))
            agree[mid] = {"n_pairs": int(len(lr)), "median_abs_LR_diff": float(np.median(np.abs(lr))),
                          "mean_LR_diff": float(np.mean(lr)), "per_photo_sd_from_LR": within_sd,
                          "between_subject_sd": between_sd, "reliability_ratio": icc_like,
                          "mean_value": float(np.mean(vals)),
                          "neutral_to_smiling_change_median": float(np.median(ns_d)) if ns_d else None,
                          "neutral_to_smiling_n": len(ns_d)}
    out["left_right_agreement_neutral"] = agree
    out["time_s_median"] = float(np.median([r["time_s"] for r in recs]))
    RES.mkdir(parents=True, exist_ok=True)
    (RES / "london_summary.json").write_text(json.dumps(out, indent=1))
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["run", "summary"])
    ap.add_argument("--tta", type=int, default=2)
    ap.add_argument("--limit", type=int, default=None)
    a = ap.parse_args()
    if a.cmd == "run":
        run(a.tta, a.limit)
        s = summary()
    else:
        s = summary()
    print(json.dumps({k: v for k, v in s.items() if k != "left_right_agreement_neutral"}, indent=1))
    for k, v in s["left_right_agreement_neutral"].items():
        print(f"{k:38s} n={v['n_pairs']:3d} |L-R| med {v['median_abs_LR_diff']:7.2f}  photo SD {v['per_photo_sd_from_LR']:6.2f}"
              f"  between SD {v['between_subject_sd']:6.2f}  R={v['reliability_ratio']:.2f}  smile dmed "
              f"{v['neutral_to_smiling_change_median'] if v['neutral_to_smiling_change_median'] is not None else float('nan'):6.2f}")
