"""Competition / equilibrium diagnostics per market from the shadow books (no hypothetical order):
incumbents' DF-weighted scored size S per side, reward rate per side R (both divisors), incumbent yield R/(S*price)
per $ per day, dust-at-best frequency, and the marginal reward of a newcomer's q. Output: out/competition.csv"""
import json, sys
from pathlib import Path
import numpy as np, pandas as pd
sys.path.insert(0, str(Path(__file__).parent))
import c6_rescore as C
from lipscore_pmus import walk_side

b, pr, em, meta = C.load(); pr = C.add_event_divisor(pr, em)
out = []
for slug, g in b.groupby("slug"):
    rows = pr[pr.slug == slug]
    if not len(rows) or slug not in meta.index: continue
    m = meta.loc[slug]; tick = float(m.tick or 0.01)
    created = pd.Timestamp(m.createdAt).timestamp() if isinstance(m.createdAt, str) else None
    acc = []
    for r in g.iloc[::5].itertuples():
        bids = sorted([tuple(x) for x in json.loads(r.bids)], key=lambda x: -x[0]); asks = sorted([tuple(x) for x in json.loads(r.offers)], key=lambda x: x[0])
        if not bids or not asks: continue
        for _, row in rows.iterrows():
            ok, L = C.window(row, r.ts, created)
            if not (ok and L): continue
            T, D = float(row.targetSize), float(row.discountFactor)
            wb = walk_side(bids, True, T, D, tick); wa = walk_side(asks, False, T, D, tick)
            for side, w, px in (("bid", wb, bids[0][0]), ("ask", wa, 1 - asks[0][0])):
                for div in ("n_prog", "n_event"):
                    R = float(row.rewardPool) / float(row[div]) / 2 / L * 86400
                    acc.append(dict(side=side, div=div, R=R, S=w["total"] if w["reached"] else np.nan, reached=w["reached"],
                                    px=px, dust=(bids[0][1] if side == "bid" else asks[0][1]) < 1, target=T, df=D, period=row.period))
    if not acc: continue
    a = pd.DataFrame(acc)
    for (side, div), x in a.groupby(["side", "div"]):
        S = x.S.median(); px = x.px.median(); R = x.R.mean()
        out.append(dict(slug=slug, category=rows.category.iloc[0], side=side, div=div, R_day=R, S_med=S, target=x.target.iloc[0], df=x.df.iloc[0],
                        reach_frac=x.reached.mean(), px=px, dust_frac=x.dust.mean(),
                        incumbent_yield_pct_day=100 * R / (S * px) if S and S > 0 and px > 0 else np.nan,
                        newcomer200_day=R * 200 / (S + 200) if S == S else 0.0))
df = pd.DataFrame(out); df.to_csv(Path(__file__).parent / "out/competition.csv", index=False)
pd.set_option("display.width", 250); pd.set_option("display.max_rows", 200)
e = df[df["div"] == "n_event"]
print(e.groupby("category")[["R_day", "S_med", "incumbent_yield_pct_day", "dust_frac", "reach_frac"]].median().round(3))
print("\nincumbent yield %/day quantiles (event div):", e.incumbent_yield_pct_day.quantile([.1, .25, .5, .75, .9]).round(3).to_dict())
print("incumbent yield %/day quantiles (prog div):", df[df['div'] == 'n_prog'].incumbent_yield_pct_day.quantile([.1, .25, .5, .75, .9]).round(3).to_dict())
print(e.sort_values("incumbent_yield_pct_day", ascending=False).head(25).round(3).to_string())
