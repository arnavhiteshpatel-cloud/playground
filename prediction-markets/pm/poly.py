"""Polymarket public data helpers. Endpoints change; check docs.polymarket.com.
Gamma API: market/event metadata. CLOB API: order books, price history.
Data API: v1 retired -> see https://data-api.polymarket.com/v2/ (verify)."""
from .http import get_json

GAMMA = "https://gamma-api.polymarket.com"
CLOB = "https://clob.polymarket.com"


def gamma_markets(**params):
    return get_json(f"{GAMMA}/markets", params)


def gamma_events(**params):
    return get_json(f"{GAMMA}/events", params)


def book(token_id: str):
    return get_json(f"{CLOB}/book", {"token_id": token_id})


def prices_history(token_id: str, start_ts: int | None = None, end_ts: int | None = None,
                   interval: str | None = None, fidelity: int | None = None, cache: bool = False):
    p = {"market": token_id}
    if start_ts: p["startTs"] = start_ts
    if end_ts: p["endTs"] = end_ts
    if interval: p["interval"] = interval
    if fidelity: p["fidelity"] = fidelity
    return get_json(f"{CLOB}/prices-history", p, cache=cache)
