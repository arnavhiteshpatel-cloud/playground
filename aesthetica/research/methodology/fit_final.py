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
GEOM_MODE_CANDIDATE = "c_elig_geometry_3d"
APPEARANCE_CANDIDATE = "d_siglipn_loose_pooled"  # selected: exposure-normalised crop (plain d_siglip_loose_pooled: same r, exposure-dependent)
APP_EMB = "siglipb16n_loose"
APP_PREPROC = "expnorm_v1"
APP_MODEL_ID = "siglip_b16_vision"
# Scored families after D-015 (adiposity, symmetry, canthal tilt and feature-proportion proxies: descriptive only).
FAMILIES = {
    "typicality": ["typ"],
    "sex_typicality": ["dimorph", "dimorph^2"],
    "skin_evenness": ["skin:L_mid_sd", "skin:a_coarse_sd", "skin:b_coarse_sd", "skin:L_fine_sd"],
}
SEX_COLS = {"female": ["typ", "dimorph", "dimorph^2"], "male": ["typ"]}   # = evaluate.ELIG
# Family redundancy map (review_science F10): registry proxies that belong to a scored or descriptive family and
# are therefore never scored next to it.
REDUNDANCY_MAP = {
    "typicality": ["shape_typicality_distance"],
    "sex_typicality": ["shape_dimorphism_index", "lip_fullness_ratio", "eye_to_face_width_ratio", "eye_aspect_ratio",
                       "nose_to_face_width_ratio", "chin_height_proportion", "bigonial_bizygomatic_ratio",
                       "brow_to_lid_distance_ratio"],
    "adiposity (descriptive only, D-015)": ["fwhr", "facial_index", "bigonial_bizygomatic_ratio", "landmarks:adiposity_whr",
                                             "landmarks:adiposity_cjwr", "landmarks:adiposity_par", "landmarks:adiposity_lfw"],
    "skin_evenness": ["skin_texture_index", "skin_tone_evenness", "periorbital_darkness"],
    "symmetry (descriptive only)": ["facial_asymmetry_index", "eyes_region_asymmetry", "brows_region_asymmetry",
                                    "nose_region_asymmetry", "mouth_region_asymmetry", "jaw_region_asymmetry",
                                    "cheeks_region_asymmetry", "hemiface_width_asymmetry"],
    "canthal tilt (descriptive only)": ["canthal_tilt_deg"],
}


def _ridge_by_sex(X: pd.DataFrame, df: pd.DataFrame, cfg: dict, alphas=(0.3, 1, 3, 10, 30, 100, 300, 1000)):
    out = {}
    for s in ("female", "male"):
        m = (df.sex == s).to_numpy()
        cols = [c for c in X.columns if (c in SEX_COLS[s] or (c.startswith("skin:") and s in cfg["skin_sexes"]))]
        Xs = X.loc[m, cols]
        a = C.ridge_cv_alpha(Xs.to_numpy(), df.z.to_numpy()[m], df.uid.to_numpy()[m], alphas)
        r = Ridge(alpha=a).fit(Xs.to_numpy(), df.z.to_numpy()[m])
        out[s] = {"alpha": a, "intercept": float(r.intercept_), "coef": dict(zip(cols, map(float, r.coef_)))}
    return out


def oof_resid_sd(cands: dict, name: str):
    o = pd.read_csv(ROOT / "data" / "derived" / "oof_predictions.csv")
    out = {}
    for s in ("female", "male"):
        m = o.sex == s
        res = o.loc[m, name] - o.loc[m, "z"]
        out[s] = float(np.sqrt(np.mean(res ** 2)))
    return out


GEOM_CFG = {"shape_mode": "3d", "skin_sexes": []}            # must match GEOM_MODE_CANDIDATE (scores in geometry mode)
EXPL_CFG = {"shape_mode": "3d", "skin_sexes": ["female"]}    # explanatory model in appearance mode (not part of the score)


def fit_interp(df: pd.DataFrame, cfg: dict) -> dict:
    """Fit the eligible interpretable within-sex ridge exactly as evaluate.cand_elig does."""
    sm = C.ShapeModel(cfg["shape_mode"], n_pc=12).fit(df)
    d2 = pd.concat([df, sm.transform(df)], axis=1)
    base = ["typ", "dimorph"] + (E.SKIN_COLS if cfg["skin_sexes"] else [])
    st = C.zfit(d2, base)
    Z = C.impute_zero(C.zapply(d2, base, st))
    Z["dimorph^2"] = Z["dimorph"] ** 2 - 1
    cols = ["typ", "dimorph", "dimorph^2"] + (E.SKIN_COLS if cfg["skin_sexes"] else [])
    shape = {"mode": cfg["shape_mode"], "mean_all": sm.mean_all.tolist(), "mean_female": sm.means["female"].tolist(),
             "mean_male": sm.means["male"].tolist(), "dimorph_axis": sm.axis.tolist(),
             "ref3d": None if sm.ref3d is None else sm.ref3d.tolist()}
    return {"shape_mode": cfg["shape_mode"], "config": cfg, "columns": cols, "by_sex": _ridge_by_sex(Z[cols], d2, cfg),
            "component_stats": {s: {c: list(map(float, st[(c, s)])) for c in base} for s in ("female", "male")},
            "_shape": shape, "_d2": d2}


def main():
    cands = json.loads((RESULTS / "candidates.json").read_text())
    df = F.build("nf")
    geom_m = fit_interp(df, GEOM_CFG)
    expl_m = fit_interp(df, EXPL_CFG)
    shape_models = {"3d": geom_m.pop("_shape")}
    expl_m.pop("_shape")
    d2 = expl_m.pop("_d2")
    geom_m.pop("_d2")
    # appearance model (pooled sexes + sex indicator, as evaluated)
    Xe = E._emb_X(d2, APP_EMB)
    mu, sd = Xe.mean(0), Xe.std(0) + 1e-6
    Xs = (Xe - mu) / sd
    sx = (d2.sex == "male").to_numpy()[:, None] * 10.0
    A = np.hstack([Xs, sx])
    alphas = (10, 30, 100, 300, 1000, 3000, 10000, 30000, 100000)
    a = C.ridge_cv_alpha(A, d2.z.to_numpy(), d2.uid.to_numpy(), alphas)
    rm = Ridge(alpha=a).fit(A, d2.z.to_numpy())
    app = {"alpha": a, "intercept": float(rm.intercept_), "coef": rm.coef_[:-1].tolist(),
           "male_indicator_coef": float(rm.coef_[-1] * 10.0), "emb_mean": mu.tolist(), "emb_sd": sd.tolist(),
           "model_id": APP_MODEL_ID, "preproc": APP_PREPROC,
           "embedding": "SigLIP-B/16 vision pooled output, loose aligned crop, flip-averaged (aesthetics.appearance)"}
    def heldout(name):
        c = cands[name]
        return {"pooled": {k: c["pooled"][k] for k in ("r", "r_ci", "spearman", "mae", "mae_ci", "calib_slope")},
                "female": {k: c["female"][k] for k in ("r", "r_ci", "mae")},
                "male": {k: c["male"][k] for k in ("r", "r_ci", "mae")},
                "transfer": {k: {kk: v[kk] for kk in ("r", "r_ci", "mae")} for k, v in c["transfer"].items()},
                "coverage80": c["pooled"].get("coverage80_mean_over_repeats")}

    geom_sd = oof_resid_sd(cands, GEOM_MODE_CANDIDATE)
    app_sd = oof_resid_sd(cands, APPEARANCE_CANDIDATE)
    shape = {"landmark_index": S.SHAPE_IDX.tolist(), "models": shape_models,
             "note": "unit-size centred reference configurations; 2d = image x,y similarity Procrustes; 3d = MediaPipe "
                     "x,y,z similarity Procrustes onto ref3d, then frontal x,y"}
    # reference panel distributions (z of panel means), per sex x panel
    ft = face_table()
    ref = {s: {d: sorted(map(float, ft[(ft.sex == s) & (ft.dataset == d)].z)) for d in ("london", "3dsk")} for s in ("female", "male")}
    rater = json.loads((RESULTS / "rater_model.json").read_text())
    extra = {}
    for nm in ("stability.json", "jitter.json", "audit.json", "interactions.json"):
        p = RESULTS / nm
        if p.exists():
            extra[nm[:-5]] = json.loads(p.read_text())
    qc = RESULTS / "quality_calibration.json"
    if qc.exists():
        q = json.loads(qc.read_text())
        extra["quality_model"] = {k: q[k] for k in ("reference_thresholds", "features", "retake")}
        extra["quality_model"]["modes"] = {m: {k: v[k] for k in ("s0", "b", "scale", "coverage80_oof_all", "rms_shift_all")}
                                           for m, v in q["modes"].items()}
        extra["quality_model"]["source"] = "research/methodology/degrade_calib.py + quality_fit.py"
    if "interactions" in extra:
        ret = extra["interactions"].get("retained", [])
        extra["interactions"] = {
            "method": extra["interactions"].get("method"),
            "retained": [],
            "excluded_by_policy": [{**r, "reason": "involves an adiposity proxy (lower-face width); adiposity is "
                                              "descriptive only (D-015)"} for r in ret],
            "note": "8 candidate interactions x 2 sexes tested on the full interpretable model; the only one passing the "
                    "Bonferroni-adjusted rule (sex-typicality x lower-face fullness, male faces, 3% MSE gain) involves an "
                    "adiposity proxy and is therefore not used. No interaction term is part of the shipped model."}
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
    # family support in our reference data (univariate.py): supported = some member Holm p < .05 within sex;
    # weak = some member unadjusted 95 % CI excludes 0; none otherwise
    uni = json.loads((RESULTS / "univariate.json").read_text())["rows"]
    support = {}
    for s in ("female", "male"):
        support[s] = {}
        for fam, cols in FAMILIES.items():
            rows = [r for r in uni if r["sex"] == s and r["feature"] in cols]
            if any(r["p_holm"] < 0.05 for r in rows):
                support[s][fam] = "supported"
            elif any(r["ci_lo"] > 0 or r["ci_hi"] < 0 for r in rows):
                support[s][fam] = "weak"
            else:
                support[s][fam] = "none"
    fams_ext = {k: list(v) for k, v in FAMILIES.items()}
    stab = extra.get("stability", {}).get("models", {})
    def _dom(name):
        b = [cands[name]["transfer"][k]["mean_bias"] for k in ("london->3dsk", "3dsk->london")]
        return {"sd": float(np.sqrt(np.mean(np.square(b)))), "biases": b}
    dom_app, dom_geo = _dom(APPEARANCE_CANDIDATE), _dom(GEOM_MODE_CANDIDATE)
    conditions = {"photo_domain_sd": {"appearance": dom_app["sd"], "geometry": dom_geo["sd"]},
                  "photo_domain_evidence": {"appearance_transfer_mean_bias": dom_app["biases"],
                                            "geometry_transfer_mean_bias": dom_geo["biases"],
                                            "note": "single-panel models score the other panel's photos lower in BOTH "
                                                    "directions -> photo-domain shift, not a face difference; user photos "
                                                    "are out of domain; RMS of the two biases used as an SD term"},
                  "smiling_sd": {
        "appearance": stab.get(APPEARANCE_CANDIDATE, {}).get("sf", {}).get("rms_shift"),
        "geometry": stab.get(GEOM_MODE_CANDIDATE, {}).get("sf", {}).get("rms_shift")},
        "source": "results/stability.json: RMS same-person shift neutral-front -> smiling-front (London, held-out persons)"}
    out = {
        "conditions": conditions,
        "family_support": support, "redundancy_map": REDUNDANCY_MAP,
        "descriptive_only": {"adiposity": "D-015", "symmetry": "D-015 / review_science F8", "canthal_tilt": "D-015 / F6",
                             "feature_proportions": "proxies of sex-typicality (review_science F10)"},
        "version": "0.1.0", "fitted": dt.date.today().isoformat(),
        "provenance": "research/methodology/fit_final.py on London (strict, adult raters) + 3DSK neutral-front photos; "
                      "features from engine pipeline stages (TTA 8)",
        "n_faces": {s: {d: int(((df.sex == s) & (df.dataset == d)).sum()) for d in ("london", "3dsk")} for s in ("female", "male")},
        "families": fams_ext, "shape": shape,
        "geometry_model": {**geom_m, "resid_sd": geom_sd, "heldout": heldout(GEOM_MODE_CANDIDATE),
                           "candidate": GEOM_MODE_CANDIDATE},
        "explanatory_model": {**expl_m, "note": "used only to explain (component contributions) in appearance mode; "
                                                 "not part of the score"},
        "appearance_model": {**app, "resid_sd": app_sd, "heldout": heldout(APPEARANCE_CANDIDATE),
                             "candidate": APPEARANCE_CANDIDATE},
        "rejected_hybrid": {"candidate": "e_hybrid_elig_siglip", "heldout": heldout("e_hybrid_elig_siglip"),
                            "reason": "no held-out gain over the appearance model alone and lower same-person stability "
                                      "across head pose (results/stability.json)"},
        "reference_z": ref,
        "rater_band": rater["individual_rater_band_by_sex"],
        "rater_stats": {k: {kk: v[kk] for kk in ("share_face", "share_rater", "share_resid", "icc31")} | {
            "r_new_rater_vs_panel_mean": v["leave_one_rater_out"]["r_mean"]} for k, v in rater["panels"].items()},
        "norms": norms,
        **extra,
    }
    PARAMS.write_text(json.dumps(out, indent=None, separators=(",", ":")))
    print("wrote", PARAMS, PARAMS.stat().st_size, "bytes")
    print("geometry heldout", out["geometry_model"]["heldout"]["female"], out["geometry_model"]["heldout"]["male"])
    print("appearance heldout", out["appearance_model"]["heldout"]["pooled"]["r"], app_sd, geom_sd)


if __name__ == "__main__":
    main()
