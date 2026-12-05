"""Audit B, claim (1): Team 07 Rotten-Tomatoes tail rule (KXRT, 24 h before close, buy YES if ask>=0.85,
buy NO if bid<=0.15).  Re-derives the trade list from FULL hourly OHLC (a01), then stresses it:
execution (close vs next-open vs next-hour-high, +1c slippage, quote staleness), clustering (film, weekend),
loss-rate inference, horizon/threshold robustness (descriptive only, no re-selection).
Writes data/raw/audit_B_tail_rules/rt_trades_*.parquet for the money simulation (a05)."""
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import numpy as np, pandas as pd
from scipy import stats as st

RAW7 = ROOT / "data/raw/07_info_altdata"; OUT = ROOT / "data/raw/audit_B_tail_rules"
SPLIT = pd.Timestamp("2026-07-01", tz="UTC")


def fee(p):  # Kalshi taker, quadratic, mult 1; per-contract, ceil to $0.0001 (conservative)
    return np.ceil(np.round(0.07 * p * (1 - p) / 1e-4, 9)) * 1e-4


mk = pd.read_parquet(RAW7 / "markets_alt.parquet")
mk = mk[(mk.series == "KXRT") & mk.result.isin(["yes", "no"])].copy()
mk["ct"] = pd.to_datetime(mk.close_time, format="ISO8601", utc=True)
mk["close_ts"] = mk.ct.map(lambda t: int(t.timestamp()))
mk["strike"] = mk.ticker.str.rsplit("-", n=1).str[-1].astype(float)
C = pd.read_parquet(OUT / "rt_ohlc_hourly.parquet").merge(
    mk[["ticker", "event_ticker", "result", "close_ts", "ct", "strike"]], on="ticker")
C = C.sort_values(["ticker", "end_ts"])


def trades(H, lo=0.85, stale_h=6, slip=0.0, mode="close"):
    dec = C.close_ts - H * 3600
    q = C[(C.end_ts <= dec) & (C.end_ts > dec - stale_h * 3600)]
    q = q[(q.bid_c > 0) & (q.ask_c < 1) & (q.ask_c >= q.bid_c)].groupby("ticker").tail(1).copy()
    q["dec"] = q.close_ts - H * 3600
    q["stale_h"] = (q.dec - q.end_ts) / 3600
    # next candle strictly after the decision (first quote update after we decide), within 1h
    nxt = C[(C.end_ts > C.close_ts - H * 3600) & (C.end_ts <= C.close_ts - H * 3600 + 3600)]
    nxt = nxt.groupby("ticker").head(1).set_index("ticker")
    q["ask_no"] = q.ticker.map(nxt.ask_o); q["bid_no"] = q.ticker.map(nxt.bid_o)
    q["ask_nh"] = q.ticker.map(nxt.ask_h); q["bid_nl"] = q.ticker.map(nxt.bid_l)
    q["y"] = (q.result == "yes").astype(int)
    a = q[q.ask_c >= lo].copy(); a["side"] = "YES"
    b = q[q.bid_c <= 1 - lo].copy(); b["side"] = "NO"
    if mode == "close":
        a["px"] = a.ask_c; b["px"] = 1 - b.bid_c
    elif mode == "worse_next_open":
        a["px"] = np.fmax(a.ask_c, a.ask_no.fillna(a.ask_c)); b["px"] = 1 - np.fmin(b.bid_c, b.bid_no.fillna(b.bid_c))
    elif mode == "next_hour_worst":
        a["px"] = np.fmax(a.ask_c, a.ask_nh.fillna(a.ask_c)); b["px"] = 1 - np.fmin(b.bid_c, b.bid_nl.fillna(b.bid_c))
    a["win"] = a.y; b["win"] = 1 - b.y
    t = pd.concat([a, b])
    t["px"] = np.minimum(t.px + slip, 0.999)
    t = t[t.px < 1]
    t["pnl"] = t.win - t.px - fee(t.px)
    t["weekend"] = t.ct.dt.floor("D")
    t["film"] = t.event_ticker
    return t


def ci_cluster(t, by, B=4000, seed=1):
    g = t.groupby(by).agg(s=("pnl", "sum"), n=("pnl", "size"))
    rng = np.random.default_rng(seed); idx = rng.integers(0, len(g), (B, len(g)))
    bm = g.s.values[idx].sum(1) / g.n.values[idx].sum(1)
    return np.round(np.quantile(bm, [.025, .975]) * 100, 2), len(g)


def line(name, t):
    if not len(t): return f"{name}: n=0"
    ce, ne = ci_cluster(t, "film"); cw, nw = ci_cluster(t, "weekend")
    be = (1 - t.px - fee(t.px)).mean()
    return (f"{name}: n={len(t)} films={ne} weekends={nw} mean={t.pnl.mean()*100:+.2f}c film-CI{ce} wkend-CI{cw} "
            f"losses={int((t.win==0).sum())} px={t.px.mean():.3f} BE-loss={be*100:.2f}% stale>1h={(t.stale_h>=1).mean():.0%}")


if __name__ == "__main__":
    pd.set_option("display.width", 220)
    print("=== A. reproduction & execution stress, H=24")
    for mode in ("close", "worse_next_open", "next_hour_worst"):
        for slip in (0, 0.01):
            t = trades(24, mode=mode, slip=slip)
            for nm, s in (("TRAIN", t[t.ct < SPLIT]), ("TEST", t[t.ct >= SPLIT]), ("ALL", t)):
                print(f"[{mode} slip={slip}] " + line(nm, s))
    t = trades(24)
    t.to_parquet(OUT / "rt_trades_H24_close.parquet")
    trades(24, mode="worse_next_open", slip=0.0).to_parquet(OUT / "rt_trades_H24_wno.parquet")
    print("\nstaleness of decision quote (h):", t.stale_h.describe().round(2).to_dict())
    print("fresh quotes only (candle ending exactly at decision):", line("ALL fresh", t[t.stale_h < 1]))
    print("trades per film:", t.groupby("film").size().describe().round(2).to_dict())
    print("side x period:\n", t.assign(per=np.where(t.ct < SPLIT, "train", "test")).groupby(["per", "side"]).pnl.agg(["size", "mean"]).round(4))
    print("losers H24:\n", t[t.win == 0][["ticker", "side", "px", "ct", "stale_h"]])

    print("\n=== B. loss-rate inference (pooled H=24, close fills)")
    n, L = len(t), int((t.win == 0).sum()); be = (1 - t.px - fee(t.px)).mean()
    nf = t.film.nunique(); Lf = t[t.win == 0].film.nunique()
    print(f"per-trade: {L}/{n}; Jeffreys 95% CI for loss rate {np.round(st.beta.ppf([.025,.975], L+.5, n-L+.5)*100,2)}%; "
          f"posterior P(loss rate > break-even {be*100:.2f}%) = {1-st.beta.cdf(be, L+.5, n-L+.5):.3f}")
    print(f"film-level: {Lf}/{nf} films with a loss; P(loss rate>BE) film-level Jeffreys = {1-st.beta.cdf(be, Lf+.5, nf-Lf+.5):.3f}")
    print(f"binomial P(X<={L} | n={n}, p=BE) = {st.binom.cdf(L, n, be):.4f};  film-level P(X<={Lf}|n={nf},p=BE)= {st.binom.cdf(Lf, nf, be):.4f}")
    tt = t[t.ct >= SPLIT]; be_t = (1 - tt.px - fee(tt.px)).mean()
    print(f"TEST only: 0/{len(tt)} losses; P(0 | p=BE={be_t*100:.2f}%) per-trade = {(1-be_t)**len(tt):.4f}, per-film (n={tt.film.nunique()}) = {(1-be_t)**tt.film.nunique():.4f}")
    for lr in (0.01, 0.02, 0.03, 0.04, 0.05):
        print(f"  if true loss rate {lr:.0%}: EV/contract = {((1-lr) - t.px - fee(t.px)).mean()*100:+.2f}c")

    print("\n=== C. robustness grid (descriptive; NOT used to re-select). mean c/contract [losses/n]")
    rows = []
    for H in (6, 12, 18, 24, 30, 36, 48, 72):
        for lo in (0.80, 0.85, 0.90, 0.95):
            x = trades(H, lo=lo)
            r = {"H": H, "lo": lo}
            for nm, s in (("train", x[x.ct < SPLIT]), ("test", x[x.ct >= SPLIT]), ("all", x)):
                r[nm] = f"{s.pnl.mean()*100:+.2f} [{int((s.win==0).sum())}/{len(s)}]"
            rows.append(r)
    print(pd.DataFrame(rows).to_string(index=False))

    print("\n=== D. what the 48h rule saw on the films 24h 'avoided'")
    t48 = trades(48)
    for tk in t48[t48.win == 0].ticker:
        r24 = C[(C.ticker == tk) & (C.end_ts <= C.close_ts - 24 * 3600)].tail(1)
        print(tk, "48h px", t48[t48.ticker == tk].px.values, " 24h quote ask/bid", r24[["ask_c", "bid_c"]].values.tolist(),
              "result", mk.set_index("ticker").result.get(tk))
