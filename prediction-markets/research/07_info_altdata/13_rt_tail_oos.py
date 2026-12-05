"""Rotten-Tomatoes ladder 'tail harvesting' -- chronological out-of-sample test.

Hypothesis (from 10_altdata_calibration, i.e. found on a first look at ~38 events, so it
must be re-tested): 24 h before settlement (Sunday ~10:00 ET; settles Monday 10:00 ET on
the Tomatometer), strikes far from the current score are near-certain, yet still quoted at
ask 0.85-0.99 / bid 0.01-0.15. Buying the near-certain side earns a small premium.

Rule fixed a priori (no tuning): at H in {24, 48} h before close, for every strike with an
executable quote, buy YES at ask if ask >= 0.85, buy NO at 1-bid if bid <= 0.15.
Fee = 0.07*P*(1-P) per contract (series KXRT fee_type quadratic, multiplier 1 -- check).
Split: TRAIN = events closing before 2026-07-01, TEST = on/after (touched once).
Capacity proxy: hourly traded volume of the market in the decision hour (we do not have
historical order-book depth); fills capped at 20% of that hour's volume, max 500 ctr.
"""
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import numpy as np, pandas as pd
from pm.stats import bootstrap_ci, summarize_trades
import pm.kalshi as k

RAW = ROOT / "data/raw/07_info_altdata"
SPLIT = pd.Timestamp("2026-07-01", tz="UTC")
fee = lambda p: 0.07 * p * (1 - p)


def trades_for(H):
    mk = pd.read_parquet(RAW / "markets_alt.parquet")
    mk = mk[(mk.series == "KXRT") & mk.result.isin(["yes", "no"])].copy()
    mk["ct"] = pd.to_datetime(mk.close_time, format="ISO8601", utc=True)
    mk["close_ts"] = mk.ct.map(lambda t: int(t.timestamp()))
    c = pd.read_parquet(RAW / "alt_candles_hourly.parquet").merge(
        mk[["ticker", "event_ticker", "result", "close_ts", "ct"]], on="ticker")
    dec = c.close_ts - H * 3600
    q = c[(c.end_ts <= dec) & (c.end_ts > dec - 6 * 3600) & (c.bid_close > 0) & (c.ask_close < 1)
          & (c.ask_close >= c.bid_close)].sort_values("end_ts").groupby("ticker").tail(1).copy()
    # volume in the 24h before decision as capacity proxy
    vol24 = c[(c.end_ts <= dec) & (c.end_ts > dec - 24 * 3600)].groupby("ticker").vol.sum()
    q["vol24"] = q.ticker.map(vol24).fillna(0)
    q["y"] = (q.result == "yes").astype(int)
    a = q[q.ask_close >= 0.85].assign(side="YES", px=lambda d: d.ask_close, win=lambda d: d.y)
    b = q[q.bid_close <= 0.15].assign(side="NO", px=lambda d: 1 - d.bid_close, win=lambda d: 1 - d.y)
    t = pd.concat([a, b])
    t["pnl"] = t.win - t.px - fee(t.px)
    t["ret"] = t.pnl / t.px
    t["size"] = np.minimum(500, 0.2 * t.vol24 / 24 * 6)  # ~20% of 6h-equivalent volume
    return t


def main():
    for H in (24, 48):
        t = trades_for(H)
        print(f"\n===== H={H}h: {len(t)} trades, {t.event_ticker.nunique()} events")
        for name, s in (("TRAIN", t[t.ct < SPLIT]), ("TEST", t[t.ct >= SPLIT])):
            if not len(s): continue
            e = s.groupby("event_ticker").pnl.sum(); n = s.groupby("event_ticker").size()
            rng = np.random.default_rng(1)
            bs = [e.values[i].sum() / n.values[i].sum() for i in (rng.integers(0, len(e), len(e)) for _ in range(3000))]
            print(f" {name}: n={len(s)} events={len(e)} mean pnl/ctr={s.pnl.mean():.4f} event-cluster CI95={np.round(np.quantile(bs,[.025,.975]),4)}"
                  f" win={s.win.mean():.3f} mean px={s.px.mean():.3f} mean ret/$={s.ret.mean():.4f} worst={s.pnl.min():.3f}")
            print("   by side:", s.groupby("side").pnl.agg(["size", "mean"]).round(4).to_dict())
            d = (s.pnl * s["size"])
            print(f"   size-capped $: total={d.sum():.1f} over {s.ct.dt.to_period('M').nunique()} months;"
                  f" capital per event (sum px*size) median={s.groupby('event_ticker').apply(lambda g:(g.px*g['size']).sum()).median():.0f}")
        S = summarize_trades(t[t.ct >= SPLIT].pnl, t[t.ct >= SPLIT].ct)
        print("  TEST summary (per contract):", {k_: v for k_, v in S.items() if k_ in ("n_trades","total_net","mean_per_trade","mean_ci95","win_rate","avg_win","avg_loss","profit_factor","max_drawdown","pct_months_profitable","worst_month")})
        losers = t[t.win == 0]
        print("  losing trades:", losers[["ticker", "side", "px", "ct"]].to_string() if len(losers) else "none")


if __name__ == "__main__":
    main()
