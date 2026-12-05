"""Offline tests for the paper-trading strategies (fake API, no network)."""
import sys, time, datetime as dt
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pmbot import strategies
from pmbot.ledger import Ledger


def iso(t):
    return dt.datetime.fromtimestamp(t, dt.timezone.utc).isoformat().replace("+00:00", "Z")


class FakeAPI:
    def __init__(self, markets):
        self._m = markets
        self.calls = 0

    def markets(self, series_ticker=None, status=None, **kw):
        self.calls += 1
        return [m for m in self._m if m["ticker"].startswith(series_ticker)]


def book(asks=(), bids=()):
    return {"yes_asks": list(asks), "yes_bids": list(bids), "ts": time.time()}


def test_crypto15_window_and_trigger(tmp_path):
    now = time.time()
    mk = [{"ticker": "KXBTC15M-A", "event_ticker": "E1", "open_time": iso(now - 300), "close_time": iso(now + 600)},
          {"ticker": "KXBTC15M-B", "event_ticker": "E2", "open_time": iso(now - 30), "close_time": iso(now + 870)},
          {"ticker": "KXETH15M-C", "event_ticker": "E3", "open_time": iso(now - 880), "close_time": iso(now + 20)}]
    lg = Ledger(tmp_path / "l.sqlite")
    s = strategies.load("crypto15_fav")(FakeAPI(mk), {}, lg)
    uni = [m["ticker"] for m in s.universe()]
    assert uni == ["KXBTC15M-A"]            # B is in minute 0, C is inside the last 30 s
    m = mk[0]
    assert s.decide(m, book(asks=[(0.94, 100)]), {}) == []
    assert s.decide(m, book(asks=[(0.99, 100)]), {}) == []
    [it] = s.decide(m, book(asks=[(0.96, 100)]), {})
    assert it.side == "bid" and it.price == 0.96 and it.tif == "immediate_or_cancel"
    assert it.count == 50 and it.count * it.price <= 50


def test_one_attempt_per_market(tmp_path):
    now = time.time()
    mk = [{"ticker": "KXBTC15M-A", "event_ticker": "E1", "open_time": iso(now - 300), "close_time": iso(now + 600)}]
    lg = Ledger(tmp_path / "l.sqlite")
    s = strategies.load("crypto15_fav")(FakeAPI(mk), {}, lg)
    assert len(s.universe()) == 1
    lg.add_order(client_order_id="x", ts=now, mode="paper", strategy="crypto15_fav", ticker="KXBTC15M-A",
                 event_ticker="E1", side="bid", price=0.96, count=1, tif="immediate_or_cancel", status="cancelled",
                 reason="", model_prob=None, edge=0.0025)
    assert s.universe() == []


def test_rt_tail_sides_and_window(tmp_path):
    now = time.time()
    mk = [{"ticker": "KXRT-X-50", "event_ticker": "KXRT-X", "open_time": iso(now - 86400 * 3), "close_time": iso(now + 24 * 3600)},
          {"ticker": "KXRT-Y-50", "event_ticker": "KXRT-Y", "open_time": iso(now - 86400 * 3), "close_time": iso(now + 40 * 3600)}]
    lg = Ledger(tmp_path / "l.sqlite")
    s = strategies.load("rt_tail")(FakeAPI(mk), {"rt_tail": {"contracts": 10}}, lg)
    assert [m["ticker"] for m in s.universe()] == ["KXRT-X-50"]
    m = mk[0]
    [yes] = s.decide(m, book(asks=[(0.90, 50)], bids=[(0.88, 50)]), {})
    assert yes.side == "bid" and yes.price == 0.90 and yes.count == 10
    [no] = s.decide(m, book(asks=[(0.12, 50)], bids=[(0.08, 50)]), {})   # NO ask = 0.92
    assert no.side == "ask" and no.price == 0.08
    assert s.decide(m, book(asks=[(0.50, 50)], bids=[(0.48, 50)]), {}) == []
    assert s.decide(m, book(asks=[(0.99, 50)], bids=[(0.98, 50)]), {}) == []   # above hi = 0.97


def test_multi_strategy(tmp_path):
    now = time.time()
    mk = [{"ticker": "KXBTC15M-A", "event_ticker": "E1", "open_time": iso(now - 300), "close_time": iso(now + 600)},
          {"ticker": "KXRT-X-50", "event_ticker": "KXRT-X", "open_time": iso(now - 1e5), "close_time": iso(now + 24 * 3600)}]
    lg = Ledger(tmp_path / "l.sqlite")
    s = strategies.load("crypto15_fav+rt_tail")(FakeAPI(mk), {}, lg)
    uni = s.universe()
    assert sorted(m["ticker"] for m in uni) == ["KXBTC15M-A", "KXRT-X-50"]
    rt = [m for m in uni if m["ticker"] == "KXRT-X-50"][0]
    [it] = s.decide(rt, book(asks=[(0.90, 50)]), {})
    assert it.reason.startswith("rt_tail:")
