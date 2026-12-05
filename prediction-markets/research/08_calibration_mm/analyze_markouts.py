"""Q3: passive market-making feasibility. Markouts of the MAKER side of each sampled live-tier
print, using 1-min candle mid (yes_bid/yes_ask close, forward-filled):
  s = +1 if taker bought YES (maker sold YES) else -1
  half_spread_captured = s*(p - mid_pre)       mid_pre = last completed minute before the print
  maker_markout(h)     = s*(p - mid_{t+h})     h = 1, 5, 60 min   (realized spread)
  adverse_selection(h) = half_spread - markout(h) = s*(mid_{t+h} - mid_pre)
  to settlement        = s*(p - settle) - maker_fee
'Level cleared' = by t+1 min the touch moved through the print price against the maker
(proxy for being filled at the BACK of the queue - the conservative case).
Also: touch depth & turnover from live order-book snapshots (control + incentivised markets).
"""
import sys, glob
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import numpy as np, pandas as pd
from common import D, wmean, cluster_boot
OUT = Path(__file__).parent / "out"
x = pd.read_parquet(OUT / "prints_merged.parquet")
x = x[~x.mve]
c = pd.concat([pd.read_parquet(f) for f in glob.glob(str(D / "candles/*.parquet"))], ignore_index=True)
c = c.drop_duplicates(["ticker", "end_ts"]).sort_values(["ticker", "end_ts"])
ok = (c.bid > 0) & (c.ask < 1) & (c.ask > c.bid)
c["mid"] = np.where(ok, (c.bid + c.ask) / 2, np.nan)
c["spr"] = np.where(ok, c.ask - c.bid, np.nan)
x = x[x.ticker.isin(c.ticker.unique())].copy()
print("live prints with candles", len(x), "markets", x.ticker.nunique())

def asof(times, col):
    tmp = pd.DataFrame({"ticker": x.ticker.values, "q": np.asarray(times, float)}).reset_index().sort_values("q")
    cc = c[["ticker", "end_ts", col]].dropna().astype({"end_ts": float}).sort_values("end_ts")
    r = pd.merge_asof(tmp, cc, left_on="q", right_on="end_ts", by="ticker", direction="backward")
    return r.sort_values("index")[col].values

t = x.t.values
minute_start = np.floor(t / 60) * 60
x["mid_pre"] = asof(minute_start, "mid")
x["spr_pre"] = asof(minute_start, "spr")
x["bid1"] = asof(t + 60, "bid"); x["ask1"] = asof(t + 60, "ask")
for h in (1, 5, 60):
    x[f"mid_{h}"] = asof(t + 60 * h, "mid")
s = np.where(x.taker_yes, 1.0, -1.0)
x["half_spread"] = s * (x.yes_price - x.mid_pre)
for h in (1, 5, 60):
    x[f"mo_{h}"] = s * (x.yes_price - x[f"mid_{h}"])
x["mo_settle"] = x.net_maker
x["cleared"] = np.where(x.taker_yes, x.ask1 > x.yes_price + 1e-9, x.bid1 < x.yes_price - 1e-9)
x["w"] = x.w_rate * x["count"]
v = x.dropna(subset=["mid_pre", "mid_1", "mid_5", "mid_60"])
v = v[v.spr_pre <= 0.25]
print("valid", len(v))

def summ(g):
    r = {"prints": len(g), "events": g.event_ticker.nunique(), "med_spread": float(np.nanmedian(g.spr_pre)),
         "half_spread": wmean(g.half_spread, g.w)}
    for h in (1, 5, 60):
        r[f"mo_{h}m"] = wmean(g[f"mo_{h}"], g.w)
    est, lo, hi = cluster_boot(g, "mo_60", "w", n=300)
    r["mo_60m_lo"], r["mo_60m_hi"] = lo, hi
    est, lo, hi = cluster_boot(g, "mo_settle", "w", n=300)
    r["mo_settle_net"], r["settle_lo"], r["settle_hi"] = est, lo, hi
    r["maker_fee"] = wmean(g.fee_maker, g.w)
    r["share_cleared"] = wmean(g.cleared.astype(float), g.w)
    gc = g[g.cleared]
    r["cleared_mo_5m"] = wmean(gc.mo_5, gc.w) if len(gc) else np.nan
    r["cleared_mo_settle"] = wmean(gc.mo_settle, gc.w) if len(gc) else np.nan
    gn = g[~g.cleared]
    r["notcleared_mo_settle"] = wmean(gn.mo_settle, gn.w) if len(gn) else np.nan
    return pd.Series(r)

allr = summ(v)
print("\n## ALL non-combo live prints"); print(allr.round(4).to_string())
bc = v.groupby("category").apply(summ, include_groups=False).sort_values("prints", ascending=False)
print("\n## By category"); print(bc.round(4).to_string())
bc.to_csv(OUT / "markouts_by_category.csv")
v["pb"] = pd.cut(v.p_taker, [0, .1, .3, .7, .9, 1], include_lowest=True)
bp = v.groupby("pb", observed=True).apply(summ, include_groups=False)
print("\n## By taker price"); print(bp.round(4).to_string()); bp.to_csv(OUT / "markouts_by_price.csv")
v["ttc"] = pd.cut(v.hrs_to_close, [-1e9, 1, 24, 1e9], labels=["<1h", "1-24h", ">24h"])
bt = v.groupby("ttc", observed=True).apply(summ, include_groups=False)
print("\n## By time to close"); print(bt.round(4).to_string()); bt.to_csv(OUT / "markouts_by_ttc.csv")
pd.DataFrame({"all": allr}).to_csv(OUT / "markouts_all.csv")
v[["ticker", "event_ticker", "category", "t", "yes_price", "count", "taker_yes", "half_spread", "mo_1", "mo_5", "mo_60",
   "mo_settle", "cleared", "spr_pre", "w", "fee_maker"]].to_parquet(OUT / "markouts_prints.parquet")
