"""Verify Open-Meteo Previous-Runs 'previous_day1/2' values are truly as-issued:
compare against individual archived runs from the Single-Runs API (archive from 2026-04-02)
and identify which init time each value comes from."""
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
import pandas as pd, numpy as np
from pm.http import get_json

lat, lon = 40.7789, -73.9692
out = []
for model in ["gfs_seamless", "ecmwf_ifs025", "ncep_nbm_conus"]:
    pr = get_json("https://previous-runs-api.open-meteo.com/v1/forecast",
                  {"latitude": lat, "longitude": lon, "models": model, "timezone": "GMT",
                   "hourly": "temperature_2m_previous_day1,temperature_2m_previous_day2",
                   "start_date": "2026-11-10", "end_date": "2026-11-12"}, cache=True)
    prh = pd.DataFrame(pr["hourly"]); prh["time"] = pd.to_datetime(prh.time)
    runs = {}
    for init in pd.date_range("2026-11-07 00:00", "2026-11-11 21:00", freq="3h"):
        try:
            d = get_json("https://single-runs-api.open-meteo.com/v1/forecast",
                         {"latitude": lat, "longitude": lon, "models": model, "timezone": "GMT",
                          "hourly": "temperature_2m", "run": init.strftime("%Y-%m-%dT%H:%M"),
                          "forecast_days": 7}, cache=True)
            h = pd.DataFrame(d["hourly"]); h["time"] = pd.to_datetime(h.time)
            runs[init] = h.set_index("time").temperature_2m
        except Exception as e:
            pass
    for _, r in prh.iterrows():
        for lag, col in [(1, "temperature_2m_previous_day1"), (2, "temperature_2m_previous_day2")]:
            v = r[col]
            if pd.isna(v): continue
            matches = [init for init, s in runs.items() if r.time in s.index and s[r.time] is not None
                       and not pd.isna(s[r.time]) and abs(s[r.time] - v) < 1e-6]
            out.append(dict(model=model, valid=r.time, lag=lag, value=v,
                            matching_inits=";".join(str(m) for m in matches),
                            latest_match_lead_h=min([(r.time - m).total_seconds() / 3600 for m in matches]) if matches else None,
                            n_runs=len(runs)))
o = pd.DataFrame(out)
o.to_csv(ROOT / "research/04_weather/verify_previous_runs.csv", index=False)
print(o.groupby(["model", "lag"]).latest_match_lead_h.describe())
print(o.groupby(["model", "lag"]).apply(lambda g: g.latest_match_lead_h.isna().mean()))
