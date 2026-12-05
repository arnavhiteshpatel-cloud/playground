"""H1: model-vs-market at fixed decision times, executable quotes from 60-min candles.
EVE = D-1 20:00 LST, MORN = D 09:00 LST. Quote = worse of (close of candle ending at decision
time, open of next candle). Buy YES at ask if p - ask - fee > theta; buy NO at (1-bid) if
(1-p) - (1-bid) - fee > theta. 1 contract per signal (scaled later). Settlement from Kalshi result.
Split: VALIDATION = events dated < 2026-11-05 ; TEST = events dated >= 2026-11-05.
"""
from common import *
from pm.stats import bootstrap_ci

mk = load_markets()
cd = load_candles(60)
cd = cd.sort_values(["ticker", "ts"])
mk = mk[mk.ticker.isin(cd.ticker.unique())]
preds = {(k, d): pd.read_parquet(D / f"pred_{k}_{d}.parquet") for k, d in [("high", "eve"), ("high", "morn"), ("low", "eve")]}

rows = []
cidx = {t: g.set_index("ts") for t, g in cd.groupby("ticker")}
for (kind, dec), P in preds.items():
    P = P.copy(); P["date"] = pd.to_datetime(P.date)
    Pi = P.set_index(["city", "date"])
    M = mk[mk.kind == kind]
    for r in M.itertuples():
        key = (r.city, r.date)
        if key not in Pi.index: continue
        pr = Pi.loc[key]
        if isinstance(pr, pd.DataFrame): pr = pr.iloc[0]
        lst_mid = r.date  # naive LST midnight of D
        t_dec = lst_mid + (pd.Timedelta(hours=-4) if dec == "eve" else pd.Timedelta(hours=9))
        ts = int((t_dec - pd.Timedelta(hours=OFF[r.city])).tz_localize("UTC").timestamp())
        g = cidx.get(r.ticker)
        if g is None or ts not in g.index: continue
        c0 = g.loc[ts]
        nxt = g.loc[ts + 3600] if (ts + 3600) in g.index else None
        ask = c0.ask_c if nxt is None else max(c0.ask_c, nxt.ask_o)
        bid = c0.bid_c if nxt is None else min(c0.bid_c, nxt.bid_o)
        if not (0 < ask < 1) and not (0 < bid < 1): continue
        p = prob_range(pr, r.lo, r.hi)
        # traded volume in the 3h after decision (capacity proxy)
        v3 = g.loc[ts:ts + 3 * 3600].vol.sum()
        rows.append(dict(kind=kind, dec=dec, city=r.city, series=r.series, date=r.date, ticker=r.ticker,
                         strike_type=r.strike_type, lo=r.lo, hi=r.hi, p=p, ask=ask, bid=bid, y=r.y,
                         vol_market=r.volume_fp, vol3h=v3, mu=pr.mu, sd=pr.sd))
R = pd.DataFrame(rows)
R.to_parquet(D / "h1_snapshots.parquet", index=False)
print("snapshots", len(R), R.groupby(["kind", "dec"]).size().to_dict())

# Calibration / skill comparison: market mid vs model
R["mid"] = np.where((R.bid > 0) & (R.ask < 1), (R.bid + R.ask) / 2, np.nan)
for (k, d), G in R.dropna(subset=["mid"]).groupby(["kind", "dec"]):
    bm = ((G.mid - G.y) ** 2).mean(); bp = ((G.p - G.y) ** 2).mean()
    print(f"{k} {d}: n={len(G)} Brier market-mid={bm:.4f} model={bp:.4f} spread_mean={(G.ask-G.bid).mean():.3f}")


def trades(R, theta, side_filter=None):
    T = []
    for r in R.itertuples():
        if 0 < r.ask < 1:
            e = r.p - r.ask - fee(r.ask)
            if e > theta: T.append((r, "yes", r.ask, e, (r.y - r.ask) - fee(r.ask)))
        if 0 < r.bid < 1:
            pn = 1 - r.bid
            e = (1 - r.p) - pn - fee(pn)
            if e > theta: T.append((r, "no", pn, e, ((1 - r.y) - pn) - fee(pn)))
    return pd.DataFrame([dict(kind=a.kind, dec=a.dec, city=a.city, date=a.date, ticker=a.ticker, side=s, price=px,
                              edge=e, pnl=pl, p=a.p, vol3h=a.vol3h) for a, s, px, e, pl in T])


def summ(T):
    if len(T) == 0: return dict(n=0)
    ci = bootstrap_ci(T.pnl.values)
    daily = T.groupby("date").pnl.sum()
    return dict(n=len(T), pnl_per_contract=round(T.pnl.mean(), 4), ci95=(round(ci[0], 4), round(ci[1], 4)),
                total=round(T.pnl.sum(), 2), win=round((T.pnl > 0).mean(), 3), avg_px=round(T.price.mean(), 3),
                days=T.date.nunique(), pct_days_pos=round((daily > 0).mean(), 2))

R["split"] = np.where(R.date < "2026-11-05", "val", "test")
res = []
for theta in [0.0, 0.03, 0.05, 0.10, 0.15]:
    for (k, d, sp), G in R.groupby(["kind", "dec", "split"]):
        T = trades(G, theta)
        s = summ(T); s.update(kind=k, dec=d, split=sp, theta=theta)
        res.append(s)
        if len(T):
            for side, TT in T.groupby("side"):
                s2 = summ(TT); s2.update(kind=k, dec=d, split=sp, theta=theta, side=side); res.append(s2)
out = pd.DataFrame(res)
pd.set_option("display.width", 250)
print(out.to_string())
out.to_csv(ROOT / "research/04_weather/h1_results.csv", index=False)
