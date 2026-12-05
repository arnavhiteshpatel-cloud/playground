"""Audit B: favourite-side ask depth in 15-min crypto books when the favourite's mid is in (0.95,0.98].
Uses Team 02's 2026-12-05 samples (read-only) + audit poll (a07). Mirror-symmetric: when YES is the favourite we
read YES asks (from NO bids); when NO is the favourite we read NO asks (from YES bids)."""
import json
from pathlib import Path
import pandas as pd, numpy as np
ROOT = Path(__file__).resolve().parents[2]
rr = []
def add(series, tk, yb, nb, src):
    if not yb or not nb: return
    bb = max(p for p, _ in yb); nbb = max(p for p, _ in nb); ymid = (bb + 1 - nbb) / 2
    for fav, mid, book in (("YES", ymid, nb), ("NO", 1 - ymid, yb)):
        if not (0.95 < mid <= 0.98): continue
        asks = sorted((round(1 - p, 4), q) for p, q in book); ba = asks[0][0]
        rr.append(dict(src=src, series=series, tk=tk, fav=fav, mid=mid, best_ask=ba,
                       at_touch=sum(q for p, q in asks if p == ba),
                       touch_p02=sum(q for p, q in asks if p <= ba + 0.002 + 1e-9),
                       le_098=sum(q for p, q in asks if p <= 0.98 + 1e-9)))
for l in open(ROOT / "data/raw/02_kalshi_crypto/orderbooks/2026-12-05.jsonl"):
    r = json.loads(l)
    if r["series"].endswith("15M"): add(r["series"], r["ticker"], r["yes_bids"], r["no_bids"], "team02(top25 levels)")
f = ROOT / "data/raw/audit_B_tail_rules/crypto_books.jsonl"
if f.exists():
    for l in open(f):
        r = json.loads(l)
        add(r["series"], r["ticker"], [(float(p), float(q)) for p, q in (r["yes"] or [])],
            [(float(p), float(q)) for p, q in (r["no"] or [])], "audit")
d = pd.DataFrame(rr)
pd.set_option("display.width", 200)
print("snapshots in zone:", len(d), " distinct markets:", d.tk.nunique())
print(d.groupby("series").agg(n=("tk", "size"), markets=("tk", "nunique"), touch_med=("at_touch", "median"),
                              touch_p25=("at_touch", lambda x: x.quantile(.25)), within02c_med=("touch_p02", "median"),
                              le098_med=("le_098", "median")).round(0).to_string())
