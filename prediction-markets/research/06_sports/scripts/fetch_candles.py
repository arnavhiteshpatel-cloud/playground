"""Fetch 1-min candles for both team markets of each settled game event, window
[start-24h-15m, start+4.5h], via the batch endpoint (2 events per call when they share
start time). Stores compact per-minute rows in parquet parts (resumable).
Usage: python fetch_candles.py SERIES [max_events]
"""
import sys, json, time, random
from pathlib import Path
ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
import pandas as pd, numpy as np
from pm import kalshi

OUT = ROOT / "data" / "raw" / "06_sports"
PRE, POST = 24 * 3600 + 15 * 60, int(4.5 * 3600)


def f(x):
    try: return float(x)
    except (TypeError, ValueError): return np.nan


def compact(tk, cs):
    rows = []
    for c in cs:
        b, a, p = c.get("yes_bid", {}), c.get("yes_ask", {}), c.get("price", {})
        rows.append((tk, int(c["end_period_ts"]), f(b.get("open_dollars")), f(b.get("close_dollars")),
                     f(b.get("low_dollars")), f(a.get("open_dollars")), f(a.get("close_dollars")),
                     f(a.get("high_dollars")), f(p.get("close_dollars")), f(p.get("high_dollars")), f(p.get("low_dollars")),
                     f(c.get("volume_fp")), f(c.get("open_interest_fp"))))
    return rows


COLS = ["ticker", "ts", "bid_o", "bid_c", "bid_l", "ask_o", "ask_c", "ask_h", "px_c", "px_h", "px_l", "vol", "oi"]


def main(series, max_events=None):
    ev = pd.read_parquet(OUT / "events.parquet")
    ev = ev[ev.series == series].sort_values("start_ts")
    if max_events and len(ev) > max_events:
        ev = ev.sample(max_events, random_state=0).sort_values("start_ts")
    partdir = OUT / "candles" / series; partdir.mkdir(parents=True, exist_ok=True)
    done = set()
    for p in partdir.glob("*.parquet"):
        done |= set(pd.read_parquet(p, columns=["event_ticker"]).event_ticker.unique())
    donefile = partdir / "_done.txt"
    if donefile.exists(): done |= set(donefile.read_text().split())
    todo = ev[~ev.event_ticker.isin(done)]
    print(series, "events", len(ev), "todo", len(todo), flush=True)
    groups = []
    for st, g in todo.groupby("start_ts"):
        recs = g.to_dict("records")
        for i in range(0, len(recs), 2): groups.append(recs[i:i + 2])
    buf, pend, n, t0 = [], [], 0, time.time()

    def flush(buf, pend):
        if buf:
            pd.DataFrame(buf, columns=COLS + ["event_ticker"]).to_parquet(partdir / f"part_{int(time.time()*1000)}.parquet")
        with open(donefile, "a") as fh:
            for e in pend: fh.write(e + "\n")
    for grp in groups:
        st = int(grp[0]["start_ts"])
        tks, emap = [], {}
        for r in grp:
            for tk in r["tickers"].split(","):
                tks.append(tk); emap[tk] = r["event_ticker"]
        try:
            d = kalshi.batch_candlesticks(tks, st - PRE, st + POST, 1)
        except Exception as e:
            print("ERR", grp[0]["event_ticker"], str(e)[:200], flush=True); continue
        for tk, cs in d.items():
            for row in compact(tk, cs): buf.append(row + (emap.get(tk, ""),))
        pend += [r["event_ticker"] for r in grp]
        n += 1
        if len(buf) > 200000 or n % 200 == 0:
            flush(buf, pend); buf, pend = [], []
            print(series, n, "/", len(groups), f"{(time.time()-t0)/n:.2f}s/req", flush=True)
    flush(buf, pend)
    print(series, "DONE", n, flush=True)


if __name__ == "__main__":
    main(sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else None)
