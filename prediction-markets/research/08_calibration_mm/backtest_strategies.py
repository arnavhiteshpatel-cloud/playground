"""Q2: simple systematic taker strategies derived from the calibration results.

Execution model: a strategy 'entry' replicates an observed TAKER print (the print price was
the best ask at that moment, so it was executable for at least that print's size) plus
the Kalshi taker fee 0.07*mult*p(1-p) per contract. Sensitivity: +1c worse price (latency /
next level). One entry per market (its first eligible sampled print), events clustered.
Split: TRAIN 2026-01..06 / VALID 2026-07..09 / TEST 2026-10..12 (live tier, touched once).
Segments are screened on TRAIN with a one-sided t-test on event-level mean return per $,
Benjamini-Hochberg q=0.10 across ALL tested segments; survivors are checked on VALID and TEST.
"""
import sys, json
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import numpy as np, pandas as pd
from scipy import stats
OUT = Path(__file__).parent / "out"
x = pd.read_parquet(OUT / "prints_merged.parquet")
x = x[(x.p_taker > 0) & x.v_taker.isin([0.0, 1.0])].copy()
x["split"] = np.select([x.month <= "2026-06", x.month <= "2026-09"], ["train", "valid"], "test")
x["ttc"] = pd.cut(x.hrs_to_close, [-1e9, 1, 24, 1e9], labels=["<1h", "1-24h", ">24h"])

STRATS = {  # name -> mask on taker prints
    "fav_90_98": lambda d: (d.p_taker >= .90) & (d.p_taker <= .98),
    "fav_80_90": lambda d: (d.p_taker >= .80) & (d.p_taker < .90),
    "fav_98_100": lambda d: (d.p_taker > .98),
    "no_on_yes_longshot_le10": lambda d: (~d.taker_yes) & (d.p_taker >= .90),   # buy NO when YES <= .10
    "no_on_yes_longshot_le05": lambda d: (~d.taker_yes) & (d.p_taker >= .95),
    "yes_fav_90_98": lambda d: d.taker_yes & (d.p_taker >= .90) & (d.p_taker <= .98),
    "longshot_buy_le10": lambda d: d.p_taker <= .10,      # expected loser (sanity)
}
cats = ["ALL_nonMVE"] + [c for c in x[~x.mve].category.value_counts().index[:10]]


def entries(d, mask, worse=0.0):
    # one entry per EVENT (first eligible sampled print) -> approximately independent outcomes
    e = d[mask(d)].sort_values("t").groupby("event_ticker").head(1).copy()
    p = (e.p_taker + worse).clip(upper=0.999)
    fee = 0.07 * p * (1 - p)
    e["ret"] = (e.v_taker - p - fee) / (p + fee)       # return per $ staked
    e["pnl_ct"] = e.v_taker - p - fee
    e["q0"] = (p + fee).clip(upper=1.0)            # break-even win probability
    return e


def pb_test(e):
    """One-sided calibration test: wins vs break-even probs (Poisson-binomial, normal approx)."""
    if len(e) < 30:
        return np.nan
    var = (e.q0 * (1 - e.q0)).sum()
    if var <= 0:
        return np.nan
    z = (e.v_taker.sum() - e.q0.sum()) / np.sqrt(var)
    return float(1 - stats.norm.cdf(z))


def ev_level(e):
    return e.groupby("event_ticker").ret.mean()


rows = []
for sname, mask in STRATS.items():
    for cat in cats:
        for ttc in ["ALL", "<1h", "1-24h", ">24h"]:
            d = x[~x.mve] if cat == "ALL_nonMVE" else x[(x.category == cat) & ~x.mve]
            if ttc != "ALL":
                d = d[d.ttc == ttc]
            r = {"strategy": sname, "category": cat, "ttc": ttc}
            for sp in ["train", "valid", "test"]:
                e = entries(d[d.split == sp], mask)
                r[f"{sp}_n"] = len(e)
                r[f"{sp}_mean_ret"] = float(e.ret.mean()) if len(e) else np.nan
                r[f"{sp}_win_minus_breakeven"] = float((e.v_taker - e.q0).mean()) if len(e) else np.nan
                r[f"{sp}_p_one"] = pb_test(e)
                r[f"{sp}_win"] = float((e.ret > 0).mean()) if len(e) else np.nan
            rows.append(r)
res = pd.DataFrame(rows)
tested = res[res.train_p_one.notna()].copy()
m = len(tested)
tested = tested.sort_values("train_p_one")
tested["rank"] = np.arange(1, m + 1)
tested["bh_crit"] = tested["rank"] / m * 0.10
ok = tested.train_p_one <= tested.bh_crit
kmax = tested.loc[ok, "rank"].max() if ok.any() else 0
tested["bh_pass_train"] = tested["rank"] <= kmax
res = res.merge(tested[["strategy", "category", "ttc", "bh_pass_train"]], how="left")
res.to_csv(OUT / "strategy_segments.csv", index=False)
print("segments tested:", m, " BH survivors on train:", int(tested.bh_pass_train.sum()))
surv = res[res.bh_pass_train == True]
print(surv[["strategy", "category", "ttc", "train_n", "train_mean_ret", "train_p_one", "valid_n", "valid_mean_ret",
            "valid_p_one", "test_n", "test_mean_ret", "test_p_one"]].round(4).to_string())

# Detailed stats for the headline strategies (non-MVE, all categories) incl. tail risk
def detail(e, label, stake=10.0):
    e = e.sort_values("t")
    pnl = e.ret * stake
    eq = pnl.cumsum()
    dd = float((eq.cummax() - eq).max()) if len(eq) else np.nan
    mo = pnl.groupby(e.month).sum()
    ev = e.groupby("event_ticker").ret.mean()
    bs = [np.random.default_rng(i).choice(ev.values, len(ev)).mean() for i in range(1000)] if len(ev) else [np.nan]
    wins, losses = pnl[pnl > 0], pnl[pnl <= 0]
    return {"label": label, "n_entries": int(len(e)), "events": int(len(ev)), "mean_ret_per_$": float(e.ret.mean()),
            "event_mean_ret": float(ev.mean()) if len(ev) else np.nan,
            "event_ci95": [float(np.quantile(bs, .025)), float(np.quantile(bs, .975))],
            "win_rate": float((e.ret > 0).mean()), "avg_win_$": float(wins.mean()) if len(wins) else np.nan,
            "avg_loss_$": float(losses.mean()) if len(losses) else np.nan,
            "profit_factor": float(wins.sum() / -losses.sum()) if losses.sum() < 0 else None,
            "max_drawdown_$(stake $10/entry)": dd, "worst_month_$": float(mo.min()) if len(mo) else np.nan,
            "pct_months_profitable": float((mo > 0).mean()) if len(mo) else np.nan,
            "total_$": float(pnl.sum()), "months": {k: round(float(v), 2) for k, v in mo.items()}}

det = {}
nm = x[~x.mve]
for sname in ["fav_90_98", "no_on_yes_longshot_le10", "no_on_yes_longshot_le05", "yes_fav_90_98", "fav_80_90", "longshot_buy_le10", "fav_98_100"]:
    for sp in ["train", "valid", "test", "all"]:
        d = nm if sp == "all" else nm[nm.split == sp]
        det[f"{sname}|{sp}"] = detail(entries(d, STRATS[sname]), f"{sname}|{sp}")
        if sp == "all":
            det[f"{sname}|all|+1c_worse"] = detail(entries(d, STRATS[sname], worse=0.01), f"{sname}|all|+1c")
json.dump(det, open(OUT / "strategy_details.json", "w"), indent=1, default=float)
for k, v in det.items():
    print(k, {kk: (round(vv, 4) if isinstance(vv, float) else vv) for kk, vv in v.items() if kk not in ("months", "label")})
