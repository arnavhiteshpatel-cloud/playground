"""SQLite ledger: every intent, order, fill, settlement and equity snapshot.
One file, append-mostly, safe to inspect with any SQLite browser."""
from __future__ import annotations
import json, sqlite3, time
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS events(ts REAL, level TEXT, kind TEXT, msg TEXT, data TEXT);
CREATE TABLE IF NOT EXISTS orders(client_order_id TEXT PRIMARY KEY, ts REAL, mode TEXT, strategy TEXT,
  ticker TEXT, event_ticker TEXT, side TEXT, price REAL, count REAL, tif TEXT, status TEXT,
  exchange_order_id TEXT, filled REAL DEFAULT 0, reason TEXT, model_prob REAL, edge REAL);
CREATE TABLE IF NOT EXISTS fills(fill_id TEXT PRIMARY KEY, ts REAL, mode TEXT, client_order_id TEXT,
  ticker TEXT, event_ticker TEXT, side TEXT, price REAL, count REAL, fee REAL, is_taker INTEGER);
CREATE TABLE IF NOT EXISTS settlements(ticker TEXT, ts REAL, mode TEXT, result TEXT, yes_qty REAL,
  no_qty REAL, payout REAL, PRIMARY KEY(ticker, mode));
CREATE TABLE IF NOT EXISTS equity(ts REAL, mode TEXT, cash REAL, exposure REAL, mtm_value REAL,
  realized_pnl REAL, fees REAL);
CREATE TABLE IF NOT EXISTS kv(k TEXT PRIMARY KEY, v TEXT);
CREATE INDEX IF NOT EXISTS ix_fills_ticker ON fills(ticker);
CREATE INDEX IF NOT EXISTS ix_orders_status ON orders(status);
"""


class Ledger:
    def __init__(self, path: Path):
        self.db = sqlite3.connect(str(path), timeout=30, isolation_level=None)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.executescript(SCHEMA)

    def log(self, level: str, kind: str, msg: str, **data):
        self.db.execute("INSERT INTO events VALUES(?,?,?,?,?)",
                        (time.time(), level, kind, msg, json.dumps(data, default=str)))

    def q(self, sql: str, args=()):
        cur = self.db.execute(sql, args)
        cols = [c[0] for c in cur.description] if cur.description else []
        return [dict(zip(cols, r)) for r in cur.fetchall()]

    def kv_get(self, k, default=None):
        r = self.db.execute("SELECT v FROM kv WHERE k=?", (k,)).fetchone()
        return json.loads(r[0]) if r else default

    def kv_set(self, k, v):
        self.db.execute("INSERT OR REPLACE INTO kv VALUES(?,?)", (k, json.dumps(v)))

    def has_order(self, client_order_id: str) -> bool:
        return self.db.execute("SELECT 1 FROM orders WHERE client_order_id=?", (client_order_id,)).fetchone() is not None

    def has_ticker_order(self, ticker: str, mode: str | None = None) -> bool:
        """True if any order was ever submitted for this market (one attempt per market rules)."""
        if mode:
            r = self.db.execute("SELECT 1 FROM orders WHERE ticker=? AND mode=? LIMIT 1", (ticker, mode))
        else:
            r = self.db.execute("SELECT 1 FROM orders WHERE ticker=? LIMIT 1", (ticker,))
        return r.fetchone() is not None

    def add_order(self, **o):
        cols = ",".join(o); qs = ",".join("?" * len(o))
        self.db.execute(f"INSERT INTO orders({cols}) VALUES({qs})", tuple(o.values()))

    def update_order(self, client_order_id, **fields):
        sets = ",".join(f"{k}=?" for k in fields)
        self.db.execute(f"UPDATE orders SET {sets} WHERE client_order_id=?", (*fields.values(), client_order_id))

    def add_fill(self, **f):
        cols = ",".join(f); qs = ",".join("?" * len(f))
        self.db.execute(f"INSERT OR IGNORE INTO fills({cols}) VALUES({qs})", tuple(f.values()))

    def positions(self, mode: str) -> dict:
        """Net position per ticker from fills minus settled tickers.
        side 'bid' = bought YES, 'ask' = bought NO (cost = (1-price) per contract)."""
        rows = self.q("""SELECT f.ticker, f.event_ticker, f.side, SUM(f.count) n,
                         SUM(CASE WHEN f.side='bid' THEN f.price*f.count ELSE (1-f.price)*f.count END) cost,
                         SUM(f.fee) fees
                         FROM fills f LEFT JOIN settlements s ON s.ticker=f.ticker AND s.mode=f.mode
                         WHERE f.mode=? AND s.ticker IS NULL GROUP BY f.ticker, f.side""", (mode,))
        pos = {}
        for r in rows:
            p = pos.setdefault(r["ticker"], {"event_ticker": r["event_ticker"], "yes": 0.0, "no": 0.0,
                                             "cost": 0.0, "fees": 0.0})
            p["yes" if r["side"] == "bid" else "no"] += r["n"]
            p["cost"] += r["cost"]; p["fees"] += r["fees"]
        return pos
