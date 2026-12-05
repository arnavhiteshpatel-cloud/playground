"""Per (event, team-market) price snapshots at fixed offsets relative to scheduled start.
signal prices: last 1-min candle ending <= t-60s (bid_c/ask_c).
execution prices: worse of open/close within the candle covering (t-60, t]; if no candle in
that minute, the last known close (book unchanged).  Output: results/snapshots_<series>.parquet"""
import sys, json
import numpy as np, pandas as pd
from common import RAW, RES, load_candles

OFFS = [-24 * 60, -6 * 60, -60, -15, -5, 30, 60, 90, 120]  # minutes rel. to start


def team_id(cs):
    try:
        d = json.loads(cs); return list(d.values())[0] if d else None
    except Exception: return None


def main(series):
    ev = pd.read_parquet(RAW / "events.parquet"); ev = ev[ev.series == series]
    mk = pd.read_parquet(RAW / "markets.parquet", columns=["ticker", "custom_strike", "yes_sub_title"])
    tid = dict(zip(mk.ticker, mk.custom_strike.map(team_id))); sub = dict(zip(mk.ticker, mk.yes_sub_title))
    c = load_candles(series)
    if c.empty: print("no candles"); return
    c = c.sort_values(["ticker", "ts"])
    evd = ev.set_index("event_ticker")
    out = []
    for tk, g in c.groupby("ticker", sort=False):
        e = g.event_ticker.iloc[0]
        if e not in evd.index: continue
        r = evd.loc[e]; st = int(r.start_ts)
        ts = g.ts.values
        cols = {k: g[k].values for k in ["bid_o", "bid_c", "bid_l", "ask_o", "ask_c", "ask_h", "vol", "px_c"]}
        cumv = np.cumsum(np.nan_to_num(cols["vol"]))
        for off in OFFS:
            t = st + off * 60
            i_sig = np.searchsorted(ts, t - 60, side="right") - 1
            if i_sig < 0: continue
            i_ex = np.searchsorted(ts, t, side="right") - 1
            if i_ex > i_sig:  # a candle exists for (t-60, t]
                ea = max(cols["ask_o"][i_ex], cols["ask_c"][i_ex]); eb = min(cols["bid_o"][i_ex], cols["bid_c"][i_ex])
            else:
                ea = cols["ask_c"][i_sig]; eb = cols["bid_c"][i_sig]
            j60 = np.searchsorted(ts, t - 3600, side="right") - 1
            v60 = cumv[i_sig] - (cumv[j60] if j60 >= 0 else 0)
            out.append(dict(event_ticker=e, ticker=tk, series=series, start_ts=st, off=off,
                            sig_bid=cols["bid_c"][i_sig], sig_ask=cols["ask_c"][i_sig], ex_bid=eb, ex_ask=ea,
                            stale_s=t - ts[i_sig], vol60=v60, y=int(tk == r.winner),
                            is_home=(None if r.home_team_id is None else int(tid.get(tk) == r.home_team_id)),
                            team=sub.get(tk), opp=[sub.get(x) for x in r.tickers.split(",") if x != tk][0],
                            tot_vol=r.volume, season_type=r.season_type))
    df = pd.DataFrame(out)
    df.to_parquet(RES / f"snapshots_{series}.parquet")
    print(series, len(df), df.event_ticker.nunique())


if __name__ == "__main__":
    for s in sys.argv[1:]: main(s)
