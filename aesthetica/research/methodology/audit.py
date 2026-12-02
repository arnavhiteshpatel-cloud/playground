"""Fairness / residual audit of out-of-fold predictions (never uses group labels as inputs).

Groups: panel (dataset), face sex, age band, London ethnicity label (audit only; n <= 8 per non-white group per
sex -> inconclusive by design), plus correlation of residuals with mean skin lightness / redness / yellowness
(audit-only colour statistics; checks that the model does not encode colourism).
Writes research/methodology/results/audit.json.
"""
from __future__ import annotations

import sys

import numpy as np
import pandas as pd
from scipy import stats

import features as F
from common import DERIVED, save_json

MODELS = sys.argv[1].split(",") if len(sys.argv) > 1 else ["d_siglipn_loose_pooled", "d_siglip_loose_pooled", "c_elig_geometry_3d", "e_hybrid_elig_siglip", "d_dinov2_loose_pooled", "c_elig_with_skin"]


def boot_mean_ci(x, B=2000, seed=0):
    rng = np.random.default_rng(seed)
    x = np.asarray(x, float)
    if len(x) < 3:
        return [float("nan"), float("nan")]
    m = [np.mean(x[rng.integers(0, len(x), len(x))]) for _ in range(B)]
    return [float(np.percentile(m, 2.5)), float(np.percentile(m, 97.5))]


def main():
    o = pd.read_csv(DERIVED / "oof_predictions.csv")
    df = F.build("nf")[["uid", "age", "eth", "skin:audit_mean_L", "skin:audit_mean_a", "skin:audit_mean_b"]]
    o = o.merge(df, on="uid", how="left")
    o["age_band"] = pd.cut(o["age"], [0, 24.99, 34.99, 200], labels=["18-24", "25-34", "35+"])
    # skin-luminance tertiles (audit-only mean skin L*), within panel so that studio exposure differences do not
    # define the groups
    o["skin_L_tertile"] = o.groupby("dataset")["skin:audit_mean_L"].transform(
        lambda x: pd.qcut(x, 3, labels=["darker third", "middle third", "lighter third"]).astype(str))
    o["eth_group"] = np.where(o["dataset"] == "3dsk", "3dsk (no labels)", np.where(o["eth"] == "white", "london white", "london non-white"))
    out = {"note": "residual = prediction - panel z (positive = model over-estimates). Group labels used only here.",
           "models": {}}
    for m in MODELS:
        if m not in o:
            continue
        res = o[m] - o["z"]
        r = {"overall_mae": float(np.mean(np.abs(res)))}
        for g in ("dataset", "sex", "age_band", "eth_group", "eth", "skin_L_tertile"):
            rows = {}
            for k, sub in o.groupby(g, observed=True):
                rr = (sub[m] - sub["z"]).to_numpy()
                rows[str(k)] = {"n": int(len(rr)), "mean_residual": float(np.mean(rr)), "ci95": boot_mean_ci(rr),
                                "mae": float(np.mean(np.abs(rr))),
                                "r": float(np.corrcoef(sub[m], sub["z"])[0, 1]) if len(rr) > 5 else None}
            # omnibus test of group mean residuals (Kruskal-Wallis)
            groups = [(sub[m] - sub["z"]).to_numpy() for _, sub in o.groupby(g, observed=True) if len(sub) >= 3]
            p = float(stats.kruskal(*groups).pvalue) if len(groups) > 1 else None
            r[g] = {"groups": rows, "kruskal_p": p}
        for c in ("skin:audit_mean_L", "skin:audit_mean_a", "skin:audit_mean_b"):
            for s in ("female", "male"):
                sub = o[(o.sex == s)]
                x = sub[c] - sub.groupby("dataset")[c].transform("mean")
                ok = np.isfinite(x)
                rr = (sub[m] - sub["z"])[ok]
                rho, p = stats.spearmanr(x[ok], rr)
                rz, pz = stats.spearmanr(x[ok], sub["z"][ok])
                r[f"resid_vs_{c[11:]}_{s}"] = {"spearman": float(rho), "p": float(p), "target_vs_colour_spearman": float(rz), "target_p": float(pz)}
        out["models"][m] = r
        print(m, "MAE", round(r["overall_mae"], 3))
        for g in ("dataset", "sex", "age_band", "eth_group", "skin_L_tertile"):
            print("  ", g, {k: (v["n"], round(v["mean_residual"], 2), [round(x, 2) for x in v["ci95"]]) for k, v in r[g]["groups"].items()}, "KW p", None if r[g]["kruskal_p"] is None else round(r[g]["kruskal_p"], 3))
        print("   colour:", {k: round(v["spearman"], 2) for k, v in r.items() if k.startswith("resid_vs")})
    save_json("audit.json", out)


if __name__ == "__main__":
    main()
