"""Kalshi public market-data client (no authentication needed for these endpoints).

Kalshi splits data into a *live* tier and a *historical* tier. Markets settled and
trades created before the cutoff returned by /historical/cutoff are served only by
/historical/* endpoints. Prices are strings in dollars (e.g. "0.4300"); counts are
fixed-point strings ("_fp" suffix) because fractional contracts exist.

All calls go through pm.http (global rate limit). Use cache=True only for immutable
data (settled markets, historical trades, candlesticks of closed markets).
"""
from __future__ import annotations
import time
from datetime import datetime, timezone
from typing import Iterator
from .http import get_json

BASE = "https://api.elections.kalshi.com/trade-api/v2"


def _paginate(path: str, key: str, params: dict, cache: bool = False,
              max_pages: int | None = None) -> Iterator[dict]:
    params = dict(params)
    pages = 0
    while True:
        d = get_json(f"{BASE}{path}", params, cache=cache)
        for x in d.get(key, []) or []:
            yield x
        cur = d.get("cursor")
        pages += 1
        if not cur or (max_pages and pages >= max_pages) or not d.get(key):
            return
        params["cursor"] = cur


def cutoff() -> dict:
    return get_json(f"{BASE}/historical/cutoff")


def series(category: str | None = None) -> list[dict]:
    p = {"category": category} if category else {}
    return get_json(f"{BASE}/series", p).get("series", [])


def series_info(series_ticker: str) -> dict:
    return get_json(f"{BASE}/series/{series_ticker}").get("series", {})


def events(series_ticker: str | None = None, status: str | None = None,
           with_nested_markets: bool = False, limit: int = 200, **kw) -> Iterator[dict]:
    p = {"limit": limit, **kw}
    if series_ticker: p["series_ticker"] = series_ticker
    if status: p["status"] = status
    if with_nested_markets: p["with_nested_markets"] = "true"
    yield from _paginate("/events", "events", p)


def markets(series_ticker: str | None = None, event_ticker: str | None = None,
            status: str | None = None, limit: int = 1000, historical: bool = False,
            cache: bool = False, max_pages: int | None = None, **kw) -> Iterator[dict]:
    """status: unopened|open|closed|settled (live tier). historical=True queries
    /historical/markets (markets settled before the cutoff)."""
    p = {"limit": limit, **kw}
    if series_ticker: p["series_ticker"] = series_ticker
    if event_ticker: p["event_ticker"] = event_ticker
    if status and not historical: p["status"] = status
    path = "/historical/markets" if historical else "/markets"
    yield from _paginate(path, "markets", p, cache=cache, max_pages=max_pages)


def market(ticker: str) -> dict:
    return get_json(f"{BASE}/markets/{ticker}").get("market", {})


def all_settled_markets(series_ticker: str, cache: bool = True, **kw) -> list[dict]:
    """Settled markets from both tiers (historical + live), de-duplicated by ticker."""
    out = {}
    for m in markets(series_ticker=series_ticker, historical=True, cache=cache, **kw):
        out[m["ticker"]] = m
    for m in markets(series_ticker=series_ticker, status="settled", cache=False, **kw):
        out[m["ticker"]] = m
    return list(out.values())


def trades(ticker: str | None = None, min_ts: int | None = None, max_ts: int | None = None,
           historical: bool | None = None, cache: bool = False, limit: int = 1000,
           max_pages: int | None = None) -> Iterator[dict]:
    """Trade prints. historical=None -> query both tiers. Each trade has
    yes_price_dollars, no_price_dollars, count_fp, taker_side, created_time."""
    p = {"limit": limit}
    if ticker: p["ticker"] = ticker
    if min_ts: p["min_ts"] = int(min_ts)
    if max_ts: p["max_ts"] = int(max_ts)
    tiers = [True, False] if historical is None else [historical]
    for h in tiers:
        path = "/historical/trades" if h else "/markets/trades"
        yield from _paginate(path, "trades", p, cache=cache, max_pages=max_pages)


def orderbook(ticker: str, depth: int = 0) -> dict:
    p = {"depth": depth} if depth else {}
    return get_json(f"{BASE}/markets/{ticker}/orderbook", p)


def candlesticks(series_ticker: str, ticker: str, start_ts: int, end_ts: int,
                 period_interval: int = 1, cache: bool = False, historical: bool = False) -> list[dict]:
    """OHLC candles incl. yes_bid / yes_ask OHLC per period. period_interval in
    minutes: 1, 60 or 1440. Historical markets may need the /historical path."""
    if historical:
        url = f"{BASE}/historical/markets/{ticker}/candlesticks"
    else:
        url = f"{BASE}/series/{series_ticker}/markets/{ticker}/candlesticks"
    p = {"start_ts": int(start_ts), "end_ts": int(end_ts), "period_interval": period_interval}
    return get_json(url, p, cache=cache).get("candlesticks", [])


def to_ts(s: str) -> float:
    return datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()


def batch_candlesticks(tickers: list[str], start_ts: int, end_ts: int,
                       period_interval: int = 1, cache: bool = False) -> dict[str, list[dict]]:
    """Batch candles for many markets in ONE request (GET /markets/candlesticks).
    Returns {ticker: [candles]}. Check docs for max tickers/candles per call
    (keep batches modest, e.g. <= 20-50 tickers per call for 1-min data).
    Candle fields: end_period_ts, price{open,high,low,close,mean}_dollars,
    yes_bid{...}_dollars, yes_ask{...}_dollars, volume_fp, open_interest_fp."""
    p = {"market_tickers": ",".join(tickers), "start_ts": int(start_ts), "end_ts": int(end_ts),
         "period_interval": period_interval}
    d = get_json(f"{BASE}/markets/candlesticks", p, cache=cache)
    out = {}
    for i, m in enumerate(d.get("markets", [])):
        tk = m.get("market_ticker") or m.get("ticker") or (tickers[i] if i < len(tickers) else str(i))
        out[tk] = m.get("candlesticks", [])
    return out


def normalize_candle(c: dict) -> dict:
    """Flatten a candle from EITHER tier into floats. WARNING: the historical tier uses field names
    `close`/`open`/`high`/`low`, `volume`, `open_interest`, while the live tier uses `close_dollars`...,
    `volume_fp`, `open_interest_fp`. Parsing only one naming silently yields NaNs for the other tier.
    Returns keys: ts, {price,yes_bid,yes_ask}_{open,high,low,close}, price_mean, volume, open_interest."""
    def f(x):
        try:
            return float(x)
        except (TypeError, ValueError):
            return float("nan")
    out = {"ts": int(c.get("end_period_ts", 0))}
    for grp in ("price", "yes_bid", "yes_ask"):
        g = c.get(grp) or {}
        for k in ("open", "high", "low", "close", "mean"):
            out[f"{grp}_{k}"] = f(g.get(f"{k}_dollars", g.get(k)))
    out["volume"] = f(c.get("volume_fp", c.get("volume")))
    out["open_interest"] = f(c.get("open_interest_fp", c.get("open_interest")))
    return out
