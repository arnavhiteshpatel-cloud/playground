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
    p = {"tickers": ",".join(tks), "limit": 1000}
    for attempt in range(3):
        try:
            return get_json(B + path, p, cache=cache, max_retries=12).get("markets", [])
        except Exception as e:
            print("retry", attempt, str(e)[:80], flush=True)
    return None   # failed: tickers stay in todo for the next run


def main():
    files = sorted(glob.glob(str(D / "chunks/*.parquet")))
    tk, live_tk = set(), set()
    for f in files:
        d0 = pd.read_parquet(f, columns=["ticker", "tier"])
        s = d0.ticker.dropna().unique()
        tk.update(s)
        if len(d0) and d0.tier.iloc[0] == "live":
            live_tk.update(s)
    tk = {t for t in tk if not t.startswith("KXMVE") or mve_keep(t)}
    have = pd.read_parquet(OUTF) if OUTF.exists() else pd.DataFrame(columns=KEEP)
    final = set(have.loc[have.status.isin(["finalized", "settled", "determined"]) | have.result.isin(["yes", "no"]), "ticker"])
    todo = sorted(tk - final, key=lambda t: (t not in live_tk, t))   # live-tier chunk tickers first (needed for markouts)
    print("tickers", len(tk), "todo", len(todo), flush=True)
    # incremental: blocks of tickers; each block saved to parts/ immediately
    PARTS = D / "markets_parts"; PARTS.mkdir(exist_ok=True)
    done_parts = set()
    for f in PARTS.glob("*.parquet"):
        done_parts.update(pd.read_parquet(f, columns=["ticker"]).ticker)
    for f in PARTS.glob("*.missing"):
        done_parts.update(open(f).read().split())
    todo = [t for t in todo if t not in done_parts]
    print("todo after parts", len(todo), flush=True)
    BLOCK = 3000
    for bi in range(0, len(todo), BLOCK):
        blk = todo[bi:bi + BLOCK]
        got, failed = [], []
        for path, cache in (("/historical/markets", True), ("/markets", False)):
            seen = {m["ticker"] for m in got}
            q = [t for t in blk if t not in seen]
            if not q:
                break
            bs = list(batches(q))
            with ThreadPoolExecutor(3) as ex:
                for b, r in zip(bs, ex.map(lambda b: fetch(path, b, cache), bs)):
                    if r is None:
                        failed += b
                    else:
                        got += r
        new = pd.DataFrame([{k: m.get(k) for k in KEEP} for m in got])
        if len(new):
            new["price_ranges"] = new["price_ranges"].astype(str)
            new.to_parquet(PARTS / f"part_{abs(hash(blk[0]))}_{bi}.parquet")
        seen = set(new.ticker) if len(new) else set()
        miss = [t for t in blk if t not in seen and t not in set(failed)]
        open(PARTS / f"part_{abs(hash(blk[0]))}_{bi}.missing", "w").write(" ".join(miss))
        print("block", bi, len(todo), "got", len(new), "failed", len(failed), flush=True)
    parts = [pd.read_parquet(f) for f in PARTS.glob("*.parquet")]
    allm = pd.concat([have] + parts, ignore_index=True).drop_duplicates("ticker", keep="last")
    allm.to_parquet(OUTF)
    print("saved", len(allm), allm.status.value_counts().to_dict())


if __name__ == "__main__":
    main()
