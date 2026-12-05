"""Sportsbook bonus-bet conversion using a Kalshi hedge (manual, one-time 'matched betting').
For a non-stake-returned bonus bet of $B on side X at book decimal odds D, hedge by buying
N = B*(D-1) Kalshi contracts on the other side at executable cost c (+ taker fee f):
  locked profit = B*(D-1)*(1 - c - f)   (identical in both outcomes)
Qualifying cash bet of $Q on X at D hedged with N=Q*D contracts: P/L = Q*D*(1-c-f) - Q.
Uses ESPN-displayed book closing moneylines (ESPN BET / DraftKings) and Kalshi T-5min
executable prices. Writes results/promo_conversion.csv"""
import numpy as np, pandas as pd
from common import RAW, RES, taker_fee


def dec(a):
    try: a = float(str(a).replace("+", ""))
    except (TypeError, ValueError): return np.nan
    return 1 + a / 100 if a > 0 else 1 + 100 / -a if a < 0 else np.nan


od = pd.read_parquet(RAW / "espn_odds.parquet")
P = pd.read_parquet(RES / "pairs.parquet")
P = P[P.off == -5][["event_ticker", "ticker", "ex_ask_a", "ex_bid_a", "series", "start_ts_a"]]
d = od.merge(P, on="event_ticker")
rows = []
for r in d.itertuples():
    for side in ("home", "away"):
        tk = getattr(r, f"{side}_ticker"); D = dec(getattr(r, f"{side}_ml_close"))
        if not isinstance(tk, str) or np.isnan(D): continue
        # hedge = buy the OTHER team: if X is ticker a, buy NO(a) at 1-bid_a; else buy YES(a) at ask_a
        c = (1 - r.ex_bid_a) if tk == r.ticker else r.ex_ask_a
        if not (0 < c < 1): continue
        f = taker_fee(r.series, c, r.start_ts_a)
        rows.append(dict(event_ticker=r.event_ticker, series=r.series, side=side, D=D, hedge_cost=c, fee=f,
                         bonus_conv=(D - 1) * (1 - c - f), qual_pl_per_dollar=D * (1 - c - f) - 1))
x = pd.DataFrame(rows)
x.to_csv(RES / "promo_conversion.csv", index=False)
best = x.loc[x.groupby("event_ticker").bonus_conv.idxmax()]
print("games", best.event_ticker.nunique())
print("bonus-bet conversion (best side per game) quantiles:", best.bonus_conv.quantile([.1, .25, .5, .75, .9]).round(3).to_dict())
lo = x[x.D >= 3.0]
print("bonus conv when betting a +200 or longer dog:", lo.bonus_conv.quantile([.25, .5, .75, .9]).round(3).to_dict(), "n", len(lo))
print("qualifying-bet P/L per $ (best side):", x.loc[x.groupby("event_ticker").qual_pl_per_dollar.idxmax()].qual_pl_per_dollar.quantile([.1, .5, .9]).round(3).to_dict())
print("by series median best conv:", best.groupby("series").bonus_conv.median().round(3).to_dict())
