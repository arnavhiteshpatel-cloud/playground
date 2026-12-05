"""Mentions markets: how fast does the price go to ~0.99 once the phrase is said?

For a stratified sample of YES-resolved Mentions markets, download every trade print
(microsecond timestamps) and detect the resolution 'jump':
  t_low  = time of the last trade with yes_price < LOW (0.60) that is followed by the
           final regime (all later trades >= 0.80)
  t0     = first trade after t_low  (onset of the jump; first aggressive reaction)
  t90/95/99 = first trade at or after t0 with yes_price >= 0.90/0.95/0.99
Also: the gross 'speed pool' = sum(count*(1-yes_price)) over YES-taker trades between
t0 and t0+W (what fast reactors earned before fees), split by time since t0.
Markets whose price was already >= LOW for the hour before the jump ('anticipated')
are flagged. Output: data/raw/07_info_altdata/jumps.parquet, trades_mentions/*.parquet
"""
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import numpy as np, pandas as pd
import pm.kalshi as k

RAW = ROOT / "data/raw/07_info_altdata"
TR = RAW / "trades_mentions"; TR.mkdir(exist_ok=True)
CUT = pd.Timestamp(k.cutoff()["trades_created_ts"])
LOW = 0.60
PER_SERIES = int(sys.argv[1]) if len(sys.argv) > 1 else 12
MIN_VOL = 1500
WINDOW_H = 4


def get_trades(m) -> pd.DataFrame:
    fp = TR / f"{m.ticker}_w{WINDOW_H}.parquet"
    if fp.exists():
        return pd.read_parquet(fp)
    close = pd.Timestamp(m.close_time)
    opn = pd.Timestamp(m.open_time)
    tiers = []
    if opn < CUT: tiers.append(True)
    if close >= CUT - pd.Timedelta(days=1): tiers.append(False)
    rows = []
    # only the last WINDOW_H hours before close: the resolution jump of an early-closing /
    # broadcast market happens there; keeps request count low on the shared rate budget
    min_ts = int((close - pd.Timedelta(hours=WINDOW_H)).timestamp())
    max_ts = int((close + pd.Timedelta(minutes=5)).timestamp())
    if close - pd.Timedelta(hours=WINDOW_H) >= CUT: tiers = [False]
    for h in tiers:
        rows += list(k.trades(ticker=m.ticker, min_ts=min_ts, max_ts=max_ts, historical=h, cache=h))
    df = pd.DataFrame(rows)
    if len(df):
        df = df.drop_duplicates("trade_id")
        df["ts"] = pd.to_datetime(df.created_time, format="ISO8601", utc=True)
        df["p"] = df.yes_price_dollars.astype(float)
        df["c"] = df.count_fp.astype(float)
        df = df[["ts", "p", "c", "taker_side"]].sort_values("ts").reset_index(drop=True)
    df.to_parquet(fp)
    return df


def analyze(m, df):
    if len(df) < 5: return None
    p = df.p.values; ts = df.ts.values
    # final regime: suffix where all prices >= 0.80
    below = np.where(p < 0.80)[0]
    start_final = below[-1] + 1 if len(below) else 0
    if start_final >= len(df): return None
    lows = np.where(p[:start_final] < LOW)[0]
    if len(lows) == 0:
        return {"anticipated": True}
    il = lows[-1]
    i0 = il + 1
    t0 = df.ts.iloc[i0]
    tl = df.ts.iloc[il]
    pre = df[(df.ts >= t0 - pd.Timedelta(minutes=10)) & (df.ts < t0)]
    p_pre = float(np.average(pre.p, weights=pre.c)) if len(pre) else float(p[il])
    out = {"anticipated": False, "t_low": tl, "t0": t0, "p_low": float(p[il]), "p_pre10m": p_pre,
           "gap_low_to_t0_s": (t0 - tl).total_seconds()}
    post = df.iloc[i0:]
    for th in (0.90, 0.95, 0.99):
        hit = post[post.p >= th]
        out[f"dt{int(th*100)}_s"] = (hit.ts.iloc[0] - t0).total_seconds() if len(hit) else np.nan
    # speed pool by window since t0 (yes-taker buys, gross profit if resolved yes)
    y = post[post.taker_side == "yes"].copy()
    y["dt"] = (y.ts - t0).dt.total_seconds()
    y["gross"] = y.c * (1 - y.p)
    y["fee"] = 0.07 * y.c * y.p * (1 - y.p)
    for w in (1, 3, 10, 30, 60, 300):
        s = y[y.dt <= w]
        out[f"pool_gross_{w}s"] = float(s.gross.sum())
        out[f"pool_net_{w}s"] = float((s.gross - s.fee).sum())
        out[f"pool_ctr_{w}s"] = float(s.c.sum())
    # contracts bought by yes-takers below 0.90 after t0 and how late
    lt90 = y[y.p < 0.90]
    out["ctr_below90_after_t0"] = float(lt90.c.sum())
    out["last_below90_dt_s"] = float(lt90.dt.max()) if len(lt90) else np.nan
    out["n_trades_first10s"] = int(((post.ts - t0).dt.total_seconds() <= 10).sum())
    out["close_minus_t0_s"] = (pd.Timestamp(m.close_time) - t0).total_seconds()
    return out


def main():
    mk = pd.read_parquet(RAW / "markets_mentions.parquet")
    mk = mk[(mk.result == "yes") & (mk.volume_fp >= MIN_VOL)]
    sv = mk.groupby("series").volume_fp.sum().sort_values(ascending=False)
    top = sv.index[:60]
    samp = []
    rng = np.random.default_rng(7)
    for s in top:
        g = mk[mk.series == s]
        # prefer recent (live tier, Oct-Dec 2026) plus some older
        g = g.sort_values("close_time", ascending=False)
        n = min(PER_SERIES, len(g))
        idx = list(range(min(n // 2, len(g))))
        rest = list(range(len(idx), len(g)))
        if rest and n - len(idx) > 0:
            idx += list(rng.choice(rest, size=min(n - len(idx), len(rest)), replace=False))
        samp.append(g.iloc[idx])
    samp = pd.concat(samp)
    print(len(samp), "markets to fetch", flush=True)
    res = []
    for j, m in enumerate(samp.itertuples()):
        try:
            df = get_trades(m)
        except Exception as e:
            print("ERR", m.ticker, e, flush=True); continue
        a = analyze(m, df)
        if a is None: continue
        a.update({"ticker": m.ticker, "series": m.series, "event": m.event_ticker, "word": m.yes_sub_title,
                  "volume": m.volume_fp, "close_time": m.close_time, "can_close_early": m.can_close_early,
                  "n_trades": len(df)})
        res.append(a)
        if j % 20 == 0: print(j, m.ticker, flush=True)
    out = pd.DataFrame(res)
    out.to_parquet(RAW / "jumps.parquet")
    print("saved", len(out))


if __name__ == "__main__":
    main()
