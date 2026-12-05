"""Audit B, claim (2): Team 02 favourite rule on 15-min crypto (buy YES at ask when YES mid in (0.95,0.98],
first qualifying minute 1..14 per market, hold to settlement).
1) rebuild the quote panel from raw 1-min candles independently of Team 02's Binance-joined panel and check
   it reproduces c13 (n~5,064, +0.43c);  2) execution stress (next-minute high, slippage 0.1/0.5/1c);
3) clustering by day and by 15-min window across assets; 4) multiple testing;  5) FRESH data Team 02 never
used: SOL/XRP 2026-10-05..10-31 (fetched by a03) and all four assets 2026-12-04..05 (already on disk).
Saves trade list for the money simulation (a05)."""
import sys, glob
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import numpy as np, pandas as pd
from scipy import stats as st

RAW2 = ROOT / "data/raw/02_kalshi_crypto"; OUT = ROOT / "data/raw/audit_B_tail_rules"
SER = ["KXBTC15M", "KXETH15M", "KXSOL15M", "KXXRP15M"]
LO, HI = 0.95, 0.98


def fee(p):
    return np.ceil(np.round(0.07 * p * (1 - p) / 1e-4, 9)) * 1e-4


def load_candles():
    fs = glob.glob(str(RAW2 / "candles15m/*.parquet")) + glob.glob(str(OUT / "candles15m/*.parquet"))
    return pd.concat([pd.read_parquet(f) for f in fs]).drop_duplicates(["ticker", "end_ts"])


def panel(cd):
    mk = pd.concat([pd.read_parquet(RAW2 / f"markets_{s}.parquet") for s in SER])
    mk = mk[((mk.close_time - mk.open_time).dt.total_seconds() == 900) & mk.result.isin(["yes", "no"])].copy()
    mk["o"] = (mk.open_time - pd.Timestamp("1970-01-01", tz="UTC")).dt.total_seconds().astype(np.int64)
    mk["y"] = (mk.result == "yes").astype(int)
    cd = cd.merge(mk[["ticker", "o"]], on="ticker")
    cd["m"] = ((cd.end_ts - cd.o) // 60).astype(int)
    cd = cd[(cd.m >= 1) & (cd.m <= 15)]
    full = pd.MultiIndex.from_product([cd.ticker.unique(), range(1, 16)], names=["ticker", "m"])
    q = cd.set_index(["ticker", "m"])[["bid_c", "ask_c", "bid_o", "ask_o", "ask_h", "bid_l", "vol"]].reindex(full)
    q[["bid_c", "ask_c"]] = q.groupby(level=0)[["bid_c", "ask_c"]].ffill()
    q = q.reset_index()
    nx = q[["ticker", "m", "ask_o", "ask_h"]].copy(); nx["m"] -= 1; nx.columns = ["ticker", "m", "nask_o", "nask_h"]
    q = q.drop(columns=["ask_o", "ask_h", "bid_o"]).merge(nx, on=["ticker", "m"], how="left")
    q = q[q.m <= 14].merge(mk[["ticker", "series", "o", "y", "close_time"]], on="ticker")
    q = q[(q.bid_c > 0) & (q.ask_c < 1)]
    q["mid"] = (q.bid_c + q.ask_c) / 2
    q["day"] = q.close_time.dt.floor("D"); q["win15"] = q.close_time
    return q


def rule(P, px_mode="team02", slip=0.0):
    d = P[(P.mid > LO) & (P.mid <= HI)].sort_values("m").groupby("ticker").head(1).copy()
    if px_mode == "close": px = d.ask_c
    elif px_mode == "team02": px = np.fmax(d.ask_c, d.nask_o.fillna(d.ask_c))
    elif px_mode == "next_min_high": px = np.fmax(d.ask_c, d.nask_h.fillna(d.ask_c))
    d["px"] = np.minimum(px + slip, 0.999)
    d["pnl"] = d.y - d.px - fee(d.px)
    return d


def ci(d, by="day", B=4000, seed=7):
    g = d.groupby(by).pnl.agg(["sum", "count"]); rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(g), (B, len(g))); bm = g["sum"].values[idx].sum(1) / g["count"].values[idx].sum(1)
    return np.round(np.percentile(bm, [2.5, 97.5]) * 100, 2), (bm <= 0).mean()


def line(nm, d, by="day"):
    c, p = ci(d, by)
    be = (1 - d.px - fee(d.px)).mean()
    return (f"{nm}: n={len(d)} days={d.day.nunique()} mean={d.pnl.mean()*100:+.2f}c CI{c} p1(<=0)={p:.3f} "
            f"loss={1-d.y.mean():.2%} BE-loss={be:.2%} px={d.px.mean():.4f}")


if __name__ == "__main__":
    P = panel(load_candles())
    team_end = pd.Timestamp("2026-12-04", tz="UTC")
    seen = ((P.series.isin(["KXBTC15M", "KXETH15M"]) & (P.close_time >= "2026-10-01")) |
            (P.series.isin(["KXSOL15M", "KXXRP15M"]) & (P.close_time >= "2026-11-01"))) & (P.close_time < team_end)
    S = P[seen]
    print("=== 1. reproduction on Team 02's sample (their fill = worse of ask close / next-minute ask open)")
    d = rule(S)
    print(line("POOLED", d))
    for s in SER: print("  " + line(s, d[d.series == s]))
    print("  cluster by 15-min window (cross-asset):", ci(d, "win15")[0], " by day:", ci(d, "day")[0])
    print("  mirrored NO rule pooled (for symmetry):", end=" ")
    dn = S[(S.mid >= 1 - HI) & (S.mid < 1 - LO)].sort_values("m").groupby("ticker").head(1).copy()
    dn["px"] = 1 - dn.bid_c; dn["pnl"] = (1 - dn.y) - dn.px - fee(dn.px); print(f"{dn.pnl.mean()*100:+.2f}c n={len(dn)}")

    print("\n=== 2. execution stress on Team 02 sample")
    for mode in ("close", "team02", "next_min_high"):
        for slip in (0, 0.001, 0.002, 0.005, 0.01):
            print(f"  [{mode} +{slip*100:.1f}c] " + line("pooled", rule(S, mode, slip)))
    print("  entry minute distribution:", d.m.value_counts().sort_index().to_dict())
    print("  spread at entry (c):", ((d.ask_c - d.bid_c) * 100).describe().round(2).to_dict())

    print("\n=== 3. multiple testing")
    c, p = ci(d)
    print(f"  one-sided bootstrap p={p:.3f}; Bonferroni x28 cells -> {min(1,28*p):.2f}; x56 (both sides x 4 assets x 7 buckets) -> {min(1,56*p):.2f}")
    z = d.pnl.mean() / (d.groupby('day').pnl.sum().std() * np.sqrt(d.day.nunique()) / len(d))
    print(f"  day-clustered z={z:.2f}")

    print("\n=== 4. FRESH data never used by Team 02")
    fresh1 = P[P.series.isin(["KXSOL15M", "KXXRP15M"]) & (P.close_time >= "2026-10-05") & (P.close_time < "2026-11-01")]
    fresh2 = P[P.close_time >= team_end]
    for nm, F in (("SOL/XRP Oct 5-31", fresh1), ("all 4, Dec 4-5", fresh2), ("ALL FRESH", pd.concat([fresh1, fresh2]))):
        if len(F) == 0: print(nm, "no data"); continue
        f = rule(F)
        print("  " + line(nm, f))
        for mode, slip in (("next_min_high", 0), ("team02", 0.005)):
            print(f"     [{mode} +{slip*100:.1f}c] " + line(nm, rule(F, mode, slip)))
    allp = rule(P)
    allp.to_parquet(OUT / "crypto_fav_trades_all.parquet")
    print("\n  ALL DATA (seen + fresh): " + line("ALL", allp))
    print("  weekly means (c):", allp.groupby(allp.close_time.dt.to_period("W")).pnl.mean().mul(100).round(2).to_dict())
