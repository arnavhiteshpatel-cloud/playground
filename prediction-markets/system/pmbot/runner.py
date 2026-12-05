"""Main trading loop. Runs unattended (launchd on macOS). Each cycle:
   1. kill-switch / halt check      2. poll resting orders & reconcile fills
   3. settle finished markets        4. strategy -> intents -> risk -> broker
   5. equity snapshot, heartbeat     6. daily report at 00:05 local time
Any exception in a cycle is logged; repeated failures back off exponentially and
alert, but never crash the process (launchd restarts it if it does)."""
from __future__ import annotations
import datetime as dt, os, time, traceback, uuid
from .config import Config, get_secret
from .kalshi_api import KalshiAPI, KalshiError
from .ledger import Ledger
from .risk import RiskManager, OrderIntent
from .brokers import PaperBroker, LiveBroker
from . import notify, strategies, report


def build_api(cfg: Config, need_auth: bool) -> KalshiAPI:
    env = cfg.live.environment if cfg.mode == "live" else "prod"
    key_id = get_secret("kalshi_key_id")
    pem = None
    kp = get_secret("kalshi_private_key_path")
    if kp and os.path.exists(os.path.expanduser(kp)):
        pem = open(os.path.expanduser(kp)).read()
    if need_auth and not (key_id and pem):
        raise SystemExit("live mode needs PMBOT_KALSHI_KEY_ID and PMBOT_KALSHI_PRIVATE_KEY_PATH "
                         "(env or macOS Keychain service 'pmbot')")
    return KalshiAPI(env, key_id if need_auth else None, pem if need_auth else None)


def live_gates_ok(cfg: Config) -> str | None:
    if not cfg.live.enabled:
        return "config live.enabled is false"
    if os.environ.get("PMBOT_LIVE_CONFIRM") != cfg.live.confirm_phrase:
        return "env PMBOT_LIVE_CONFIRM does not match live.confirm_phrase"
    if cfg.kill_switch_file.exists():
        return "kill switch present"
    return None


class Runner:
    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.ledger = Ledger(cfg.db_path)
        if cfg.mode == "live":
            why = live_gates_ok(cfg)
            if why:
                raise SystemExit(f"LIVE MODE REFUSED: {why}")
            self.api = build_api(cfg, need_auth=True)
            self.broker = LiveBroker(self.api, self.ledger)
        else:
            self.api = build_api(cfg, need_auth=False)
            self.broker = PaperBroker(self.api, self.ledger,
                                      latency_s=cfg.strategy_params.get("paper_latency_s", 0.5),
                                      depth_fraction=cfg.strategy_params.get("paper_depth_fraction", 0.5))
        self.mode = self.broker.mode
        self.risk = RiskManager(cfg, self.ledger, self.mode)
        self.strategy = strategies.load(cfg.strategy)(self.api, cfg.strategy_params, self.ledger)
        if self.ledger.kv_get(f"start_balance:{self.mode}") is None:
            self.ledger.kv_set(f"start_balance:{self.mode}", cfg.starting_paper_balance)
        self.failures = 0
        self._settle_check = 0.0
        self._last_report_day = self.ledger.kv_get(f"last_report_day:{self.mode}")

    # ---------------------------------------------------------------- pnl
    def pnl_since(self, since_ts: float) -> float:
        r = self.ledger.q("""SELECT COALESCE(SUM(payout),0) p FROM settlements WHERE mode=? AND ts>=?""",
                          (self.mode, since_ts))[0]["p"]
        c = self.ledger.q("""SELECT COALESCE(SUM(CASE WHEN side='bid' THEN price*count ELSE (1-price)*count END + fee),0) c
                             FROM fills WHERE mode=? AND ts>=?""", (self.mode, since_ts))[0]["c"]
        return r - c   # conservative: open positions count at zero value

    def settle(self):
        pos = self.ledger.positions(self.mode)
        for tk, p in pos.items():
            try:
                m = self.api.market(tk)
            except KalshiError:
                continue
            if m.get("status") in ("settled", "finalized") and m.get("result") in ("yes", "no"):
                payout = p["yes"] if m["result"] == "yes" else p["no"]
                self.ledger.db.execute("INSERT OR IGNORE INTO settlements VALUES(?,?,?,?,?,?,?)",
                                       (tk, time.time(), self.mode, m["result"], p["yes"], p["no"], payout))
                self.ledger.log("INFO", "settle", f"{tk} -> {m['result']} payout {payout:.2f}")
            elif m.get("status") in ("settled", "finalized") and m.get("result") in ("void", "", None):
                # cancelled/voided market: Kalshi refunds; record cost back as payout
                self.ledger.db.execute("INSERT OR IGNORE INTO settlements VALUES(?,?,?,?,?,?,?)",
                                       (tk, time.time(), self.mode, "void", p["yes"], p["no"], p["cost"]))

    def snapshot(self):
        st = self.ledger.kv_get(f"start_balance:{self.mode}", 0.0)
        fills = self.ledger.q("""SELECT COALESCE(SUM(CASE WHEN side='bid' THEN price*count ELSE (1-price)*count END),0) c,
                                 COALESCE(SUM(fee),0) f FROM fills WHERE mode=?""", (self.mode,))[0]
        pay = self.ledger.q("SELECT COALESCE(SUM(payout),0) p FROM settlements WHERE mode=?", (self.mode,))[0]["p"]
        pos = self.ledger.positions(self.mode)
        exposure = sum(p["cost"] for p in pos.values())
        settled_cost = fills["c"] - exposure
        cash = st - fills["c"] - fills["f"] + pay
        realized = pay - settled_cost - fills["f"]
        self.ledger.db.execute("INSERT INTO equity VALUES(?,?,?,?,?,?,?)",
                               (time.time(), self.mode, cash, exposure, cash + exposure, realized, fills["f"]))

    # --------------------------------------------------------------- cycle
    def cycle(self):
        if (k := self.risk.killed()):
            self.ledger.log("WARN", "killed", k)
            for coid in list(getattr(self.broker, "resting", {})):
                self.broker.cancel(coid)
            self.ledger.kv_set(f"heartbeat:{self.mode}", time.time())
            return
        self.broker.poll_resting()
        if time.time() - self._settle_check > 60:
            self.settle(); self.snapshot(); self._settle_check = time.time()
        now = dt.datetime.now()
        day0 = dt.datetime(now.year, now.month, now.day).timestamp()
        pnl_today, pnl_week = self.pnl_since(day0), self.pnl_since(day0 - 6 * 86400)
        positions = self.ledger.positions(self.mode)
        for m in self.strategy.universe():
            book = self.api.orderbook(m["ticker"])
            for it in self.strategy.decide(m, book, positions):
                it.client_order_id = it.client_order_id or f"pmb-{uuid.uuid4().hex[:20]}"
                why = self.risk.check(it, positions, pnl_today, pnl_week, self.broker.open_orders())
                if why:
                    self.ledger.log("INFO", "reject", why, ticker=it.ticker, reason=it.reason)
                    continue
                res = self.broker.submit(it, maker_fees=self.strategy.maker_fees(m))
                self.ledger.log("INFO", "order", f"{it.side} {it.count}@{it.price} {it.ticker}",
                                result=res, reason=it.reason, edge=it.edge)
                positions = self.ledger.positions(self.mode)
        day = now.strftime("%Y-%m-%d")
        if now.hour == 0 and now.minute >= 5 and self._last_report_day != day:
            txt = report.daily(self.ledger, self.mode)
            notify.send(self.cfg.notify, f"pmbot {self.mode} daily report", txt)
            self._last_report_day = day; self.ledger.kv_set(f"last_report_day:{self.mode}", day)
        self.ledger.kv_set(f"heartbeat:{self.mode}", time.time())

    def run(self, max_cycles: int | None = None):
        self.ledger.log("INFO", "start", f"mode={self.mode} strategy={self.cfg.strategy}")
        n = 0
        while max_cycles is None or n < max_cycles:
            t0 = time.time()
            try:
                self.cycle(); self.failures = 0
            except Exception as e:
                self.failures += 1
                self.ledger.log("ERROR", "cycle", repr(e), tb=traceback.format_exc()[-2000:])
                if self.failures in (3, 10, 50):
                    notify.send(self.cfg.notify, "pmbot errors", f"{self.failures} consecutive failures: {e!r}")
                time.sleep(min(300, 2 ** min(self.failures, 8)))
            n += 1
            time.sleep(max(0.0, self.cfg.loop_seconds - (time.time() - t0)))
