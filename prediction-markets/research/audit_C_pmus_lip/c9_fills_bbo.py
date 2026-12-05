"""Fill frequency and markouts for a passive quote at the YES best bid and YES best ask, from 7 days of 1-minute BBO
(price-history; longPrice = best ask, shortPrice = 1 - best bid). Model per side:
  * rest at the current best each minute; a fill is assumed whenever the next minute's best bid is below our bid (our level
    cleared -- an UPPER bound on fill frequency, since cancels also clear levels) or the ask crosses down to our bid;
  * after a fill that side pauses 15 min (re-quote), at most 1 fill per 15 min per side;
  * markout per contract = mid(t+H) - fill price for bids (fill price - mid for asks), H = 60 min and 24 h (or series end).
Output: out/fills_bbo.csv (per market) and printed summary."""
import sys
from pathlib import Path
import numpy as np, pandas as pd
ROOT = Path(__file__).resolve().parents[2]
d = pd.read_parquet(ROOT / "data/raw/audit_C_pmus_lip/bbo_1m.parquet")
d["bid"] = (1 - d.shortPrice).round(4); d["ask"] = d.longPrice.round(4)
rows, allf = [], []
for s, g in d.groupby("slug"):
    g = g[(g.bid > 0) & (g.ask < 1) & (g.ask > g.bid)].sort_values("timestamp")
    if len(g) < 120: continue
    t = g.timestamp.values; b = g.bid.values; a = g.ask.values; mid = (a + b) / 2
    days = (t[-1] - t[0]) / 86400
    for side in ("bid", "ask"):
        next_ok = 0; fills = []
        for i in range(len(t) - 1):
            if t[i] < next_ok: continue
            if side == "bid": hit = b[i + 1] < b[i] - 1e-9 or a[i + 1] <= b[i] + 1e-9; px = b[i]
            else: hit = a[i + 1] > a[i] + 1e-9 or b[i + 1] >= a[i] - 1e-9; px = a[i]
            if hit:
                j60 = min(np.searchsorted(t, t[i] + 3600), len(t) - 1); j24 = min(np.searchsorted(t, t[i] + 86400), len(t) - 1)
                sgn = 1 if side == "bid" else -1
                fills.append((t[i], sgn * (mid[j60] - px), sgn * (mid[j24] - px), sgn * (mid[-1] - px)))
                next_ok = t[i] + 900
        f = np.array(fills) if fills else np.zeros((0, 4))
        rows.append(dict(slug=s, side=side, days=days, n_fills=len(f), fills_per_day=len(f) / days if days else np.nan,
                         mk60=f[:, 1].mean() if len(f) else np.nan, mk24h=f[:, 2].mean() if len(f) else np.nan,
                         mk_end=f[:, 3].mean() if len(f) else np.nan, p10_24h=np.quantile(f[:, 2], .1) if len(f) else np.nan,
                         spread_med=np.median(a - b), mid_range=mid.max() - mid.min()))
        allf += [dict(slug=s, side=side, mk60=x[1], mk24h=x[2], mk_end=x[3]) for x in fills]
r = pd.DataFrame(rows); r.to_csv(Path(__file__).parent / "out/fills_bbo.csv", index=False)
F = pd.DataFrame(allf); F.to_csv(Path(__file__).parent / "out/fills_bbo_events.csv", index=False)
pd.set_option("display.width", 220); pd.set_option("display.max_rows", 200)
m = r.groupby("slug").agg(days=("days", "first"), fills_day=("fills_per_day", "sum"), mk60=("mk60", "mean"), mk24h=("mk24h", "mean"), spread=("spread_med", "first"), rng=("mid_range", "first"))
m["AS_cost_day_q200_24h"] = -m.fills_day * m.mk24h * 200
print(m.sort_values("fills_day", ascending=False).round(4).to_string())
rng = np.random.default_rng(0)
for h in ("mk60", "mk24h", "mk_end"):
    x = F[h].dropna().values
    bs = [rng.choice(x, len(x)).mean() for _ in range(2000)]
    print(f"{h}: n={len(x)} mean={x.mean():.4f} CI95=({np.quantile(bs,.025):.4f},{np.quantile(bs,.975):.4f}) median={np.median(x):.4f} p10={np.quantile(x,.1):.4f} share<-0.10={np.mean(x<-0.10):.3f}")
