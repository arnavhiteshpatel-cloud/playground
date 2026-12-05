"""Pre-trade risk checks + kill switch. Every order intent must pass check()."""
from __future__ import annotations
import time
from dataclasses import dataclass
from .config import Config


@dataclass
class OrderIntent:
    ticker: str
    event_ticker: str
    side: str            # 'bid' (buy YES) | 'ask' (buy NO), price on YES scale
    price: float         # YES-scale limit price
    count: float
    tif: str = "immediate_or_cancel"
    post_only: bool = False
    reason: str = ""
    model_prob: float | None = None
    edge: float | None = None       # expected $ edge per contract after fees
    data_ts: float = 0.0            # timestamp of the market data used
    client_order_id: str = ""

    @property
    def cost(self) -> float:
        per = self.price if self.side == "bid" else 1.0 - self.price
        return per * self.count


class RiskManager:
    def __init__(self, cfg: Config, ledger, mode: str):
        self.cfg, self.r, self.ledger, self.mode = cfg, cfg.risk, ledger, mode
        self._order_times: list[float] = []

    def killed(self) -> str | None:
        if self.cfg.kill_switch_file.exists():
            return f"kill switch file present: {self.cfg.kill_switch_file}"
        if self.ledger.kv_get(f"halted:{self.mode}"):
            return "trading halted by loss limit (delete kv 'halted:<mode>' via `pmbot resume` after review)"
        return None

    def halt(self, why: str):
        self.ledger.kv_set(f"halted:{self.mode}", {"ts": time.time(), "why": why})
        self.ledger.log("CRITICAL", "halt", why)

    def check(self, it: OrderIntent, positions: dict, pnl_today: float, pnl_week: float,
              open_orders: int) -> str | None:
        """Return None if allowed, else the rejection reason."""
        if (k := self.killed()):
            return k
        if pnl_today <= -self.r.max_daily_loss_usd:
            self.halt(f"daily loss {pnl_today:.2f} <= -{self.r.max_daily_loss_usd}")
            return "daily loss limit"
        if pnl_week <= -self.r.max_weekly_loss_usd:
            self.halt(f"weekly loss {pnl_week:.2f} <= -{self.r.max_weekly_loss_usd}")
            return "weekly loss limit"
        if not (0.0 < it.price < 1.0) or it.count <= 0:
            return "invalid price/count"
        if time.time() - it.data_ts > self.r.stale_data_seconds:
            return f"stale data ({time.time() - it.data_ts:.1f}s old)"
        if it.edge is not None and it.edge < self.r.min_edge_usd_per_contract:
            return f"edge {it.edge:.4f} below minimum"
        if it.cost > self.r.max_order_usd:
            return f"order cost {it.cost:.2f} > max_order_usd"
        mkt = positions.get(it.ticker, {}).get("cost", 0.0)
        if mkt + it.cost > self.r.max_market_exposure_usd:
            return "market exposure limit"
        ev = sum(p["cost"] for p in positions.values() if p.get("event_ticker") == it.event_ticker)
        if ev + it.cost > self.r.max_event_exposure_usd:
            return "event exposure limit"
        tot = sum(p["cost"] for p in positions.values())
        if tot + it.cost > self.r.max_total_exposure_usd:
            return "total exposure limit"
        if open_orders >= self.r.max_open_orders:
            return "too many open orders"
        now = time.time()
        self._order_times = [t for t in self._order_times if now - t < 60]
        if len(self._order_times) >= self.r.max_orders_per_minute:
            return "order rate limit"
        if self.ledger.has_order(it.client_order_id):
            return "duplicate client_order_id"
        self._order_times.append(now)
        return None
