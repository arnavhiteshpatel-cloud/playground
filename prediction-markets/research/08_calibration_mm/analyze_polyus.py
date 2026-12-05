"""Q4b: Polymarket US liquidity rewards for a small resting order (public gateway data).
Rules (docs.polymarket.us/incentives/liquidity.md and CFTC filing PMX-2026-70): per side walk from
best price to Target Size; all orders at levels up to the crossing level qualify; score = size x
DF^(ticks from best); per-side normalised; with Max Spread both size-adjusted prices must lie within
Max Spread of their midpoint or the second pays nobody; otherwise sides scored independently.
We insert S contracts at the best bid and best offer of each sampled book and compute
expected $ per period = pool x (qualifying share).  Pools are per time period (see 'period')."""
import sys, glob
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import numpy as np, pandas as pd
from common import D
OUT = Path(__file__).parent / "out"
P = D / "polyus"
pr = pd.read_parquet(sorted(glob.glob(str(P / "programs_*.parquet")))[-1])
bk = pd.read_parquet(sorted(glob.glob(str(P / "books_*.parquet")))[-1])
pr = pr[pr.programType == "liquidityProgram"]
now = pd.Timestamp(bk.ts.max(), unit="s", tz="UTC")
pr["start"] = pd.to_datetime(pr.start, utc=True); pr["end"] = pd.to_datetime(pr.end, utc=True)
cur = pr[(pr.start <= now) & ((pr.end.isna()) | (pr.end >= now))].sort_values("rewardPool").groupby("slug").tail(1)
print("liquidity programs", len(pr), "live-now programs", len(cur), "sum pool live-now $", round(cur.rewardPool.sum()))
print(cur.groupby("period").agg(n=("slug", "size"), pool=("rewardPool", "sum"), T=("targetSize", "median"),
                                 DF=("discountFactor", "median"), maxspread=("maxSpread", "median")).to_string())


def walk(levels, T, best_first_desc):
    lv = sorted(levels, key=lambda z: -z[0] if best_first_desc else z[0])
    cum, out = 0.0, []
    for i, z in enumerate(lv):
        p = z[0]
        out.append(z); cum += z[1]
        nxt = lv[i + 1][0] if i + 1 < len(lv) else None
        if cum >= T and (nxt is None or abs(nxt - p) > 1e-12):
            return True, out, p
    return False, out, None


rows = []
for slug, g in bk.groupby("slug"):
    r = cur[cur.slug == slug]
    if r.empty:
        continue
    r = r.iloc[0]
    T, DF, ms = r.targetSize, r.discountFactor, r.maxSpread
    bids = list(zip(g[g.side == "bid"].price, g[g.side == "bid"].qty))
    offs = list(zip(g[g.side == "offer"].price, g[g.side == "offer"].qty))
    decs = max([len(f"{p:.4f}".rstrip("0").split(".")[-1]) for p, _ in bids + offs] + [2])
    tick = 0.001 if decs >= 3 else 0.01
    row = {"slug": slug, "period": r.period, "pool": r.rewardPool, "T": T, "DF": DF, "maxSpread": ms,
           "bid_depth": sum(q for _, q in bids), "off_depth": sum(q for _, q in offs),
           "best_bid": max([p for p, _ in bids], default=np.nan), "best_off": min([p for p, _ in offs], default=np.nan)}
    for S in (0, 50, 100, 250, 1000):
        b2 = bids + ([(row["best_bid"], S, 1)] if S and bids else [])
        o2 = offs + ([(row["best_off"], S, 1)] if S and offs else [])
        okb, qb, pb = walk(b2, T, True)
        oko, qo, po = walk(o2, T, False)
        valid_b, valid_o = okb, oko
        if ms == ms and ms is not None:
            both = okb and oko and abs(po - pb) / 2 <= ms + 1e-12
            valid_b = valid_o = both
        def share(q, best, sign):
            tot = sum(z[1] * DF ** round(sign * (best - z[0]) / tick) for z in q)
            mine = sum(z[1] * DF ** round(sign * (best - z[0]) / tick) for z in q if len(z) == 3)
            return mine / tot if tot else 0.0
        sb = share(qb, row["best_bid"], 1) if valid_b else 0.0
        so = share(qo, row["best_off"], -1) if valid_o else 0.0
        row[f"valid_{S}"] = bool(valid_b or valid_o)
        row[f"share_{S}"] = (sb + so) / 2
        row[f"rew_{S}"] = r.rewardPool * (sb + so) / 2
        row[f"cap_{S}"] = S * ((row["best_bid"] if row["best_bid"] == row["best_bid"] else 0) + (1 - row["best_off"] if row["best_off"] == row["best_off"] else 0))
    rows.append(row)
R = pd.DataFrame(rows)
R.to_csv(OUT / "polyus_incentive_sim.csv", index=False)
print("books evaluated", len(R), " valid now (no own order):", round(R.valid_0.mean(), 3))
for S in (50, 100, 250, 1000):
    print(f"S={S}: median share {R[f'share_{S}'].median():.3f}, mean reward/period ${R[f'rew_{S}'].mean():.2f}, "
          f"median capital ${R[f'cap_{S}'].median():.0f}, mean reward/$cap/period {(R[f'rew_{S}']/R[f'cap_{S}'].replace(0,np.nan)).mean():.4f}")
print(R.groupby("period")[["pool", "valid_0", "share_100", "rew_100", "cap_100"]].mean().round(3).to_string())
