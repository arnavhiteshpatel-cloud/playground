"""Fetch 1-min candles (yes_bid/yes_ask OHLC, last price, volume) for all settled 15-min
markets of the given series using the batch endpoint; one parquet per UTC day (resumable).
Usage: python c03_candles.py SERIES1 SERIES2 ..."""
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import pandas as pd, numpy as np
from pm import kalshi as k

RAW = ROOT / "data/raw/02_kalshi_crypto"
OUT = RAW / "candles15m"; OUT.mkdir(parents=True, exist_ok=True)
MAXP = 10000

def g(d, key):
    if d is None: return np.nan
    v = d.get(key + "_dollars", d.get(key))
    return float(v) if v not in (None, "") else np.nan

def flat(tk, cs):
    rows = []
    for c in cs:
        b, a, p = c.get("yes_bid") or {}, c.get("yes_ask") or {}, c.get("price") or {}
        rows.append(dict(ticker=tk, end_ts=int(c["end_period_ts"]),
            bid_o=g(b, "open"), bid_h=g(b, "high"), bid_l=g(b, "low"), bid_c=g(b, "close"),
            ask_o=g(a, "open"), ask_h=g(a, "high"), ask_l=g(a, "low"), ask_c=g(a, "close"),
            px_c=g(p, "close"), px_mean=g(p, "mean"),
            vol=float(c.get("volume_fp", c.get("volume")) or 0),
            oi=float(c.get("open_interest_fp", c.get("open_interest")) or 0)))
    return rows

def main(series):
    mk = pd.concat([pd.read_parquet(RAW / f"markets_{s}.parquet") for s in series])
    mk["day"] = mk.close_time.dt.strftime("%Y-%m-%d")
    tag = "-".join(x.replace("KX", "").replace("15M", "") for x in series)
    import os
    days = sorted(mk.day.unique(), reverse=True)  # newest first
    days = [d for d in days if d >= os.environ.get("MIN_DAY", "2000-01-01")]
    for day in days:
        dd = mk[mk.day == day]
        f = OUT / f"{tag}_{day}.parquet"
        if f.exists(): continue
        dd = dd.sort_values("close_time")
        rows = []
        # greedy chunks so that n_tickers * span_minutes <= MAXP
        items = list(dd.itertuples())
        i = 0
        while i < len(items):
            j = i + 1
            while j < len(items):
                t0 = min(x.open_time for x in items[i:j+1]).timestamp() - 60
                t1 = max(x.close_time for x in items[i:j+1]).timestamp()
                if (j + 1 - i) * ((t1 - t0) / 60 + 1) > MAXP or (j + 1 - i) > 100: break
                j += 1
            chunk = items[i:j]
            t0 = int(min(x.open_time for x in chunk).timestamp() - 60)
            t1 = int(max(x.close_time for x in chunk).timestamp())
            res = k.batch_candlesticks([x.ticker for x in chunk], t0, t1, 1)
            for tk, cs in res.items(): rows += flat(tk, cs)
            # older archived markets are not served by the batch endpoint -> per-market fallback
            for x in chunk:
                if x.ticker not in res:
                    cs = k.candlesticks(x.series, x.ticker, int(x.open_time.timestamp() - 60),
                                        int(x.close_time.timestamp()), 1, historical=True, cache=False)
                    rows += flat(x.ticker, cs)
            i = j
        pd.DataFrame(rows).to_parquet(f)
        print(day, len(dd), len(rows), flush=True)

if __name__ == "__main__":
    main(sys.argv[1:] or ["KXBTC15M", "KXETH15M", "KXSOL15M", "KXXRP15M"])
