"""Part B: hourly candles for KXAAAGASD (daily AAA US regular gas 'above X' ladder).
To save the shared Kalshi request budget, historical-tier events (settled before the
cutoff) only fetch strikes within +-WIN dollars of the previous day's AAA value
(one request per market); live-tier events fetch all strikes via the batch endpoint.
Output: data/raw/05_econ_structural/cd_KXAAAGASD_p60.parquet
"""
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import pandas as pd, numpy as np
from pm import kalshi
from pm.http import get_json

RAW = ROOT / "data/raw/05_econ_structural"
WIN = 0.016
S = "KXAAAGASD"
mk = pd.read_parquet(RAW / f"mk_{S}.parquet")
mk = mk[mk.ticker.str.startswith("KXAAAGASD-")].copy()
mk["close"] = pd.to_datetime(mk.close_time, format="ISO8601")
mk["xv"] = pd.to_numeric(mk.expiration_value, errors="coerce")
ev = mk.groupby("event_ticker").agg(close=("close", "max"), xv=("xv", "first")).sort_values("close")
ev["prev"] = ev.xv.shift(1)
cut = kalshi.to_ts(kalshi.cutoff()["market_settled_ts"])


def f(x):
    try: return float(x)
    except Exception: return None


def parse(t, cs):
    out = []
    for c in cs:
        n = kalshi.normalize_candle(c)  # handles both tier namings (historical: close/open, live: *_dollars)
        out.append({"ticker": t, "ts": n["ts"], "bid_o": n["yes_bid_open"], "bid_c": n["yes_bid_close"],
                    "ask_o": n["yes_ask_open"], "ask_c": n["yes_ask_close"], "px_c": n["price_close"],
                    "vol": n["volume"]})
    return out


rows = []
for i, (e, r) in enumerate(ev.iterrows()):
    g = mk[mk.event_ticker == e]
    t0 = int(min(kalshi.to_ts(x) for x in g.open_time)) // 3600 * 3600
    t1 = int(max(kalshi.to_ts(x) for x in g.close_time)) // 3600 * 3600 + 3600
    st = g.settlement_ts.dropna()
    settled = min(kalshi.to_ts(x) for x in st) if len(st) else t1
    if settled >= cut:
        d = get_json(f"{kalshi.BASE}/markets/candlesticks",
                     {"market_tickers": ",".join(g.ticker), "start_ts": t0, "end_ts": t1, "period_interval": 60},
                     cache=True)
        for m in d.get("markets", []):
            rows += parse(m.get("market_ticker"), m.get("candlesticks", []) or [])
    else:
        ref = r.prev if np.isfinite(r.prev) else g.floor_strike.median()
        gg = g[(g.floor_strike - ref).abs() <= WIN]
        for t in gg.ticker:
            try:
                cs = kalshi.candlesticks(S, t, t0, t1, 60, cache=True, historical=True)
            except Exception as ex:
                print("fail", t, ex); cs = []
            rows += parse(t, cs)
    if i % 10 == 0:
        print(i, len(ev), e, len(rows), flush=True)
        pd.DataFrame(rows).to_parquet(RAW / f"cd_{S}_p60.parquet")
pd.DataFrame(rows).to_parquet(RAW / f"cd_{S}_p60.parquet")
print("done", len(rows))
