"""Collect settled 15-minute crypto up/down markets (both Kalshi tiers) -> parquet.
Usage: python c01_markets.py [SERIES ...]"""
import sys, json
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import pandas as pd
from pm import kalshi as k

OUT = ROOT / "data/raw/02_kalshi_crypto"; OUT.mkdir(parents=True, exist_ok=True)
START = "2026-08-01T00:00:00Z"
KEEP = ["ticker", "event_ticker", "open_time", "close_time", "floor_strike", "expiration_value",
        "result", "volume_fp", "settlement_ts", "status", "strike_type", "cap_strike", "rules_primary"]

def collect(series):
    rows = {}
    for hist in (True, False):
        it = k.markets(series_ticker=series, historical=hist, cache=hist,
                       status=None if hist else "settled",
                       **({"min_close_ts": int(k.to_ts(START))} if not hist else {}))
        for m in it:
            if m.get("close_time", "") < START:
                if hist: continue
            rows[m["ticker"]] = {c: m.get(c) for c in KEEP}
        print(series, "hist" if hist else "live", len(rows), flush=True)
    df = pd.DataFrame(rows.values())
    df = df[df.close_time >= START]
    for c in ["open_time", "close_time", "settlement_ts"]:
        df[c] = pd.to_datetime(df[c], utc=True, format="ISO8601")
    df["volume"] = df.volume_fp.astype(float)
    df["series"] = series
    df = df.sort_values("close_time").reset_index(drop=True)
    df.to_parquet(OUT / f"markets_{series}.parquet")
    print(series, len(df), df.close_time.min(), df.close_time.max())

if __name__ == "__main__":
    for s in (sys.argv[1:] or ["KXBTC15M", "KXETH15M", "KXSOL15M", "KXXRP15M"]):
        collect(s)
