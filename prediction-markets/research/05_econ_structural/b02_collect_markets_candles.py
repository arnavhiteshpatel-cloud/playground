"""Part B: collect settled markets + hourly candles for scheduled-release series.
Usage: python b02_collect_markets_candles.py SERIES [SERIES ...] [--days N] [--period 60]
For each settled market (historical + live tiers) fetches candles over the last N days
before close (default 10 days, hourly) - one request per market, cached (immutable).
Outputs data/raw/05_econ_structural/mk_<SERIES>.parquet and cd_<SERIES>.parquet
"""
import sys, argparse
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import pandas as pd
from pm import kalshi
from pm.http import get_json

RAW = ROOT / "data/raw/05_econ_structural"
ap = argparse.ArgumentParser()
ap.add_argument("series", nargs="+")
ap.add_argument("--days", type=float, default=10)
ap.add_argument("--period", type=int, default=60)
ap.add_argument("--since", default=None, help="only markets closing after this date")
a = ap.parse_args()
cut = kalshi.to_ts(kalshi.cutoff()["market_settled_ts"])
KEEP = ["ticker", "event_ticker", "strike_type", "floor_strike", "cap_strike", "open_time", "close_time",
        "settlement_ts", "result", "expiration_value", "volume_fp", "open_interest_fp", "rules_primary"]


def f(x):
    try: return float(x)
    except Exception: return None


for s in a.series:
    hist = list(kalshi.markets(series_ticker=s, historical=True, cache=True))
    live = list(kalshi.markets(series_ticker=s, status="settled"))
    mk = pd.DataFrame(hist + live).drop_duplicates("ticker")
    mk = mk[[c for c in KEEP if c in mk.columns]].copy()
    mk["series"] = s
    if a.since:
        mk = mk[pd.to_datetime(mk.close_time) >= pd.Timestamp(a.since, tz="UTC")]
    mk.to_parquet(RAW / f"mk_{s}.parquet")
    rows = []
    for i, m in enumerate(mk.itertuples()):
        ct = int(kalshi.to_ts(m.close_time)); ot = int(kalshi.to_ts(m.open_time))
        st = max(ot, ct - int(a.days * 86400))
        settled_ts = kalshi.to_ts(m.settlement_ts) if isinstance(m.settlement_ts, str) and m.settlement_ts else ct
        is_hist = settled_ts < cut
        # max 5000 periods per request
        step = 5000 * 60 * a.period
        t = st
        while t < ct:
            te = min(ct, t + step)
            try:
                cs = kalshi.candlesticks(s, m.ticker, t, te, a.period, cache=True, historical=is_hist)
            except Exception as e:
                try:  # tier boundary may be fuzzy; try the other tier
                    cs = kalshi.candlesticks(s, m.ticker, t, te, a.period, cache=True, historical=not is_hist)
                except Exception as e2:
                    print("fail", m.ticker, e2); cs = []
            for c in cs:
                rows.append({"ticker": m.ticker, "ts": c["end_period_ts"],
                             "bid_o": f(c["yes_bid"].get("open_dollars")), "bid_c": f(c["yes_bid"].get("close_dollars")),
                             "ask_o": f(c["yes_ask"].get("open_dollars")), "ask_c": f(c["yes_ask"].get("close_dollars")),
                             "px_c": f(c["price"].get("close_dollars")), "vol": f(c.get("volume_fp")),
                             "oi": f(c.get("open_interest_fp"))})
            t = te
        if i % 50 == 0: print(s, i, len(mk), flush=True)
    cd = pd.DataFrame(rows)
    cd.to_parquet(RAW / f"cd_{s}_p{a.period}.parquet")
    print(s, "markets", len(mk), "candles", len(cd))
