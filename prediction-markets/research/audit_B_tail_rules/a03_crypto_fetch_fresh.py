"""Audit B, claim (2): fetch 1-min candles for 15-min crypto markets that Team 02 never used:
SOL/XRP 2026-10-05..10-31 (live tier, batch endpoint).  Dec 4-5 candles already exist in Team 02's raw dir
(read-only reuse).  Writes data/raw/audit_B_tail_rules/candles15m/<tag>_<day>.parquet (resumable).
All HTTP via pm.kalshi -> pm.http (shared global rate limit)."""
import sys, os
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import numpy as np, pandas as pd
from pm import kalshi as k

RAW2 = ROOT / "data/raw/02_kalshi_crypto"
OUT = ROOT / "data/raw/audit_B_tail_rules/candles15m"; OUT.mkdir(parents=True, exist_ok=True)
MAXP = 10000


def g(d, key):
    v = (d or {}).get(key + "_dollars", (d or {}).get(key))
    return float(v) if v not in (None, "") else np.nan


def flat(tk, cs):
    rows = []
    for c in cs:
        b, a, p = c.get("yes_bid") or {}, c.get("yes_ask") or {}, c.get("price") or {}
        rows.append(dict(ticker=tk, end_ts=int(c["end_period_ts"]), bid_o=g(b, "open"), bid_h=g(b, "high"),
                         bid_l=g(b, "low"), bid_c=g(b, "close"), ask_o=g(a, "open"), ask_h=g(a, "high"),
                         ask_l=g(a, "low"), ask_c=g(a, "close"), px_c=g(p, "close"), px_mean=g(p, "mean"),
                         vol=float(c.get("volume_fp", c.get("volume")) or 0),
                         oi=float(c.get("open_interest_fp", c.get("open_interest")) or 0)))
    return rows


def main(series, d0, d1):
    mk = pd.concat([pd.read_parquet(RAW2 / f"markets_{s}.parquet") for s in series])
    mk = mk[mk.result.isin(["yes", "no"])]
    mk["day"] = mk.close_time.dt.strftime("%Y-%m-%d")
    tag = "-".join(x.replace("KX", "").replace("15M", "") for x in series)
    for day in sorted(mk.day.unique()):
        if not (d0 <= day <= d1): continue
        f = OUT / f"{tag}_{day}.parquet"
        if f.exists(): continue
        items = list(mk[mk.day == day].sort_values("close_time").itertuples())
        rows, i = [], 0
        while i < len(items):
            j = i + 1
            while j < len(items):
                t0 = min(x.open_time for x in items[i:j + 1]).timestamp() - 60
                t1 = max(x.close_time for x in items[i:j + 1]).timestamp()
                if (j + 1 - i) * ((t1 - t0) / 60 + 1) > MAXP or (j + 1 - i) > 100: break
                j += 1
            ch = items[i:j]
            res = k.batch_candlesticks([x.ticker for x in ch], int(min(x.open_time for x in ch).timestamp() - 60),
                                       int(max(x.close_time for x in ch).timestamp()), 1, cache=True)
            for tk, cs in res.items(): rows += flat(tk, cs)
            i = j
        pd.DataFrame(rows).to_parquet(f)
        print(day, len(items), len(rows), flush=True)


if __name__ == "__main__":
    main(["KXSOL15M", "KXXRP15M"], "2026-10-05", "2026-10-31")
