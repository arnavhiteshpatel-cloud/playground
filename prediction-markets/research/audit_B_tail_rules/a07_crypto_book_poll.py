"""Audit B: short prospective poll of the open 15-min crypto order books (4 series) to measure YES ask depth
when the YES mid is in (0.95,0.98] (the favourite rule's entry zone).  Public endpoints via pm.kalshi
(shared rate limit).  Usage: python a07_crypto_book_poll.py MINUTES PERIOD_S"""
import sys, json, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from pm import kalshi as k

OUT = ROOT / "data/raw/audit_B_tail_rules/crypto_books.jsonl"
S15 = ["KXBTC15M", "KXETH15M", "KXSOL15M", "KXXRP15M"]
minutes, period = float(sys.argv[1]), float(sys.argv[2])
end = time.time() + 60 * minutes
tick = {}
while time.time() < end:
    t0 = time.time()
    for s in S15:
        try:
            if s not in tick or tick[s][1] < time.time():
                m = list(k.markets(series_ticker=s, status="open", limit=5, max_pages=1))[0]
                tick[s] = (m["ticker"], k.to_ts(m["close_time"]))
            ob = k.orderbook(tick[s][0]).get("orderbook_fp", {})
            with open(OUT, "a") as fh:
                fh.write(json.dumps({"ts": time.time(), "series": s, "ticker": tick[s][0], "close_ts": tick[s][1],
                                     "yes": ob.get("yes_dollars"), "no": ob.get("no_dollars")}) + "\n")
        except Exception as ex:
            print("ERR", s, ex, flush=True); tick.pop(s, None)
    time.sleep(max(0, period - (time.time() - t0)))
