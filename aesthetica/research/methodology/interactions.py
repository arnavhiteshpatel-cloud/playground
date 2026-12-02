"""Interaction terms: are they supported by held-out performance?  Each candidate interaction (product of two
standardised component families) is added to the interpretable within-sex ridge model; paired repeated
grouped-CV comparison of squared errors vs the main-effects model (bootstrap CI of the MSE difference).
An interaction is retained only if the Bonferroni-adjusted bootstrap CI (16 tests) of the MSE improvement excludes 0.
Writes research/methodology/results/interactions.json.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

import cv as C
import evaluate as E
import features as F
from common import save_json

PAIRS = [("typ", "dimorph"), ("typ", "adi:lfw"), ("dimorph", "adi:lfw"), ("typ", "skin:L_mid_sd"),
         ("dimorph", "skin:L_mid_sd"), ("adi:lfw", "skin:L_mid_sd"), ("typ", "m:facial_asymmetry_index"),
         ("m:lip_fullness_ratio", "m:lower_face_proportion")]   # last: lower lip x chin (Modarai 2013) proxy


def cand_with_pair(tr, te, pair=None):
    Xtr, Xte = E._interp_X(tr, te, None)
    if pair is not None:
        a, b = pair
        Xtr["ix"] = Xtr[a] * Xtr[b]
        Xte["ix"] = Xte[a] * Xte[b]
    return E.fit_within_sex(Xtr.to_numpy(), tr.z.to_numpy(), Xte.to_numpy(), tr.sex.to_numpy(), te.sex.to_numpy(),
                            tr.uid.to_numpy())


def main(repeats=3, k=10):
    df = F.build("nf")
    groups, strata = df.uid.to_numpy(), (df.dataset + df.sex).to_numpy()
    preds = {None: np.zeros((repeats, len(df)))}
    for p in PAIRS:
        preds[p] = np.zeros((repeats, len(df)))
    for r in range(repeats):
        f = C.grouped_folds(groups, k, 500 + r, strata)
        for i in range(k):
            tr, te = f != i, f == i
            ctr, cte = E._comp_frame(df[tr], df[te])
            for p in preds:
                preds[p][r, te] = cand_with_pair(ctr, cte, p)[0]
        print("repeat", r, flush=True)
    y = df.z.to_numpy()
    base = ((preds[None] - y) ** 2).mean(0)
    rng = np.random.default_rng(0)
    rows = []
    for p in PAIRS:
        e = ((preds[p] - y) ** 2).mean(0)
        for s in ("female", "male", "all"):
            m = np.ones(len(df), bool) if s == "all" else (df.sex == s).to_numpy()
            d = base[m] - e[m]           # positive = interaction helps
            bs = [np.mean(d[rng.integers(0, m.sum(), m.sum())]) for _ in range(2000)]
            ntest = 2 * len(PAIRS)
            rows.append({"pair": f"{p[0]} x {p[1]}", "sex": s, "mse_improvement": float(d.mean()),
                         "ci95": [float(np.percentile(bs, 2.5)), float(np.percentile(bs, 97.5))],
                         "ci_bonferroni": [float(np.percentile(bs, 100 * 0.025 / ntest)),
                                           float(np.percentile(bs, 100 - 100 * 0.025 / ntest))],
                         "relative_mse_improvement": float(d.mean() / base[m].mean())})
    t = pd.DataFrame(rows)
    print(t.round(4).to_string(index=False))
    retained = [r for r in rows if r["ci_bonferroni"][0] > 0 and r["sex"] != "all"]
    save_json("interactions.json", {"method": "paired repeated grouped 10-fold CV, interpretable within-sex ridge + one "
                                              "product term; retained only if the Bonferroni-adjusted (16 tests: 8 pairs x 2 sexes) bootstrap CI of the MSE improvement excludes 0",
                                    "tested": rows, "retained": [{"title": r["pair"], "sexes": [r["sex"]],
                                                                  "explanation": "held-out improvement", "basis": []} for r in retained]})


if __name__ == "__main__":
    main()
