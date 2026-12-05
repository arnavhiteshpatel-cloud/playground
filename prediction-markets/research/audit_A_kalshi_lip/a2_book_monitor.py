"""Audit A step 2: poll full-depth order books (batch endpoint, 1 req/poll) for the audit sample.
Usage: python a2_book_monitor.py [interval_s=60] [minutes=60]"""
import sys, json, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT))
import pandas as pd
from pm.http import get_json
from pm.kalshi import BASE
OUT = ROOT / "data/raw/audit_A_kalshi_lip"
S = json.load(open(OUT / "sample.json")); tk = S["random30"] + S["team08_top20"]
IV = int(sys.argv[1]) if len(sys.argv) > 1 else 60; MIN = float(sys.argv[2]) if len(sys.argv) > 2 else 60
m = get_json(BASE + "/markets", {"tickers": ",".join(tk), "limit": 1000}).get("markets", [])
pd.DataFrame(m).to_parquet(OUT / "sample_markets_meta.parquet")
rows = []; t_end = time.time() + MIN * 60
while time.time() < t_end:
    t0 = time.time()
    try:
        d = get_json(BASE + "/markets/orderbooks", {"tickers": tk})
        for o in d.get("orderbooks", []):
            for side in ("yes", "no"):
                for pr, q in o["orderbook_fp"].get(side + "_dollars", []) or []:
                    rows.append((o["ticker"], side, float(pr), float(q), t0))
        pd.DataFrame(rows, columns=["ticker", "side", "price", "qty", "ts"]).to_parquet(OUT / "books.parquet")
        print(time.strftime("%H:%M:%S"), len(rows), flush=True)
    except Exception as e:
        print("err", e, flush=True)
    time.sleep(max(0, IV - (time.time() - t0)))
