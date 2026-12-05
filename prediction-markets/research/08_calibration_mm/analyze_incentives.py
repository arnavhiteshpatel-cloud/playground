"""Q4: what could a small account earn from Kalshi's Liquidity Incentive Program (LIP)?

Scoring rules implemented from the Kalshi help center (article 13823851, updated 2026-11-04):
 * one snapshot/sec; per side (YES bids, NO bids) walk down from the best bid;
 * Reference Price = first level where cumulative size >= Target/5;
 * qualifying orders = those needed to reach Target Size (whole crossing level assumed to qualify);
 * score = size x DF^(ticks below reference) (full credit at/above reference);
 * normalised per side; snapshot EXCLUDED unless BOTH sides reach Target Size;
 * reward = your share x period reward x (valid snapshots / all snapshots); $1 minimum per program.
We insert a hypothetical order of S contracts per side at (a) the best bid, (b) the reference
price, into each observed live book snapshot, and compute expected $/day =
pool_per_day x 1[valid] x (share_yes + share_no)/2, averaged over snapshots.
Capital per market = S x (yes_bid + no_bid). Fill exposure: expected daily fills ~ half the 24h
volume x S/(depth at best + S) for the 'best' placement. Adverse selection per filled contract
taken from markouts (analyze_markouts.py output), category-level.
"""
import sys, glob, json
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import numpy as np, pandas as pd
from common import D, series_meta
OUT = Path(__file__).parent / "out"; OUT.mkdir(exist_ok=True)
OB = D / "orderbooks"

progs = pd.concat([pd.read_parquet(f) for f in glob.glob(str(OB / "incentives_active_*.parquet"))]).drop_duplicates("id")
progs["start"] = pd.to_datetime(progs.start_date, utc=True); progs["end"] = pd.to_datetime(progs.end_date, utc=True)
progs["days"] = ((progs.end - progs.start).dt.total_seconds() / 86400).clip(lower=1 / 24)
progs["pool"] = progs.period_reward / 1e4                    # centi-cents -> $
progs["pool_day"] = progs.pool / progs.days
progs["T"] = progs.target_size_fp.astype(float)
progs["DF"] = progs.discount_factor_bps / 1e4
pm = progs.groupby("market_ticker").agg(pool_day=("pool_day", "sum"), pool=("pool", "sum"), days=("days", "max"),
                                        T=("T", "max"), DF=("DF", "max"), series=("series_ticker", "first")).reset_index()
s = series_meta(); pm = pm.merge(s, on="series", how="left")
meta = pd.read_parquet(OB / "mkts_static.parquet") if (OB / "mkts_static.parquet").exists() else pd.DataFrame(columns=["ticker"])
pm = pm.merge(meta.drop_duplicates("ticker").rename(columns={"ticker": "market_ticker"}), on="market_ticker", how="left")
print("active incentivised markets", len(pm), "pool/day total $", round(pm.pool_day.sum()))


def tick_of(pls, p):
    if pls == "deci_cent":
        return 0.001
    if pls == "tapered_deci_cent":
        return 0.001 if (p < 0.10 or p > 0.90) else 0.01
    return 0.01


def side_eval(levels, T, DF, pls, S, mode):
    """levels: list of (price, qty) bids, any order. Returns (valid, my_share, best_px, depth_best, ref_px)."""
    lv = sorted(levels, key=lambda z: -z[0])
    if not lv:
        return False, 0.0, np.nan, 0.0, np.nan
    best = lv[0][0]
    cum, ref0 = 0.0, None
    for p, q in lv:
        cum += q
        if ref0 is None and cum >= T / 5:
            ref0 = p
    ref0 = ref0 if ref0 is not None else lv[-1][0]
    my_px = best if mode == "best" else ref0
    lv2 = lv + [(my_px, S, "me")]
    lv2 = sorted(lv2, key=lambda z: -z[0])
    cum, ref, qual = 0.0, None, []
    i = 0
    while i < len(lv2):
        p = lv2[i][0]
        lvl = [z for z in lv2 if abs(z[0] - p) < 1e-9]
        i += len(lvl)
        for z in lvl:
            qual.append(z); cum += z[1]
        if ref is None and cum >= T / 5:
            ref = p
        if cum >= T:
            break
    if cum < T:
        return False, 0.0, best, lv[0][1], ref0
    tick = tick_of(pls, ref)
    tot, mine = 0.0, 0.0
    for z in qual:
        n = max(0.0, round((ref - z[0]) / tick))
        sc = z[1] * DF ** n
        tot += sc
        if len(z) == 3:
            mine += sc
    return True, mine / tot, best, lv[0][1], ref0


obf = sorted(glob.glob(str(OB / "ob_*.parquet")))
res = []
for f in obf:
    ob = pd.read_parquet(f)
    ob = ob[ob.group == "inc"]
    snap = Path(f).stem
    for tk, g in ob.groupby("ticker"):
        r = pm[pm.market_ticker == tk]
        if r.empty:
            continue
        r = r.iloc[0]
        pls = r.get("price_level_structure") or "linear_cent"
        yes = list(zip(g[g.side == "yes"].price, g[g.side == "yes"].qty))
        no = list(zip(g[g.side == "no"].price, g[g.side == "no"].qty))
        base_y = side_eval(yes, r["T"], r.DF, pls, 0.0, "best")
        base_n = side_eval(no, r["T"], r.DF, pls, 0.0, "best")
        row = {"snap": snap, "ticker": tk, "category": r.category, "series": r.series, "pool_day": r.pool_day,
               "T": r["T"], "DF": r.DF, "pls": pls, "yes_best": base_y[2], "no_best": base_n[2],
               "yes_depth_best": base_y[3], "no_depth_best": base_n[3],
               "depth_yes": sum(q for _, q in yes), "depth_no": sum(q for _, q in no),
               "yes_ref": base_y[4], "no_ref": base_n[4],
               "valid_now": base_y[0] and base_n[0], "vol24": float(r.get("volume_24h_fp") or 0) if pd.notna(r.get("volume_24h_fp")) else np.nan}
        for S in (10, 25, 50, 100, 250, 500, 1000):
            for mode in ("best", "ref"):
                vy = side_eval(yes, r["T"], r.DF, pls, S, mode)
                vn = side_eval(no, r["T"], r.DF, pls, S, mode)
                valid = vy[0] and vn[0]
                row[f"rew_{mode}_{S}"] = r.pool_day * valid * (vy[1] + vn[1]) / 2
                px_y = vy[2] if mode == "best" else vy[4]; px_n = vn[2] if mode == "best" else vn[4]
                row[f"cap_{mode}_{S}"] = S * ((px_y if px_y == px_y else 0.5) + (px_n if px_n == px_n else 0.5))
        res.append(row)
R = pd.DataFrame(res)
R.to_parquet(OUT / "incentive_sim.parquet")
print("market-snapshots", len(R), "snapshots", R.snap.nunique())
print("share of incentivised markets currently VALID (both sides >= target):", round(R.valid_now.mean(), 3))
print("pool $/day in valid markets:", round(R.groupby("snap").apply(lambda g: (g.pool_day * g.valid_now).sum()).mean()),
      " of total", round(R.groupby("snap").pool_day.sum().mean()))
# ---------------- economics: gross reward, expected fills, adverse selection --------------
mo_f = OUT / "markouts_by_category.csv"
AS_ALL = 0.0
as_cat = {}
if mo_f.exists():
    mo = pd.read_csv(mo_f, index_col=0)
    # adverse selection cost per filled contract = -(maker markout at 60 min), floor at 0
    as_cat = {k: max(0.0, -v) for k, v in mo["mo_60m"].items()}
    allf = OUT / "markouts_all.csv"
    if allf.exists():
        AS_ALL = max(0.0, -float(pd.read_csv(allf, index_col=0).loc["mo_60m", "all"]))
R["as_cost"] = R.category.map(as_cat).fillna(AS_ALL).clip(lower=0.01)   # >= 1c/contract floor
R["extreme"] = (R.yes_best <= 0.03) | (R.no_best <= 0.03)                 # quoting at 1-3c: likely 'no bona fide intent'
R["vol24"] = R.vol24.fillna(R.vol24.median() if R.vol24.notna().any() else 0)
for S in (10, 25, 50, 100, 250, 500, 1000):
    # 'best': joins the touch; expected daily fills ~ half of 24h volume x pro-rata share of touch queue
    fy = (R.vol24 / 2) * S / (R.yes_depth_best + S)
    fn = (R.vol24 / 2) * S / (R.no_depth_best + S)
    R[f"fills_best_{S}"] = np.minimum(fy, S) + np.minimum(fn, S)
    R[f"net_best_{S}"] = R[f"rew_best_{S}"] - R[f"fills_best_{S}"] * R.as_cost
    # 'ref': rests at the reference level (>= Target/5 ahead): assume 1/4 of 'best' fill rate (assumption)
    R[f"fills_ref_{S}"] = R[f"fills_best_{S}"] / 4
    R[f"net_ref_{S}"] = R[f"rew_ref_{S}"] - R[f"fills_ref_{S}"] * R.as_cost
R.to_parquet(OUT / "incentive_sim.parquet")
print("median AS cost used ($/contract):", R.as_cost.median())
print("markets where quoting would be at <=3c (flagged 'extreme', excluded below):", int(R.groupby("ticker").extreme.max().sum()))
# persistence across snapshots
if R.snap.nunique() > 1:
    pv = R.pivot_table(index="ticker", columns="snap", values="rew_best_100")
    print("rank corr of per-market reward (S=100,best) across snapshots:\n", pv.corr(method="spearman").round(2))
summ = []
for S in (10, 25, 50, 100, 250, 500, 1000):
    for mode in ("best", "ref"):
        RR = R[~R.groupby("ticker").extreme.transform("max")]
        a = RR.groupby("ticker")[[f"rew_{mode}_{S}", f"net_{mode}_{S}", f"cap_{mode}_{S}", f"fills_{mode}_{S}", "pool_day"]].mean()
        a["roc_day"] = a[f"net_{mode}_{S}"] / a[f"cap_{mode}_{S}"]
        a = a.sort_values("roc_day", ascending=False)
        for C in (100, 250, 500, 1000, 2000, 5000):
            cum = a[f"cap_{mode}_{S}"].cumsum()
            pick = a[(cum <= C) & (a[f"rew_{mode}_{S}"] * a.pool_day.clip(upper=1e9) > 0)]
            # $1 minimum per program period (assume ~7-day period): need rew*7 >= 1
            pick = pick[(pick[f"rew_{mode}_{S}"] * 7 >= 1.0) & (pick[f"net_{mode}_{S}"] > 0)]
            summ.append({"S": S, "mode": mode, "capital": C, "n_markets": len(pick),
                         "gross_reward_month": 30 * pick[f"rew_{mode}_{S}"].sum(),
                         "fills_per_day": pick[f"fills_{mode}_{S}"].sum(),
                         "as_cost_month": 30 * (pick[f"rew_{mode}_{S}"] - pick[f"net_{mode}_{S}"]).sum(),
                         "net_month_static": 30 * pick[f"net_{mode}_{S}"].sum(),
                         "net_month_half_share": 30 * (0.5 * pick[f"rew_{mode}_{S}"] - (pick[f"rew_{mode}_{S}"] - pick[f"net_{mode}_{S}"])).sum(),
                         "capital_used": pick[f"cap_{mode}_{S}"].sum()})
SM = pd.DataFrame(summ)
SM.to_csv(OUT / "incentive_capacity.csv", index=False)
best = SM.sort_values("net_month_static", ascending=False).groupby("capital").head(1).sort_values("capital")
print("\nBest (S, placement) per capital level (static books; net of modelled adverse selection; 'extreme' quoting excluded):")
print(best.round(2).to_string())
print("\nBy category: share valid, median depth at best, pool/day")
RL = R[R.snap == R.snap.max()]
print(RL.groupby("category").agg(n=("ticker", "nunique"), valid=("valid_now", "mean"), pool_day=("pool_day", "sum"),
      med_depth_best_yes=("yes_depth_best", "median"), med_vol24=("vol24", "median")).round(2).to_string())

# ---------------- conservative portfolio: quiet markets only, reference-level placement --------------
# Only markets with 24h volume < 100 contracts (fills rare), quotes not at the 1-3c extremes,
# S=100 per side at the reference price, per-market reward averaged over snapshots, then
# haircuts: 50% for competition/book changes, AS cost 5c per filled contract (jump risk), and a
# per-market $1/period minimum (period ~7d). Capital-constrained greedy on net reward per $.
q = R[(~R.groupby("ticker").extreme.transform("max")) & (R.vol24 < 100)]
a = q.groupby("ticker").agg(rew=("rew_ref_100", "mean"), cap=("cap_ref_100", "mean"), fills=("fills_ref_100", "mean"),
                            cat=("category", "first"), pool_day=("pool_day", "first"))
a["net"] = 0.5 * a.rew - a.fills * 0.05
a = a[(a.net * 7 >= 1.0)]
a["roc"] = a.net / a.cap
a = a.sort_values("roc", ascending=False)
cons = []
for C in (100, 250, 500, 1000, 2000, 5000):
    pick = a[a.cap.cumsum() <= C]
    cons.append({"capital": C, "n_markets": len(pick), "net_month": round(30 * pick.net.sum(), 2),
                 "gross_month_before_haircut": round(30 * pick.rew.sum(), 2), "capital_used": round(pick.cap.sum(), 1),
                 "median_roc_month_pct": round(30 * 100 * pick.roc.median(), 1) if len(pick) else None})
cons = pd.DataFrame(cons)
cons.to_csv(OUT / "incentive_conservative_portfolio.csv", index=False)
print("\nCONSERVATIVE portfolio (quiet markets, ref-level quotes, 50% competition haircut, 5c AS per fill):")
print(cons.to_string())
print("eligible quiet markets:", len(a), " their categories:", a.cat.value_counts().head(8).to_dict())
allq = R[(~R.extreme)].groupby("ticker").agg(rew=("rew_ref_100", "mean"), cap=("cap_ref_100", "mean"))
roc = 30 * 100 * allq.rew / allq.cap
print("ALL non-extreme markets, S=100 ref, gross reward per month as pct of capital: q25 %.1f  median %.1f  q75 %.1f  q90 %.1f" % tuple(float(v) for v in np.nanquantile(roc, [.25, .5, .75, .9])))
