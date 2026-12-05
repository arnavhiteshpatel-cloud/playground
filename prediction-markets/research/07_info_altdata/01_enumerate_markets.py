"""Enumerate all markets (historical + live tiers) for selected Kalshi series.

Selection: every Mentions series with lifetime volume >= MIN_VOL contracts, plus a
hand-picked list of alt-data series (Entertainment / Transportation / Health etc.).
Output: data/raw/07_info_altdata/markets_<group>.parquet
Re-runnable; historical-tier pages are disk cached (immutable).
"""
import sys, json
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import pandas as pd
import pm.kalshi as k

RAW = ROOT / "data/raw/07_info_altdata"
MIN_VOL = 100_000
KEEP = ["ticker", "event_ticker", "title", "yes_sub_title", "status", "result", "open_time",
        "close_time", "expected_expiration_time", "occurrence_datetime", "settlement_ts",
        "volume_fp", "open_interest_fp", "last_price_dollars", "can_close_early",
        "early_close_condition", "rules_primary", "rules_secondary", "created_time",
        "settlement_value_dollars", "expiration_value"]

ALT = ["KXRT", "KXSPOTIFYD", "KXNETFLIXRANKSHOW", "KXNETFLIXRANKMOVIE", "KXYTVIEWSW",
       "KXRANKLISTSONGSPOTUSA", "KXALBUMSALES", "KXTSA", "KXTSAMAX", "KXMTA", "KXPORTLA",
       "KXFLIGHTORD", "KXFLIGHTJFK", "KXFLIGHTLAX", "KXORDDLY", "KXFIRSTSUPERBOWLSONG",
       "KXSUPERBOWLAD", "KXSPACEXCOUNT", "KXCASED", "KXCASEM", "KXTOPMODEL", "KXLLM1",
       "KXBOXOFFICE", "KXRANKLISTGOOGLESEARCH", "KXAPPRANK", "KXTOPAPP", "KXBILLBOARD"]


def pull(series_list, out_name):
    rows = []
    for i, s in enumerate(series_list):
        try:
            hist = list(k.markets(series_ticker=s, historical=True, cache=True))
            live = list(k.markets(series_ticker=s, cache=False))
        except Exception as e:
            print("ERR", s, e, flush=True); continue
        seen = set()
        for m in live + hist:
            if m["ticker"] in seen: continue
            seen.add(m["ticker"])
            r = {c: m.get(c) for c in KEEP}
            r["series"] = s
            r["tier"] = "live" if m in live else "hist"
            r["custom_word"] = json.dumps(m.get("custom_strike")) if m.get("custom_strike") else None
            rows.append(r)
        print(i, s, len(hist), len(live), flush=True)
    df = pd.DataFrame(rows)
    for c in ["volume_fp", "open_interest_fp", "last_price_dollars", "settlement_value_dollars"]:
        df[c] = pd.to_numeric(df[c], errors="coerce")
    df.to_parquet(RAW / f"markets_{out_name}.parquet")
    print("saved", out_name, len(df))


if __name__ == "__main__":
    sv = pd.read_parquet(RAW / "series_vol.parquet")
    group = sys.argv[1] if len(sys.argv) > 1 else "mentions"
    if group == "mentions":
        sl = sv[(sv.cat == "Mentions") & (sv.vol >= MIN_VOL)].sort_values("vol", ascending=False).ticker.tolist()
    else:
        existing = set(sv.ticker)
        sl = [s for s in ALT if s in existing]
        # add top-volume entertainment chart/ranking style series
        ent = sv[(sv.cat == "Entertainment") & sv.title.str.contains(
            "Spotify|Billboard|Netflix|Box office|box office|Rotten|App Store|chart|Hot 100|YouTube|views",
            case=False, regex=True)].nlargest(40, "vol").ticker.tolist()
        sl = list(dict.fromkeys(sl + ent))
    print(len(sl), "series")
    pull(sl, group)
