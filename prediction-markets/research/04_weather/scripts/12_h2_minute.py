"""H2 drill-down with 1-minute candles: for dead-bracket signals where the hourly quote before the
METAR still had bid >= 0.05, fetch 1-min event candles around the METAR time and measure how fast
the bid collapsed relative to the METAR observation time (obs 'valid' time; METARs are typically
disseminated 1-3 min after valid time)."""
from common import *
from pm import kalshi
from pm.http import get_json

R = pd.read_parquet(D / "h2_signals.parquet")
S = R[(R.side == "no") & (R.margin == 0) & (R.bid_pre >= 0.05)].copy()
NMAX = int(sys.argv[1]) if len(sys.argv) > 1 else 120
if len(S) > NMAX:   # random sample (seeded) to limit API load
    S = S.sample(NMAX, random_state=0)
print("signals analysed:", len(S))
mk = load_markets().set_index("ticker")
out = []
for r in S.itertuples():
    ev = mk.loc[r.ticker, "event_ticker"]; ser = mk.loc[r.ticker, "series"]
    s = int((r.t_obs - pd.Timedelta(minutes=90)).timestamp()); e = int((r.t_obs + pd.Timedelta(minutes=30)).timestamp())
    try:
        d = get_json(f"{kalshi.BASE}/series/{ser}/events/{ev}/candlesticks",
                     {"start_ts": s, "end_ts": e, "period_interval": 1}, cache=True)
    except Exception as ex:
        print("ERR", ev, ex); continue
    for tk, cs in zip(d["market_tickers"], d["market_candlesticks"]):
        if tk != r.ticker: continue
        for c in cs:
            yb = c.get("yes_bid") or {}
            out.append(dict(ticker=tk, t_obs=r.t_obs, ts=pd.Timestamp(c["end_period_ts"], unit="s", tz="UTC"),
                            bid_c=float(yb.get("close_dollars") or 0), bid_h=float(yb.get("high_dollars") or 0),
                            vol=float(c.get("volume_fp") or 0)))
M = pd.DataFrame(out)
M["rel_min"] = (M.ts - M.t_obs).dt.total_seconds() / 60
M.to_parquet(D / "h2_minute.parquet", index=False)
res = []
for (tk, t0), G in M.groupby(["ticker", "t_obs"]):
    G = G.sort_values("rel_min")
    def at(m):
        x = G[G.rel_min <= m]
        return x.bid_c.iloc[-1] if len(x) else np.nan
    pre = at(-30)
    below = G[(G.bid_c < 0.02)]
    t_dead = below.rel_min.iloc[0] if len(below) else np.nan
    # first minute after which bid stays < 0.02
    res.append(dict(ticker=tk, t_obs=t0, bid_m30=pre, bid_m10=at(-10), bid_m1=at(-1), bid_p1=at(1), bid_p2=at(2),
                    bid_p3=at(3), bid_p5=at(5), bid_p10=at(10), first_min_bid_lt_2c=t_dead,
                    vol_p0_p5=G[(G.rel_min > 0) & (G.rel_min <= 5)].vol.sum()))
X = pd.DataFrame(res)
pd.set_option("display.width", 250)
print(X.to_string())
print(X[["bid_m30", "bid_m10", "bid_m1", "bid_p1", "bid_p2", "bid_p3", "bid_p5", "bid_p10", "first_min_bid_lt_2c"]].describe().round(3))
X.to_csv(ROOT / "research/04_weather/h2_minute_summary.csv", index=False)
