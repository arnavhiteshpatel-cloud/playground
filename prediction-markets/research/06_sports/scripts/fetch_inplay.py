"""In-play latency study data: for a sample of NFL games (and NBA/MLB optionally), get
Kalshi play-by-play (GET /live_data/milestone/{id}/game_stats: plays carry wall_clock =
time Kalshi's provider feed first saw the play), ESPN play-by-play wallclocks (public
summary JSON), and Kalshi trade prints in a +-5 min window around every scoring play.
Output: data/raw/06_sports/inplay_scores.parquet, inplay_trades.parquet
Usage: python fetch_inplay.py SERIES N_GAMES
"""
import sys, re, json
from pathlib import Path
ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
import pandas as pd, numpy as np
from pm import kalshi
from pm.http import get_json

OUT = ROOT / "data" / "raw" / "06_sports"
B = kalshi.BASE
ESPN = {"KXNFLGAME": "football/nfl", "KXNBAGAME": "basketball/nba", "KXMLBGAME": "baseball/mlb", "KXNHLGAME": "hockey/nhl"}
W = 240


def kalshi_scoring(series, mid):
    d = get_json(f"{B}/live_data/milestone/{mid}/game_stats", cache=True)
    pbp = (d or {}).get("pbp") or {}
    plays = []
    for p in pbp.get("periods", []):
        for x in p.get("events", []):
            if "plays" in x: plays += x["plays"]
            else: plays.append(x)
    plays = [p for p in plays if p.get("wall_clock")]
    plays.sort(key=lambda p: p.get("sequence", 0))
    out, prev = [], (0, 0)
    for p in plays:
        hs, as_ = p.get("home_points"), p.get("away_points")
        if hs is None or as_ is None: continue
        if (hs, as_) != prev and hs >= prev[0] and as_ >= prev[1]:
            out.append(dict(seq=p.get("sequence"), wc=int(p["wall_clock"]), src=p.get("wall_clock_source"),
                            home=hs, away=as_, dh=hs - prev[0], da=as_ - prev[1], desc=(p.get("description") or "")[:120]))
        prev = (max(prev[0], hs), max(prev[1], as_))
    return out


def espn_plays(series, eid):
    """scoring plays with ESPN wallclock (UTC time of the play) and score after the play"""
    try:
        sm = get_json(f"https://site.api.espn.com/apis/site/v2/sports/{ESPN[series]}/summary", {"event": eid}, cache=True)
    except Exception:
        return []
    pl = []
    for dr in (sm.get("drives") or {}).get("previous", []) or []:
        pl += dr.get("plays", [])
    pl += sm.get("plays", []) or []
    out = []
    for p in pl:
        if p.get("scoringPlay") and p.get("wallclock"):
            out.append(dict(home=p.get("homeScore"), away=p.get("awayScore"), espn_wc=pd.Timestamp(p["wallclock"]).timestamp(),
                            espn_modified=pd.Timestamp(p["modified"]).timestamp() if p.get("modified") else np.nan))
    return out


def main(series, n):
    ev = pd.read_parquet(OUT / "events.parquet")
    od = pd.read_parquet(OUT / "espn_odds.parquet") if (OUT / "espn_odds.parquet").exists() else pd.DataFrame(columns=["event_ticker", "espn_id", "home_ticker"])
    ev = ev[(ev.series == series) & ev.milestone_id.notna()].merge(od[["event_ticker", "espn_id", "home_ticker"]], on="event_ticker", how="left")
    ev = ev[ev.start_ts > pd.Timestamp("2026-08-01").timestamp()]
    ev = ev.sample(min(n, len(ev)), random_state=0)
    co = kalshi.to_ts(kalshi.cutoff()["trades_created_ts"])
    S, T = [], []
    for i, r in enumerate(ev.itertuples()):
        if not isinstance(r.espn_id, str): continue
        es = espn_plays(series, r.espn_id)
        try:
            sc = kalshi_scoring(series, r.milestone_id)
        except Exception as e:
            sc = []
        ks = {}
        for x in sc:
            ks.setdefault((x["home"], x["away"]), x["wc"]); ks.setdefault(("sw", x["away"], x["home"]), x["wc"])
        tk = r.home_ticker if isinstance(r.home_ticker, str) else r.tickers.split(",")[0]
        prev = (0, 0)
        for e in sorted(es, key=lambda x: x["espn_wc"]):
            h, a = int(e["home"]), int(e["away"])
            s = dict(event_ticker=r.event_ticker, ticker=tk, tk_is_espn_home=int(isinstance(r.home_ticker, str)),
                     espn_id=r.espn_id, wc=int(e["espn_wc"]), home=h, away=a, dh=h - prev[0], da=a - prev[1],
                     kalshi_first_seen=ks.get((h, a), ks.get(("sw", h, a), np.nan)))
            prev = (h, a)
            S.append(s)
            hist = s["wc"] < co
            for t in kalshi.trades(ticker=tk, min_ts=s["wc"] - W, max_ts=s["wc"] + W, historical=hist, cache=True):
                T.append(dict(event_ticker=r.event_ticker, ticker=tk, wc=s["wc"], ts=pd.Timestamp(t["created_time"]).timestamp(),
                              p=float(t["yes_price_dollars"]), q=float(t["count_fp"]), taker=t.get("taker_side")))
        print(i, r.event_ticker, len(es), "espn scores", len(T), "trades", flush=True)
        pd.DataFrame(S).to_parquet(OUT / f"inplay_scores_{series}.parquet")
        pd.DataFrame(T).drop_duplicates().to_parquet(OUT / f"inplay_trades_{series}.parquet")


if __name__ == "__main__":
    main(sys.argv[1], int(sys.argv[2]))
