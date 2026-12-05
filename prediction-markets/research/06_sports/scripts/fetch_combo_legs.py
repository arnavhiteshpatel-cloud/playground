"""For settled live-tier combos whose legs are all game-winner markets in distinct games,
fetch (a) the combo's trade prints, (b) 1-min candles of every leg in the 30 min before each
combo trade (batch endpoint). Output: combo_gw_trades.parquet, combo_gw_legcandles.parquet"""
import sys, json
from pathlib import Path
ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
import pandas as pd, numpy as np
from pm import kalshi
OUT = ROOT / "data" / "raw" / "06_sports"
GW = ("KXNFLGAME", "KXNBAGAME", "KXNHLGAME", "KXNCAAFGAME", "KXNCAAMBGAME", "KXMLBGAME")

b = pd.read_parquet(OUT / "combos_live.parquet")
b = b[b.result.isin(["yes", "no"])]
b = b[b.leg_series.map(lambda s: all(x in GW for x in s.split(",")))]
b = b[b.legs.map(lambda s: len({l["event_ticker"] for l in json.loads(s)}) == len(json.loads(s)))]
print("combos", len(b), flush=True)
tr = []
for i, tk in enumerate(b.ticker):
    for t in kalshi.trades(ticker=tk, historical=False):
        tr.append(dict(ticker=tk, ts=pd.Timestamp(t["created_time"]).timestamp(), yes_price=float(t["yes_price_dollars"]),
                       count=float(t["count_fp"]), taker_side=t.get("taker_side")))
    if i % 50 == 0: print("trades", i, len(tr), flush=True)
T = pd.DataFrame(tr); T.to_parquet(OUT / "combo_gw_trades.parquet")
# leg candles around each combo trade (first trade per combo)
first = T.sort_values("ts").groupby("ticker").first().reset_index()
legs = dict(zip(b.ticker, b.legs.map(json.loads)))
first["bucket"] = (first.ts // 1800).astype(int)
rows = []
for bk, g in first.groupby("bucket"):
    tks = sorted({l["market_ticker"] for c in g.ticker for l in legs[c]})
    lo, hi = int(bk * 1800 - 1800), int(bk * 1800 + 1800)
    for j in range(0, len(tks), 100):
        d = kalshi.batch_candlesticks(tks[j:j + 100], lo, hi, 1)
        for tk, cs in d.items():
            for c in cs:
                rows.append(dict(ticker=tk, ts=c["end_period_ts"], bid=float(c["yes_bid"].get("close_dollars") or np.nan),
                                 ask=float(c["yes_ask"].get("close_dollars") or np.nan), bucket=bk))
    print("bucket", bk, len(rows), flush=True)
pd.DataFrame(rows).to_parquet(OUT / "combo_gw_legcandles.parquet")
b.to_parquet(OUT / "combo_gw_markets.parquet")
