"""Snapshot estimate of competition in Polymarket US Liquidity Incentive Programs (LIP).

For a stratified random sample of currently-running liquidity programs, fetch the public
order book and compute, per side, the qualifying score under the documented rule
(docs.polymarket.us/incentives/liquidity.md):
  walk from best price outward until cumulative raw size >= targetSize; every order in that
  range scores DF**(ticks from best) * size; a side that never reaches targetSize scores nothing;
  with maxSpread set, both sides' size-adjusted prices must be within maxSpread of their midpoint.
Then the hypothetical share of a NEW quote of q contracts joining the best price on each side:
  share_side = q / (S_side + q), reward ~= pool_share_per_side * share  (each side normalised to 1).

This is ONE snapshot (books change every second), not a backtest. It ignores fills / adverse
selection, which is the real cost of quoting at the best price. Output: parquet + printed summary.
Usage: python pmus_lip_competition.py <pmus_incentives_*.parquet> [n_per_stratum] [q]
"""
import sys, json, math, random
from pathlib import Path
from datetime import datetime, timezone
ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
import pandas as pd
from pm.http import get_json
GW = "https://gateway.polymarket.us/v1"


def side_score(levels, best_first_sorted, target, df, tick):
    """levels: list of (px, qty) sorted best-first. Returns (score, reached, size_adjusted_px)."""
    if not levels:
        return 0.0, False, None
    best = levels[0][0]
    cum, score = 0.0, 0.0
    for px, q in levels:
        ticks = round(abs(best - px) / tick)
        score += (df ** ticks) * q
        cum += q
        if cum >= target:
            return score, True, px
    return score, False, None


def main(pq, n_per=6, q=500, seed=1):
    random.seed(seed)
    df = pd.read_parquet(pq)
    df = df[(df.status == "active") & (df.programType == "liquidityProgram")]
    rows = []
    strata = df.groupby(["category", "subcategory", "period"])
    sample = pd.concat([g.sample(min(len(g), n_per), random_state=seed) for _, g in strata])
    print("sampled", len(sample), "programs from", len(df))
    tick_cache = {}
    for _, r in sample.iterrows():
        slug = r.marketSlug
        try:
            if slug not in tick_cache:
                m = get_json(f"{GW}/market/slug/{slug}")
                m = m.get("market", m)
                tick_cache[slug] = float(m.get("orderPriceMinTickSize") or 0.01)
            tick = tick_cache[slug]
            b = get_json(f"{GW}/markets/{slug}/book").get("marketData", {})
        except Exception as e:
            print("skip", slug, str(e)[:80]); continue
        bids = sorted([(float(x["px"]["value"]), float(x["qty"])) for x in b.get("bids", [])], key=lambda t: -t[0])
        offs = sorted([(float(x["px"]["value"]), float(x["qty"])) for x in b.get("offers", [])], key=lambda t: t[0])
        tgt = float(r.targetSize) if pd.notna(r.targetSize) else 0.0
        dfac = float(r.discountFactor) if pd.notna(r.discountFactor) else 1.0
        sb, okb, pb = side_score(bids, True, tgt, dfac, tick)
        so, oko, po = side_score(offs, True, tgt, dfac, tick)
        ms = r.maxSpread if pd.notna(r.maxSpread) else None
        spread_ok = True
        if ms is not None:
            spread_ok = okb and oko and (po - pb) <= 2 * ms + 1e-9
        bb = bids[0][0] if bids else None
        ba = offs[0][0] if offs else None
        cap = q * ((bb or 0) + (1 - (ba or 1)))  # YES bid cash + short-YES collateral
        share_b = q / (sb + q) if okb else float("nan")
        share_o = q / (so + q) if oko else float("nan")
        rows.append(dict(slug=slug, category=r.category, subcategory=r.subcategory, period=r.period,
                         pool=r.rewardPool, target=tgt, df=dfac, maxSpread=ms, tick=tick,
                         best_bid=bb, best_ask=ba, spread=(ba - bb) if (bb is not None and ba is not None) else None,
                         score_bid=sb, score_ask=so, bid_ok=okb, ask_ok=oko, spread_ok=spread_ok,
                         share_bid_q=share_b, share_ask_q=share_o, capital_q=cap,
                         traded_notional=float(b.get("stats", {}).get("notionalTraded", {}).get("value", "nan"))))
    out = pd.DataFrame(rows)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M")
    dest = ROOT / "data/raw/01_platforms" / f"pmus_lip_competition_{stamp}.parquet"
    out.to_parquet(dest)
    out["qualifies_now"] = out.bid_ok & out.ask_ok & out.spread_ok
    # reward for our q on both sides if the book qualifies, as fraction of the period pool
    out["our_pool_frac"] = ((out.share_bid_q.fillna(0) + out.share_ask_q.fillna(0)) / 2).where(out.qualifies_now | out.maxSpread.isna(), 0)
    out["our_reward_period"] = out.pool * out.our_pool_frac
    pd.set_option("display.width", 250)
    g = out.groupby(["category", "subcategory", "period"]).agg(
        n=("slug", "size"), med_pool=("pool", "median"), frac_qualifies=("qualifies_now", "mean"),
        med_score_bid=("score_bid", "median"), med_spread=("spread", "median"),
        med_our_frac=("our_pool_frac", "median"), med_reward=("our_reward_period", "median"),
        med_capital=("capital_q", "median"))
    print(g.sort_values("med_reward", ascending=False).to_string())
    print("saved", dest)
    return out


if __name__ == "__main__":
    a = sys.argv[1:]
    main(a[0], int(a[1]) if len(a) > 1 else 6, float(a[2]) if len(a) > 2 else 500)
