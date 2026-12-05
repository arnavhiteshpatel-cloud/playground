"""Polymarket US Liquidity-Incentive-Program shadow collector (public data, no account).

Every cycle: poll the public order book of each selected market (GET gateway.polymarket.us/v1/markets/{slug}/book),
recording top-of-book depth plus the cumulative traded-shares counter and last trade, so that a hypothetical
resting quote's (a) reward share and (b) fills can be reconstructed offline by evaluate_shadow.py.

Program list (GET /v1/incentives) is refreshed every 30 min; markets whose active liquidity period ended are
dropped and new ones added. Selection is stratified by category so sports doesn't crowd out everything.
Usage: python collect_shadow.py [hours] [max_markets]
"""
import json, random, sys, time
from datetime import datetime, timezone
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import pandas as pd
from pm.http import get_json

GW = "https://gateway.polymarket.us/v1"
OUT = ROOT / "data/raw/09_pmus_lip"; OUT.mkdir(parents=True, exist_ok=True)
DEPTH = 15


def active_programs():
    progs, tok, n = [], None, 0
    while True:
        p = {"page_size": 200, "statuses": "active"}
        if tok: p["page_token"] = tok
        d = get_json(f"{GW}/incentives", p)
        progs += d.get("programs", []); tok = d.get("nextPageToken"); n += 1
        if not tok or not d.get("programs") or n > 300: break
    now = datetime.now(timezone.utc)
    rows = []
    for m in progs:
        for tp in m.get("timePeriods", []):
            if tp.get("programType") != "liquidityProgram" or tp.get("status") != "active": continue
            if not tp.get("start"): continue
            st = datetime.fromisoformat(tp["start"].replace("Z", "+00:00"))
            en = datetime.fromisoformat(tp["end"].replace("Z", "+00:00")) if tp.get("end") else None
            if st > now or (en is not None and now >= en): continue
            rows.append({"slug": m["marketSlug"], "category": m.get("category"), "subcategory": m.get("subcategory"),
                         "eventStartTime": m.get("eventStartTime"), **{k: tp.get(k) for k in
                         ("programId", "period", "start", "end", "rewardPool", "discountFactor", "targetSize", "maxSpread")}})
    return pd.DataFrame(rows)


def select(df, k, seed):
    """Stratified pick: up to k markets, round-robin across categories, preferring larger pool per hour."""
    df = df.copy()
    # open-ended periods: approximate duration from the documented period definitions
    est = {"daily": 24, "daily_event": 24, "day_of": 6, "live": 3, "early": 72}
    end = pd.to_datetime(df["end"], utc=True, errors="coerce")
    dur = (end - pd.to_datetime(df["start"], utc=True)).dt.total_seconds() / 3600
    df["hours"] = dur.fillna(df["period"].map(est).fillna(24))
    df["pool_per_hour"] = df["rewardPool"] / df["hours"].clip(lower=1)
    df = df.sort_values("pool_per_hour", ascending=False).drop_duplicates("slug")
    groups = {c: g for c, g in df.groupby("category")}
    picked = []
    rng = random.Random(seed)
    while len(picked) < k and any(len(g) for g in groups.values()):
        for c in sorted(groups, key=lambda _: rng.random()):
            g = groups[c]
            if len(g) and len(picked) < k:
                # take from the top half by pool/hour with randomness (avoid only giant sports pools)
                top = g.head(max(1, len(g) // 2))
                row = top.sample(1, random_state=rng.randint(0, 10**6))
                picked.append(row.iloc[0]); groups[c] = g.drop(row.index)
    return pd.DataFrame(picked)


def main(hours=6.0, k=60):
    t_end = time.time() + hours * 3600
    sel, last_refresh, buf, seed = None, 0, [], 0
    while time.time() < t_end:
        if time.time() - last_refresh > 1800:
            try:
                progs = active_programs()
                seed += 1
                keep = set(sel.slug) & set(progs.slug) if sel is not None else set()
                cur = progs[progs.slug.isin(keep)].drop_duplicates("slug")
                add = select(progs[~progs.slug.isin(keep)], k - len(cur), seed) if len(cur) < k else progs.iloc[:0]
                sel = pd.concat([cur, add], ignore_index=True)
                stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M")
                progs.to_parquet(OUT / f"programs_{stamp}.parquet"); sel.to_parquet(OUT / f"selection_{stamp}.parquet")
                print(stamp, "active periods", len(progs), "selected", len(sel), sel.category.value_counts().to_dict(), flush=True)
            except Exception as e:
                print("refresh failed", e, flush=True)
            last_refresh = time.time()
        if sel is None or not len(sel):
            time.sleep(30); last_refresh = 0; continue
        for slug in list(sel.slug):
            try:
                d = get_json(f"{GW}/markets/{slug}/book", timeout=10).get("marketData", {})
            except Exception as e:
                continue
            st = d.get("stats") or {}
            def lv(side):
                return [(float(x["px"]["value"]), float(x["qty"])) for x in (d.get(side) or [])]
            bids = sorted(lv("bids"), key=lambda t: -t[0])[:DEPTH]; offs = sorted(lv("offers"), key=lambda t: t[0])[:DEPTH]
            buf.append({"ts": time.time(), "slug": slug, "state": d.get("state"),
                        "bids": json.dumps(bids), "offers": json.dumps(offs),
                        "last_px": float((st.get("lastTradePx") or d.get("lastTradePx") or {}).get("value", "nan")) if isinstance(st.get("lastTradePx") or d.get("lastTradePx"), dict) else None,
                        "last_qty": st.get("lastTradeQty") or d.get("lastTradeQty"),
                        "shares_traded": st.get("sharesTraded") or d.get("sharesTraded"),
                        "last_trade_time": st.get("lastTradeSetTime") or d.get("lastTradeSetTime"),
                        "raw_stats": json.dumps({k: v for k, v in d.items() if k not in ("bids", "offers")})[:800]})
        if len(buf) >= 3000:
            f = OUT / f"books_{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S')}.parquet"
            pd.DataFrame(buf).to_parquet(f); buf = []
    if buf:
        pd.DataFrame(buf).to_parquet(OUT / f"books_{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S')}.parquet")


if __name__ == "__main__":
    main(float(sys.argv[1]) if len(sys.argv) > 1 else 6.0, int(sys.argv[2]) if len(sys.argv) > 2 else 60)
