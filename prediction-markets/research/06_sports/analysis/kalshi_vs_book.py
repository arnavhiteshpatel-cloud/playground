"""Q2: Kalshi T-5min price vs ESPN-displayed sportsbook no-vig close (ESPN BET/DraftKings).
Brier comparison + 'buy Kalshi side when book no-vig prob exceeds Kalshi cost+fee by thr'
(threshold chosen on train, reported on test). Caveat: book 'close' ~ game start, i.e. up to
5 min AFTER the Kalshi decision time (slight look-ahead in favour of the strategy).
Writes results/kalshi_vs_book.csv"""
import numpy as np, pandas as pd
from common import RAW, RES, taker_fee, boot_ci


def ip(a):
    try: a = float(str(a).replace("+", ""))
    except (TypeError, ValueError): return np.nan
    return 100 / (a + 100) if a > 0 else -a / (-a + 100) if a < 0 else np.nan


od = pd.read_parquet(RAW / "espn_odds.parquet")
P = pd.read_parquet(RES / "pairs.parquet")
P = P[P.off == -5][["event_ticker", "ticker", "series", "ex_ask_a", "ex_bid_a", "pa", "y_a", "start_ts_a", "split"]]
d = od.drop(columns=["series"]).merge(P, on="event_ticker")
ph, pa_ = d.home_ml_close.map(ip), d.away_ml_close.map(ip)
d["book_home"] = ph / (ph + pa_)
d["book_a"] = np.where(d.ticker == d.home_ticker, d.book_home, 1 - d.book_home)
d = d.dropna(subset=["book_a"])
d = d[(d.pa > 0.02) & (d.pa < 0.98)]
rows = []
for s, g in d.groupby("series"):
    rows.append(dict(series=s, n=len(g), brier_kalshi=np.mean((g.pa - g.y_a) ** 2), brier_book=np.mean((g.book_a - g.y_a) ** 2),
                     mean_abs_diff=np.mean(np.abs(g.pa - g.book_a)), corr=np.corrcoef(g.pa, g.book_a)[0, 1]))
print(pd.DataFrame(rows).round(4).to_string())
# strategy
out = []
for thr in (0.0, 0.01, 0.02, 0.03, 0.05):
    ca, cb = d.ex_ask_a, 1 - d.ex_bid_a
    fa = np.array([taker_fee(s, c, t) for s, c, t in zip(d.series, ca, d.start_ts_a)])
    fb = np.array([taker_fee(s, c, t) for s, c, t in zip(d.series, cb, d.start_ts_a)])
    ea = d.book_a - ca - fa; eb = (1 - d.book_a) - cb - fb
    side = np.where((ea > thr) & (ea >= eb), 1, np.where(eb > thr, 0, -1))
    pnl = np.where(side == 1, d.y_a - ca - fa, np.where(side == 0, (1 - d.y_a) - cb - fb, np.nan))
    for sp in ("train", "val", "test", "all"):
        m = (~np.isnan(pnl)) & ((d.split == sp).values if sp != "all" else True)
        if m.sum() < 3: continue
        lo, hi = boot_ci(pnl[m])
        out.append(dict(thr=thr, split=sp, n=int(m.sum()), mean_pnl=pnl[m].mean(), ci_lo=lo, ci_hi=hi))
o = pd.DataFrame(out); o.to_csv(RES / "kalshi_vs_book.csv", index=False)
print(o.round(4).to_string())
