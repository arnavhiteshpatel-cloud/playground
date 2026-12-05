"""Fetch up to 7 days of ~1-minute book-derived BBO (public GET /v1/price-history, custom 24h ranges, fidelity=1) for the
LIP candidate markets, to measure fill frequency / markouts over a longer window than the 2-h shadow collector.
longPrice = YES best ask, shortPrice = 1 - YES best bid (docs). Output: data/raw/audit_C_pmus_lip/bbo_1m.parquet"""
import sys, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT))
import pandas as pd
from pm.http import get_json
AR = ROOT / "data/raw/audit_C_pmus_lip"
DAYS = int(sys.argv[1]) if len(sys.argv) > 1 else 7
r = pd.read_csv(Path(__file__).parent / "out/rescore_markets.csv")
top = (r[(r.q == 200) & (r["mode"] == "A")].groupby("slug").reward_per_day.max().sort_values(ascending=False))
slugs = list(top[top > 0.15].index)
print(len(slugs), "markets", flush=True)
now = int(time.time()) // 60 * 60
rows = []
for s in slugs:
    for d in range(DAYS):
        a, b = now - (d + 1) * 86400, now - d * 86400
        try:
            h = get_json("https://gateway.polymarket.us/v1/price-history",
                         {"symbol": s, "timestamp.startTimestamp": a, "timestamp.endTimestamp": b, "fidelity": 1}, timeout=30).get("history", [])
        except Exception as e:
            print("fail", s, d, str(e)[:80], flush=True); h = []
        rows += [{"slug": s, **x} for x in h]
        if not h: break
    print(s, sum(1 for x in rows if x["slug"] == s), flush=True)
df = pd.DataFrame(rows).drop_duplicates(["slug", "timestamp"]).sort_values(["slug", "timestamp"])
df.to_parquet(AR / "bbo_1m.parquet"); print("rows", len(df))
