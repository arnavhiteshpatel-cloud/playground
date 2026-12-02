"""Fit the selected methodology on all reference faces and write registry/aesthetic_model_params.json.

Contents (aggregate statistics / fitted parameters only - no images, no rater-level data, no face ids):
  shape reference means + male-female axis, component standardisation stats, geometry-only model (within-sex
  ridge), interpretable model with skin, appearance (DINOv2) ridge, hybrid stacking weights, held-out residual
  SDs and validity statistics (from research/methodology/results/*.json), reference panel z distributions,
  individual-rater band, measurement / condition uncertainty terms, descriptive measurement norms.
Run after evaluate.py, stability.py and photo_jitter.py:  .venv/bin/python research/methodology/fit_final.py
"""
from __future__ import annotations

import datetime as dt
import json

import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge

import cv as C
import evaluate as E
import features as F
from common import RESULTS, ROOT, face_table
from features import S

PARAMS = ROOT / "registry" / "aesthetic_model_params.json"
GEOM_MODE_CANDIDATE = "c_interp_no_skin"
HYBRID_CANDIDATE = "e_hybrid_dinov2_interp"
FAMILIES = {
    "typicality": ["typ"], "sex_typicality": ["dimorph"],
    "adiposity_cues": ["adi:whr", "adi:cjwr", "adi:par", "adi:lfw"],
    "skin_evenness": ["skin:L_mid_sd", "skin:a_coarse_sd", "skin:b_coarse_sd", "skin:L_fine_sd"],
    "symmetry": ["m:facial_asymmetry_index"],
    "feature_proportions": ["m:eye_to_face_width_ratio", "m:eye_aspect_ratio", "m:lip_fullness_ratio",
                            "m:nose_to_face_width_ratio", "m:bigonial_bizygomatic_ratio", "m:eye_separation_ratio",
                            "m:lower_face_proportion"],
}


def _ridge_by_sex(X: pd.DataFrame, df: pd.DataFrame, alphas=(1, 3, 10, 30, 100, 300, 1000, 3000)):
    out = {}
    for s in ("female", "male"):
        m = (df.sex == s).to_numpy()
        a = C.ridge_cv_alpha(X[m].to_numpy(), df.z.to_numpy()[m], df.uid.to_numpy()[m], alphas)
        r = Ridge(alpha=a).fit(X[m].to_numpy(), df.z.to_numpy()[m])
        out[s] = {"alpha": a, "intercept": float(r.intercept_), "coef": dict(zip(X.columns, map(float, r.coef_)))}
    return out


def oof_resid_sd(cands: dict, name: str):
    o = pd.read_csv(ROOT / "data" / "derived" / "oof_predictions.csv")
    out = {}
    for s in ("female", "male"):
        m = o.sex == s
        res = o.loc[m, name] - o.loc[m, "z"]
        out[s] = float(np.sqrt(np.mean(res ** 2)))
    return out


def main():
    cands = json.loads((RESULTS / "candidates.json").read_text())
    df = F.build("nf")
    sm = C.ShapeModel("2d", n_pc=12).fit(df)
    d2 = pd.concat([df, sm.transform(df)], axis=1)
    cols_all = [c for c in sum(FAMILIES.values(), []) if c in d2.columns]
    st = C.zfit(d2, cols_all)
    Z = C.impute_zero(C.zapply(d2, cols_all, st))
    geo_cols = [c for c in cols_all if not c.startswith("skin:")]
    geom = _ridge_by_sex(Z[geo_cols], d2)
    interp = _ridge_by_sex(Z[cols_all], d2)
    # appearance model (pooled sexes + sex indicator, as evaluated)
    Xe = E._emb_X(d2, "dinov2s_loose")
    mu, sd = Xe.mean(0), Xe.std(0) + 1e-6
    Xs = (Xe - mu) / sd
    sx = (d2.sex == "male").to_numpy()[:, None] * 10.0
    A = np.hstack([Xs, sx])
    alphas = (10, 30, 100, 300, 1000, 3000, 10000, 30000, 100000)
    a = C.ridge_cv_alpha(A, d2.z.to_numpy(), d2.uid.to_numpy(), alphas)
    rm = Ridge(alpha=a).fit(A, d2.z.to_numpy())
    app = {"alpha": a, "intercept": float(rm.intercept_), "coef": rm.coef_[:-1].tolist(),
           "male_indicator_coef": float(rm.coef_[-1] * 10.0), "emb_mean": mu.tolist(), "emb_sd": sd.tolist(),
           "embedding": "dinov2_small CLS+mean-patch, loose aligned crop, flip-averaged (aesthetics.appearance)"}
    # stacking weights from 10-fold OOF predictions on all faces
    f = C.grouped_folds(d2.uid.to_numpy(), 10, 77, (d2.dataset + d2.sex).to_numpy())
    oe, oi = np.zeros(len(df)), np.zeros(len(df))
    for k in range(10):
        tr, te = f != k, f == k
        oe[te] = E.cand_embed(df[tr], df[te], emb="dinov2s_loose", pooled=True)[0]
        oi[te] = E.cand_interp(df[tr], df[te])[0]
    w = np.linalg.lstsq(np.c_[oe, oi, np.ones(len(df))], df.z.to_numpy(), rcond=None)[0]
    hyb_pred = w[0] * oe + w[1] * oi + w[2]
    hybrid = {"w_appearance": float(w[0]), "w_interpretable": float(w[1]), "intercept": float(w[2]),
              "resid_sd_insample_stack": {s: float(np.sqrt(np.mean((hyb_pred - df.z.to_numpy())[(df.sex == s).to_numpy()] ** 2)))
                                          for s in ("female", "male")}}

    def heldout(name):
        c = cands[name]
        return {"pooled": {k: c["pooled"][k] for k in ("r", "r_ci", "spearman", "mae", "mae_ci", "calib_slope")},
                "female": {k: c["female"][k] for k in ("r", "r_ci", "mae")},
                "male": {k: c["male"][k] for k in ("r", "r_ci", "mae")},
                "transfer": {k: {kk: v[kk] for kk in ("r", "r_ci", "mae")} for k, v in c["transfer"].items()},
                "coverage80": c["pooled"].get("coverage80_mean_over_repeats")}

    geom_sd = oof_resid_sd(cands, GEOM_MODE_CANDIDATE)
    hyb_sd = oof_resid_sd(cands, HYBRID_CANDIDATE)
    # shape reference (stored unit-size, centred)
    shape = {"landmark_index": S.SHAPE_IDX.tolist(), "mean_all": sm.mean_all.tolist(),
             "mean_female": sm.means["female"].tolist(), "mean_male": sm.means["male"].tolist(),
             "dimorph_axis": sm.axis.tolist(), "mode": "2d image x,y; similarity Procrustes"}
    stats = {s: {c: list(map(float, st[(c, s)])) for c in cols_all} for s in ("female", "male")}
    # reference panel distributions (z of panel means), per sex x panel
    ft = face_table()
    ref = {s: {d: sorted(map(float, ft[(ft.sex == s) & (ft.dataset == d)].z)) for d in ("london", "3dsk")} for s in ("female", "male")}
    rater = json.loads((RESULTS / "rater_model.json").read_text())
    extra = {}
    for nm in ("stability.json", "jitter.json", "audit.json", "interactions.json"):
        p = RESULTS / nm
        if p.exists():
            extra[nm[:-5]] = json.loads(p.read_text())
    # descriptive norms of relative registry measurements (within sex, both panels; no mm values - D-013)
    norms = {}
    mcols = [c for c in df.columns if c.startswith("m:")]
    for s in ("female", "male"):
        norms[s] = {}
        for c in mcols:
            v = df.loc[df.sex == s, c].astype(float).dropna()
            if len(v) >= 30:
                norms[s][c[2:]] = {"n": int(len(v)), "mean": float(v.mean()), "sd": float(v.std()),
                                   "q": [float(x) for x in np.percentile(v, [5, 25, 50, 75, 95])]}
    for k, v in {"adi:whr": "adiposity_whr", "adi:cjwr": "adiposity_cjwr", "adi:par": "adiposity_par", "adi:lfw": "adiposity_lfw"}.items():
        for s in ("female", "male"):
            x = d2.loc[d2.sex == s, k].astype(float).dropna()
            norms[s][v] = {"n": int(len(x)), "mean": float(x.mean()), "sd": float(x.std()),
                           "q": [float(q) for q in np.percentile(x, [5, 25, 50, 75, 95])]}
    for s in ("female", "male"):
        for k in ("typ", "dimorph"):
            x = d2.loc[d2.sex == s, k]
            norms[s][k] = {"n": int(len(x)), "mean": float(x.mean()), "sd": float(x.std()),
                           "q": [float(q) for q in np.percentile(x, [5, 25, 50, 75, 95])]}
    out = {
        "version": "0.1.0", "fitted": dt.date.today().isoformat(),
        "provenance": "research/methodology/fit_final.py on London (strict, adult raters) + 3DSK neutral-front photos; "
                      "features from engine pipeline stages (TTA 8)",
        "n_faces": {s: {d: int(((df.sex == s) & (df.dataset == d)).sum()) for d in ("london", "3dsk")} for s in ("female", "male")},
        "families": FAMILIES, "shape": shape, "component_stats": stats,
        "geometry_model": {"columns": geo_cols, "by_sex": geom, "resid_sd": geom_sd, "heldout": heldout(GEOM_MODE_CANDIDATE),
                           "candidate": GEOM_MODE_CANDIDATE},
        "interpretable_model": {"columns": cols_all, "by_sex": interp},
        "appearance_model": app,
        "hybrid": {**hybrid, "resid_sd": hyb_sd, "heldout": heldout(HYBRID_CANDIDATE), "candidate": HYBRID_CANDIDATE},
        "reference_z": ref,
        "rater_band": rater["individual_rater_band_by_sex"],
        "rater_stats": {k: {kk: v[kk] for kk in ("share_face", "share_rater", "share_resid", "icc31")} | {
            "r_new_rater_vs_panel_mean": v["leave_one_rater_out"]["r_mean"]} for k, v in rater["panels"].items()},
        "norms": norms,
        **extra,
    }
    PARAMS.write_text(json.dumps(out, indent=None, separators=(",", ":")))
    print("wrote", PARAMS, PARAMS.stat().st_size, "bytes")
    print("geometry heldout", out["geometry_model"]["heldout"]["pooled"]["r"], "hybrid", out["hybrid"]["heldout"]["pooled"]["r"])
    print("stack weights", w)


if __name__ == "__main__":
    main()
