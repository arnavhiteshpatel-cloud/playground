"""Part B: does a simple public-data nowcast of tomorrow's AAA US regular gas price beat the
KXAAAGASD ('US gas price above X tomorrow') market after fees?

Timeline for event D (AAA value published on the morning of day D):
  * market opens ~13:00 UTC on D-1 (AAA value for D-1 already published / event D-1 settled ~12:05 UTC),
    closes 04:59 UTC on D.
  * decision hour H (UTC, on D-1, default 21:00 UTC = 4-5pm ET). Prices = hourly-candle state at H
    (conservative: ask=max(open,close), bid=min(open,close) of the candle ending at H, else last close).
  * features use AAA values <= D-1 and NY-Harbor gasoline spot (FRED DGASNYH) <= D-2 (lag 2 business
    days to be safe about publication timing; spot is observable in real time via RBOB futures but we do
    not use same-day values).
Model (walk-forward, refit every day on all PRIOR days, min 45 days of history):
  dA_D = b0 + b1 dA_{D-1} + b2 dA_{D-2} + b3 mean(dA_{D-7..D-1}) + b4 dW_{5d} + b5 dW_{10d} + b6 gap + e
  gap = A_{D-1} - W_{lag} - rolling 60-day mean of (A - W)
  P(A_D > X) = 1 - T_nu((X - A_hat)/s), s = std of last 60 residuals, Student-t nu=4 (variant: Normal).
Trading rule: buy YES if p - ask - fee > theta; buy NO if (1-p) - (1-bid) - fee > theta; 1 contract
per signal, at most one side per market. theta chosen on VALIDATION period only.
Splits (by event date): train-only (model warm-up) < 2026-07-01; validation 2026-07-01..2026-08-31;
TEST 2026-09-01..2026-12-04 (touched once with the frozen theta/hour/variant).
"""
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import numpy as np, pandas as pd
from scipy import stats
from pm.stats import bootstrap_ci, summarize_trades
from pm.fees_verified import kalshi_fee

RAW = ROOT / "data/raw/05_econ_structural"
OUTD = ROOT / "research/05_econ_structural/out"; OUTD.mkdir(exist_ok=True)
mk = pd.read_parquet(RAW / "mk_KXAAAGASD.parquet")
mk = mk[mk.ticker.str.startswith("KXAAAGASD-")].copy()
mk["xv"] = pd.to_numeric(mk.expiration_value, errors="coerce")
mk["date"] = pd.to_datetime(mk.event_ticker.str.slice(10, 17), format="%y%b%d")
cd = pd.read_parquet(RAW / "cd_KXAAAGASD_p60.parquet")

# ---------------- AAA daily series and wholesale -----------------
A = mk.groupby("date").xv.first().sort_index()
A = A.asfreq("D")  # gaps stay NaN
W = pd.read_parquet(RAW / "fred_DGASNYH.parquet")
W["date"] = pd.to_datetime(W.date); W = W.set_index("date").value.dropna()
Wd = W.reindex(pd.date_range(W.index.min(), A.index.max() + pd.Timedelta(days=1))).ffill()


def features(D):
    p = D - pd.Timedelta(days=1)
    a = A.loc[:p].dropna()
    if len(a) < 10 or a.index[-1] != p: return None
    da = a.diff()
    w_lag = Wd.loc[:D - pd.Timedelta(days=2)]
    if len(w_lag) < 25: return None
    w = w_lag.iloc[-1]
    gapser = (A - Wd.shift(2).reindex(A.index)).loc[:p].dropna()
    gap = (a.iloc[-1] - w) - gapser.iloc[-60:].mean()
    return {"a_prev": a.iloc[-1], "da1": da.iloc[-1], "da2": da.iloc[-2], "da7": da.iloc[-7:].mean(),
            "dw5": w - w_lag.iloc[-6], "dw10": w - w_lag.iloc[-11], "gap": gap}


dates = A.dropna().index
F = []
for D in dates:
    f = features(D)
    if f: F.append({"date": D, "y": A.loc[D] - f["a_prev"], **f})
F = pd.DataFrame(F).set_index("date")
XCOLS = ["da1", "da2", "da7", "dw5", "dw10", "gap"]
preds = []
for D in F.index:
    tr = F.loc[:D - pd.Timedelta(days=1)]
    if len(tr) < 45: continue
    X = np.c_[np.ones(len(tr)), tr[XCOLS].values]; beta, *_ = np.linalg.lstsq(X, tr.y.values, rcond=None)
    res = tr.y.values - X @ beta
    s = res[-60:].std(ddof=len(XCOLS) + 1 if len(res[-60:]) > 20 else 1)
    xr = np.r_[1, F.loc[D, XCOLS].values]
    preds.append({"date": D, "mu": F.loc[D, "a_prev"] + xr @ beta, "s": s, "a_prev": F.loc[D, "a_prev"],
                  "y_true": A.loc[D], "rw_s": tr.y.iloc[-60:].std()})
P = pd.DataFrame(preds).set_index("date")
P["err_model"] = P.y_true - P.mu; P["err_rw"] = P.y_true - P.a_prev
print("forecast RMSE (cents): model %.2f  random-walk %.2f  n=%d" % (
    100 * np.sqrt((P.err_model ** 2).mean()), 100 * np.sqrt((P.err_rw ** 2).mean()), len(P)))


# ---------------- market prices at decision hour -----------------
def market_state(hour):
    rows = []
    cdg = dict(tuple(cd.groupby("ticker")))
    for r in mk.itertuples():
        if r.date not in P.index: continue
        dec = pd.Timestamp(r.date - pd.Timedelta(days=1)).tz_localize("UTC") + pd.Timedelta(hours=hour)
        if hour < 12: dec += pd.Timedelta(days=1)  # e.g. 03:00 UTC belongs to the evening of D-1 (ET)
        ts = dec.timestamp()
        c = cdg.get(r.ticker)
        if c is None: continue
        c = c[c.ts <= ts].sort_values("ts")
        if not len(c): continue
        last = c.iloc[-1]
        if last.ts == ts // 3600 * 3600:
            bid = np.nanmin([last.bid_o, last.bid_c]); ask = np.nanmax([last.ask_o, last.ask_c])
        else:
            bid, ask = last.bid_c, last.ask_c
        if not np.isfinite(bid) or bid <= 0: bid = 0.0
        if not np.isfinite(ask) or ask <= 0 or ask >= 1: ask = 1.0
        rows.append({"date": r.date, "ticker": r.ticker, "X": r.floor_strike, "bid": bid, "ask": ask,
                     "yes": 1.0 if r.result == "yes" else 0.0, "vol": r.volume_fp})
    return pd.DataFrame(rows, columns=["date", "ticker", "X", "bid", "ask", "yes", "vol"])


def prob(m, dist):
    z = (m.X - m.mu) / m.s
    return 1 - (stats.t.cdf(z * np.sqrt(4 / 2), 4) if dist == "t" else stats.norm.cdf(z))  # t scaled to unit var


def trades(m, theta):
    out = []
    for r in m.itertuples():
        fy = kalshi_fee(r.ask, 1) if r.ask < 1 else 9
        fn = kalshi_fee(1 - r.bid, 1) if r.bid > 0 else 9
        ev_yes = r.p - r.ask - fy; ev_no = (1 - r.p) - (1 - r.bid) - fn
        if ev_yes > theta and ev_yes >= ev_no:
            out.append({"date": r.date, "ticker": r.ticker, "side": "yes", "px": r.ask, "edge": ev_yes,
                        "pnl": r.yes - r.ask - fy})
        elif ev_no > theta:
            out.append({"date": r.date, "ticker": r.ticker, "side": "no", "px": 1 - r.bid, "edge": ev_no,
                        "pnl": (1 - r.yes) - (1 - r.bid) - fn})
    return pd.DataFrame(out)


VAL = (pd.Timestamp("2026-07-01"), pd.Timestamp("2026-08-31"))
TEST = (pd.Timestamp("2026-09-01"), pd.Timestamp("2026-12-04"))
grid = []
store = {}
for hour in [15, 21, 3]:
    ms = market_state(hour).merge(P[["mu", "s"]], left_on="date", right_index=True)
    ms = ms[(ms.ask < 1) | (ms.bid > 0)]
    store[hour] = ms
    for dist in ["t", "norm"]:
        ms["p"] = prob(ms, dist)
        v = ms[(ms.date >= VAL[0]) & (ms.date <= VAL[1])]
        # calibration / Brier on validation: model vs market mid
        mid = (v.bid + v.ask) / 2
        for theta in [0.0, 0.02, 0.05, 0.10]:
            t = trades(v, theta)
            grid.append({"hour": hour, "dist": dist, "theta": theta, "n": len(t),
                         "pnl": t.pnl.sum() if len(t) else 0, "mean": t.pnl.mean() if len(t) else np.nan,
                         "brier_model": ((v.p - v.yes) ** 2).mean(), "brier_mid": ((mid - v.yes) ** 2).mean(),
                         "n_mk": len(v)})
G = pd.DataFrame(grid); print("VALIDATION grid (%d variants)" % len(G)); print(G.round(4).to_string())
G.to_csv(OUTD / "gas_validation_grid.csv", index=False)
best = G[G.n >= 30].sort_values("pnl", ascending=False).iloc[0]
print("chosen on validation:", dict(best))

# ---------------- TEST (touched once) -----------------
ms = store[int(best.hour)].copy(); ms["p"] = prob(ms, best.dist)
te = ms[(ms.date >= TEST[0]) & (ms.date <= TEST[1])]
t = trades(te, best.theta)
mid = (te.bid + te.ask) / 2
print("TEST markets", len(te), "Brier model %.4f  mid %.4f" % (((te.p - te.yes) ** 2).mean(), ((mid - te.yes) ** 2).mean()))
if len(t):
    S = summarize_trades(t.pnl, t.date)
    daily = t.groupby("date").pnl.sum()
    S["daily_mean_ci95_block"] = bootstrap_ci(daily.values, block=5)
    print({k: (round(v, 4) if isinstance(v, float) else v) for k, v in S.items()})
    t.to_csv(OUTD / "gas_test_trades.csv", index=False)
# all-theta test sensitivity (report only; NOT used for selection)
sens = []
for hour in [15, 21, 3]:
    for theta in [0.0, 0.02, 0.05, 0.10]:
        m2 = store[hour].copy(); m2["p"] = prob(m2, best.dist)
        tt = trades(m2[(m2.date >= TEST[0]) & (m2.date <= TEST[1])], theta)
        sens.append({"hour": hour, "theta": theta, "n": len(tt), "pnl": tt.pnl.sum() if len(tt) else 0,
                     "ci": bootstrap_ci(tt.pnl.values) if len(tt) else None})
print(pd.DataFrame(sens).to_string())
pd.DataFrame(sens).to_csv(OUTD / "gas_test_sensitivity.csv", index=False)
P.to_csv(OUTD / "gas_forecasts.csv")
