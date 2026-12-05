"""Audit B: rebuild FULL hourly OHLC (yes_bid/yes_ask open/high/low/close) for every settled KXRT
market from the on-disk pm.http cache written by Team 07's scripts 08/08b (cache-only, NO network).
Team 07 kept only *_close; we need open/high to test 'worse of close / next open' and intra-hour
execution risk.  Output: data/raw/audit_B_tail_rules/rt_ohlc_hourly.parquet"""
import sys, json
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import numpy as np, pandas as pd
from pm.http import _cache_path
import pm.kalshi as k

OUTD = ROOT / "data/raw/audit_B_tail_rules"; OUTD.mkdir(parents=True, exist_ok=True)
RAW = ROOT / "data/raw/07_info_altdata"


def g(d, key, sub):
    x = (d or {}).get(key) or {}
    v = x.get(sub + "_dollars", x.get(sub))
    return float(v) if v not in (None, "") else np.nan


def flat(tk, cs):
    out = []
    for c in cs or []:
        r = {"ticker": tk, "end_ts": int(c["end_period_ts"]),
             "vol": float(c.get("volume_fp", c.get("volume")) or 0)}
        for grp, nm in (("yes_ask", "ask"), ("yes_bid", "bid"), ("price", "px")):
            for s in ("open", "high", "low", "close"):
                r[f"{nm}_{s[0]}"] = g(c, grp, s)
        out.append(r)
    return out


def cached(url, params):
    p = _cache_path(url, params)
    return json.loads(p.read_text()) if p.exists() else None


mk = pd.read_parquet(RAW / "markets_alt.parquet")
mk = mk[(mk.series == "KXRT") & mk.result.isin(["yes", "no"])].copy()
mk["ct"] = pd.to_datetime(mk.close_time, format="ISO8601", utc=True)
mk["ot"] = pd.to_datetime(mk.open_time, format="ISO8601", utc=True)
ev = mk.groupby("event_ticker").agg(close=("ct", "max"), opn=("ot", "min"), n=("ticker", "size"))
rows, got = [], set()
# (a) live-tier event-level requests (script 08)
for e, r in ev.iterrows():
    en = int(r.close.timestamp()) + 3600
    hours = max(2, min(int((r.close - r.opn).total_seconds() // 3600) + 2, 4900 // max(1, r.n), 24 * 6))
    d = cached(f"{k.BASE}/series/KXRT/events/{e}/candlesticks",
               {"start_ts": en - hours * 3600, "end_ts": en, "period_interval": 60})
    if d:
        for tk, cs in zip(d.get("market_tickers", []), d.get("market_candlesticks", [])):
            rows += flat(tk, cs); got.add(tk)
# (b) historical per-market requests (scripts 08 and 08b use different start_ts)
for m in mk.itertuples():
    if m.ticker in got: continue
    en = int(m.ct.timestamp()) + 3600
    for st in (max(int(m.ot.timestamp()), en - 144 * 3600),
               max(int(ev.loc[m.event_ticker, "opn"].timestamp()), en - 144 * 3600)):
        d = cached(f"{k.BASE}/historical/markets/{m.ticker}/candlesticks",
                   {"start_ts": st, "end_ts": en, "period_interval": 60})
        if d is not None:
            rows += flat(m.ticker, d.get("candlesticks", [])); got.add(m.ticker); break
df = pd.DataFrame(rows).drop_duplicates(["ticker", "end_ts"])
df.to_parquet(OUTD / "rt_ohlc_hourly.parquet")
print("settled markets", len(mk), "recovered from cache", len(got), "rows", len(df))
