"""Audit B capacity.  (a) RT: fresh snapshot of every open KXRT order book (pm.kalshi, shared rate limit) +
series fee check; depth on the near-certain side between its best ask and 0.97/0.99, by hours-to-close.
(b) RT historical proxy: hourly traded volume of the qualifying strikes in the 6h before the 24h decision.
(c) Crypto: Team 02's live order-book samples (2026-12-05) -> YES ask depth when YES mid in (0.95,0.98].
Usage: python a06_capacity.py [--no-snapshot]"""
import sys, json
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import numpy as np, pandas as pd
import pm.kalshi as k

OUT = ROOT / "data/raw/audit_B_tail_rules"; (OUT / "rt_books").mkdir(parents=True, exist_ok=True)
pd.set_option("display.width", 220)


def book_side_asks(ob):
    o = ob.get("orderbook_fp") or ob.get("orderbook") or {}
    yb = [(float(p), float(q)) for p, q in (o.get("yes_dollars") or [])]
    nb = [(float(p), float(q)) for p, q in (o.get("no_dollars") or [])]
    return {"YES": sorted((round(1 - p, 4), q) for p, q in nb), "NO": sorted((round(1 - p, 4), q) for p, q in yb)}


if __name__ == "__main__":
    if "--no-snapshot" not in sys.argv:
        si = k.series_info("KXRT"); s = si.get("series", si)
        print("KXRT series fee_type:", s.get("fee_type"), "fee_multiplier:", s.get("fee_multiplier"))
        now = pd.Timestamp.now(tz="UTC"); rows = []
        for m in k.markets(series_ticker="KXRT", status="open"):
            ob = k.orderbook(m["ticker"])
            (OUT / "rt_books" / f"{m['ticker']}_{now:%Y%m%dT%H%M}.json").write_text(json.dumps(ob))
            for side, asks in book_side_asks(ob).items():
                best = asks[0][0] if asks else np.nan
                rows.append(dict(ticker=m["ticker"], event=m["event_ticker"], close=m["close_time"], side=side,
                                 best_ask=best, n_best=sum(q for p, q in asks if p == best),
                                 d_le97=sum(q for p, q in asks if p <= 0.97), d_le99=sum(q for p, q in asks if p <= 0.99),
                                 d_best_1c=sum(q for p, q in asks if p <= best + 0.01 + 1e-9)))
        d = pd.DataFrame(rows); d["h_to_close"] = (pd.to_datetime(d.close, utc=True) - now).dt.total_seconds() / 3600
        d.to_parquet(OUT / f"rt_depth_audit_{now:%Y%m%dT%H%M}.parquet")
        q = d[(d.best_ask >= 0.85) & (d.best_ask <= 0.97)]
        print("\nRT qualifying sides now (best ask in [0.85,0.97]) by event:")
        print(q.groupby("event").agg(h=("h_to_close", "min"), strikes=("ticker", "size"), at_best=("n_best", "sum"),
                                     best_plus_1c=("d_best_1c", "sum"), le97=("d_le97", "sum")).round(0).sort_values("h").to_string())
        print("\nnear-certain sides with NO ask at all (best ask missing) -- strikes where takers cannot buy the sure side:")
        nc = d.groupby("ticker").apply(lambda g: g.best_ask.isna().any()).sum(); print(nc, "of", d.ticker.nunique(), "strikes")
        print(q[q.event == q.sort_values("h_to_close").event.iloc[0]].to_string() if len(q) else "")

    print("\n(b) RT historical volume proxy for the 24h rule's trades (contracts traded in the strike, all prices):")
    t = pd.read_parquet(OUT / "rt_trades_H24_close.parquet")
    C = pd.read_parquet(OUT / "rt_ohlc_hourly.parquet")
    def vol_win(r, a, b):
        x = C[(C.ticker == r.ticker) & (C.end_ts > r.dec + a * 3600) & (C.end_ts <= r.dec + b * 3600)]
        return x.vol.sum()
    t["v_pre6"] = [vol_win(r, -6, 0) for r in t.itertuples()]
    t["v_post6"] = [vol_win(r, 0, 6) for r in t.itertuples()]
    print(t[["v_pre6", "v_post6"]].describe(percentiles=[.1, .25, .5, .75, .9]).round(0).to_string())
    per_event = t.groupby("film")[["v_pre6", "v_post6"]].sum()
    print("per film (sum over qualifying strikes):\n", per_event.describe(percentiles=[.25, .5, .75]).round(0).to_string())
    t[["ticker", "film", "v_pre6", "v_post6"]].to_parquet(OUT / "rt_trades_volume.parquet")

    print("\n(c) crypto: Team 02 order-book samples, YES mid in (0.95,0.98]")
    rec = [json.loads(l) for l in open(ROOT / "data/raw/02_kalshi_crypto/orderbooks/2026-12-05.jsonl")]
    rr = []
    for r in rec:
        if "best_ask" not in r: continue
        mid = (r["best_bid"] + r["best_ask"]) / 2
        asks = sorted((round(1 - p, 4), q) for p, q in r["no_bids"])
        rr.append(dict(series=r["series"], mid=mid, best_ask=r["best_ask"], ask_sz=r["ask_sz"],
                       le98=sum(q for p, q in asks if p <= 0.98), le99=sum(q for p, q in asks if p <= 0.99),
                       secs_left=pd.Timestamp(r["close_time"]).timestamp() - r["ts"]))
    rr = pd.DataFrame(rr); z = rr[(rr.mid > 0.95) & (rr.mid <= 0.98)]
    print(f"samples total {len(rr)}, qualifying {len(z)}")
    print(z.groupby("series")[["ask_sz", "le98", "le99"]].median().round(0).to_string())
    print(z.groupby("series").size().to_string())
