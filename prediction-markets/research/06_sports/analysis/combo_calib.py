"""Combo (multivariate) market calibration: last trade price vs realized outcome.
Market-level (last_price ~ fill price for single-RFQ-fill combos). Writes results/combo_calib.csv"""
import numpy as np, pandas as pd
from common import RAW, RES, boot_ci
c = pd.read_parquet(RAW / "combos.parquet")
c = c[c.result.isin(["yes", "no"]) & c.last_price.between(0.0005, 0.9995)].copy()
c["y"] = (c.result == "yes").astype(int)
c["sport_only"] = ~c.leg_series.str.contains("BTC|ETH|SOL|XRP|DOGE|INX|NASDAQ|HIGH|CPI|FED")
c["legs_b"] = pd.cut(c.n_legs, [1, 2, 3, 4, 6, 10, 200], labels=["2", "3", "4", "5-6", "7-10", "11+"])
c["px_b"] = pd.cut(c.last_price, [0, .02, .05, .1, .2, .35, .5, .7, 1.0])
rows = []
for key in ["legs_b", "px_b"]:
    for k, g in c.groupby(key, observed=True):
        # $-weighted return to a YES buyer at last price (per $1 of premium), and per-contract edge
        ret = g.y.sum() / g.last_price.sum() - 1
        edge = (g.y - g.last_price).values
        lo, hi = boot_ci(edge)
        rows.append(dict(group=key, bucket=str(k), n=len(g), mean_price=g.last_price.mean(), win_rate=g.y.mean(),
                         yes_ret_per_dollar=ret, edge_per_contract=edge.mean(), ci_lo=lo, ci_hi=hi,
                         vol_weighted_price=np.average(g.last_price, weights=g.volume),
                         vol_weighted_win=np.average(g.y, weights=g.volume)))
r = pd.DataFrame(rows)
r.to_csv(RES / "combo_calib.csv", index=False)
pd.set_option("display.width", 200)
print(r.round(4).to_string())
print("ALL n", len(c), "mean price", c.last_price.mean().round(4), "win", c.y.mean().round(4),
      "YES ret/$", (c.y.sum() / c.last_price.sum() - 1).round(3),
      "vol-weighted YES ret/$", (np.sum(c.y * c.volume) / np.sum(c.last_price * c.volume) - 1).round(3))
for s, g in c.groupby("series"):
    print(s, len(g), "YES ret/$", round(g.y.sum() / g.last_price.sum() - 1, 3))
