"""Free public ESPN JSON (undocumented, unauthenticated): scoreboards + per-game
sportsbook odds (open/close moneyline from the book ESPN displays: ESPN BET in 2025,
DraftKings later). Matches ESPN games to Kalshi game events by league, start time
(+-20 min) and team identity. Output: data/raw/06_sports/espn_odds.parquet
Usage: python fetch_espn.py [max_events_per_series]
"""
import sys, re, json
from pathlib import Path
ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
import pandas as pd, numpy as np
from pm.http import get_json

OUT = ROOT / "data" / "raw" / "06_sports"
LG = {"KXNFLGAME": ("football", "nfl"), "KXNBAGAME": ("basketball", "nba"),
      "KXNHLGAME": ("hockey", "nhl"), "KXMLBGAME": ("baseball", "mlb")}
MON = dict(JAN=1, FEB=2, MAR=3, APR=4, MAY=5, JUN=6, JUL=7, AUG=8, SEP=9, OCT=10, NOV=11, DEC=12)


def tdate(et):
    m = re.search(r"-(\d\d)([A-Z]{3})(\d\d)", et)
    return f"20{m.group(1)}{MON[m.group(2)]:02d}{m.group(3)}"


def norm(s):
    return re.sub(r"[^a-z]", "", (s or "").lower())


def american_to_p(a):
    try: a = float(str(a).replace("+", ""))
    except (TypeError, ValueError): return np.nan
    if a == 0 or np.isnan(a): return np.nan
    return 100 / (a + 100) if a > 0 else -a / (-a + 100)


def main(maxn=None):
    ev = pd.read_parquet(OUT / "events.parquet")
    ev = ev[ev.series.isin(LG)]
    out = []
    for s, (sp, lg) in LG.items():
        e = ev[ev.series == s].copy()
        if maxn and len(e) > maxn: e = e.sample(maxn, random_state=1)
        e["d"] = e.event_ticker.map(tdate)
        games = []
        for d in sorted(e.d.unique()):
            try:
                sb = get_json(f"https://site.api.espn.com/apis/site/v2/sports/{sp}/{lg}/scoreboard", {"dates": d}, cache=True)
            except Exception as ex:
                print("sb err", s, d, ex); continue
            for g in sb.get("events", []):
                c = g["competitions"][0]
                t = {x["homeAway"]: x for x in c["competitors"]}
                if "home" not in t or "away" not in t: continue
                games.append(dict(espn_id=g["id"], d=d, espn_start=pd.Timestamp(g["date"]).timestamp(),
                                  home_abbr=t["home"]["team"].get("abbreviation"), away_abbr=t["away"]["team"].get("abbreviation"),
                                  home_loc=t["home"]["team"].get("location"), away_loc=t["away"]["team"].get("location"),
                                  home_name=t["home"]["team"].get("shortDisplayName"), away_name=t["away"]["team"].get("shortDisplayName"),
                                  home_score=t["home"].get("score"), away_score=t["away"].get("score")))
        G = pd.DataFrame(games)
        print(s, "events", len(e), "espn games", len(G), flush=True)
        for r in e.itertuples():
            cand = G[(G.espn_start - r.start_ts).abs() <= 1200]
            # team identity: Kalshi yes_sub_title per ticker
            subs = dict(x.split("=", 1) for x in r.titles.split("|"))
            best = None
            for gg in cand.itertuples():
                hit = {}
                for tk, sub in subs.items():
                    code = tk.rsplit("-", 1)[1]
                    ns = norm(sub)
                    for side in ("home", "away"):
                        ab, loc, nm = getattr(gg, side + "_abbr"), getattr(gg, side + "_loc"), getattr(gg, side + "_name")
                        if code == ab or (ns and (ns == norm(loc) or ns == norm(nm) or norm(loc + nm).startswith(ns) or ns.startswith(norm(loc)) and len(norm(loc)) > 3)):
                            hit.setdefault(tk, set()).add(side)
                if len(hit) == 2:
                    sides = {tk: list(v)[0] if len(v) == 1 else None for tk, v in hit.items()}
                    if None in sides.values():  # ambiguous (e.g., two NY teams): use abbreviation only
                        sides = {tk: ("home" if tk.rsplit("-", 1)[1] == gg.home_abbr else "away" if tk.rsplit("-", 1)[1] == gg.away_abbr else None) for tk in hit}
                    if None not in sides.values() and set(sides.values()) == {"home", "away"}:
                        best = (gg, sides); break
            if best is None: continue
            gg, sides = best
            try:
                o = get_json(f"https://sports.core.api.espn.com/v2/sports/{sp}/leagues/{lg}/events/{gg.espn_id}/competitions/{gg.espn_id}/odds", cache=True)
            except Exception as ex:
                print("odds err", gg.espn_id, ex); continue
            items = [it for it in o.get("items", []) if "live" not in it.get("provider", {}).get("name", "").lower()]
            if not items: continue
            it = sorted(items, key=lambda x: x.get("provider", {}).get("priority", 99))[0]
            rec = dict(event_ticker=r.event_ticker, series=s, espn_id=gg.espn_id, provider=it["provider"]["name"],
                       home_score=gg.home_score, away_score=gg.away_score)
            for tk, side in sides.items():
                to = it.get(side + "TeamOdds", {}) or {}
                rec[f"{side}_ticker"] = tk
                v = (to.get("close") or {}).get("moneyLine", {}).get("american", to.get("moneyLine"))
                rec[f"{side}_ml_close"] = None if v is None else str(v)
                v = (to.get("open") or {}).get("moneyLine", {}).get("american")
                rec[f"{side}_ml_open"] = None if v is None else str(v)
            out.append(rec)
        print(s, "matched with odds", sum(1 for x in out if x["series"] == s), flush=True)
        pd.DataFrame(out).to_parquet(OUT / "espn_odds.parquet")
    df = pd.DataFrame(out)
    for k in ("close", "open"):
        ph, pa = df[f"home_ml_{k}"].map(american_to_p), df[f"away_ml_{k}"].map(american_to_p)
        df[f"home_nv_{k}"] = ph / (ph + pa); df[f"overround_{k}"] = ph + pa - 1
    df.to_parquet(OUT / "espn_odds.parquet")
    print(df.groupby("series").agg(n=("event_ticker", "size"), ovr=("overround_close", "median")))


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else None)
