"""Sample the Kalshi public trade tape market-wide (both historical and live tiers).

For each calendar day D in [START, END] we draw K uniformly random timestamps t and
request the newest <=1000 trades in [t, t+WINDOW]. Each response is a contiguous
'chunk' of the exchange-wide tape (~seconds to minutes long). Chunk duration is
recorded so trades can be re-weighted by tape intensity (1/duration) to obtain
trade-count-weighted population estimates.

Output: ROOT/data/raw/08_calibration_mm/chunks/<YYYYMMDD>_<k>.parquet  (resumable)
Usage:  python collect_tape.py [K_per_day] [start YYYY-MM-DD] [end YYYY-MM-DD]
"""
import sys, os, datetime as dt, random
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import pandas as pd
from pm.http import get_json
from pm import kalshi

B = kalshi.BASE
OUT = ROOT / "data/raw/08_calibration_mm/chunks"
OUT.mkdir(parents=True, exist_ok=True)
WINDOW = 3600

K = int(sys.argv[1]) if len(sys.argv) > 1 else 4
START = dt.date.fromisoformat(sys.argv[2]) if len(sys.argv) > 2 else dt.date(2026, 1, 1)
END = dt.date.fromisoformat(sys.argv[3]) if len(sys.argv) > 3 else dt.date(2026, 12, 3)
cut = kalshi.cutoff()
TRADE_CUT = kalshi.to_ts(cut["trades_created_ts"])
now = dt.datetime.now(dt.timezone.utc).timestamp()


def job(day, k):
    f = OUT / f"{day:%Y%m%d}_{k}.parquet"
    if f.exists():
        return 0
    rng = random.Random(f"{day}-{k}")
    t0 = dt.datetime(day.year, day.month, day.day, tzinfo=dt.timezone.utc).timestamp()
    t = int(t0 + rng.random() * 86400)
    if t + WINDOW > now - 600:
        return 0
    # tier by trade time; a window straddling the cutoff is shifted to one side
    hist = t + WINDOW <= TRADE_CUT
    if not hist and t < TRADE_CUT:
        t = int(TRADE_CUT)
    path = "/historical/trades" if hist else "/markets/trades"
    d = get_json(B + path, {"min_ts": t, "max_ts": t + WINDOW, "limit": 1000}, cache=True)
    tr = d.get("trades", [])
    df = pd.DataFrame(tr)
    if len(df) == 0:
        df = pd.DataFrame({"ticker": pd.Series(dtype=str)})
    df["chunk"] = f"{day:%Y%m%d}_{k}"
    df["chunk_t"] = t
    df["chunk_full"] = len(tr) < 1000      # whole window captured
    df["tier"] = "historical" if hist else "live"
    df.to_parquet(f)
    return len(df)


jobs = []
d = START
while d <= END:
    for k in range(K):
        jobs.append((d, k))
    d += dt.timedelta(days=1)
random.Random(1).shuffle(jobs)   # spread over the year so partial runs are unbiased
done = 0
with ThreadPoolExecutor(3) as ex:
    for n in ex.map(lambda a: job(*a), jobs):
        done += 1
        if done % 100 == 0:
            print(done, len(jobs), flush=True)
print("finished", len(jobs))
