"""Pre-event calibration of Kalshi Mentions markets with executable quotes.

Decision time per event D = start of the first hour in which any YES-resolving market of
the event traded >= 0.95 after its previous hourly ask was < 0.80 (i.e. the hour the event
'went live'), so D is strictly before any in-event resolution. (A live trader would use the
scheduled start; D is a proxy for it - stated limitation.) Quote = last hourly candle that
ended at or before D (and within 12 h of it) with 0 < bid <= ask < 1.
Strategies evaluated per contract, taker fees 0.07*P*(1-P):
  BUY_NO_ALL   buy NO at 1-bid on every market            (naive 'nothing happens')
  BUY_NO_band  buy NO when bid in [lo, hi]
  BUY_YES_band buy YES at ask when ask in [lo, hi]
Bands chosen on TRAIN (events closed before 2026-07-01), evaluated once on TEST (after).
"""
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import numpy as np, pandas as pd
from pm.stats import bootstrap_ci, summarize_trades

RAW = ROOT / "data/raw/07_info_altdata"
SPLIT = "2026-07-01"
fee = lambda p: 0.07 * p * (1 - p)


def build():
    mk = pd.read_parquet(RAW / "markets_mentions.parquet")
    mk = mk[mk.result.isin(["yes", "no"])].copy()
    mk = mk[~mk.yes_sub_title.fillna("").str.contains("not qualify|No mention", case=False)]
    c = pd.read_parquet(RAW / "mention_candles_hourly.parquet")
    c = c[c.ticker.isin(mk.ticker)].merge(mk[["ticker", "event_ticker", "result"]], on="ticker")
    c = c.sort_values(["ticker", "end_ts"])
    c["prev_ask"] = c.groupby("ticker").ask_close.shift(1)
    trig = c[(c.result == "yes") & (c.p_high >= 0.95) & (c.prev_ask < 0.80)]
    D = (trig.groupby("event_ticker").end_ts.min() - 3600).rename("D")
    c = c.merge(D, left_on="event_ticker", right_index=True)
    q = c[(c.end_ts <= c.D) & (c.end_ts > c.D - 12 * 3600) & (c.bid_close > 0) & (c.ask_close < 1)
          & (c.ask_close >= c.bid_close)]
    q = q.sort_values("end_ts").groupby("ticker").tail(1)
    q = q.merge(mk[["ticker", "series", "close_time", "volume_fp", "yes_sub_title"]], on="ticker")
    q["y"] = (q.result == "yes").astype(int)
    q["mid"] = (q.ask_close + q.bid_close) / 2
    q["spread"] = q.ask_close - q.bid_close
    q["Dt"] = pd.to_datetime(q.D, unit="s", utc=True)
    return q


def strat(q, side, lo, hi):
    if side == "NO":
        s = q[(q.bid_close >= lo) & (q.bid_close <= hi)]
        pnl = (1 - s.y) - (1 - s.bid_close) - fee(s.bid_close)
    else:
        s = q[(q.ask_close >= lo) & (q.ask_close <= hi)]
        pnl = s.y - s.ask_close - fee(s.ask_close)
    return s.assign(pnl=pnl)


def main():
    q = build()
    q.to_parquet(RAW / "mention_calibration_panel.parquet")
    print("markets", len(q), "events", q.event_ticker.nunique(), "series", q.series.nunique(),
          "range", q.Dt.min(), q.Dt.max())
    q["b"] = pd.cut(q.mid, [0, .05, .1, .2, .3, .4, .5, .6, .7, .8, .9, .95, 1])
    cal = q.groupby("b", observed=True).agg(n=("y", "size"), mid=("mid", "mean"), ask=("ask_close", "mean"),
                                            bid=("bid_close", "mean"), yes_rate=("y", "mean"))
    cal["yes_ci_lo"] = [bootstrap_ci(q[q.b == b].y.values)[0] for b in cal.index]
    cal["yes_ci_hi"] = [bootstrap_ci(q[q.b == b].y.values)[1] for b in cal.index]
    print(cal.round(3).to_string())
    print("median spread", q.spread.median())
    tr, te = q[q.Dt < SPLIT], q[q.Dt >= SPLIT]
    print("train", len(tr), "test", len(te))
    grid = []
    bands = [(.01, .1), (.1, .2), (.2, .35), (.35, .5), (.5, .65), (.65, .8), (.8, .95), (.01, .3), (.7, .99)]
    for side in ["NO", "YES"]:
        for lo, hi in bands:
            s = strat(tr, side, lo, hi)
            grid.append({"side": side, "lo": lo, "hi": hi, "n": len(s), "mean": s.pnl.mean(),
                         "ci": np.round(bootstrap_ci(s.pnl.values, block=None), 4) if len(s) > 10 else None})
    G = pd.DataFrame(grid)
    print("TRAIN grid (per contract, after fees) -- %d variants tried" % len(G))
    print(G.round(4).to_string())
    best = G[G.n >= 100].sort_values("mean", ascending=False).iloc[0]
    print("selected on train:", dict(best))
    s = strat(te, best.side, best.lo, best.hi)
    print("TEST (touched once): n=%d mean/ctr=%.4f CI95=%s" % (len(s), s.pnl.mean(), np.round(bootstrap_ci(s.pnl.values), 4)))
    # event-clustered CI (markets within an event are correlated)
    ev = s.groupby("event_ticker").pnl.mean()
    print("  event-level mean %.4f CI95 %s (n_events=%d)" % (ev.mean(), np.round(bootstrap_ci(ev.values), 4), len(ev)))
    base = strat(te, "NO", 0.0, 1.0)
    print("TEST baseline BUY_NO_ALL: n=%d mean/ctr=%.4f CI95=%s" % (len(base), base.pnl.mean(), np.round(bootstrap_ci(base.pnl.values), 4)))
    # per-series view (all data) for the selected rule
    s_all = strat(q, best.side, best.lo, best.hi)
    print(s_all.groupby("series").pnl.agg(["size", "mean"]).sort_values("size", ascending=False).head(20).round(3))
    S = summarize_trades(s.pnl, s.Dt)
    print({k_: (round(v, 4) if isinstance(v, float) else v) for k_, v in S.items() if k_ != "monthly"})


if __name__ == "__main__":
    main()
