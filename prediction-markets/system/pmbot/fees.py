"""Kalshi fee model used by the paper broker and EV calculations.
VERIFY against research/01_platforms/FEES.md before going live; update coefficients
per series via series.fee_type / fee_multiplier (GET /series/{ticker})."""
import math

TAKER_COEF = 0.07
MAKER_COEF = 0.0175


def kalshi_fee(price: float, count: float, maker: bool = False, maker_fees_enabled: bool = False,
               multiplier: float = 1.0, precision: float = 0.0001) -> float:
    """Fee for one order. Per docs.kalshi.com/getting_started/fee_rounding (2026-12):
    trade fee is rounded up to $0.000001 and the balance change is aligned to the
    member's precision — $0.0001 for direct members (account opened on kalshi.com),
    $0.01 for FCM/non-direct members. Rounding residue accumulates per order and is
    rebated, so per-order fee ~= ceil(raw / precision) * precision (slightly conservative)."""
    if maker and not maker_fees_enabled:
        return 0.0
    coef = (MAKER_COEF if maker else TAKER_COEF) * multiplier
    raw = coef * count * price * (1.0 - price)
    if precision:
        return math.ceil(round(raw / precision, 9)) * precision
    return raw


def taker_ev_per_contract(model_prob: float, price: float, side: str, count: float = 1.0, **kw) -> float:
    """Expected $ profit per contract of buying YES ('bid') or NO ('ask') at YES-scale price."""
    fee = kalshi_fee(price, count, **kw) / count
    if side == "bid":
        return model_prob - price - fee
    return (1 - model_prob) - (1 - price) - fee
