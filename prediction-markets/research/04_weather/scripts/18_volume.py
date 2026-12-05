"""Traded volume per series (live tier, Oct 5 - Dec 4 2026) from 60-min candles:
contracts/day and approximate $ notional/day (contracts x mean trade price)."""
from common import *
mk = load_markets()
cd = load_candles(60).merge(mk[["ticker", "series", "event_ticker"]], on="ticker")
cd["usd"] = cd.vol * cd.px_mean.fillna((cd.bid_c + cd.ask_c) / 2)
g = cd.groupby("series").agg(events=("event_ticker", "nunique"), contracts=("vol", "sum"), usd=("usd", "sum"))
g["contracts_per_day"] = g.contracts / g.events; g["usd_per_day"] = g.usd / g.events
g = g.sort_values("usd_per_day", ascending=False)
print(g.round(0).to_string())
g.to_csv(ROOT / "research/04_weather/volume_by_series.csv")
