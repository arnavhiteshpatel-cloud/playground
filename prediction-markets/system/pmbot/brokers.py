"""Brokers: PaperBroker (simulated, conservative) and LiveBroker (real, gated).

PaperBroker fill model (deliberately pessimistic):
  * Aggressive (IOC/FOK) orders: wait `latency_s`, re-fetch the order book, then walk
    the opposite side up to the limit price, filling at most `depth_fraction` of each
    displayed level (other traders compete for the same liquidity). Unfilled remainder
    is cancelled. Fee charged at the taker rate.
  * Passive (resting) orders: filled ONLY when later public trades print at a price
    strictly better than ours for the counterparty (i.e. trade-through), or when
    cumulative volume printed AT our price exceeds the displayed queue ahead of us at
    placement time. Maker fee charged where the series has maker fees.
"""
from __future__ import annotations
import time, uuid
from .kalshi_api import KalshiAPI, KalshiError
from .risk import OrderIntent
from . import fees


class PaperBroker:
    mode = "paper"

    def __init__(self, api: KalshiAPI, ledger, latency_s: float = 0.5, depth_fraction: float = 0.5,
                 fee_fn=None):
        self.api, self.ledger = api, ledger
        self.latency_s, self.depth_fraction = latency_s, depth_fraction
        self.fee_fn = fee_fn or fees.kalshi_fee
        self.resting: dict[str, dict] = {}

    def submit(self, it: OrderIntent, maker_fees: bool = False) -> dict:
        self.ledger.add_order(client_order_id=it.client_order_id, ts=time.time(), mode=self.mode,
                              strategy=it.reason.split(":")[0], ticker=it.ticker, event_ticker=it.event_ticker,
                              side=it.side, price=it.price, count=it.count, tif=it.tif, status="submitted",
                              reason=it.reason, model_prob=it.model_prob, edge=it.edge)
        if it.tif in ("immediate_or_cancel", "fill_or_kill"):
            time.sleep(self.latency_s)
            book = self.api.orderbook(it.ticker)
            levels = book["yes_asks"] if it.side == "bid" else book["yes_bids"]
            remaining, fills = it.count, []
            for p, q in levels:
                ok = p <= it.price + 1e-9 if it.side == "bid" else p >= it.price - 1e-9
                if not ok or remaining <= 0:
                    break
                take = min(remaining, q * self.depth_fraction)
                if take > 0:
                    fills.append((p, take)); remaining -= take
            if it.tif == "fill_or_kill" and remaining > 1e-9:
                fills = []
            filled = 0.0
            for p, n in fills:
                fee = self.fee_fn(p, n)
                self.ledger.add_fill(fill_id=uuid.uuid4().hex, ts=time.time(), mode=self.mode,
                                     client_order_id=it.client_order_id, ticker=it.ticker,
                                     event_ticker=it.event_ticker, side=it.side, price=p, count=n,
                                     fee=fee, is_taker=1)
                filled += n
            self.ledger.update_order(it.client_order_id, status="filled" if filled >= it.count - 1e-9
                                     else ("partial" if filled else "cancelled"), filled=filled)
            return {"filled": filled}
        # passive
        book = self.api.orderbook(it.ticker)
        same = book["yes_bids"] if it.side == "bid" else book["yes_asks"]
        queue_ahead = sum(q for p, q in same if abs(p - it.price) < 1e-9)
        self.resting[it.client_order_id] = {"it": it, "queue": queue_ahead, "at_price_vol": 0.0,
                                            "since": time.time(), "maker_fees": maker_fees, "filled": 0.0}
        self.ledger.update_order(it.client_order_id, status="resting")
        return {"filled": 0.0, "resting": True}

    def poll_resting(self):
        for coid, r in list(self.resting.items()):
            it = r["it"]
            try:
                trades = self.api.trades(it.ticker, min_ts=r["since"])
            except KalshiError:
                continue
            for t in trades:
                ts = time.mktime(time.strptime(t["created_time"][:19], "%Y-%m-%dT%H:%M:%S")) - time.timezone
                if ts < r["since"]:
                    continue
                px, n = float(t["yes_price_dollars"]), float(t["count_fp"])
                # a resting YES bid is hit by takers selling YES (taker_book_side 'ask')
                hits_us = (t.get("taker_book_side") == ("ask" if it.side == "bid" else "bid"))
                if not hits_us:
                    continue
                through = px < it.price - 1e-9 if it.side == "bid" else px > it.price + 1e-9
                at = abs(px - it.price) < 1e-9
                fill_n = 0.0
                if through:
                    fill_n = n
                elif at:
                    r["at_price_vol"] += n
                    fill_n = max(0.0, r["at_price_vol"] - r["queue"]) - r["filled"]
                fill_n = min(fill_n, it.count - r["filled"])
                if fill_n > 1e-9:
                    fee = self.fee_fn(it.price, fill_n, maker=True, maker_fees_enabled=r["maker_fees"])
                    self.ledger.add_fill(fill_id=t["trade_id"] + coid[:6], ts=ts, mode=self.mode,
                                         client_order_id=coid, ticker=it.ticker, event_ticker=it.event_ticker,
                                         side=it.side, price=it.price, count=fill_n, fee=fee, is_taker=0)
                    r["filled"] += fill_n
            r["since"] = time.time() - 2
            if r["filled"] >= it.count - 1e-9:
                self.ledger.update_order(coid, status="filled", filled=r["filled"])
                del self.resting[coid]
            else:
                self.ledger.update_order(coid, filled=r["filled"])

    def cancel(self, client_order_id: str):
        r = self.resting.pop(client_order_id, None)
        if r:
            self.ledger.update_order(client_order_id, status="cancelled", filled=r["filled"])

    def open_orders(self) -> int:
        return len(self.resting)


class LiveBroker:
    """Real orders. Constructed only by runner after all live gates pass."""
    mode = "live"

    def __init__(self, api: KalshiAPI, ledger):
        if not api.authenticated:
            raise KalshiError("live broker requires credentials")
        self.api, self.ledger = api, ledger
        self.resting: dict[str, str] = {}

    def submit(self, it: OrderIntent, maker_fees: bool = False) -> dict:
        self.ledger.add_order(client_order_id=it.client_order_id, ts=time.time(), mode=self.mode,
                              strategy=it.reason.split(":")[0], ticker=it.ticker, event_ticker=it.event_ticker,
                              side=it.side, price=it.price, count=it.count, tif=it.tif, status="submitting",
                              reason=it.reason, model_prob=it.model_prob, edge=it.edge)
        try:
            res = self.api.create_order(it.ticker, it.side, it.count, it.price, it.tif, it.post_only,
                                        client_order_id=it.client_order_id)
        except KalshiError as e:
            # Unknown outcome on network error: mark 'unknown' — reconcile() resolves it via fills/orders
            self.ledger.update_order(it.client_order_id, status="unknown", reason=f"{it.reason} | {e}")
            raise
        o = res.get("order", res)
        self.ledger.update_order(it.client_order_id, status=o.get("status", "accepted"),
                                 exchange_order_id=o.get("order_id"))
        if it.tif == "good_till_canceled":
            self.resting[it.client_order_id] = o.get("order_id")
        return o

    def reconcile(self):
        """Pull fills from the exchange into the ledger (source of truth = exchange)."""
        d = self.api.fills(limit=200)
        for f in d.get("fills", []):
            side = f.get("book_side") or ("bid" if f.get("outcome_side") == "yes" else "ask")
            price = float(f.get("yes_price_dollars") or f.get("price_dollars") or 0)
            self.ledger.add_fill(fill_id=f.get("fill_id") or f.get("trade_id"), ts=time.time(), mode=self.mode,
                                 client_order_id=f.get("client_order_id", ""), ticker=f["ticker"],
                                 event_ticker=f.get("event_ticker", ""), side=side, price=price,
                                 count=float(f.get("count_fp") or f.get("count") or 0),
                                 fee=float(f.get("fee_cost") or f.get("fee_dollars") or 0),
                                 is_taker=int(bool(f.get("is_taker"))))

    def poll_resting(self):
        self.reconcile()

    def cancel(self, client_order_id: str):
        oid = self.resting.pop(client_order_id, None)
        if oid:
            self.api.cancel_order(oid)
            self.ledger.update_order(client_order_id, status="cancelled")

    def open_orders(self) -> int:
        return len(self.resting)
