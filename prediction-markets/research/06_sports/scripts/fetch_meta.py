"""Fetch sports game milestones (start times) and settled game-winner markets.
Outputs (ROOT/data/raw/06_sports/): milestones.parquet, markets.parquet
Re-runnable; historical-tier market pages are cached.
"""
import sys, json, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
import pandas as pd
from pm import kalshi
from pm.http import get_json

B = kalshi.BASE
OUT = ROOT / "data" / "raw" / "06_sports"; OUT.mkdir(parents=True, exist_ok=True)
SERIES = ["KXNFLGAME", "KXNBAGAME", "KXMLBGAME", "KXNHLGAME", "KXNCAAFGAME", "KXNCAAMBGAME"]
TYPES = ["football_game", "basketball_game", "baseball_game", "hockey_match"]


def milestones():
    rows = []
    for ty in TYPES:
        p = {"limit": 500, "type": ty, "minimum_start_date": "2025-01-01T00:00:00Z"}
        while True:
            d = get_json(f"{B}/milestones", p)
            for m in d.get("milestones", []):
                det = m.get("details", {}) or {}
                rows.append(dict(milestone_id=m["id"], type=ty, league=det.get("league"),
                                 season_type=det.get("season_type"), start_date=m.get("start_date"),
                                 end_date=m.get("end_date"), title=m.get("title"),
                                 main_event=det.get("main_game_event_ticker"),
                                 home_team_id=det.get("home_team_id"), away_team_id=det.get("away_team_id"),
                                 related=",".join(m.get("related_event_tickers") or [])))
            c = d.get("cursor")
            if not c or not d.get("milestones"): break
            p["cursor"] = c
        print(ty, len(rows), flush=True)
    df = pd.DataFrame(rows).drop_duplicates("milestone_id")
    df.to_parquet(OUT / "milestones.parquet"); return df


KEEP = ["ticker", "event_ticker", "title", "yes_sub_title", "no_sub_title", "result", "status", "open_time",
        "close_time", "expected_expiration_time", "occurrence_datetime", "settlement_ts", "volume_fp",
        "open_interest_fp", "rules_primary", "custom_strike", "settlement_value_dollars"]


def markets():
    rows = []
    co = kalshi.to_ts(kalshi.cutoff()["market_settled_ts"])
    for s in SERIES:
        n0 = len(rows)
        for m in kalshi.markets(series_ticker=s, historical=True, cache=True):
            rows.append({k: (json.dumps(m.get(k)) if k == "custom_strike" else m.get(k)) for k in KEEP} | {"series": s, "tier": "hist"})
        for m in kalshi.markets(series_ticker=s, min_settled_ts=int(co) - 86400):
            if m.get("status") not in ("finalized", "settled"): continue
            rows.append({k: (json.dumps(m.get(k)) if k == "custom_strike" else m.get(k)) for k in KEEP} | {"series": s, "tier": "live"})
        print(s, len(rows) - n0, flush=True)
    df = pd.DataFrame(rows).drop_duplicates("ticker", keep="last")
    df.to_parquet(OUT / "markets.parquet"); return df


if __name__ == "__main__":
    what = sys.argv[1:] or ["milestones", "markets"]
    if "milestones" in what: milestones()
    if "markets" in what: markets()
