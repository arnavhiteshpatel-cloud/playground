"""Part A step 2: candles for every market of every event in the universe.
  * hourly candles over the event's life (capped at 30 days before the last close)
  * 1-minute candles over the final 24 h before the last close
Batch endpoint (<=100 tickers, <=10,000 periods per request). Settled => cache=True.
Candles are sparse (emitted only for periods with activity); the analysis forward-fills.
Usage: python a02_collect_candles.py SHARD NSHARDS (run shards in parallel)
Output: data/raw/05_econ_structural/cd_universe_p1_s{k}.parquet, cd_universe_p60_s{k}.parquet
"""
import sys, math
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import pandas as pd
from pm.http import get_json
from pm.kalshi import BASE, to_ts

RAW = ROOT / "data/raw/05_econ_structural"
mk = pd.read_parquet(RAW / "universe_markets.parquet")


def f(x):
    try: return float(x)
    except Exception: return None


def fetch(tickers, t0, t1, period):
    """Split tickers x time so each request <= 10,000 periods and <= 100 tickers."""
    out = []
    nper = max(1, math.ceil((t1 - t0) / 60 / period))
    if nper > 10000:  # split time
        mid = t0 + (t1 - t0) // 2 // 60 * 60
        return fetch(tickers, t0, mid, period) + fetch(tickers, mid, t1, period)
    g = max(1, min(100, 10000 // nper))
    for i in range(0, len(tickers), g):
        tk = tickers[i:i + g]
        try:
            d = get_json(f"{BASE}/markets/candlesticks",
                         {"market_tickers": ",".join(tk), "start_ts": int(t0), "end_ts": int(t1),
                          "period_interval": period}, cache=True)
        except Exception as e:
            print("fail", tk[:2], e); continue
        for m in d.get("markets", []):
            t = m.get("market_ticker") or m.get("ticker")
            for c in m.get("candlesticks", []) or []:
                out.append({"ticker": t, "ts": c["end_period_ts"],
                            "bid_o": f(c["yes_bid"].get("open_dollars")), "bid_c": f(c["yes_bid"].get("close_dollars")),
                            "ask_o": f(c["yes_ask"].get("open_dollars")), "ask_c": f(c["yes_ask"].get("close_dollars")),
                            "vol": f(c.get("volume_fp"))})
    return out


r1, r60 = [], []
evs = mk.groupby("event_ticker")
SHARD, NSH = (int(sys.argv[1]), int(sys.argv[2])) if len(sys.argv) > 2 else (0, 1)
MAXREQ = 4  # cap 1-min requests per event: window = min(24h, MAXREQ*10000/n minutes)
for i, (e, g) in enumerate(evs):
    if i % NSH != SHARD: continue
    ot = g.open_time.map(to_ts).min(); ct = g.close_time.map(to_ts).max()
    tk = g.ticker.tolist()
    t1 = int(ct) // 60 * 60 + 60
    win = min(86400, max(3600, MAXREQ * 10000 // len(tk) * 60))
    t0 = int(max(ot, ct - win)) // 60 * 60
    r1 += fetch(tk, t0, t1, 1)
    if ct - ot > 86400:
        h0 = int(max(ot, ct - 30 * 86400)) // 3600 * 3600
        r60 += fetch(tk, h0, int(ct) // 3600 * 3600 + 3600, 60)
    if i % 50 == 0:
        print(i, evs.ngroups, len(r1), len(r60), flush=True)
pd.DataFrame(r1).to_parquet(RAW / f"cd_universe_p1_s{SHARD}.parquet")
pd.DataFrame(r60).to_parquet(RAW / f"cd_universe_p60_s{SHARD}.parquet")
print("done", len(r1), len(r60))
