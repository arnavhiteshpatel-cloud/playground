"""H1: fair-value models for 15-min crypto up/down markets vs executable Kalshi quotes.
Models: (A) Brownian/normal with 60s settlement averaging (no fitting except nothing),
(B) logistic regression on underlying-only features, (C) LightGBM underlying-only,
(D) logistic market+underlying, (E) LightGBM market+underlying.
Chronological split: train < VAL_START <= val < TEST_START <= test. Threshold chosen on val;
test touched once at the end (set --final).  Taker fills at ask (YES) or 1-bid (NO), fee incl.
Usage: python c08_h1_model.py [--series KXBTC15M KXETH15M] [--final]"""
import argparse, json, numpy as np, pandas as pd, lightgbm as lgb
from scipy.stats import norm
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler
from sklearn.pipeline import make_pipeline
from common import DER, kalshi_taker_fee

ap = argparse.ArgumentParser()
ap.add_argument("--series", nargs="*", default=["KXBTC15M", "KXETH15M"])
ap.add_argument("--lat", default="2")
ap.add_argument("--val_start", default="2026-11-01")
ap.add_argument("--test_start", default="2026-11-18")
ap.add_argument("--final", action="store_true")
ap.add_argument("--tag", default="")
a = ap.parse_args()

P = pd.concat([pd.read_parquet(DER / f"panel_{s}_lat{a.lat}.parquet") for s in a.series], ignore_index=True)
P = P[(P.bid_c > 0) & (P.ask_c < 1) & P.bid_c.notna() & P.sig2.gt(0)].copy()
P["day"] = pd.to_datetime(P.tau, unit="s").dt.floor("D")
P["asset"] = P.series.astype("category").cat.codes
lg = lambda p: np.log(np.clip(p, 1e-3, 1 - 1e-3) / (1 - np.clip(p, 1e-3, 1 - 1e-3)))
P["lmid"] = lg(P.mid); P["lbm"] = lg(P.p_bm)
P["spread"] = P.ask_c - P.bid_c
P["dmid1"] = (P.mid - P.mid_l1).fillna(0); P["dmid5"] = (P.mid - P.mid_l5).fillna(0)
for c in ("v5m", "v15m", "v1h", "v4h", "v1h_m"): P["l" + c] = np.log(P[c] + 1e-12)
P["bvr"] = np.log((P.bvol60 + 1e-6) / (P.bvol1h + 1e-6))
sd = np.sqrt(P.sig2 * (P.s - 40))
for c in ("r10", "r30", "r60", "r300"): P["n" + c] = P[c] / sd
P["sqs"] = np.sqrt(P.s)
U = ["z", "x", "s", "sqs", "lv5m", "lv15m", "lv1h", "lv4h", "lv1h_m", "nr10", "nr30", "nr60", "nr300", "bvr", "hour", "asset"]
M = U + ["lmid", "spread", "dmid1", "dmid5", "vol", "vol_l5", "lbm"]
Ulin = ["z", "nr10", "nr30", "nr60", "nr300"]
Mlin = ["lmid", "lbm", "nr10", "nr30", "nr60", "dmid1"]

tr = P[P.day < a.val_start]; va = P[(P.day >= a.val_start) & (P.day < a.test_start)]; te = P[P.day >= a.test_start]
print("rows train/val/test", len(tr), len(va), len(te), "| days", tr.day.nunique(), va.day.nunique(), te.day.nunique())

def fit_models(train):
    ms = {}
    ms["A_bm"] = None
    ms["B_logit_U"] = make_pipeline(StandardScaler(), LogisticRegression(C=1.0, max_iter=2000)).fit(train[Ulin], train.y)
    prm = dict(objective="binary", learning_rate=0.03, num_leaves=7, min_child_samples=1000,
               subsample=0.8, subsample_freq=1, colsample_bytree=0.8, reg_lambda=20.0, verbose=-1, n_estimators=150)
    ms["C_lgb_U"] = lgb.LGBMClassifier(**prm).fit(train[U], train.y)
    ms["D_logit_M"] = make_pipeline(StandardScaler(), LogisticRegression(C=1.0, max_iter=2000)).fit(train[Mlin], train.y)
    ms["E_lgb_M"] = lgb.LGBMClassifier(**prm).fit(train[M], train.y)
    return ms

def predict(ms, d):
    out = {}
    for k_, m in ms.items():
        if m is None: out[k_] = d.p_bm.values
        elif "_U" in k_ and "logit" in k_: out[k_] = m.predict_proba(d[Ulin])[:, 1]
        elif "_U" in k_: out[k_] = m.predict_proba(d[U])[:, 1]
        elif "logit" in k_: out[k_] = m.predict_proba(d[Mlin])[:, 1]
        else: out[k_] = m.predict_proba(d[M])[:, 1]
    out["mid"] = d.mid.values
    return out

def ll(y, p): p = np.clip(p, 1e-4, 1 - 1e-4); return -np.mean(y * np.log(p) + (1 - y) * np.log(1 - p))

def trades(d, p, thr, fill="snap", one_per_market=False, minutes=None):
    ask = d.ask_c.values; bid = d.bid_c.values
    if fill == "pess":
        ask = np.fmax(ask, d.nask_o.fillna(d.ask_c).values); bid = np.fmin(bid, d.nbid_o.fillna(d.bid_c).values)
    fy = kalshi_taker_fee(ask); fn = kalshi_taker_fee(1 - bid)
    ey = p - ask - fy; en = (bid - p) - fn
    side = np.where((ey > thr) & (ey >= en), 1, np.where(en > thr, -1, 0))
    pnl = np.where(side == 1, d.y.values - ask - fy, np.where(side == -1, bid - d.y.values - fn, 0.0))
    cost = np.where(side == 1, ask + fy, np.where(side == -1, 1 - bid + fn, 0.0))
    T = pd.DataFrame(dict(ticker=d.ticker.values, day=d.day.values, m=d.m.values, side=side, pnl=pnl, cost=cost,
                          px=np.where(side == 1, ask, 1 - bid), edge=np.where(side == 1, ey, en)))
    T = T[T.side != 0]
    if minutes is not None: T = T[T.m.isin(minutes)]
    if one_per_market: T = T.sort_values("m").groupby("ticker").head(1)
    return T

def summ(T, rng=np.random.default_rng(1), nb=1000):
    if len(T) == 0: return dict(n=0)
    g = T.groupby("day").pnl.agg(["sum", "count"])
    idx = rng.integers(0, len(g), (nb, len(g)))
    bm = g["sum"].values[idx].sum(1) / g["count"].values[idx].sum(1)
    w = T.pnl[T.pnl > 0]; l = T.pnl[T.pnl <= 0]
    cum = g["sum"].cumsum(); dd = (cum.cummax() - cum).max()
    f = lambda v, n=4: None if v is None else round(float(v), n)
    return dict(n=int(len(T)), days=int(len(g)), mean=f(T.pnl.mean(), 5), ci=[f(x, 5) for x in np.percentile(bm, [2.5, 97.5])],
                total=f(T.pnl.sum(), 2), per_day=f(T.pnl.sum() / len(g), 3), win=f((T.pnl > 0).mean(), 3),
                avg_win=f(w.mean()) if len(w) else None, avg_loss=f(l.mean()) if len(l) else None,
                pf=f(w.sum() / -l.sum(), 3) if len(l) and l.sum() < 0 else None, maxdd=f(dd, 2),
                pos_days=f((g["sum"] > 0).mean(), 3), avg_cost=f(T.cost.mean(), 3))

res = {"split": dict(val_start=a.val_start, test_start=a.test_start, n=[len(tr), len(va), len(te)])}
ms = fit_models(tr)
pv = predict(ms, va)
print("\nVALIDATION log-loss / Brier by model (all minutes):")
for k_, p in pv.items():
    print(f"  {k_:10s} LL {ll(va.y.values, p):.4f} Brier {np.mean((p - va.y.values) ** 2):.4f}")
res["val_scores"] = {k_: dict(ll=ll(va.y.values, p), brier=float(np.mean((p - va.y.values) ** 2))) for k_, p in pv.items()}
thrs = [0.0, 0.01, 0.02, 0.03, 0.05, 0.08]
print("\nVALIDATION taker PnL per contract (snap fills), by model x threshold [n, mean, CI]:")
grid = {}
for k_, p in pv.items():
    if k_ == "mid": continue
    for t in thrs:
        s = summ(trades(va, p, t)); grid[(k_, t)] = s
        print(f"  {k_:10s} thr {t:.2f} n {s.get('n',0):6d} mean {s.get('mean')} ci {s.get('ci')} per_day {s.get('per_day')}")
res["val_grid"] = {f"{k}|{t}": v for (k, t), v in grid.items()}
# per-minute breakdown for best market model on val
best = max(((k_, t) for (k_, t), s in grid.items() if s.get("n", 0) >= 100), key=lambda kt: grid[kt]["mean"])
print("\nbest on validation (n>=100):", best, grid[best])
res["best_val"] = [best[0], best[1]]
Tb = trades(va, pv[best[0]], best[1])
print(Tb.groupby("m").pnl.agg(["count", "mean"]).round(4).T.to_string())

if a.final:
    ms2 = fit_models(pd.concat([tr, va]))   # refit on train+val, evaluate once on test
    pt = predict(ms2, te)
    print("\nTEST log-loss / Brier:")
    for k_, p in pt.items(): print(f"  {k_:10s} LL {ll(te.y.values, p):.4f} Brier {np.mean((p - te.y.values) ** 2):.4f}")
    res["test_scores"] = {k_: dict(ll=ll(te.y.values, p), brier=float(np.mean((p - te.y.values) ** 2))) for k_, p in pt.items()}
    res["test"] = {}
    for k_ in ["A_bm", "B_logit_U", "C_lgb_U", "D_logit_M", "E_lgb_M"]:
        # threshold chosen on validation for this model (best mean with n>=100), else 0.02
        cand = [(t, grid[(k_, t)]) for t in thrs if grid[(k_, t)].get("n", 0) >= 100]
        t = max(cand, key=lambda x: x[1]["mean"])[0] if cand else 0.02
        for fill in ("snap", "pess"):
            s = summ(trades(te, pt[k_], t, fill)); res["test"][f"{k_}|{t}|{fill}"] = s
            print(f"TEST {k_:10s} thr {t:.2f} {fill}: {s}")
        s = summ(trades(te, pt[k_], t, "snap", one_per_market=True)); res["test"][f"{k_}|{t}|snap|first"] = s
        print(f"TEST {k_:10s} thr {t:.2f} snap first-per-market: {s}")
    # naive baselines on test
    for nm, p in (("buy_mid_plus", te.mid.values + 0.0),):
        s = summ(trades(te, p, -1.0)); res["test"]["naive_always_take_cheaper_side"] = s
    print("naive (take every quote, no edge filter):", res["test"]["naive_always_take_cheaper_side"])
json.dump(res, open(DER / f"h1_results{a.tag}{'_final' if a.final else ''}.json", "w"), indent=1, default=str)
