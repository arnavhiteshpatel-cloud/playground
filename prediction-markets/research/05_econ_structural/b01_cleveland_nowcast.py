"""Part B: download + parse Cleveland Fed inflation nowcast vintages (monthly MoM %).
Source: https://www.clevelandfed.org/indicators-and-data/inflation-nowcasting
(JSON behind the chart: /-/media/files/webcharts/inflationnowcasting/nowcast_month.json)
Each element = one target month; daily nowcast values as of each business day, plus
'Actual' values once released. Output tidy parquet:
  target_month (YYYY-MM), asof_date, series, value
"""
import sys, json
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import pandas as pd
from pm.http import get_text

RAW = ROOT / "data/raw/05_econ_structural"
URL = "https://www.clevelandfed.org/-/media/files/webcharts/inflationnowcasting/nowcast_month.json"

txt = get_text(URL, {"sc_lang": "en"})
(RAW / "cleveland_nowcast_month_raw.json").write_text(txt)
d = json.loads(txt)
rows = []
for x in d:
    y, m = map(int, x["chart"]["subcaption"].split("-"))
    for ds in x["dataset"]:
        name = ds["seriesname"]
        for v in ds["data"]:
            parts = v.get("tooltext", "").split("{br}")
            if len(parts) < 3 or v.get("value", "") == "":
                continue
            mm, dd = map(int, parts[1].split("/"))
            yy = y + 1 if mm < m else y
            rows.append({"target_month": f"{y:04d}-{m:02d}", "asof_date": pd.Timestamp(yy, mm, dd),
                         "series": name, "value": float(v["value"])})
df = pd.DataFrame(rows)
df.to_parquet(RAW / "cleveland_nowcast_month.parquet")
print(df.groupby("series").size())
print(df.tail())
