"""Audit A step 6: how often would a two-sided LIP quote be traded THROUGH, and what is the markout?
Bot model: each minute it re-quotes S=100 per side at (best bid at end of previous minute - k ticks), k in {0,1,2}.
(The LIP reference price is the first level with >= Target/5 = 200 contracts; in thin books that is usually
0-2 ticks below best.) A side is filled only if a public print in the minute is STRICTLY through its price
(so its whole level was consumed) - this ignores at-price fills, i.e. it UNDER-counts fills.
After a fill on a side, that side pauses 60 min (no repeated fills from one move).
Markout per contract: value at +60 min (candle mid) and at settlement/last mid, minus price paid.
Inputs: data/raw/audit_A_kalshi_lip/{trades,candles}.parquet ; output out/fills_*.csv"""
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
import numpy as np, pandas as pd
D = ROOT / "data/raw/audit_A_kalshi_lip"; O = Path(__file__).parent / "out"; O.mkdir(exist_ok=True)
T = pd.read_parquet(D / "trades.parquet"); C = pd.read_parquet(D / "candles.parquet")
sm = pd.read_parquet(D / "settled_meta.parquet").set_index("ticker") if (D / "settled_meta.parquet").exists() else pd.DataFrame()
T["ts"] = (pd.to_datetime(T.created_time, utc=True) - pd.Timestamp("1970-01-01", tz="UTC")) // pd.Timedelta(seconds=1)
T["yp"] = T.yes_price_dollars.astype(float); T["q"] = T.count_fp.astype(float)
T["minute"] = (T.ts // 60) * 60 + 60      # candle end_period_ts convention
C["bid"] = pd.to_numeric(C["yes_bid.close_dollars"], errors="coerce"); C["ask"] = pd.to_numeric(C["yes_ask.close_dollars"], errors="coerce")
S = 100; TICK = 0.01
res = []
for (tk, grp), c in C.groupby(["ticker", "grp"]):
    c = c.sort_values("end_period_ts")
    t0, t1 = int(c.end_period_ts.min()), int(c.end_period_ts.max())
    grid = pd.DataFrame({"m": np.arange(t0, t1 + 60, 60)})
    g = grid.merge(c[["end_period_ts", "bid", "ask"]].rename(columns={"end_period_ts": "m"}), on="m", how="left").ffill()
    ok = (g.bid > 0) & (g.ask < 1) & (g.ask > g.bid)
    if ok.sum() < 60: continue
    g.loc[~ok, ["bid", "ask"]] = np.nan   # no quoting when previous minute book is one-sided/crossed
    g["mid"] = ((g.bid + g.ask) / 2).ffill()
    mid_at = pd.Series(g.mid.values, index=g.m.values)
    days = ok.sum() / 1440
    if grp == "settled" and tk in sm.index:
        final = 1.0 if sm.loc[tk, "result"] == "yes" else 0.0
    else:
        final = float(g.mid.dropna().iloc[-1])
    tt = T[(T.ticker == tk)]
    for k in (0, 1, 2):
        qb = g.set_index("m")[["bid", "ask"]].shift(1)     # quotes set from previous minute
        qb["yb"] = qb.bid - k * TICK; qb["nb"] = (1 - qb.ask) - k * TICK
        fills = []; nxt = {"yes": -1, "no": -1}
        for _, r in tt.sort_values("ts").iterrows():
            if r.minute not in qb.index or not np.isfinite(qb.at[r.minute, "yb"]): continue
            yb, nb = qb.at[r.minute, "yb"], qb.at[r.minute, "nb"]
            if yb > 0.005 and r.yp < yb - 1e-9 and r.ts >= nxt["yes"]:
                fills.append(("yes", r.ts, yb)); nxt["yes"] = r.ts + 3600
            if nb > 0.005 and (1 - r.yp) < nb - 1e-9 and r.ts >= nxt["no"]:
                fills.append(("no", r.ts, nb)); nxt["no"] = r.ts + 3600
        for sd, ts, px in fills:
            idx = mid_at.index.searchsorted(ts + 3600)
            v60 = mid_at.iloc[min(idx, len(mid_at) - 1)]
            val60 = v60 if sd == "yes" else 1 - v60
            valF = final if sd == "yes" else 1 - final
            res.append(dict(ticker=tk, grp=grp, k=k, side=sd, ts=ts, px=px, mo60=val60 - px, moF=valF - px, days=days))
        if not fills:
            res.append(dict(ticker=tk, grp=grp, k=k, side=None, ts=None, px=np.nan, mo60=np.nan, moF=np.nan, days=days))
F = pd.DataFrame(res); F.to_csv(O / "fills_events.csv", index=False)
F["n"] = F.side.notna().astype(int)
per = F.groupby(["grp", "k", "ticker"]).agg(days=("days", "first"), fills=("n", "sum"), mo60=("mo60", "sum"), moF=("moF", "sum")).reset_index()
per["fills_day"] = per.fills / per.days
per["as60_usd_day"] = -S * per.mo60 / per.days; per["asF_usd_day"] = -S * per.moF / per.days
per.to_csv(O / "fills_per_market.csv", index=False)
for (grp, k), p in per.groupby(["grp", "k"]):
    ev = F[(F.grp == grp) & (F.k == k) & F.side.notna()]
    print(f"{grp:8s} k={k}: markets {len(p)}, days/mkt {p.days.median():.1f}, fills/day mean {p.fills_day.mean():.3f} median {p.fills_day.median():.3f}, "
          f"share mkts with >=1 fill {np.mean(p.fills>0):.2f}; per-fill markout c: +60m {100*ev.mo60.mean():.2f} settle/last {100*ev.moF.mean():.2f} (n={len(ev)}); "
          f"AS $/day per mkt (S=100) mean +60m {p.as60_usd_day.mean():.2f} to-settle {p.asF_usd_day.mean():.2f} median {p.asF_usd_day.median():.2f}")
