"""Plain-text daily/weekly performance reports from the ledger."""
from __future__ import annotations
import time


def daily(ledger, mode: str, days: int = 1) -> str:
    since = time.time() - days * 86400
    f = ledger.q("""SELECT COUNT(*) n, COALESCE(SUM(count),0) c, COALESCE(SUM(fee),0) fee,
                    COALESCE(SUM(CASE WHEN side='bid' THEN price*count ELSE (1-price)*count END),0) cost
                    FROM fills WHERE mode=? AND ts>=?""", (mode, since))[0]
    s = ledger.q("""SELECT COUNT(*) n, COALESCE(SUM(payout),0) p FROM settlements WHERE mode=? AND ts>=?""",
                 (mode, since))[0]
    e = ledger.q("SELECT * FROM equity WHERE mode=? ORDER BY ts DESC LIMIT 1", (mode,))
    errs = ledger.q("SELECT COUNT(*) n FROM events WHERE level IN ('ERROR','CRITICAL') AND ts>=?", (since,))[0]["n"]
    eq = e[0] if e else {}
    return (f"[{mode}] last {days}d: fills={f['n']} contracts={f['c']:.0f} cost=${f['cost']:.2f} "
            f"fees=${f['fee']:.2f} | settlements={s['n']} payout=${s['p']:.2f} | "
            f"equity=${eq.get('mtm_value', 0):.2f} (cash ${eq.get('cash', 0):.2f}, exposure ${eq.get('exposure', 0):.2f}) "
            f"realized=${eq.get('realized_pnl', 0):.2f} | errors={errs}")
