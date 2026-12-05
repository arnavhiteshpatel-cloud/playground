"""Portfolio-level monthly P&L Monte Carlo for PM-US LIP farming at $100..$5k, from audit inputs:
  out/rescore_markets.csv  (reward/day by market, q, placement mode, divisor -- independent scorer on team-09 books)
  out/fills_bbo.csv, out/fills_bbo_events.csv (fill frequency upper bound + empirical per-fill 24h markouts, 7d 1-min BBO)
Assumptions (each a knob, see AUDIT.md §5): placement mode B (no dust-joining); crypto up/down markets excluded (1-day
binary on spot: pure adverse selection) unless --with-updown; capital per market = 1.25*q (two resting buys ~ q, + inventory
buffer); divisor: per-event with prob P_EVENT else per-program (one draw per month); competition/persistence haircut
U(0.2,0.9) per month x per-market lognormal(0,0.5) noise; $1 minimum per market-day; Thursday maintenance 2h/168h;
uptime U(0.85,1.0); adverse selection = Poisson(fills/day*30*FILL_SCALE) fills x q x bootstrap(per-fill 24h markout).
Fills/day per market = clip(observed traded contracts/day / (2q), 0.2, BBO-level-clear upper bound); per-fill loss = bootstrap of
24h markouts from tight-spread (<=2c) non-crypto BBO events, minus SHIFT (stress: SHIFT=0.03 ~ Kalshi audit A k=0 mean).
Usage: python c10_portfolio_mc.py [P_EVENT=0.6] [FILL_SCALE=1.0] [SHIFT=0.0] [--with-updown]"""
import sys
from pathlib import Path
import numpy as np, pandas as pd
O = Path(__file__).parent / "out"
P_EVENT = float(sys.argv[1]) if len(sys.argv) > 1 and not sys.argv[1].startswith("-") else 0.6
FILL_SCALE = float(sys.argv[2]) if len(sys.argv) > 2 and not sys.argv[2].startswith("-") else 1.0
SHIFT = float(sys.argv[3]) if len(sys.argv) > 3 and not sys.argv[3].startswith("-") else 0.0
UPDOWN = "--with-updown" in sys.argv
r = pd.read_csv(O / "rescore_markets.csv"); r = r[r["mode"] == "B"]
if not UPDOWN: r = r[~r.slug.str.contains("updown")]
for a in sys.argv:
    if a.startswith("--exclude="): r = r[~r.slug.str.contains(a.split("=", 1)[1])]
fb = pd.read_csv(O / "fills_bbo.csv"); ev = pd.read_csv(O / "fills_bbo_events.csv")
fpd = fb.groupby("slug").fills_per_day.sum()
spread = fb.groupby("slug").spread_med.first()
vol = pd.read_csv(O / "volume_rate.csv", index_col=0).vol_per_day
pooled_fpd = fpd.median()
ev["spread"] = ev.slug.map(spread)
loss = ev[(ev.spread <= 0.02) & ~ev.slug.str.contains("updown|above-day")].mk24h.dropna().values - SHIFT
piv = r.pivot_table(index=["slug", "q"], columns="divisor", values="reward_per_day").reset_index()
piv["K"] = 1.25 * piv.q
ub = piv.slug.map(fpd).fillna(pooled_fpd)
piv["fpd"] = np.clip(piv.slug.map(vol).fillna(0) / (2 * piv.q), 0.2, np.maximum(ub, 0.2))
rng = np.random.default_rng(1)


def pick(C, col):
    """greedy by reward per $ of capital, one size per market, upgrades allowed"""
    best = {}
    opts = piv.assign(roc=piv[col] / piv.K).sort_values("roc", ascending=False)
    used = 0.0
    for o in opts.itertuples():
        if getattr(o, col) <= 0: continue
        cur = best.get(o.slug)
        add = o.K - (cur.K if cur is not None else 0)
        if cur is not None and o.q <= cur.q: continue
        if used + add <= C:
            best[o.slug] = o; used += add
    return pd.DataFrame([b._asdict() for b in best.values()])


res = []
for C in (100, 250, 500, 1000, 2000, 5000):
    ports = {c: pick(C, c) for c in ("n_event", "n_prog")}
    sims = []
    for _ in range(5000):
        div = "n_event" if rng.random() < P_EVENT else "n_prog"
        P = ports[div]
        if not len(P): sims.append(0.0); continue
        h = rng.uniform(0.2, 0.9) * rng.uniform(0.85, 1.0) * (1 - 2 / 168)
        day = P[div].values * h * rng.lognormal(-0.125, 0.5, len(P))
        rew = np.where(day >= 1.0, day, 0.0).sum() * 30
        nf = rng.poisson(P.fpd.values * 30 * FILL_SCALE)
        as_cost = sum(q * rng.choice(loss, k).sum() for q, k in zip(P.q.values, nf) if k)
        sims.append(rew + as_cost)
    s = np.array(sims)
    pe, pp = ports["n_event"], ports["n_prog"]
    res.append(dict(capital=C, n_mkts_event=len(pe), n_mkts_prog=len(pp),
                    static_gross_month_event=round(pe.n_event.sum() * 30 if len(pe) else 0, 0),
                    static_gross_month_prog=round(pp.n_prog.sum() * 30 if len(pp) else 0, 0),
                    mean=round(s.mean(), 0), p10=round(np.quantile(s, .1), 0), p50=round(np.median(s), 0), p90=round(np.quantile(s, .9), 0),
                    P_ge_100=round((s >= 100).mean(), 2), P_lt_0=round((s < 0).mean(), 2)))
pd.set_option("display.width", 250)
print(f"P_EVENT={P_EVENT} FILL_SCALE={FILL_SCALE} SHIFT={SHIFT} updown={UPDOWN} | per-fill 24h markout mean={loss.mean():.4f} n={len(loss)} | pooled fills/day={pooled_fpd:.2f}")
print(pd.DataFrame(res).to_string(index=False))

if "--show" in sys.argv:
    for C in (100, 250, 1000, 5000):
        for c in ("n_event", "n_prog"):
            P = pick(C, c)
            print(f"\n== C={C} {c}"); print(P[["slug", "q", "K", c, "fpd"]].round(2).to_string(index=False))
