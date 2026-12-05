"""Shared loading / fee / categorisation helpers for team 08."""
import glob, json, math
from pathlib import Path
import numpy as np
import pandas as pd
ROOT = Path(__file__).resolve().parents[2]
D = ROOT / "data/raw/08_calibration_mm"
WINDOW = 3600

TAKER_COEF, MAKER_COEF = 0.07, 0.0175   # Kalshi general fee factors (see REPORT: sources)


def series_meta():
    s = json.load(open(D / "series_list.json"))
    return pd.DataFrame([{"series": x["ticker"], "category": x.get("category"), "fee_type": x.get("fee_type"),
                          "fee_multiplier": x.get("fee_multiplier", 1)} for x in s])


def load_trades():
    fs = sorted(glob.glob(str(D / "chunks/*.parquet")))
    df = pd.concat([pd.read_parquet(f) for f in fs], ignore_index=True)
    df = df[df.ticker.notna()].copy()
    df["ts"] = pd.to_datetime(df.created_time, format="ISO8601", utc=True)
    df["t"] = (df.ts - pd.Timestamp(0, tz="UTC")).dt.total_seconds()   # pandas3: datetime64[us]!
    df["yes_price"] = df.yes_price_dollars.astype(float)
    df["count"] = df.count_fp.astype(float)
    side = df["taker_outcome_side"].fillna(df.get("taker_side"))
    df["taker_yes"] = side.eq("yes")
    # chunk duration: newest <=1000 prints in [chunk_t, chunk_t+WINDOW]
    g = df.groupby("chunk")
    tmin = g.t.transform("min"); n = g.t.transform("size")
    end = df.chunk_t + WINDOW
    dur = np.where(n >= 1000, end - tmin, WINDOW)
    df["chunk_dur"] = np.maximum(dur, 1.0)
    df["w_rate"] = 1.0 / df.chunk_dur          # trade-count weight (tape intensity)
    df["mve"] = df.ticker.str.startswith("KXMVE")
    return df


def load_markets():
    fs = [D / "markets.parquet"] + sorted((D / "markets_parts").glob("*.parquet"))
    m = pd.concat([pd.read_parquet(f) for f in fs if f.exists()], ignore_index=True).drop_duplicates("ticker", keep="last")
    m["settle_val"] = pd.to_numeric(m.settlement_value_dollars, errors="coerce")
    m.loc[m.settle_val.isna() & m.result.eq("yes"), "settle_val"] = 1.0
    m.loc[m.settle_val.isna() & m.result.eq("no"), "settle_val"] = 0.0
    m["close_t"] = (pd.to_datetime(m.close_time, utc=True, format="ISO8601") - pd.Timestamp(0, tz="UTC")).dt.total_seconds()
    m["series"] = m.event_ticker.str.split("-").str[0]
    return m


def merged(include_mve=True):
    tr = load_trades()
    m = load_markets()
    s = series_meta()
    x = tr.merge(m[["ticker", "event_ticker", "series", "status", "result", "settle_val", "close_t",
                    "price_level_structure", "market_type", "title"]], on="ticker", how="inner")
    x = x[x.settle_val.notna() & x.result.isin(["yes", "no"])]
    x = x.merge(s, on="series", how="left")
    x.loc[x.mve, "category"] = "Combos (MVE)"
    x["category"] = x.category.fillna("Unknown")
    x["fee_type"] = x.fee_type.fillna("quadratic")
    x["fee_multiplier"] = x.fee_multiplier.fillna(1.0)
    if not include_mve:
        x = x[~x.mve]
    # taker perspective
    x["p_taker"] = np.where(x.taker_yes, x.yes_price, 1 - x.yes_price)
    x["v_taker"] = np.where(x.taker_yes, x.settle_val, 1 - x.settle_val)
    pq = x.yes_price * (1 - x.yes_price)
    x["fee_taker"] = TAKER_COEF * x.fee_multiplier * pq
    mk = np.select([x.fee_type.eq("quadratic_with_maker_fees"), x.fee_type.eq("quadratic_with_combo_maker_fees")],
                   [MAKER_COEF, 2 * MAKER_COEF], 0.0)        # combo maker multiplier 0.5 (Team 01 FEES.md)
    x["fee_maker"] = mk * x.fee_multiplier * pq
    x["gross_taker"] = x.v_taker - x.p_taker           # $ per contract
    x["net_taker"] = x.gross_taker - x.fee_taker
    x["gross_maker"] = -x.gross_taker
    x["net_maker"] = x.gross_maker - x.fee_maker
    x["hrs_to_close"] = (x.close_t - x.t) / 3600
    x["month"] = x.ts.dt.strftime("%Y-%m")
    return x


def wmean(v, w):
    v = np.asarray(v, float); w = np.asarray(w, float)
    return float((v * w).sum() / w.sum()) if w.sum() > 0 else float("nan")


def cluster_boot(df, val, w, cluster="event_ticker", n=400, seed=0):
    """Weighted mean with a cluster (event) bootstrap 95% CI."""
    g = df.groupby(cluster)
    num = g.apply(lambda d: (d[val] * d[w]).sum(), include_groups=False).values
    den = g[w].sum().values
    if len(den) == 0 or den.sum() == 0:
        return (np.nan, np.nan, np.nan)
    rng = np.random.default_rng(seed)
    est = num.sum() / den.sum()
    k = len(den)
    bs = np.empty(n)
    for i in range(n):
        idx = rng.integers(0, k, k)
        bs[i] = num[idx].sum() / den[idx].sum()
    return (est, float(np.quantile(bs, .025)), float(np.quantile(bs, .975)))
