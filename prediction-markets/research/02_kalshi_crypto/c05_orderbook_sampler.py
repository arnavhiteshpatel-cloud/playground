"""Prospective sampler: snapshot live order books of the currently-open 15-min crypto markets
(and the nearest-to-money KXBTCD/KXETHD hourly strikes) every ~PERIOD seconds.
Writes one JSON line per snapshot to data/raw/02_kalshi_crypto/orderbooks/<date>.jsonl
Usage: python c05_orderbook_sampler.py MINUTES [PERIOD]"""
import sys, json, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from pm import kalshi as k

OUT = ROOT / "data/raw/02_kalshi_crypto/orderbooks"; OUT.mkdir(parents=True, exist_ok=True)
S15 = ["KXBTC15M", "KXETH15M", "KXSOL15M", "KXXRP15M"]

def summarize(ob):
    o = ob.get("orderbook_fp") or ob.get("orderbook") or {}
    yes = [(float(p), float(q)) for p, q in (o.get("yes_dollars") or [])]
    no = [(float(p), float(q)) for p, q in (o.get("no_dollars") or [])]
    yes.sort(); no.sort()
    out = {"yes_bids": yes[-25:], "no_bids": no[-25:]}
    if yes and no:
        bb, ba = yes[-1][0], 1 - no[-1][0]
        out.update(best_bid=bb, best_ask=round(ba, 4), bid_sz=yes[-1][1], ask_sz=no[-1][1])
        for w in (0.01, 0.02, 0.05):
            out[f"bid_depth_{int(w*100)}c"] = sum(q for p, q in yes if p >= bb - w + 1e-9)
            out[f"ask_depth_{int(w*100)}c"] = sum(q for p, q in no if 1 - p <= ba + w - 1e-9)
    return out

def main(minutes, period):
    end = time.time() + 60 * minutes
    f = OUT / (time.strftime("%Y-%m-%d", time.gmtime()) + ".jsonl")
    while time.time() < end:
        t = time.time()
        for s in S15:
            try:
                ms = list(k.markets(series_ticker=s, status="open", limit=5, max_pages=1))
                for m in ms:
                    ob = k.orderbook(m["ticker"])
                    rec = {"ts": time.time(), "series": s, "ticker": m["ticker"], "close_time": m["close_time"],
                           "floor_strike": m.get("floor_strike"), **summarize(ob)}
                    with open(f, "a") as fh: fh.write(json.dumps(rec) + "\n")
            except Exception as e:
                print("err", s, e, flush=True)
        time.sleep(max(0, period - (time.time() - t)))

if __name__ == "__main__":
    main(float(sys.argv[1]), float(sys.argv[2]) if len(sys.argv) > 2 else 20)
