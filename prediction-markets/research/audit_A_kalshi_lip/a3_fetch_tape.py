"""Audit A step 3: public trades + 1-min candles for (a) the live audit sample (last ~6.9 days) and
(b) 40 random markets whose LIP program has CLOSED and which have SETTLED (program window, cached).
Usage: python a3_fetch_tape.py"""
import sys, json, time, random
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT))
import pandas as pd
from pm.http import get_json
from pm import kalshi
from pm.kalshi import BASE
OUT = ROOT / "data/raw/audit_A_kalshi_lip"
S = json.load(open(OUT / "sample.json")); live_tk = S["random30"] + S["team08_top20"]
now = int(time.time())

def tape(tk, t0, t1, cache):
    tr = list(kalshi.trades(ticker=tk, min_ts=t0, max_ts=t1, historical=False, max_pages=10, cache=cache))
    series = tk.split("-")[0]
    c = []
    a = t0
    while a < t1:   # single-ticker candles, <= 9,900 minutes per request
        b = min(t1, a + 9900 * 60)
        try:
            c += kalshi.batch_candlesticks([tk], a, b, 1, cache=cache).get(tk, [])
        except Exception as e:
            print("candle err", tk, str(e)[:100], flush=True)
        a = b
    return tr, c

# (b) closed programs -> settled markets
closed, cur = [], None
for _ in range(5):
    p = {"status": "paid_out", "type": "liquidity", "limit": 10000}
    if cur: p["cursor"] = cur
    d = get_json(BASE + "/incentive_programs", p)
    closed += d.get("incentive_programs", []); cur = d.get("next_cursor")
    if not cur or not d.get("incentive_programs"): break
C = pd.DataFrame(closed); C.to_parquet(OUT / "programs_paid_out.parquet")
print("paid_out programs", len(C), flush=True)
C["end"] = pd.to_datetime(C.end_date, utc=True)
recent = C[C.end > pd.Timestamp.utcnow() - pd.Timedelta(days=45)]
tks = sorted(recent.market_ticker.unique()); random.Random(11).shuffle(tks)
meta = []
for i in range(0, min(len(tks), 400), 100):
    meta += get_json(BASE + "/markets", {"tickers": ",".join(tks[i:i + 100]), "limit": 1000}).get("markets", [])
M = pd.DataFrame(meta)
M = M[M.status.isin(["settled", "finalized"]) & M.result.isin(["yes", "no"])]
settled = M.ticker.tolist()[:40]
if (OUT / "settled_sample.json").exists(): settled = json.load(open(OUT / "settled_sample.json"))["settled"]
M.to_parquet(OUT / "settled_meta.parquet")
print("settled sample", len(settled), flush=True)

PT = OUT / "tape_parts"; PT.mkdir(exist_ok=True)
json.dump({"settled": settled}, open(OUT / "settled_sample.json", "w"))
jobs = [(tk, now - int(6.9 * 86400), now, False, "live") for tk in live_tk]
for tk in settled:
    pr = recent[recent.market_ticker == tk].iloc[0]
    t0 = int(pd.Timestamp(pr.start_date).timestamp()); t1 = int(pd.Timestamp(pr.end_date).timestamp()) + 86400
    jobs.append((tk, t0, t1, True, "settled"))
for tk, t0, t1, cache, grp in jobs:
    f = PT / f"{grp}__{tk}.json"
    if f.exists(): continue
    try:
        tr, c = tape(tk, t0, t1, cache)
    except Exception as e:
        print("skip", tk, str(e)[:120], flush=True); continue
    json.dump({"ticker": tk, "grp": grp, "t0": t0, "t1": t1, "trades": tr, "candles": c}, open(f, "w"))
    print(grp, tk, len(tr), len(c), flush=True)
rows_t, rows_c = [], []
for f in sorted(PT.glob("*.json")):
    d = json.load(open(f))
    for x in d["trades"]: x["grp"] = d["grp"]; rows_t.append(x)
    for x in d["candles"]: x = dict(x); x["ticker"] = d["ticker"]; x["grp"] = d["grp"]; rows_c.append(x)
pd.DataFrame(rows_t).to_parquet(OUT / "trades.parquet")
pd.json_normalize(rows_c).to_parquet(OUT / "candles.parquet")
print("done", len(rows_t), len(rows_c))
