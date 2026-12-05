"""Fetch 60-min Kalshi candles (yes_bid/yes_ask OHLC, volume) for every market of the
selected series. Historical tier (settled before cutoff): 1 request per market
(/historical/markets/{t}/candlesticks). Live tier: 1 request per event
(/series/{s}/events/{e}/candlesticks). All responses cached (immutable, settled).

usage: python 02_fetch_candles.py SERIES[,SERIES..] START_DATE [END_DATE] [period]
Output: data/raw/04_weather/candles{period}/<SERIES>.parquet
"""
import sys
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
import pandas as pd
from pm import kalshi
from pm.http import get_json

series_list = sys.argv[1].split(",")
start = pd.Timestamp(sys.argv[2], tz="UTC")
end = pd.Timestamp(sys.argv[3] if len(sys.argv) > 3 else "2030-01-01", tz="UTC")
period = int(sys.argv[4]) if len(sys.argv) > 4 else 60
OUT = ROOT / f"data/raw/04_weather/candles{period}"; OUT.mkdir(parents=True, exist_ok=True)
CUT = pd.Timestamp(kalshi.cutoff()["market_settled_ts"])
mk = pd.read_parquet(ROOT / "data/raw/04_weather/markets.parquet")
for c in ["open_time", "close_time", "settlement_ts"]:
    mk[c] = pd.to_datetime(mk[c], utc=True, format="ISO8601")


def g(d, k):
    if d is None: return None
    v = d.get(k + "_dollars", d.get(k))
    return float(v) if v is not None else None


def norm(ticker, cs):
    rows = []
    for c in cs:
        yb, ya, pr = c.get("yes_bid") or {}, c.get("yes_ask") or {}, c.get("price") or {}
        rows.append(dict(ticker=ticker, ts=int(c["end_period_ts"]),
                         bid_o=g(yb, "open"), bid_c=g(yb, "close"), bid_h=g(yb, "high"), bid_l=g(yb, "low"),
                         ask_o=g(ya, "open"), ask_c=g(ya, "close"), ask_h=g(ya, "high"), ask_l=g(ya, "low"),
                         px_c=g(pr, "close"), px_mean=g(pr, "mean"),
                         vol=float(c.get("volume_fp", c.get("volume")) or 0),
                         oi=float(c.get("open_interest_fp", c.get("open_interest")) or 0)))
    return rows


def fetch_hist(m):
    s = int(m.open_time.timestamp()) - 60
    e = int(m.close_time.timestamp()) + 60
    try:
        cs = kalshi.candlesticks(m.series, m.ticker, s, e, period, cache=True, historical=True)
    except Exception as ex:
        print("ERR", m.ticker, str(ex)[:120], flush=True); return []
    return norm(m.ticker, cs)


def fetch_event(ev):
    s = int(ev.open_time.timestamp()) - 60
    e = int(ev.close_time.timestamp()) + 60
    try:
        d = get_json(f"{kalshi.BASE}/series/{ev.series}/events/{ev.event_ticker}/candlesticks",
                     {"start_ts": s, "end_ts": e, "period_interval": period}, cache=True)
    except Exception as ex:
        print("ERR", ev.event_ticker, str(ex)[:120], flush=True); return []
    rows = []
    for tk, cs in zip(d.get("market_tickers", []), d.get("market_candlesticks", [])):
        rows += norm(tk, cs)
    return rows


for s in series_list:
    m = mk[(mk.series == s) & (mk.close_time >= start) & (mk.close_time < end)]
    hist = m[m.settlement_ts < CUT]
    live = m[m.settlement_ts >= CUT]
    evs = live.groupby(["series", "event_ticker"]).agg(open_time=("open_time", "min"), close_time=("close_time", "max")).reset_index()
    print(s, "hist markets", len(hist), "live events", len(evs), flush=True)
    rows = []
    with ThreadPoolExecutor(4) as ex:
        for r in ex.map(fetch_hist, hist.itertuples()):
            rows += r
        for r in ex.map(fetch_event, evs.itertuples()):
            rows += r
    df = pd.DataFrame(rows)
    p = OUT / f"{s}.parquet"
    if p.exists():
        old = pd.read_parquet(p)
        df = pd.concat([old, df]).drop_duplicates(["ticker", "ts"], keep="last")
    df.to_parquet(p, index=False)
    print(s, "rows", len(df), flush=True)
