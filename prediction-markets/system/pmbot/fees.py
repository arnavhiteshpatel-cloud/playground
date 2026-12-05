"""Kalshi fee model used by the paper broker and EV calculations.
VERIFY against research/01_platforms/FEES.md before going live; update coefficients
per series via series.fee_type / fee_multiplier (GET /series/{ticker})."""
import math

TAKER_COEF = 0.07
MAKER_COEF = 0.0175


def kalshi_fee(price: float, count: float, maker: bool = False, maker_fees_enabled: bool = False,
               multiplier: float = 1.0, cent_rounding: bool = True) -> float:
    if maker and not maker_fees_enabled:
        return 0.0
    coef = (MAKER_COEF if maker else TAKER_COEF) * multiplier
    raw = coef * count * price * (1.0 - price)
    if cent_rounding:   # conservative: round up to the next cent per order
        return math.ceil(round(raw * 100, 9)) / 100.0
    return raw


def taker_ev_per_contract(model_prob: float, price: float, side: str, count: float = 1.0, **kw) -> float:
    """Expected $ profit per contract of buying YES ('bid') or NO ('ask') at YES-scale price."""
    fee = kalshi_fee(price, count, **kw) / count
    if side == "bid":
        return model_prob - price - fee
    return (1 - model_prob) - (1 - price) - fee
