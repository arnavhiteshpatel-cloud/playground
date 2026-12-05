"""PROSPECTIVE collector for the Kalshi Liquidity Incentive Program (no account needed).
Every INTERVAL seconds: snapshot order books of a fixed watch-list of incentivised markets
(batch endpoint, 100/call) and pull new public trade prints for them. Later, replay with
analyze_incentives.side_eval to get TIME-AVERAGED reward share, snapshot validity, and
hypothetical queue-aware fills (a resting order at price P is filled only after traded
volume at P exceeds the displayed size ahead of it when it was placed).
Usage: python lip_monitor.py [n_markets=150] [interval_s=300] [hours=24]
Budget: ~ (n/100 + n) requests per interval -> 150 markets @ 5 min ~= 0.5 req/s.
Output: ROOT/data/raw/08_calibration_mm/lip_monitor/{books,trades}_<ts>.parquet, watchlist.json
"""
import sys, time, json, glob
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(Path(__file__).parent))
import pandas as pd
from pm.http import get_json
from pm import kalshi
B = kalshi.BASE
OUT = ROOT / "data/raw/08_calibration_mm/lip_monitor"; OUT.mkdir(parents=True, exist_ok=True)
N = int(sys.argv[1]) if len(sys.argv) > 1 else 150
INTERVAL = int(sys.argv[2]) if len(sys.argv) > 2 else 300
HOURS = float(sys.argv[3]) if len(sys.argv) > 3 else 24
wl_f = OUT / "watchlist.json"
if wl_f.exists():
    wl = json.load(open(wl_f))
else:
    R = pd.read_parquet(Path(__file__).parent / "out/incentive_sim.parquet")
    R = R[~R.extreme]
    R["roc"] = R.rew_ref_100 / R.cap_ref_100
    # stratified: top ROC half + random half (avoid only chasing outliers)
    top = R.sort_values("roc", ascending=False).drop_duplicates("ticker").head(N // 2).ticker.tolist()
    rest = R[~R.ticker.isin(top)].drop_duplicates("ticker").sample(N - len(top), random_state=0).ticker.tolist()
    wl = top + rest
    json.dump(wl, open(wl_f, "w"))
last_ts = int(time.time()) - INTERVAL
t_end = time.time() + HOURS * 3600
while time.time() < t_end:
    t0 = time.time()
    rows = []
    for i in range(0, len(wl), 100):
        d = get_json(B + "/markets/orderbooks", {"tickers": wl[i:i + 100]})
        for o in d.get("orderbooks", []):
            for side in ("yes", "no"):
                for pr, q in o["orderbook_fp"].get(side + "_dollars", []) or []:
                    rows.append((o["ticker"], side, float(pr), float(q), t0))
    pd.DataFrame(rows, columns=["ticker", "side", "price", "qty", "ts"]).to_parquet(OUT / f"books_{int(t0)}.parquet")
    trs = []
    for tk in wl:
        for tr in kalshi.trades(ticker=tk, min_ts=last_ts, historical=False, max_pages=3):
            trs.append(tr)
    if trs:
        pd.DataFrame(trs).to_parquet(OUT / f"trades_{int(t0)}.parquet")
    last_ts = int(t0)
    print(time.strftime("%H:%M:%S"), "books", len(rows), "trades", len(trs), flush=True)
    time.sleep(max(0, INTERVAL - (time.time() - t0)))
