"""Part B: free public external data.
  * RBOB gasoline front-month futures (RB=F) and WTI (CL=F) daily OHLC from Yahoo Finance chart API
  * FRED: GASREGW (EIA weekly US regular retail gas), CPIAUCSL, ICSA (initial claims, SA),
    DGASNYH (NY Harbor conventional gasoline spot, daily), DCOILWTICO (WTI spot, daily)
Outputs parquet files in data/raw/05_econ_structural/.
"""
import sys, io
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import pandas as pd
from pm.http import get_json, get_text

RAW = ROOT / "data/raw/05_econ_structural"


def yahoo(sym, rng="5y"):
    d = get_json(f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}",
                 {"range": rng, "interval": "1d"})
    r = d["chart"]["result"][0]
    q = r["indicators"]["quote"][0]
    df = pd.DataFrame({"ts": pd.to_datetime(r["timestamp"], unit="s", utc=True),
                       "open": q["open"], "high": q["high"], "low": q["low"], "close": q["close"]})
    df["date"] = df.ts.dt.tz_convert("America/New_York").dt.date
    return df.dropna(subset=["close"])


for sym, name in []:  # Yahoo returns HTTP 429 to this sandbox (2026-12-05); disabled -> FRED DGASNYH used instead
    try:
        df = yahoo(sym); df.to_parquet(RAW / f"yahoo_{name}_daily.parquet"); print(name, len(df), df.date.max())
    except Exception as e:
        print("yahoo failed", sym, e)

import subprocess, time
# NOTE: python-requests to fred.stlouisfed.org times out from this sandbox (curl works), so FRED is
# fetched with curl, sequentially with a 1 s pause (5 small requests; FRED is not an exchange).
for sid in ["GASREGW", "CPIAUCSL", "ICSA", "DGASNYH", "DCOILWTICO"]:
    txt = subprocess.run(["curl", "-s", "-m", "60", f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={sid}"],
                         capture_output=True, text=True, check=True).stdout
    time.sleep(1)
    df = pd.read_csv(io.StringIO(txt)); df.columns = ["date", "value"]
    df["value"] = pd.to_numeric(df.value, errors="coerce")
    df.to_parquet(RAW / f"fred_{sid}.parquet"); print(sid, len(df), df.date.iloc[-1])
