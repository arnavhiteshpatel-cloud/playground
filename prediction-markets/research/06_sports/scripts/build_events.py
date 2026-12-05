"""Join settled game-winner markets with milestone start times -> events.parquet.
Start time = milestone start_date when available, else expected_expiration_time minus
the series' median (expected_expiration - start) offset estimated on matched events."""
import sys, json
from pathlib import Path
ROOT = Path(__file__).resolve().parents[3]
import pandas as pd, numpy as np
OUT = ROOT / "data" / "raw" / "06_sports"
m = pd.read_parquet(OUT / "markets.parquet")
ms = pd.read_parquet(OUT / "milestones.parquet")
m = m[m.result.isin(["yes", "no"])]
mp = {}
for r in ms.itertuples():
    for e in ([r.main_event] if r.main_event else []) + (r.related.split(",") if r.related else []):
        if e and e not in mp: mp[e] = r
g = m.groupby("event_ticker")
rows = []
for e, d in g:
    if len(d) != 2 or set(d.result) != {"yes", "no"}: continue  # two-way, one winner
    r = mp.get(e)
    rows.append(dict(event_ticker=e, series=d.series.iloc[0], tickers=",".join(sorted(d.ticker)),
                     winner=d[d.result == "yes"].ticker.iloc[0],
                     exp_ts=pd.Timestamp(d.expected_expiration_time.iloc[0]).timestamp(),
                     occ_ts=pd.to_datetime(d.occurrence_datetime.iloc[0], utc=True).timestamp() if isinstance(d.occurrence_datetime.iloc[0], str) and d.occurrence_datetime.iloc[0] else np.nan,
                     ms_start=pd.Timestamp(r.start_date).timestamp() if r is not None and r.start_date else np.nan,
                     milestone_id=r.milestone_id if r is not None else None,
                     season_type=r.season_type if r is not None else None,
                     home_team_id=r.home_team_id if r is not None else None,
                     ms_title=r.title if r is not None else None,
                     volume=d.volume_fp.astype(float).sum(),
                     custom=json.dumps(list(d.custom_strike)), titles="|".join(d.ticker + "=" + d.yes_sub_title.fillna(""))))
ev = pd.DataFrame(rows)
ev["off"] = ev.exp_ts - ev.ms_start
med = ev.groupby("series").off.median()
print("median exp-start offset (h):", (med / 3600).round(2).to_dict())
print("offset spread (IQR h):", ev.groupby("series").off.quantile([.1, .9]).unstack().div(3600).round(2).to_dict())
ev["start_ts"] = np.where(ev.ms_start.notna(), ev.ms_start, ev.exp_ts - ev.series.map(med))
ev["start_src"] = np.where(ev.ms_start.notna(), "milestone", "exp_minus_offset")
ev["start_ts"] = ev.start_ts.astype(int)
print(ev.groupby("series").agg(n=("event_ticker", "size"), ms=("ms_start", lambda x: x.notna().mean())))
ev.to_parquet(OUT / "events.parquet")
