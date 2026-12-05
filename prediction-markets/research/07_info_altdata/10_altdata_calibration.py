"""Calibration of alt-data series at fixed horizons before close, with executable quotes.
Series: KXRT (Rotten Tomatoes 'above X' ladders), KXNETFLIXRANKSHOW/MOVIE (#1 on weekly
Top-10), KXSPOTIFYD (#1 daily song). For horizon H (hours before close), quote = last
hourly candle ending in (close-H-6h, close-H]. PnL per contract for buy-YES-at-ask and
buy-NO-at-(1-bid), Kalshi taker fee 0.07*P*(1-P). Reports calibration table and the
best/worst band per side, with an event-clustered bootstrap CI (markets in one event are
mutually exclusive or nested, so they are not independent).
"""
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import numpy as np, pandas as pd
from pm.stats import bootstrap_ci

RAW = ROOT / "data/raw/07_info_altdata"
fee = lambda p: 0.07 * p * (1 - p)


def panel(series, H):
    mk = pd.read_parquet(RAW / "markets_alt.parquet")
    mk = mk[mk.series.isin(series) & mk.result.isin(["yes", "no"])].copy()
    mk["close_ts"] = pd.to_datetime(mk.close_time, format="ISO8601", utc=True).map(lambda t: int(t.timestamp()))
    c = pd.read_parquet(RAW / "alt_candles_hourly.parquet").merge(
        mk[["ticker", "event_ticker", "series", "result", "close_ts", "volume_fp"]], on="ticker")
    dec = c.close_ts - H * 3600
    q = c[(c.end_ts <= dec) & (c.end_ts > dec - 6 * 3600) & (c.bid_close > 0) & (c.ask_close < 1)
          & (c.ask_close >= c.bid_close)]
    q = q.sort_values("end_ts").groupby("ticker").tail(1).copy()
    q["y"] = (q.result == "yes").astype(int)
    q["mid"] = (q.ask_close + q.bid_close) / 2
    q["pnl_yes"] = q.y - q.ask_close - fee(q.ask_close)
    q["pnl_no"] = (1 - q.y) - (1 - q.bid_close) - fee(q.bid_close)
    return q


def ev_ci(s, col):
    e = s.groupby("event_ticker")[col].sum()
    n = s.groupby("event_ticker")[col].size()
    # ratio estimator: per-contract mean with events resampled
    rng = np.random.default_rng(0); ids = np.arange(len(e)); vals = []
    for _ in range(3000):
        b = rng.integers(0, len(e), len(e)); vals.append(e.values[b].sum() / n.values[b].sum())
    return np.round(np.quantile(vals, [.025, .975]), 4)


def main():
    for series in (["KXRT"], ["KXNETFLIXRANKSHOW", "KXNETFLIXRANKMOVIE"], ["KXSPOTIFYD"]):
        for H in (72, 24, 4):
            q = panel(series, H)
            if len(q) < 30: print(series, H, "too few", len(q)); continue
            print(f"\n=== {series} H={H}h: markets={len(q)} events={q.event_ticker.nunique()} median spread={(q.ask_close-q.bid_close).median():.3f}")
            q["b"] = pd.cut(q.mid, [0, .05, .15, .3, .5, .7, .85, .95, 1])
            t = q.groupby("b", observed=True).agg(n=("y", "size"), mid=("mid", "mean"), yes=("y", "mean"),
                                                  pnl_yes=("pnl_yes", "mean"), pnl_no=("pnl_no", "mean"))
            print(t.round(3).to_string())
            for col in ("pnl_yes", "pnl_no"):
                print(f"  all-markets {col}: mean {q[col].mean():.4f} event-CI {ev_ci(q, col)}")
            # longshot NO (bid <= 0.15) and favourite YES (ask >= 0.85)
            s1 = q[q.bid_close <= 0.15]; s2 = q[q.ask_close >= 0.85]
            if len(s1) > 20: print(f"  buy NO when bid<=0.15: n={len(s1)} mean {s1.pnl_no.mean():.4f} CI {ev_ci(s1,'pnl_no')}")
            if len(s2) > 20: print(f"  buy YES when ask>=0.85: n={len(s2)} mean {s2.pnl_yes.mean():.4f} CI {ev_ci(s2,'pnl_yes')}")


if __name__ == "__main__":
    main()
