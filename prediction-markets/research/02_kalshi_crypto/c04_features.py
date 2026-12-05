"""Build the (market x decision-minute) panel: Kalshi executable quotes at the decision time
from 1-min candles + underlying features from Binance 1s klines (only data known before
decision time minus latency L).  Output: data/raw/02_kalshi_crypto/derived/panel_<SERIES>.parquet
Usage: python c04_features.py [SERIES ...] [--lat 2]"""
import sys, glob, argparse
import numpy as np, pandas as pd
from scipy.stats import norm
from common import RAW, DER, SYM, ts, load_1s

def candles(series):
    tag = series.replace("KX", "").replace("15M", "")
    fs = glob.glob(str(RAW / "candles15m/*.parquet"))
    out = []
    for f in fs:
        d = pd.read_parquet(f)
        if len(d): out.append(d[d.ticker.str.startswith(series + "-")])
    return pd.concat(out).drop_duplicates(["ticker", "end_ts"])

def build(series, lat):
    mk = pd.read_parquet(RAW / f"markets_{series}.parquet")
    mk = mk[(mk.close_time - mk.open_time).dt.total_seconds() == 900].copy()
    mk["o"] = ts(mk.open_time); mk["c"] = mk.o + 900
    mk["y"] = (mk.result == "yes").astype(int)
    cd = candles(series)
    mk = mk[mk.ticker.isin(cd.ticker.unique())]
    t0, C, V = load_1s(SYM[series])
    lp = np.log(C)
    r = np.diff(lp, prepend=lp[0])
    cs1 = np.concatenate([[0], np.cumsum(C)])          # for 60s averages
    cq = np.concatenate([[0], np.cumsum(r * r)])        # realized var (1s)
    cv = np.concatenate([[0], np.cumsum(V)])
    def avg60(t_end):  # mean close of klines with open time in [t_end-60, t_end-1]
        i = t_end - t0; return (cs1[i] - cs1[i - 60]) / 60
    mk = mk[(mk.o - 7200 > t0) & (mk.c < t0 + len(C) - 1)]
    mk["b_open"] = avg60(mk.o.values)
    mk["b_close"] = avg60(mk.c.values)
    # candles -> per (ticker, minute) ffilled quotes
    cd = cd.merge(mk[["ticker", "o"]], on="ticker")
    cd["m"] = ((cd.end_ts - cd.o) // 60).astype(int)
    cd = cd[(cd.m >= 1) & (cd.m <= 15)]
    rows = []
    full = pd.MultiIndex.from_product([mk.ticker.values, range(1, 16)], names=["ticker", "m"])
    q = cd.set_index(["ticker", "m"])[["bid_c", "ask_c", "bid_o", "ask_o", "px_c", "vol", "oi", "ask_h", "bid_l"]]
    q = q.reindex(full)
    q["vol"] = q.vol.fillna(0)
    q[["bid_c", "ask_c", "px_c", "oi"]] = q.groupby(level=0)[["bid_c", "ask_c", "px_c", "oi"]].ffill()
    q = q.reset_index()
    # next-minute open quotes (first quote after decision) for pessimistic fills
    nx = q[["ticker", "m", "bid_o", "ask_o", "bid_c", "ask_c"]].copy(); nx["m"] -= 1
    nx.columns = ["ticker", "m", "nbid_o", "nask_o", "nbid_c", "nask_c"]
    q = q.drop(columns=["bid_o", "ask_o"]).merge(nx, on=["ticker", "m"], how="left")
    # lagged mids
    q["mid"] = (q.bid_c + q.ask_c) / 2
    for L in (1, 2, 5):
        q[f"mid_l{L}"] = q.groupby("ticker").mid.shift(L)
    q["vol_l5"] = q.groupby("ticker").vol.transform(lambda s: s.rolling(5, min_periods=1).sum())
    q = q[q.m <= 14]
    P = q.merge(mk[["ticker", "o", "c", "y", "b_open", "b_close", "floor_strike", "volume", "close_time"]], on="ticker")
    P["s"] = 900 - 60 * P.m                      # seconds to close
    tau = P.o.values + 60 * P.m.values
    il = tau - 1 - lat - t0                       # index of last kline known at tau-lat
    S = C[il]
    P["x"] = np.log(S / P.b_open.values)          # log distance from strike (Binance units)
    for w, nm in ((10, "r10"), (30, "r30"), (60, "r60"), (300, "r300"), (900, "r900")):
        P[nm] = lp[il] - lp[il - w]
    for w, nm in ((300, "v5m"), (900, "v15m"), (3600, "v1h"), (14400, "v4h")):
        P[nm] = (cq[il + 1] - cq[il + 1 - w]) / w           # per-second variance
    # 1-min sampled realized variance over the past hour (less microstructure noise)
    acc = np.zeros(len(il))
    for j in range(60):
        acc += (lp[il - 60 * j] - lp[il - 60 * (j + 1)]) ** 2
    P["v1h_m"] = acc / 3600
    P["bvol60"] = (cv[il + 1] - cv[il + 1 - 60])
    P["bvol1h"] = (cv[il + 1] - cv[il + 1 - 3600]) / 60
    P["hour"] = ((tau % 86400) // 3600).astype(int)
    P["dow"] = pd.to_datetime(tau, unit="s").dayofweek
    # Brownian model: settlement avg over [s-60, s] ahead -> var = sigma^2 (s-40)
    sig2 = 0.5 * P.v1h_m + 0.5 * P.v15m
    P["sig2"] = sig2
    P["z"] = P.x / np.sqrt(sig2 * (P.s - 40))
    P["p_bm"] = norm.cdf(P.z)
    P["tau"] = tau
    P["series"] = series
    P.to_parquet(DER / f"panel_{series}_lat{lat}.parquet")
    print(series, "markets", mk.ticker.nunique(), "rows", len(P), P.close_time.min(), P.close_time.max())

if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("series", nargs="*"); ap.add_argument("--lat", type=int, default=2)
    a = ap.parse_args()
    for s in (a.series or ["KXBTC15M", "KXETH15M"]): build(s, a.lat)
