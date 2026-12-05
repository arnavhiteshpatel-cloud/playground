"""Fed-Chair press-conference mention markets (KXFEDMENTION): are pre-event prices
calibrated vs. base rates computed from the Chair's past press-conference transcripts?

Inputs: markets_mentions.parquet (01), mention_candles_hourly.parquet (05),
        fed_transcripts.parquet (03; federalreserve.gov PDFs).
Steps
 1. Parse each transcript into Chair-only text (speaker labels 'CHAIR POWELL.' etc.).
 2. word matcher (exact word/phrase, plural/possessive allowed, '/' = alternatives).
    Sanity check: matcher on the SAME-day transcript vs Kalshi's settled result.
 3. Base rate for each market = share of the previous K pressers (any chair) whose Chair
    text contains the word; also a 'same chair' variant.
 4. Decision quote = last hourly candle ending at or before 17:00 ET on presser day
    (pressers start 14:30 ET) -> executable yes_ask / yes_bid.
 5. Strategy: buy YES at ask if p_model - ask > e ; buy NO at 1-bid if bid - p_model > e.
    Kalshi taker fee 0.07*P*(1-P) per contract (series fee_type quadratic, mult 1).
    Train = events in 2025, test = events in 2026 (touched once).
Output: data/raw/07_info_altdata/fed_baserate_panel.parquet, printed summary.
"""
import sys, re, io
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import numpy as np, pandas as pd
from pm.stats import bootstrap_ci

RAW = ROOT / "data/raw/07_info_altdata"
K = 8
SUF = r"(?:s|es|'s|’s|s'|s’)?"


def chair_text(txt):
    txt = re.sub(r"-\n(?=[a-z])", "", txt)
    parts = re.split(r"(?m)^([A-Z][A-Z .'’-]{2,40})\.\s", txt)
    out = []
    # parts = [pre, label1, body1, label2, body2, ...]
    for i in range(1, len(parts) - 1, 2):
        if parts[i].startswith("CHAIR"):
            out.append(parts[i + 1])
    s = " ".join(out)
    return re.sub(r"\s+", " ", s)


def make_matcher(word):
    alts = [a.strip() for a in re.split(r"\s*/\s*", word) if a.strip()]
    pats = []
    for a in alts:
        toks = [re.escape(t) for t in a.split()]
        body = r"[\s-]+".join(toks)
        flags = 0 if (a.isupper() and len(a) <= 4) else re.I
        pats.append(re.compile(r"(?<![A-Za-z])" + body + SUF + r"(?![A-Za-z])", flags))
    return lambda text: any(p.search(text) for p in pats)


def main():
    tr = pd.read_parquet(RAW / "fed_transcripts.parquet")
    tr["chair"] = tr.text.map(chair_text)
    tr["who"] = tr.text.str.extract(r"(?m)^(CHAIR(?:MAN)? [A-Z]+)\.")[0].str.replace("CHAIRMAN", "CHAIR")
    tr = tr.sort_values("date").reset_index(drop=True)
    mk = pd.read_parquet(RAW / "markets_mentions.parquet")
    mk = mk[(mk.series == "KXFEDMENTION") & mk.result.isin(["yes", "no"])].copy()
    mk["ct"] = pd.to_datetime(mk.close_time, format="ISO8601", utc=True)
    ev_date = mk.groupby("event_ticker").ct.max().dt.tz_convert("America/New_York").dt.strftime("%Y%m%d")
    tds = sorted(tr.date)
    def snap(d):  # presser date = latest transcript date within 3 days before market close
        c = [t for t in tds if t <= d and (pd.Timestamp(d) - pd.Timestamp(t)).days <= 3]
        return c[-1] if c else d
    mk["date"] = mk.event_ticker.map(ev_date).map(snap)
    mk = mk[~mk.yes_sub_title.str.contains("does not qualify", case=False, na=False)]
    print("events", mk.event_ticker.nunique(), "markets", len(mk),
          "transcripts available for", mk.date.isin(tr.date).mean())
    rows = []
    for m in mk.itertuples():
        f = make_matcher(m.yes_sub_title)
        prev = tr[tr.date < m.date].tail(K)
        same = tr[tr.date == m.date]
        cur_who = same.who.iloc[0] if len(same) else None
        prev_same = tr[(tr.date < m.date) & (tr.who == cur_who)].tail(K) if cur_who else prev.iloc[:0]
        hits = [f(x) for x in prev.chair]
        hits_s = [f(x) for x in prev_same.chair]
        rows.append({"ticker": m.ticker, "event": m.event_ticker, "date": m.date, "word": m.yes_sub_title,
                     "y": int(m.result == "yes"), "vol": m.volume_fp,
                     "said_same_day_transcript": (int(f(same.chair.iloc[0])) if len(same) else np.nan),
                     "base_k": np.mean(hits) if hits else np.nan, "n_k": len(hits),
                     "base_same_chair": np.mean(hits_s) if hits_s else np.nan, "n_same": len(hits_s)})
    df = pd.DataFrame(rows)
    ok = df.said_same_day_transcript.notna()
    print("matcher vs Kalshi settlement agreement:",
          round((df[ok].said_same_day_transcript == df[ok].y).mean(), 3), "n", ok.sum())
    print(df[ok & (df.said_same_day_transcript != df.y)][["event", "word", "y", "said_same_day_transcript"]].to_string())
    # quotes
    c = pd.read_parquet(RAW / "mention_candles_hourly.parquet")
    c = c[c.ticker.isin(df.ticker)]
    q = []
    for t, g in c.groupby("ticker"):
        d = df.loc[df.ticker == t, "date"].iloc[0]
        dec = pd.Timestamp(d + " 13:00", tz="America/New_York").tz_convert("UTC").timestamp()
        g = g[(g.end_ts <= dec) & (g.end_ts > dec - 6 * 3600)].sort_values("end_ts")
        g = g[(g.ask_close > 0) & (g.ask_close < 1) & (g.bid_close > 0)]
        if len(g):
            r = g.iloc[-1]; q.append({"ticker": t, "ask": r.ask_close, "bid": r.bid_close})
    df = df.merge(pd.DataFrame(q), on="ticker", how="left")
    df.to_parquet(RAW / "fed_baserate_panel.parquet")
    d = df.dropna(subset=["ask", "bid", "base_k"]).copy()
    d["mid"] = (d.ask + d.bid) / 2
    d["year"] = d.date.str[:4]
    print("with quotes:", len(d), "events", d.event.nunique())
    print("Brier mid", round(((d.mid - d.y) ** 2).mean(), 4), " Brier base_k", round(((d.base_k - d.y) ** 2).mean(), 4))
    for model in ["base_k", "base_same_chair"]:
        dd = d.dropna(subset=[model])
        print(f"[{model}] n={len(dd)} Brier model={((dd[model]-dd.y)**2).mean():.4f} mid={((dd.mid-dd.y)**2).mean():.4f}")
        X = np.c_[dd.mid, dd[model]]
        # does the model add information beyond the market? logistic on logit(mid), model
        import statsmodels.api as sm
        lg = lambda p: np.log(np.clip(p, .02, .98) / (1 - np.clip(p, .02, .98)))
        Z = sm.add_constant(np.c_[lg(dd.mid), lg(dd[model].clip(.05, .95))])
        try:
            r = sm.Logit(dd.y.values, Z).fit(disp=0)
            print("  logit coefs [const, logit(mid), logit(model)]", r.params.round(3), "p", r.pvalues.round(3))
        except Exception as e:
            print("  logit failed", e)
    fee = lambda p: 0.07 * p * (1 - p)
    def pnl(dd, model, e):
        out = []
        for r in dd.itertuples():
            pm = getattr(r, model)
            if pm - r.ask > e:
                out.append((r.date, (r.y - r.ask) - fee(r.ask)))
            elif r.bid - pm > e:
                out.append((r.date, ((1 - r.y) - (1 - r.bid)) - fee(r.bid)))
        return pd.DataFrame(out, columns=["date", "pnl"])
    print("\nThreshold sweep on TRAIN (2025) -> chosen e applied once to TEST (2026); per-contract PnL")
    for model in ["base_k", "base_same_chair"]:
        dd = d.dropna(subset=[model])
        tr_, te_ = dd[dd.year == "2025"], dd[dd.year == "2026"]
        best = None
        for e in [0.05, 0.10, 0.15, 0.20, 0.30]:
            p = pnl(tr_, model, e)
            m_ = p.pnl.mean() if len(p) else np.nan
            print(f"  {model} e={e:.2f} train n={len(p)} mean/ctr={m_:.4f}")
            if len(p) >= 20 and (best is None or m_ > best[1]): best = (e, m_)
        if best:
            p = pnl(te_, model, best[0])
            ci = bootstrap_ci(p.pnl.values) if len(p) else (np.nan, np.nan)
            print(f"  ==> TEST {model} e={best[0]} n={len(p)} mean/ctr={p.pnl.mean():.4f} CI95={np.round(ci,4)} total/ctr-unit={p.pnl.sum():.2f}")
    # naive baselines on all data
    for name, cond in [("buy NO on all", None)]:
        p = (1 - d.y) - (1 - d.bid) - fee(d.bid)
        print(f"baseline {name}: n={len(d)} mean/ctr={p.mean():.4f} CI={np.round(bootstrap_ci(p.values),4)}")
    # calibration by mid bucket
    d["b"] = pd.cut(d.mid, [0, .1, .2, .35, .5, .65, .8, .9, 1])
    print(d.groupby("b", observed=True).agg(n=("y", "size"), mid=("mid", "mean"), yes=("y", "mean"), base=("base_k", "mean")).round(3))


if __name__ == "__main__":
    main()
