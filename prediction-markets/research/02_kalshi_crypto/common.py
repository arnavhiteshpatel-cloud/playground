"""Shared helpers for team 02 (Kalshi short-duration crypto)."""
import glob, math
from pathlib import Path
import numpy as np, pandas as pd

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data/raw/02_kalshi_crypto"
DER = RAW / "derived"; DER.mkdir(parents=True, exist_ok=True)
SYM = {"KXBTC15M": "BTCUSDT", "KXETH15M": "ETHUSDT", "KXSOL15M": "SOLUSDT", "KXXRP15M": "XRPUSDT"}
EPOCH = pd.Timestamp("1970-01-01", tz="UTC")


def ts(series):
    return ((series - EPOCH).dt.total_seconds()).astype(np.int64)


def load_1s(sym):
    """Contiguous per-second arrays (t0, close, volume) of Binance 1s klines; kline with open
    time t is complete (known) at t+1. Gaps are forward filled (volume 0)."""
    fs = sorted(glob.glob(str(RAW / f"binance1s/{sym}_*.parquet")))
    b = pd.concat([pd.read_parquet(f) for f in fs]).drop_duplicates("t").set_index("t").sort_index()
    t0, t1 = int(b.index[0]), int(b.index[-1])
    idx = np.arange(t0, t1 + 1)
    c = b.close.reindex(idx).ffill().values
    v = b.vol.reindex(idx).fillna(0).values.astype(np.float64)
    return t0, c, v


def kalshi_taker_fee(price, contracts=1.0, coef=0.07, mult=1.0, grid=0.0001):
    """Kalshi taker fee for one order: coef*mult*C*P*(1-P) (series fee_type 'quadratic',
    fee_multiplier 1 per /series API, 2026-12-05). Per docs.kalshi.com/getting_started/fee_rounding
    the fee is ceil'd to $0.000001 and balances are aligned to $0.0001 for direct members;
    we conservatively round the order's fee UP to `grid` (use grid=0.01 for old per-cent rule)."""
    raw = coef * mult * contracts * price * (1 - price)
    return np.ceil(np.round(raw / grid, 9)) * grid
