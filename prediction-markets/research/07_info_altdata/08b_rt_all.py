"""Extend KXRT hourly candles to ALL settled Rotten-Tomatoes events (every strike), for the
out-of-sample test of the near-certainty ('tail') strategy found in 10_altdata_calibration.
Appends to data/raw/07_info_altdata/alt_candles_hourly.parquet (per-market historical
candles over the last 6 days before close; cached)."""
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import pandas as pd
import pm.kalshi as k
sys.path.insert(0, str(Path(__file__).parent))
from importlib import import_module
a = import_module("08_altdata_candles")

RAW = ROOT / "data/raw/07_info_altdata"
OUT = RAW / "alt_candles_hourly.parquet"
CUT = pd.Timestamp(k.cutoff()["market_settled_ts"])

mk = pd.read_parquet(RAW / "markets_alt.parquet")
mk = mk[(mk.series == "KXRT") & mk.result.isin(["yes", "no"])].copy()
mk["ct"] = pd.to_datetime(mk.close_time, format="ISO8601", utc=True)
mk["ot"] = pd.to_datetime(mk.open_time, format="ISO8601", utc=True)
o = pd.read_parquet(OUT); rows = o.to_dict("records"); done = set(o.ticker)
todo = mk[(mk.ct < CUT) & ~mk.ticker.isin(done)].sort_values("ct")
print("todo markets", len(todo), "events", todo.event_ticker.nunique(), flush=True)
for i, m in enumerate(todo.itertuples()):
    en = int(m.ct.timestamp()) + 3600
    st = max(int(m.ot.timestamp()), en - 144 * 3600)
    try:
        cs = k.candlesticks("KXRT", m.ticker, st, en, 60, cache=True, historical=True)
    except Exception as ex:
        print("ERR", m.ticker, ex, flush=True); continue
    rows += a.rows_from(m.ticker, cs)
    if i % 100 == 0:
        print(i, m.ticker, flush=True); pd.DataFrame(rows).to_parquet(OUT)
pd.DataFrame(rows).to_parquet(OUT)
print("saved", len(rows))
