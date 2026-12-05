"""High-frequency live collector for the 15-minute crypto Up/Down pair (Kalshi KX*15M vs Polymarket US),
the only pair class verified *identical* (basis.py) and the one where historical top-of-book shows gaps.

Every --tick seconds: Kalshi books (1 batch call) -> 4 PM-US books -> Kalshi books again.
A gap counts as 'confirmed' only if net > 0 using BOTH Kalshi reads (bracketing the PM read).
Depth-walk sizes/profits for 3 PM-US fee regimes. Output: data/raw/03_cross_platform/fast15/fast15_<ts>.parquet
Usage: python fast15.py --hours 3 --tick 10
"""
from __future__ import annotations
import argparse, time
from datetime import datetime, timezone
import pandas as pd
from xplib import *

http.HOST_RATES["gateway.polymarket.us"] = 8.0
OUT = RAW / "fast15"; OUT.mkdir(exist_ok=True)
ASSETS = {"btc": ("KXBTC15M", "cpc-btc-updown-15m"), "eth": ("KXETH15M", "cpceth-eth-updown-15m"),
          "sol": ("KXSOL15M", "cpcsol-sol-updown-15m"), "xrp": ("KXXRP15M", "cpcxrp-xrp-updown-15m")}
REG = {"pm_app_tier1": PMUS_THETA["app_tier1"], "pm_api_promo": PMUS_THETA["api_promo"], "pm_api_list": PMUS_THETA["api_list"]}


def current_pairs():
    out = []
    for a, (ser, pref) in ASSETS.items():
        for k in kalshi_open_markets(ser):
            ws = datetime.fromisoformat(k["open_time"].replace("Z", "+00:00"))
            we = datetime.fromisoformat(k["close_time"].replace("Z", "+00:00"))
            if (we - ws).total_seconds() == 900:
                out.append({"asset": a, "k": k["ticker"], "pm": f"{pref}-{ws:%Y-%m-%d-%H%M}z", "ws": ws.timestamp(), "we": we.timestamp()})
    return out


def evalrow(p, kob, kob2, pmb, ts):
    kyb, kya = kalshi_levels(kob); kyb2, kya2 = kalshi_levels(kob2)
    kna = [(round(1 - x, 6), q) for x, q in kyb]; kna2 = [(round(1 - x, 6), q) for x, q in kyb2]
    plb, pla = pmus_levels(pmb); psa = [(round(1 - x, 6), q) for x, q in plb]
    rows = []
    for d, ka, ka2, pa in (("K_YES+PM_NO", kya, kya2, psa), ("K_NO+PM_YES", kna, kna2, pla)):
        r = {"ts": ts, "asset": p["asset"], "k": p["k"], "pm": p["pm"], "direction": d,
             "secs_into_window": round(ts - p["ws"], 1), "secs_to_close": round(p["we"] - ts, 1),
             "k_ask": ka[0][0] if ka else None, "k_ask_qty": ka[0][1] if ka else None,
             "k_ask2": ka2[0][0] if ka2 else None, "pm_ask": pa[0][0] if pa else None, "pm_ask_qty": pa[0][1] if pa else None}
        r["gross"] = round(1 - r["k_ask"] - r["pm_ask"], 6) if ka and pa else None
        for rn, th in REG.items():
            fk = lambda x, c: kalshi_taker_fee(x, c); fp = lambda x, c, th=th: pmus_taker_fee(x, c, th)
            w1 = walk_arb(ka, pa, fk, fp); w2 = walk_arb(ka2, pa, fk, fp)
            r[f"nettop_{rn}"] = w1["top_net"]; r[f"nettop2_{rn}"] = w2["top_net"]
            # conservative: size & $ = min over the two Kalshi reads
            r[f"contracts_{rn}"] = min(w1["contracts"], w2["contracts"])
            r[f"netusd_{rn}"] = min(w1["net"], w2["net"]); r[f"cost_{rn}"] = w1["cost"]
        rows.append(r)
    return rows


def main():
    """PM-US REST books are CDN-cached for up to 30 s (Cache-Control max-age=30; transactTime = generation
    time). We poll each PM book every --tick s; when a NEW snapshot appears that is <= --fresh s old we
    immediately read the Kalshi book twice (K1, PM-fresh, K2 ordering is impossible, so: PM fresh -> K1 -> K2)
    and evaluate. Stale snapshots are recorded with fresh=False for comparison."""
    ap = argparse.ArgumentParser(); ap.add_argument("--hours", type=float, default=3)
    ap.add_argument("--tick", type=float, default=1.5); ap.add_argument("--fresh", type=float, default=2.0)
    a = ap.parse_args()
    t_end = time.time() + a.hours * 3600
    pairs, refresh_at, buf, last_flush, seen = [], 0, [], time.time(), {}
    while time.time() < t_end:
        t0 = time.time()
        try:
            if t0 >= refresh_at or not pairs:
                pairs = [p for p in current_pairs() if p["we"] - t0 > 20]
                refresh_at = min([p["we"] for p in pairs], default=t0 + 60) + 5
            for p in [p for p in pairs if p["we"] - time.time() > 10 and time.time() >= p["ws"] - 60]:
                b = pmus_book(p["pm"])
                bt = pmus_book_ts(b) if b else None
                if not bt or seen.get(p["pm"]) == bt:
                    continue
                seen[p["pm"]] = bt
                now = time.time(); age = now - bt
                fresh = age <= a.fresh
                if not fresh and int(bt) % 4:      # keep a 1-in-4 sample of stale snapshots for comparison
                    continue
                k1 = kalshi_orderbooks([p["k"]]); t1 = time.time()
                k2 = kalshi_orderbooks([p["k"]])
                if p["k"] in k1 and p["k"] in k2:
                    rr = evalrow(p, k1[p["k"]], k2[p["k"]], b, t1)
                    for r in rr:
                        r.update(pm_book_ts=bt, pm_age_at_k1=round(t1 - bt, 2), fresh=fresh)
                    buf += rr
        except Exception as e:
            print("err", str(e)[:200], flush=True)
        if time.time() - last_flush > 300 and buf:
            stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
            df = pd.DataFrame(buf); df.to_parquet(OUT / f"fast15_{stamp}.parquet", index=False)
            f = df[df.fresh]
            print(stamp, "rows", len(df), "fresh", len(f), "fresh confirmed_promo>0",
                  int(((f.nettop_pm_api_promo > 0) & (f.nettop2_pm_api_promo > 0)).sum()), flush=True)
            buf, last_flush = [], time.time()
        time.sleep(max(0, a.tick - (time.time() - t0)))
    if buf:
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        pd.DataFrame(buf).to_parquet(OUT / f"fast15_{stamp}.parquet", index=False)


if __name__ == "__main__":
    main()
