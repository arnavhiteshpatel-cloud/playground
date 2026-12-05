"""Targeted variant of collect_shadow.py: instead of a stratified sample, follow the markets that pay the most
reward per market-hour once the program pool is split across the program's markets (polymarket.us/rewards:
"shared across the program's markets — never summed per market"). In-play `live` periods are excluded:
quoting live sports from a retail connection is dominated by latency/adverse selection (see research/06_sports).
Writes the same files as collect_shadow.py into data/raw/09_pmus_lip/targeted/.
Usage: python collect_targeted.py [hours] [max_markets]
"""
import sys
import pandas as pd
import collect_shadow as CS

CS.OUT = CS.OUT / "targeted"; CS.OUT.mkdir(parents=True, exist_ok=True)
EST = {"daily": 24, "daily_event": 24, "day_of": 6, "live": 3, "early": 72}


def select(df, k, seed):
    df = df[df["period"] != "live"].copy()
    n = df.groupby(["programId", "period"]).slug.transform("nunique")
    end = pd.to_datetime(df["end"], utc=True, errors="coerce")
    dur = (end - pd.to_datetime(df["start"], utc=True)).dt.total_seconds() / 3600
    df["hours"] = dur.fillna(df["period"].map(EST).fillna(24)).clip(lower=1)
    df["per_market_per_hour"] = df["rewardPool"] / n / df["hours"]
    return df.sort_values("per_market_per_hour", ascending=False).drop_duplicates("slug").head(k)


CS.select = select

if __name__ == "__main__":
    CS.main(float(sys.argv[1]) if len(sys.argv) > 1 else 12.0, int(sys.argv[2]) if len(sys.argv) > 2 else 25)
