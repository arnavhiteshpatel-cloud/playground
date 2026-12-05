"""Fed press conference: align market jump times with the position of the Chair's first
utterance of each word in the official transcript, to estimate how quickly the market
reacts after a word is spoken.

Assumption (stated in REPORT): speech position -> wall clock is linear between the
scheduled start (14:30:00 ET) and the time the NO markets were closed (end of presser,
Kalshi closes them ~1 min after). Residuals of this map are tens of seconds, so this gives
the *order of magnitude* of reaction lag, not a millisecond measurement. Combined with the
onset->0.99 sweep time measured directly from trade prints (02), it bounds what a delayed
home ASR pipeline could capture.
Output: data/raw/07_info_altdata/fed_timing.parquet
"""
import sys, re
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import numpy as np, pandas as pd
import pm.kalshi as k
sys.path.insert(0, str(Path(__file__).parent))
from importlib import import_module
fb = import_module("06_fed_baserate")

RAW = ROOT / "data/raw/07_info_altdata"
TR = RAW / "trades_fed"; TR.mkdir(exist_ok=True)
CUT = pd.Timestamp(k.cutoff()["trades_created_ts"])


def first_pos(word, full_text):
    """word index (in the full transcript, all speakers) of the first CHAIR occurrence"""
    txt = re.sub(r"-\n(?=[a-z])", "", full_text)
    parts = re.split(r"(?m)^([A-Z][A-Z .'’-]{2,40})\.\s", txt)
    f = fb.make_matcher(word)
    pos = len(parts[0].split())
    for i in range(1, len(parts) - 1, 2):
        body = re.sub(r"\s+", " ", parts[i + 1])
        if parts[i].startswith("CHAIR") and f(body):
            # locate within body: scan words incrementally (cheap enough)
            ws = body.split()
            for j in range(len(ws)):
                if f(" ".join(ws[max(0, j - 4): j + 1])):
                    return pos + j, None
        pos += len(parts[i + 1].split()) + 2
    return None, pos


def main():
    tr = pd.read_parquet(RAW / "fed_transcripts.parquet").set_index("date")
    mk = pd.read_parquet(RAW / "markets_mentions.parquet")
    mk = mk[(mk.series == "KXFEDMENTION")].copy()
    mk["ct"] = pd.to_datetime(mk.close_time, format="ISO8601", utc=True)
    events = sorted(mk.event_ticker.unique())[-8:]
    out = []
    for ev in events:
        g = mk[mk.event_ticker == ev]
        if not g.result.isin(["yes", "no"]).all(): continue
        end = g[g.result == "no"].ct.min()
        d_et = end.tz_convert("America/New_York")
        date = d_et.strftime("%Y%m%d")
        if date not in tr.index: print("no transcript", ev); continue
        start = pd.Timestamp(d_et.strftime("%Y-%m-%d") + " 14:30:00", tz="America/New_York").tz_convert("UTC")
        full = tr.loc[date, "text"]
        total = len(full.split())
        for m in g[g.result == "yes"].itertuples():
            fp = TR / f"{m.ticker}.parquet"
            if fp.exists():
                t = pd.read_parquet(fp)
            else:
                h = [start < CUT] if end < CUT else [False]
                rows = []
                for hh in h:
                    rows += list(k.trades(ticker=m.ticker, min_ts=int(start.timestamp()) - 1800,
                                          max_ts=int(end.timestamp()) + 60, historical=hh, cache=hh))
                t = pd.DataFrame(rows)
                if len(t):
                    t["ts"] = pd.to_datetime(t.created_time, format="ISO8601", utc=True)
                    t["p"] = t.yes_price_dollars.astype(float); t["c"] = t.count_fp.astype(float)
                    t = t[["ts", "p", "c", "taker_side"]].sort_values("ts").reset_index(drop=True)
                t.to_parquet(fp)
            if len(t) < 3: continue
            p = t.p.values
            below = np.where(p < 0.8)[0]; sf = below[-1] + 1 if len(below) else 0
            lows = np.where(p[:sf] < 0.6)[0]
            t0 = t.ts.iloc[lows[-1] + 1] if len(lows) and sf < len(t) else pd.NaT
            pos, _ = first_pos(m.yes_sub_title, full)
            pred = start + (end - start) * (pos / total) if pos is not None else pd.NaT
            post = t[t.ts >= t0] if pd.notna(t0) else t.iloc[:0]
            dt99 = (post[post.p >= .99].ts.iloc[0] - t0).total_seconds() if (post.p >= .99).any() else np.nan
            out.append({"event": ev, "word": m.yes_sub_title, "ticker": m.ticker, "start": start, "end": end,
                        "t0": t0, "pos": pos, "frac": (pos / total) if pos is not None else np.nan,
                        "pred_time": pred, "lag_vs_pred_s": (t0 - pred).total_seconds() if pd.notna(t0) and pd.notna(pred) else np.nan,
                        "t0_minus_start_s": (t0 - start).total_seconds() if pd.notna(t0) else np.nan,
                        "dt99_s": dt99, "p_before": p[lows[-1]] if len(lows) else np.nan})
        print(ev, "done", flush=True)
    df = pd.DataFrame(out)
    df.to_parquet(RAW / "fed_timing.parquet")
    pd.set_option("display.width", 220)
    print(df[["event", "word", "frac", "t0_minus_start_s", "lag_vs_pred_s", "dt99_s", "p_before"]].to_string())
    ok = df.dropna(subset=["lag_vs_pred_s"])
    print("corr(frac, t0-start) by event:")
    for ev, g in ok.groupby("event"):
        print(ev, len(g), round(np.corrcoef(g.frac, g.t0_minus_start_s)[0, 1], 3) if len(g) > 2 else None,
              "median lag vs linear-pred (s):", round(g.lag_vs_pred_s.median(), 1))


if __name__ == "__main__":
    main()
