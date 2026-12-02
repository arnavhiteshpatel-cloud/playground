"""Fit the input-quality uncertainty term from degrade_calib.jsonl.

Model (per model mode m in {appearance, geometry}):   E[shift_m^2] = s0_m^2 + sum_k b_mk * f_k(metrics),  b >= 0
  shift = estimate on a degraded copy - estimate on the original photo of the same person
  f_k   = hinge features of the quality module's measured degradation metrics, zero within the range seen on the
          original studio reference photos (95th percentile of the originals) -> no penalty for reference-like
          photos, growing penalty with measured degradation.
Fitted by non-negative least squares, then scaled by a factor c so that 80 % of out-of-fold (leave-faces-out)
shifts fall inside +-1.2816 * c * sqrt(E[shift^2]).  Writes results/quality_calibration.json (also copied into
the params file by fit_final.py).
"""
from __future__ import annotations

import json

import numpy as np
from scipy.optimize import nnls

from common import DERIVED, RESULTS

import sys
from common import ROOT
sys.path.insert(0, str(ROOT / "engine"))
from aesthetica.aesthetics.quality_term import FEATURES, RETAKE, features, metric, transform  # noqa: E402

Z80 = 1.2815515655446004


def load():
    rows = [json.loads(l) for l in (DERIVED / "degrade_calib.jsonl").read_text().splitlines()]
    rows = [r for r in rows if r.get("usable")]
    npath = DERIVED / "degrade_calib_n.jsonl"
    if npath.exists():      # appearance estimates of the selected exposure-normalised model (degrade_renorm.py)
        zn = {(d["key"], d["cond"]): d["z_app_n"] for d in map(json.loads, npath.read_text().splitlines())}
        rows = [dict(r, z_app=zn[(r["key"], r["cond"])]) for r in rows if (r["key"], r["cond"]) in zn]
    orig = {r["key"]: r for r in rows if r["cond"] == "orig"}
    return rows, orig


def fit():
    rows, orig = load()
    # reference thresholds: 95th (or 5th) percentile of transformed metrics on the ORIGINAL studio photos
    ref = {}
    for k, (path, direction, tr) in FEATURES.items():
        v = [transform(metric(r["metrics"], path), direction, tr) for r in orig.values()]
        v = np.array([x for x in v if x is not None])
        if len(v) >= 10:
            ref[k] = float(np.percentile(v, 95 if direction in ("high", "high_abs") else 5))
    data = []
    for r in rows:
        if r["cond"] == "orig" or r["key"] not in orig:
            continue
        o = orig[r["key"]]
        f = features(r["metrics"], ref)
        data.append({"key": r["key"], "cond": r["cond"], "d_app": r["z_app"] - o["z_app"], "d_geo": r["z_geo"] - o["z_geo"],
                     **{f"f_{k}": (0.0 if v is None else v) for k, v in f.items()}})
    keys = sorted({d["key"] for d in data})
    fnames = [f"f_{k}" for k in FEATURES]
    X = np.array([[d[f] for f in fnames] for d in data])
    out = {"reference_thresholds": ref, "features": {k: {"metric": list(v[0]), "direction": v[1], "transform": v[2]}
                                                       for k, v in FEATURES.items()},
           "retake": RETAKE, "n_rows": len(data), "n_faces": len(keys), "modes": {}}
    rng = np.random.default_rng(0)
    folds = {k: i % 5 for i, k in enumerate(rng.permutation(keys))}
    fold = np.array([folds[d["key"]] for d in data])
    for mode in ("app", "geo"):
        y = np.array([d[f"d_{mode}"] for d in data])
        A = np.c_[np.ones(len(X)), X]
        coef, _ = nnls(A, y ** 2)
        # out-of-fold predicted variance for calibration of the scale factor
        pv = np.zeros(len(y))
        for k in range(5):
            tr, te = fold != k, fold == k
            c, _ = nnls(A[tr], y[tr] ** 2)
            pv[te] = A[te] @ c
        pv = np.maximum(pv, 1e-4)
        ratio = np.abs(y) / np.sqrt(pv)
        c80 = float(np.quantile(ratio, 0.8) / Z80)          # scale so that 80 % of OOF shifts are covered
        scale = max(1.0, c80)
        cov = {}
        for cond in sorted({d["cond"] for d in data}):
            m = np.array([d["cond"] == cond for d in data])
            cov[cond] = {"n": int(m.sum()), "median_abs_shift": float(np.median(np.abs(y[m]))),
                         "max_abs_shift": float(np.max(np.abs(y[m]))), "mean_shift": float(np.mean(y[m])),
                         "pred_sd_median": float(np.median(scale * np.sqrt(pv[m]))),
                         "coverage80_oof": float(np.mean(np.abs(y[m]) <= Z80 * scale * np.sqrt(pv[m])))}
        out["modes"]["appearance" if mode == "app" else "geometry"] = {
            "s0": float(np.sqrt(coef[0])), "b": dict(zip(FEATURES, map(float, coef[1:]))), "scale": scale,
            "coverage80_oof_all": float(np.mean(np.abs(y) <= Z80 * scale * np.sqrt(pv))),
            "rms_shift_all": float(np.sqrt(np.mean(y ** 2))), "by_condition": cov}
        print(mode, "s0", round(np.sqrt(coef[0]), 3), {k: round(v, 3) for k, v in zip(FEATURES, coef[1:])}, "scale", round(scale, 2),
              "cov", round(out["modes"]["appearance" if mode == "app" else "geometry"]["coverage80_oof_all"], 3))
        for cond, v in cov.items():
            print("   ", cond, {kk: round(vv, 2) for kk, vv in v.items()})
    (RESULTS / "quality_calibration.json").write_text(json.dumps(out, indent=1))
    return out


if __name__ == "__main__":
    fit()
