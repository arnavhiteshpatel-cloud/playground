"""Summarize live order-book snapshots (c05) -> touch depth / capacity by series and time-to-close."""
import glob, numpy as np, pandas as pd
from common import RAW, DER
d = pd.concat([pd.read_json(f, lines=True) for f in glob.glob(str(RAW / "orderbooks/*.jsonl"))])
d["ttc"] = (pd.to_datetime(d.close_time, utc=True) - pd.Timestamp("1970-01-01", tz="UTC")).dt.total_seconds() - d.ts
d = d.dropna(subset=["best_bid", "best_ask"])
d["spread"] = d.best_ask - d.best_bid
d["mid"] = (d.best_ask + d.best_bid) / 2
d["ttc_bin"] = pd.cut(d.ttc, [0, 120, 300, 600, 900], labels=["<2m", "2-5m", "5-10m", "10-15m"])
d["band"] = pd.cut(d.mid, [0, .1, .3, .7, .9, 1], labels=["<.1", ".1-.3", ".3-.7", ".7-.9", ">.9"])
# $ notional available to a YES taker at the touch and within 2c (contracts * price)
d["ask_usd_touch"] = d.ask_sz * d.best_ask
d["ask_usd_2c"] = d.ask_depth_2c * (d.best_ask + 0.01)
cols = ["spread", "bid_sz", "ask_sz", "ask_depth_1c", "ask_depth_2c", "ask_usd_touch", "ask_usd_2c"]
pd.set_option("display.width", 250)
print("snapshots", len(d), "time span (min)", round((d.ts.max() - d.ts.min()) / 60, 1))
T = d.groupby("series")[cols].median().round(3); T["n"] = d.groupby("series").size(); print(T.to_string())
T2 = d[d.band == ".3-.7"].groupby(["series"])[cols].median().round(3); print("mid in .3-.7:\n", T2.to_string())
T3 = d.groupby(["series", "ttc_bin"], observed=True)[["spread", "ask_sz", "ask_depth_2c"]].median().round(3); print(T3.to_string())
T.to_csv(DER / "orderbook_summary.csv")
