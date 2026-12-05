"""Download Binance spot 1-second klines (data.binance.vision daily archives) and store
close/volume per second as parquet. Goes through pm.http's global throttle.
Usage: python c02_binance_1s.py SYMBOL START END   (dates inclusive, YYYY-MM-DD)"""
import sys, io, zipfile, datetime as dt
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import pandas as pd, numpy as np
from pm.http import _throttle, _session

OUT = ROOT / "data/raw/02_kalshi_crypto/binance1s"; OUT.mkdir(parents=True, exist_ok=True)

def day(sym, d):
    f = OUT / f"{sym}_{d}.parquet"
    if f.exists(): return
    url = f"https://data.binance.vision/data/spot/daily/klines/{sym}/1s/{sym}-1s-{d}.zip"
    for a in range(5):
        _throttle("data.binance.vision")
        r = _session.get(url, timeout=120)
        if r.status_code == 200: break
        if r.status_code == 404: print("missing", url); return
    z = zipfile.ZipFile(io.BytesIO(r.content))
    df = pd.read_csv(z.open(z.namelist()[0]), header=None, usecols=[0, 4, 5])
    df.columns = ["t", "close", "vol"]
    t = df.t.astype(np.int64)
    # 2025+ archives use microseconds
    df["t"] = (t // 1_000_000 if t.iloc[0] > 1e14 else t // 1000).astype(np.int64)
    df["close"] = df.close.astype(np.float64); df["vol"] = df.vol.astype(np.float32)
    df.to_parquet(f)

if __name__ == "__main__":
    sym, a, b = sys.argv[1], dt.date.fromisoformat(sys.argv[2]), dt.date.fromisoformat(sys.argv[3])
    d = a
    while d <= b:
        day(sym, d.isoformat()); d += dt.timedelta(days=1)
    print("done", sym)
