"""Verified fee models (Research Team 01, verified 2026-12-05 against primary sources).

See research/01_platforms/FEES.md for citations and open questions. Prefer this module
over pm/fees.py, whose Kalshi model (ceil-to-cent per order) is OUT OF DATE for direct
Kalshi members (balances now aligned to $0.0001; see docs.kalshi.com fee_rounding).

All prices are in dollars per contract (0 < p < 1); contracts may be fractional (0.01 granularity).
Return values are positive dollar costs (fees) or positive rebates.
"""
from __future__ import annotations
import math
from decimal import Decimal, ROUND_HALF_EVEN, ROUND_CEILING, ROUND_FLOOR, ROUND_HALF_UP

# --------------------------------------------------------------------------------------
# Kalshi (KalshiEX LLC, CFTC DCM)
# --------------------------------------------------------------------------------------
# General taker coefficient 0.07 — confirmed in Kalshi's 2026-10-14 CFTC filing
# "Event Contracts Taker Rebate Program" (Base Taker Fee at $0.50 = 0.07*0.5*0.5 = $0.0175).
# Series fee_type semantics (docs.kalshi.com GetSeries, FeeType):
#   'quadratic'                        -> taker only, makers pay 0
#   'quadratic_with_maker_fees'        -> makers pay 0.25 x the taker formula (0.0175 coefficient)
#   'quadratic_with_combo_maker_fees'  -> makers pay 0.5 x the taker formula (0.035)
#   'flat'                             -> "Specific Trading Fees Table" of the PDF (no series used it
#                                         on 2026-12-05; not modelled -> raises)
# fee_multiplier (series, or event-level override) scales the whole fee (0.0, 0.5, 1.0 observed).
KALSHI_TAKER_COEF = 0.07
KALSHI_MAKER_SHARE = {"quadratic": 0.0, "quadratic_with_maker_fees": 0.25,
                      "quadratic_with_combo_maker_fees": 0.5}


def _d(x) -> Decimal:
    return Decimal(repr(x)) if isinstance(x, float) else Decimal(x)


def kalshi_model_fee(price: float, contracts: float, maker: bool = False,
                     fee_type: str = "quadratic", multiplier: float = 1.0) -> float:
    """Unrounded model fee for one order (sum over fills ~ one equivalent fill)."""
    if fee_type not in KALSHI_MAKER_SHARE:
        raise ValueError(f"fee_type {fee_type!r} not modelled (flat table unverified)")
    share = KALSHI_MAKER_SHARE[fee_type] if maker else 1.0
    return KALSHI_TAKER_COEF * share * multiplier * contracts * price * (1.0 - price)


def kalshi_fee(price: float, contracts: float, maker: bool = False,
               fee_type: str = "quadratic", multiplier: float = 1.0,
               direct_member: bool = True, side: str = "buy") -> float:
    """Net fee actually debited for an order on Kalshi (docs.kalshi.com/getting_started/fee_rounding).

    trade_fee = ceil to $0.000001 of the model fee; the balance change (revenue - trade_fee) is
    floored to the member's precision grid ($0.0001 direct members, $0.01 FCM/non-direct, e.g. via
    Robinhood/Webull), the difference is a 'rounding fee'; a per-order accumulator rebates
    overpayment so multi-fill orders converge to the single-fill cost. We model the order as one fill.
    side: 'buy' (cash out) or 'sell' (cash in) -- only matters when notional is off the grid.
    """
    if fee_type not in KALSHI_MAKER_SHARE:
        raise ValueError(f"fee_type {fee_type!r} not modelled (flat table unverified)")
    share = _d(KALSHI_MAKER_SHARE[fee_type]) if maker else Decimal(1)
    # exact decimal arithmetic (float 0.07*100*0.25 = 1.7500000000000002 would ceil to 1.7501)
    model = _d(KALSHI_TAKER_COEF) * share * _d(multiplier) * _d(contracts) * _d(price) * (1 - _d(price))
    trade_fee = model.quantize(Decimal("0.000001"), rounding=ROUND_CEILING)
    prec = Decimal("0.0001") if direct_member else Decimal("0.01")
    notional = _d(price) * _d(contracts)
    revenue = -notional if side == "buy" else notional
    gross = revenue - trade_fee
    aligned = (gross / prec).to_integral_value(rounding=ROUND_FLOOR) * prec
    rounding_fee = gross - aligned
    return float(trade_fee + rounding_fee)


def kalshi_fee_legacy_cent(price: float, contracts: float, maker: bool = False,
                           fee_type: str = "quadratic", multiplier: float = 1.0) -> float:
    """Old published rule 'round up to the next cent' per order (= what pm/fees.py does).
    Upper bound / conservative; still the effective rule for FCM members when notional is whole-cent."""
    raw = kalshi_model_fee(price, contracts, maker, fee_type, multiplier)
    return math.ceil(round(raw * 100, 9)) / 100.0


def kalshi_fee_for_series(series: dict, price: float, contracts: float, maker: bool = False, **kw) -> float:
    """series: a /series/{ticker} object (fee_type, fee_multiplier). Event-level overrides
    (GET /events/fee_changes) are NOT applied here -- check them for the event you trade."""
    return kalshi_fee(price, contracts, maker, series.get("fee_type", "quadratic"),
                      float(series.get("fee_multiplier", 1.0)), **kw)


# Kalshi interest: 3.50% APY on cash + positions (help.kalshi.com/en/articles/13823847-apy-on-kalshi),
# requires >= $250 average monthly balance; variable.
KALSHI_APY = 0.035


# --------------------------------------------------------------------------------------
# Polymarket international (crypto; US persons are CLOSE-ONLY -> not usable, kept for reference)
# --------------------------------------------------------------------------------------
POLY_INTL_FEE_RATE = {
    "crypto_btc_5m_15m": 0.05, "crypto_other": 0.01, "sports": 0.05, "finance": 0.05,
    "tech": 0.05, "politics_elections": 0.05, "politics_other": 0.01, "economics": 0.01,
    "culture": 0.01, "weather": 0.01, "mentions": 0.01, "geopolitics": 0.0,
    "combos": 0.05, "other": 0.05,
}


def polymarket_intl_fee(price: float, shares: float, fee_rate: float | None = None,
                        category: str | None = None, maker: bool = False) -> float:
    """docs.polymarket.com/trading/fees.md: fee = C * feeRate * p * (1-p), takers only,
    rounded to 5 decimals (min 0.00001). Makers never pay."""
    if maker:
        return 0.0
    r = fee_rate if fee_rate is not None else POLY_INTL_FEE_RATE[category]
    fee = _d(shares) * _d(r) * _d(price) * (1 - _d(price))
    return float(fee.quantize(Decimal("0.00001"), rounding=ROUND_HALF_UP))


# --------------------------------------------------------------------------------------
# Polymarket US (QCX LLC d/b/a Polymarket US, CFTC DCM+DCO) -- docs.polymarket.us/fees.md
# --------------------------------------------------------------------------------------
PMUS_TAKER_THETA_APP = [(10_000, 0.11), (50_000, 0.10), (250_000, 0.09), (float("inf"), 0.0695)]
PMUS_TAKER_THETA_API = 0.0695            # flat for all API takers (no volume minimum)
PMUS_API_TAKER_REBATE = 0.70             # 70% of API taker fees rebated daily, through 2026-12-31
PMUS_MAKER_REBATE_THETA = [(10_000_000, 0.0), (50_000_000, 0.0035), (200_000_000, 0.0070),
                           (float("inf"), 0.0104)]  # by qualifying 30d maker $ volume
PMUS_DEPOSIT_FEE = {"card": 0.02, "paypal": 0.02, "cashapp": 0.02, "stablecoin": 0.0005, "ach": 0.0}


def _bankers_cent(x: Decimal) -> Decimal:
    return x.quantize(Decimal("0.01"), rounding=ROUND_HALF_EVEN)


def pmus_taker_theta(channel: str = "api", trailing_30d_taker_volume: float = 0.0) -> float:
    if channel == "api":
        return PMUS_TAKER_THETA_API
    for lim, th in PMUS_TAKER_THETA_APP:
        if trailing_30d_taker_volume < lim:
            return th
    return PMUS_TAKER_THETA_APP[-1][1]


def polymarket_us_fee(price: float, contracts: float, maker: bool = False, channel: str = "api",
                      trailing_30d_taker_volume: float = 0.0, trailing_30d_maker_volume: float = 0.0,
                      apply_api_rebate: bool = True) -> float:
    """Net fee (positive) or rebate (negative) for one fill on a standard (non-combo) market.
    Fee = theta * C * p * (1-p), banker's-rounded to the cent per fill (order total capped at the
    banker's rounding of the cumulative exact fee). API takers: theta 0.0695 and 70% of the fee
    rebated (paid daily, so cash is debited first) through 2026-12-31."""
    base = _d(contracts) * _d(price) * (1 - _d(price))
    if maker:
        th = 0.0
        for lim, t in PMUS_MAKER_REBATE_THETA:
            if trailing_30d_maker_volume < lim:
                th = t; break
        return -float(_bankers_cent(_d(th) * base))
    th = pmus_taker_theta(channel, trailing_30d_taker_volume)
    fee = _bankers_cent(_d(th) * base)
    if channel == "api" and apply_api_rebate:
        fee = fee * (1 - _d(PMUS_API_TAKER_REBATE))
    return float(fee)


def polymarket_us_combo_fee(price: float, contracts: float, maker: bool = False,
                            theta: float = PMUS_TAKER_THETA_API) -> float:
    """Combo: maker pays 0.03*C*p*(1-p); taker pays C*p*[theta*(1-p) + 0.06*(1-p)^4] (pre-rebate)."""
    p, c = _d(price), _d(contracts)
    if maker:
        return float(_bankers_cent(Decimal("0.03") * c * p * (1 - p)))
    return float(_bankers_cent(c * p * (_d(theta) * (1 - p) + Decimal("0.06") * (1 - p) ** 4)))


# --------------------------------------------------------------------------------------
# Interactive Brokers / ForecastEx (interactivebrokers.com/en/pricing/commissions-events.php)
# --------------------------------------------------------------------------------------
def ibkr_forecastex_fee(contracts: float) -> float:
    """USD 0.00 commission + USD 0.01/contract exchange fee, each side, any price."""
    return 0.01 * contracts


def ibkr_kalshi_fee(contracts: float) -> float:
    """Kalshi contracts via IBKR: USD 0.01 commission + USD 0.01 exchange fee per contract."""
    return 0.02 * contracts


FORECASTEX_COUPON_APY = 0.0338   # forecasttrader.interactivebrokers.com, on position market value


if __name__ == "__main__":
    # sanity examples (compare with FEES.md tables)
    print("Kalshi 1 @0.50 taker direct:", kalshi_fee(0.5, 1))                    # 0.0175
    print("Kalshi 1 @0.50 taker FCM   :", kalshi_fee(0.5, 1, direct_member=False))  # 0.02
    print("Kalshi legacy ceil-cent    :", kalshi_fee_legacy_cent(0.5, 1))        # 0.02
    print("Kalshi 100 @0.50 taker     :", kalshi_fee(0.5, 100))                  # 1.75
    print("Kalshi 100 @0.50 maker mf  :", kalshi_fee(0.5, 100, True, 'quadratic_with_maker_fees'))  # 0.4375
    print("Kalshi doc example FCM 1@0.055:", kalshi_fee(0.055, 1, direct_member=False))  # 0.005
    print("PM intl 100 @0.50 sports   :", polymarket_intl_fee(0.5, 100, category='sports'))  # 1.25
    print("PM US 100 @0.50 API net    :", polymarket_us_fee(0.5, 100))           # 1.74*0.3=0.522
    print("PM US 100 @0.50 app tier1  :", polymarket_us_fee(0.5, 100, channel='app'))  # 2.75
    print("PM US combo 100@0.25 taker :", polymarket_us_combo_fee(0.25, 100))    # 1.78
