"""Depth / capacity from order-book snapshots (06_orderbook_collector.py output)."""
from common import *
import json, glob
recs = []
for fn in sorted(glob.glob(str(D / "orderbooks/*.jsonl"))):
    for line in open(fn):
        r = json.loads(line)
        yes = [(float(p), float(q)) for p, q in (r["yes"] or [])]
        no = [(float(p), float(q)) for p, q in (r["no"] or [])]
        bb = max([p for p, q in yes], default=0.0); bn = max([p for p, q in no], default=0.0)
        ask = 1 - bn if bn > 0 else 1.0
        bq = sum(q for p, q in yes if p == bb); aq = sum(q for p, q in no if p == bn)
        # $ notional available to BUY YES within 2c / 5c of best ask (= NO bids within 2c/5c)
        def dollars(levels, best, w):  # cost of buying YES lifting NO bids within w
            return sum(q * (1 - p) for p, q in levels if p >= best - w + 1e-9)
        recs.append(dict(ts=r["ts"], ticker=r["ticker"], series=r["series"], event=r["event"], bid=bb, ask=ask,
                         bid_qty=bq, ask_qty=aq, ask_usd_touch=aq * ask, bid_usd_touch=bq * bb,
                         buy_usd_2c=dollars(no, bn, 0.02), buy_usd_5c=dollars(no, bn, 0.05)))
X = pd.DataFrame(recs)
X["spread"] = X.ask - X.bid
X["city"] = X.series.map(SERIES_CITY)
live = X[(X.bid > 0.02) & (X.ask < 0.98)]
s = live.groupby("series").agg(n=("ticker", "size"), spread_med=("spread", "median"),
                               ask_usd_touch_med=("ask_usd_touch", "median"), bid_usd_touch_med=("bid_usd_touch", "median"),
                               buy_usd_5c_med=("buy_usd_5c", "median")).sort_values("ask_usd_touch_med", ascending=False)
pd.set_option("display.width", 200)
print("snapshots:", X.ts.nunique(), "markets:", X.ticker.nunique())
print(s.round(2).to_string())
s.to_csv(ROOT / "research/04_weather/depth_by_series.csv")
