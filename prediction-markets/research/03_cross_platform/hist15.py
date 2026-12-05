"""Historical (14-day) executable-gap study for 15-minute crypto Up/Down: Kalshi KX*15M vs Polymarket US.
These contracts were verified identical (basis.py: 1320/1320 identical open & close index values).

Alignment: PM-US history points are bucket-START labelled; we pair Kalshi candle ending T with PM point T-60.
Data: Kalshi 1-min candles (yes_bid / yes_ask OHLC, batch endpoint) and Polymarket-US /v1/price-history
(1-min 'longPrice' = best Yes ask, 'shortPrice' = 1 - best Yes bid). Both are stamped at minute boundaries.
No depth is available historically (top-of-book only) -> sizes come from the live collector.

For each minute mark T inside each window:
  box_A(T) = K_yes_ask + PM_no_ask           (buy Kalshi YES + buy PM-US NO/short)
  box_B(T) = (1 - K_yes_bid) + PM_yes_ask    (buy Kalshi NO + buy PM-US YES/long)
  net = 1 - box - kalshi_fee - pm_fee (per contract, unrounded; three PM-US fee regimes)
'persistent' = net > 0 at T AND, using the WORSE of the next Kalshi candle's open/close and the PM
price at T+60, still > 0 at T+60 (i.e. executable with <=60 s latency).
Output: data/raw/03_cross_platform/hist15/hist15_<asset>.parquet
"""
from __future__ import annotations
import argparse, time
import numpy as np, pandas as pd
from xplib import *

OUT = RAW / "hist15"; OUT.mkdir(exist_ok=True)
SLUG = {"btc": "cpc-btc-updown-15m", "eth": "cpceth-eth-updown-15m"}


def f(x):
    return float(x) if x not in (None, "") else np.nan


def run(asset, days):
    b = pd.read_parquet(RAW / "basis" / f"basis_{asset}.parquet")
    b = b[b.window_start >= b.window_start.max() - pd.Timedelta(days=days)].reset_index(drop=True)
    rows = []
    for i in range(0, len(b), 10):
        g = b.iloc[i:i + 10]
        s0 = int(g.window_start.min().timestamp()); e0 = int(g.window_end.max().timestamp())
        kc = None
        for attempt in range(6):
            try:
                kc = http.get_json(f"{KALSHI}/markets/candlesticks", {"market_tickers": ",".join(g.k_ticker), "start_ts": s0,
                                   "end_ts": e0, "period_interval": 1}, cache=True)
                break
            except Exception as ex:
                print("kalshi candles retry", attempt, str(ex)[:80], flush=True); time.sleep(30 * (attempt + 1))
        if kc is None:
            continue
        kmap = {}
        for j, m in enumerate(kc.get("markets", [])):
            tk = m.get("market_ticker") or m.get("ticker") or g.k_ticker.iloc[j]
            kmap[tk] = m.get("candlesticks", [])
        for _, w in g.iterrows():
            ws, we = int(w.window_start.timestamp()), int(w.window_end.timestamp())
            slug = f"{SLUG[asset]}-{w.window_start:%Y-%m-%d-%H%M}z"
            ph = http.get_json(f"{PMUS}/v1/price-history", {"symbol": slug, "timestamp.startTimestamp": ws - 120,
                               "timestamp.endTimestamp": we, "fidelity": 1}, cache=True).get("history", [])
            pm = {int(x["timestamp"]): (x.get("longPrice"), x.get("shortPrice")) for x in ph}
            for c in kmap.get(w.k_ticker, []):
                T = int(c["end_period_ts"])
                # PM-US price-history points are labelled with the START of their 1-min bucket
                # (empirically: |K_mid - PM_mid| median 0.0085 with this alignment vs 0.054 unshifted),
                # Kalshi candles with the END -> the PM state at minute-end T is the point labelled T-60.
                Tp = T - 60
                if T <= ws or T > we - 60 or Tp not in pm: continue
                ya, yb = c.get("yes_ask") or {}, c.get("yes_bid") or {}
                rows.append({"asset": asset, "window_start": w.window_start, "T": T, "minute": (T - ws) // 60,
                             "k_ask_c": f(ya.get("close_dollars")), "k_ask_o": f(ya.get("open_dollars")),
                             "k_bid_c": f(yb.get("close_dollars")), "k_bid_o": f(yb.get("open_dollars")),
                             "pm_yes_ask": pm[Tp][0], "pm_no_ask": pm[Tp][1], "k_vol": f(c.get("volume_fp")),
                             "k_up": w.k_up})
    df = pd.DataFrame(rows).sort_values(["window_start", "T"]).reset_index(drop=True)
    df.to_parquet(OUT / f"hist15_{asset}.parquet", index=False)
    return df


def kfee(p): return 0.07 * p * (1 - p)


def analyze(df, regimes=PMUS_THETA):
    d = df.copy()
    ok = (d.k_ask_c < 1) & (d.k_bid_c > 0) & d.pm_yes_ask.notna() & d.pm_no_ask.notna()
    d = d[ok].copy()
    nxt = d.groupby("window_start").shift(-1)
    d["boxA"] = d.k_ask_c + d.pm_no_ask
    d["boxB"] = (1 - d.k_bid_c) + d.pm_yes_ask
    # conservative next-minute executable box: worse (higher) of next candle's open/close Kalshi ask, PM at T+60
    d["boxA_next"] = np.maximum(nxt.k_ask_o, nxt.k_ask_c) + nxt.pm_no_ask
    d["boxB_next"] = (1 - np.minimum(nxt.k_bid_o, nxt.k_bid_c)) + nxt.pm_yes_ask
    out = {"n_minute_marks": len(d), "n_windows": d.window_start.nunique()}
    for rn, th in regimes.items():
        for side, kp, pp in (("A", d.k_ask_c, d.pm_no_ask), ("B", 1 - d.k_bid_c, d.pm_yes_ask)):
            d[f"net{side}_{rn}"] = 1 - d[f"box{side}"] - kfee(kp) - th * pp * (1 - pp)
        nA, nB = d[f"netA_{rn}"], d[f"netB_{rn}"]
        nAn = 1 - d.boxA_next - kfee(np.maximum(d.k_ask_c, 0)) - th * d.pm_no_ask * (1 - d.pm_no_ask)
        nBn = 1 - d.boxB_next - kfee(1 - d.k_bid_c) - th * d.pm_yes_ask * (1 - d.pm_yes_ask)
        best = np.maximum(nA, nB)
        pers = ((nA > 0) & (nAn > 0)) | ((nB > 0) & (nBn > 0))
        d[f"best_{rn}"] = best; d[f"pers_{rn}"] = pers
        out[rn] = {"frac_marks_net_pos": round(float((best > 0).mean()), 4),
                   "frac_marks_persistent": round(float(pers.mean()), 4),
                   "windows_with_any_persistent": int(d[pers].window_start.nunique()),
                   "mean_net_when_pos_c": round(float(best[best > 0].mean() * 100), 2) if (best > 0).any() else None,
                   "median_net_when_persistent_c": round(float(best[pers].median() * 100), 2) if pers.any() else None}
    out["gross_frac_box_lt_1"] = round(float(((d.boxA < 1) | (d.boxB < 1)).mean()), 4)
    out["median_best_box"] = round(float(np.minimum(d.boxA, d.boxB).median()), 4)
    return out, d


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--days", type=float, default=14); a = ap.parse_args()
    import json
    for asset in SLUG:
        df = run(asset, a.days)
        res, _ = analyze(df)
        print(asset, json.dumps(res, indent=1))
