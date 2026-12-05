"""H2: calibration of Kalshi 15-min crypto quotes at fixed times-to-close, favorite-longshot
check, and PnL of naive taker rules (buy YES at ask / buy NO at 1-bid) by price bucket.
No fitting -> uses the whole panel.  Output: printed tables + derived/h2_*.csv"""
import sys, numpy as np, pandas as pd
from common import DER, kalshi_taker_fee

import os
SER = sys.argv[1:] or ["KXBTC15M", "KXETH15M"]
START, END, TAG = os.environ.get("H2_START", "2000-01-01"), os.environ.get("H2_END", "2100-01-01"), os.environ.get("H2_TAG", "")
P = pd.concat([pd.read_parquet(DER / f"panel_{s}_lat2.parquet") for s in SER])
P = P[(P.close_time >= START) & (P.close_time < END)]
P = P[(P.bid_c > 0) & (P.ask_c < 1) & P.bid_c.notna()]
P["day"] = pd.to_datetime(P.tau, unit="s").dt.floor("D")
bins = [0, .02, .05, .1, .2, .3, .4, .5, .6, .7, .8, .9, .95, .98, 1]
P["bin"] = pd.cut(P.mid, bins)
fee_y = kalshi_taker_fee(P.ask_c.values); fee_n = kalshi_taker_fee(1 - P.bid_c.values)
P["pnl_yes"] = P.y - P.ask_c - fee_y           # buy YES at ask, hold to settlement
P["pnl_no"] = (1 - P.y) - (1 - P.bid_c) - fee_n
P["pnl_yes_nofee"] = P.y - P.ask_c
P["pnl_no_nofee"] = P.bid_c - P.y

def boot_ci(df, col, n=500, rng=np.random.default_rng(0)):
    g = df.groupby("day")[col].agg(["sum", "count"])
    s, c = g["sum"].values, g["count"].values
    idx = rng.integers(0, len(g), (n, len(g)))
    m = s[idx].sum(1) / c[idx].sum(1)
    return np.percentile(m, [2.5, 97.5])

rows = []
for (m_, b), d in P.groupby(["m", "bin"], observed=True):
    if len(d) < 30: continue
    rows.append(dict(minute=m_, s_to_close=900 - 60 * m_, bin=str(b), n=len(d), mid=d.mid.mean(),
                     freq=d.y.mean(), ask=d.ask_c.mean(), bid=d.bid_c.mean(),
                     pnl_yes=d.pnl_yes.mean(), pnl_no=d.pnl_no.mean(),
                     pnl_yes_nofee=d.pnl_yes_nofee.mean(), pnl_no_nofee=d.pnl_no_nofee.mean()))
T = pd.DataFrame(rows); T.to_csv(DER / f"h2_calibration_by_minute_bin{TAG}.csv", index=False)
# pooled across minutes
rows = []
for b, d in P.groupby("bin", observed=True):
    lo, hi = boot_ci(d, "y")
    ly, hy = boot_ci(d, "pnl_yes"); ln, hn = boot_ci(d, "pnl_no")
    rows.append(dict(bin=str(b), n=len(d), mid=round(d.mid.mean(), 4), freq=round(d.y.mean(), 4),
                     freq_ci=f"[{lo:.3f},{hi:.3f}]", spread=round((d.ask_c - d.bid_c).mean(), 4),
                     pnl_yes=round(d.pnl_yes.mean(), 4), pnl_yes_ci=f"[{ly:.4f},{hy:.4f}]",
                     pnl_no=round(d.pnl_no.mean(), 4), pnl_no_ci=f"[{ln:.4f},{hn:.4f}]",
                     pnl_yes_nofee=round(d.pnl_yes_nofee.mean(), 4), pnl_no_nofee=round(d.pnl_no_nofee.mean(), 4)))
B = pd.DataFrame(rows); B.to_csv(DER / f"h2_calibration_pooled{TAG}.csv", index=False)
pd.set_option("display.width", 250)
print("panel rows", len(P), "markets", P.ticker.nunique(), "days", P.day.nunique(), P.day.min(), P.day.max())
print(B.to_string(index=False))
# by minute, overall
S = P.groupby("m").apply(lambda d: pd.Series(dict(n=len(d), spread=(d.ask_c - d.bid_c).mean(),
     brier_mid=((d.mid - d.y) ** 2).mean(), pnl_yes=d.pnl_yes.mean(), pnl_no=d.pnl_no.mean())), include_groups=False)
print(S.round(4).to_string())
# Logistic recalibration slope: y ~ a + b*logit(mid)
import statsmodels.api as sm
lm = np.log(P.mid.clip(.001, .999) / (1 - P.mid.clip(.001, .999)))
for m_ in (1, 5, 10, 13, 14):
    sel = P.m == m_
    r = sm.Logit(P.y[sel], sm.add_constant(lm[sel])).fit(disp=0)
    print("minute", m_, "recalib a=%.3f b=%.3f (se %.3f)" % (r.params.iloc[0], r.params.iloc[1], r.bse.iloc[1]))
