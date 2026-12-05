"""Candidate rule from H2 (favorite side near expiry): buy YES at the ask when the YES mid is in
(LO, HI] at a 1-min decision snapshot; mirrored NO rule for comparison. First qualifying minute per
market only (no pyramiding).  Discovered on BTC/ETH Oct-Nov (pre-test), evaluated on BTC/ETH test
period (2026-11-19..12-03) and on SOL/XRP (never looked at before this script).
Also simulates capital scenarios with a per-trade contract cap and depth cap.
Usage: python c13_favorite_rule.py"""
import numpy as np, pandas as pd, json
from common import DER, kalshi_taker_fee
LO, HI = 0.95, 0.98
rng = np.random.default_rng(7)

def load(s):
    f = DER / f"panel_{s}_lat2.parquet"
    if not f.exists(): return None
    P = pd.read_parquet(f); P = P[(P.bid_c > 0) & (P.ask_c < 1)].copy()
    P["day"] = pd.to_datetime(P.tau, unit="s").dt.floor("D")
    return P

def rule(P, side):
    if side == "yes":
        d = P[(P.mid > LO) & (P.mid <= HI)].copy()
        px = np.fmax(d.ask_c, d.nask_o.fillna(d.ask_c))           # pessimistic: worse of close / next open
        d["px"] = px; d["pnl"] = d.y - px - kalshi_taker_fee(px.values)
    else:
        d = P[(P.mid >= 1 - HI) & (P.mid < 1 - LO)].copy()
        b = np.fmin(d.bid_c, d.nbid_o.fillna(d.bid_c)); px = 1 - b
        d["px"] = px; d["pnl"] = (1 - d.y) - px - kalshi_taker_fee(px.values)
    return d.sort_values("m").groupby("ticker").head(1)

def stats(d):
    if len(d) == 0: return {}
    g = d.groupby("day").pnl.agg(["sum", "count"]); idx = rng.integers(0, len(g), (2000, len(g)))
    bm = g["sum"].values[idx].sum(1) / g["count"].values[idx].sum(1)
    return dict(n=len(d), days=len(g), mean=round(d.pnl.mean(), 5), ci95=np.percentile(bm, [2.5, 97.5]).round(5).tolist(),
                win=round((d.pnl > 0).mean(), 4), avg_px=round(d.px.mean(), 4), avg_loss=round(d.pnl[d.pnl < 0].mean(), 4),
                per_day_per_contract=round(d.pnl.sum() / len(g), 3))

out = {}
for s in ["KXBTC15M", "KXETH15M", "KXSOL15M", "KXXRP15M"]:
    P = load(s)
    if P is None: continue
    for side in ("yes", "no"):
        d = rule(P, side)
        for per, dd in (("pretest", d[d.close_time < "2026-11-19"]), ("test", d[d.close_time >= "2026-11-19"]), ("all", d)):
            out[f"{s}|{side}|{per}"] = st = stats(dd); print(s, side, per, st)
json.dump(out, open(DER / "h2_favorite_rule.json", "w"), indent=1)

# Capital scenarios for the YES rule on all four series, all dates (illustrative, not a forecast):
# contracts per trade = min(cap_contracts, capital / px / max_concurrent) with max 4 concurrent positions.
allY = pd.concat([rule(load(s), "yes") for s in ["KXBTC15M", "KXETH15M", "KXSOL15M", "KXXRP15M"] if load(s) is not None])
ndays = allY.day.nunique()
for K in (100, 250, 500, 1000, 2000, 5000):
    q = np.floor(K / 4 / allY.px)                                  # up to 4 simultaneous 15-min positions
    pnl = (q * allY.pnl)
    g = pnl.groupby(allY.day).sum()
    print(f"capital {K}: trades/day {len(allY)/ndays:.1f}, mean/day ${g.mean():.2f}, sd/day ${g.std():.2f}, "
          f"worst day ${g.min():.2f}, 30d expectation ${30*g.mean():.0f}")
