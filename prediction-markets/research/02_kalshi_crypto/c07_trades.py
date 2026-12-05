"""Fetch all trade prints (ms timestamps, taker side) for a sample of settled 15-min markets.
~90k prints / ~90 requests per BTC market, so keep the sample small.
Usage: python c07_trades.py SERIES N_MARKETS START END   (sample evenly spaced, distinct hours)"""
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import numpy as np, pandas as pd
from pm import kalshi as k
RAW = ROOT / "data/raw/02_kalshi_crypto"
OUT = RAW / "trades"; OUT.mkdir(parents=True, exist_ok=True)

def main(series, n, start, end):
    mk = pd.read_parquet(RAW / f"markets_{series}.parquet")
    mk = mk[(mk.close_time >= start) & (mk.close_time < end)].reset_index(drop=True)
    pick = mk.iloc[np.linspace(0, len(mk) - 1, n).round().astype(int) + 0]
    for tk in pick.ticker:
        f = OUT / f"{tk}.parquet"
        if f.exists(): continue
        hist = None  # both tiers
        tr = list(k.trades(ticker=tk, historical=hist, limit=1000, cache=False))
        d = pd.DataFrame(tr)
        d["t"] = pd.to_datetime(d.created_time, format="ISO8601", utc=True)
        d["yes_px"] = d.yes_price_dollars.astype(float); d["n"] = d.count_fp.astype(float)
        d[["ticker", "t", "yes_px", "n", "taker_side", "is_block_trade"]].to_parquet(f)
        print(tk, len(d), flush=True)

if __name__ == "__main__":
    main(sys.argv[1], int(sys.argv[2]), sys.argv[3], sys.argv[4])
