"""YouTube 'daily views' markets (KXYTVIEWSW): when and how fast do YES-resolved markets
reprice? If jumps cluster at one time of day, they track the YouTube Charts daily refresh
(public page, no API needed to view) -> a data-release race. Reads trades_yt/*.parquet (08)."""
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
import numpy as np, pandas as pd
RAW = ROOT / "data/raw/07_info_altdata"
out = []
for fp in sorted((RAW / "trades_yt").glob("*.parquet")):
    t = pd.read_parquet(fp)
    if len(t) < 5: continue
    t["ts"] = pd.to_datetime(t.created_time, format="ISO8601", utc=True)
    t["p"] = t.yes_price_dollars.astype(float); t["c"] = t.count_fp.astype(float)
    t = t.sort_values("ts").reset_index(drop=True)
    p = t.p.values
    below = np.where(p < 0.8)[0]; sf = below[-1] + 1 if len(below) else 0
    lows = np.where(p[:sf] < 0.6)[0]
    if not len(lows) or sf >= len(t): out.append({"ticker": fp.stem, "anticipated": True}); continue
    i0 = lows[-1] + 1; t0 = t.ts[i0]; post = t.iloc[i0:]
    hit = lambda th: (post[post.p >= th].ts.iloc[0] - t0).total_seconds() if (post.p >= th).any() else np.nan
    y = post[(post.taker_side == "yes") & (post.p < 0.9)]
    out.append({"ticker": fp.stem, "anticipated": False, "t0": t0, "t0_et": t0.tz_convert("America/New_York").strftime("%a %H:%M:%S"),
                "p_low": p[lows[-1]], "dt90_s": hit(.9), "dt99_s": hit(.99),
                "ctr_below90": y.c.sum(), "gross_below90": (y.c * (1 - y.p)).sum()})
d = pd.DataFrame(out)
pd.set_option("display.width", 200)
print(d.to_string())
k = d[~d.anticipated]
print("n", len(d), "unanticipated", len(k))
print("onset hour ET distribution:", k.t0.dt.tz_convert("America/New_York").dt.hour.value_counts().sort_index().to_dict())
print("dt99 median", k.dt99_s.median(), "gross below .90 total", k.gross_below90.sum().round(0))
d.to_parquet(RAW / "yt_jumps.parquet")
