"""Traded contracts/day per market from the shadow collector's cumulative sharesTraded counter -> out/volume_rate.csv"""
import glob
from pathlib import Path
import pandas as pd
R = Path(__file__).resolve().parents[2] / "data/raw/09_pmus_lip"
b = pd.concat([pd.read_parquet(f, columns=["slug", "ts", "shares_traded"]) for f in glob.glob(str(R / "books_*.parquet")) + glob.glob(str(R / "targeted/books_*.parquet"))])
b["v"] = pd.to_numeric(b.shares_traded, errors="coerce")
g = b.dropna().sort_values("ts").groupby("slug").agg(t0=("ts", "first"), t1=("ts", "last"), v0=("v", "first"), v1=("v", "last"))
g["vol_per_day"] = (g.v1 - g.v0) / ((g.t1 - g.t0) / 86400)
g[["vol_per_day"]].to_csv(Path(__file__).parent / "out/volume_rate.csv"); print(g.vol_per_day.describe())
