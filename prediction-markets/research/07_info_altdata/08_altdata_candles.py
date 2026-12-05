"""Hourly candles for alt-data series (Rotten Tomatoes, Netflix top-10, YouTube views,
Spotify daily) + trade prints for YES-resolved YouTube 'daily views' markets.

Live-tier events: one event-candlesticks request each. Historical tier: per-market candles
for a random sample of events (budget-limited; the Kalshi rate limit is shared).
Output: data/raw/07_info_altdata/alt_candles_hourly.parquet, trades_yt/*.parquet
"""
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import numpy as np, pandas as pd
import pm.kalshi as k
from pm.http import get_json

RAW = ROOT / "data/raw/07_info_altdata"
OUT = RAW / "alt_candles_hourly.parquet"
CUT = pd.Timestamp(k.cutoff()["market_settled_ts"])
SERIES = {"KXRT": 14, "KXNETFLIXRANKSHOW": 10, "KXNETFLIXRANKMOVIE": 10, "KXYTVIEWSW": 0, "KXSPOTIFYD": 10}
WINDOW_H = 24 * 6


def f(d, key, sub):
    x = d.get(key) or {}
    v = x.get(sub + "_dollars", x.get(sub))
    return float(v) if v not in (None, "") else np.nan


def rows_from(tk, cs):
    return [{"ticker": tk, "end_ts": int(c["end_period_ts"]), "p_close": f(c, "price", "close"),
             "p_high": f(c, "price", "high"), "ask_close": f(c, "yes_ask", "close"),
             "bid_close": f(c, "yes_bid", "close"), "vol": float(c.get("volume_fp", c.get("volume")) or 0)}
            for c in cs]


def main():
    mk = pd.read_parquet(RAW / "markets_alt.parquet")
    mk = mk[mk.series.isin(SERIES) & mk.result.isin(["yes", "no"])].copy()
    mk["ct"] = pd.to_datetime(mk.close_time, format="ISO8601", utc=True)
    mk["ot"] = pd.to_datetime(mk.open_time, format="ISO8601", utc=True)
    rows, done = [], set()
    if OUT.exists():
        o = pd.read_parquet(OUT); rows = o.to_dict("records"); done = set(o.ticker)
    rng = np.random.default_rng(3)
    for s, nh in SERIES.items():
        g = mk[mk.series == s]
        ev = g.groupby("event_ticker").agg(close=("ct", "max"), opn=("ot", "min"), n=("ticker", "size")).reset_index()
        live = ev[ev.close >= CUT]
        for e in live.itertuples():
            tks = g[g.event_ticker == e.event_ticker].ticker
            if all(t in done for t in tks): continue
            en = int(e.close.timestamp()) + 3600
            hours = max(2, min(int((e.close - e.opn).total_seconds() // 3600) + 2, 4900 // max(1, e.n), WINDOW_H))
            try:
                d = get_json(f"{k.BASE}/series/{s}/events/{e.event_ticker}/candlesticks",
                             {"start_ts": en - hours * 3600, "end_ts": en, "period_interval": 60}, cache=True)
            except Exception as ex:
                print("ERR", e.event_ticker, ex, flush=True); continue
            for tk, cs in zip(d.get("market_tickers", []), d.get("market_candlesticks", [])):
                rows += rows_from(tk, cs or []); done.add(tk)
        hist = ev[ev.close < CUT]
        if nh and len(hist):
            pick = hist.iloc[rng.choice(len(hist), size=min(nh, len(hist)), replace=False)]
            for e in pick.itertuples():
                gm = g[g.event_ticker == e.event_ticker].sort_values("volume_fp", ascending=False).head(12)
                en = int(e.close.timestamp()) + 3600
                st = max(int(e.opn.timestamp()), en - WINDOW_H * 3600)
                for m in gm.itertuples():
                    if m.ticker in done: continue
                    try:
                        cs = k.candlesticks(s, m.ticker, st, en, 60, cache=True, historical=True)
                    except Exception as ex:
                        print("ERR", m.ticker, ex, flush=True); continue
                    rows += rows_from(m.ticker, cs); done.add(m.ticker)
        print(s, "done; rows", len(rows), flush=True)
        pd.DataFrame(rows).to_parquet(OUT)
    # YouTube: trades of YES-resolved markets with volume (when do they jump?)
    TY = RAW / "trades_yt"; TY.mkdir(exist_ok=True)
    yt = mk[(mk.series == "KXYTVIEWSW") & (mk.result == "yes") & (mk.volume_fp > 2000)]
    yt = yt.sort_values("ct", ascending=False).head(40)
    for m in yt.itertuples():
        fp = TY / f"{m.ticker}.parquet"
        if fp.exists(): continue
        h = [False] if m.ot >= CUT else [True, False]
        tr = []
        for hh in h:
            tr += list(k.trades(ticker=m.ticker, historical=hh, cache=hh))
        pd.DataFrame(tr).to_parquet(fp)
    print("yt trades done", len(yt))


if __name__ == "__main__":
    main()
