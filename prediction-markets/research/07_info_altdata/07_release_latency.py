"""Official-release latency: how fast do Kalshi markets reprice after a scheduled
government data release (BLS CPI / Employment Situation, DOL jobless claims at
08:30:00 ET)? Pull every trade in [08:29:00, 08:35:00] ET for each strike of recent
events and measure the time from 08:30:00.000 to (a) first trade, (b) first trade at
the post-release settled side (>=0.90 or <=0.10 on strikes that end decisively).
Output: data/raw/07_info_altdata/release_trades.parquet + printed table.
"""
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import pandas as pd, numpy as np
import pm.kalshi as k

RAW = ROOT / "data/raw/07_info_altdata"
SERIES = ["KXJOBLESSCLAIMS", "KXCPI", "KXPAYROLLS"]
N_EVENTS = 3


def main():
    rows, summ = [], []
    for s in SERIES:
        ms = list(k.markets(series_ticker=s, status="settled"))
        df = pd.DataFrame(ms)
        if not len(df): continue
        df["ct"] = pd.to_datetime(df.close_time, format="ISO8601", utc=True)
        evs = df.groupby("event_ticker").ct.max().sort_values().index[-N_EVENTS:]
        for ev in evs:
            g = df[df.event_ticker == ev]
            # release instant = 08:30 ET on the market's close date (markets close at release)
            ct = g.ct.max().tz_convert("America/New_York")
            rel = pd.Timestamp(ct.date().isoformat() + " 08:30:00", tz="America/New_York")
            if abs((ct - rel).total_seconds()) > 6 * 3600:
                # close may be later than the release; still use 08:30 of the close date
                pass
            for m in g.itertuples():
                tr = list(k.trades(ticker=m.ticker, min_ts=int(rel.timestamp()) - 60,
                                   max_ts=int(rel.timestamp()) + 300, historical=False))
                for t in tr:
                    rows.append({"series": s, "event": ev, "ticker": m.ticker, "release": rel,
                                 "ts": pd.Timestamp(t["created_time"]), "p": float(t["yes_price_dollars"]),
                                 "c": float(t["count_fp"]), "taker": t["taker_side"], "result": m.result,
                                 "close_time": m.close_time})
            print(s, ev, rel, "markets", len(g), flush=True)
    d = pd.DataFrame(rows)
    d.to_parquet(RAW / "release_trades.parquet")
    if not len(d):
        print("no trades"); return
    d["dt"] = (d.ts - d.release.dt.tz_convert("UTC")).dt.total_seconds()
    for (ev, tk), g in d.groupby(["event", "ticker"]):
        g = g.sort_values("ts")
        pre = g[g.dt < 0]; post = g[g.dt >= 0]
        res = g.result.iloc[0]
        tgt = post[(post.p >= 0.9)] if res == "yes" else post[(post.p <= 0.1)]
        summ.append({"event": ev, "ticker": tk, "result": res, "close_time": g.close_time.iloc[0],
                     "n_pre": len(pre), "last_pre_p": pre.p.iloc[-1] if len(pre) else np.nan,
                     "first_post_dt": post.dt.iloc[0] if len(post) else np.nan,
                     "first_decisive_dt": tgt.dt.iloc[0] if len(tgt) else np.nan,
                     "n_post_5s": int((post.dt <= 5).sum()), "ctr_post_5s": float(post[post.dt <= 5].c.sum())})
    S = pd.DataFrame(summ)
    S.to_parquet(RAW / "release_latency_summary.parquet")
    pd.set_option("display.width", 200)
    print(S.to_string())


if __name__ == "__main__":
    main()
