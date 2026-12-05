"""Map market slug -> event (id/slug) for all active Polymarket US events via public GET /v1/events (paged).
Needed because LIP pools are per event ("Daily (per event)", "$X per game ... pro-rated across all markets within the
event"), not per program. Output: data/raw/audit_C_pmus_lip/event_map.parquet"""
import sys, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT))
import pandas as pd
from pm.http import get_json
OUT = ROOT / "data/raw/audit_C_pmus_lip"
rows, off, lim = [], 0, 100
while off < 40000:
    d = get_json("https://gateway.polymarket.us/v1/events", {"limit": lim, "offset": off, "active": "true", "closed": "false"}, timeout=60)
    ev = d.get("events", [])
    for e in ev:
        for m in e.get("markets") or []:
            rows.append({"slug": m.get("slug"), "event_id": e.get("id"), "event_slug": e.get("slug"),
                         "event_title": e.get("title"), "event_start": e.get("startTime"), "event_category": e.get("category"),
                         "market_closed": m.get("closed"), "sportsMarketType": m.get("sportsMarketType")})
    print(off, len(ev), len(rows), flush=True)
    if len(ev) < lim: break
    off += lim
df = pd.DataFrame(rows).drop_duplicates("slug")
df.to_parquet(OUT / "event_map.parquet"); print("markets", len(df), "events", df.event_id.nunique())
