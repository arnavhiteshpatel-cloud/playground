"""Part A live analysis: structural violations in repeated top-of-book snapshots + depth for flagged
events (full order books walked level by level, taker fees per leg, direct-member rounding).
Reads data/raw/05_econ_structural/live/tob_*.parquet and books_*.json (written by a04).
Writes research/05_econ_structural/out/live_violations.csv and live_depth.csv
"""
import sys, json, glob
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import numpy as np, pandas as pd

RAW = ROOT / "data/raw/05_econ_structural/live"
OUTD = ROOT / "research/05_econ_structural/out"; OUTD.mkdir(exist_ok=True)
fee = lambda p: np.ceil(np.round(0.07 * p * (1 - p) * 1e4, 6)) / 1e4  # per contract, direct member
ser = pd.DataFrame(json.load(open(ROOT / "data/raw/05_econ_structural/series_snapshot_20261205.json")))
MULT = dict(zip(ser.ticker, ser.fee_multiplier.astype(float)))

rows = []
files = sorted(glob.glob(str(RAW / "tob_*.parquet")))
for f in files:
    d = pd.read_parquet(f); rnd = int(Path(f).stem.split("_")[1])
    d = d[d.status == "active"]
    d["bid"] = d.bid.fillna(0).clip(lower=0); d["ask"] = d.ask.where((d.ask > 0) & (d.ask < 1), 1.0)
    for e, g in d.groupby("event"):
        if len(g) < 2: continue
        crt = g.crt.iloc[0]; m = MULT.get(g.series.iloc[0], 1.0)
        base = {"round": rnd, "event": e, "series": g.series.iloc[0], "crt": crt, "n": len(g)}
        if crt == "MECNET":
            fy = m * fee(g.ask.values); fn = m * fee(g.bid.values)
            yes_net = 1 - (g.ask.values + fy).sum() if (g.ask < 1).all() else -9
            legs = g.bid.values - fn
            no_net = np.maximum(legs, 0).sum() - 1
            sz_yes = g.ask_sz.min() if (g.ask < 1).all() else 0
            sz_no = g.bid_sz[legs > 0].min() if (legs > 0).any() else 0
            rows.append({**base, "check": "all_yes", "gross": 1 - g.ask.sum(), "net": yes_net, "size": sz_yes,
                         "tails": g.strike_type.str.startswith("less").any() and g.strike_type.str.startswith("greater").any(),
                         "min_leg_px": g.ask.min(), "sum_vol24": g.vol24.sum()})
            rows.append({**base, "check": "all_no", "gross": g.bid.sum() - 1, "net": no_net, "size": sz_no,
                         "tails": None, "min_leg_px": g.bid.max(), "sum_vol24": g.vol24.sum()})
        elif crt == "DIRECNET":
            for fam in ("greater", "less"):
                h = g[g.strike_type.fillna("").str.startswith(fam) & g.floor.notna()].sort_values("floor", ascending=(fam == "greater"))
                if len(h) < 2: continue
                best = (-9, None)
                for j in range(1, len(h)):
                    lo = h.iloc[:j]; hi = h.iloc[j]
                    i = lo.ask.idxmin(); a = lo.ask.loc[i]
                    if a >= 1 or hi.bid <= 0: continue
                    net = hi.bid - a - m * fee(a) - m * fee(hi.bid)
                    if net > best[0]: best = (net, (h.loc[i, "ticker"], hi.ticker, a, hi.bid, min(h.loc[i, "ask_sz"], hi.bid_sz)))
                if best[1]:
                    rows.append({**base, "check": f"ladder_{fam}", "gross": best[1][3] - best[1][2], "net": best[0],
                                 "size": best[1][4], "tails": None, "min_leg_px": best[1][2], "sum_vol24": h.vol24.sum()})
V = pd.DataFrame(rows)
V.to_csv(OUTD / "live_violations.csv", index=False)
if len(V):
    print("rounds", V["round"].nunique(), "event-checks", len(V))
    s = V.assign(pos_gross=V.gross > 0, pos_net=V.net > 0).groupby("check").agg(
        n=("net", "size"), events=("event", "nunique"), frac_gross_pos=("pos_gross", "mean"),
        frac_net_pos=("pos_net", "mean"))
    print(s)
    P = V[V.net > 0].copy(); P["usd"] = P.net * P["size"].fillna(0)
    print(P.sort_values("usd", ascending=False).head(30).to_string())


# -------- depth for flagged events: walk full books ----------
def levels(ob, side):
    """YES-ask levels from NO bids (price 1-p) or NO-ask levels from YES bids. Returns [(price, qty)] best first."""
    o = ob.get("orderbook_fp", {})
    if side == "yes_ask":
        return sorted([(round(1 - float(p), 4), float(q)) for p, q in o.get("no_dollars", []) or []])
    return sorted([(round(1 - float(p), 4), float(q)) for p, q in o.get("yes_dollars", []) or []])  # no_ask


def walk(leg_levels, payoff, mult=1.0, maxq=1e6):
    """Buy 1 unit of every leg repeatedly while marginal basket cost+fees < payoff. Returns (qty, profit)."""
    ptr = [0] * len(leg_levels); rem = [lv[0][1] if lv else 0 for lv in leg_levels]
    q, prof = 0.0, 0.0
    if any(not lv for lv in leg_levels): return 0, 0
    while q < maxq:
        px = [leg_levels[k][ptr[k]][0] for k in range(len(leg_levels))]
        marg = payoff - sum(p + mult * 0.07 * p * (1 - p) for p in px)
        if marg <= 0: break
        step = min(rem)
        q += step; prof += marg * step
        for k in range(len(leg_levels)):
            rem[k] -= step
            if rem[k] <= 1e-9:
                ptr[k] += 1
                if ptr[k] >= len(leg_levels[k]): return q, prof
                rem[k] = leg_levels[k][ptr[k]][1]
    return q, prof


drows = []
tobs = {int(Path(f).stem.split("_")[1]): f for f in files}
for f in sorted(glob.glob(str(RAW / "books_*.json"))):
    rnd = int(Path(f).stem.split("_")[1]); B = json.loads(Path(f).read_text())
    if not B or rnd not in tobs: continue
    tob = pd.read_parquet(tobs[rnd]).set_index("ticker")
    for e, b in B.items():
        obs = {o["ticker"]: o for o in b["orderbooks"]}
        tk = [t for t in obs if t in tob.index]
        if len(tk) < 2: continue
        crt = tob.loc[tk[0], "crt"]; mult = MULT.get(tob.loc[tk[0], "series"], 1.0)
        if crt == "MECNET":
            q, p = walk([levels(obs[t], "yes_ask") for t in tk], 1.0, mult)
            drows.append({"round": rnd, "event": e, "check": "all_yes", "qty": q, "profit": p, "n": len(tk)})
            # all-NO on legs with positive bid: payoff |S|-1
            S = [t for t in tk if levels(obs[t], "no_ask") and levels(obs[t], "no_ask")[0][0] < 1]
            if len(S) >= 2:
                q, p = walk([levels(obs[t], "no_ask") for t in S], len(S) - 1.0, mult)
                drows.append({"round": rnd, "event": e, "check": "all_no", "qty": q, "profit": p, "n": len(S)})
        elif crt == "DIRECNET":
            t2 = tob.loc[tk]
            for fam in ("greater", "less"):
                h = t2[t2.strike_type.fillna("").str.startswith(fam) & t2.floor.notna()].sort_values("floor", ascending=(fam == "greater"))
                best = (0, 0, None)
                for i in range(len(h)):
                    for j in range(i + 1, len(h)):
                        q, p = walk([levels(obs[h.index[i]], "yes_ask"), levels(obs[h.index[j]], "no_ask")], 1.0, mult)
                        if p > best[1]: best = (q, p, (h.index[i], h.index[j]))
                if best[2]:
                    drows.append({"round": rnd, "event": e, "check": f"ladder_{fam}", "qty": best[0], "profit": best[1],
                                  "n": len(h), "legs": "|".join(best[2])})
D = pd.DataFrame(drows); D.to_csv(OUTD / "live_depth.csv", index=False)
if len(D):
    print("DEPTH (flagged events, full books):")
    print(D[D.profit > 0].sort_values("profit", ascending=False).head(30).to_string())
    print(D.groupby("check").profit.describe())
