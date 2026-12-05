"""Time-diverse sample of settled combo markets from the live tier (settled after the
historical cutoff): for each of N days, up to P pages (1000 mkts/page) of markets settled in
that day. Output: data/raw/06_sports/combos_live.parquet"""
import sys, json
from pathlib import Path
ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
import pandas as pd, numpy as np
from pm import kalshi
OUT = ROOT / "data" / "raw" / "06_sports"
SER = ["KXMVESPORTSMULTIGAMEEXTENDED", "KXMVECROSSCATEGORY"]


def main(ndays=12, pages=2):
    days = pd.date_range("2026-10-06", "2026-12-03", periods=ndays).normalize()
    rows = []
    for s in SER:
        for d in days:
            lo = int(d.timestamp()); hi = lo + 86400
            for m in kalshi.markets(series_ticker=s, status="settled", min_settled_ts=lo, max_settled_ts=hi, max_pages=pages):
                legs = m.get("mve_selected_legs") or []
                rows.append(dict(ticker=m["ticker"], series=s, created=m.get("created_time"), close=m.get("close_time"),
                                 result=m.get("result"), last_price=float(m.get("last_price_dollars") or np.nan),
                                 volume=float(m.get("volume_fp") or 0), n_legs=len(legs), legs=json.dumps(legs),
                                 leg_series=",".join(sorted(set(l["event_ticker"].split("-")[0] for l in legs))),
                                 allowed_leg_misses=m.get("allowed_leg_misses"), tier="live", sample_day=str(d.date())))
            print(s, d.date(), len(rows), flush=True)
    df = pd.DataFrame(rows).drop_duplicates("ticker")
    df.to_parquet(OUT / "combos_live.parquet")


if __name__ == "__main__":
    main(*[int(x) for x in sys.argv[1:]])
