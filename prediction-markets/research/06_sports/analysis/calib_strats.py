"""Calibration of Kalshi game-winner prices + simple bias strategies, after taker fees,
with chronological train/val/test split (60/20/20 by scheduled start, per series).
Execution: buy side X at min(X.ex_ask, 1 - other.ex_bid) (YES on X or NO on the opponent),
fee = Kalshi taker fee at that price. Signals use only sig_* (candle ending <= t-60s).
Outputs results/calibration.csv, results/strategies_bt.csv"""
import sys, itertools
import numpy as np, pandas as pd
import statsmodels.api as sm
from common import RES, taker_fee, boot_ci

SERIES = [s for s in ["KXNFLGAME", "KXNBAGAME", "KXNHLGAME", "KXMLBGAME", "KXNCAAFGAME", "KXNCAAMBGAME"]
          if (RES / f"snapshots_{s}.parquet").exists()]


def pairs(df):
    """one row per (event, off); side a = the fetched ticker, side b = its opponent (NO on a)."""
    p = df.rename(columns={c: c + "_a" for c in ["sig_bid", "sig_ask", "ex_bid", "ex_ask", "y", "is_home", "team", "tot_vol", "start_ts"]})
    p["y_b"] = 1 - p.y_a; p["team_b"] = p.opp; p["tot_vol_b"] = p.tot_vol_a
    return p


def side_cost(p, s, o):
    """executable cost: buy YES(a) at ask_a; buy side b = buy NO(a) at 1 - bid_a"""
    c = p["ex_ask_a"] if s == "a" else 1 - p["ex_bid_a"]
    return c.where((c > 0) & (c < 1))


def main():
    cal_rows, bt_rows = [], []
    allp = []
    for s in SERIES:
        sn = pd.read_parquet(RES / f"snapshots_{s}.parquet")
        sn = sn[(sn.sig_bid > 0) | (sn.sig_ask < 1)]
        p = pairs(sn)
        p["series"] = s
        q = p.drop_duplicates("event_ticker")[["event_ticker", "start_ts_a"]].sort_values("start_ts_a")
        q["rank"] = np.arange(len(q)) / len(q)
        p = p.merge(q[["event_ticker", "rank"]], on="event_ticker")
        p["split"] = np.where(p["rank"] < .6, "train", np.where(p["rank"] < .8, "val", "test"))
        allp.append(p)
    P = pd.concat(allp, ignore_index=True)
    P["pa"] = (P.sig_bid_a + P.sig_ask_a) / 2
    P["spread_a"] = P.sig_ask_a - P.sig_bid_a
    P.to_parquet(RES / "pairs.parquet")

    # ---------- calibration ----------
    for (s, off), g in P.groupby(["series", "off_"] if "off_" in P else ["series", "off"]):
        g = g[(g.pa > 0.01) & (g.pa < 0.99) & (g.spread_a <= 0.10)]
        if len(g) < 50: continue
        # orient each event on the favourite to study favourite-longshot bias
        fav_p = np.maximum(g.pa, 1 - g.pa); fav_y = np.where(g.pa >= 0.5, g.y_a, g.y_b)
        x = np.log(g.pa / (1 - g.pa)); X = sm.add_constant(x.values)
        try:
            m = sm.Logit(g.y_a.values, X).fit(disp=0); slope, se = m.params[1], m.bse[1]
        except Exception: slope, se = np.nan, np.nan
        brier = np.mean((g.pa - g.y_a) ** 2)
        cal_rows.append(dict(series=s, off=off, n=len(g), brier=brier, base_brier=np.mean((0.5 - g.y_a) ** 2),
                             logit_slope=slope, slope_se=se, fav_mean_p=fav_p.mean(), fav_win=fav_y.mean(),
                             fav_gap=fav_y.mean() - fav_p.mean(), med_spread=g.spread_a.median()))
        for lo, hi in [(0, .2), (.2, .35), (.35, .5), (.5, .65), (.65, .8), (.8, 1)]:
            h = g[(g.pa >= lo) & (g.pa < hi)]
            cal_rows.append(dict(series=s, off=off, bucket=f"{lo}-{hi}", n=len(h), mean_p=h.pa.mean(), win=h.y_a.mean()))
    cal = pd.DataFrame(cal_rows); cal.to_csv(RES / "calibration.csv", index=False)

    # ---------- strategies ----------
    def evaluate(name, g, side_mask_a, params):
        """side_mask_a: Series of 1 (buy a), 0 (buy b), nan (no trade)"""
        g = g.assign(sd=side_mask_a).dropna(subset=["sd"])
        if g.empty: return
        ca = side_cost(g, "a", "b"); cb = side_cost(g, "b", "a")
        cost = np.where(g.sd == 1, ca, cb); y = np.where(g.sd == 1, g.y_a, g.y_b)
        ok = ~np.isnan(cost) & (cost > 0.005) & (cost < 0.995)
        g, cost, y = g[ok], cost[ok], y[ok]
        fee = np.array([taker_fee(s_, c_, t_) for s_, c_, t_ in zip(g.series, cost, g.start_ts_a)])
        pnl = y - cost - fee
        for sp in ["train", "val", "test", "all"]:
            m = (g.split == sp).values if sp != "all" else np.ones(len(g), bool)
            if m.sum() == 0: continue
            lo, hi = boot_ci(pnl[m])
            bt_rows.append(dict(strategy=name, **params, split=sp, n=int(m.sum()), mean_pnl=pnl[m].mean(), ci_lo=lo, ci_hi=hi,
                                roi=pnl[m].sum() / (cost[m] + fee[m]).sum(), win=y[m].mean(), avg_cost=cost[m].mean(),
                                avg_fee=fee[m].mean()))

    for (s, off), g in P.groupby(["series", "off"]):
        g = g[(g.pa > 0.02) & (g.pa < 0.98)]
        fav_is_a = (g.pa >= 0.5).astype(float)
        for lo, hi in [(0.5, 0.65), (0.65, 0.8), (0.8, 0.95)]:
            fp = np.maximum(g.pa, 1 - g.pa)
            msk = ((fp >= lo) & (fp < hi))
            evaluate("buy_favorite", g, fav_is_a.where(msk), dict(series=s, off=off, band=f"{lo}-{hi}"))
            evaluate("buy_underdog", g, (1 - fav_is_a).where(msk), dict(series=s, off=off, band=f"{lo}-{hi}"))
        if g.is_home_a.notna().any():
            evaluate("buy_home", g, g.is_home_a.astype(float), dict(series=s, off=off, band="all"))
            evaluate("buy_away", g, 1 - g.is_home_a.astype(float), dict(series=s, off=off, band="all"))
        evaluate("random_side", g, pd.Series(np.random.default_rng(0).integers(0, 2, len(g)), index=g.index).astype(float),
                 dict(series=s, off=off, band="all"))
    # momentum / reversal: price change from T-24h (hourly) to T-60m, trade at T-60m and at T-5m
    for s, g in P.groupby("series"):
        w = g.pivot_table(index="event_ticker", columns="off", values="pa")
        for t_dec in (-60, -5):
            if -1440 not in w or -60 not in w: continue
            d = (w[-60] - w[-1440]).rename("d")
            gg = g[g.off == t_dec].merge(d, left_on="event_ticker", right_index=True)
            for thr in (0.03, 0.06, 0.10):
                riser_a = np.where(gg.d > thr, 1.0, np.where(gg.d < -thr, 0.0, np.nan))
                evaluate("momentum", gg, pd.Series(riser_a, index=gg.index), dict(series=s, off=t_dec, band=f"|d|>{thr}"))
                evaluate("reversal", gg, pd.Series(1 - riser_a, index=gg.index), dict(series=s, off=t_dec, band=f"|d|>{thr}"))
    # popular-team fade: top-5 teams by train-period average market volume in each league
    for s, g in P.groupby("series"):
        tr = g[(g.split == "train") & (g.off == -5)]
        vol = pd.concat([tr[["team_a", "tot_vol_a"]].set_axis(["team", "v"], axis=1), tr[["team_b", "tot_vol_b"]].set_axis(["team", "v"], axis=1)])
        top = set(vol.groupby("team").v.mean().nlargest(5).index)
        for off in (-60, -5):
            gg = g[g.off == off]
            pa_pop = gg.team_a.isin(top); pb_pop = gg.team_b.isin(top)
            fade = np.where(pa_pop & ~pb_pop, 0.0, np.where(pb_pop & ~pa_pop, 1.0, np.nan))
            evaluate("fade_popular", gg, pd.Series(fade, index=gg.index), dict(series=s, off=off, band="top5_train_volume"))
    bt = pd.DataFrame(bt_rows); bt.to_csv(RES / "strategies_bt.csv", index=False)
    pd.set_option("display.width", 250); pd.set_option("display.max_rows", 500)
    print(cal[cal.bucket.isna()].round(4).to_string())
    print("variants:", bt[bt.split == "train"].shape[0])


if __name__ == "__main__":
    main()
