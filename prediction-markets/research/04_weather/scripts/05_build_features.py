"""Build daily (city, LST date) forecast features without look-ahead + CLI truth.

Decision times (local standard time, LST):
  EVE  = D-1 20:00 LST, uses *_previous_day2 (init <= valid-48h, ~ >=44h old) over all 24 LST hours of D.
  MORN = D   09:00 LST, uses *_previous_day1 (init <= valid-24h) over LST hours 00..20 of D
         (latest valid hour 20:00 -> init <= D-1 20:00(+3h tolerance) -> available well before 09:00 even
          with ~8h model latency).
Output: data/raw/04_weather/features.parquet
"""
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(Path(__file__).parent))
import pandas as pd, numpy as np
from stations import STATIONS

D = ROOT / "data/raw/04_weather"
cli = pd.read_parquet(D / "cli.parquet")
cli["date"] = pd.to_datetime(cli.date)
feats = []
for model, short in [("gfs_seamless", "gfs"), ("ecmwf_ifs025", "ecm"), ("ncep_nbm_conus", "nbm"), ("ncep_hrrr_conus", "hrrr")]:
    p = D / f"fc_{model}.parquet"
    if not p.exists():
        print("missing", p); continue
    f = pd.read_parquet(p)
    f["off"] = f.city.map({c: s["std_off"] for c, s in STATIONS.items()})
    f["lst"] = f.time.dt.tz_localize(None) + pd.to_timedelta(f.off, unit="h")
    f["date"] = f.lst.dt.normalize(); f["hr"] = f.lst.dt.hour
    out = []
    if "temperature_2m_previous_day2" in f:
        g = f.groupby(["city", "date"])["temperature_2m_previous_day2"]
        out.append(g.max().rename(f"{short}_eve_max")); out.append(g.min().rename(f"{short}_eve_min"))
        out.append(g.count().rename(f"{short}_eve_n"))
    m = f[f.hr <= 20]
    g = m.groupby(["city", "date"])["temperature_2m_previous_day1"]
    out.append(g.max().rename(f"{short}_morn_max")); out.append(g.count().rename(f"{short}_morn_n"))
    # 'analysis-like' day-0 max, for diagnostics only (NOT usable for decisions: look-ahead)
    out.append(f.groupby(["city", "date"])["temperature_2m"].max().rename(f"{short}_d0_max"))
    feats.append(pd.concat(out, axis=1))
F = pd.concat(feats, axis=1).reset_index()
# require full hour coverage
for short in ["gfs", "ecm", "nbm", "hrrr"]:
    if f"{short}_eve_n" in F:
        F.loc[F[f"{short}_eve_n"] < 24, [f"{short}_eve_max", f"{short}_eve_min"]] = np.nan
    if f"{short}_morn_n" in F:
        F.loc[F[f"{short}_morn_n"] < 21, f"{short}_morn_max"] = np.nan
F = F.merge(cli[["city", "date", "high", "low", "high_time"]], on=["city", "date"], how="left")
F.to_parquet(D / "features.parquet", index=False)
print(F.describe().T.to_string())
