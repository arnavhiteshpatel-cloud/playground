"""Part A summary tables from a03 outputs, with validity filters:
  all-YES counts only if the event is demonstrably exhaustive: tails covered (a 'less*' and a 'greater*'
     market exist) AND exactly one market settled YES (also proves the sampled market list is complete).
  all-NO counts if mutual exclusivity held ex post (<=1 YES).
  ladders always valid (logical implication between strikes).
Writes research/05_econ_structural/out/structural_summary.csv, structural_episodes_valid.csv
"""
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
import numpy as np, pandas as pd

RAW = ROOT / "data/raw/05_econ_structural"; OUTD = ROOT / "research/05_econ_structural/out"; OUTD.mkdir(exist_ok=True)
EV = pd.read_parquet(RAW / "a03_event_summary.parquet"); EP = pd.read_parquet(RAW / "a03_episodes.parquet")
pd.set_option("display.width", 250); pd.set_option("display.max_columns", 30)


def valid(df, check):
    if check.startswith("yes"): return df.tails_covered & (df.n_yes_realized == 1)
    if check.startswith("no"): return df.n_yes_realized <= 1
    return pd.Series(True, index=df.index)


rows = []
for period in [1, 60]:
    e = EV[EV.period == period]
    for check in ["yes_gross", "yes_direct1", "yes_direct100", "yes_fcm1", "no_gross", "no_direct1", "no_direct100",
                  "no_fcm1", "ladgreater_gross", "ladgreater_direct1", "ladgreater_direct100", "ladgreater_fcm1",
                  "ladless_gross", "ladless_direct1"]:
        col = f"frac_{check}"
        if col not in e: continue
        sub = e[e[col].notna()]
        sub = sub[valid(sub, check)]
        if not len(sub): continue
        rows.append({"period_min": period, "check": check, "events_checked": len(sub),
                     "events_with_violation": int((sub[col] > 0).sum()),
                     "pct_events": 100 * (sub[col] > 0).mean(),
                     "pct_event_time_in_violation": 100 * (sub[col] * sub.n_grid).sum() / sub.n_grid.sum(),
                     "median_max_edge_if_any": sub.loc[sub[col] > 0, f"max_{check}"].median()})
S = pd.DataFrame(rows); print(S.round(4).to_string()); S.to_csv(OUTD / "structural_summary.csv", index=False)

EPv = EP[[bool(valid(EP.loc[[i]], c).iloc[0]) for i, c in zip(EP.index, EP.check)]].copy()
EPv["start_utc"] = pd.to_datetime(EPv.start, unit="s", utc=True)
net = EPv[EPv.check.str.endswith("direct1")]
print("\nVALID net-of-fee (direct member, 1 contract) episodes:", len(net))
print(net.groupby(["period", "check"]).agg(n=("dur_s", "size"), events=("event", "nunique"), med_dur_s=("dur_s", "median"),
                                           max_dur_s=("dur_s", "max"), med_edge=("max_edge", "median"),
                                           max_edge=("max_edge", "max"), med_vol_in_ep=("vol_in_episode", "median")).to_string())
print(net.sort_values("max_edge", ascending=False)[["event", "category", "check", "period", "start_utc", "dur_s", "max_edge",
                                                     "vol_in_episode", "max_leg_px", "legs_px_at_max"]].head(30).to_string())
EPv.to_csv(OUTD / "structural_episodes_valid.csv", index=False)
gross = EPv[EPv.check.str.endswith("gross")]
print("\nGross (pre-fee) episodes by category:")
print(gross.groupby(["check", "category"]).agg(n=("dur_s", "size"), events=("event", "nunique"),
                                               med_edge=("max_edge", "median")).to_string())
