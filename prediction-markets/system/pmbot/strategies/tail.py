"""Near-certainty ("favourite") taker rules — the only Kalshi candidates that survived research and the
adversarial audit as *paper-trading-only* (see research/02_kalshi_crypto, research/07_info_altdata and
research/audit_B_tail_rules/AUDIT.md). Neither is proven: the audit found most of the edge is fill quality, so the
point of running them is to measure real executable fills prospectively. They are taker-only, first entry per
market, one immediate-or-cancel order at the current best ask; positions are held to settlement.

crypto15_fav  KXBTC15M/KXETH15M/KXSOL15M/KXXRP15M: buy YES when the YES ask is in [lo, hi] (default 0.95–0.98),
              between minute 1 and minute 14 of the 15-minute window.
rt_tail       KXRT (Rotten Tomatoes): between 25 h and 23 h before close, buy YES if the YES ask is in
              [lo, hi] (default 0.85–0.97), or buy NO if the NO ask (1 − YES bid) is in [lo, hi].
"""
from __future__ import annotations
import datetime as dt, math, time
from . import Strategy
from ..risk import OrderIntent


def _ts(s: str | None) -> float | None:
    if not s:
        return None
    return dt.datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()


class _TailBase(Strategy):
    series: list[str] = []
    defaults: dict = {}
    universe_ttl = 30.0

    def __init__(self, api, params, ledger):
        super().__init__(api, params, ledger)
        self.p = {**self.defaults, **(params.get(self.name) or {})}
        self._uni, self._uni_ts = [], 0.0

    def universe(self):
        if time.time() - self._uni_ts > self.universe_ttl:
            out = []
            for s in self.p.get("series", self.series):
                out += self.api.markets(series_ticker=s, status="open")
            self._uni = [m for m in out if self.in_window(m)]
            self._uni_ts = time.time()
        return [m for m in self._uni if self.in_window(m) and not self.ledger.has_ticker_order(m["ticker"])]

    def in_window(self, m) -> bool:
        raise NotImplementedError

    def _intent(self, m, book, side, price, why) -> OrderIntent | None:
        per = price if side == "bid" else 1 - price
        count = math.floor(min(self.p["contracts"], self.p["max_cost_per_entry"] / per))
        if count < 1:
            return None
        edge = self.p["assumed_edge"]  # prior from research; NOT a model estimate
        return OrderIntent(ticker=m["ticker"], event_ticker=m.get("event_ticker", ""), side=side, price=price,
                           count=count, tif="immediate_or_cancel", reason=f"{self.name}:{why}",
                           model_prob=None, edge=edge, data_ts=book.get("ts", time.time()))


class Crypto15Favourite(_TailBase):
    name = "crypto15_fav"
    series = ["KXBTC15M", "KXETH15M", "KXSOL15M", "KXXRP15M"]
    universe_ttl = 20.0
    defaults = {"lo": 0.95, "hi": 0.98, "min_minute": 1.0, "max_minute": 14.0, "contracts": 50,
                "max_cost_per_entry": 50.0, "assumed_edge": 0.0025}

    def in_window(self, m):
        o, c = _ts(m.get("open_time")), _ts(m.get("close_time"))
        if o is None or c is None:
            return False
        mins = (time.time() - o) / 60
        return self.p["min_minute"] <= mins <= self.p["max_minute"] and time.time() < c - 30

    def decide(self, m, book, positions):
        if not book["yes_asks"]:
            return []
        ask = book["yes_asks"][0][0]
        if self.p["lo"] <= ask <= self.p["hi"]:
            it = self._intent(m, book, "bid", ask, f"yes ask {ask:.3f}")
            return [it] if it else []
        return []


class RottenTomatoesTail(_TailBase):
    name = "rt_tail"
    series = ["KXRT"]
    universe_ttl = 300.0
    defaults = {"lo": 0.85, "hi": 0.97, "hours_before_close_max": 25.0, "hours_before_close_min": 23.0,
                "contracts": 100, "max_cost_per_entry": 100.0, "assumed_edge": 0.015}

    def in_window(self, m):
        c = _ts(m.get("close_time"))
        if c is None:
            return False
        h = (c - time.time()) / 3600
        return self.p["hours_before_close_min"] <= h <= self.p["hours_before_close_max"]

    def decide(self, m, book, positions):
        if book["yes_asks"]:
            ask = book["yes_asks"][0][0]
            if self.p["lo"] <= ask <= self.p["hi"]:
                it = self._intent(m, book, "bid", ask, f"yes ask {ask:.3f}")
                return [it] if it else []
        if book["yes_bids"]:
            bid = book["yes_bids"][0][0]
            if self.p["lo"] <= 1 - bid <= self.p["hi"]:
                it = self._intent(m, book, "ask", bid, f"no ask {1 - bid:.3f}")
                return [it] if it else []
        return []


class Multi(Strategy):
    """Run several strategies in one process: strategy = "crypto15_fav+rt_tail"."""
    name = "multi"

    def __init__(self, api, params, ledger, members):
        super().__init__(api, params, ledger)
        self.members = members

    def universe(self):
        out = []
        for s in self.members:
            for m in s.universe():
                out.append({**m, "_strategy": s})
        return out

    def decide(self, m, book, positions):
        return m["_strategy"].decide(m, book, positions)

    def maker_fees(self, m):
        return m["_strategy"].maker_fees(m)
