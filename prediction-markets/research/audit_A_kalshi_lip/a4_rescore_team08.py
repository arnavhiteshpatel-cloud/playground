"""Audit A step 4: re-score Team 08's own order-book snapshots with the independent scorer and compare
per market-snapshot reward ($/day) and capital for a 100-lot at the reference price."""
import sys, glob
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(Path(__file__).parent))
import numpy as np, pandas as pd
from lipscore import side, ref_price
D8 = ROOT / "data/raw/08_calibration_mm/orderbooks"
OUTD = Path(__file__).parent / "out"; OUTD.mkdir(exist_ok=True)
P = pd.read_parquet(sorted(glob.glob(str(D8 / "incentives_active_*.parquet")))[-1])
P["days"] = (pd.to_datetime(P.end_date, utc=True) - pd.to_datetime(P.start_date, utc=True)).dt.total_seconds() / 86400
P["pool_day"] = P.period_reward / 1e4 / P.days
P = P.set_index("market_ticker")
meta = pd.read_parquet(D8 / "mkts_static.parquet").drop_duplicates("ticker").set_index("ticker")
R8 = pd.read_parquet(ROOT / "research/08_calibration_mm/out/incentive_sim.parquet").set_index(["snap", "ticker"])
S = 100
rows = []
for f in sorted(glob.glob(str(D8 / "ob_*.parquet"))):
    ob = pd.read_parquet(f); ob = ob[ob.group == "inc"]; snap = Path(f).stem
    for tk, g in ob.groupby("ticker"):
        if tk not in P.index: continue
        pr = P.loc[tk]; T = float(pr.target_size_fp); DF = pr.discount_factor_bps / 1e4
        pls = meta.price_level_structure.get(tk) if tk in meta.index else None
        pls = pls if isinstance(pls, str) else "linear_cent"
        Y = list(zip(g[g.side == "yes"].price, g[g.side == "yes"].qty)); N = list(zip(g[g.side == "no"].price, g[g.side == "no"].qty))
        ry, rn = ref_price(Y, T), ref_price(N, T)
        if ry is None or rn is None: continue
        a = side(Y, T, DF, pls, ry, S); b = side(N, T, DF, pls, rn, S)
        valid = a["valid"] and b["valid"]
        rew = pr.pool_day * valid * (a["my_share"] + b["my_share"]) / 2
        rows.append(dict(snap=snap, ticker=tk, pool_day=pr.pool_day, ry=ry, rn=rn, sy=a["my_share"], sn=b["my_share"], valid=valid,
                         rew=rew, cap=S * (ry + rn), period_days=pr.days, pls=pls))
A = pd.DataFrame(rows).set_index(["snap", "ticker"])
J = A.join(R8[["rew_ref_100", "cap_ref_100", "extreme", "vol24", "category"]], how="inner")
J["d_rew"] = J.rew - J.rew_ref_100; J["d_cap"] = J.cap - J.cap_ref_100
print("joined market-snapshots", len(J))
print("reward abs diff > 1c/day:", int((J.d_rew.abs() > 0.01).sum()), " cap diff > 1c:", int((J.d_cap.abs() > 0.01).sum()))
print(J[J.d_rew.abs() > 0.01][["rew", "rew_ref_100", "cap", "cap_ref_100", "ry", "rn", "pls"]].head(15).to_string())
J.reset_index().to_parquet(OUTD / "rescore_team08.parquet")
# ROC inflation from cheap quotes: placement price (not best) <= 3c on either side
J["cheap"] = (J.ry <= 0.03) | (J.rn <= 0.03)
g = J.reset_index().groupby("ticker").agg(rew=("rew", "mean"), cap=("cap", "mean"), cheap=("cheap", "max"), extreme=("extreme", "max"), vol=("vol24", "mean"))
print("markets: total", len(g), " team 'extreme' flag", int(g.extreme.sum()), " placement<=3c (my flag)", int(g.cheap.sum()),
      " placement<=3c but NOT flagged extreme by Team 08:", int((g.cheap & ~g.extreme).sum()))
g["roc_m"] = 30 * g.rew / g.cap
for lab, m in [("all", g.index == g.index), ("non-extreme(team)", ~g.extreme), ("non-cheap(placement>3c)", ~g.cheap)]:
    x = g[m].roc_m
    print(f"{lab:28s} n={m.sum():5d} gross ROC/month q25 {x.quantile(.25):.3f} med {x.median():.3f} q75 {x.quantile(.75):.3f} q90 {x.quantile(.9):.3f}  sum rew/day ${g[m].rew.sum():.0f}")
