"""Do Kalshi in-play prices lag public score feeds? Event time = ESPN play wallclock.  For each scoring play: Kalshi feed time
(wall_clock 'first_seen' from GET /live_data/milestone/{id}/game_stats), ESPN play wallclock
(public summary JSON), and Kalshi trade prints +-5 min. Measures when the market price
completed 50% / 90% of its post-score move relative to the Kalshi feed time.
Writes results/inplay_lag_<series>.csv"""
import sys
import numpy as np, pandas as pd
from common import RAW, RES


def main(series):
    S = pd.read_parquet(RAW / f"inplay_scores_{series}.parquet")
    T = pd.read_parquet(RAW / f"inplay_trades_{series}.parquet")
    out = []
    for r in S.itertuples():
        t = T[(T.event_ticker == r.event_ticker) & (T.wc == r.wc)].sort_values("ts")
        if len(t) < 20: continue
        rel = t.ts.values - r.wc; p = t.p.values
        pre_m = (rel >= -180) & (rel <= -20); post_m = (rel >= 90) & (rel <= 300)
        if pre_m.sum() < 3 or post_m.sum() < 3: continue
        pre, post = np.median(p[pre_m]), np.median(p[post_m])
        J = post - pre
        # sign expected: ticker is home team market when tk_is_home
        exp_sign = np.sign(r.dh - r.da) if r.tk_is_espn_home == 1 else np.nan
        rec = dict(event_ticker=r.event_ticker, wc=r.wc, pts=max(r.dh, r.da), pre=pre, post=post, jump=J,
                   sign_ok=(np.sign(J) == exp_sign) if not np.isnan(exp_sign) else np.nan,
                   kalshi_feed_minus_espn=(r.kalshi_first_seen - r.wc))
        if abs(J) >= 0.03:
            prog = (p - pre) / J
            w = rel >= -180
            for lvl in (0.5, 0.9):
                # robust crossing: first trade (rel>=-180) after which every later trade up to +300s stays >= lvl
                below = np.where(w & (rel <= 300) & (prog < lvl))[0]
                cand = (below[-1] + 1) if len(below) else np.where(w)[0][0]
                rec[f"t{int(lvl*100)}"] = rel[cand] if cand < len(rel) and rel[cand] <= 300 else np.nan
            # volume traded at 'stale' prices after the feed time: trades after wc but before t50 at prices on the wrong side
            m = (rel > 0) & (rel < (rec["t50"] if not np.isnan(rec["t50"]) else 0))
            rec["n_trades_stale_after_feed"] = int(m.sum()); rec["q_stale_after_feed"] = float(t.q.values[m].sum())
        out.append(rec)
    df = pd.DataFrame(out)
    df.to_csv(RES / f"inplay_lag_{series}.csv", index=False)
    big = df[df.jump.abs() >= 0.03]
    print(series, "scoring plays", len(df), "with |jump|>=3c", len(big), "sign consistent", big.sign_ok.mean())
    print("t50 (s, rel. Kalshi feed first_seen) quantiles:", big.t50.quantile([.1, .25, .5, .75, .9]).round(1).to_dict())
    print("t90 quantiles:", big.t90.quantile([.1, .25, .5, .75, .9]).round(1).to_dict())
    print("share of plays where 50% of move happened within 0 s of play wallclock:", (big.t50 < 0).mean().round(3))
    print("Kalshi feed first_seen minus ESPN play wallclock (s):", df.kalshi_feed_minus_espn.quantile([.1, .5, .9]).round(1).to_dict())
    print("median contracts traded after feed time but before t50:", big.q_stale_after_feed.median())


if __name__ == "__main__":
    main(sys.argv[1])
