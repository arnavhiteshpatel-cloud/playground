"""Task 2 - rater modelling: variance decomposition, reliability, predictability ceiling and the spread of
individual raters' impressions (subjectivity), per rating panel (dataset x face sex).

Writes aggregate statistics only: research/methodology/results/rater_model.json (+ plot in data/derived).
Run: .venv/bin/python research/methodology/rater_model.py
"""
from __future__ import annotations

import numpy as np
from scipy import stats

from common import face_table, london_info, london_ratings, save_json, tdsk_ratings

RNG = np.random.default_rng(20261202)


def panels():
    M, ids, meta = london_ratings(strict=True)
    info = london_info().set_index("face_id")
    for sex in ("female", "male"):
        cols = [k for k, f in enumerate(ids) if info.loc[f, "face_gender"] == sex]
        yield f"london_{sex}", M[:, cols], [ids[k] for k in cols], meta["rater_sex"].to_numpy()
    for sex in ("female", "male"):
        M2, ids2, meta2 = tdsk_ratings(sex)
        yield f"3dsk_{sex}", M2, ids2, meta2["sex"].to_numpy()


def two_way(Y):
    """Two-way random-effects ANOVA without replication on a complete raters x faces matrix."""
    k, n = Y.shape          # k raters, n faces
    g = Y.mean()
    fm = Y.mean(0)
    rm = Y.mean(1)
    ss_f = k * ((fm - g) ** 2).sum()
    ss_r = n * ((rm - g) ** 2).sum()
    ss_e = ((Y - fm[None, :] - rm[:, None] + g) ** 2).sum()
    ms_f = ss_f / (n - 1)
    ms_r = ss_r / (k - 1)
    ms_e = ss_e / ((n - 1) * (k - 1))
    v_f = max(0.0, (ms_f - ms_e) / k)
    v_r = max(0.0, (ms_r - ms_e) / n)
    v_e = ms_e
    tot = v_f + v_r + v_e
    icc31 = (ms_f - ms_e) / (ms_f + (k - 1) * ms_e)
    icc21 = (ms_f - ms_e) / (ms_f + (k - 1) * ms_e + k * (ms_r - ms_e) / n)
    icc2k = (ms_f - ms_e) / (ms_f + (ms_r - ms_e) / n)
    return dict(n_raters=k, n_faces=n, var_face=v_f, var_rater=v_r, var_resid=v_e,
                share_face=v_f / tot, share_rater=v_r / tot, share_resid=v_e / tot,
                icc31=icc31, icc21=icc21, icc2k=icc2k, c_shared=v_f / (v_f + v_e),
                sd_face_means=float(fm.std(ddof=1)))


def boot_ci(fn, Y, B=300):
    """Two-way (raters and faces) bootstrap percentile CI."""
    k, n = Y.shape
    vals = []
    for _ in range(B):
        ri = RNG.integers(0, k, k)
        fi = RNG.integers(0, n, n)
        vals.append(fn(Y[np.ix_(ri, fi)]))
    vals = np.array(vals)
    return np.nanpercentile(vals, [2.5, 97.5], axis=0)


def loo_rater(Y):
    """For each rater: r(own ratings, mean of the other raters) across faces, and absolute errors of predicting
    single ratings from the panel mean (without / with knowledge of the rater's leniency)."""
    k, n = Y.shape
    tot = Y.sum(0)
    rs, mae_nolen, mae_len, rmse_nolen = [], [], [], []
    for j in range(k):
        y = Y[j]
        others = (tot - y) / (k - 1)
        if np.std(y) == 0:
            rs.append(np.nan)
        else:
            rs.append(np.corrcoef(y, others)[0, 1])
        mae_nolen.append(np.mean(np.abs(y - others)))
        rmse_nolen.append(np.sqrt(np.mean((y - others) ** 2)))
        mae_len.append(np.mean(np.abs(y - (others + (y.mean() - others.mean())))))
    rs = np.array(rs)
    return dict(r_mean=float(np.nanmean(rs)), r_median=float(np.nanmedian(rs)),
                r_q25=float(np.nanpercentile(rs, 25)), r_q75=float(np.nanpercentile(rs, 75)),
                r2_mean=float(np.nanmean(rs ** 2)), n_constant_raters=int(np.isnan(rs).sum()),
                mae_single_rating_from_panel_mean=float(np.mean(mae_nolen)),
                rmse_single_rating_from_panel_mean=float(np.mean(rmse_nolen)),
                mae_single_rating_with_known_leniency=float(np.mean(mae_len))), rs


def split_half(Y, B=200):
    k = Y.shape[0]
    out = []
    for _ in range(B):
        p = RNG.permutation(k)
        a, b = Y[p[: k // 2]].mean(0), Y[p[k // 2:]].mean(0)
        r = np.corrcoef(a, b)[0, 1]
        out.append(2 * r / (1 + r))
    return float(np.mean(out))


def rater_positions(Y):
    """Each rater's own ranking of the faces -> mid-rank percentile -> score10-equivalent (5 + Phi^-1(p)).
    Returns (raters x faces) array (NaN for raters with constant ratings)."""
    k, n = Y.shape
    S = np.full(Y.shape, np.nan)
    for j in range(k):
        if np.std(Y[j]) == 0:
            continue
        rk = stats.rankdata(Y[j], method="average")
        p = (rk - 0.5) / n
        S[j] = 5 + stats.norm.ppf(p)
    return S


def main():
    ft = face_table(strict=True)
    res = {"description": "Rater modelling per rating panel (dataset x face sex). London strict (ids 031/135 excluded). "
                          "Aggregate statistics only.", "panels": {}}
    spread_rows = []
    for name, Y, ids, rsex in panels():
        ok = np.isfinite(Y).all(1)
        Y = Y[ok]
        rsex = rsex[ok]
        d = two_way(Y)
        ci = boot_ci(lambda Z: np.array([two_way(Z)[q] for q in ("share_face", "share_rater", "share_resid", "icc31")]), Y, B=200)
        d["ci95"] = {q: [float(ci[0][i]), float(ci[1][i])] for i, q in enumerate(("share_face", "share_rater", "share_resid", "icc31"))}
        loo, rs = loo_rater(Y)
        d["leave_one_rater_out"] = loo
        c = d["c_shared"]
        N = Y.shape[0] - 1
        d["theory_r_new_rater_vs_panel"] = float(c / np.sqrt(c + (1 - c) / N))
        d["theory_r_new_rater_vs_true_consensus"] = float(np.sqrt(c))
        d["split_half_reliability_panel_mean"] = split_half(Y)
        d["max_r_model_vs_panel_mean"] = float(np.sqrt(d["split_half_reliability_panel_mean"]))
        # rater-sex agreement of panel means
        if set(np.unique(rsex.astype(str))) >= {"male", "female"}:
            a = Y[rsex == "male"].mean(0)
            b = Y[rsex == "female"].mean(0)
            d["r_male_vs_female_rater_panels"] = float(np.corrcoef(a, b)[0, 1])
            d["n_male_raters"], d["n_female_raters"] = int((rsex == "male").sum()), int((rsex == "female").sum())
        # individual-rater positions vs consensus position
        S = rater_positions(Y)
        fm = Y.mean(0)
        z = (fm - fm.mean()) / fm.std(ddof=1)
        valid = np.isfinite(S).all(1)
        S = S[valid]
        slope, icpt = np.polyfit(np.repeat(z[None, :], S.shape[0], 0).ravel(), S.ravel(), 1)
        resid = S - (icpt + slope * z[None, :])
        d["rater_position_model"] = {"slope_on_consensus_z": float(slope), "intercept": float(icpt),
                                     "resid_sd": float(resid.std()),
                                     "note": "score10-equivalent of each rater's own ranking of the faces regressed on the consensus z"}
        q = np.nanpercentile(S, [10, 25, 50, 75, 90], axis=0)
        for i in range(len(ids)):
            spread_rows.append(dict(panel=name, z=z[i], q10=q[0, i], q25=q[1, i], q50=q[2, i], q75=q[3, i], q90=q[4, i]))
        # face-level rating SD (1-7 scale) vs mean: heteroscedasticity of the bounded scale
        sd_f = Y.std(0, ddof=1)
        d["face_rating_sd_1to7"] = {"median": float(np.median(sd_f)), "min": float(sd_f.min()), "max": float(sd_f.max()),
                                    "corr_with_mean": float(np.corrcoef(fm, sd_f)[0, 1])}
        d["face_mean_1to7"] = {"mean": float(fm.mean()), "sd": float(fm.std(ddof=1)), "min": float(fm.min()),
                               "max": float(fm.max()), "skew": float(stats.skew(fm)),
                               "shapiro_p": float(stats.shapiro(fm).pvalue)}
        res["panels"][name] = d
        print(name, {k: (round(v, 3) if isinstance(v, float) else v) for k, v in d.items() if not isinstance(v, dict)})
        print("   LOO:", {k: round(v, 3) for k, v in loo.items()})
    import pandas as pd
    sp = pd.DataFrame(spread_rows)
    # pooled linear fits of the individual-rater quantiles on consensus z (used by the assessment as the
    # 'individual impressions' band; deliberately separate from measurement/model uncertainty)
    fits = {}
    for qn in ("q10", "q25", "q50", "q75", "q90"):
        b, a = np.polyfit(sp["z"], sp[qn], 1)
        fits[qn] = {"intercept": float(a), "slope": float(b)}
    res["individual_rater_band_pooled"] = fits
    by_sex = {}
    for sex in ("female", "male"):
        s = sp[sp.panel.str.endswith("_" + sex)]
        by_sex[sex] = {qn: dict(zip(("slope", "intercept"), map(float, np.polyfit(s["z"], s[qn], 1)))) for qn in ("q10", "q50", "q90")}
    res["individual_rater_band_by_sex"] = by_sex
    # reference distribution of consensus z per sex (pooled datasets) - normality check
    for sex in ("female", "male"):
        zz = ft[ft.sex == sex]["z"].to_numpy()
        res.setdefault("reference_z", {})[sex] = {"n": int(len(zz)), "skew": float(stats.skew(zz)),
                                                  "kurtosis_excess": float(stats.kurtosis(zz)),
                                                  "shapiro_p": float(stats.shapiro(zz).pvalue)}
    save_json("rater_model.json", res)
    sp.to_csv(str(__import__("common").DERIVED / "rater_spread_per_face.csv"), index=False)
    print("pooled individual band:", fits)
    print(res["reference_z"])


if __name__ == "__main__":
    main()
