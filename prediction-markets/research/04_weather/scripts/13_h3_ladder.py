"""H3: bracket-ladder coherence. Each daily event is a complete partition (less X, 4 x 2F brackets,
greater Y). At each hourly candle close, sum YES asks (cost of buying the whole ladder, pays exactly $1)
and sum YES bids (proceeds of selling the ladder = buying all NO). Arb if
  sum(ask) + sum(fee(ask)) < 1      or   sum(bid) - sum(fee(1-bid)) > 1  (buy all NO: cost sum(1-bid), pays 5)
Candle closes of different markets are not simultaneous -> optimistic; any 'arb' found is an upper bound.
"""
from common import *
mk = load_markets()
cd = load_candles(60)
cd = cd.merge(mk[["ticker", "event_ticker", "series", "city", "kind"]], on="ticker")
n_mk = mk.groupby("event_ticker").size()
cd = cd[cd.event_ticker.map(n_mk) == 6]
g = cd.groupby(["series", "event_ticker", "ts"])
agg = g.agg(n=("ticker", "size"), sum_ask=("ask_c", "sum"), sum_bid=("bid_c", "sum"),
            max_ask=("ask_c", "max"), vol=("vol", "sum")).reset_index()
cd["fa"] = fee(cd.ask_c); cd["fb"] = fee(1 - cd.bid_c)
f = cd.groupby(["series", "event_ticker", "ts"]).agg(fee_ask=("fa", "sum"), fee_bid=("fb", "sum")).reset_index()
agg = agg.merge(f, on=["series", "event_ticker", "ts"])
agg = agg[agg.n == 6]
valid = agg[(agg.max_ask < 1)]                    # all six have an offer
valid = valid.assign(buy_edge=1 - valid.sum_ask - valid.fee_ask,
                     sell_edge=(valid.sum_bid - 1) - valid.fee_bid)
print("event-hours with full ladder quotes:", len(valid))
print(valid[["sum_ask", "sum_bid", "buy_edge", "sell_edge"]].describe().round(4).to_string())
print("buy-ladder arb hours:", (valid.buy_edge > 0).sum(), " sell-ladder arb hours:", (valid.sell_edge > 0).sum())
print(valid.groupby("series")[["sum_ask", "sum_bid"]].median().round(3).to_string())
valid.to_parquet(D / "h3_ladder.parquet", index=False)
print(valid[(valid.buy_edge > 0) | (valid.sell_edge > 0)].head(20).to_string())
