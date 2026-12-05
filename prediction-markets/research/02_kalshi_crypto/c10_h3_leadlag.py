"""H3: does Kalshi's 15-min BTC price lag the underlying by seconds?
Uses Kalshi trade prints (ms timestamps, taker side) for a sample of markets + Binance 1s klines.
Ask proxy at time u = price of the first YES-taker print at/after u; bid proxy = first NO-taker
print's yes-price at/after u (both are prices someone actually paid at that moment).
Outputs: cross-correlation of 1s changes (Binance-implied fair value vs Kalshi mid proxy) and
a latency-aware lead-lag taker simulation with markouts.  Usage: python c10_h3_leadlag.py"""
import glob, json, numpy as np, pandas as pd
from scipy.stats import norm
from common import RAW, DER, SYM, ts, load_1s, kalshi_taker_fee

mk = pd.read_parquet(RAW / "markets_KXBTC15M.parquet").set_index("ticker")
t0, C, V = load_1s(SYM["KXBTC15M"])
lp = np.log(C); r = np.diff(lp, prepend=lp[0]); cq = np.concatenate([[0], np.cumsum(r * r)])
cs1 = np.concatenate([[0], np.cumsum(C)])
lgt = lambda p: np.log(np.clip(p, 1e-3, 1 - 1e-3) / (1 - np.clip(p, 1e-3, 1 - 1e-3)))

def per_market(f):
    tr = pd.read_parquet(f); tk = tr.ticker.iloc[0]; m = mk.loc[tk]
    o = int(m.open_time.timestamp()); c = o + 900; y = int(m.result == "yes")
    if c + 1 - t0 >= len(C): return None
    tr["ts"] = (tr.t - pd.Timestamp("1970-01-01", tz="UTC")).dt.total_seconds()
    tr = tr.sort_values("ts")
    bo = (cs1[o - t0] - cs1[o - 60 - t0]) / 60
    U = np.arange(o + 60, c - 60)                          # decision seconds (avoid first/last minute)
    sig2 = (cq[U - t0] - cq[U - 3600 - t0]) / 3600          # 1h realized per-second var (1s returns)
    def z_at(u):                                            # info = kline u-1 close (known at u)
        x = np.log(C[u - 1 - t0] / bo); return x / np.sqrt(sig2 * np.maximum(c - u - 40, 20))
    ya = tr[tr.taker_side == "yes"]; na = tr[tr.taker_side == "no"]
    def first_after(d, u):                                  # price of first print at/after u
        i = np.searchsorted(d.ts.values, u); i = np.minimum(i, len(d) - 1)
        p = d.yes_px.values[i]; dt = d.ts.values[i] - u
        return np.where(dt >= 0, p, np.nan), dt
    def last_before(d, u):
        i = np.searchsorted(d.ts.values, u) - 1
        return np.where(i >= 0, d.yes_px.values[np.maximum(i, 0)], np.nan)
    out = dict(ticker=tk, y=y, n_trades=len(tr))
    zU = z_at(U); fv = norm.cdf(zU)
    kmid = (last_before(ya, U) + last_before(na, U)) / 2
    # 1s changes and cross-correlation
    dfv = np.diff(lgt(fv)); dk = np.diff(lgt(kmid))
    ok = np.isfinite(dfv) & np.isfinite(dk)
    xc = {}
    for k in range(-5, 11):
        a_ = dfv[max(0, -k): len(dfv) - max(0, k)]; b_ = dk[max(0, k): len(dk) - max(0, -k)]
        g = np.isfinite(a_) & np.isfinite(b_) & (np.abs(b_) < 3)
        xc[k] = np.corrcoef(a_[g], b_[g])[0, 1]
    out["xcorr"] = xc
    # lead-lag taker simulation
    sims = []
    for D in (2, 5):
        for L in (0.15, 0.3, 0.5, 1.0):
            ref = (last_before(ya, U - D) + last_before(na, U - D)) / 2       # market mid D sec ago
            pstar = norm.cdf(norm.ppf(np.clip(ref, 1e-3, 1 - 1e-3)) + (zU - z_at(U - D)))
            ask, dta = first_after(ya, U + L); bid, dtb = first_after(na, U + L)
            fut = (last_before(ya, U + 60) + last_before(na, U + 60)) / 2      # mid 60s later
            fut10 = (last_before(ya, U + 10) + last_before(na, U + 10)) / 2
            sims.append(pd.DataFrame(dict(ticker=tk, u=U, D=D, L=L, y=y, pstar=pstar, ref=ref, ask=ask, bid=bid,
                                          dta=dta, dtb=dtb, fut60=fut, fut10=fut10)))
    out["sim"] = pd.concat(sims)
    return out

res = [x for x in (per_market(f) for f in sorted(glob.glob(str(RAW / "trades/*.parquet")))) if x]
print("markets", len(res), "trades", sum(x["n_trades"] for x in res))
XC = pd.DataFrame([x["xcorr"] for x in res])
print("cross-corr of 1s dlogit(BinanceFV) vs dlogit(Kalshi mid proxy) at lag k (Kalshi k sec later):")
print(XC.mean().round(3).to_string())
S = pd.concat([x["sim"] for x in res])
S = S[(S.dta < 5) & (S.dtb < 5)]                             # proxy quote must be fresh (<5s)
rows = []
for (D, L), d in S.groupby(["D", "L"]):
    for thr in (0.0, 0.01, 0.02, 0.04):
        fy = kalshi_taker_fee(d.ask.values); fn = kalshi_taker_fee(1 - d.bid.values)
        ey = d.pstar - d.ask - fy; en = d.bid - d.pstar - fn
        buy = ey > thr; sell = (en > thr) & ~buy
        # markouts vs Kalshi mid 10s/60s later (no exit cost) and hold-to-settlement PnL (fee incl.)
        mk10 = np.r_[(d.fut10 - d.ask)[buy], (d.bid - d.fut10)[sell]]
        mk60 = np.r_[(d.fut60 - d.ask)[buy], (d.bid - d.fut60)[sell]]
        settle = np.r_[(d.y - d.ask - fy)[buy], (d.bid - d.y - fn)[sell]]
        nmk = d.ticker[buy].nunique() + 0
        rows.append(dict(D=D, L=L, thr=thr, n_signals=len(settle), markets=pd.concat([d.ticker[buy], d.ticker[sell]]).nunique(),
                         markout10_gross=np.nanmean(mk10) if len(mk10) else np.nan,
                         markout60_gross=np.nanmean(mk60) if len(mk60) else np.nan,
                         avg_fee=np.r_[fy[buy], fn[sell]].mean() if len(settle) else np.nan,
                         settle_net=np.nanmean(settle) if len(settle) else np.nan))
R = pd.DataFrame(rows)
pd.set_option("display.width", 200)
print(R.round(4).to_string(index=False))
R.to_csv(DER / "h3_leadlag_sim.csv", index=False); XC.to_csv(DER / "h3_xcorr.csv", index=False)

# ---- Maker perspective: markouts of every taker print (maker gross PnL = -taker markout; this
# series has no maker fee).  Mid proxy = avg of latest YES-taker and NO-taker print prices.
mo = []
for f in sorted(glob.glob(str(RAW / "trades/*.parquet"))):
    tr = pd.read_parquet(f).copy(); tk = tr.ticker.iloc[0]
    if tk not in mk.index: continue
    m = mk.loc[tk]; y = int(m.result == "yes")
    tr["ts"] = (tr.t - pd.Timestamp("1970-01-01", tz="UTC")).dt.total_seconds(); tr = tr.sort_values("ts")
    ya = tr[tr.taker_side == "yes"]; na = tr[tr.taker_side == "no"]
    def lb(d, u):
        i = np.searchsorted(d.ts.values, u) - 1
        return np.where(i >= 0, d.yes_px.values[np.maximum(i, 0)], np.nan)
    sgn = np.where(tr.taker_side == "yes", 1, -1)
    out = dict(ticker=tk, side=tr.taker_side.values, px=tr.yes_px.values, n=tr.n.values,
               ttc=int(m.close_time.timestamp()) - tr.ts.values)
    for h in (1, 10, 60):
        fut = (lb(ya, tr.ts.values + h) + lb(na, tr.ts.values + h)) / 2
        out[f"mo{h}"] = sgn * (fut - tr.yes_px.values)        # taker markout (YES-price units)
    out["settle"] = sgn * (y - tr.yes_px.values)
    mo.append(pd.DataFrame(out))
MO = pd.concat(mo)
MO = MO[(MO.px > 0.02) & (MO.px < 0.98)]
w = MO.n
print("\nTaker markouts (contract-weighted, price 0.02-0.98), n prints", len(MO), "contracts", round(w.sum()))
for col in ("mo1", "mo10", "mo60", "settle"):
    g = MO.dropna(subset=[col])
    print(f"  {col}: all {np.average(g[col], weights=g.n):+.4f}  yes-takers {np.average(g[g.side=='yes'][col], weights=g[g.side=='yes'].n):+.4f}"
          f"  no-takers {np.average(g[g.side=='no'][col], weights=g[g.side=='no'].n):+.4f}")
pm_ = MO.groupby("ticker").apply(lambda d: np.average(d.settle, weights=d.n), include_groups=False)
print("  per-market contract-weighted taker settle PnL:", pm_.round(4).to_dict())
MO.groupby("ticker")[["mo10", "mo60"]].mean().to_csv(DER / "h3_taker_markouts_by_market.csv")
