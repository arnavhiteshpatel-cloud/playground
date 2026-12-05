"""Snapshot of Polymarket US incentive programs (public gateway endpoint, no auth).
Writes data/raw/01_platforms/pmus_incentives_<UTCdate>.json and prints aggregates.
Docs: https://docs.polymarket.us/api-reference/incentives/overview.md"""
import sys, json, time
from pathlib import Path
from datetime import datetime, timezone
ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
import pandas as pd
from pm.http import get_json
URL = "https://gateway.polymarket.us/v1/incentives"
out = ROOT / "data/raw/01_platforms"; out.mkdir(parents=True, exist_ok=True)

def fetch(statuses):
    progs, tok, n = [], None, 0
    while True:
        p = {"page_size": 200, "statuses": statuses}
        if tok: p["page_token"] = tok
        d = get_json(URL, p)
        progs += d.get("programs", [])
        tok = d.get("nextPageToken"); n += 1
        if not tok or not d.get("programs") or n > 200: break
    return progs

if __name__ == "__main__":
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M")
    if len(sys.argv) > 1:  # re-analyse a saved snapshot
        allp = json.loads(Path(sys.argv[1]).read_text()); stamp = Path(sys.argv[1]).stem.split("_")[-1]
    else:
        allp = {s: fetch(s) for s in ("active", "pending")}
        (out / f"pmus_incentives_{stamp}.json").write_text(json.dumps(allp))
    rows = []
    for st, progs in allp.items():
        for m in progs:
            for tp in m.get("timePeriods", []):
                if tp.get("status") != st: continue
                rows.append({**{k: m.get(k) for k in ("marketSlug", "category", "subcategory", "instrumentProduct", "eventStartTime")}, **tp})
    df = pd.DataFrame(rows)
    df.to_parquet(out / f"pmus_incentives_{stamp}.parquet")
    print("markets:", {k: len(v) for k, v in allp.items()}, "periods:", len(df))
    df["start"] = pd.to_datetime(df["start"]); df["end"] = pd.to_datetime(df["end"])
    df["days"] = (df["end"] - df["start"]).dt.total_seconds() / 86400
    df["pool_per_day"] = df["rewardPool"] / df["days"]
    for c in ("targetSize", "discountFactor", "maxSpread", "minTakerNotional"):
        if c not in df: df[c] = float("nan")
    g = df.groupby(["status", "programType", "category", "subcategory", "period"], dropna=False).agg(
        n=("programId", "size"), pool=("rewardPool", "sum"), med_pool=("rewardPool", "median"),
        med_days=("days", "median"), med_target=("targetSize", "median"), med_df=("discountFactor", "median"),
        med_maxspread=("maxSpread", "median"), min_taker=("minTakerNotional", "max"))
    pd.set_option("display.width", 250)
    print(g.sort_values("pool", ascending=False).head(40).to_string())
    print("total active pool $", df[df.status == "active"].rewardPool.sum(), " pending $", df[df.status == "pending"].rewardPool.sum())
