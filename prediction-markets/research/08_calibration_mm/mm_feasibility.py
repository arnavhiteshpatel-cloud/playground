"""Q3 synthesis: per-category passive market-making economics for a small account (no
incentives). Combines live order-book touch stats (control sample of open, traded, non-combo
markets) with markouts (analyze_markouts.py). A small newcomer joins the BACK of the queue at the
touch, so its fills are dominated by level-clearing prints: we use 'cleared' markouts as the
conservative per-contract P&L and all-print markouts as the optimistic bound.
Output: out/mm_feasibility.csv
"""
import sys, glob
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import numpy as np, pandas as pd
from common import D, series_meta
OUT = Path(__file__).parent / "out"
ob = pd.read_parquet(sorted(glob.glob(str(D / "orderbooks/ob_*.parquet")))[0])
ob = ob[ob.group == "ctrl"]
meta = pd.read_parquet(D / "orderbooks/mkts_static.parquet")
rows = []
for tk, g in ob.groupby("ticker"):
    y = g[g.side == "yes"]; n = g[g.side == "no"]
    if y.empty or n.empty:
        continue
    by, bn = y.price.max(), n.price.max()
    rows.append({"ticker": tk, "spread": round(1 - by - bn, 4), "q_best_yes": y.loc[y.price.idxmax(), "qty"],
                 "q_best_no": n.loc[n.price.idxmax(), "qty"], "mid": (by + 1 - bn) / 2})
t = pd.DataFrame(rows).merge(meta[["ticker", "volume_24h_fp"]].drop_duplicates("ticker"), on="ticker", how="left")
t["vol24"] = t.volume_24h_fp.astype(float)
t["series"] = t.ticker.str.split("-").str[0]
t = t.merge(series_meta(), on="series", how="left")
t["turnover_touch"] = t.vol24 / (t.q_best_yes + t.q_best_no)
mo = pd.read_csv(OUT / "markouts_by_category.csv", index_col=0)
agg = t.groupby("category").agg(markets=("ticker", "size"), med_spread=("spread", "median"),
                                med_depth_best=("q_best_yes", "median"), med_vol24=("vol24", "median"),
                                med_turnover=("turnover_touch", "median"))
agg = agg.join(mo[["prints", "half_spread", "mo_60m", "mo_settle_net", "cleared_mo_settle", "notcleared_mo_settle", "share_cleared", "maker_fee"]], how="left")
# small account: 100-contract quotes both sides in a median market; daily fills ~ min(100, vol24/2 * 100/(depth+100)) per side
f = np.minimum(100, (agg.med_vol24 / 2) * 100 / (agg.med_depth_best + 100)) * 2
agg["fills_day_100lot"] = f
agg["pnl_day_backqueue_$"] = f * agg.cleared_mo_settle
agg["pnl_day_allprints_$"] = f * agg.mo_settle_net
agg.to_csv(OUT / "mm_feasibility.csv")
print(agg.round(4).sort_values("markets", ascending=False).to_string())
