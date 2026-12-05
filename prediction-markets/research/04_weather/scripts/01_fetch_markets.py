"""Fetch all settled Kalshi markets (both tiers) for US daily temperature series.
Output: data/raw/04_weather/markets.parquet
"""
import sys, json
from pathlib import Path
ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
import pandas as pd
from pm import kalshi

OUT = ROOT / "data/raw/04_weather"; OUT.mkdir(parents=True, exist_ok=True)
SERIES = """KXHIGHLAX KXHIGHNY KXHIGHMIA KXHIGHCHI KXHIGHTSFO KXHIGHAUS KXHIGHPHIL KXHIGHDEN KXHIGHTPHX
KXHIGHTDAL KXHIGHTSEA KXHIGHTMIN KXHIGHTHOU KXHIGHTBOS KXHIGHTDC KXHIGHTSATX KXHIGHTNOLA KXHIGHTSDF
KXHIGHTSAN KXHIGHTTTN KXLOWTNYC KXLOWTDEN KXLOWTAUS KXLOWTMIA KXLOWTCHI KXLOWTPHIL KXLOWTPHX KXLOWTDAL
KXLOWTMIN KXLOWTDC KXLOWTHOU KXLOWTSFO KXLOWTNOLA KXLOWTSEA KXLOWTSDF KXLOWTSAN KXLOWTBOS KXLOWTSATX KXLOWTTTN""".split()
KEEP = ["ticker", "event_ticker", "title", "strike_type", "floor_strike", "cap_strike", "open_time",
        "close_time", "expected_expiration_time", "settlement_ts", "result", "expiration_value",
        "volume_fp", "open_interest_fp", "rules_primary", "status", "last_price_dollars"]
rows = []
for s in SERIES:
    ms = kalshi.all_settled_markets(s)
    for m in ms:
        r = {k: m.get(k) for k in KEEP}
        r["series"] = s
        rows.append(r)
    print(s, len(ms), flush=True)
df = pd.DataFrame(rows)
for c in ["floor_strike", "cap_strike", "volume_fp", "open_interest_fp", "expiration_value", "last_price_dollars"]:
    df[c] = pd.to_numeric(df[c], errors="coerce")
df.to_parquet(OUT / "markets.parquet", index=False)
print(len(df))
