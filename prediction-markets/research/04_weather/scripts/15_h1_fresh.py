"""H1 with the FRESHEST forecast available at decision time (NBM single runs) + obs-so-far.
  EVE  (D-1 20:00 LST): fc = max NBM(run D-1 21Z) over LST hours 0..23 of D   [low: min]
  MORN (D 09:00 LST):   fc = max( NBM(run D 12Z) over LST hours 9..23 of D, max METAR obs LST 0..08:59 of D )
         (METARs before 09:00 LST are public before the decision)
Walk-forward predictive distribution (no look-ahead; truth for day d is used only for days < D-1):
  mu = fc + b_city,  b_city = shrunk mean of the city's residuals (y - fc) over the trailing 45 days
       (shrink n/(n+10) toward the pooled trailing mean)
  eps ~ pooled trailing-60-day residuals (all cities) of (y - mu), Gaussian-kernel smoothed (bw 0.6F)
Then: model-vs-market comparison and trading rule at the decision-time quotes.
"""
from common import *
from scipy.stats import norm
from pm.stats import bootstrap_ci

sr = pd.read_parquet(D / "single_runs_nbm.parquet")
sr["off"] = sr.city.map(OFF)
sr["lst"] = sr.time + pd.to_timedelta(sr.off, unit="h")
sr["ldate"] = sr.lst.dt.normalize(); sr["hr"] = sr.lst.dt.hour
sr = sr[sr.ldate == sr.date]
obs = pd.concat([pd.read_parquet(p) for p in [D / "asos_obs_sep.parquet", D / "asos_obs.parquet"] if p.exists()]).dropna(subset=["tmpf"])
obs = obs.drop_duplicates(["city", "valid"])
obs["lst"] = obs.valid.dt.tz_localize(None) + pd.to_timedelta(obs.city.map(OFF), unit="h")
obs["date"] = obs.lst.dt.normalize(); obs["hr"] = obs.lst.dt.hour
cli = pd.read_parquet(D / "cli.parquet"); cli["date"] = pd.to_datetime(cli.date)

fe = []
for (city, date, dec), G in sr.groupby(["city", "date", "dec"]):
    if dec == "eve":
        if G.t2m.notna().sum() < 22: continue
        fe.append(dict(city=city, date=date, dec=dec, fc_high=G.t2m.max(), fc_low=G.t2m.min()))
    else:
        H = G[G.hr >= 9]
        if H.t2m.notna().sum() < 13: continue
        O = obs[(obs.city == city) & (obs.date == date) & (obs.hr < 9)]
        om = O.tmpf.max() if len(O) else np.nan
        fe.append(dict(city=city, date=date, dec=dec, fc_high=np.nanmax([H.t2m.max(), om]),
                       fc_low=np.nanmin([H.t2m.min(), O.tmpf.min() if len(O) else np.nan]), obs_max_am=om))
FE = pd.DataFrame(fe).merge(cli[["city", "date", "high", "low"]], on=["city", "date"], how="left")

preds = []
BW = 0.6
for kind in ["high", "low"]:
    for dec in ["eve", "morn"]:
        if kind == "low" and dec == "morn": continue   # low usually already observed by 09 LST
        X = FE[FE.dec == dec].copy(); X["fc"] = X[f"fc_{kind}"]; X["y"] = X[kind]
        X["r0"] = X.y - X.fc
        for date in sorted(X.date.unique()):
            tr = X[(X.date < date - pd.Timedelta(days=1)) & (X.date >= date - pd.Timedelta(days=60))].dropna(subset=["r0"])
            if len(tr) < 200: continue
            pooled = tr.r0.mean()
            te = X[X.date == date]
            # compute shrunk city bias and residuals of the bias-corrected forecast on the training window
            tr45 = tr[tr.date >= date - pd.Timedelta(days=45)]
            cb = tr45.groupby("city").r0.agg(["mean", "count"])
            bias = lambda c: (cb.loc[c, "mean"] * cb.loc[c, "count"] + pooled * 10) / (cb.loc[c, "count"] + 10) if c in cb.index else pooled
            res = (tr.r0 - tr.city.map(bias)).values
            for r in te.itertuples():
                if np.isnan(r.fc): continue
                mu = r.fc + bias(r.city)
                ks = np.arange(int(mu - 25), int(mu + 25) + 1)
                cdf = norm.cdf((ks[:, None] + 0.5 - mu - res[None, :]) / BW).mean(axis=1)
                preds.append(dict(city=r.city, date=r.date, kind=kind, dec=dec, mu=mu, sd=res.std(), k0=int(ks[0]),
                                  cdf=json.dumps(np.round(cdf, 6).tolist()), y=r.y))
P = pd.DataFrame(preds)
P.to_parquet(D / "pred_fresh.parquet", index=False)
for (k, d), G in P.dropna(subset=["y"]).groupby(["kind", "dec"]):
    print(f"fresh model {k} {d}: n={len(G)} MAE={np.abs(G.y-G.mu).mean():.2f} bias={(G.y-G.mu).mean():.2f} sd={G.sd.mean():.2f}")

# ---- market comparison at decision time ----
mk = load_markets(); cd = load_candles(60)
mk = mk[mk.ticker.isin(cd.ticker.unique())]
cidx = {t: g.set_index("ts") for t, g in cd.groupby("ticker")}
Pi = P.set_index(["city", "date", "kind", "dec"])
rows = []
for r in mk.itertuples():
    for dec in ["eve", "morn"]:
        key = (r.city, r.date, r.kind, dec)
        if key not in Pi.index: continue
        pr = Pi.loc[key]
        t_dec = r.date + (pd.Timedelta(hours=-4) if dec == "eve" else pd.Timedelta(hours=9))
        ts = int((t_dec - pd.Timedelta(hours=OFF[r.city])).tz_localize("UTC").timestamp())
        g = cidx.get(r.ticker)
        if g is None or ts not in g.index: continue
        c0 = g.loc[ts]; nx = g.loc[ts + 3600] if ts + 3600 in g.index else None
        ask = c0.ask_c if nx is None else max(c0.ask_c, nx.ask_o)
        bid = c0.bid_c if nx is None else min(c0.bid_c, nx.bid_o)
        rows.append(dict(kind=r.kind, dec=dec, city=r.city, series=r.series, date=r.date, ticker=r.ticker,
                         p=prob_range(pr, r.lo, r.hi), ask=ask, bid=bid, y=r.y, vol3h=g.loc[ts:ts + 3 * 3600].vol.sum()))
R = pd.DataFrame(rows)
R["mid"] = np.where((R.bid > 0) & (R.ask < 1), (R.bid + R.ask) / 2, np.nan)
R["split"] = np.where(R.date < "2026-11-05", "val", "test")
R.to_parquet(D / "h1_fresh_snapshots.parquet", index=False)
print("\nBrier (markets with two-sided quotes):")
for (k, d, sp), G in R.dropna(subset=["mid"]).groupby(["kind", "dec", "split"]):
    print(f"  {k} {d} {sp}: n={len(G)} market_mid={((G.mid-G.y)**2).mean():.4f} model={((G.p-G.y)**2).mean():.4f} "
          f"blend50={(((G.p+G.mid)/2-G.y)**2).mean():.4f}")

res = []
for theta in [0.0, 0.03, 0.05, 0.10, 0.15, 0.20]:
    for (k, d, sp), G in R.groupby(["kind", "dec", "split"]):
        T = []
        for r in G.itertuples():
            if 0 < r.ask < 1 and r.p - r.ask - fee(r.ask) > theta:
                T.append(("yes", r.ask, r.y - r.ask - fee(r.ask), r.date, r.series))
            if 0 < r.bid < 1 and (1 - r.p) - (1 - r.bid) - fee(1 - r.bid) > theta:
                T.append(("no", 1 - r.bid, (1 - r.y) - (1 - r.bid) - fee(1 - r.bid), r.date, r.series))
        if not T: continue
        T = pd.DataFrame(T, columns=["side", "px", "pnl", "date", "series"])
        ci = bootstrap_ci(T.pnl.values)
        res.append(dict(kind=k, dec=d, split=sp, theta=theta, n=len(T), mean=round(T.pnl.mean(), 4),
                        ci_lo=round(ci[0], 4), ci_hi=round(ci[1], 4), total=round(T.pnl.sum(), 2),
                        win=round((T.pnl > 0).mean(), 3), avg_px=round(T.px.mean(), 3), n_series=T.series.nunique()))
out = pd.DataFrame(res)
pd.set_option("display.width", 250)
print(out.to_string())
out.to_csv(ROOT / "research/04_weather/h1_fresh_results.csv", index=False)
