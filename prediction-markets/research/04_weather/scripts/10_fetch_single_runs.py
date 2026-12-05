"""Reconstruct the freshest NBM forecast actually available at each decision time using the
Open-Meteo Single-Runs API (individual archived runs; archive from 2026-04-02, 3-hourly runs).
  EVE  decision (D-1 20:00 LST = 01Z-04Z on D): NBM run init D-1 21Z (NBM is published ~1-1.5h
       after init -> available by ~22:30Z, before the earliest (ET) decision at 01Z).
  MORN decision (D 09:00 LST = 14Z-17Z): NBM run init D 12Z (available ~13:30Z).
One request per run with all 20 stations. Output: data/raw/04_weather/single_runs_nbm.parquet
usage: python 10_fetch_single_runs.py START END
"""
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(Path(__file__).parent))
import pandas as pd
from pm.http import get_json
from stations import STATIONS

start, end = pd.Timestamp(sys.argv[1]), pd.Timestamp(sys.argv[2])
cities = list(STATIONS)
lats = ",".join(str(STATIONS[c]["lat"]) for c in cities)
lons = ",".join(str(STATIONS[c]["lon"]) for c in cities)
OUT = ROOT / "data/raw/04_weather/single_runs_nbm.parquet"
rows = []
for D in pd.date_range(start, end, freq="D")[::-1]:   # most recent first
    for dec, init in [("eve", D - pd.Timedelta(hours=3)), ("morn", D + pd.Timedelta(hours=12))]:
        try:
            d = get_json("https://single-runs-api.open-meteo.com/v1/forecast",
                         {"latitude": lats, "longitude": lons, "models": "ncep_nbm_conus",
                          "hourly": "temperature_2m", "run": init.strftime("%Y-%m-%dT%H:%M"),
                          "forecast_days": 2, "temperature_unit": "fahrenheit", "timezone": "GMT"}, cache=True)
        except Exception as e:
            print("ERR", D.date(), dec, str(e)[:150], flush=True); continue
        for c, loc in zip(cities, d):
            h = loc["hourly"]
            for t, v in zip(h["time"], h["temperature_2m"]):
                rows.append((c, D, dec, init, t, v))
    print(D.date(), flush=True)
df = pd.DataFrame(rows, columns=["city", "date", "dec", "init", "time", "t2m"])
df["time"] = pd.to_datetime(df.time)
if OUT.exists():
    df = pd.concat([pd.read_parquet(OUT), df]).drop_duplicates(["city", "date", "dec", "time"], keep="last")
df.to_parquet(OUT, index=False)
print(len(df))
