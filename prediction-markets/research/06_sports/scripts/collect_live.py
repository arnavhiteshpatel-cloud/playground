"""Prospective collector (run every 5-15 min via cron/launchd on the Mac):
snapshots open Kalshi game-winner markets (top of book + displayed size, and full orderbook
for games starting within 3h) together with the sportsbook line ESPN currently displays
for the same game. Appends to data/raw/06_sports/live/<date>.parquet.
Usage: python collect_live.py [--books]
"""
import sys, time, json
from pathlib import Path
ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
import pandas as pd, numpy as np
from pm import kalshi
from pm.http import get_json

OUT = ROOT / "data" / "raw" / "06_sports" / "live"; OUT.mkdir(parents=True, exist_ok=True)
SER = {"KXNFLGAME": "football/nfl", "KXNBAGAME": "basketball/nba", "KXNHLGAME": "hockey/nhl", "KXMLBGAME": "baseball/mlb"}


def main(books=False):
    now = time.time(); rows = []
    for s, path in SER.items():
        ms = list(kalshi.markets(series_ticker=s, status="open"))
        espn = {}
        try:
            sb = get_json(f"https://site.api.espn.com/apis/site/v2/sports/{path}/scoreboard")
            for g in sb.get("events", []):
                c = g["competitions"][0]; o = (c.get("odds") or [{}])[0]
                for t in c["competitors"]:
                    espn[(t["team"].get("location"), t["team"].get("shortDisplayName"))] = dict(
                        espn_id=g["id"], espn_start=g["date"], home_away=t["homeAway"], provider=(o.get("provider") or {}).get("name"),
                        ml=(o.get(t["homeAway"] + "TeamOdds") or {}).get("moneyLine"))
        except Exception as e:
            print("espn err", s, e)
        for m in ms:
            sub = m.get("yes_sub_title") or ""
            e = next((v for (loc, nm), v in espn.items() if sub and (sub == loc or sub == nm or (loc or "").startswith(sub))), {})
            rec = dict(snap_ts=now, series=s, ticker=m["ticker"], event_ticker=m["event_ticker"], team=sub,
                       yes_bid=float(m.get("yes_bid_dollars") or np.nan), yes_ask=float(m.get("yes_ask_dollars") or np.nan),
                       bid_size=float(m.get("yes_bid_size_fp") or np.nan), ask_size=float(m.get("yes_ask_size_fp") or np.nan),
                       volume=float(m.get("volume_fp") or 0), exp=m.get("expected_expiration_time"), **e)
            if books and m.get("expected_expiration_time"):
                st = kalshi.to_ts(m["expected_expiration_time"]) - 3 * 3600
                if 0 < st - now < 3 * 3600:
                    ob = kalshi.orderbook(m["ticker"]).get("orderbook_fp") or {}
                    rec["orderbook"] = json.dumps(ob)
            rows.append(rec)
    df = pd.DataFrame(rows)
    fn = OUT / f"{time.strftime('%Y%m%d', time.gmtime(now))}_{int(now)}.parquet"
    df.to_parquet(fn); print(fn, len(df))


if __name__ == "__main__":
    main("--books" in sys.argv)
