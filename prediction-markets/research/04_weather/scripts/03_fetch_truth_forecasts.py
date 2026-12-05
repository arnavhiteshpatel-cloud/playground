"""Fetch (a) NWS CLI daily max/min from IEM (json/cli.py) and (b) Open-Meteo Previous-Runs
forecasts (as issued 24h / 48h before valid time) for each station.
Outputs: data/raw/04_weather/cli.parquet, data/raw/04_weather/fc_<model>.parquet (hourly, UTC)
"""
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(Path(__file__).parent))
import pandas as pd
from pm.http import get_json
from stations import STATIONS

OUT = ROOT / "data/raw/04_weather"
rows = []
for city, st in STATIONS.items():
    for yr in (2024, 2025, 2026):
        d = get_json("https://mesonet.agron.iastate.edu/json/cli.py", {"station": st["icao"], "year": yr},
                     cache=(yr < 2026))
        for r in d.get("results", []):
            rows.append(dict(city=city, date=r["valid"], high=r.get("high"), low=r.get("low"),
                             high_time=r.get("high_time"), low_time=r.get("low_time"), product=r.get("product")))
    print("cli", city, flush=True)
cli = pd.DataFrame(rows)
for c in ["high", "low"]:
    cli[c] = pd.to_numeric(cli[c], errors="coerce")
cli.to_parquet(OUT / "cli.parquet", index=False)

MODELS = ["gfs_seamless", "ecmwf_ifs025", "ncep_nbm_conus", "ncep_hrrr_conus"]
for model in MODELS:
    frames = []
    for city, st in STATIONS.items():
        hv = "temperature_2m,temperature_2m_previous_day1,temperature_2m_previous_day2"
        if model == "ncep_hrrr_conus":
            hv = "temperature_2m,temperature_2m_previous_day1"
        d = get_json("https://previous-runs-api.open-meteo.com/v1/forecast",
                     {"latitude": st["lat"], "longitude": st["lon"], "hourly": hv, "models": model,
                      "start_date": "2024-01-01", "end_date": "2026-12-04", "temperature_unit": "fahrenheit",
                      "timezone": "GMT"}, cache=False)
        h = pd.DataFrame(d["hourly"]); h["city"] = city
        frames.append(h)
        print(model, city, flush=True)
    f = pd.concat(frames)
    f["time"] = pd.to_datetime(f["time"], utc=True)
    f.to_parquet(OUT / f"fc_{model}.parquet", index=False)
