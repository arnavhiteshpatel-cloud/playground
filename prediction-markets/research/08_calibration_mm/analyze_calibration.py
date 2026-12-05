"""Q1: market-wide calibration & maker/taker returns from the sampled Kalshi tape.
Writes tables to research/08_calibration_mm/out/ .
Weights: 'w_ct' = contracts x tape-intensity weight (economic, $-weighted per contract);
         'w_tr' = tape-intensity weight only (per-print).  CIs: event-cluster bootstrap.
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import numpy as np, pandas as pd
from common import merged, wmean, cluster_boot
OUT = Path(__file__).parent / "out"; OUT.mkdir(exist_ok=True)

x = merged()
x["w_tr"] = x.w_rate
x["w_ct"] = x.w_rate * x["count"]
x["notional_taker"] = x.p_taker * x["count"]
print("prints", len(x), "markets", x.ticker.nunique(), "events", x.event_ticker.nunique(),
      "months", x.month.min(), x.month.max())
lines = []
def log(s=""):
    print(s); lines.append(str(s))

# --- coverage
cov = x.groupby("category").agg(prints=("ticker", "size"), markets=("ticker", "nunique"),
                                 events=("event_ticker", "nunique"), contracts=("count", "sum"),
                                 w_share=("w_ct", "sum")).sort_values("w_share", ascending=False)
cov["w_share"] /= cov.w_share.sum()
log("## Coverage by category"); log(cov.to_string())
cov.to_csv(OUT / "coverage_by_category.csv")

# --- calibration by taker price bucket (price paid by the taker for the side bought)
bins = [0, .02, .05, .10, .20, .30, .40, .50, .60, .70, .80, .90, .95, .98, 1.0]
x["pbin"] = pd.cut(x.p_taker, bins, include_lowest=True)
def calib(g, w="w_ct"):
    est, lo, hi = cluster_boot(g, "v_taker", w)
    return pd.Series({"n": len(g), "events": g.event_ticker.nunique(), "avg_price": wmean(g.p_taker, g[w]),
                      "win_rate": est, "lo": lo, "hi": hi,
                      "taker_net_per_ct": wmean(g.net_taker, g[w]), "maker_net_per_ct": wmean(g.net_maker, g[w]),
                      "fee_per_ct": wmean(g.fee_taker, g[w])})
cal = x.groupby("pbin", observed=True).apply(calib, include_groups=False)
log("\n## Calibration: taker-purchased side, contract-weighted (all categories incl. combos)"); log(cal.round(4).to_string())
cal.to_csv(OUT / "calibration_by_taker_price.csv")

# YES-price calibration (classic): realized YES freq vs YES trade price
x["ybin"] = pd.cut(x.yes_price, bins, include_lowest=True)
yc = x.groupby("ybin", observed=True).apply(lambda g: pd.Series({
    "n": len(g), "avg_yes_price": wmean(g.yes_price, g.w_ct), "yes_freq": wmean(g.settle_val, g.w_ct)}), include_groups=False)
log("\n## YES-price calibration (contract-weighted)"); log(yc.round(4).to_string())
yc.to_csv(OUT / "calibration_yes_price.csv")

# --- returns: takers vs makers, overall and by category; return per $ notional
def ret(g, w="w_ct"):
    e_t = cluster_boot(g, "net_taker", w); e_m = cluster_boot(g, "net_maker", w)
    gt = wmean(g.gross_taker, g[w])
    # return on capital: $ PnL / $ cost for each party
    cost_t = wmean(g.p_taker, g[w]); cost_m = wmean(1 - g.p_taker, g[w])
    return pd.Series({"n": len(g), "events": g.event_ticker.nunique(),
                      "taker_gross_ct": gt, "taker_net_ct": e_t[0], "t_lo": e_t[1], "t_hi": e_t[2],
                      "maker_net_ct": e_m[0], "m_lo": e_m[1], "m_hi": e_m[2],
                      "taker_ROI": e_t[0] / cost_t, "maker_ROI": e_m[0] / cost_m,
                      "maker_fee_ct": wmean(g.fee_maker, g[w])})
allr = ret(x)
log("\n## Overall taker vs maker ($/contract, contract-weighted)"); log(allr.round(4).to_string())
rc = x.groupby("category").apply(ret, include_groups=False).sort_values("n", ascending=False)
log("\n## By category"); log(rc.round(4).to_string()); rc.to_csv(OUT / "returns_by_category.csv")
x["ttc"] = pd.cut(x.hrs_to_close, [-1e9, 1, 6, 24, 24 * 7, 24 * 30, 1e9],
                  labels=["<1h", "1-6h", "6-24h", "1-7d", "7-30d", ">30d"])
rt = x.groupby("ttc", observed=True).apply(ret, include_groups=False)
log("\n## By time to close"); log(rt.round(4).to_string()); rt.to_csv(OUT / "returns_by_ttc.csv")
rs = x.groupby("taker_yes").apply(ret, include_groups=False)
log("\n## By taker side (True = taker bought YES)"); log(rs.round(4).to_string())
x["qtr"] = np.select([x.month <= "2026-03", x.month <= "2026-06", x.month <= "2026-09"], ["2026Q1", "2026Q2", "2026Q3"], "2026Q4(Oct-Dec)")
rq = x.groupby("qtr").apply(ret, include_groups=False)
log("\n## By period (out-of-sample persistence)"); log(rq.round(4).to_string()); rq.to_csv(OUT / "returns_by_quarter.csv")
# FLB persistence: taker net by price bucket x quarter
fq = x.groupby(["qtr", "pbin"], observed=True).apply(lambda g: pd.Series({
    "n": len(g), "win": wmean(g.v_taker, g.w_ct), "price": wmean(g.p_taker, g.w_ct),
    "taker_net": wmean(g.net_taker, g.w_ct)}), include_groups=False).reset_index()
piv = fq.pivot(index="pbin", columns="qtr", values="taker_net")
log("\n## Taker net $/contract by taker-price bucket x period"); log(piv.round(4).to_string())
fq.to_csv(OUT / "flb_by_quarter.csv", index=False)
# by category x price bucket (taker net), coarse buckets
x["pcoarse"] = pd.cut(x.p_taker, [0, .1, .3, .7, .9, 1.0], include_lowest=True)
cp = x[~x.mve].groupby(["category", "pcoarse"], observed=True).apply(lambda g: pd.Series({
    "n": len(g), "ev": g.event_ticker.nunique(), "taker_net": wmean(g.net_taker, g.w_ct)}), include_groups=False).reset_index()
log("\n## Taker net by category x coarse price (non-combo)"); log(cp.pivot(index="category", columns="pcoarse", values="taker_net").round(3).to_string())
cp.to_csv(OUT / "taker_net_category_price.csv", index=False)
# per-print (unweighted by size) view
log("\n## Per-print weighting (w_tr) overall"); log(ret(x, "w_tr").round(4).to_string())
rc2 = x.groupby("category").apply(lambda g: ret(g, "w_tr"), include_groups=False).sort_values("n", ascending=False)
log("\n## By category, per-print weighting"); log(rc2.round(4).to_string()); rc2.to_csv(OUT / "returns_by_category_perprint.csv")
cal2 = x.groupby("pbin", observed=True).apply(lambda g: calib(g, "w_tr"), include_groups=False)
log("\n## Calibration per-print weighting"); log(cal2.round(4).to_string()); cal2.to_csv(OUT / "calibration_by_taker_price_perprint.csv")
rq2 = x.groupby("qtr").apply(lambda g: ret(g, "w_tr"), include_groups=False)
log("\n## By period, per-print weighting"); log(rq2.round(4).to_string()); rq2.to_csv(OUT / "returns_by_quarter_perprint.csv")
# trade-size dependence: small vs large prints
x["size_b"] = pd.cut(x["count"], [0, 10, 100, 1000, 1e12], labels=["<=10", "10-100", "100-1000", ">1000"])
rsz = x.groupby("size_b", observed=True).apply(ret, include_groups=False)
log("\n## By print size (contracts), contract-weighted"); log(rsz.round(4).to_string()); rsz.to_csv(OUT / "returns_by_size.csv")
# equal time weighting (no tape-intensity weights) robustness
x["w_eq"] = x["count"]
log("\n## Overall, contract-weighted WITHOUT tape-intensity weights"); log(ret(x, "w_eq").round(4).to_string())
# notional-weighted totals (exchange-wide $ flow estimate)
tot_t = (x.net_taker * x.w_ct).sum() / (x.notional_taker * x.w_tr).sum()
log(f"\nTaker net PnL per $ of taker notional (all): {tot_t:.4f}")
x[["ticker", "event_ticker", "category", "month", "t", "yes_price", "count", "taker_yes", "p_taker", "v_taker",
   "net_taker", "net_maker", "fee_taker", "fee_maker", "hrs_to_close", "w_rate", "mve", "fee_type", "chunk"]].to_parquet(OUT / "prints_merged.parquet")
open(OUT / "calibration_summary.txt", "w").write("\n".join(lines))
