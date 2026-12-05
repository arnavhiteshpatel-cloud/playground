"""1-minute candles around every sampled LIVE-tier tape chunk (batch endpoint; it does not
serve historical-tier markets). Window = [first trade - 3 min, last trade + 62 min], so
markouts at +1/+5/+60 min can be computed for every print. Combo (KXMVE) markets skipped.
Output: ROOT/data/raw/08_calibration_mm/candles/<chunk>.parquet   (resumable)
"""
import sys, glob, math
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import pandas as pd
from concurrent.futures import ThreadPoolExecutor
from pm import kalshi
D = ROOT / "data/raw/08_calibration_mm"
OUT = D / "candles"; OUT.mkdir(exist_ok=True)


def f2(x, k):
    try:
        return float(x[k])
    except Exception:
        return float("nan")


def do_chunk(f):
    name = Path(f).stem
    of = OUT / f"{name}.parquet"
    if of.exists():
        return 0
    df = pd.read_parquet(f)
    if len(df) == 0 or df.tier.iloc[0] != "live":
        return 0
    df = df[~df.ticker.str.startswith("KXMVE")]
    ts = (pd.to_datetime(df.created_time, format="ISO8601", utc=True) - pd.Timestamp(0, tz="UTC")).dt.total_seconds()
    t0 = (int(ts.min()) // 60) * 60 - 180
    t1 = int(ts.max()) + 62 * 60
    periods = math.ceil((t1 - t0) / 60) + 1
    per_call = max(1, min(100, 10000 // periods - 1))
    tks = sorted(df.ticker.unique())
    rows = []
    for i in range(0, len(tks), per_call):
        part = tks[i:i + per_call]
        try:
            res = kalshi.batch_candlesticks(part, t0, t1, 1, cache=True)
        except Exception as e:
            print("err", name, str(e)[:200], flush=True); continue
        for tk, cs in res.items():
            for c in cs:
                rows.append((tk, c["end_period_ts"], f2(c.get("yes_bid", {}), "close_dollars"),
                             f2(c.get("yes_ask", {}), "close_dollars"), f2(c.get("price", {}), "close_dollars"),
                             float(c.get("volume_fp") or 0)))
    out = pd.DataFrame(rows, columns=["ticker", "end_ts", "bid", "ask", "last", "vol"])
    out["chunk"] = name
    out.to_parquet(of)
    return len(out)


files = sorted(glob.glob(str(D / "chunks/*.parquet")))
with ThreadPoolExecutor(3) as ex:
    n = 0
    for r in ex.map(do_chunk, files):
        n += 1
print("done", n)
