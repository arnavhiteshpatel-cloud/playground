"""Snapshot live order books (public, unauthenticated) for
  (a) every market with an ACTIVE Kalshi liquidity incentive program, and
  (b) a random sample of other open, traded, non-combo markets (control group).
Run several times (different hours) to get repeated snapshots.
Output: ROOT/data/raw/08_calibration_mm/orderbooks/ob_<unix>.parquet (one row per price level)
        ROOT/data/raw/08_calibration_mm/orderbooks/mkts_<unix>.parquet (market snapshot fields)
Usage: python sample_orderbooks.py [n_control]
"""
import sys, json, time, random
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import pandas as pd
from concurrent.futures import ThreadPoolExecutor
from pm.http import get_json
from pm import kalshi
B = kalshi.BASE
OUT = ROOT / "data/raw/08_calibration_mm/orderbooks"; OUT.mkdir(parents=True, exist_ok=True)
NCTRL = int(sys.argv[1]) if len(sys.argv) > 1 else 1500
now = int(time.time())

# fresh list of active incentive programs (paginated, limit 10000)
progs, cur = [], None
while True:
    p = {"status": "active", "limit": 10000}
    if cur: p["cursor"] = cur
    d = get_json(B + "/incentive_programs", p)
    progs += d.get("incentive_programs", [])
    cur = d.get("next_cursor")
    if not cur or not d.get("incentive_programs"): break
pd.DataFrame(progs).to_parquet(OUT / f"incentives_active_{now}.parquet")
inc_tk = sorted({x["market_ticker"] for x in progs})
print("active incentive markets", len(inc_tk), flush=True)

# control: open markets from the live tier, random pages
ctrl_file = OUT / "control_tickers.json"
if ctrl_file.exists():
    ctrl = json.load(open(ctrl_file))
else:
    pool = []
    for m in kalshi.markets(status="open", mve_filter="exclude", max_pages=40):
        if float(m.get("volume_24h_fp") or 0) > 0:
            pool.append(m["ticker"])
    random.Random(0).shuffle(pool)
    ctrl = [t for t in pool if t not in set(inc_tk)][:NCTRL]
    json.dump(ctrl, open(ctrl_file, "w"))
print("control", len(ctrl), flush=True)

alltk = [("inc", t) for t in inc_tk] + [("ctrl", t) for t in ctrl]
groups = [alltk[i:i + 100] for i in range(0, len(alltk), 100)]

def ob(g):
    ts = time.time()
    d = get_json(B + "/markets/orderbooks", {"tickers": [t for _, t in g]})
    rows = []
    src = dict((t, s) for s, t in g)
    for o in d.get("orderbooks", []):
        for side in ("yes", "no"):
            for pr, q in o["orderbook_fp"].get(side + "_dollars", []) or []:
                rows.append((o["ticker"], src.get(o["ticker"]), side, float(pr), float(q), ts))
    return rows

def mk(g):
    try:
        d = get_json(B + "/markets", {"tickers": ",".join(t for _, t in g), "limit": 1000}, max_retries=12)
    except Exception as e:
        print("mk err", str(e)[:120], flush=True); return []
    return d.get("markets", [])

rows, mrows = [], []
with ThreadPoolExecutor(3) as ex:
    for r in ex.map(ob, groups): rows += r
df = pd.DataFrame(rows, columns=["ticker", "group", "side", "price", "qty", "ts"])
df.to_parquet(OUT / f"ob_{now}.parquet")
print("orderbooks saved", len(df), flush=True)
if len(sys.argv) > 2 and sys.argv[2] == "skipmeta":
    sys.exit(0)
with ThreadPoolExecutor(3) as ex:
    for r in ex.map(mk, [g[i:i+50] for g in groups for i in (0, 50)]): mrows += r
keep = ["ticker", "event_ticker", "status", "yes_bid_dollars", "yes_ask_dollars", "yes_bid_size_fp", "yes_ask_size_fp",
        "volume_24h_fp", "volume_fp", "open_interest_fp", "liquidity_dollars", "price_level_structure", "close_time", "last_price_dollars"]
m = pd.DataFrame([{k: x.get(k) for k in keep} for x in mrows]); m["snap"] = now
m.to_parquet(OUT / f"mkts_{now}.parquet")
m.to_parquet(OUT / "mkts_static.parquet")
print("saved", len(df), "levels;", len(m), "markets")
