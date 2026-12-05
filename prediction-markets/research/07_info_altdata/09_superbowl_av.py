"""Audio/visual-recognition markets: Super Bowl LX (2026-02-08) 'first halftime song'
(audio recognition) and 'brand airs an ad' (logo/CV recognition). Pull trades for the
YES-resolved markets in the 40 minutes before Kalshi closed them and measure the jump
dynamics (first trade >= 0.90 after last trade < 0.60, time to 0.99, contracts bought
below 0.90 after onset). Output: data/raw/07_info_altdata/superbowl_trades.parquet"""
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import pandas as pd, numpy as np
import pm.kalshi as k

RAW = ROOT / "data/raw/07_info_altdata"


def main():
    mk = pd.read_parquet(RAW / "markets_alt.parquet")
    g = mk[mk.series.isin(["KXFIRSTSUPERBOWLSONG", "KXSUPERBOWLAD"]) & (mk.result == "yes")
           & (mk.close_time < "2026-03")]
    # also the main losing song markets (they crash to 0 when the first song starts)
    g = pd.concat([g, mk[mk.ticker.isin(["KXFIRSTSUPERBOWLSONG-26FEB09-CHA", "KXFIRSTSUPERBOWLSONG-26FEB09-MON"])]])
    rows = []
    for m in g.itertuples():
        ct = pd.Timestamp(m.close_time)
        tr = list(k.trades(ticker=m.ticker, min_ts=int(ct.timestamp()) - 2400, max_ts=int(ct.timestamp()) + 60,
                           historical=True, cache=True))
        for t in tr:
            rows.append({"ticker": m.ticker, "word": m.yes_sub_title, "result": m.result, "close_time": ct,
                         "ts": pd.Timestamp(t["created_time"]), "p": float(t["yes_price_dollars"]),
                         "c": float(t["count_fp"]), "taker": t["taker_side"]})
        print(m.ticker, len(tr), flush=True)
    d = pd.DataFrame(rows).sort_values(["ticker", "ts"])
    d.to_parquet(RAW / "superbowl_trades.parquet")
    out = []
    for tk, x in d.groupby("ticker"):
        x = x.reset_index(drop=True)
        if x.result.iloc[0] != "yes" or len(x) < 3: continue
        below = np.where(x.p.values < 0.80)[0]
        sf = below[-1] + 1 if len(below) else 0
        lows = np.where(x.p.values[:sf] < 0.60)[0]
        if not len(lows) or sf >= len(x): out.append({"ticker": tk, "note": "no clean jump in window"}); continue
        i0 = lows[-1] + 1; t0 = x.ts[i0]; post = x.iloc[i0:]
        dt = lambda th: (post[post.p >= th].ts.iloc[0] - t0).total_seconds() if (post.p >= th).any() else np.nan
        y = post[(post.taker == "yes") & (post.p < 0.9)]
        out.append({"ticker": tk, "t0": t0, "p_before": x.p[i0 - 1], "dt90": dt(.9), "dt99": dt(.99),
                    "ctr_below90_after_t0": y.c.sum(), "gross_below90": (y.c * (1 - y.p)).sum(),
                    "close_minus_t0_s": (x.close_time.iloc[0] - t0).total_seconds()})
    pd.set_option("display.width", 220)
    print(pd.DataFrame(out).to_string())


if __name__ == "__main__":
    main()
