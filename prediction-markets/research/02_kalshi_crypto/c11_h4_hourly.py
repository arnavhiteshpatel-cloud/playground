"""H4: hourly above/below strike ladders (KXBTCD). (1) static-arbitrage / monotonicity
violations across strikes from simultaneous 1-min quote snapshots; (2) calibration and
favorite-longshot bias by price bucket; (3) Brownian fair value (Binance 1s, basis-corrected
with the latest BRTI 15-min strike) vs executable quotes, evaluated chronologically.
Usage: python c11_h4_hourly.py SERIES START END"""
import sys, glob, numpy as np, pandas as pd
from scipy.stats import norm
from common import RAW, DER, ts, load_1s, kalshi_taker_fee

series, start, end = sys.argv[1], sys.argv[2], sys.argv[3]
sym = {"KXBTCD": ("BTCUSDT", "KXBTC15M"), "KXETHD": ("ETHUSDT", "KXETH15M")}[series]
mk = pd.read_parquet(RAW / f"hourly/markets_{series}_{start}_{end}.parquet")
cd = pd.read_parquet(RAW / f"hourly/candles_{series}_{start}_{end}.parquet")
mk = mk[mk.strike_type.isin(["greater", "greater_or_equal"])].copy()
mk["c"] = ts(mk.close_time); mk["y"] = (mk.result == "yes").astype(int)
cd = cd.merge(mk[["ticker", "event_ticker", "c", "floor_strike", "y", "volume"]], on="ticker")
cd["s"] = cd.c - cd.end_ts
cd = cd[(cd.s >= 60) & (cd.s <= 30 * 60) & (cd.s % 300 == 0)]           # decision snapshots every 5 min
cd = cd[(cd.bid_c > 0) & (cd.ask_c < 1)]
print("snapshots", len(cd), "markets", cd.ticker.nunique(), "events", cd.event_ticker.nunique())

# (1) monotonicity / static arbitrage at the same snapshot
arb = []
for (ev, t), d in cd.groupby(["event_ticker", "end_ts"]):
    d = d.sort_values("floor_strike")
    a, b, k = d.ask_c.values, d.bid_c.values, d.floor_strike.values
    for i in range(len(d)):
        j = np.where(b[i + 1:] > a[i])[0]                                  # higher strike bid > lower strike ask
        for jj in j:
            jj += i + 1
            cost = a[i] + (1 - b[jj]); fee = kalshi_taker_fee(a[i]) + kalshi_taker_fee(1 - b[jj])
            arb.append(dict(event=ev, t=t, k_lo=k[i], k_hi=k[jj], ask_lo=a[i], bid_hi=b[jj], gross=1 - cost, net=1 - cost - fee))
A = pd.DataFrame(arb)
print("monotonicity violations (bid of higher strike > ask of lower strike):", len(A),
      "| net-of-fee positive:", int((A.net > 0).sum()) if len(A) else 0)
if len(A): print(A.sort_values("net", ascending=False).head(10).to_string(index=False))

# (2) calibration / FLB by ask bucket
fy = kalshi_taker_fee(cd.ask_c.values); fn = kalshi_taker_fee(1 - cd.bid_c.values)
cd["pnl_yes"] = cd.y - cd.ask_c - fy; cd["pnl_no"] = cd.bid_c - cd.y - fn
cd["mid"] = (cd.bid_c + cd.ask_c) / 2; cd["day"] = pd.to_datetime(cd.end_ts, unit="s").dt.floor("D")
bins = [0, .02, .05, .1, .2, .35, .5, .65, .8, .9, .95, .98, 1]
cd["bin"] = pd.cut(cd.mid, bins)
def bci(d, col, rng=np.random.default_rng(0)):
    g = d.groupby("day")[col].agg(["sum", "count"]); idx = rng.integers(0, len(g), (500, len(g)))
    m = g["sum"].values[idx].sum(1) / g["count"].values[idx].sum(1); return np.percentile(m, [2.5, 97.5]).round(4).tolist()
rows = []
for b, d in cd.groupby("bin", observed=True):
    rows.append(dict(bin=str(b), n=len(d), events=d.event_ticker.nunique(), mid=round(d.mid.mean(), 4), freq=round(d.y.mean(), 4),
                     spread=round((d.ask_c - d.bid_c).mean(), 4), pnl_yes=round(d.pnl_yes.mean(), 4), ci_yes=bci(d, "pnl_yes"),
                     pnl_no=round(d.pnl_no.mean(), 4), ci_no=bci(d, "pnl_no"), med_vol=d.volume.median()))
B = pd.DataFrame(rows); pd.set_option("display.width", 250)
print(B.to_string(index=False)); B.to_csv(DER / f"h4_{series}_calibration.csv", index=False)

# (3) Brownian fair value vs quotes
t0, C, V = load_1s(sym[0]); lp = np.log(C); r = np.diff(lp, prepend=lp[0]); cq = np.concatenate([[0], np.cumsum(r * r)])
cs1 = np.concatenate([[0], np.cumsum(C)])
m15 = pd.read_parquet(RAW / f"markets_{sym[1]}.parquet"); m15["o"] = ts(m15.open_time)
m15 = m15[(m15.o - 60 > t0) & (m15.o < t0 + len(C))].sort_values("o")
m15["basis"] = m15.floor_strike / ((cs1[m15.o.values - t0] - cs1[m15.o.values - 60 - t0]) / 60)
cd = cd[cd.end_ts - 3 - t0 < len(C) - 1].copy()
tau = cd.end_ts.values
j = np.searchsorted(m15.o.values, tau, side="right") - 1                 # latest 15m open <= tau
cd["basis"] = m15.basis.values[j]
il = tau - 3 - t0                                                        # 2s latency
S = C[il] * cd.basis.values
# settlement = 60s average ending at close; s >= 60 here -> var = sigma^2 (s - 40)
sig2 = 0.5 * (cq[il + 1] - cq[il + 1 - 3600]) / 3600 + 0.5 * (cq[il + 1] - cq[il + 1 - 900]) / 900
cd["p_bm"] = norm.cdf(np.log(S / cd.floor_strike.values) / np.sqrt(sig2 * (cd.s.values - 40)))
print("Brier mid %.4f  bm %.4f" % (((cd.mid - cd.y) ** 2).mean(), ((cd.p_bm - cd.y) ** 2).mean()))
days = np.sort(cd.day.unique()); half = days[len(days) // 2]
for nm, d in (("first half", cd[cd.day < half]), ("second half", cd[cd.day >= half])):
    for thr in (0.02, 0.05, 0.1):
        fy = kalshi_taker_fee(d.ask_c.values); fn = kalshi_taker_fee(1 - d.bid_c.values)
        ey = d.p_bm - d.ask_c - fy; en = d.bid_c - d.p_bm - fn
        pnl = np.r_[(d.y - d.ask_c - fy)[ey > thr], (d.bid_c - d.y - fn)[(en > thr) & ~(ey > thr)]]
        print(f"BM taker {nm} thr {thr}: n {len(pnl)} mean {pnl.mean() if len(pnl) else np.nan:.4f}")
cd.drop(columns=["bin"]).to_parquet(DER / f"h4_{series}_panel.parquet")

# ---- robustness: BM-taker by side, by time-to-close, with event-day clustering and trend split
fy = kalshi_taker_fee(cd.ask_c.values); fn = kalshi_taker_fee(1 - cd.bid_c.values)
cd["ey"] = cd.p_bm - cd.ask_c - fy; cd["en"] = cd.bid_c - cd.p_bm - fn
ev_ret = cd.groupby("event_ticker").apply(lambda d: np.nan, include_groups=False)
for thr in (0.02, 0.05):
    T = pd.concat([cd[cd.ey > thr].assign(side="yes", pnl=lambda d: d.pnl_yes),
                   cd[(cd.en > thr) & ~(cd.ey > thr)].assign(side="no", pnl=lambda d: d.pnl_no)])
    T = T.sort_values("s", ascending=False)
    first = T.groupby(["event_ticker", "side"]).head(1)                       # one entry per event & side
    for nm, d in (("all snapshots", T), ("first per event/side", first)):
        print(f"thr {thr} {nm}: n {len(d)} mean {d.pnl.mean():.4f} CI {bci(d, 'pnl')} | by side",
              d.groupby("side").pnl.agg(["count", "mean"]).round(4).to_dict("index"))
    print("   by s:", T.groupby("s").pnl.agg(["count", "mean"]).round(4).to_dict("index"))
    print("   by day:", T.groupby("day").pnl.mean().round(4).to_dict())
