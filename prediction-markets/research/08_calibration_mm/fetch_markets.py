"""Fetch market metadata (result, close time, tick structure...) for every ticker
seen in the sampled trade tape. Non-combo markets: all tickers. Multivariate combo
(KXMVE*) markets: a deterministic 15% hash sample (they are ~9% of prints and almost
every print is a distinct market, so full coverage would cost thousands of requests).

Historical tier first (/historical/markets, cached), then live /markets for the rest.
Output: ROOT/data/raw/08_calibration_mm/markets.parquet (incremental, re-runnable).
"""
import sys, glob, hashlib
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import pandas as pd
from concurrent.futures import ThreadPoolExecutor
from pm.http import get_json
from pm import kalshi

B = kalshi.BASE
D = ROOT / "data/raw/08_calibration_mm"
OUTF = D / "markets.parquet"
KEEP = ["ticker", "event_ticker", "status", "result", "settlement_value_dollars", "open_time",
        "close_time", "settlement_ts", "expected_expiration_time", "latest_expiration_time",
        "can_close_early", "price_level_structure", "market_type", "strike_type", "volume_fp",
        "title", "yes_sub_title", "mve_collection_ticker", "notional_value_dollars", "price_ranges"]


def mve_keep(t):
    return int(hashlib.md5(t.encode()).hexdigest()[:8], 16) % 100 < 15


def batches(tks, maxlen=3800):
    cur, ln = [], 0
    for t in tks:
        if cur and (ln + len(t) + 1 > maxlen or len(cur) >= 100):
            yield cur; cur, ln = [], 0
        cur.append(t); ln += len(t) + 1
    if cur:
        yield cur


def fetch(path, tks, cache):
    out = []
    p = {"tickers": ",".join(tks), "limit": 1000}
    d = get_json(B + path, p, cache=cache)
    out += d.get("markets", [])
    return out


def main():
    files = sorted(glob.glob(str(D / "chunks/*.parquet")))
    tk = set()
    for f in files:
        s = pd.read_parquet(f, columns=["ticker"]).ticker.dropna().unique()
        tk.update(s)
    tk = {t for t in tk if not t.startswith("KXMVE") or mve_keep(t)}
    have = pd.read_parquet(OUTF) if OUTF.exists() else pd.DataFrame(columns=KEEP)
    final = set(have.loc[have.status.isin(["finalized", "settled", "determined"]) | have.result.isin(["yes", "no"]), "ticker"])
    todo = sorted(tk - final)
    print("tickers", len(tk), "todo", len(todo), flush=True)
    rows = []
    def run(path, tks, cache):
        bs = list(batches(tks))
        res = []
        with ThreadPoolExecutor(3) as ex:
            for i, r in enumerate(ex.map(lambda b: fetch(path, b, cache), bs)):
                res += r
                if i % 200 == 0:
                    print(path, i, len(bs), flush=True)
        return res
    got = run("/historical/markets", todo, True)
    seen = {m["ticker"] for m in got}
    rest = [t for t in todo if t not in seen]
    got += run("/markets", rest, False)
    new = pd.DataFrame([{k: m.get(k) for k in KEEP} for m in got])
    if len(new):
        new["price_ranges"] = new["price_ranges"].astype(str)
    allm = pd.concat([have[~have.ticker.isin(new.ticker if len(new) else [])], new], ignore_index=True)
    allm.to_parquet(OUTF)
    print("saved", len(allm), allm.status.value_counts().to_dict())


if __name__ == "__main__":
    main()
