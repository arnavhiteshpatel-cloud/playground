"""H2: after a public METAR shows the running daily max (LST day) has reached level M, markets whose
YES range lies entirely below (M - margin) are dead (NO certain, up to CLI-vs-METAR discrepancies),
and 'greater than X' with X+1 <= M - margin are certain YES. Do Kalshi quotes lag?

Quote used: the 60-min candle ending at the first top-of-hour >= obs_time + LAT (METARs at :51-:53 ->
quote ~7-9 min after the obs), worse of that candle's close and next candle's open.
Trade: buy NO at 1-bid on dead-NO markets (profit = bid - fee) ; buy YES at ask on certain-YES.
Only the first signal per market. Realized PnL uses Kalshi's actual result (captures CLI surprises).
Also (MAX variant) do the same for daily LOW series using the running minimum.
"""
from common import *
from pm.stats import bootstrap_ci

LAT = pd.Timedelta(minutes=int(sys.argv[1]) if len(sys.argv) > 1 else 3)
mk = load_markets()
cd = load_candles(60)
mk = mk[mk.ticker.isin(cd.ticker.unique())]
cidx = {t: g.set_index("ts").sort_index() for t, g in cd.groupby("ticker")}
ob = pd.read_parquet(D / "asos_obs.parquet").dropna(subset=["tmpf"])
ob["lst"] = ob.valid.dt.tz_localize(None) + pd.to_timedelta(ob.city.map(OFF), unit="h")
ob["date"] = ob.lst.dt.normalize()
ob = ob[np.isclose(ob.tmpf, ob.tmpf.round())]          # whole-F values (METAR T-group based)
ob = ob.sort_values("valid")
rows = []
for (city, date), O in ob.groupby(["city", "date"]):
    for kind in ["high", "low"]:
        M = mk[(mk.city == city) & (mk.date == date) & (mk.kind == kind)]
        if M.empty: continue
        run = O.tmpf.cummax() if kind == "high" else O.tmpf.cummin()
        for margin in [0, 1]:
            for r in M.itertuples():
                # first obs time where the market becomes decided
                if kind == "high":
                    dead = (r.hi < run - margin)              # YES range entirely below running max
                    sure = (r.lo <= run - margin) & (r.hi >= 900)  # 'greater' market already satisfied
                else:
                    dead = (r.lo > run + margin)              # YES range entirely above running min
                    sure = (r.hi >= run + margin) & (r.lo <= -900)
                for flag, side in [(dead, "no"), (sure, "yes")]:
                    if not flag.any(): continue
                    t_obs = O.valid[flag.values].iloc[0]
                    t_q = (t_obs + LAT).ceil("h")
                    ts = int(t_q.timestamp())
                    g = cidx.get(r.ticker)
                    if g is None: continue
                    if ts > g.index.max(): continue
                    if ts not in g.index:
                        continue
                    c0 = g.loc[ts]; nx = g.loc[ts + 3600] if ts + 3600 in g.index else None
                    bid = c0.bid_c if nx is None else min(c0.bid_c, nx.bid_o)
                    ask = c0.ask_c if nx is None else max(c0.ask_c, nx.ask_o)
                    # volume traded in the hour after the quote (capacity proxy)
                    v1 = nx.vol if nx is not None else 0.0
                    if side == "no":
                        px = 1 - bid; ok = bid > 0
                        pnl = (1 - r.y) - px - fee(px)
                    else:
                        px = ask; ok = ask < 1
                        pnl = r.y - px - fee(px)
                    rows.append(dict(city=city, date=date, kind=kind, margin=margin, ticker=r.ticker, side=side,
                                     t_obs=t_obs, t_quote=t_q, lst_hour=(t_obs + pd.Timedelta(hours=OFF[city])).hour,
                                     bid=bid, ask=ask, px=px, tradable=ok, pnl=pnl, y=r.y, vol_next_h=v1))
R = pd.DataFrame(rows)
R.to_parquet(D / "h2_signals.parquet", index=False)
print("signals", len(R))
for (kind, margin, side), G in R.groupby(["kind", "margin", "side"]):
    T = G[G.tradable]
    # require a minimum edge so we don't pay fees for 0.99 fills
    for minedge in [0.0, 0.02, 0.05]:
        TT = T[(1 - T.px - fee(T.px)) > minedge]
        if len(TT) == 0: continue
        ci = bootstrap_ci(TT.pnl.values)
        print(f"{kind} m={margin} {side} minedge={minedge}: signals={len(G)} tradable={len(T)} n={len(TT)} "
              f"mean_pnl={TT.pnl.mean():.4f} CI=({ci[0]:.4f},{ci[1]:.4f}) total={TT.pnl.sum():.2f} "
              f"losses={int((TT.pnl<0).sum())} worst={TT.pnl.min():.3f} med_px={TT.px.median():.3f} "
              f"med_vol_next_h={TT.vol_next_h.median():.0f} days={TT.date.nunique()}")
