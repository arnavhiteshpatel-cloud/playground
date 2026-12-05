"""Combo calibration across a time-diverse sample (historical tier first pages + live-tier
pages for 12 days Oct-Dec 2026). Return to YES buyer per $ at last trade price; CIs clustered
by sample day. Writes results/combo_calib_by_series.csv"""
import numpy as np, pandas as pd
from common import RAW, RES
a = pd.read_parquet(RAW / "combos.parquet"); a["sample_day"] = a.created.str[:10]
b = pd.read_parquet(RAW / "combos_live.parquet")
c = pd.concat([a, b], ignore_index=True).drop_duplicates("ticker")
c = c[c.result.isin(["yes", "no"]) & c.last_price.between(0.0005, 0.9995)].copy()
c["y"] = (c.result == "yes").astype(int)
c["kind"] = np.where(c.leg_series.str.contains("BTC|ETH|SOL|XRP|DOGE|INX|NASDAQ|HIGH|CPI|FED|15M"), "has_nonsport_leg", "sports_only")
c["pb"] = pd.cut(c.last_price, [0, .02, .05, .1, .2, .35, .5, .7, 1])
rng = np.random.default_rng(0)
rows = []
def stat(g, **k):
    agg = g.groupby("sample_day").agg(y=("y", "sum"), p=("last_price", "sum"), yv=("yv", "sum"), pv=("pv", "sum"))
    bs = []; bsv = []
    for _ in range(2000):
        d = agg.loc[rng.choice(agg.index, len(agg))]; bs.append(d.y.sum() / d.p.sum() - 1); bsv.append(d.yv.sum() / d.pv.sum() - 1)
    rows.append(dict(**k, n=len(g), days=len(agg), mean_price=g.last_price.mean(), win=g.y.mean(),
                     yes_ret=g.y.sum() / g.last_price.sum() - 1, ci_lo=np.percentile(bs, 2.5), ci_hi=np.percentile(bs, 97.5),
                     yes_ret_volw=g.yv.sum() / g.pv.sum() - 1, volw_ci_lo=np.percentile(bsv, 2.5), volw_ci_hi=np.percentile(bsv, 97.5),
                     contracts=g.volume.sum()))
c["yv"] = c.y * c.volume; c["pv"] = c.last_price * c.volume
for s, g in c.groupby("series"):
    stat(g, series=s, kind="all", bucket="all")
    for k, h in g.groupby("kind"): stat(h, series=s, kind=k, bucket="all")
    for k, h in g.groupby("pb", observed=True): stat(h, series=s, kind="all", bucket=str(k))
    for k, h in g.groupby(pd.cut(g.n_legs, [1, 2, 3, 5, 10, 200]), observed=True): stat(h, series=s, kind="legs", bucket=str(k))
r = pd.DataFrame(rows); r.to_csv(RES / "combo_calib_by_series.csv", index=False)
pd.set_option("display.width", 250)
print(r.round(3).to_string())
