"""Snapshot collector: repeatedly samples executable order books on BOTH venues for every matched pair.

Usage: python collector.py --hours 4 --sweep-min 5 [--hot-sec 15]
 - Every sweep: refresh pairs (crypto every sweep, everything every 30 min), fetch Kalshi books
   (batch /markets/orderbooks, 100 tickers/call) and Polymarket-US books (/v1/markets/{slug}/book),
   compute executable cross-venue box cost for both directions, write
   data/raw/03_cross_platform/snapshots/sweep_<ts>.parquet  (one row per pair x direction)
   data/raw/03_cross_platform/books/books_<ts>.jsonl.gz      (raw books, evidence)
 - Between sweeps: "hot" pairs (net edge > 0 under ANY fee regime) are re-polled every --hot-sec
   seconds to measure how long the gap survives -> snapshots/hot_<ts>.parquet
"""
from __future__ import annotations
import argparse, gzip, json, time, traceback
from datetime import datetime, timezone
import pandas as pd
from xplib import *
import matcher

http.HOST_RATES["gateway.polymarket.us"] = 8.0   # documented limit 25 req/s/IP

SNAP = RAW / "snapshots"; SNAP.mkdir(parents=True, exist_ok=True)
BOOKS = RAW / "books"; BOOKS.mkdir(parents=True, exist_ok=True)
REGIMES = {"pm_app_tier1": PMUS_THETA["app_tier1"], "pm_api_promo": PMUS_THETA["api_promo"],
           "pm_api_list": PMUS_THETA["api_list"]}


def evaluate(pair, kob, pmb, ts):
    kyb, kya = kalshi_levels(kob)                       # K yes bids / yes asks
    kna = [(round(1 - p, 6), qq) for p, qq in kyb]      # K NO asks = 1 - yes bids
    plb, pla = pmus_levels(pmb)                         # PM long bids / long asks
    psa = [(round(1 - p, 6), qq) for p, qq in plb]      # PM short asks
    o = pair["pm_long_is_k_yes"]
    dirs = {"K_YES+PM_" + ("SHORT" if o else "LONG"): (kya, psa if o else pla),
            "K_NO+PM_" + ("LONG" if o else "SHORT"): (kna, pla if o else psa)}
    rows = []
    close = pair["kalshi_close_time"]
    hrs = (datetime.fromisoformat(close.replace("Z", "+00:00")).timestamp() - ts) / 3600
    for dname, (ka, pa) in dirs.items():
        r = {"ts": ts, "pair_id": pair["pair_id"], "category": pair["category"],
             "kalshi_ticker": pair["kalshi_ticker"], "pmus_slug": pair["pmus_slug"], "direction": dname,
             "hours_to_close": round(hrs, 3), "equivalence": pair["equivalence"],
             "k_ask": ka[0][0] if ka else None, "k_ask_qty": ka[0][1] if ka else None,
             "pm_ask": pa[0][0] if pa else None, "pm_ask_qty": pa[0][1] if pa else None,
             "k_levels": len(ka), "pm_levels": len(pa)}
        r["gross_top"] = round(1 - r["k_ask"] - r["pm_ask"], 6) if ka and pa else None
        for rn, th in REGIMES.items():
            w = walk_arb(ka, pa, lambda p, c: kalshi_taker_fee(p, c), lambda p, c, th=th: pmus_taker_fee(p, c, th))
            r[f"net_top_{rn}"] = w["top_net"]
            r[f"contracts_{rn}"] = w["contracts"]; r[f"cost_{rn}"] = w["cost"]
            r[f"fees_{rn}"] = w["fees"]; r[f"netusd_{rn}"] = w["net"]
        rows.append(r)
    return rows


def fetch_all(pairs, chunk=12, confirm=False):
    """Fetch books in small chunks so the Kalshi and PM-US reads of a pair are close in time
    (Kalshi batch call, then the chunk's PM books). confirm=True re-reads Kalshi after PM
    (K -> PM -> K) so a gap can be required to exist on both Kalshi reads."""
    by_slug = {}
    for p in pairs:
        by_slug.setdefault(p["pmus_slug"], []).append(p["kalshi_ticker"])
    slugs = list(by_slug)
    kobs, kobs2, pmb, kts, pts = {}, {}, {}, {}, {}
    for i in range(0, len(slugs), chunk):
        cs = slugs[i:i + chunk]
        kt = sorted({t for s in cs for t in by_slug[s]})
        t = time.time()
        for k, v in kalshi_orderbooks(kt).items():
            kobs[k] = v; kts[k] = t
        for s in cs:
            b = pmus_book(s)
            if b is not None:
                pmb[s] = b; pts[s] = time.time()
        if confirm:
            kobs2.update(kalshi_orderbooks(kt))
    return kobs, pmb, kts, pts, kobs2


def sweep(pairs, tag):
    ts = time.time()
    confirm = tag == "hot"
    kobs, pmb, kts, pts, kobs2 = fetch_all(pairs, chunk=12 if not confirm else 4, confirm=confirm)
    rows = []
    for p in pairs:
        k, s = p["kalshi_ticker"], p["pmus_slug"]
        if k in kobs and s in pmb:
            rr = evaluate(p, kobs[k], pmb[s], kts[k])
            if confirm and k in kobs2:
                rr2 = evaluate(p, kobs2[k], pmb[s], kts[k])
                for a, b in zip(rr, rr2):
                    for c in [c for c in a if c.startswith("netusd_") or c == "gross_top"]:
                        a[c + "_k2"] = b[c]
            for r in rr:
                r["k_ts"] = kts[k]; r["pm_ts"] = pts[s]; r["skew_s"] = round(pts[s] - kts[k], 2)
                # PM-US REST books are Cloudflare-cached (max-age=30): true book time = transactTime
                r["pm_book_ts"] = pmus_book_ts(pmb[s])
                r["pm_age_s"] = round(kts[k] - r["pm_book_ts"], 2) if r["pm_book_ts"] else None
                r["pm_game_start"] = p.get("pm_game_start")
            rows += rr
    stamp = datetime.fromtimestamp(ts, timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    df = pd.DataFrame(rows)
    if len(df):
        df["sweep_secs"] = round(time.time() - ts, 1)
        df.to_parquet(SNAP / f"{tag}_{stamp}.parquet", index=False)
    if tag == "sweep":
        with gzip.open(BOOKS / f"books_{stamp}.jsonl.gz", "wt") as f:
            for k, v in kobs.items(): f.write(json.dumps({"venue": "kalshi", "id": k, "ts": kts[k], "book": v}) + "\n")
            for k, v in pmb.items(): f.write(json.dumps({"venue": "pmus", "id": k, "ts": pts[k], "book": v}) + "\n")
    return df


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--hours", type=float, default=4)
    ap.add_argument("--sweep-min", type=float, default=5)
    ap.add_argument("--hot-sec", type=float, default=15)
    a = ap.parse_args()
    t_end = time.time() + a.hours * 3600
    pairs_all, last_full = [], 0
    pairdir = RAW / "pairs"; pairdir.mkdir(exist_ok=True)
    while time.time() < t_end:
        t0 = time.time()
        try:
            if time.time() - last_full > 1800:
                pairs_all, *_ = matcher.build_pairs()
                last_full = time.time()
            else:
                cp, *_ = matcher.build_pairs(include=("crypto",))
                pairs_all = [p for p in pairs_all if not p["category"].startswith("crypto")] + cp
            stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
            (pairdir / f"pairs_{stamp}.json").write_text(json.dumps(pairs_all))
            # drop pairs already closed
            now = time.time()
            live = [p for p in pairs_all if datetime.fromisoformat(p["kalshi_close_time"].replace("Z", "+00:00")).timestamp() > now + 30]
            df = sweep(live, "sweep")
            regs = [c for c in df.columns if c.startswith("netusd_")] if len(df) else []
            hot_ids = set(df.loc[(df[regs] > 0).any(axis=1), "pair_id"]) if regs else set()
            print(f"{datetime.now(timezone.utc):%H:%M:%S} sweep pairs={len(live)} rows={len(df)} "
                  f"took={time.time()-t0:.0f}s hot={len(hot_ids)} gross>0={int((df['gross_top']>0).sum()) if len(df) else 0}", flush=True)
            hot = [p for p in live if p["pair_id"] in hot_ids][:40]
            while hot and time.time() - t0 < a.sweep_min * 60 - a.hot_sec:
                time.sleep(a.hot_sec)
                hdf = sweep(hot, "hot")
                if len(hdf):
                    still = set(hdf.loc[(hdf[regs] > 0).any(axis=1), "pair_id"])
                    hot = [p for p in hot if p["pair_id"] in still]
        except Exception:
            traceback.print_exc()
        rem = a.sweep_min * 60 - (time.time() - t0)
        if rem > 0:
            time.sleep(rem)


if __name__ == "__main__":
    main()
