"""Part B diagnostic: market-implied median of tomorrow's AAA price (strike where the YES mid crosses 0.5,
linear interpolation) at several decision hours vs realized, compared with the b05 model and random walk.
Reuses b05's market_state() via import-free re-implementation of the same conservative candle logic."""
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import numpy as np, pandas as pd
RAW = ROOT / "data/raw/05_econ_structural"; OUTD = ROOT / "research/05_econ_structural/out"
mk = pd.read_parquet(RAW / "mk_KXAAAGASD.parquet"); mk = mk[mk.ticker.str.startswith("KXAAAGASD-")].copy()
mk["xv"] = pd.to_numeric(mk.expiration_value, errors="coerce")
mk["date"] = pd.to_datetime(mk.event_ticker.str.slice(10, 17), format="%y%b%d")
cd = pd.read_parquet(RAW / "cd_KXAAAGASD_p60.parquet"); cdg = dict(tuple(cd.groupby("ticker")))
P = pd.read_csv(OUTD / "gas_forecasts.csv", parse_dates=["date"]).set_index("date")
out = []
for hour in [15, 21, 3]:
    for D, g in mk.groupby("date"):
        if D not in P.index: continue
        dec = pd.Timestamp(D - pd.Timedelta(days=1)).tz_localize("UTC") + pd.Timedelta(hours=hour)
        if hour < 12: dec += pd.Timedelta(days=1)
        ts = dec.timestamp(); pts = []
        for r in g.itertuples():
            c = cdg.get(r.ticker)
            if c is None: continue
            c = c[c.ts <= ts]
            if not len(c): continue
            l = c.sort_values("ts").iloc[-1]
            b = l.bid_c if l.bid_c > 0 else 0.0; a = l.ask_c if 0 < l.ask_c < 1 else 1.0
            pts.append((r.floor_strike, (a + b) / 2))
        pts = sorted(pts)
        if len(pts) < 3: continue
        xs = np.array([p[0] for p in pts]); ms = np.array([p[1] for p in pts])
        # mids are decreasing in strike; find crossing of 0.5
        idx = np.where((ms[:-1] >= 0.5) & (ms[1:] < 0.5))[0]
        if not len(idx): continue
        i = idx[0]; x = xs[i] + (ms[i] - 0.5) / (ms[i] - ms[i + 1]) * (xs[i + 1] - xs[i]) if ms[i] != ms[i + 1] else xs[i]
        out.append({"hour": hour, "date": D, "mkt_median": x, "actual": P.loc[D, "y_true"], "model": P.loc[D, "mu"],
                    "rw": P.loc[D, "a_prev"]})
O = pd.DataFrame(out)
for h, g in O.groupby("hour"):
    r = lambda c: 100 * np.sqrt(((g[c] - g.actual) ** 2).mean())
    print(f"hour {h:2d} UTC n={len(g)}  RMSE cents: market-implied median {r('mkt_median'):.2f} | model {r('model'):.2f} | random walk {r('rw'):.2f}")
O.to_csv(OUTD / "gas_market_implied_median.csv", index=False)
