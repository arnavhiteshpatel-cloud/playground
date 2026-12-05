"""H4 data: settled hourly above/below strike ladders (KXBTCD / KXETHD), markets + 1-min candles
over the last LAST_MIN minutes before close, live tier (batch endpoint).
Usage: python c09_hourly.py SERIES START END [LAST_MIN]"""
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import pandas as pd, numpy as np
from pm import kalshi as k
from c03_candles import flat
RAW = ROOT / "data/raw/02_kalshi_crypto"
OUT = RAW / "hourly"; OUT.mkdir(parents=True, exist_ok=True)
BAND = 0.02
KEEP = ["ticker", "event_ticker", "open_time", "close_time", "floor_strike", "cap_strike", "strike_type",
        "expiration_value", "result", "volume_fp"]

def main(series, start, end, last_min=40):
    fm = OUT / f"markets_{series}_{start}_{end}.parquet"
    if not fm.exists():
        rows = [{c: m.get(c) for c in KEEP} for m in k.markets(series_ticker=series, status="settled",
                min_close_ts=int(k.to_ts(start + "T00:00:00Z")), max_close_ts=int(k.to_ts(end + "T00:00:00Z")))]
        mk = pd.DataFrame(rows)
        for c in ("open_time", "close_time"): mk[c] = pd.to_datetime(mk[c], utc=True, format="ISO8601")
        mk["volume"] = mk.volume_fp.astype(float)
        mk.to_parquet(fm)
    mk = pd.read_parquet(fm)
    # keep strikes within +-BAND of the settlement value (far strikes never trade near close)
    ev = pd.to_numeric(mk.expiration_value.astype(str).str.replace(",", ""), errors="coerce")
    mk = mk[(mk.floor_strike / ev - 1).abs() <= BAND]
    print(series, len(mk), "markets", mk.event_ticker.nunique(), "events", flush=True)
    fc = OUT / f"candles_{series}_{start}_{end}.parquet"
    done = set(pd.read_parquet(fc).ticker) if fc.exists() else set()
    allrows = [pd.read_parquet(fc)] if fc.exists() else []
    for ev, d in mk.groupby("event_ticker"):
        if set(d.ticker) <= done: continue
        ct = int(d.close_time.max().timestamp())
        t0 = max(int(d.open_time.min().timestamp()) - 60, ct - 60 * last_min)
        tks = list(d.ticker)
        per = (ct - t0) // 60 + 1
        step = max(1, min(100, 10000 // per))
        rows = []
        for i in range(0, len(tks), step):
            res = k.batch_candlesticks(tks[i:i + step], t0, ct, 1)
            for tk, cs in res.items(): rows += flat(tk, cs)
        allrows.append(pd.DataFrame(rows))
        if len(allrows) % 50 == 0:
            pd.concat(allrows).to_parquet(fc); print(ev, flush=True)
    pd.concat(allrows).to_parquet(fc)

if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], sys.argv[3], int(sys.argv[4]) if len(sys.argv) > 4 else 40)
