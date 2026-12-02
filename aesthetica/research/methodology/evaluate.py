"""Task 3 - candidate methodology evaluation with subject-grouped repeated cross-validation, within sex
(London + 3DSK pooled within sex; target = within-(dataset, sex) z of the panel-mean rating), cross-dataset
transfer, pose/expression stability, interval coverage, residual audits.

Run: .venv/bin/python research/methodology/evaluate.py  -> research/methodology/results/candidates.json
"""
from __future__ import annotations

import json
import sys
import time

import numpy as np
import pandas as pd
from sklearn.decomposition import PCA
from sklearn.linear_model import Ridge

import cv as C
import features as F
from common import DERIVED, RESULTS, save_json

INTERP_COLS = {
    "shape": ["typ", "dimorph"],
    "adiposity": ["adi:whr", "adi:cjwr", "adi:par", "adi:lfw"],
    "skin": ["skin:L_mid_sd", "skin:a_coarse_sd", "skin:b_coarse_sd", "skin:L_fine_sd"],
    "symmetry": ["m:facial_asymmetry_index"],
    "features": ["m:eye_to_face_width_ratio", "m:eye_aspect_ratio", "m:lip_fullness_ratio",
                 "m:nose_to_face_width_ratio", "m:bigonial_bizygomatic_ratio", "m:eye_separation_ratio",
                 "m:lower_face_proportion"],
}
QUAD = ["dimorph", "adi:whr", "adi:par", "m:eye_to_face_width_ratio", "m:lip_fullness_ratio",
        "m:nose_to_face_width_ratio", "m:eye_separation_ratio", "m:lower_face_proportion"]

# literature prior weights (research/science/REPORT.md + feature_priors.yaml); zero-order r used as weights of a
# composite that is afterwards linearly calibrated (2 parameters) - see docs/METHODOLOGY.md
PRIOR_W = {
    "typ": {"female": -0.37, "male": -0.37},                 # Rhodes 2006 real faces best estimate
    "dimorph": {"female": -0.24, "male": 0.0},              # femininity b .24 (Kleisner 2023); male: describe
    "adiposity": {"female": -0.35, "male": -0.35},          # de Jager 2018 range -.13..-.59; Foo 2017 -.35/-.50
    "skin": {"female": -0.40, "male": -0.40},               # Matts 2007 r > .40 (controlled photos)
    "asym": {"female": -0.10, "male": -0.10},               # Rhodes .25 shrunk 30-50 %; ~0 net of averageness
}

EMB_CACHE = {}


def load_emb(name):
    if name not in EMB_CACHE:
        z = np.load(DERIVED / f"embeddings_{name}.npz")
        EMB_CACHE[name] = dict(zip(z["keys"].tolist(), z["emb"]))
    return EMB_CACHE[name]


# ---------------------------------------------------------------------------------------------- candidates
def _comp_frame(train, test, shape_mode="2d", need_pc=False):
    sm = C.ShapeModel(shape_mode, n_pc=12).fit(train)
    tr = pd.concat([train, sm.transform(train)], axis=1)
    te = pd.concat([test, sm.transform(test)], axis=1)
    return tr, te


def _interp_X(tr, te, groups, quad=False, pcs=0):
    cols = sum(INTERP_COLS.values(), [])
    cols = [c for c in cols if c in tr.columns]
    if pcs:
        cols = cols + [f"pc{k+1}" for k in range(pcs)]
    st = C.zfit(tr, cols)
    Xtr, Xte = C.impute_zero(C.zapply(tr, cols, st)), C.impute_zero(C.zapply(te, cols, st))
    if quad:
        for c in [q for q in QUAD if q in cols]:
            Xtr[c + "^2"] = Xtr[c] ** 2 - 1
            Xte[c + "^2"] = Xte[c] ** 2 - 1
    return Xtr, Xte


def fit_within_sex(Xtr, ytr, Xte, sex_tr, sex_te, groups_tr, alphas=(1, 3, 10, 30, 100, 300, 1000, 3000)):
    pred = np.full(len(Xte), np.nan)
    info = {}
    for s in ("female", "male"):
        a, b = sex_tr == s, sex_te == s
        if b.sum() == 0:
            continue
        alpha = C.ridge_cv_alpha(Xtr[a], ytr[a], groups_tr[a], alphas)
        m = Ridge(alpha=alpha).fit(Xtr[a], ytr[a])
        pred[b] = m.predict(Xte[b])
        info[s] = {"alpha": alpha}
    return pred, info


def cand_community(train, test):
    s_tr, s_te = C.community_score(train, train), C.community_score(test, train)
    pred = np.zeros(len(test))
    for s in ("female", "male"):
        a, b = (train.sex == s).to_numpy(), (test.sex == s).to_numpy()
        k, c = np.polyfit(s_tr[a], train.z.to_numpy()[a], 1)
        pred[b] = k * s_te[b] + c
    return pred, s_te


def _prior_composite(tr, te, use_skin=True):
    comp_cols = {"typ": ["typ"], "dimorph": ["dimorph"], "adiposity": ["adi:whr", "adi:par", "adi:cjwr"],
                 "skin": ["skin:L_mid_sd", "skin:a_coarse_sd", "skin:b_coarse_sd"], "asym": ["m:facial_asymmetry_index"]}
    allc = sum(comp_cols.values(), [])
    st = C.zfit(tr, allc)
    Ztr, Zte = C.impute_zero(C.zapply(tr, allc, st)), C.impute_zero(C.zapply(te, allc, st))

    def comp(Z, df):
        out = np.zeros(len(df))
        for name, cols in comp_cols.items():
            if name == "skin" and not use_skin:
                continue
            v = Z[cols].mean(1).to_numpy()
            w = df["sex"].map(lambda s: PRIOR_W[name][s]).to_numpy()
            out += w * v
        return out
    return comp(Ztr, tr), comp(Zte, te)


def cand_prior(train, test, use_skin=True, shape_mode="2d"):
    tr, te = _comp_frame(train, test, shape_mode)
    s_tr, s_te = _prior_composite(tr, te, use_skin)
    pred = np.zeros(len(test))
    for s in ("female", "male"):
        a, b = (tr.sex == s).to_numpy(), (te.sex == s).to_numpy()
        k, c = np.polyfit(s_tr[a], tr.z.to_numpy()[a], 1)
        pred[b] = k * s_te[b] + c
    return pred, s_te


def cand_interp(train, test, quad=False, pcs=0, shape_mode="2d", drop=()):
    tr, te = _comp_frame(train, test, shape_mode)
    Xtr, Xte = _interp_X(tr, te, None, quad, pcs)
    if drop:
        keep = [c for c in Xtr.columns if not any(c.startswith(d) for d in drop)]
        Xtr, Xte = Xtr[keep], Xte[keep]
    pred, info = fit_within_sex(Xtr.to_numpy(), tr.z.to_numpy(), Xte.to_numpy(), tr.sex.to_numpy(),
                                te.sex.to_numpy(), tr.uid.to_numpy())
    return pred, info


def cand_facespace(train, test, n_pc=12, shape_mode="2d"):
    tr, te = _comp_frame(train, test, shape_mode)
    cols = [f"pc{k+1}" for k in range(n_pc)]
    st = C.zfit(tr, cols, by_sex=False)
    Xtr, Xte = C.zapply(tr, cols, st, False).to_numpy(), C.zapply(te, cols, st, False).to_numpy()
    return fit_within_sex(Xtr, tr.z.to_numpy(), Xte, tr.sex.to_numpy(), te.sex.to_numpy(), tr.uid.to_numpy())


def _emb_X(df, name):
    E = load_emb(name)
    return np.stack([E[k] for k in df["key"]])


def cand_embed(train, test, emb="dinov2s_loose", pooled=False, n_pca=None, extra=None):
    Xtr, Xte = _emb_X(train, emb), _emb_X(test, emb)
    mu, sd = Xtr.mean(0), Xtr.std(0) + 1e-6
    Xtr, Xte = (Xtr - mu) / sd, (Xte - mu) / sd
    if n_pca:
        p = PCA(n_components=n_pca, random_state=0).fit(Xtr)
        Xtr, Xte = p.transform(Xtr), p.transform(Xte)
        s = Xtr.std(0)
        Xtr, Xte = Xtr / s, Xte / s
    if extra is not None:
        Xtr, Xte = np.hstack([Xtr, extra[0]]), np.hstack([Xte, extra[1]])
    alphas = (10, 30, 100, 300, 1000, 3000, 10000, 30000, 100000)
    ytr = train.z.to_numpy()
    if pooled:
        # one model for both sexes (target is within-sex z; sex indicator added)
        sx = (train.sex == "male").to_numpy()[:, None] * 10.0
        sxe = (test.sex == "male").to_numpy()[:, None] * 10.0
        A, B = np.hstack([Xtr, sx]), np.hstack([Xte, sxe])
        a = C.ridge_cv_alpha(A, ytr, train.uid.to_numpy(), alphas)
        m = Ridge(alpha=a).fit(A, ytr)
        return m.predict(B), {"alpha": a}
    return fit_within_sex(Xtr, ytr, Xte, train.sex.to_numpy(), test.sex.to_numpy(), train.uid.to_numpy(), alphas)


def cand_hybrid(train, test, emb="dinov2s_loose", pooled=True):
    """Stack: embedding ridge prediction + interpretable ridge prediction, weights from inner CV."""
    p_e_te, _ = cand_embed(train, test, emb=emb, pooled=pooled)
    p_i_te, _ = cand_interp(train, test)
    # inner OOF on the training set for stacking weights
    f = C.grouped_folds(train.uid.to_numpy(), 3, 11, (train.dataset + train.sex).to_numpy())
    oe, oi = np.zeros(len(train)), np.zeros(len(train))
    for k in range(3):
        a, b = f != k, f == k
        oe[b] = cand_embed(train[a], train[b], emb=emb, pooled=pooled)[0]
        oi[b] = cand_interp(train[a], train[b])[0]
    X = np.c_[oe, oi]
    w = np.linalg.lstsq(np.c_[X, np.ones(len(X))], train.z.to_numpy(), rcond=None)[0]
    return w[0] * p_e_te + w[1] * p_i_te + w[2], {"w": w.tolist()}


# ---------------------------------------------------------------------------------------------- runners
def run_cv(df, fn, name, k=10, repeats=5, inner_resid=True, **kw):
    """Repeated grouped k-fold.  Returns OOF predictions averaged over repeats + per-fold training residual SD
    (from the training folds' own inner CV is too slow for all candidates; we use the residual SD of the OOF
    predictions of the *other* folds of the same repeat, which never includes the test face)."""
    groups = df.uid.to_numpy()
    strata = (df.dataset + df.sex).to_numpy()
    P = np.full((repeats, len(df)), np.nan)
    SDs = np.full((repeats, len(df)), np.nan)
    t0 = time.time()
    for r in range(repeats):
        f = C.grouped_folds(groups, k, 1000 + r, strata)
        for i in range(k):
            tr, te = f != i, f == i
            P[r, te] = fn(df[tr], df[te], **kw)[0]
        # interval SD for fold i = RMS of OOF residuals in the other folds, within sex
        res = P[r] - df.z.to_numpy()
        for i in range(k):
            for s in ("female", "male"):
                te = (f == i) & (df.sex == s).to_numpy()
                oth = (f != i) & (df.sex == s).to_numpy()
                SDs[r, te] = np.sqrt(np.mean(res[oth] ** 2))
    pm = P.mean(0)
    # metrics on each repeat (coverage needs the per-repeat SD), then averaged; r CI from bootstrap of the mean pred
    rep = [C.metrics(df.z, P[r], SDs[r]) for r in range(repeats)]
    out = {"name": name, "seconds": round(time.time() - t0, 1)}
    out["pooled"] = C.metrics(df.z, pm, SDs.mean(0))
    out["pooled"]["r_repeat_sd"] = float(np.std([m["r"] for m in rep]))
    out["pooled"]["coverage80_mean_over_repeats"] = float(np.mean([m["coverage80"] for m in rep]))
    for s in ("female", "male"):
        m = (df.sex == s).to_numpy()
        out[s] = C.metrics(df.z[m], pm[m], SDs.mean(0)[m])
    for d in ("london", "3dsk"):
        m = (df.dataset == d).to_numpy()
        out[f"ds_{d}"] = C.metrics(df.z[m], pm[m], SDs.mean(0)[m])
    return out, pm, SDs.mean(0)


def run_transfer(df, fn, name, **kw):
    out = {}
    for a, b in (("london", "3dsk"), ("3dsk", "london")):
        tr, te = df[df.dataset == a], df[df.dataset == b]
        p = fn(tr, te, **kw)[0]
        out[f"{a}->{b}"] = C.metrics(te.z, p)
        for s in ("female", "male"):
            m = (te.sex == s).to_numpy()
            out[f"{a}->{b}"][s] = {k: v for k, v in C.metrics(te.z[m], p[m]).items() if k in ("r", "r_ci", "mae")}
    return out


CANDIDATES = {
    "a_community_ideals": (cand_community, {}),
    "b_prior_geometry_only": (cand_prior, {"use_skin": False}),
    "b_prior_with_skin": (cand_prior, {"use_skin": True}),
    "b_prior_3d_alignment": (cand_prior, {"use_skin": True, "shape_mode": "3d"}),
    "c_interp_linear": (cand_interp, {}),
    "c_interp_quadratic": (cand_interp, {"quad": True}),
    "c_interp_no_skin": (cand_interp, {"drop": ("skin:",)}),
    "c_interp_quad_no_skin": (cand_interp, {"quad": True, "drop": ("skin:",)}),
    "c_interp_quad_no_skin_3d": (cand_interp, {"quad": True, "drop": ("skin:",), "shape_mode": "3d"}),
    "c_interp_quadratic_3d": (cand_interp, {"quad": True, "shape_mode": "3d"}),
    "c_interp_plus_facespace": (cand_interp, {"pcs": 12}),
    "c_facespace_pcs": (cand_facespace, {}),
    "d_dinov2_loose_within_sex": (cand_embed, {"emb": "dinov2s_loose"}),
    "d_dinov2_loose_pooled": (cand_embed, {"emb": "dinov2s_loose", "pooled": True}),
    "d_dinov2_tight_pooled": (cand_embed, {"emb": "dinov2s_tight", "pooled": True}),
    "d_siglip_loose_pooled": (cand_embed, {"emb": "siglipb16_loose", "pooled": True}),
    "d_siglip_tight_pooled": (cand_embed, {"emb": "siglipb16_tight", "pooled": True}),
    "e_hybrid_dinov2_interp": (cand_hybrid, {"emb": "dinov2s_loose"}),
    "e_hybrid_siglip_interp": (cand_hybrid, {"emb": "siglipb16_loose"}),
}


def main(only=None, repeats=5):
    df = F.build("nf")
    print("rows", len(df), df.groupby(["dataset", "sex"]).size().to_dict(), flush=True)
    allres = {}
    pth = RESULTS / "candidates.json"
    if pth.exists():
        allres = json.loads(pth.read_text())
    oof = {}
    for name, (fn, kw) in CANDIDATES.items():
        if only and name not in only:
            continue
        if any(k.startswith("d_") or k.startswith("e_") for k in [name]):
            try:
                load_emb(kw.get("emb", "dinov2s_loose"))
            except FileNotFoundError:
                print("skip (no embeddings)", name)
                continue
        res, pm, sd = run_cv(df, fn, name, repeats=2 if name.startswith("e_") else repeats, **kw)
        res["transfer"] = run_transfer(df, fn, name, **kw)
        allres[name] = res
        oof[name] = pm
        p = res["pooled"]
        print(f"{name:32s} r={p['r']:.3f} [{p['r_ci'][0]:.2f},{p['r_ci'][1]:.2f}] rho={p['spearman']:.3f} "
              f"MAE={p['mae']:.3f} cov80={p['coverage80_mean_over_repeats']:.2f} | F r={res['female']['r']:.2f} "
              f"M r={res['male']['r']:.2f} | L->3 r={res['transfer']['london->3dsk']['r']:.2f} "
              f"3->L r={res['transfer']['3dsk->london']['r']:.2f}  ({res['seconds']}s)", flush=True)
        save_json("candidates.json", allres)
        o = pd.DataFrame({"uid": df.uid, "z": df.z, "sex": df.sex, "dataset": df.dataset})
        prev = DERIVED / "oof_predictions.csv"
        if prev.exists():
            o = pd.read_csv(prev)
        o[name] = pm
        o.to_csv(prev, index=False)
    return allres




def run_stability(df, fn, name, poses=("sf", "nl3", "nr3", "sl3", "sr3"), k=10, seed=1000, **kw):
    """Same-person stability across London poses/expressions: models are trained on neutral-front rows of the
    training folds only and applied to the held-out persons' other photos."""
    extra = pd.concat([F.build(p).assign(pose=p) for p in poses], ignore_index=True)
    extra = extra[extra.dataset == "london"]
    groups = df.uid.to_numpy()
    f = C.grouped_folds(groups, k, seed, (df.dataset + df.sex).to_numpy())
    fold_of = dict(zip(groups, f))
    pn = np.full(len(df), np.nan)
    pe = np.full(len(extra), np.nan)
    for i in range(k):
        tr, te = f != i, f == i
        ex = extra.uid.map(fold_of).to_numpy() == i
        both = pd.concat([df[te], extra[ex]], ignore_index=True)
        p = fn(df[tr], both, **kw)[0]
        pn[te] = p[: te.sum()]
        pe[ex] = p[te.sum():]
    base = pd.Series(pn, index=df.uid)
    out = {}
    for p in poses:
        m = (extra.pose == p).to_numpy()
        e = extra[m]
        b = base.reindex(e.uid).to_numpy()
        v = pe[m]
        ok = np.isfinite(b) & np.isfinite(v)
        out[p] = {"n": int(ok.sum()), "r_same_person_vs_neutral_front": float(np.corrcoef(b[ok], v[ok])[0, 1]),
                  "mean_abs_shift": float(np.mean(np.abs(v[ok] - b[ok]))), "mean_shift": float(np.mean(v[ok] - b[ok])),
                  "rms_shift": float(np.sqrt(np.mean((v[ok] - b[ok]) ** 2))),
                  "r_vs_panel_z": float(np.corrcoef(e.z.to_numpy()[ok], v[ok])[0, 1]),
                  "r_neutral_front_vs_panel_z_same_people": float(np.corrcoef(e.z.to_numpy()[ok], b[ok])[0, 1])}
    return out


# ---------------------------------------------------------------------------------------------- D-015 eligible
# Families eligible for scoring after D-015 / review_science: typicality (both sexes), sex-typicality (female
# faces only, with a squared term for saturation), skin evenness (gated; needs the image), holistic appearance.
# Adiposity proxies, symmetry, canthal tilt and feature-proportion proxies are descriptive only.
SKIN_COLS = ["skin:L_mid_sd", "skin:a_coarse_sd", "skin:b_coarse_sd", "skin:L_fine_sd"]
ELIG = {"female": ["typ", "dimorph", "dimorph^2"], "male": ["typ"]}


def elig_frames(tr, te, skin=False):
    base = ["typ", "dimorph"] + (SKIN_COLS if skin else [])
    st = C.zfit(tr, base)
    Ztr, Zte = C.impute_zero(C.zapply(tr, base, st)), C.impute_zero(C.zapply(te, base, st))
    for Z in (Ztr, Zte):
        Z["dimorph^2"] = Z["dimorph"] ** 2 - 1
    return Ztr, Zte


def cand_elig(train, test, skin=False, shape_mode="2d"):
    tr, te = _comp_frame(train, test, shape_mode)
    Ztr, Zte = elig_frames(tr, te, skin)
    pred = np.full(len(te), np.nan)
    for s in ("female", "male"):
        a, b = (tr.sex == s).to_numpy(), (te.sex == s).to_numpy()
        if b.sum() == 0:
            continue
        cols = ELIG[s] + (SKIN_COLS if skin else [])
        X, y = Ztr.loc[a, cols].to_numpy(), tr.z.to_numpy()[a]
        al = C.ridge_cv_alpha(X, y, tr.uid.to_numpy()[a], (0.3, 1, 3, 10, 30, 100, 300, 1000))
        pred[b] = Ridge(alpha=al).fit(X, y).predict(Zte.loc[b, cols].to_numpy())
    return pred, {}


def cand_hybrid_elig(train, test, emb="dinov2s_loose"):
    p_e_te, _ = cand_embed(train, test, emb=emb, pooled=True)
    p_i_te, _ = cand_elig(train, test, skin=True)
    f = C.grouped_folds(train.uid.to_numpy(), 3, 11, (train.dataset + train.sex).to_numpy())
    oe, oi = np.zeros(len(train)), np.zeros(len(train))
    for k in range(3):
        a, b = f != k, f == k
        oe[b] = cand_embed(train[a], train[b], emb=emb, pooled=True)[0]
        oi[b] = cand_elig(train[a], train[b], skin=True)[0]
    w = np.linalg.lstsq(np.c_[oe, oi, np.ones(len(oe))], train.z.to_numpy(), rcond=None)[0]
    return w[0] * p_e_te + w[1] * p_i_te + w[2], {"w": w.tolist()}


CANDIDATES.update({
    "c_elig_geometry": (cand_elig, {}),
    "c_elig_geometry_3d": (cand_elig, {"shape_mode": "3d"}),
    "c_elig_with_skin": (cand_elig, {"skin": True}),
    "e_hybrid_elig_dinov2": (cand_hybrid_elig, {"emb": "dinov2s_loose"}),
    "e_hybrid_elig_siglip": (cand_hybrid_elig, {"emb": "siglipb16_loose"}),
    "d_siglipn_loose_pooled": (cand_embed, {"emb": "siglipb16n_loose", "pooled": True}),   # exposure-normalised crop
})


if __name__ == "__main__":
    only = sys.argv[1].split(",") if len(sys.argv) > 1 else None
    main(only)
