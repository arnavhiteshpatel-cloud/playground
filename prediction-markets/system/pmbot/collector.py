"""Prospective data collector: periodically snapshots order books (top N levels) and
market metadata for configured series and appends them to daily Parquet files. This is
how evidence is accumulated for strategies whose historical order-book data does not exist.

config:  mode = "collect"
         [strategy_params] collect_series = ["KXHIGHNY", ...], collect_depth = 5, collect_every_s = 60
"""
from __future__ import annotations
import datetime as dt, json, time
from pathlib import Path
import pandas as pd
from .kalshi_api import KalshiAPI, KalshiError


def run(cfg, max_cycles: int | None = None):
    api = KalshiAPI("prod")
    p = cfg.strategy_params
    series = p.get("collect_series", [])
    depth = int(p.get("collect_depth", 5)); every = float(p.get("collect_every_s", 60))
    out = Path(cfg.data_dir) / "snapshots"; out.mkdir(parents=True, exist_ok=True)
    n = 0
    while max_cycles is None or n < max_cycles:
        t0 = time.time(); rows = []
        for s in series:
            try:
                for m in api.markets(series_ticker=s, status="open"):
                    b = api.orderbook(m["ticker"], depth=depth)
                    rows.append({"ts": t0, "series": s, "ticker": m["ticker"], "event_ticker": m["event_ticker"],
                                 "close_time": m.get("close_time"), "strike": m.get("floor_strike") or m.get("cap_strike"),
                                 "volume": float(m.get("volume_fp") or 0), "oi": float(m.get("open_interest_fp") or 0),
                                 "bids": json.dumps(b["yes_bids"][:depth]), "asks": json.dumps(b["yes_asks"][:depth])})
            except KalshiError as e:
                print("collector error", s, e)
        if rows:
            day = dt.datetime.utcfromtimestamp(t0).strftime("%Y%m%d")
            f = out / f"books_{day}.parquet"
            df = pd.DataFrame(rows)
            if f.exists():
                df = pd.concat([pd.read_parquet(f), df], ignore_index=True)
            tmp = f.with_suffix(".tmp"); df.to_parquet(tmp, index=False); tmp.replace(f)
        n += 1
        time.sleep(max(0, every - (time.time() - t0)))
