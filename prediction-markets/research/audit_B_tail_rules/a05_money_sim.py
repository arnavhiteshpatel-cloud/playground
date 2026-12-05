"""Audit B: monthly-$ simulation for both tail rules at capital $100..$5k.
RT: weekend-block bootstrap of the 24h trade list (all 92 films, Jan-Nov 2026) + parameter uncertainty on the loss
    rate (Beta posterior with design-effect-deflated counts), capital recycled weekly, per-strike depth cap.
Crypto: day-block bootstrap of the favourite-rule trade list (seen + fresh data), 4 concurrent positions,
    per-asset depth cap at the touch, execution scenarios (+0 / +0.2 / +0.5c).
Outputs mean, 5-95% band, P(month>=$100), P(losing month), median 12-month max drawdown."""
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import numpy as np, pandas as pd

OUT = ROOT / "data/raw/audit_B_tail_rules"
CAPS = [100, 250, 500, 1000, 2000, 5000]
rng = np.random.default_rng(2026)


def fee(p):
    return np.ceil(np.round(0.07 * p * (1 - p) / 1e-4, 9)) * 1e-4


def summarize(months, fine, K):
    """months: (paths, 12) monthly $; fine: (paths, T) finest-grain $ path (days or weekends) over 12 months."""
    eq = np.cumsum(fine, 1); eq = np.concatenate([np.zeros((len(eq), 1)), eq], 1)
    dd = (np.maximum.accumulate(eq, 1) - eq).max(1)
    m = months.ravel()
    return dict(mean=m.mean(), p05=np.percentile(m, 5), p50=np.median(m), p95=np.percentile(m, 95),
                P_ge100=(m >= 100).mean(), P_loss=(m < 0).mean(), medMaxDD12=np.median(dd),
                p90MaxDD12=np.percentile(dd, 90), P_ruin12=(eq.min(1) <= -K).mean())


# ------------------------------------------------------------------ RT
def rt_sim(t, slip, depth, K, n_paths=4000, param_unc=True):
    t = t.copy(); t["px"] = np.minimum(t.px + slip, 0.99)
    wk = [g for _, g in t.groupby("weekend")]
    n_tr, n_loss, n_film = len(t), int((t.win == 0).sum()), t.film.nunique()
    deff = n_tr / n_film
    a, b = n_loss / deff + 0.5, (n_tr - n_loss) / deff + 0.5        # effective-sample Beta posterior
    span_weeks = (t.ct.max() - t.ct.min()).days / 7 + 1
    wk_per_month = len(wk) / span_weeks * 4.345                    # qualifying weekends per month
    out, fines = [], []
    for _ in range(n_paths):
        L = rng.beta(a, b) if param_unc else None
        path, fine = [], []
        for mth in range(12):
            nw = rng.poisson(wk_per_month); pnl = 0.0
            for j in rng.integers(0, len(wk), nw):
                g = wk[j]; px = g.px.values
                q = np.minimum(np.floor(K / px.sum()), depth)          # equal contracts per strike, capital-limited
                win = (rng.random(len(px)) > L).astype(float) if param_unc else g.win.values
                w = (q * (win - px - fee(px))).sum(); pnl += w; fine.append(w)
            path.append(pnl)
        out.append(path); fines.append(fine)
    T = max(len(f) for f in fines); F = np.array([f + [0.0] * (T - len(f)) for f in fines])
    return summarize(np.array(out), F, K), (a, b, wk_per_month)


# ------------------------------------------------------------------ crypto
def crypto_sim(t, slip, depth_by_series, K, mu=None, se=0.0025, n_paths=3000):
    """mu=None: empirical day bootstrap (edge = in-sample mean). mu given: per-trade pnl re-centred so the
    per-contract edge equals mu + N(0, se) drawn once per 12-month path (parameter uncertainty)."""
    t = t.copy(); t["px"] = np.minimum(t.px + slip, 0.999); t["pnl1"] = t.y - t.px - fee(t.px)
    per_pos = K / 4.0                                               # up to 4 simultaneous 15-min positions
    t["q"] = np.minimum(np.floor(per_pos / t.px), t.series.map(depth_by_series))
    full = [g for _, g in t.groupby("day") if g.series.nunique() == 4]
    base = t.pnl1.mean()
    P = np.array([(g.q.values * g.pnl1.values).sum() for g in full])        # $ per day
    Q = np.array([g.q.values.sum() for g in full])                          # contracts per day
    idx = rng.integers(0, len(full), (n_paths, 360))
    if mu is None:
        daily = P[idx]
    else:
        shift = (mu - slip - base) + rng.normal(0, se, (n_paths, 1))  # slip already inside pnl1
        daily = P[idx] + Q[idx] * shift
    return summarize(daily.reshape(n_paths, 12, 30).sum(2), daily, K), len(full)


if __name__ == "__main__":
    pd.set_option("display.width", 220)
    if "--crypto-only" not in sys.argv:
        rt = pd.read_parquet(OUT / "rt_trades_H24_close.parquet")
        rtw = pd.read_parquet(OUT / "rt_trades_H24_wno.parquet")
        print("=== RT tail rule (H=24h).  scenarios: px source / slippage / depth cap per strike / loss model")
        res = []
        for nm, t, slip, depth, pu in (("T07-as-claimed: close fill, no slip, 500 ctr cap, empirical outcomes", rt, 0, 500, False),
                                       ("close fill, no slip, 2000 cap, posterior loss rate", rt, 0, 2000, True),
                                       ("AUDIT CENTRAL: worse(close,next open)+1c, 2000 cap, posterior loss", rtw, 0.01, 2000, True),
                                       ("AUDIT CENTRAL but 500 cap", rtw, 0.01, 500, True)):
            for K in CAPS:
                s, par = rt_sim(t, slip, depth, K, param_unc=pu)
                res.append(dict(scenario=nm, K=K, **{k_: round(v, 3 if k_.startswith("P") else 1) for k_, v in s.items()}))
            print(nm, "posterior Beta(a,b)=", np.round(par[:2], 2), "qualifying weekends/month=", round(par[2], 2))
        R = pd.DataFrame(res); print(R.to_string(index=False)); R.to_csv(Path(__file__).parent / "a05_rt_money.csv", index=False)

    print("\n=== Crypto favourite rule.  favourite-side ask depth (a07b): touch BTC~1087 ETH~85 SOL~100 XRP~26;"
          " within +0.2c: ~2600/500/540/510")
    ct = pd.read_parquet(OUT / "crypto_fav_trades_all.parquet")
    touch = {"KXBTC15M": 1087, "KXETH15M": 85, "KXSOL15M": 100, "KXXRP15M": 26}
    deep = {"KXBTC15M": 2600, "KXETH15M": 500, "KXSOL15M": 540, "KXXRP15M": 510}
    res = []
    for nm, slip, depth, mu in (("empirical bootstrap, touch fills (Team02 px)", 0.0, touch, None),
                                ("claimed edge +0.43c, touch", 0.0, touch, 0.0043),
                                ("AUDIT CENTRAL edge +0.25c +-0.30, touch", 0.0, touch, 0.0025),
                                ("AUDIT CENTRAL edge +0.25c +-0.30, deeper book +0.2c", 0.002, deep, 0.0025),
                                ("null edge 0 +-0.30, touch", 0.0, touch, 0.0)):
        for K in CAPS:
            s_, nd = crypto_sim(ct, slip, depth, K, mu=mu, se=0.003)
            res.append(dict(scenario=nm, K=K, **{k_: round(v, 3 if k_.startswith("P") else 1) for k_, v in s_.items()}))
    R = pd.DataFrame(res); print(f"(resampling {nd} four-asset days)"); print(R.to_string(index=False))
    R.to_csv(Path(__file__).parent / "a05_crypto_money.csv", index=False)
