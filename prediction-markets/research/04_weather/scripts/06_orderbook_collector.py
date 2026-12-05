"""Prospective collector: snapshots full order books of all OPEN Kalshi daily-temperature
markets (selected series) every INTERVAL seconds, using the multi-orderbook endpoint
(100 tickers/request). Appends to data/raw/04_weather/orderbooks/YYYYMMDD.jsonl.
Run: python 06_orderbook_collector.py [interval_s=600] [max_hours=24]
"""
import sys, json, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(Path(__file__).parent))
from pm import kalshi
from pm.http import get_json
from stations import SERIES_CITY

INTERVAL = int(sys.argv[1]) if len(sys.argv) > 1 else 600
MAX_H = float(sys.argv[2]) if len(sys.argv) > 2 else 24
OUT = ROOT / "data/raw/04_weather/orderbooks"; OUT.mkdir(parents=True, exist_ok=True)
SERIES = list(SERIES_CITY)
t_start = time.time(); last_list = 0; tickers = {}
while time.time() - t_start < MAX_H * 3600:
    if time.time() - last_list > 3 * 3600 or not tickers:
        tickers = {}
        for s in SERIES:
            try:
                for m in kalshi.markets(series_ticker=s, status="open"):
                    tickers[m["ticker"]] = dict(series=s, event=m["event_ticker"], strike_type=m.get("strike_type"),
                                                floor=m.get("floor_strike"), cap=m.get("cap_strike"),
                                                close_time=m.get("close_time"))
            except Exception as e:
                print("list err", s, e, flush=True)
        last_list = time.time()
        print("listed", len(tickers), flush=True)
    tl = sorted(tickers)
    snap_ts = time.time()
    recs = []
    for i in range(0, len(tl), 100):
        chunk = tl[i:i + 100]
        try:
            d = get_json(f"{kalshi.BASE}/markets/orderbooks", {"tickers": chunk})
        except Exception as e:
            print("ob err", e, flush=True); continue
        for ob in d.get("orderbooks", []):
            tk = ob["ticker"]
            recs.append(dict(ts=snap_ts, ticker=tk, **tickers.get(tk, {}),
                             yes=ob["orderbook_fp"].get("yes_dollars"), no=ob["orderbook_fp"].get("no_dollars")))
    fn = OUT / (time.strftime("%Y%m%d", time.gmtime(snap_ts)) + ".jsonl")
    with open(fn, "a") as f:
        for r in recs:
            f.write(json.dumps(r) + "\n")
    print(time.strftime("%H:%M:%S"), "snap", len(recs), flush=True)
    time.sleep(max(0, INTERVAL - (time.time() - snap_ts)))
