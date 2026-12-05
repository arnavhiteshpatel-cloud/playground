"""Polymarket US liquidity-incentive census (public gateway API, no auth).
Pulls all active incentive programs (GET gateway.polymarket.us/v1/incentives) and
snapshots order books for a random sample of incentivized markets
(GET /v1/markets/{slug}/book) to estimate what a small resting order would score.
Output: ROOT/data/raw/08_calibration_mm/polyus/{programs,books}_<unix>.parquet
"""
import sys, time, random, json
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import pandas as pd
from pm.http import get_json
G = "https://gateway.polymarket.us"
OUT = ROOT / "data/raw/08_calibration_mm/polyus"; OUT.mkdir(parents=True, exist_ok=True)
NB = int(sys.argv[1]) if len(sys.argv) > 1 else 250
now = int(time.time())
rows, tok = [], None
while True:
    p = {"page_size": 500, "statuses": "active"}
    if tok: p["page_token"] = tok
    d = get_json(G + "/v1/incentives", p)
    for m in d.get("programs", []):
        for tp in m.get("timePeriods", []):
            rows.append({"slug": m["marketSlug"], "category": m.get("category"), "subcategory": m.get("subcategory"),
                         "instrumentState": m.get("instrumentState"), "eventStartTime": m.get("eventStartTime"), **tp})
    tok = d.get("nextPageToken")
    if not tok or not d.get("programs"): break
pr = pd.DataFrame(rows)
pr.to_parquet(OUT / f"programs_{now}.parquet")
print("programs", len(pr), "markets", pr.slug.nunique(), flush=True)
liq = pr[(pr.programType == "liquidityProgram") & (pr.status == "active")]
slugs = sorted(liq.slug.unique()); random.Random(0).shuffle(slugs)
brows = []
for s in slugs[:NB]:
    try:
        b = get_json(f"{G}/v1/markets/{s}/book").get("marketData", {})
    except Exception as e:
        print("err", s, str(e)[:100]); continue
    ts = time.time()
    for side, key in (("bid", "bids"), ("offer", "offers")):
        for lv in b.get(key, []) or []:
            brows.append((s, side, float(lv["px"]["value"]), float(lv["qty"]), ts, b.get("state")))
pd.DataFrame(brows, columns=["slug", "side", "price", "qty", "ts", "state"]).to_parquet(OUT / f"books_{now}.parquet")
print("books saved", len(brows))
