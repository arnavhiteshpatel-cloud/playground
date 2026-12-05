"""Part A live: repeated top-of-book snapshots of every open event in the sampled series
(/events?status=open&with_nested_markets=true, one request per series per round), with an
immediate structural-arbitrage check; when a (pre-fee) violation is seen, the full order books of
that event's markets are fetched (/markets/orderbooks, <=100 tickers/request) to measure depth.
Usage: python a04_live_snapshots.py ROUNDS [SLEEP_SECONDS]
Outputs (appended per round):
  data/raw/05_econ_structural/live/tob_<round_ts>.parquet   top-of-book per market
  data/raw/05_econ_structural/live/books_<round_ts>.json    full books for flagged events
"""
import sys, json, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import pandas as pd
from pm.http import get_json
from pm.kalshi import BASE

RAW = ROOT / "data/raw/05_econ_structural"
OUT = RAW / "live"; OUT.mkdir(exist_ok=True)
ROUNDS = int(sys.argv[1]) if len(sys.argv) > 1 else 10
SLEEP = int(sys.argv[2]) if len(sys.argv) > 2 else 0
series = sorted(pd.read_parquet(RAW / "universe_markets.parquet").series_ticker.unique())
extra = ["KXAAAGASD", "KXAAAGASW", "KXAAAGASM", "KXCPI", "KXCPICORE", "KXCPIYOY", "KXPAYROLLS", "KXU3",
         "KXJOBLESSCLAIMS", "KXFED", "KXFEDDECISION", "KXGDP", "KX30YMORTW", "KXTSAD", "KXINX", "KXINXU",
         "KXNASDAQ100", "KXNASDAQ100U", "KXHIGHNY", "KXBTCD", "KXBTC", "KXETHD"]
series = sorted(set(series) | set(extra))


def fl(x, d=None):
    try: return float(x)
    except Exception: return d


def check(ev_markets, crt):
    """Return gross (pre-fee) structural edges for one event's open markets."""
    ms = [m for m in ev_markets if m.get("status") == "active"]
    if len(ms) < 2: return {}
    bids = [fl(m.get("yes_bid_dollars"), 0.0) for m in ms]
    asks = [fl(m.get("yes_ask_dollars"), 1.0) or 1.0 for m in ms]  # 0 => no ask
    out = {}
    if crt == "MECNET":
        out["sum_ask"] = sum(asks); out["sum_bid"] = sum(bids)
    elif crt == "DIRECNET":
        lad = [(fl(m.get("floor_strike")), m.get("strike_type"), b, a) for m, b, a in zip(ms, bids, asks)]
        lad = [x for x in lad if x[0] is not None and x[1] in ("greater", "greater_or_equal")]
        lad.sort()
        best, mina = 0.0, 9.0
        for k, b, a in [(x[0], x[2], x[3]) for x in lad]:
            best = max(best, b - mina); mina = min(mina, a)
        out["ladder_gross"] = best
    return out


for rnd in range(ROUNDS):
    t_round = int(time.time()); rows = []; books = {}
    for s in series:
        try:
            d = get_json(f"{BASE}/events", {"series_ticker": s, "status": "open", "with_nested_markets": "true",
                                            "limit": 200})
        except Exception as e:
            print("fail", s, e); continue
        tnow = time.time()
        for e in d.get("events", []):
            crt = e.get("collateral_return_type", ""); ms = e.get("markets", []) or []
            for m in ms:
                rows.append({"t": tnow, "series": s, "event": e["event_ticker"], "crt": crt,
                             "me": e.get("mutually_exclusive"), "ticker": m["ticker"], "status": m.get("status"),
                             "strike_type": m.get("strike_type"), "floor": fl(m.get("floor_strike")),
                             "cap": fl(m.get("cap_strike")), "bid": fl(m.get("yes_bid_dollars")),
                             "ask": fl(m.get("yes_ask_dollars")), "bid_sz": fl(m.get("yes_bid_size_fp")),
                             "ask_sz": fl(m.get("yes_ask_size_fp")), "vol24": fl(m.get("volume_24h_fp")),
                             "close_time": m.get("close_time")})
            c = check(ms, crt)
            flag = (c.get("sum_ask", 9) < 1.0) or (c.get("sum_bid", 0) > 1.0) or (c.get("ladder_gross", 0) > 0)
            if flag and len(books) < 40:
                tk = [m["ticker"] for m in ms if m.get("status") == "active"][:100]
                try:
                    ob = get_json(f"{BASE}/markets/orderbooks", {"tickers": tk})
                    books[e["event_ticker"]] = {"t": time.time(), "check": c, "orderbooks": ob.get("orderbooks", [])}
                except Exception as ex:
                    print("ob fail", e["event_ticker"], ex)
    pd.DataFrame(rows).to_parquet(OUT / f"tob_{t_round}.parquet")
    (OUT / f"books_{t_round}.json").write_text(json.dumps(books))
    print("round", rnd, t_round, len(rows), "flagged", len(books), "took", int(time.time() - t_round), flush=True)
    if SLEEP: time.sleep(SLEEP)
