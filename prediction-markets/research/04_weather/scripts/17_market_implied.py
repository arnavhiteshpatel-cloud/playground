"""Market-implied forecast skill: from decision-time ladder mids, compute the market's implied
median/mean CLI value and compare its MAE with the fresh-NBM model (same events)."""
from common import *
R = pd.read_parquet(D / "h1_fresh_snapshots.parquet")
mk = load_markets()[["ticker", "event_ticker", "lo", "hi"]]
R = R.merge(mk, on="ticker")
P = pd.read_parquet(D / "pred_fresh.parquet")
out = []
for (ev, dec), G in R.groupby(["event_ticker", "dec"]):
    if len(G) != 6: continue
    m = np.where((G.bid > 0) | (G.ask < 1), (G.bid.clip(0, 1) + G.ask.clip(0, 1)) / 2, 0)
    if m.sum() <= 0: continue
    w = m / m.sum()
    centers = np.where(G.lo < -900, G.hi - 1.0, np.where(G.hi > 900, G.lo + 1.0, (G.lo + G.hi) / 2))
    order = np.argsort(centers)
    cw = np.cumsum(w[order]); med = centers[order][np.searchsorted(cw, 0.5)]
    r0 = G.iloc[0]
    pr = P[(P.city == r0.city) & (P.date == r0.date) & (P.kind == r0.kind) & (P.dec == dec)]
    truth_bracket = G[G.y == 1]
    if truth_bracket.empty or pr.empty: continue
    out.append(dict(event=ev, dec=dec, kind=r0.kind, city=r0.city, date=r0.date, mkt_mean=(w * centers).sum(),
                    mkt_med=med, mkt_pmax=w.max(), model_mu=pr.mu.iloc[0], y=pr.y.iloc[0],
                    mkt_p_true=w[(G.y == 1).values].sum(),
                    model_p_true=truth_bracket.p.iloc[0]))
O = pd.DataFrame(out).dropna(subset=["y"])
O["mkt_err"] = (O.mkt_mean - O.y).abs(); O["mod_err"] = (O.model_mu - O.y).abs()
print(O.groupby(["kind", "dec"]).agg(n=("event", "size"), mkt_MAE=("mkt_err", "mean"), model_MAE=("mod_err", "mean"),
                                     mkt_p_true=("mkt_p_true", "mean"), model_p_true=("model_p_true", "mean"),
                                     mkt_logscore=("mkt_p_true", lambda x: np.log(np.clip(x, 0.01, 1)).mean()),
                                     model_logscore=("model_p_true", lambda x: np.log(np.clip(x, 0.01, 1)).mean())).round(3).to_string())
print(O.groupby(["city", "dec"]).agg(n=("event", "size"), mkt_MAE=("mkt_err", "mean"), model_MAE=("mod_err", "mean")).round(2).to_string())
O.to_csv(ROOT / "research/04_weather/market_implied_vs_model.csv", index=False)
