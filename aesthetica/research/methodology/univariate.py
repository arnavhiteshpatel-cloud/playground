"""Univariate evidence check of each literature-prior component on our data (within sex; features centred
within dataset x sex so that camera-setup differences between the two datasets cannot masquerade as effects).
Typicality / dimorphism use leave-one-out reference shapes (the face itself never enters its reference).
Writes research/methodology/results/univariate.json; prints a table with bootstrap 95 % CIs and Holm-adjusted p.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy import stats

import features as F
from common import save_json
from features import S


def loo_shape_features(df: pd.DataFrame, mode="2d") -> pd.DataFrame:
    xy = [S.config(l, "2d") for l in df["_lm"]]
    mean_all = S.gpa(xy)
    V = np.stack([S.shape_vector(x, mean_all) for x in xy])
    sex = df.sex.to_numpy()
    out = np.zeros((len(df), 2))
    sums = {s: V[sex == s].sum(0) for s in ("female", "male")}
    cnt = {s: (sex == s).sum() for s in ("female", "male")}
    for i in range(len(df)):
        s = sex[i]
        mu_own = (sums[s] - V[i]) / (cnt[s] - 1)
        o = "male" if s == "female" else "female"
        mu_m = (sums["male"] - (V[i] if s == "male" else 0)) / (cnt["male"] - (s == "male"))
        mu_f = (sums["female"] - (V[i] if s == "female" else 0)) / (cnt["female"] - (s == "female"))
        ax = (mu_m - mu_f) / np.linalg.norm(mu_m - mu_f)
        out[i, 0] = 100 * np.linalg.norm(V[i] - mu_own)        # tangent-space distance ~ Procrustes distance
        out[i, 1] = V[i] @ ax
    return pd.DataFrame(out, columns=["typ", "dimorph"], index=df.index)


def main():
    df = F.build("nf")
    df = pd.concat([df, loo_shape_features(df)], axis=1)
    cols = (["typ", "dimorph", "adi:whr", "adi:cjwr", "adi:par", "adi:lfw", "m:fwhr", "m:facial_asymmetry_index"]
            + [c for c in df.columns if c.startswith("skin:")]
            + ["m:eye_to_face_width_ratio", "m:eye_aspect_ratio", "m:lip_fullness_ratio", "m:nose_to_face_width_ratio",
               "m:bigonial_bizygomatic_ratio", "m:eye_separation_ratio", "m:lower_face_proportion", "m:canthal_tilt_deg",
               "m:midface_ratio", "m:chin_philtrum_ratio", "m:facial_index", "age"])
    rng = np.random.default_rng(1)
    rows = []
    for sex in ("female", "male"):
        d = df[df.sex == sex]
        for c in cols:
            if c not in d:
                continue
            x = d[c].astype(float) - d.groupby("dataset")[c].transform("mean")
            ok = np.isfinite(x.to_numpy())
            xx, yy = x.to_numpy()[ok], d.z.to_numpy()[ok]
            if ok.sum() < 20:
                continue
            r, p = stats.pearsonr(xx, yy)
            bs = [np.corrcoef(xx[i], yy[i])[0, 1] for i in (rng.integers(0, len(xx), len(xx)) for _ in range(1000))]
            # quadratic (inverted-U) check: improvement of a squared term
            X1 = np.c_[np.ones(len(xx)), xx]
            X2 = np.c_[X1, (xx - xx.mean()) ** 2]
            b2, res2 = np.linalg.lstsq(X2, yy, rcond=None)[:2]
            res1 = np.linalg.lstsq(X1, yy, rcond=None)[1]
            fq = (res1[0] - res2[0]) / (res2[0] / (len(xx) - 3)) if len(res2) and len(res1) else np.nan
            pq = 1 - stats.f.cdf(fq, 1, len(xx) - 3) if np.isfinite(fq) else np.nan
            rows.append(dict(sex=sex, feature=c, n=int(ok.sum()), r=r, ci_lo=np.percentile(bs, 2.5),
                             ci_hi=np.percentile(bs, 97.5), p=p, quad_coef=b2[2], quad_p=pq,
                             r_london=np.corrcoef(xx[d.dataset.to_numpy()[ok] == "london"], yy[d.dataset.to_numpy()[ok] == "london"])[0, 1],
                             r_3dsk=np.corrcoef(xx[d.dataset.to_numpy()[ok] == "3dsk"], yy[d.dataset.to_numpy()[ok] == "3dsk"])[0, 1]
                             if (d.dataset.to_numpy()[ok] == "3dsk").sum() > 5 else np.nan))
    t = pd.DataFrame(rows)
    # Holm adjustment within sex over all tested features
    for sex in ("female", "male"):
        m = t.sex == sex
        p = t.loc[m, "p"].to_numpy()
        order = np.argsort(p)
        adj = np.empty_like(p)
        run = 0
        for k, i in enumerate(order):
            run = max(run, (len(p) - k) * p[i])
            adj[i] = min(1, run)
        t.loc[m, "p_holm"] = adj
    pd.set_option("display.width", 200)
    print(t.round(3).to_string(index=False))
    save_json("univariate.json", {"note": "Pearson r with the within-(dataset,sex) panel-mean z; features centred within "
                                          "dataset x sex; bootstrap 95% CI; Holm across features within sex. age is an "
                                          "audit covariate (London only has ages > 33).",
                                  "rows": t.to_dict(orient="records")})


if __name__ == "__main__":
    main()
