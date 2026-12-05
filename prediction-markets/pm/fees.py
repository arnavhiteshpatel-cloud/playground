"""Fee models. VERIFY AGAINST CURRENT PRIMARY SOURCES (see research/01_platforms).

Kalshi (fee schedule as last known; series carry fee_type & fee_multiplier):
  taker fee per order = ceil_to_cent( 0.07 * C * P * (1-P) )      (fee_type 'quadratic')
  maker fee (only on series with fee_type 'quadratic_with_maker_fees')
                      = ceil_to_cent( 0.0175 * C * P * (1-P) )
  where C = contracts, P = price in dollars. Some series (e.g. S&P/Nasdaq index
  markets) historically used a 0.035 taker coefficient. fee_multiplier scales it.
Rounding up to the next cent is applied per order (not per contract), so small
orders pay proportionally more.
"""
import math


def kalshi_fee(price: float, contracts: float, maker: bool = False,
               coef_taker: float = 0.07, coef_maker: float = 0.0175,
               multiplier: float = 1.0, maker_fees_enabled: bool = False) -> float:
    if maker and not maker_fees_enabled:
        return 0.0
    coef = (coef_maker if maker else coef_taker) * multiplier
    raw = coef * contracts * price * (1.0 - price)
    return math.ceil(round(raw * 100, 9)) / 100.0


def kalshi_fee_per_contract_approx(price: float, maker: bool = False, **kw) -> float:
    """Fee per contract ignoring per-order cent rounding (good for large orders)."""
    coef = (kw.get('coef_maker', 0.0175) if maker else kw.get('coef_taker', 0.07)) * kw.get('multiplier', 1.0)
    return coef * price * (1 - price)


# NOTE (coordinator, 2026-12-05): per docs.kalshi.com/getting_started/fee_rounding.md, direct
# members' balances are aligned to $0.0001 (not $0.01); rounding residue is accumulated per order
# and rebated. kalshi_fee() above rounds to the cent and therefore OVERSTATES fees on small orders.
# Prefer kalshi_fee_direct() for direct (kalshi.com) accounts.
def kalshi_fee_direct(price: float, contracts: float, maker: bool = False, coef_taker: float = 0.07,
                      coef_maker: float = 0.0175, multiplier: float = 1.0,
                      maker_fees_enabled: bool = False) -> float:
    if maker and not maker_fees_enabled:
        return 0.0
    raw = (coef_maker if maker else coef_taker) * multiplier * contracts * price * (1.0 - price)
    return math.ceil(round(raw / 0.0001, 9)) * 0.0001
