"""Part A step 3: measure structural-arbitrage violations in the historical candle sample.

For each event, build a per-minute (1-min grid, final <=24h) and per-hour (hourly grid, <=30 days)
top-of-book state for every market by forward-filling sparse candles (initial state of the 1-min
window = last hourly close before it). Conservative executable prices within a minute that has a
candle: ask = max(open, close), bid = min(open, close) (the violation must hold at both the start
and the end of the minute). No bid -> 0, no ask (null/0/>=1) -> 1.

Checks
  MECNET (mutually exclusive):
    all-YES  : 1 - sum(ask_i) - sum fee(ask_i)                 (only an arb if outcomes exhaustive)
    all-NO   : sum_i max(0, bid_i - fee(bid_i)) - 1             (buy NO on every leg with bid>fee;
               payoff >= |S|-1 whatever happens, valid without exhaustiveness)
  DIRECNET numeric ladders ('greater*' strikes): for X_i < X_j need P_i >= P_j.
    pair arb : bid_j - ask_i - fee(ask_i) - fee(bid_j)  (buy YES_i at ask, buy NO_j at 1-bid_j; payoff >=1)
    ('less*' ladders: mirror image)
Fees: Kalshi taker 0.07*mult*C*p(1-p); direct member ($0.0001 rounding, pm.fees_verified) for C=1 and
C=100 baskets, plus FCM/legacy cent rounding for C=1 as a pessimistic case.
Outputs: data/raw/05_econ_structural/a03_episodes.parquet, a03_event_summary.parquet
"""
import sys, glob
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import numpy as np, pandas as pd
from pm.kalshi import to_ts

RAW = ROOT / "data/raw/05_econ_structural"
mk = pd.read_parquet(RAW / "universe_markets.parquet")
c1 = pd.concat([pd.read_parquet(f) for f in glob.glob(str(RAW / "cd_universe_p1_s*.parquet"))], ignore_index=True)
c60 = pd.concat([pd.read_parquet(f) for f in glob.glob(str(RAW / "cd_universe_p60_s*.parquet"))], ignore_index=True)
c1g = dict(tuple(c1.groupby("ticker"))); c60g = dict(tuple(c60.groupby("ticker")))


def fee_vec(p, C=1.0, mult=1.0, mode="direct"):
    raw = 0.07 * mult * C * p * (1 - p)
    if mode == "direct":
        f = np.ceil(np.round(raw * 1e4, 6)) / 1e4
    else:  # FCM / legacy: round up to cent per order
        f = np.ceil(np.round(raw * 100, 6)) / 100
    return np.where((p > 0) & (p < 1), f, 0.0) / C  # per contract


def states(tickers, grid, cands, init_cands=None, period=60):
    """Return bid, ask arrays (n_markets x n_grid), conservative within-period values."""
    n, T = len(tickers), len(grid)
    B = np.full((n, T), np.nan); A = np.full((n, T), np.nan)
    for k, t in enumerate(tickers):
        b_last, a_last = np.nan, np.nan
        if init_cands is not None and t in init_cands:
            h = init_cands[t]; h = h[h.ts <= grid[0] - period]
            if len(h): b_last, a_last = h.bid_c.iloc[-1], h.ask_c.iloc[-1]
        d = cands.get(t)
        if d is None or not len(d):
            B[k, :] = b_last; A[k, :] = a_last; continue
        d = d.sort_values("ts")
        idx = np.searchsorted(grid, d.ts.values)  # grid point == candle end
        bc = np.full(T, np.nan); ac = np.full(T, np.nan); bw = np.full(T, np.nan); aw = np.full(T, np.nan)
        ok = idx < T
        bc[idx[ok]] = d.bid_c.values[ok]; ac[idx[ok]] = d.ask_c.values[ok]
        bw[idx[ok]] = np.fmin(d.bid_o.values[ok], d.bid_c.values[ok])
        aw[idx[ok]] = np.fmax(d.ask_o.values[ok], d.ask_c.values[ok])
        bc_ff = pd.Series(bc).ffill().values; ac_ff = pd.Series(ac).ffill().values
        bc_ff = np.where(np.isnan(bc_ff), b_last, bc_ff); ac_ff = np.where(np.isnan(ac_ff), a_last, ac_ff)
        B[k] = np.where(np.isnan(bw), bc_ff, bw); A[k] = np.where(np.isnan(aw), ac_ff, aw)
    B = np.where(np.isnan(B) | (B <= 0), 0.0, B)
    A = np.where(np.isnan(A) | (A <= 0) | (A >= 1), 1.0, A)
    return B, A


def episodes(mask, vals, grid, step):
    out = []; i = 0; T = len(mask)
    while i < T:
        if mask[i]:
            j = i
            while j + 1 < T and mask[j + 1]: j += 1
            out.append((grid[i], (j - i + 1) * step, float(np.max(vals[i:j + 1])), float(np.mean(vals[i:j + 1]))))
            i = j + 1
        else:
            i += 1
    return out


ep_rows, ev_rows = [], []
for e, g in mk.groupby("event_ticker"):
    g = g.copy()
    crt = g.collateral_return_type.iloc[0]; mult = float(g.fee_multiplier.iloc[0] or 1.0)
    g["ot"] = g.open_time.map(to_ts); g["ct"] = g.close_time.map(to_ts)
    st = set(g.strike_type.dropna())
    tails = any(s.startswith("less") for s in st) and any(s.startswith("greater") for s in st)
    n_yes = int((g.result == "yes").sum())
    base = {"event": e, "series": g.series_ticker.iloc[0], "category": g.category.iloc[0], "crt": crt,
            "n_mk": len(g), "tails_covered": tails, "n_yes_realized": n_yes, "vol": g.volume_fp.sum(),
            "strike_types": ",".join(sorted(st))}
    for period, cands, step in [(1, c1g, 60), (60, c60g, 3600)]:
        tk = g.ticker.tolist()
        if not any(t in cands for t in tk): continue
        ts_all = np.concatenate([cands[t].ts.values for t in tk if t in cands])
        grid = np.arange(ts_all.min(), ts_all.max() + 1, step)
        if len(grid) > 50000: continue
        B, A = states(tk, grid, cands, c60g if period == 1 else None, step)
        active = (g.ot.values[:, None] <= grid[None, :] - step) & (grid[None, :] < g.ct.values[:, None])
        allact = active.all(axis=0)
        res = dict(base, period=period, n_grid=int(len(grid)), n_grid_allactive=int(allact.sum()))
        checks = {}
        if crt == "MECNET" and allact.any():
            for mode, C in [("direct", 1.0), ("direct", 100.0), ("fcm", 1.0)]:
                fy = fee_vec(A, C, mult, mode); fn = fee_vec(B, C, mult, mode)
                yes_net = 1 - (A + fy).sum(axis=0)
                yes_net = np.where((A >= 1).any(axis=0), -1, yes_net)
                no_net = np.maximum(B - fn, 0).sum(axis=0) - 1
                checks[f"yes_{mode}{int(C)}"] = np.where(allact, yes_net, -9)
                checks[f"no_{mode}{int(C)}"] = np.where(allact, no_net, -9)
            checks["yes_gross"] = np.where(allact, 1 - A.sum(axis=0), -9)
            checks["no_gross"] = np.where(allact, B.sum(axis=0) - 1, -9)
        if crt == "DIRECNET":
            strikes = pd.to_numeric(g.floor_strike, errors="coerce").values
            for fam in ("greater", "less"):
                sel = np.array([isinstance(s, str) and s.startswith(fam) for s in g.strike_type]) & np.isfinite(strikes)
                if sel.sum() < 2: continue
                order = np.argsort(strikes[sel]); Bs = B[sel][order]; As = A[sel][order]; act = active[sel][order]
                if fam == "less": Bs, As, act = Bs[::-1], As[::-1], act[::-1]
                for mode, C in [("direct", 1.0), ("direct", 100.0), ("fcm", 1.0)]:
                    best = np.full(len(grid), -9.0); bestg = np.full(len(grid), -9.0)
                    fa = fee_vec(As, C, mult, mode); fb = fee_vec(Bs, C, mult, mode)
                    cost_i = np.where(act & (As < 1), As + fa, 9.0)
                    run = np.full(len(grid), 9.0); rung = np.full(len(grid), 9.0)
                    for j in range(len(Bs)):
                        val_j = np.where(act[j] & (Bs[j] > 0), Bs[j] - fb[j], -9.0)
                        best = np.maximum(best, val_j - run)
                        bestg = np.maximum(bestg, np.where(act[j] & (Bs[j] > 0), Bs[j], -9.0) - rung)
                        run = np.minimum(run, cost_i[j]); rung = np.minimum(rung, np.where(act[j] & (As[j] < 1), As[j], 9.0))
                    k = f"lad{fam}_{mode}{int(C)}"
                    checks[k] = np.maximum(checks.get(k, -9), best)
                    checks[f"lad{fam}_gross"] = np.maximum(checks.get(f"lad{fam}_gross", -9), bestg)
        for k, v in checks.items():
            m = v > 1e-9
            res[f"frac_{k}"] = float(m.mean()); res[f"max_{k}"] = float(v.max())
            if k.endswith("direct1") or k.endswith("gross"):
                for (t0, dur, mx, mean) in episodes(m, v, grid, step):
                    i0 = int(np.searchsorted(grid, t0)); i1 = i0 + int(dur // step)
                    # leg volumes traded inside the episode window (all legs of the event)
                    vol_in = sum(float(cands[t][(cands[t].ts >= t0) & (cands[t].ts < t0 + dur)].vol.sum())
                                 for t in tk if t in cands)
                    imax = i0 + int(np.argmax(v[i0:i1]))
                    if k.startswith("yes"): legpx = A[:, imax]
                    elif k.startswith("no"): legpx = B[:, imax]
                    else: legpx = np.r_[A[:, imax], B[:, imax]]
                    ep_rows.append({**base, "period": period, "check": k, "start": t0, "dur_s": dur,
                                    "max_edge": mx, "mean_edge": mean, "vol_in_episode": vol_in,
                                    "legs_px_at_max": ",".join(f"{x:.2f}" for x in legpx[:60]),
                                    "max_leg_px": float(np.max(legpx[legpx < 1])) if (legpx < 1).any() else np.nan})
        ev_rows.append(res)

EV = pd.DataFrame(ev_rows); EP = pd.DataFrame(ep_rows)
EV.to_parquet(RAW / "a03_event_summary.parquet"); EP.to_parquet(RAW / "a03_episodes.parquet")
print("events", EV.event.nunique(), "rows", len(EV), "episodes", len(EP))
