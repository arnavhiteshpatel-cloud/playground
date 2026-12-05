"""Hourly candles (trade OHLC + yes_bid/yes_ask OHLC) for Mentions events, used for
pre-event calibration (05b) and the Fed base-rate study (06).

Live tier (closed after the historical cutoff): one GET /series/{s}/events/{e}/candlesticks
per event. Historical tier: one GET /historical/markets/{t}/candlesticks per market, for a
stratified sample of events (all KXFEDMENTION events + up to N_HIST events per top series).
Output: data/raw/07_info_altdata/mention_candles_hourly.parquet (one row per market-hour)
"""
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import numpy as np, pandas as pd
import pm.kalshi as k
from pm.http import get_json

RAW = ROOT / "data/raw/07_info_altdata"
OUT = RAW / "mention_candles_hourly.parquet"
CUT = pd.Timestamp(k.cutoff()["market_settled_ts"])
N_HIST = int(sys.argv[1]) if len(sys.argv) > 1 else 4
TOP_SERIES = 45
WINDOW_H = 72


def f(d, key, sub):
    x = d.get(key) or {}
    v = x.get(sub + "_dollars", x.get(sub))
    return float(v) if v not in (None, "") else np.nan


def rows_from(tk, cs):
    out = []
    for c in cs:
        out.append({"ticker": tk, "end_ts": int(c["end_period_ts"]),
                    "p_open": f(c, "price", "open"), "p_high": f(c, "price", "high"),
                    "p_low": f(c, "price", "low"), "p_close": f(c, "price", "close"),
                    "ask_open": f(c, "yes_ask", "open"), "ask_close": f(c, "yes_ask", "close"),
                    "bid_open": f(c, "yes_bid", "open"), "bid_close": f(c, "yes_bid", "close"),
                    "vol": float(c.get("volume_fp", c.get("volume")) or 0)})
    return out


def main():
    mk = pd.read_parquet(RAW / "markets_mentions.parquet")
    mk = mk[mk.result.isin(["yes", "no"])].copy()
    mk["ct"] = pd.to_datetime(mk.close_time, format="ISO8601", utc=True)
    mk["ot"] = pd.to_datetime(mk.open_time, format="ISO8601", utc=True)
    ev = mk.groupby(["series", "event_ticker"]).agg(close=("ct", "max"), opn=("ot", "min"),
                                                    n=("ticker", "size"), vol=("volume_fp", "sum")).reset_index()
    done = set()
    rows = []
    if OUT.exists():
        old = pd.read_parquet(OUT); rows = old.to_dict("records"); done = set(old.ticker)
    live = ev[ev.close >= CUT]
    print("live events", len(live), flush=True)
    for i, e in enumerate(live.itertuples()):
        tks = mk[mk.event_ticker == e.event_ticker].ticker.tolist()
        if all(t in done for t in tks): continue
        en = int(e.close.timestamp()) + 3600
        hours = max(1, min(int((e.close - e.opn).total_seconds() // 3600) + 2, 4900 // max(1, e.n), 24 * 14))
        st = en - hours * 3600
        try:
            d = get_json(f"{k.BASE}/series/{e.series}/events/{e.event_ticker}/candlesticks",
                         {"start_ts": st, "end_ts": en, "period_interval": 60}, cache=True)
        except Exception as ex:
            print("ERR", e.event_ticker, ex, flush=True); continue
        for tk, cs in zip(d.get("market_tickers", []), d.get("market_candlesticks", [])):
            rows += rows_from(tk, cs or []); done.add(tk)
        if i % 25 == 0:
            print("live", i, e.event_ticker, flush=True)
            pd.DataFrame(rows).to_parquet(OUT)
    pd.DataFrame(rows).to_parquet(OUT)
    # historical sample
    hist = ev[ev.close < CUT]
    top = mk.groupby("series").volume_fp.sum().sort_values(ascending=False).index[:TOP_SERIES]
    rng = np.random.default_rng(11)
    pick = [hist[hist.series == "KXFEDMENTION"]]
    for s in top:
        g = hist[(hist.series == s) & (hist.series != "KXFEDMENTION")]
        if len(g): pick.append(g.iloc[rng.choice(len(g), size=min(N_HIST, len(g)), replace=False)])
    pick = pd.concat(pick).drop_duplicates("event_ticker")
    print("hist events", len(pick), "markets", int(pick.n.sum()), flush=True)
    for i, e in enumerate(pick.itertuples()):
        g = mk[mk.event_ticker == e.event_ticker]
        en = int(e.close.timestamp()) + 3600
        st = max(int(e.opn.timestamp()), en - WINDOW_H * 3600)
        for m in g.itertuples():
            if m.ticker in done: continue
            try:
                cs = k.candlesticks(e.series, m.ticker, st, en, 60, cache=True, historical=True)
            except Exception as ex:
                print("ERR", m.ticker, ex, flush=True); continue
            rows += rows_from(m.ticker, cs); done.add(m.ticker)
        if i % 10 == 0:
            print("hist", i, e.event_ticker, flush=True)
            pd.DataFrame(rows).to_parquet(OUT)
    pd.DataFrame(rows).to_parquet(OUT)
    print("saved", len(rows))


if __name__ == "__main__":
    main()
