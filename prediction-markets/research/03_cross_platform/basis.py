"""Q2: Settlement-basis study for 15-minute crypto Up/Down contracts.

For every 15-min window in the lookback, compare outcomes of
  Kalshi KX{BTC,ETH}15M          (CF Benchmarks RTI, 60-s simple average before open/close; tie -> Yes)
  Polymarket US cpc-*-updown-15m (CF Benchmarks RTI, 60-s simple average [T-60s,T), 2dp; tie -> Up)
  Polymarket intl *-updown-15m   (Chainlink BTC/USD 60-s TWAP data stream; tie -> Up)  [info only for US persons]
Outputs data/raw/03_cross_platform/basis/basis_<asset>.parquet and prints agreement stats.
Usage: python basis.py --days 14
"""
from __future__ import annotations
import argparse, json, time
from datetime import datetime, timezone
import numpy as np, pandas as pd
from xplib import *

OUT = RAW / "basis"; OUT.mkdir(exist_ok=True)
GAMMA = "https://gamma-api.polymarket.com"
ASSETS = {"btc": ("KXBTC15M", "btc-updown-15m", "cpc-btc-updown-15m"),
          "eth": ("KXETH15M", "eth-updown-15m", "cpceth-eth-updown-15m")}


def kalshi_settled(series, min_close):
    out, cur = [], None
    while True:
        p = {"series_ticker": series, "status": "settled", "limit": 1000, "min_close_ts": int(min_close)}
        if cur: p["cursor"] = cur
        d = http.get_json(f"{KALSHI}/markets", p)
        out += d.get("markets", []); cur = d.get("cursor")
        if not cur or not d.get("markets"): return out


def run(asset, days):
    kser, pslug, uslug = ASSETS[asset]
    now = time.time()
    ks = kalshi_settled(kser, now - days * 86400)
    rows = []
    for k in ks:
        o = datetime.fromisoformat(k["open_time"].replace("Z", "+00:00"))
        c = datetime.fromisoformat(k["close_time"].replace("Z", "+00:00"))
        if (c - o).total_seconds() != 900: continue
        rows.append({"window_start": o, "window_end": c, "k_ticker": k["ticker"], "k_result": k.get("result"),
                     "k_open": k.get("floor_strike"), "k_close": float(k["expiration_value"]) if k.get("expiration_value") not in (None, "") else None,
                     "k_volume": float(k.get("volume_fp") or 0)})
    df = pd.DataFrame(rows).drop_duplicates("window_start").sort_values("window_start")
    df = df[df.window_end.map(lambda x: x.timestamp()) < now - 3600]
    # Polymarket intl (batch slugs, cache immutable resolved events)
    starts = [int(x.timestamp()) for x in df.window_start]
    intl = {}
    for i in range(0, len(starts), 50):
        sl = [f"{pslug}-{t}" for t in starts[i:i + 50]]
        for e in http.get_json(f"{GAMMA}/events", {"slug": sl, "limit": 100}, cache=True):
            m = (e.get("markets") or [{}])[0]
            try:
                op = [float(x) for x in json.loads(m.get("outcomePrices") or "[]")]
                oc = json.loads(m.get("outcomes") or "[]")
            except Exception:
                continue
            res = oc[int(np.argmax(op))] if op and max(op) > 0.99 else None
            intl[int(e["slug"].rsplit("-", 1)[1])] = {"pi_result": res, "pi_volume": float(m.get("volumeNum") or m.get("volume") or 0)}
    # Polymarket US
    us = {}
    sl_all = [f"{uslug}-{x:%Y-%m-%d-%H%M}z" for x in df.window_start]
    for i in range(0, len(sl_all), 100):
        d = http.get_json(f"{PMUS}/v1/markets", {"slug": sl_all[i:i + 100], "limit": 100}, cache=True)
        for m in d.get("markets", []):
            a = m.get("assetPriceTerms") or {}
            us[m["slug"]] = {"pu_open": float(a["priceToBeat"]["value"]) if a.get("priceToBeat") else None,
                             "pu_close": float(a["settlementPrice"]["value"]) if a.get("settlementPrice") else None,
                             "pu_status": m.get("status")}
    df["pi_result"] = [intl.get(t, {}).get("pi_result") for t in starts]
    df["pi_volume"] = [intl.get(t, {}).get("pi_volume") for t in starts]
    for c in ("pu_open", "pu_close", "pu_status"):
        df[c] = [us.get(s, {}).get(c) for s in sl_all]
    df["k_up"] = df.k_result.map({"yes": True, "no": False})
    df["pi_up"] = df.pi_result.map({"Up": True, "Down": False})
    df["pu_up"] = np.where(df.pu_open.notna() & df.pu_close.notna(), df.pu_close >= df.pu_open, None)
    df["move"] = df.k_close - df.k_open
    df.to_parquet(OUT / f"basis_{asset}.parquet", index=False)
    return df


def summarize(df, asset):
    print(f"== {asset}: {len(df)} Kalshi windows {df.window_start.min()} .. {df.window_start.max()}")
    a = df.dropna(subset=["k_up", "pi_up"])
    dis = a[a.k_up != a.pi_up]
    print(f" Kalshi vs Polymarket-intl (Chainlink TWAP): n={len(a)} disagree={len(dis)} ({len(dis)/max(len(a),1):.2%})")
    if len(dis):
        print("  |move| on disagreement windows (USD, Kalshi close-open):", dis.move.abs().describe()[["mean", "50%", "max"]].round(2).to_dict())
        print("  share of ALL windows with |move| < max disagreement move:", round((a.move.abs() <= dis.move.abs().max()).mean(), 4))
    b = df.dropna(subset=["pu_open", "pu_close", "k_open", "k_close"])
    if len(b):
        eo = (b.pu_open - b.k_open).abs(); ec = (b.pu_close - b.k_close).abs()
        print(f" Kalshi vs Polymarket-US (both CF RTI): n={len(b)} open-price exact match={(eo < 0.005).mean():.2%} close exact={(ec < 0.005).mean():.2%}"
              f" max|diff| open={eo.max():.2f} close={ec.max():.2f}; outcome disagree={(b.pu_up.astype(bool) != b.k_up.astype(bool)).sum()}")
    else:
        print(" no PM-US overlap")


if __name__ == "__main__":
    import json
    ap = argparse.ArgumentParser(); ap.add_argument("--days", type=float, default=14); a = ap.parse_args()
    for asset in ASSETS:
        summarize(run(asset, a.days), asset)
