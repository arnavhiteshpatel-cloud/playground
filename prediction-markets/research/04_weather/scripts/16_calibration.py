"""Market calibration at decision times (EVE/MORN snapshots built by 15_h1_fresh.py):
realized YES frequency by price bucket, and naive rules (buy YES / buy NO by price bucket)
at executable quotes after fees. Tests for favorite-longshot bias without any weather model."""
from common import *
from pm.stats import bootstrap_ci
R = pd.read_parquet(D / "h1_fresh_snapshots.parquet")
R = R[(R.bid > 0) & (R.ask < 1)]
R["mid"] = (R.bid + R.ask) / 2
bins = [0, 0.05, 0.10, 0.2, 0.35, 0.5, 0.65, 0.8, 0.9, 0.95, 1.0]
R["b"] = pd.cut(R.mid, bins)
rows = []
for (dec, b), G in R.groupby(["dec", "b"], observed=True):
    yes_pnl = G.y - G.ask - fee(G.ask)
    no_pnl = (1 - G.y) - (1 - G.bid) - fee(1 - G.bid)
    rows.append(dict(dec=dec, bucket=str(b), n=len(G), mid=G.mid.mean().round(3), freq=G.y.mean().round(3),
                     buy_yes=yes_pnl.mean().round(4), buy_yes_ci=tuple(np.round(bootstrap_ci(yes_pnl.values), 3)),
                     buy_no=no_pnl.mean().round(4), buy_no_ci=tuple(np.round(bootstrap_ci(no_pnl.values), 3))))
out = pd.DataFrame(rows)
pd.set_option("display.width", 250)
print(out.to_string())
out.to_csv(ROOT / "research/04_weather/calibration_by_bucket.csv", index=False)
