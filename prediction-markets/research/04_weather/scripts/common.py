import sys, json
from pathlib import Path
ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(Path(__file__).parent))
import pandas as pd, numpy as np
from stations import STATIONS, SERIES_CITY

D = ROOT / "data/raw/04_weather"
OFF = {c: s["std_off"] for c, s in STATIONS.items()}


def fee(p, coef=0.07):
    """Kalshi taker fee per contract (quadratic, multiplier 1). Direct-member balances are
    rounded to $0.0001 (docs.kalshi.com/getting_started/fee_rounding), so per-order cent
    rounding is no longer material; we still round up to 0.0001."""
    return np.ceil(coef * p * (1 - p) * 10000 - 1e-9) / 10000


def load_markets():
    mk = pd.read_parquet(D / "markets.parquet")
    for c in ["open_time", "close_time", "settlement_ts"]:
        mk[c] = pd.to_datetime(mk[c], utc=True, format="ISO8601")
    mk["city"] = mk.series.map(SERIES_CITY)
    mk["kind"] = np.where(mk.series.str.contains("LOW"), "low", "high")
    mk["date"] = pd.to_datetime(mk.event_ticker.str.split("-").str[1], format="%y%b%d", errors="coerce")
    # YES range in integer degrees [lo, hi]
    lo = np.where(mk.strike_type == "greater", mk.floor_strike + 1,
                  np.where(mk.strike_type == "between", mk.floor_strike, -999))
    hi = np.where(mk.strike_type == "less", mk.cap_strike - 1,
                  np.where(mk.strike_type == "between", mk.cap_strike, 999))
    mk["lo"], mk["hi"] = lo, hi
    mk["y"] = (mk.result == "yes").astype(int)
    return mk


def load_candles(period=60):
    fs = sorted((D / f"candles{period}").glob("*.parquet"))
    c = pd.concat([pd.read_parquet(f) for f in fs]) if fs else pd.DataFrame()
    return c


def prob_range(row, lo, hi):
    cdf = json.loads(row["cdf"])
    def le(k):
        i = int(k) - row["k0"]
        if i < 0: return 0.0
        if i >= len(cdf): return 1.0
        return cdf[i]
    return le(hi) - le(lo - 1)
