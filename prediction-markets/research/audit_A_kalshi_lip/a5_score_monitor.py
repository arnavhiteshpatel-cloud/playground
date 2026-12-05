"""Audit A step 5: time-averaged reward share for a 100-lot per side at the reference price, on repeated
fresh snapshots (audit monitor, 60 s) and Team 08's lip_monitor (300 s). Compares with Team 08's static
3-snapshot estimate (rew_ref_100) for the same markets."""
import sys, glob, json
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(Path(__file__).parent))
import numpy as np, pandas as pd
from lipscore import side, ref_price
D = ROOT / "data/raw/audit_A_kalshi_lip"; O = Path(__file__).parent / "out"; O.mkdir(exist_ok=True)
P = pd.read_parquet(sorted(glob.glob(str(D / "programs_1*.parquet")))[-1])
P["days"] = (pd.to_datetime(P.end_date, utc=True) - pd.to_datetime(P.start_date, utc=True)).dt.total_seconds() / 86400
P["pool_day"] = P.period_reward / 1e4 / P.days; P = P.set_index("market_ticker")
meta = pd.read_parquet(D / "sample_markets_meta.parquet").set_index("ticker")
pls8 = pd.read_parquet(ROOT / "data/raw/08_calibration_mm/orderbooks/mkts_static.parquet").drop_duplicates("ticker").set_index("ticker").price_level_structure
sample = json.load(open(D / "sample.json"))
books = [("audit", pd.read_parquet(D / "books.parquet"))]
lm = sorted(glob.glob(str(ROOT / "data/raw/08_calibration_mm/lip_monitor/books_*.parquet")))
if lm: books.append(("team08_monitor", pd.concat([pd.read_parquet(f) for f in lm])))
rows = []
for src, B in books:
    for (tk, ts), g in B.groupby(["ticker", "ts"]):
        if tk not in P.index: continue
        pr = P.loc[tk]; Tg = float(pr.target_size_fp); DF = pr.discount_factor_bps / 1e4
        pls = meta.price_level_structure.get(tk) if tk in meta.index else pls8.get(tk)
        pls = pls if isinstance(pls, str) else "linear_cent"
        Y = list(zip(g[g.side == "yes"].price, g[g.side == "yes"].qty)); N = list(zip(g[g.side == "no"].price, g[g.side == "no"].qty))
        ry, rn = ref_price(Y, Tg), ref_price(N, Tg)
        if ry is None or rn is None:
            rows.append(dict(src=src, ticker=tk, ts=ts, valid=False, rew=0.0, cap=np.nan, ry=ry, rn=rn, pool_day=pr.pool_day)); continue
        a = side(Y, Tg, DF, pls, ry, 100); b = side(N, Tg, DF, pls, rn, 100)
        v0 = side(Y, Tg, DF, pls)["valid"] and side(N, Tg, DF, pls)["valid"]
        valid = a["valid"] and b["valid"]
        rows.append(dict(src=src, ticker=tk, ts=ts, valid=valid, valid_without_me=v0, sy=a["my_share"], sn=b["my_share"],
                         rew=pr.pool_day * valid * (a["my_share"] + b["my_share"]) / 2, cap=100 * (ry + rn), ry=ry, rn=rn, pool_day=pr.pool_day))
X = pd.DataFrame(rows); X.to_parquet(O / "monitor_scores.parquet")
R8 = pd.read_parquet(ROOT / "research/08_calibration_mm/out/incentive_sim.parquet").groupby("ticker").agg(rew8=("rew_ref_100", "mean"), cap8=("cap_ref_100", "mean"), extreme8=("extreme", "max"))
for src, x in X.groupby("src"):
    g = x.groupby("ticker").agg(n=("ts", "nunique"), span_min=("ts", lambda s: (s.max() - s.min()) / 60), valid=("valid", "mean"),
                                rew=("rew", "mean"), rew_sd=("rew", "std"), cap=("cap", "mean"), ry_min=("ry", "min"), rn_min=("rn", "min"), pool_day=("pool_day", "first")).join(R8, how="left")
    g["grp"] = np.where(g.index.isin(sample["team08_top20"]), "team08_top20", np.where(g.index.isin(sample["random30"]), "random30", "other"))
    g["roc_m"] = 30 * g.rew / g.cap; g["roc8_m"] = 30 * g.rew8 / g.cap8
    g.to_csv(O / f"monitor_per_market_{src}.csv")
    print(f"== {src}: markets {len(g)}, snapshots/market median {g.n.median():.0f}, span {g.span_min.median():.0f} min")
    for grp, h in g.groupby("grp"):
        print(f"  {grp:13s} n={len(h):3d} valid {h.valid.mean():.2f}  rew/day sum ${h.rew.sum():.1f} (team08 static ${h.rew8.sum():.1f})  "
              f"cap sum ${h.cap.sum():.0f}  ROC/month median {h.roc_m.median():.3f} (team08 {h.roc8_m.median():.3f})  "
              f"placement<=3c on a side: {int(((h.ry_min <= 0.03) | (h.rn_min <= 0.03)).sum())}")
