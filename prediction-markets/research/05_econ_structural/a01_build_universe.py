"""Part A step 1: build a broad, category-stratified sample of multi-market Kalshi events
that SETTLED in the live tier window (after the historical cutoff, 2026-10-05) so that
1-min candles are available through the batch endpoint.

Selection (deterministic):
  * series currently having open events (snapshot of /events?status=open, 2026-12-05),
    grouped by (category, collateral_return_type in {MECNET, DIRECNET});
  * within each group prefer recurring series (15min/hourly/daily/weekly/monthly), then
    custom/one_off/annual, ordered by # of open events; take up to N_SERIES per group;
  * for each series pull settled markets (settled 2026-10-06 .. 2026-12-04), keep events
    with >=2 markets, take up to N_EVENTS per series evenly spaced in time.
Output: data/raw/05_econ_structural/universe_markets.parquet, universe_events.parquet
"""
import sys, json, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import pandas as pd, numpy as np
from pm.http import get_json
from pm.kalshi import BASE, to_ts

RAW = ROOT / "data/raw/05_econ_structural"
N_SERIES, N_EVENTS = 8, 10
T0 = int(pd.Timestamp("2026-10-06", tz="UTC").timestamp())
T1 = int(pd.Timestamp("2026-12-04 12:00", tz="UTC").timestamp())
FREQ_RANK = {"fifteen_min": 0, "hourly": 0, "daily": 0, "weekly": 1, "monthly": 1,
             "custom": 2, "quarterly": 2, "one_off": 3, "annual": 3}

ev = pd.read_parquet(RAW / "open_events_snapshot.parquet")
ser = pd.DataFrame(json.load(open(RAW / "series_snapshot_20261205.json")))
ser = ser[["ticker", "frequency", "fee_type", "fee_multiplier"]].rename(columns={"ticker": "series_ticker"})
g = (ev[ev.collateral_return_type.isin(["MECNET", "DIRECNET"])]
     .groupby(["category", "series_ticker", "collateral_return_type"]).size().rename("n_open")
     .reset_index().merge(ser, on="series_ticker", how="left"))
g["frank"] = g.frequency.map(FREQ_RANK).fillna(3)
g = g.sort_values(["category", "collateral_return_type", "frank", "n_open"], ascending=[True, True, True, False])
sel = g.groupby(["category", "collateral_return_type"]).head(N_SERIES)
print(f"selected {len(sel)} series")

KEEP = ["ticker", "event_ticker", "strike_type", "floor_strike", "cap_strike", "custom_strike",
        "open_time", "close_time", "settlement_ts", "result", "expiration_value", "volume_fp",
        "open_interest_fp", "price_level_structure", "yes_sub_title", "title", "rules_primary"]
mrows = []
for i, r in enumerate(sel.itertuples()):
    p = {"series_ticker": r.series_ticker, "status": "settled", "min_settled_ts": T0,
         "max_settled_ts": T1, "limit": 1000, "mve_filter": "exclude"}
    ms, pages = [], 0
    while pages < 4:
        d = get_json(f"{BASE}/markets", p); pages += 1
        ms += d.get("markets", [])
        if not d.get("cursor") or not d.get("markets"): break
        p["cursor"] = d["cursor"]
    if not ms: continue
    df = pd.DataFrame(ms)
    df = df[[c for c in KEEP if c in df.columns]]
    sizes = df.groupby("event_ticker").size()
    evs = sizes[sizes >= 2].index.tolist()
    if not evs: continue
    ct = df[df.event_ticker.isin(evs)].groupby("event_ticker").close_time.max().sort_values()
    idx = np.unique(np.linspace(0, len(ct) - 1, min(N_EVENTS, len(ct))).round().astype(int))
    pick = ct.index[idx]
    df = df[df.event_ticker.isin(pick)].copy()
    df["series_ticker"] = r.series_ticker; df["category"] = r.category
    df["collateral_return_type"] = r.collateral_return_type
    df["fee_type"] = r.fee_type; df["fee_multiplier"] = r.fee_multiplier; df["frequency"] = r.frequency
    mrows.append(df)
    if i % 20 == 0: print(i, r.series_ticker, len(pick), "events")
mk = pd.concat(mrows, ignore_index=True)

# confirm per-event netting type / mutually_exclusive from the events endpoint (batched)
etk = mk.event_ticker.unique().tolist(); erows = []
for j in range(0, len(etk), 50):
    d = get_json(f"{BASE}/events", {"tickers": ",".join(etk[j:j + 50]), "limit": 200})
    for e in d.get("events", []):
        erows.append({k: e.get(k) for k in ["event_ticker", "series_ticker", "collateral_return_type",
                                            "mutually_exclusive", "title", "sub_title"]})
evdf = pd.DataFrame(erows)
mk = mk.drop(columns=["collateral_return_type"]).merge(
    evdf[["event_ticker", "collateral_return_type", "mutually_exclusive"]], on="event_ticker", how="left")
for c in ["volume_fp", "open_interest_fp"]:
    mk[c] = pd.to_numeric(mk[c], errors="coerce")
mk.to_parquet(RAW / "universe_markets.parquet")
evdf.to_parquet(RAW / "universe_events.parquet")
print(mk.groupby(["category", "collateral_return_type"]).event_ticker.nunique())
print("markets", len(mk), "events", mk.event_ticker.nunique())
