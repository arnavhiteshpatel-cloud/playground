"""Q3: combo price vs product of leg prices (legs = game winners in distinct games, assumed
independent). Leg probability = leg mid from the last 1-min candle at/before the combo's first
trade. Compares combo first-trade YES price to prod(leg mids) and to prod(leg asks) (cost of
replicating the parlay leg by leg is NOT exact: a parlay is not a static portfolio of legs).
results/combo_vs_legs.csv"""
import json
import numpy as np, pandas as pd
from common import RAW, RES
M = pd.read_parquet(RAW / "combo_gw_markets.parquet"); T = pd.read_parquet(RAW / "combo_gw_trades.parquet")
L = pd.read_parquet(RAW / "combo_gw_legcandles.parquet").sort_values("ts")
first = T.sort_values("ts").groupby("ticker").first().reset_index()
legs = dict(zip(M.ticker, M.legs.map(json.loads))); res = dict(zip(M.ticker, M.result))
Lg = {k: g for k, g in L.groupby("ticker")}
rows = []
for r in first.itertuples():
    pm, pa, ok = 1.0, 1.0, True
    for l in legs[r.ticker]:
        g = Lg.get(l["market_ticker"])
        if g is None: ok = False; break
        g = g[g.ts <= r.ts]
        if g.empty or not (0 < g.bid.iloc[-1] < g.ask.iloc[-1] <= 1): ok = False; break
        mid = (g.bid.iloc[-1] + g.ask.iloc[-1]) / 2; ask = g.ask.iloc[-1]; bid = g.bid.iloc[-1]
        if l["side"] == "yes": pm *= mid; pa *= ask
        else: pm *= 1 - mid; pa *= 1 - bid
    if not ok: continue
    rows.append(dict(ticker=r.ticker, n_legs=len(legs[r.ticker]), combo_yes=r.yes_price, taker=r.taker_side, q=r.count,
                     prod_mid=pm, prod_ask=pa, y=int(res[r.ticker] == "yes")))
d = pd.DataFrame(rows); d["ratio"] = d.combo_yes / d.prod_mid
d.to_csv(RES / "combo_vs_legs.csv", index=False)
print("combos priced", len(d), "of", len(first))
print("combo YES price / product of leg mids: median", round(d.ratio.median(), 3), "IQR", d.ratio.quantile([.25, .75]).round(3).to_dict())
print("by legs:", d.groupby("n_legs").ratio.median().round(3).to_dict(), d.n_legs.value_counts().to_dict())
print("share combo YES price > product of leg ASKS:", round((d.combo_yes > d.prod_ask).mean(), 3))
print("by taker side ratio:", d.groupby("taker").ratio.median().round(3).to_dict())
print("realized: mean y", d.y.mean().round(3), "mean combo price", d.combo_yes.mean().round(3), "mean prod_mid", d.prod_mid.mean().round(3))
