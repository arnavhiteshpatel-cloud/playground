"""Offline unit tests for safety-critical logic (no network). Run: python -m pytest -q tests"""
import os, sys, time, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import pytest
from pmbot import config as C, fees
from pmbot.kalshi_api import parse_book
from pmbot.ledger import Ledger
from pmbot.risk import RiskManager, OrderIntent
from pmbot.runner import live_gates_ok


@pytest.fixture
def env(tmp_path):
    cfg = C.Config(data_dir=tmp_path / "d", db_path=tmp_path / "l.sqlite", kill_switch_file=tmp_path / "KILL")
    cfg.data_dir.mkdir()
    lg = Ledger(cfg.db_path)
    return cfg, lg, RiskManager(cfg, lg, "paper")


def intent(**kw):
    d = dict(ticker="T", event_ticker="E", side="bid", price=0.5, count=2, edge=0.05,
             data_ts=time.time(), client_order_id=f"c{time.time_ns()}")
    d.update(kw); return OrderIntent(**d)


def test_parse_book_converts_no_bids_to_yes_asks():
    b = parse_book({"orderbook_fp": {"yes_dollars": [["0.40", "10"], ["0.42", "5"]],
                                     "no_dollars": [["0.50", "7"], ["0.55", "3"]]}})
    assert b["yes_bids"][0] == (0.42, 5.0)
    assert b["yes_asks"][0] == (0.45, 3.0)     # best NO bid 0.55 -> YES ask 0.45


def test_fee_rounds_up_per_order():
    assert fees.kalshi_fee(0.5, 1) == pytest.approx(0.0175)            # direct member, $0.0001 grid
    assert fees.kalshi_fee(0.5, 1, precision=0.01) == pytest.approx(0.02)  # FCM member, cent grid
    assert fees.kalshi_fee(0.37, 3) == pytest.approx(0.0490)          # 0.048951 rounded up
    assert fees.kalshi_fee(0.5, 100) == pytest.approx(1.75)
    assert fees.kalshi_fee(0.5, 10, maker=True) == 0.0
    assert fees.kalshi_fee(0.5, 100, maker=True, maker_fees_enabled=True) == pytest.approx(0.4375)


def test_ev_accounts_for_fee():
    assert fees.taker_ev_per_contract(0.6, 0.5, "bid", 100) == pytest.approx(0.6 - 0.5 - 0.0175)
    assert fees.taker_ev_per_contract(0.4, 0.5, "ask", 100) == pytest.approx(0.6 - 0.5 - 0.0175)


def test_risk_allows_normal_order(env):
    cfg, lg, rm = env
    assert rm.check(intent(), {}, 0, 0, 0) is None


@pytest.mark.parametrize("kw,why", [
    (dict(price=1.0), "invalid"), (dict(count=0), "invalid"),
    (dict(data_ts=time.time() - 60), "stale"), (dict(edge=0.0), "edge"),
    (dict(count=50), "order cost")])
def test_risk_rejections(env, kw, why):
    cfg, lg, rm = env
    assert why in rm.check(intent(**kw), {}, 0, 0, 0)


def test_exposure_limits(env):
    cfg, lg, rm = env
    pos = {"T": {"event_ticker": "E", "cost": 24.5}}
    assert "market exposure" in rm.check(intent(), pos, 0, 0, 0)
    pos = {f"T{i}": {"event_ticker": "E", "cost": 9.9} for i in range(5)}
    assert "event exposure" in rm.check(intent(ticker="X"), pos, 0, 0, 0)


def test_loss_limit_halts_persistently(env):
    cfg, lg, rm = env
    assert "daily loss" in rm.check(intent(), {}, -25, -25, 0)
    rm2 = RiskManager(cfg, Ledger(cfg.db_path), "paper")     # survives restart
    assert "halted" in rm2.check(intent(), {}, 0, 0, 0)


def test_kill_switch(env):
    cfg, lg, rm = env
    cfg.kill_switch_file.write_text("x")
    assert "kill switch" in rm.check(intent(), {}, 0, 0, 0)


def test_duplicate_order_rejected(env):
    cfg, lg, rm = env
    it = intent(client_order_id="dup1")
    lg.add_order(client_order_id="dup1", ts=0, mode="paper", status="x")
    assert "duplicate" in rm.check(it, {}, 0, 0, 0)


def test_live_gates(env, monkeypatch):
    cfg, lg, rm = env
    assert "enabled" in live_gates_ok(cfg)
    cfg.live.enabled = True
    monkeypatch.delenv("PMBOT_LIVE_CONFIRM", raising=False)
    assert "PMBOT_LIVE_CONFIRM" in live_gates_ok(cfg)
    monkeypatch.setenv("PMBOT_LIVE_CONFIRM", cfg.live.confirm_phrase)
    assert live_gates_ok(cfg) is None
    cfg.kill_switch_file.write_text("x")
    assert "kill" in live_gates_ok(cfg)


def test_ledger_positions_and_settlement(env):
    cfg, lg, rm = env
    lg.add_fill(fill_id="a", ts=1, mode="paper", client_order_id="c", ticker="T", event_ticker="E",
                side="bid", price=0.3, count=10, fee=0.15, is_taker=1)
    lg.add_fill(fill_id="b", ts=1, mode="paper", client_order_id="c", ticker="T", event_ticker="E",
                side="ask", price=0.6, count=5, fee=0.09, is_taker=1)
    p = lg.positions("paper")["T"]
    assert p["yes"] == 10 and p["no"] == 5 and p["cost"] == pytest.approx(3.0 + 2.0)
    lg.db.execute("INSERT INTO settlements VALUES('T',2,'paper','yes',10,5,10)")
    assert lg.positions("paper") == {}
