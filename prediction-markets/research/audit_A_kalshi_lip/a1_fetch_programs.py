"""Audit A step 1: fetch live active LIP programs + incentive schedules (public), choose audit sample.
Sample = 30 uniformly random active incentivised markets (seed 7) + Team 08's top-20 conservative picks."""
import sys, json, time, random
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT))
import pandas as pd, numpy as np
from pm.http import get_json
from pm.kalshi import BASE
OUT = ROOT / "data/raw/audit_A_kalshi_lip"; OUT.mkdir(parents=True, exist_ok=True)
now = int(time.time())
progs, cur = [], None
while True:
    p = {"status": "active", "type": "liquidity", "limit": 10000}
    if cur: p["cursor"] = cur
    d = get_json(BASE + "/incentive_programs", p)
    progs += d.get("incentive_programs", []); cur = d.get("next_cursor")
    if not cur or not d.get("incentive_programs"): break
P = pd.DataFrame(progs); P.to_parquet(OUT / f"programs_{now}.parquet")
print("active liquidity programs", len(P), "markets", P.market_ticker.nunique())
print("max_reward_per_account non-null:", P.get("max_reward_per_account", pd.Series(dtype=float)).notna().sum())
try:
    s = get_json(BASE + "/incentive_schedules", {})
    json.dump(s, open(OUT / f"schedules_{now}.json", "w"))
    print("schedules keys", list(s.keys())[:5], "n", len(s.get("incentive_schedules", s.get("schedules", []))))
except Exception as e:
    print("schedules err", e)
R = pd.read_parquet(ROOT / "research/08_calibration_mm/out/incentive_sim.parquet")
q = R[(~R.groupby("ticker").extreme.transform("max")) & (R.vol24 < 100)]
a = q.groupby("ticker").agg(rew=("rew_ref_100", "mean"), cap=("cap_ref_100", "mean"), fills=("fills_ref_100", "mean"))
a["net"] = 0.5 * a.rew - a.fills * 0.05; a = a[a.net * 7 >= 1]; a["roc"] = a.net / a.cap
top = a.sort_values("roc", ascending=False).index.tolist()
live = set(P.market_ticker)
top20 = [t for t in top if t in live][:20]
rnd = sorted(live - set(top20)); random.Random(7).shuffle(rnd); rnd = rnd[:30]
json.dump({"random30": rnd, "team08_top20": top20, "team08_top_all": top[:80]}, open(OUT / "sample.json", "w"), indent=1)
print("top20 still live:", len(top20), "random:", len(rnd))
