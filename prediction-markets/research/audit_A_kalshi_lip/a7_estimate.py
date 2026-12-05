"""Audit A step 7: corrected monthly estimate + P(month >= $100) and realizable total before 2027-01-01.
Gross: greedy top reward-per-$ markets from the independent re-score of Team 08's 3 snapshots (all 6,949 scored
markets, quotes at the reference price, S=100/side), EXCLUDING placements <= 3c on either side, scaled by the
fresh/static ratio measured ~2 h later on repeated snapshots (a5). Uncertain multipliers:
  competition/dilution over weeks f_c ~ U(0.25, 0.95) (common to all markets in a sim);
  bot downtime / mis-tracking of the reference price f_up ~ U(0.80, 1.00).
Adverse selection: event model from a6 (k=1 tick below best, re-quote each minute, trade-through fills only):
  per sim, bootstrap the 87 tape markets -> fill rate per market-day and per-fill loss (to settlement / last mid)
  x 100 contracts + maker fee 0.0175*p*(1-p) (upper bound; many series have no maker fee)."""
import json, os, sys
from pathlib import Path
import numpy as np, pandas as pd
O = Path(__file__).parent / "out"
J = pd.read_parquet(O / "rescore_team08.parquet")
g = J.groupby("ticker").agg(rew=("rew", "mean"), cap=("cap", "mean"), ry=("ry", "min"), rn=("rn", "min"), period_days=("period_days", "first"))
g = g[(g.ry > 0.03) & (g.rn > 0.03) & (g.rew * g.period_days >= 1.0)]     # no cheap placements; $1 min payout per program
g["roc"] = g.rew / g.cap; g = g.sort_values("roc", ascending=False)
# fresh/static ratio
ratios = []
for f in O.glob("monitor_per_market_*.csv"):
    m = pd.read_csv(f).dropna(subset=["rew8"])
    ratios.append(m.rew.sum() / m.rew8.sum())
r_fresh = float(np.mean(ratios))
VAR = sys.argv[1] if len(sys.argv) > 1 else "base"
F = pd.read_csv(O / "fills_events.csv"); F = F[F.k == 1]
if VAR == "settled_only": F = F[F.grp == "settled"]
per = pd.read_csv(O / "fills_per_market.csv"); per = per[per.k == 1]
if VAR == "settled_only": per = per[per.grp == "settled"]
mk = per[["ticker", "grp", "days"]].values
ev = {(t, gr): F[(F.ticker == t) & (F.grp == gr) & F.side.notna()] for t, gr, _ in mk}
rng = np.random.default_rng(42)
CAPS = [100, 250, 500, 1000, 2000, 5000]
port = {}
for C in CAPS:
    p = g[g.cap.cumsum() <= C]
    port[C] = p
AM = 2.0 if VAR == "as_x2" else 1.0
LOSS = [AM * (-(ev[(t, gr)].moF.values) * 100 + 100 * 0.0175 * ev[(t, gr)].px.values * (1 - ev[(t, gr)].px.values)) for t, gr, _ in mk]
NF = np.array([len(x) for x in LOSS]); DAYS = np.array([float(x[2]) for x in mk])
def sim(C, days, n=5000):
    p = port[C]; rew = p.rew.values * r_fresh; nm = len(p)
    out = np.empty(n)
    for i in range(n):
        idx = rng.integers(0, len(mk), len(mk))
        lam = NF[idx].sum() / DAYS[idx].sum()
        fc = rng.uniform(0.25, 0.95); fu = rng.uniform(0.80, 1.0)
        gross = days * rew.sum() * fc * fu
        k = rng.poisson(lam * days * nm); as_cost = 0.0
        if k and NF[idx].sum():
            w = NF[idx] / NF[idx].sum()
            js = idx[rng.choice(len(idx), k, p=w)]
            as_cost = sum(LOSS[j][rng.integers(0, NF[j])] for j in js)
        out[i] = gross - as_cost
    return out
rows = []
for C in CAPS:
    p = port[C]
    m30 = sim(C, 30); t9 = sim(C, 9.2); t23 = sim(C, 23)
    rows.append(dict(capital=C, n_mkts=len(p), cap_used=round(p.cap.sum()), static_gross_month=round(30 * p.rew.sum()),
                     month_mean=round(m30.mean()), month_p10=round(np.percentile(m30, 10)), month_p50=round(np.median(m30)),
                     month_p90=round(np.percentile(m30, 90)), P_month_ge_100=round((m30 >= 100).mean(), 2), P_month_loss=round((m30 < 0).mean(), 2),
                     total_9d_after_2wk_test_mean=round(t9.mean()), total_9d_p10=round(np.percentile(t9, 10)), total_9d_p90=round(np.percentile(t9, 90)),
                     total_23d_no_test_mean=round(t23.mean()), P_9d_ge_100=round((t9 >= 100).mean(), 2), P_23d_ge_100=round((t23 >= 100).mean(), 2)))
Rz = pd.DataFrame(rows); Rz.to_csv(O / f"corrected_estimate_{VAR}.csv", index=False)
pd.set_option("display.width", 250)
print("fresh/static ratio", round(r_fresh, 3), " fill-rate pooled", round(F.side.notna().sum() / per.days.sum(), 3), "/mkt-day; mean per-fill loss c", round(-100 * F.moF.mean(), 2))
print(Rz.to_string(index=False))
print(port[100][["rew", "cap", "ry", "rn"]].round(3)); print(port[250][["rew", "cap"]].round(2))
