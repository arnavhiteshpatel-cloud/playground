"""Audit B, claim (2) fill realism: for a random sample of markets where the favourite rule triggered (live tier,
close >= 2026-10-05), pull the actual trade prints in the 60 s after the decision minute.
(i) was there any YES-taker print at <= our assumed fill price (evidence the ask was liftable)?
(ii) PnL of ACTUAL YES-taker prints at 0.95-0.98 in those windows (real fills, count-weighted and per print),
     net of fees, vs our candle-based PnL on the same markets (adverse-selection check).
Max 5 pages (5,000 prints) per 60 s window to bound requests. Public trades endpoint via pm.kalshi (cache=True: settled markets are immutable)."""
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import numpy as np, pandas as pd
import pm.kalshi as k

OUT = ROOT / "data/raw/audit_B_tail_rules"
N = int(sys.argv[1]) if len(sys.argv) > 1 else 300


def fee(p):
    return np.ceil(np.round(0.07 * p * (1 - p) / 1e-4, 9)) * 1e-4


t = pd.read_parquet(OUT / "crypto_fav_trades_all.parquet")
t = t[t.close_time >= "2026-10-06"]
s = pd.concat([g.sample(min(len(g), N // 4), random_state=11) for _, g in t.groupby("series")])
rows = []
for r in s.itertuples():
    tau = int(r.o + 60 * r.m)
    try:
        tr = list(k.trades(ticker=r.ticker, min_ts=tau, max_ts=tau + 60, historical=False, cache=True, max_pages=5))
        trunc = len(tr) >= 5000
    except Exception as ex:
        print("ERR", r.ticker, ex, flush=True); continue
    for x in tr:
        rows.append(dict(ticker=r.ticker, series=r.series, px_rule=r.px, y=r.y, rule_pnl=r.pnl, trunc=trunc,
                         yes_px=float(x.get("yes_price_dollars") or 0), n=float(x.get("count_fp") or 0),
                         taker=x.get("taker_side")))
    if not tr:
        rows.append(dict(ticker=r.ticker, series=r.series, px_rule=r.px, y=r.y, rule_pnl=r.pnl, trunc=False, yes_px=np.nan, n=0, taker=None))
d = pd.DataFrame(rows)
print("windows truncated at 5,000 prints:", d.groupby("ticker").trunc.first().mean())
d.to_parquet(OUT / "crypto_fill_check_prints.parquet")
m = d.groupby("ticker").apply(lambda g: pd.Series({
    "series": g.series.iloc[0], "y": g.y.iloc[0], "rule_pnl": g.rule_pnl.iloc[0],
    "fillable": ((g.taker == "yes") & (g.yes_px <= g.px_rule + 1e-9)).any(),
    "yes_taker_ctr_le_px": g[(g.taker == "yes") & (g.yes_px <= g.px_rule + 1e-9)].n.sum()}))
print(f"markets sampled {len(m)}; with a YES-taker print <= assumed fill within 60s: {m.fillable.mean():.1%}")
print("  median contracts printed at <= assumed fill:", m.yes_taker_ctr_le_px.median(), " by series:",
      m.groupby("series").yes_taker_ctr_le_px.median().to_dict())
print(f"  rule PnL on sample: all {m.rule_pnl.mean()*100:+.2f}c (n={len(m)}); fillable {m[m.fillable].rule_pnl.mean()*100:+.2f}c "
      f"(n={m.fillable.sum()}); not fillable {m[~m.fillable].rule_pnl.mean()*100:+.2f}c (n={(~m.fillable).sum()})")
y = d[(d.taker == "yes") & (d.yes_px > 0.95) & (d.yes_px <= 0.98)].copy()
y["pnl"] = y.y - y.yes_px - fee(y.yes_px)
gm = y.groupby("ticker").pnl.mean()
print(f"actual YES-taker prints at (0.95,0.98] in those windows: prints={len(y)} markets={y.ticker.nunique()}; "
      f"per-market-mean pnl {gm.mean()*100:+.2f}c; count-weighted {np.average(y.pnl, weights=y.n)*100:+.2f}c; avg px {y.yes_px.mean():.4f}")
rng = np.random.default_rng(0); bs = [gm.values[rng.integers(0, len(gm), len(gm))].mean() for _ in range(3000)]
print("  market-cluster CI95 (c):", np.round(np.percentile(bs, [2.5, 97.5]) * 100, 2))
