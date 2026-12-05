"""Shared helpers for Team 03 (cross-platform arbitrage).

All HTTP goes through pm.http (global, cross-process rate limiter).
Polymarket US public gateway (https://gateway.polymarket.us, no auth needed for
market data; documented Retail API limit 25 req/s per IP, docs.polymarket.us/api-reference/rate-limits)
is not in pm.http.HOST_RATES; we set a conservative 5 req/s for it at runtime
(only this team uses that host).

Fee models (verified 2026-12-05, see REPORT.md for citations):
  Kalshi taker   = 0.07  * C * p * (1-p)  (series fee_multiplier applies); rounding: per-fill
                   ceil to $0.000001 then balance aligned to $0.0001 for direct members
                   (docs.kalshi.com/getting_started/fee_rounding). We ceil to $0.0001.
  Kalshi maker   = 0.0175* C * p * (1-p) only on series with fee_type quadratic_with_maker_fees.
  Polymarket US  = Theta * C * p * (1-p), banker's rounding to $0.01 per order (docs.polymarket.us/fees)
                   Theta: app Tier1 0.11 (trailing-30d taker vol < $10k); API flat 0.0695 with a 70%
                   taker rebate through 2026-12-31 (effective 0.02085). Makers pay 0.
  Polymarket intl = feeRate * C * p * (1-p); crypto 5m/15m BTC up/down 0.05 (docs.polymarket.com/trading/fees).
"""
from __future__ import annotations
import math, sys, time
from decimal import Decimal, ROUND_HALF_EVEN
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from pm import http  # noqa: E402

http.HOST_RATES.setdefault("gateway.polymarket.us", 5.0)
http.HOST_RATES.setdefault("www.predictit.org", 0.5)

KALSHI = "https://api.elections.kalshi.com/trade-api/v2"
PMUS = "https://gateway.polymarket.us"
RAW = ROOT / "data" / "raw" / "03_cross_platform"
RAW.mkdir(parents=True, exist_ok=True)

# ---------------------------------------------------------------- fees
PMUS_THETA = {"app_tier1": 0.11, "api_promo": 0.0695 * 0.30, "api_list": 0.0695}


def kalshi_taker_fee(p: float, c: float, mult: float = 1.0) -> float:
    raw = 0.07 * mult * c * p * (1 - p)
    return math.ceil(round(raw * 1e4, 6)) / 1e4


def pmus_taker_fee(p: float, c: float, theta: float) -> float:
    raw = Decimal(repr(theta * c * p * (1 - p)))
    return float(raw.quantize(Decimal("0.01"), rounding=ROUND_HALF_EVEN))


def poly_intl_taker_fee(p: float, c: float, rate: float) -> float:
    return round(rate * c * p * (1 - p), 5)


# ---------------------------------------------------------------- Polymarket US
def pmus_markets(**params) -> list[dict]:
    out, off = [], 0
    while True:
        p = {"limit": 500, "offset": off, **params}
        ms = http.get_json(f"{PMUS}/v1/markets", p).get("markets", [])
        out += ms
        if len(ms) < 500:
            return out
        off += 500


def pmus_book(slug: str) -> dict | None:
    try:
        return http.get_json(f"{PMUS}/v1/markets/{slug}/book", max_retries=3).get("marketData")
    except Exception:
        return None


def pmus_book_ts(book: dict) -> float | None:
    """Snapshot time of a PM-US REST book. The gateway sits behind Cloudflare with
    Cache-Control max-age=30, so a book can be up to ~30 s old; transactTime is its generation time."""
    t = (book or {}).get("transactTime")
    if not t: return None
    t = t.rstrip("Z")
    main, _, frac = t.partition(".")
    from datetime import datetime, timezone
    return datetime.fromisoformat(main).replace(tzinfo=timezone.utc).timestamp() + (float("0." + frac) if frac else 0.0)


def pmus_levels(book: dict) -> tuple[list, list]:
    """Return (bids, asks) for the LONG (Yes) side as [(price, qty)], best first."""
    bids = [(float(x["px"]["value"]), float(x["qty"])) for x in book.get("bids", []) or []]
    asks = [(float(x["px"]["value"]), float(x["qty"])) for x in book.get("offers", []) or []]
    bids.sort(key=lambda t: -t[0]); asks.sort(key=lambda t: t[0])
    return bids, asks


# ---------------------------------------------------------------- Kalshi
def kalshi_orderbooks(tickers: list[str]) -> dict[str, dict]:
    out = {}
    for i in range(0, len(tickers), 100):
        chunk = tickers[i:i + 100]
        d = http.get_json(f"{KALSHI}/markets/orderbooks", {"tickers": chunk})
        for ob in d.get("orderbooks", []):
            out[ob["ticker"]] = ob.get("orderbook_fp") or {}
    return out


def kalshi_levels(ob: dict) -> tuple[list, list]:
    """Return (yes_bids, yes_asks) as [(price, qty)] best first. yes ask = 1 - no bid."""
    yb = [(float(p), float(q)) for p, q in (ob.get("yes_dollars") or [])]
    nb = [(float(p), float(q)) for p, q in (ob.get("no_dollars") or [])]
    yb.sort(key=lambda t: -t[0])
    ya = sorted([(round(1 - p, 6), q) for p, q in nb], key=lambda t: t[0])
    return yb, ya


def kalshi_open_markets(series: str, **kw) -> list[dict]:
    out, cur = [], None
    while True:
        p = {"series_ticker": series, "status": "open", "limit": 1000, **kw}
        if cur: p["cursor"] = cur
        d = http.get_json(f"{KALSHI}/markets", p)
        out += d.get("markets", [])
        cur = d.get("cursor")
        if not cur or not d.get("markets"):
            return out


# ---------------------------------------------------------------- arbitrage math
def walk_arb(asks_a: list, asks_b: list, fee_a, fee_b, max_contracts: float = 1e9):
    """Buy outcome X on venue A (asks_a) and complementary outcome on venue B (asks_b).
    asks_*: [(price, qty)] ascending.  fee_*: f(price, contracts) -> $ fee.
    Greedy level walk; a marginal chunk is taken only if its net edge (1 - pa - pb - fees) > 0.
    Returns dict(top_gross, top_net_per_contract, contracts, cost, fees, net_profit)."""
    res = {"top_gross": None, "top_net": None, "contracts": 0.0, "cost": 0.0, "fees": 0.0, "net": 0.0}
    if not asks_a or not asks_b:
        return res
    pa0, pb0 = asks_a[0][0], asks_b[0][0]
    res["top_gross"] = round(1 - pa0 - pb0, 6)
    res["top_net"] = round(1 - pa0 - pb0 - fee_a(pa0, 100) / 100 - fee_b(pb0, 100) / 100, 6)
    ia = ib = 0
    qa, qb = asks_a[0][1], asks_b[0][1]
    fills_a, fills_b = {}, {}
    total = 0.0
    while ia < len(asks_a) and ib < len(asks_b) and total < max_contracts:
        pa, pb = asks_a[ia][0], asks_b[ib][0]
        # marginal per-contract net using un-rounded fee rates
        marg = 1 - pa - pb - fee_a(pa, 1e6) / 1e6 - fee_b(pb, 1e6) / 1e6
        if marg <= 0:
            break
        q = min(qa, qb, max_contracts - total)
        fills_a[pa] = fills_a.get(pa, 0) + q
        fills_b[pb] = fills_b.get(pb, 0) + q
        total += q; qa -= q; qb -= q
        if qa <= 1e-9:
            ia += 1
            if ia < len(asks_a): qa = asks_a[ia][1]
        if qb <= 1e-9:
            ib += 1
            if ib < len(asks_b): qb = asks_b[ib][1]
    if total <= 0:
        return res
    cost = sum(p * q for p, q in fills_a.items()) + sum(p * q for p, q in fills_b.items())
    fees = sum(fee_a(p, q) for p, q in fills_a.items()) + sum(fee_b(p, q) for p, q in fills_b.items())
    res.update(contracts=round(total, 4), cost=round(cost, 4), fees=round(fees, 4),
               net=round(total - cost - fees, 4))
    return res


def utcnow() -> float:
    return time.time()
