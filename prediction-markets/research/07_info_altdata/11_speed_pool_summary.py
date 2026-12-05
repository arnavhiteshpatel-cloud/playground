"""Summaries for Q1 (speed) used in REPORT.md:
 - jump dynamics (onset -> 0.90/0.95/0.99) from 02's jumps.parquet, by family
 - 'speed pool': fee-net gross profit of YES-taker buys in windows after onset
 - monthly count of YES-resolved Mentions markets (vol>=1500) by family -> rough upper
   bound of the late-entrant pool (3-60 s after onset) per month, now vs. H1-2026
 - false-positive rate: markets that spiked <0.6 -> >=0.95 within an hour but resolved NO
"""
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import numpy as np, pandas as pd
from pm.stats import bootstrap_ci

RAW = ROOT / "data/raw/07_info_altdata"


def fam(s):
    return np.select([s.str.contains("EARN"), s.str.contains("TRUMP|PRES|DJT"),
                      s.str.contains("NFL|NBA|MLB|NCAA|NHL|WC|SNF|TNF|FIGHT|ATHLETE|WNBA|SPORT")],
                     ["earnings", "trump", "sports"], "other_tv_politics")


def main():
    j = pd.read_parquet(RAW / "jumps.parquet")
    print("sampled YES markets:", len(j), "anticipated (price >= 0.6 before the final regime):",
          round(j.anticipated.astype(bool).mean(), 3))
    k = j[~j.anticipated.astype(bool)].copy(); k["family"] = fam(k.series)
    print("unanticipated jumps:", len(k), "series", k.series.nunique())
    for c in ["dt90_s", "dt95_s", "dt99_s"]:
        print(c, "median %.2f  p25 %.2f  p75 %.2f" % tuple(k[c].quantile([.5, .25, .75])))
    print("share dt99 <=1s %.2f <=3s %.2f <=10s %.2f <=60s %.2f" % tuple((k.dt99_s <= x).mean() for x in (1, 3, 10, 60)))
    k["w0_3"] = k.pool_net_3s; k["w3_60"] = k.pool_net_60s - k.pool_net_3s; k["w3_300"] = k.pool_net_300s - k.pool_net_3s
    t = k.groupby("family").agg(n=("ticker", "size"), dt99_med=("dt99_s", "median"), w0_3=("w0_3", "mean"),
                                w3_60=("w3_60", "mean"), w3_60_med=("w3_60", "median"), w3_300=("w3_300", "mean"))
    print(t.round(2).to_string())
    print("overall mean pool per YES market: 0-3s $%.2f CI %s ; 3-60s $%.2f CI %s" % (
        k.w0_3.mean(), np.round(bootstrap_ci(k.w0_3.values), 2), k.w3_60.mean(), np.round(bootstrap_ci(k.w3_60.values), 2)))
    # monthly YES-market counts
    m = pd.read_parquet(RAW / "markets_mentions.parquet")
    m["ct"] = pd.to_datetime(m.close_time, format="ISO8601", utc=True)
    m["family"] = fam(m.series); m["mo"] = m.ct.dt.strftime("%Y-%m")
    y = m[(m.result == "yes") & (m.volume_fp >= 1500) & (m.ct >= "2026-01-01") & (m.ct < "2026-12-06")]
    cnt = y.pivot_table(index="family", columns="mo", values="ticker", aggfunc="count").fillna(0)
    share_unant = 1 - j.anticipated.astype(bool).mean()
    w = t["w3_60"].reindex(cnt.index).fillna(t["w3_60"].mean())
    pool = cnt.mul(w, axis=0) * share_unant
    print("\nEst. total market-wide 3-60s pool per month (USD, all participants, YES-resolved only):")
    print(pool.sum().round(0).to_string())
    vol = m[m.ct >= "2026-01-01"].pivot_table(index="family", columns="mo", values="volume_fp", aggfunc="sum").fillna(0) / 1e6
    print("\nMentions volume (M contracts) by close month:"); print(vol.round(2).to_string())
    # false positives
    c = pd.read_parquet(RAW / "mention_candles_hourly.parquet").sort_values(["ticker", "end_ts"])
    c = c.merge(m[["ticker", "result"]], on="ticker")
    c["prev_ask"] = c.groupby("ticker").ask_close.shift(1)
    s = c[(c.prev_ask < 0.6) & (c.p_high >= 0.95)].groupby("ticker").result.first()
    s2 = c[(c.prev_ask < 0.6) & (c.p_close >= 0.95)].groupby("ticker").result.first()
    print(f"\nspike <0.6 -> traded >=0.95 within the hour: n={len(s)} resolved NO {np.mean(s=='no'):.3f};"
          f" closed the hour >=0.95: n={len(s2)} resolved NO {np.mean(s2=='no'):.3f}")


if __name__ == "__main__":
    main()
