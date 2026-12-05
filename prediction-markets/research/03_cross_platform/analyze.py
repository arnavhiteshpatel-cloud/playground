"""Analyze live cross-venue snapshots (collector.py output) -> results/*.csv + printed summary.

Definitions (per pair x direction):
  observation  = one sweep row with both books fetched <= MAX_SKEW s apart
  net_top      = 1 - askK - askPM - per-contract taker fees at top of book (100-lot fee rounding)
  netusd       = $ profit of the greedy depth walk (only levels with positive marginal net)
  episode      = maximal run of consecutive sweeps (same pair-direction) with netusd > 0
Sports rows are split into pre-game vs in-play (PM-US gameStartTime <= snapshot time).
"""
from __future__ import annotations
import glob, json, sys
import numpy as np, pandas as pd
from xplib import *

# NOTE: PM-US transactTime turned out to be the time of the last book CHANGE (quiet books show ages of
# hours), while the CDN caches responses <= 30 s. So no age filter is applied by default (inf); staleness
# of a sweep row is <= 30 s. Robust evidence = gaps that persist across >= 2 consecutive sweeps (7+ min apart).
MAX_SKEW = float(sys.argv[1]) if len(sys.argv) > 1 else float("inf")
RES = Path(__file__).parent / "results"; RES.mkdir(exist_ok=True)
REG = ["pm_api_promo", "pm_api_list", "pm_app_tier1"]


def load(kind="sweep"):
    fs = sorted(glob.glob(str(RAW / "snapshots" / f"{kind}_*.parquet")) + glob.glob(str(RAW / "snapshots" / "v1_no_pm_age" / f"{kind}_*.parquet")),
                key=lambda f: Path(f).name)
    if not fs: return pd.DataFrame()
    df = pd.concat([pd.read_parquet(f).assign(file=Path(f).name) for f in fs], ignore_index=True)
    # freshness filter: PM-US REST books can be up to 30 s old (CDN cache); age = Kalshi read - PM transactTime
    age = df["pm_age_s"].fillna(df["skew_s"]) if "pm_age_s" in df else df["skew_s"]
    df["skew_ok"] = age.abs() <= MAX_SKEW
    gs = pd.to_datetime(df.get("pm_game_start"), utc=True, errors="coerce")
    df["in_play"] = (df.category == "sports_ml") & gs.notna() & (gs.map(lambda x: x.timestamp() if pd.notna(x) else np.inf) <= df.ts)
    df["segment"] = np.where(df.category == "sports_ml", np.where(df.in_play, "sports_ml_inplay", "sports_ml_pregame"), df.category)
    return df


def episodes(df, reg):
    d = df[df.skew_ok].sort_values("ts").copy()
    sweeps = {f: i for i, f in enumerate(sorted(d.file.unique()))}
    d["sweep_i"] = d.file.map(sweeps)
    pos = d[d[f"netusd_{reg}"] > 0].copy()
    if pos.empty: return pd.DataFrame()
    pos = pos.sort_values(["pair_id", "direction", "sweep_i"])
    pos["new"] = (pos.groupby(["pair_id", "direction"]).sweep_i.diff() != 1)
    pos["ep"] = pos.new.cumsum()
    g = pos.groupby("ep")
    ep = g.agg(pair_id=("pair_id", "first"), direction=("direction", "first"), segment=("segment", "first"),
               t0=("ts", "min"), t1=("ts", "max"), n_sweeps=("ts", "size"),
               net_first=(f"netusd_{reg}", "first"), net_max=(f"netusd_{reg}", "max"),
               contracts_first=(f"contracts_{reg}", "first"), cost_first=(f"cost_{reg}", "first"),
               nettop_first=(f"net_top_{reg}", "first"), hours_to_close=("hours_to_close", "first"),
               k_ask=("k_ask", "first"), pm_ask=("pm_ask", "first"))
    ep["ret_on_cost"] = ep.net_first / ep.cost_first
    ep["ann_simple"] = ep.ret_on_cost * 8760 / ep.hours_to_close.clip(lower=0.25)
    return ep


def summarize(df):
    span_h = (df.ts.max() - df.ts.min()) / 3600
    out = {"n_sweeps": int(df.file.nunique()), "span_hours": round(span_h, 2), "n_rows": int(len(df)),
           "frac_skew_ok": round(float(df.skew_ok.mean()), 3)}
    seg = {}
    for s, g in df[df.skew_ok].groupby("segment"):
        r = {"rows": int(len(g)), "pairs": int(g.pair_id.nunique()),
             "frac_gross_top_gt0": round(float((g.gross_top > 0).mean()), 4),
             "median_gross_top": round(float(g.gross_top.median()), 4)}
        for reg in REG:
            r[f"frac_nettop_gt0_{reg}"] = round(float((g[f"net_top_{reg}"] > 0).mean()), 4)
            r[f"frac_netusd_gt0_{reg}"] = round(float((g[f"netusd_{reg}"] > 0).mean()), 4)
        seg[s] = r
    out["segments"] = seg
    for reg in REG:
        ep = episodes(df, reg)
        if ep.empty:
            out[f"episodes_{reg}"] = {}; continue
        ep.to_csv(RES / f"episodes_{reg}.csv", index=False)
        e = {}
        for s, g in ep.groupby("segment"):
            e[s] = {"episodes": int(len(g)), "episodes_per_day": round(len(g) / max(span_h, 1e-9) * 24, 1),
                    "median_sweeps": float(g.n_sweeps.median()), "share_single_sweep": round(float((g.n_sweeps == 1).mean()), 3),
                    "median_net_first_usd": round(float(g.net_first.median()), 3),
                    "p90_net_first_usd": round(float(g.net_first.quantile(.9)), 2),
                    "sum_net_first_usd": round(float(g.net_first.sum()), 2),
                    "sum_net_first_usd_per_day": round(float(g.net_first.sum()) / max(span_h, 1e-9) * 24, 2),
                    "median_contracts": round(float(g.contracts_first.median()), 1),
                    "median_cost_usd": round(float(g.cost_first.median()), 2),
                    "median_ret_on_cost": round(float(g.ret_on_cost.median()), 4),
                    "median_hours_to_close": round(float(g.hours_to_close.median()), 2),
                    "median_ann_simple": round(float(g.ann_simple.median()), 2)}
        out[f"episodes_{reg}"] = e
    return out


def hot_durations(reg="pm_api_promo"):
    h = load("hot")
    if h.empty: return {}
    h = h[h.skew_ok]
    col, col2 = f"netusd_{reg}", f"netusd_{reg}_k2"
    h["both"] = (h[col] > 0) & (h.get(col2, h[col]) > 0)
    res = []
    for (p, d), g in h.sort_values("ts").groupby(["pair_id", "direction"]):
        alive = g[g.both]
        if alive.empty:
            res.append({"pair_id": p, "direction": d, "segment": g.segment.iloc[0], "confirmed_polls": 0, "dur_s": 0.0}); continue
        # duration until first poll where it is gone
        gone = g[(~g.both) & (g.ts > alive.ts.min())]
        end = gone.ts.min() if len(gone) else g.ts.max()
        res.append({"pair_id": p, "direction": d, "segment": g.segment.iloc[0], "confirmed_polls": int(len(alive)),
                    "dur_s": float(end - alive.ts.min()), "censored": len(gone) == 0,
                    "k2_disagree_frac": float(((g[col] > 0) != (g.get(col2, g[col]) > 0)).mean())})
    r = pd.DataFrame(res)
    r.to_csv(RES / f"hot_durations_{reg}.csv", index=False)
    return {s: {"n": int(len(g)), "share_confirmed_on_recheck": round(float((g.confirmed_polls > 0).mean()), 3),
                "median_dur_s": float(g.dur_s.median()), "p75_dur_s": float(g.dur_s.quantile(.75))}
            for s, g in r.groupby("segment")}


if __name__ == "__main__":
    df = load()
    s = summarize(df)
    s["hot_durations_pm_api_promo"] = hot_durations("pm_api_promo")
    s["hot_durations_pm_app_tier1"] = hot_durations("pm_app_tier1")
    s["max_pm_book_age_s"] = MAX_SKEW
    (RES / f"summary_age{MAX_SKEW:g}.json").write_text(json.dumps(s, indent=1, default=float))
    print(json.dumps(s, indent=1, default=float))
