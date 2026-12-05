import sys, json, glob
from pathlib import Path
import numpy as np, pandas as pd
ROOT = Path(__file__).resolve().parents[3]
RAW = ROOT / "data" / "raw" / "06_sports"
RES = Path(__file__).resolve().parents[1] / "results"; RES.mkdir(exist_ok=True)

MLB_HALF_FEE_FROM = pd.Timestamp("2026-08-07T04:59:45Z").timestamp()


def taker_fee(series, p, ts):
    """Kalshi taker fee per contract (no per-order cent rounding: direct-member balances are
    aligned to $0.0001 per docs.kalshi.com/getting_started/fee_rounding)."""
    mult = 0.5 if (series == "KXMLBGAME" and ts >= MLB_HALF_FEE_FROM) else 1.0
    return 0.07 * mult * p * (1 - p)


def load_candles(series):
    fs = sorted(glob.glob(str(RAW / "candles" / series / "*.parquet")))
    if not fs: return pd.DataFrame()
    return pd.concat([pd.read_parquet(f) for f in fs], ignore_index=True)


def boot_ci(x, n=2000, seed=0):
    x = np.asarray(x, float); x = x[~np.isnan(x)]
    if len(x) < 5: return (np.nan, np.nan)
    rng = np.random.default_rng(seed)
    m = rng.choice(x, (n, len(x))).mean(1)
    return tuple(np.percentile(m, [2.5, 97.5]))
