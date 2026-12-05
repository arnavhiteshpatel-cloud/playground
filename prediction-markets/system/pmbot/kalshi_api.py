"""Kalshi REST client: public market data + authenticated portfolio/order calls.

Order writes use the V2 endpoint POST /portfolio/events/orders (legacy endpoints
return 410). Direction: side='bid' == long YES, side='ask' == long NO, at a YES-scale
price (verify against docs.kalshi.com/getting_started/order_direction.md).
"""
from __future__ import annotations
import base64, json, time, uuid
from urllib.parse import urlparse
import requests

PROD = "https://external-api.kalshi.com/trade-api/v2"
DEMO = "https://external-api.demo.kalshi.co/trade-api/v2"


class KalshiError(RuntimeError):
    pass


class KalshiAPI:
    def __init__(self, environment: str = "prod", key_id: str | None = None,
                 private_key_pem: str | None = None, timeout: float = 10.0):
        self.base = PROD if environment == "prod" else DEMO
        self.key_id = key_id
        self._pk = None
        if private_key_pem:
            from cryptography.hazmat.primitives import serialization
            self._pk = serialization.load_pem_private_key(private_key_pem.encode(), password=None)
        self.s = requests.Session()
        self.timeout = timeout
        self._last_req = 0.0
        self.min_interval = 0.12   # stay well under Basic-tier budgets

    # ------------------------------------------------------------------ auth
    @property
    def authenticated(self) -> bool:
        return bool(self.key_id and self._pk)

    def _sign(self, ts: str, method: str, path: str) -> str:
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.asymmetric import padding
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        msg = f"{ts}{method}{path.split('?')[0]}".encode()
        if isinstance(self._pk, Ed25519PrivateKey):
            sig = self._pk.sign(msg)
        else:
            sig = self._pk.sign(msg, padding.PSS(mgf=padding.MGF1(hashes.SHA256()),
                                                 salt_length=padding.PSS.DIGEST_LENGTH), hashes.SHA256())
        return base64.b64encode(sig).decode()

    def _req(self, method: str, path: str, params=None, body=None, auth=False, retries=5):
        url = self.base + path
        for attempt in range(retries):
            wait = self._last_req + self.min_interval - time.time()
            if wait > 0:
                time.sleep(wait)
            headers = {"Content-Type": "application/json"}
            if auth:
                if not self.authenticated:
                    raise KalshiError("authenticated call without credentials")
                ts = str(int(time.time() * 1000))
                headers.update({"KALSHI-ACCESS-KEY": self.key_id, "KALSHI-ACCESS-TIMESTAMP": ts,
                                "KALSHI-ACCESS-SIGNATURE": self._sign(ts, method, urlparse(url).path)})
            self._last_req = time.time()
            try:
                r = self.s.request(method, url, params=params,
                                   data=json.dumps(body) if body is not None else None,
                                   headers=headers, timeout=self.timeout)
            except requests.RequestException as e:
                if method != "GET":   # never blindly retry writes (dup-order risk); caller reconciles
                    raise KalshiError(f"network error on {method} {path}: {e}")
                time.sleep(min(2 ** attempt, 30)); continue
            if r.status_code in (200, 201):
                return r.json() if r.content else {}
            if r.status_code == 429 or r.status_code >= 500:
                if method != "GET" and r.status_code >= 500:
                    raise KalshiError(f"{r.status_code} on write {path}: {r.text[:300]}")
                time.sleep(min(2 ** attempt, 30)); continue
            raise KalshiError(f"{r.status_code} {method} {path}: {r.text[:500]}")
        raise KalshiError(f"retries exhausted: {method} {path}")

    # ----------------------------------------------------------- public data
    def market(self, ticker):
        return self._req("GET", f"/markets/{ticker}")["market"]

    def markets(self, **params):
        out, cursor = [], None
        while True:
            p = dict(params, limit=params.get("limit", 1000))
            if cursor: p["cursor"] = cursor
            d = self._req("GET", "/markets", params=p)
            out += d.get("markets", [])
            cursor = d.get("cursor")
            if not cursor or not d.get("markets"):
                return out

    def orderbook(self, ticker, depth: int = 0):
        d = self._req("GET", f"/markets/{ticker}/orderbook", params={"depth": depth} if depth else None)
        return parse_book(d)

    def trades(self, ticker, min_ts=None, limit=1000):
        p = {"ticker": ticker, "limit": limit}
        if min_ts: p["min_ts"] = int(min_ts)
        return self._req("GET", "/markets/trades", params=p).get("trades", [])

    # -------------------------------------------------------------- private
    def balance(self):
        return self._req("GET", "/portfolio/balance", auth=True)

    def positions(self, **params):
        return self._req("GET", "/portfolio/positions", params=params, auth=True)

    def fills(self, **params):
        return self._req("GET", "/portfolio/fills", params=params, auth=True)

    def orders(self, **params):
        return self._req("GET", "/portfolio/orders", params=params, auth=True)

    def create_order(self, ticker: str, side: str, count: float, price: float,
                     time_in_force: str = "immediate_or_cancel", post_only: bool = False,
                     client_order_id: str | None = None, reduce_only: bool = False):
        assert side in ("bid", "ask")
        body = {"ticker": ticker, "side": side, "count": f"{count:.2f}", "price": f"{price:.4f}",
                "time_in_force": time_in_force, "self_trade_prevention_type": "taker_at_cross",
                "post_only": post_only, "reduce_only": reduce_only, "cancel_order_on_pause": True,
                "client_order_id": client_order_id or uuid.uuid4().hex}
        return self._req("POST", "/portfolio/events/orders", body=body, auth=True)

    def cancel_order(self, order_id: str):
        return self._req("DELETE", f"/portfolio/events/orders/{order_id}", auth=True)


def parse_book(d: dict) -> dict:
    """Return {'yes_bids': [(p,q)...] best first, 'yes_asks': [(p,q)...] best first}.
    Kalshi returns bids on both sides; a NO bid at q is a YES ask at 1-q."""
    ob = d.get("orderbook_fp") or {}
    yb = [(float(p), float(q)) for p, q in ob.get("yes_dollars") or []]
    nb = [(float(p), float(q)) for p, q in ob.get("no_dollars") or []]
    yes_bids = sorted(yb, key=lambda x: -x[0])
    yes_asks = sorted([(round(1 - p, 4), q) for p, q in nb], key=lambda x: x[0])
    return {"yes_bids": yes_bids, "yes_asks": yes_asks, "ts": time.time()}
