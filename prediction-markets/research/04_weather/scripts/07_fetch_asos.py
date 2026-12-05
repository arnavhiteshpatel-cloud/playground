"""Fetch ASOS observations from IEM (asos.py) for the live-tier window:
report_type 1 = 5-minute HF-METAR, 3 = routine METAR, 4 = specials. Temps in F
(IEM converts from the METAR T-group, 0.1C precision when present).
usage: python 07_fetch_asos.py [START END SUFFIX]
Output: data/raw/04_weather/asos_obs{SUFFIX}.parquet
"""
import sys, io
from pathlib import Path
ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(Path(__file__).parent))
import pandas as pd
from pm.http import get_text
from stations import STATIONS

START = sys.argv[1] if len(sys.argv) > 1 else "2026-10-04"
END = sys.argv[2] if len(sys.argv) > 2 else "2026-12-05"
SUFFIX = sys.argv[3] if len(sys.argv) > 3 else ""
s0, e0 = pd.Timestamp(START), pd.Timestamp(END)
frames = []
for city, st in STATIONS.items():
    sid = st["icao"][1:]
    t = get_text("https://mesonet.agron.iastate.edu/cgi-bin/request/asos.py",
                 {"station": sid, "data": "tmpf", "year1": s0.year, "month1": s0.month, "day1": s0.day,
                  "year2": e0.year, "month2": e0.month, "day2": e0.day, "tz": "Etc/UTC", "format": "onlycomma",
                  "latlon": "no", "report_type": [1, 3, 4], "missing": "M"}, timeout=300)
    df = pd.read_csv(io.StringIO(t), na_values=["M"])
    df["city"] = city
    frames.append(df)
    print(city, len(df), flush=True)
o = pd.concat(frames)
o["valid"] = pd.to_datetime(o["valid"], utc=True)
o.to_parquet(ROOT / f"data/raw/04_weather/asos_obs{SUFFIX}.parquet", index=False)
