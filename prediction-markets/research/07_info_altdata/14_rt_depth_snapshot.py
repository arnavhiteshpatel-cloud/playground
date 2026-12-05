"""Prospective capacity check for the RT tail rule: snapshot the live order books of all
open KXRT markets and measure how many contracts are available at 'premium' prices
(YES ask in [0.85, 0.97] or NO ask (=1-YES bid) in [0.85, 0.97]) and the gross premium
(1-price) on that depth. Snapshot saved with a timestamp so repeated runs build a panel."""
import sys, json, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import pandas as pd
import pm.kalshi as k
RAW = ROOT / "data/raw/07_info_altdata"; (RAW / "rt_books").mkdir(exist_ok=True)
now = pd.Timestamp.now(tz="UTC")
ms = list(k.markets(series_ticker="KXRT", status="open"))
rows = []
for m in ms:
    ob = k.orderbook(m["ticker"]).get("orderbook_fp", {})
    yb = [(float(p), float(q)) for p, q in (ob.get("yes_dollars") or [])]   # YES bids
    nb = [(float(p), float(q)) for p, q in (ob.get("no_dollars") or [])]    # NO bids
    # buying YES lifts NO bids: YES ask price = 1 - no_bid
    yes_asks = [(round(1 - p, 4), q) for p, q in nb]
    no_asks = [(round(1 - p, 4), q) for p, q in yb]
    for side, book in (("YES", yes_asks), ("NO", no_asks)):
        best = min([p for p, _ in book], default=None)
        # rule: only buy the side whose BEST ask is already >= 0.85 (near-certain side)
        prem = [(p, q) for p, q in book if best is not None and best >= 0.85 and p <= 0.97]
        rows.append({"snap": now, "ticker": m["ticker"], "event": m["event_ticker"], "close": m["close_time"],
                     "side": side, "best_ask": min([p for p, _ in book], default=None),
                     "ctr_premium": sum(q for _, q in prem), "gross_premium": sum(q * (1 - p) for p, q in prem)})
    (RAW / "rt_books" / f"{m['ticker']}_{now.strftime('%Y%m%dT%H%M')}.json").write_text(json.dumps(ob))
d = pd.DataFrame(rows)
d["hours_to_close"] = (pd.to_datetime(d.close, utc=True) - now).dt.total_seconds() / 3600
d.to_parquet(RAW / f"rt_depth_{now.strftime('%Y%m%dT%H%M')}.parquet")
pd.set_option("display.width", 200)
e = d.groupby("event").agg(h=("hours_to_close", "min"), ctr=("ctr_premium", "sum"), gross=("gross_premium", "sum")).sort_values("h")
print(e.round(1).to_string())
print("NOTE: premium depth != edge; the rule only wins if those strikes are truly near-certain.")
