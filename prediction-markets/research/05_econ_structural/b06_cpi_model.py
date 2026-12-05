"""Part B: Kalshi monthly CPI / core CPI 'MoM above X%' markets vs the Cleveland Fed inflation nowcast.

Decision times: 24 h and 7 days before market close (close ~5 min before the 8:30 ET BLS release).
Nowcast used: latest Cleveland Fed nowcast for the target month dated strictly BEFORE the decision's
calendar date (nowcasts are posted ~10:30 ET; this avoids look-ahead).
Model: P(printed MoM > X) = P(actual >= X + 0.05) with actual ~ Normal(nowcast + bias, sigma), bias and
sigma = mean/std of (Cleveland 'Actual' - nowcast at the same horizon) over all target months whose
release date is before the decision date (expanding window, from 2013). Settlement value from Kalshi
expiration_value. Executable prices: hourly candle (conservative within the decision hour).
Trading: buy YES if p - ask - fee > theta, buy NO if (1-p) - (1-bid) - fee > theta. theta fixed a priori
at 0.05 (sensitivity reported). Fees: taker 0.07 p(1-p), direct member rounding.
Splits: VALIDATION = events closing 2022-12..2024-12, TEST = 2025-01..2026-11 (touched once).
"""
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import numpy as np, pandas as pd
from scipy import stats
from pm.stats import bootstrap_ci, summarize_trades
from pm.fees_verified import kalshi_fee

RAW = ROOT / "data/raw/05_econ_structural"
OUTD = ROOT / "research/05_econ_structural/out"; OUTD.mkdir(exist_ok=True)
NC = pd.read_parquet(RAW / "cleveland_nowcast_month.parquet")
MON = {m: i + 1 for i, m in enumerate(["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"])}
THETA = 0.05


def target_month(ev):
    s = ev.split("-")[1]
    return f"20{s[:2]}-{MON[s[2:5]]:02d}"


def run(series, ncname):
    mk = pd.read_parquet(RAW / f"mk_{series}.parquet")
    cd = pd.read_parquet(RAW / f"cd_{series}_p60.parquet")
    mk = mk[mk.strike_type == "greater"].copy()
    mk["tm"] = mk.event_ticker.map(target_month)
    mk["xv"] = pd.to_numeric(mk.expiration_value.astype(str).str.replace("%", ""), errors="coerce")
    mk["close"] = pd.to_datetime(mk.close_time, format="ISO8601")
    nc = NC[NC.series == ncname].sort_values("asof_date")
    act = NC[NC.series == "Actual " + ncname].groupby("target_month").agg(actual=("value", "last"), rel=("asof_date", "first"))
    cdg = dict(tuple(cd.groupby("ticker")))
    rows = []
    for H, lab in [(24, "1d"), (24 * 7, "7d")]:
        # horizon-specific error history: actual - nowcast as of (release - H)
        hist = []
        for tm, a in act.iterrows():
            n = nc[(nc.target_month == tm) & (nc.asof_date < a.rel - pd.Timedelta(hours=H))]
            if len(n): hist.append({"tm": tm, "rel": a.rel, "err": a.actual - n.value.iloc[-1]})
        hist = pd.DataFrame(hist)
        for r in mk.itertuples():
            dec = r.close - pd.Timedelta(hours=H); dts = dec.timestamp()
            n = nc[(nc.target_month == r.tm) & (nc.asof_date < dec.tz_localize(None).normalize())]
            hh = hist[hist.rel < dec.tz_localize(None).normalize()]
            if not len(n) or len(hh) < 24: continue
            mu = n.value.iloc[-1] + hh.err.mean(); sd = hh.err.std()
            p = 1 - stats.norm.cdf((r.floor_strike + 0.05 - mu) / sd)
            c = cdg.get(r.ticker)
            if c is None: continue
            c = c[c.ts <= dts].sort_values("ts")
            if not len(c): continue
            last = c.iloc[-1]
            if last.ts == dts // 3600 * 3600:
                bid = np.nanmin([last.bid_o, last.bid_c]); ask = np.nanmax([last.ask_o, last.ask_c])
            else:
                bid, ask = last.bid_c, last.ask_c
            bid = 0.0 if not np.isfinite(bid) or bid <= 0 else bid
            ask = 1.0 if not np.isfinite(ask) or ask <= 0 or ask >= 1 else ask
            rows.append({"series": series, "h": lab, "event": r.event_ticker, "ticker": r.ticker, "close": r.close,
                         "X": r.floor_strike, "nowcast": n.value.iloc[-1], "mu": mu, "sd": sd, "p": p,
                         "bid": bid, "ask": ask, "yes": 1.0 if r.result == "yes" else 0.0, "xv": r.xv})
    return pd.DataFrame(rows)


def trades(m, theta):
    out = []
    for r in m.itertuples():
        fy = kalshi_fee(r.ask, 1) if r.ask < 1 else 9
        fn = kalshi_fee(1 - r.bid, 1) if r.bid > 0 else 9
        ey = r.p - r.ask - fy; en = (1 - r.p) - (1 - r.bid) - fn
        if ey > theta and ey >= en:
            out.append({"event": r.event, "close": r.close, "side": "yes", "edge": ey, "pnl": r.yes - r.ask - fy})
        elif en > theta:
            out.append({"event": r.event, "close": r.close, "side": "no", "edge": en, "pnl": (1 - r.yes) - (1 - r.bid) - fn})
    return pd.DataFrame(out)


M = pd.concat([run(s, n) for s, n in [("KXCPI", "CPI Inflation"), ("KXCPICORE", "Core CPI Inflation")]
               if (RAW / f"cd_{s}_p60.parquet").exists()], ignore_index=True)
M.to_csv(OUTD / "cpi_model_vs_market.csv", index=False)
M["mid"] = (M.bid + M.ask) / 2
M["period"] = np.where(M.close < pd.Timestamp("2025-01-01", tz="UTC"), "val", "test")
summ = []
for (s, h, per), g in M.groupby(["series", "h", "period"]):
    g2 = g[(g.ask < 1) & (g.bid > 0)]
    row = {"series": s, "h": h, "period": per, "n_markets": len(g2), "n_events": g2.event.nunique(),
           "brier_model": ((g2.p - g2.yes) ** 2).mean(), "brier_mid": ((g2.mid - g2.yes) ** 2).mean(),
           "logloss_model": -np.mean(g2.yes * np.log(np.clip(g2.p, 1e-3, 1)) + (1 - g2.yes) * np.log(np.clip(1 - g2.p, 1e-3, 1))),
           "logloss_mid": -np.mean(g2.yes * np.log(np.clip(g2.mid, 1e-3, 1)) + (1 - g2.yes) * np.log(np.clip(1 - g2.mid, 1e-3, 1)))}
    for th in [0.0, 0.05, 0.10]:
        t = trades(g2, th)
        row[f"n_tr_{th}"] = len(t); row[f"pnl_{th}"] = t.pnl.sum() if len(t) else 0.0
        if th == THETA and len(t):
            ev = t.groupby("event").pnl.sum()
            row["pnl_ci_by_event"] = bootstrap_ci(ev.values)
    summ.append(row)
S = pd.DataFrame(summ); pd.set_option("display.width", 250)
print(S.round(4).to_string()); S.to_csv(OUTD / "cpi_summary.csv", index=False)
