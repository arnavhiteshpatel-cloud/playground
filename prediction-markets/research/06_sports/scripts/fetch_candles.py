"""Fetch 1-min Kalshi candles for ONE team market per settled game event (ticker A =
alphabetically first; side B is traded as NO on A at 1 - bid_A), window
[start-24h-5m, start+150m] (1,595 periods).
 - markets settled after the historical cutoff: batch endpoint, packed (<=10,000 periods/request)
 - markets settled before the cutoff: GET /historical/markets/{ticker}/candlesticks (1 req/market;
   the batch endpoint returns nothing for archived markets).
Compact rows -> data/raw/06_sports/candles/<series>/*.parquet ; resumable via _done.txt
Usage: python fetch_candles.py SERIES [max_hist_events]
"""
import sys, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
import pandas as pd, numpy as np
from pm import kalshi

OUT = ROOT / "data" / "raw" / "06_sports"
PRE, POST = 24 * 3600 + 5 * 60, 150 * 60
COLS = ["ticker", "ts", "bid_o", "bid_c", "bid_l", "ask_o", "ask_c", "ask_h", "px_c", "px_h", "px_l", "vol", "oi"]


def f(x):
    try: return float(x)
    except (TypeError, ValueError): return np.nan


def g(d, k):
    """historical-tier candles use 'close'/'volume'; live tier uses 'close_dollars'/'volume_fp'"""
    d = d or {}
    return f(d.get(k + "_dollars", d.get(k)))


def compact(tk, cs):
    return [(tk, int(c["end_period_ts"]), g(c.get("yes_bid"), "open"), g(c.get("yes_bid"), "close"),
             g(c.get("yes_bid"), "low"), g(c.get("yes_ask"), "open"), g(c.get("yes_ask"), "close"),
             g(c.get("yes_ask"), "high"), g(c.get("price"), "close"), g(c.get("price"), "high"), g(c.get("price"), "low"),
             f(c.get("volume_fp", c.get("volume"))), f(c.get("open_interest_fp", c.get("open_interest")))) for c in cs]


def pack(recs):
    groups, cur = [], []
    for r in recs:
        trial = cur + [r]
        span = (max(x["start_ts"] for x in trial) + POST - min(x["start_ts"] for x in trial) + PRE) / 60
        if cur and (span * len(trial) > 9900 or len(trial) > 100):
            groups.append(cur); cur = [r]
        else: cur = trial
    if cur: groups.append(cur)
    return groups


def main(series, max_hist=None):
    co = kalshi.to_ts(kalshi.cutoff()["market_settled_ts"])
    m = pd.read_parquet(OUT / "markets.parquet", columns=["ticker", "settlement_ts"])
    sts = dict(zip(m.ticker, pd.to_datetime(m.settlement_ts, utc=True, format="ISO8601").map(lambda x: x.timestamp())))
    ev = pd.read_parquet(OUT / "events.parquet")
    ev = ev[ev.series == series].sort_values("start_ts").copy()
    ev["tk"] = ev.tickers.str.split(",").str[0]
    ev["live"] = ev.tk.map(sts) >= co
    live = ev[ev.live]; hist = ev[~ev.live]
    if max_hist and len(hist) > max_hist: hist = hist.sample(max_hist, random_state=0).sort_values("start_ts")
    partdir = OUT / "candles" / series; partdir.mkdir(parents=True, exist_ok=True)
    donefile = partdir / "_done.txt"
    done = set(donefile.read_text().split()) if donefile.exists() else set()
    buf, pend, t0, n = [], [], time.time(), 0

    def flush():
        nonlocal buf, pend
        if buf: pd.DataFrame(buf, columns=COLS + ["event_ticker"]).to_parquet(partdir / f"p_{int(time.time()*1000)}.parquet")
        if pend:
            with open(donefile, "a") as fh: fh.write("\n".join(pend) + "\n")
        buf, pend = [], []

    lg = pack(live[~live.event_ticker.isin(done)].to_dict("records"))
    hl = hist[~hist.event_ticker.isin(done)].to_dict("records")
    print(series, "live events", len(live), "batch reqs", len(lg), "| hist events", len(hl), flush=True)
    for grp in lg:
        lo = min(x["start_ts"] for x in grp) - PRE; hi = max(x["start_ts"] for x in grp) + POST
        emap = {r["tk"]: r["event_ticker"] for r in grp}
        try: d = kalshi.batch_candlesticks(list(emap), lo, hi, 1)
        except Exception as e: print("ERR", str(e)[:200], flush=True); continue
        for tk, cs in d.items():
            st = [r["start_ts"] for r in grp if r["tk"] == tk][0]
            buf += [row + (emap[tk],) for row in compact(tk, cs) if st - PRE <= row[1] <= st + POST]
        pend += list(emap.values()); n += 1
        if n % 20 == 0: flush(); print(series, "batch", n, f"{(time.time()-t0)/n:.2f}s/req", flush=True)
    flush()
    for r in hl:
        try: cs = kalshi.candlesticks(series, r["tk"], r["start_ts"] - PRE, r["start_ts"] + POST, 1, historical=True)
        except Exception as e: print("ERR", r["tk"], str(e)[:200], flush=True); continue
        buf += [row + (r["event_ticker"],) for row in compact(r["tk"], cs)]
        pend.append(r["event_ticker"]); n += 1
        if n % 100 == 0: flush(); print(series, "hist", n, f"{(time.time()-t0)/n:.2f}s/req", flush=True)
    flush()
    print(series, "DONE", n, flush=True)


if __name__ == "__main__":
    main(sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else None)
