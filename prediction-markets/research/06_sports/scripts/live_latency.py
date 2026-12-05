"""LIVE latency experiment (prospective, real-time): poll public ESPN scoreboards (~1 s per
league) and Kalshi live data (GET /live_data/batch, every ~6 s) during tonight's games, and
log the first time each source shows a new score. Afterwards, `--trades` pulls Kalshi trade
prints around each detected score so we can see whether the market had already moved.
Usage: python live_latency.py MINUTES      |  python live_latency.py --trades
Output: data/raw/06_sports/live_latency_{espn,kalshi}.parquet, live_latency_trades.parquet
"""
import sys, time, json, re
from pathlib import Path
ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
import pandas as pd, numpy as np
from pm import kalshi
from pm.http import get_json

OUT = ROOT / "data" / "raw" / "06_sports"
LG = {"nhl": ("hockey/nhl", "KXNHLGAME", "hockey_match"), "nba": ("basketball/nba", "KXNBAGAME", "basketball_game")}


def norm(s): return re.sub(r"[^a-z]", "", (s or "").lower())


def kalshi_games():
    """today's Kalshi milestones + open game-winner markets for NHL/NBA"""
    out = {}
    since = time.strftime("%Y-%m-%dT00:00:00Z", time.gmtime(time.time() - 12 * 3600))
    for lg, (_, ser, ty) in LG.items():
        d = get_json(f"{kalshi.BASE}/milestones", {"limit": 200, "type": ty, "minimum_start_date": since})
        mk = list(kalshi.markets(series_ticker=ser, status="open"))
        bye = {}
        for m in mk: bye.setdefault(m["event_ticker"], []).append(m)
        for m in d.get("milestones", []):
            et = (m.get("details") or {}).get("main_game_event_ticker")
            if (m.get("details") or {}).get("league", "").upper() != lg.upper() or et not in bye: continue
            st = pd.Timestamp(m.get("start_date")).timestamp()
            if not (time.time() - 4 * 3600 < st < time.time() + 3 * 3600): continue
            out[m["id"]] = dict(league=lg, event_ticker=et, title=m.get("title"), start=m.get("start_date"),
                                markets={x["ticker"]: x.get("yes_sub_title") for x in bye[et]})
    return out


def run(minutes):
    import threading
    kg = kalshi_games()
    print("kalshi games", len(kg), [v["title"] for v in kg.values()], flush=True)
    json.dump(kg, open(OUT / "live_latency_games.json", "w"))
    last_e, last_k, E, K = {}, {}, [], []
    t_end = time.time() + minutes * 60

    def espn_loop(lg, path):
        while time.time() < t_end:
            try:
                sb = get_json(f"https://site.api.espn.com/apis/site/v2/sports/{path}/scoreboard", timeout=10, max_retries=2)
            except Exception as ex:
                print("espn err", str(ex)[:100], flush=True); continue
            now = time.time()
            for g in sb.get("events", []):
                c = g["competitions"][0]; t = {x["homeAway"]: x for x in c["competitors"]}
                sc = (t["home"].get("score"), t["away"].get("score"))
                if last_e.get(g["id"]) != sc:
                    if g["id"] in last_e:
                        E.append(dict(league=lg, espn_id=g["id"], name=g["name"], detect_ts=now, home=sc[0], away=sc[1],
                                      prev=json.dumps(last_e[g["id"]]), clock=g["status"].get("displayClock"),
                                      period=g["status"].get("period"), home_loc=t["home"]["team"].get("location"),
                                      away_loc=t["away"]["team"].get("location"),
                                      home_name=t["home"]["team"].get("shortDisplayName"), away_name=t["away"]["team"].get("shortDisplayName")))
                        print("ESPN", lg, g["name"], sc, time.strftime("%H:%M:%S", time.gmtime(now)), flush=True)
                    last_e[g["id"]] = sc

    def kalshi_loop():
        while time.time() < t_end and kg:
            t0 = time.time()
            try:
                d = get_json(f"{kalshi.BASE}/live_data/batch", {"milestone_ids": list(kg)}, timeout=10, max_retries=2)
                now = time.time()
                for x in d.get("live_datas") or []:
                    det = x.get("details") or {}
                    sc = (det.get("home_points"), det.get("away_points")); mid = x.get("milestone_id")
                    if last_k.get(mid) != sc:
                        if mid in last_k:
                            K.append(dict(milestone_id=mid, detect_ts=now, req_start=t0, home=sc[0], away=sc[1], status=det.get("status"),
                                          score_last_updated_ts=det.get("score_last_updated_ts"), last_updated_ts=det.get("last_updated_ts"),
                                          delayed=det.get("live_data_delayed"), **{k: kg[mid][k] for k in ("league", "event_ticker", "title")}))
                            print("KALSHI", kg[mid]["title"], sc, time.strftime("%H:%M:%S", time.gmtime(now)), flush=True)
                        last_k[mid] = sc
            except Exception as ex:
                print("kalshi err", str(ex)[:200], flush=True)
            time.sleep(max(0, 5 - (time.time() - t0)))

    th = [threading.Thread(target=espn_loop, args=(lg, p), daemon=True) for lg, (p, _, _) in LG.items()] + \
         [threading.Thread(target=kalshi_loop, daemon=True)]
    for t in th: t.start()
    while time.time() < t_end:
        time.sleep(15)
        pd.DataFrame(E).to_parquet(OUT / "live_latency_espn.parquet"); pd.DataFrame(K).to_parquet(OUT / "live_latency_kalshi.parquet")
    pd.DataFrame(E).to_parquet(OUT / "live_latency_espn.parquet"); pd.DataFrame(K).to_parquet(OUT / "live_latency_kalshi.parquet")


def trades():
    kg = json.load(open(OUT / "live_latency_games.json"))
    E = pd.read_parquet(OUT / "live_latency_espn.parquet")
    rows = []
    for e in E.itertuples():
        # match ESPN game -> Kalshi event by team location/name in yes_sub_title
        cand = [(mid, v) for mid, v in kg.items() if v["league"] == e.league and
                all(any(norm(s) and (norm(s) in (norm(loc), norm(nm)) or norm(loc).startswith(norm(s))) for s in v["markets"].values())
                    for loc, nm in ((e.home_loc, e.home_name), (e.away_loc, e.away_name)))]
        if not cand: continue
        mid, v = cand[0]
        tk = [t for t, s in v["markets"].items() if norm(s) and (norm(s) in (norm(e.home_loc), norm(e.home_name)) or norm(e.home_loc).startswith(norm(s)))]
        if not tk: continue
        for t in kalshi.trades(ticker=tk[0], min_ts=int(e.detect_ts) - 180, max_ts=int(e.detect_ts) + 120, historical=False):
            rows.append(dict(espn_id=e.espn_id, detect_ts=e.detect_ts, ticker=tk[0], milestone_id=mid,
                             ts=pd.Timestamp(t["created_time"]).timestamp(), p=float(t["yes_price_dollars"]), q=float(t["count_fp"])))
        print(e.name, tk[0], len(rows), flush=True)
    pd.DataFrame(rows).to_parquet(OUT / "live_latency_trades.parquet")


if __name__ == "__main__":
    if sys.argv[1] == "--trades": trades()
    else: run(float(sys.argv[1]))
