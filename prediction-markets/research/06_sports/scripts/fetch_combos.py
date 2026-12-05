"""Sample settled sports multivariate ('combo') markets and their trade prints.
Output: data/raw/06_sports/combos.parquet (market-level), combo_trades.parquet
Usage: python fetch_combos.py [max_pages_hist] [max_trade_markets]
"""
import sys, json, random
from pathlib import Path
ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
import pandas as pd, numpy as np
from pm import kalshi
from pm.http import get_json

OUT = ROOT / "data" / "raw" / "06_sports"
SER = ["KXMVESPORTSMULTIGAMEEXTENDED", "KXMVECROSSCATEGORY"]


def main(max_pages=40, max_trade_markets=1500):
    rows = []
    for s in SER:
        n = 0
        for m in kalshi.markets(series_ticker=s, historical=True, cache=True, max_pages=max_pages):
            n += 1
            if float(m.get("volume_fp") or 0) <= 0: continue
            legs = m.get("mve_selected_legs") or []
            rows.append(dict(ticker=m["ticker"], series=s, created=m.get("created_time"), close=m.get("close_time"),
                             result=m.get("result"), last_price=float(m.get("last_price_dollars") or np.nan),
                             volume=float(m.get("volume_fp") or 0), n_legs=len(legs),
                             legs=json.dumps(legs), leg_series=",".join(sorted(set(l["event_ticker"].split("-")[0] for l in legs))),
                             allowed_leg_misses=m.get("allowed_leg_misses"), tier="hist"))
        print(s, "scanned", n, "with volume", sum(1 for r in rows if r["series"] == s), flush=True)
    df = pd.DataFrame(rows).drop_duplicates("ticker")
    df.to_parquet(OUT / "combos.parquet")
    # trades for a random sample of traded combos (prefer those with all legs = game winners)
    random.seed(0)
    gw = df[df.leg_series.str.split(",").map(lambda x: all(v.endswith("GAME") for v in x))]
    samp = list(gw.ticker.sample(min(len(gw), max_trade_markets // 2), random_state=0)) + \
           list(df.ticker.sample(min(len(df), max_trade_markets // 2), random_state=1))
    samp = list(dict.fromkeys(samp))
    tr = []
    for i, tk in enumerate(samp):
        for t in kalshi.trades(ticker=tk, historical=True, cache=True):
            tr.append(dict(ticker=tk, ts=t.get("created_time"), yes_price=float(t.get("yes_price_dollars") or np.nan),
                           count=float(t.get("count_fp") or 0), taker_side=t.get("taker_side"),
                           is_block=t.get("is_block_trade")))
        if i % 200 == 0:
            print("trades", i, len(samp), len(tr), flush=True)
            pd.DataFrame(tr).to_parquet(OUT / "combo_trades.parquet")
    pd.DataFrame(tr).to_parquet(OUT / "combo_trades.parquet")
    print("done", len(tr))


if __name__ == "__main__":
    a = [int(x) for x in sys.argv[1:]]
    main(*a)
