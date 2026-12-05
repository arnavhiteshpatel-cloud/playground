"""Part A: logically linked series on the same underlying & expiry (range ladder R vs 'above X' ladder D),
from the live top-of-book snapshots (a04). For an above-strike X whose value splits the range brackets
cleanly (each bracket entirely above or entirely below X):
  (1) bid_D(X) - sum_{brackets above X} ask_i - fees  > 0  -> buy YES brackets above, buy NO D(X)  (payoff 1)
  (2) sum_{brackets above X} bid_i - ask_D(X) - fees > 0  -> buy YES D(X), buy NO brackets above   (payoff k)
Pairs: KXBTC/KXBTCD, KXETH/KXETHD, KXINX/KXINXU, KXNASDAQ100/KXNASDAQ100U (same event suffix).
Output: research/05_econ_structural/out/live_cross_series.csv
"""
import sys, glob
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import numpy as np, pandas as pd

RAW = ROOT / "data/raw/05_econ_structural/live"
OUTD = ROOT / "research/05_econ_structural/out"
fee = lambda p: np.ceil(np.round(0.07 * p * (1 - p) * 1e4, 6)) / 1e4
PAIRS = [("KXBTC", "KXBTCD"), ("KXETH", "KXETHD"), ("KXINX", "KXINXU"), ("KXNASDAQ100", "KXNASDAQ100U")]
rows = []
for f in sorted(glob.glob(str(RAW / "tob_*.parquet"))):
    d = pd.read_parquet(f); rnd = int(Path(f).stem.split("_")[1])
    d = d[d.status == "active"].copy()
    d["bid"] = d.bid.fillna(0).clip(lower=0); d["ask"] = d.ask.where((d.ask > 0) & (d.ask < 1), 1.0)
    d["suffix"] = d.event.str.split("-", n=1).str[1]
    for rs, ds in PAIRS:
        R = d[d.series == rs]; D = d[d.series == ds]
        for suf in set(R.suffix) & set(D.suffix):
            r = R[R.suffix == suf].copy(); dd = D[D.suffix == suf]
            lo = np.where(r.strike_type.str.startswith("less"), -np.inf, r.floor.fillna(-np.inf))
            hi = np.where(r.strike_type.str.startswith("greater"), np.inf, r.cap.fillna(np.inf))
            hi = np.where(r.strike_type.str.startswith("less"), r.cap.fillna(r.floor), hi)
            lo = np.where(r.strike_type.str.startswith("greater"), r.floor, lo)
            for x in dd[dd.strike_type.fillna("").str.startswith("greater")].itertuples():
                above = lo >= x.floor - 1e-6; below = hi <= x.floor + 0.011
                if not (above | below).all() or above.sum() == 0: continue
                ra = r[above]
                e1 = x.bid - ra.ask.sum() - fee(ra.ask.values).sum() - fee(x.bid) if (ra.ask < 1).all() and x.bid > 0 else -9
                e2 = ra.bid.sum() - x.ask - fee(ra.bid.values).sum() - fee(x.ask) if x.ask < 1 else -9
                rows.append({"round": rnd, "pair": rs, "suffix": suf, "X": x.floor, "k_above": int(above.sum()),
                             "d_bid": x.bid, "d_ask": x.ask, "sum_ask_above": ra.ask.sum(), "sum_bid_above": ra.bid.sum(),
                             "edge_sell_D": e1, "edge_buy_D": e2,
                             "size1": min([x.bid_sz] + list(ra.ask_sz)), "size2": min([x.ask_sz] + list(ra.bid_sz))})
C = pd.DataFrame(rows); C.to_csv(OUTD / "live_cross_series.csv", index=False)
if len(C):
    print("comparisons", len(C), "pairs", C.groupby("pair").size().to_dict())
    print("frac edge_sell_D>0", (C.edge_sell_D > 0).mean(), "frac edge_buy_D>0", (C.edge_buy_D > 0).mean())
    C["gross"] = np.maximum(C.d_bid - C.sum_ask_above, C.sum_bid_above - C.d_ask)
    print("best gross (pre-fee) edge per comparison, quantiles:")
    print(C.groupby("pair").gross.describe(percentiles=[.5, .9, .99]))
    pos = C[(C.edge_sell_D > 0) | (C.edge_buy_D > 0)]
    print(pos.sort_values("edge_sell_D", ascending=False).head(20).to_string())
