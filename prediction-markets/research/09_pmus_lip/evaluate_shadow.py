"""SUPERSEDED for reward estimates by research/audit_C_pmus_lip/c6_rescore.py (per-event pool split, all active
periods per market, fills capped by traded volume). Kept for reproducibility of the coordinator's first pass.

Offline evaluation of a hypothetical Polymarket US LIP market-making quote from shadow-collector data.

Model (conservative by design):
  * Quote q contracts at the best bid and best ask (YES book); join the BACK of the queue; re-quote to the
    new best whenever the best price changes (losing queue priority).
  * Reward each snapshot = per-side pool rate x our share, using the documented scoring: walk each side
    (our order included) to targetSize, score DF**ticks x size, maxSpread test on size-adjusted prices.
    dt per snapshot is capped at 30 s (gaps don't earn). Period payouts < $1 are dropped (program rule).
  * Fills (no public trade tape — inferred from book + cumulative volume counter):
      - if volume traded since the previous snapshot AND the best bid fell below our bid (our level cleared)
        or the best ask moved to <= our bid -> our bid is fully filled (the adverse case);
      - if volume traded at last_px == our bid price, it first consumes the queue ahead of us, then fills us.
    Symmetric for the ask. Filled inventory is held to the end and marked at the final mid (or settlement
    price if available in data/raw/09_pmus_lip/settlements.json). Inventory capped at `inv_cap` contracts
    per side; at the cap that side stops quoting.
  * Maker fee = 0 on Polymarket US (FEES.md). Capital = max over time of (bid notional + ask collateral
    + inventory cost).
Usage: python evaluate_shadow.py [q=200] [inv_cap_multiple=2]
"""
import glob, json, math, os, sys
from pathlib import Path
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
RAW = Path(os.environ["PMUS_RAW"]) if os.environ.get("PMUS_RAW") else ROOT / "data/raw/09_pmus_lip"
EST_HOURS = {"daily": 24, "daily_event": 24, "day_of": 6, "live": 4, "early": 168}


def load():
    books = pd.concat([pd.read_parquet(f) for f in sorted(glob.glob(str(RAW / "books_*.parquet")))], ignore_index=True)
    sels = pd.concat([pd.read_parquet(f) for f in sorted(glob.glob(str(RAW / "selection_*.parquet")))], ignore_index=True)
    sels = sels.drop_duplicates("slug", keep="last").set_index("slug")
    # polymarket.us/rewards (2026-12-05): "Reward pool — the total amount paid out for a time period, shared
    # across the program's markets — never summed per market." -> per-market pool = pool / #markets in program.
    progs = pd.read_parquet(sorted(glob.glob(str(RAW / "programs_*.parquet")))[-1])
    nmk = progs.groupby(["programId", "period"]).slug.nunique()
    sels["n_markets_in_program"] = [int(nmk.get((r.programId, r.period), 1)) for r in sels.itertuples()]
    sels["program_pool"] = sels["rewardPool"]
    sels["rewardPool"] = sels["program_pool"] / sels["n_markets_in_program"]
    return books.sort_values(["slug", "ts"]), sels


def in_window(p, ts):
    """True if a snapshot at unix time ts lies inside the program's reward window per the documented rules.
    Unknown windows return False (no reward credited)."""
    t = pd.Timestamp(ts, unit="s", tz="UTC")
    st = pd.Timestamp(p["start"]) if isinstance(p.get("start"), str) else None
    en = pd.Timestamp(p["end"]) if isinstance(p.get("end"), str) and p.get("end") else None
    ev = pd.Timestamp(p["eventStartTime"]) if isinstance(p.get("eventStartTime"), str) and p.get("eventStartTime") else None
    if st is not None and t < st: return False
    if en is not None: return t < en
    per = p.get("period")
    if per in ("daily", "daily_event"): return True                       # per-ET-day pools
    if per == "day_of": return ev is not None and ev - pd.Timedelta(hours=6) <= t < ev
    if per == "early": return ev is not None and t < ev - pd.Timedelta(hours=6)
    return False                                                            # 'live': game state unknown -> excluded


def period_seconds(p):
    if p.get("period") in ("daily", "daily_event") and not (isinstance(p.get("end"), str) and p.get("end")):
        return 24 * 3600
    if isinstance(p.get("end"), str) and p.get("end"):
        return (pd.Timestamp(p["end"]) - pd.Timestamp(p["start"])).total_seconds()
    if p.get("period") == "early" and isinstance(p.get("eventStartTime"), str):
        s = (pd.Timestamp(p["eventStartTime"]) - pd.Timedelta(hours=6) - pd.Timestamp(p["start"])).total_seconds()
        if s > 3600: return s
    return EST_HOURS.get(p.get("period"), 24) * 3600


def tick_of(levels):
    pxs = sorted({round(p, 4) for p, _ in levels})
    d = [round(b - a, 4) for a, b in zip(pxs, pxs[1:]) if b - a > 1e-9]
    return min(d) if d else 0.01


def walk(levels, target, df, tick, ours=None):
    """levels best-first [(px, qty)]; ours=(px, q) inserted at its price level (back of queue).
    Returns (total_score, our_score, reached, size_adjusted_px)."""
    lv = [list(x) for x in levels]
    if ours:
        lv.append([ours[0], ours[1], 1])
    if not lv:
        return 0.0, 0.0, False, None
    bid_side = len(levels) > 1 and levels[0][0] > levels[-1][0]
    best = max(x[0] for x in lv) if (bid_side or (ours and levels and ours[0] >= levels[0][0] and len(levels) == 1)) else None
    # determine ordering explicitly by side flag passed via sign of tick
    return None


def side_eval(levels, target, df, tick, our_px, q, is_bid):
    lv = [(p, s, 0) for p, s in levels]
    if q > 0 and our_px is not None:
        lv.append((our_px, q, 1))
    if not lv:
        return 0.0, 0.0, False, None
    lv.sort(key=lambda x: (-x[0] if is_bid else x[0], x[2]))   # best first; ours behind others at same price
    best = lv[0][0]
    cum = tot = mine = 0.0
    # target walk is level-based: all orders at a level inside the walk score
    levels_px = []
    for p, s, o in lv:
        if p not in levels_px:
            levels_px.append(p)
    for p in levels_px:
        at = [(s, o) for pp, s, o in lv if pp == p]
        ticks = round(abs(best - p) / tick) if tick else 0
        w = df ** ticks
        for s, o in at:
            tot += w * s
            if o: mine += w * s
        cum += sum(s for s, _ in at)
        if cum >= target:
            return tot, mine, True, p
    return tot, mine, False, None


def simulate(g, prog, q, inv_cap, settle_px=None):
    pool = float(prog["rewardPool"]); per_side_rate = pool / 2 / period_seconds(prog)
    target = float(prog["targetSize"] or 0); df = float(prog["discountFactor"] or 1.0)
    ms = prog.get("maxSpread"); ms = float(ms) if ms is not None and not (isinstance(ms, float) and math.isnan(ms)) else None
    reward = 0.0; inv_yes = 0.0; inv_no = 0.0; cost = 0.0; cap_used = 0.0
    my_bid = my_ask = None; q_ahead_b = q_ahead_a = 0.0
    prev_vol = None; prev_t = None; n_fill_b = n_fill_a = 0; secs_q = 0.0; secs_ok = 0.0
    mids = []
    for r in g.itertuples():
        bids = [tuple(x) for x in json.loads(r.bids)]; offs = [tuple(x) for x in json.loads(r.offers)]
        if not bids or not offs or r.state not in (None, "MARKET_STATE_OPEN"):
            prev_t = r.ts; continue
        bb, ba = bids[0][0], offs[0][0]
        mids.append((bb + ba) / 2)
        tick = tick_of(bids + offs)
        vol = float(r.shares_traded) if r.shares_traded not in (None, "") else None
        dvol = (vol - prev_vol) if (vol is not None and prev_vol is not None) else 0.0
        lpx = r.last_px
        # ---- fills on our previous quotes
        if my_bid is not None and dvol > 1e-9:
            if bb < my_bid - 1e-9 or ba <= my_bid + 1e-9:
                fill = q
            elif lpx is not None and abs(lpx - my_bid) < 1e-9:
                fill = max(0.0, dvol - q_ahead_b); q_ahead_b = max(0.0, q_ahead_b - dvol)
                fill = min(fill, q)
            else:
                fill = 0.0
            if fill > 0:
                inv_yes += fill; cost += fill * my_bid; n_fill_b += 1; my_bid = None
        if my_ask is not None and dvol > 1e-9:
            if ba > my_ask + 1e-9 or bb >= my_ask - 1e-9:
                fill = q
            elif lpx is not None and abs(lpx - my_ask) < 1e-9:
                fill = max(0.0, dvol - q_ahead_a); q_ahead_a = max(0.0, q_ahead_a - dvol)
                fill = min(fill, q)
            else:
                fill = 0.0
            if fill > 0:
                inv_no += fill; cost += fill * (1 - my_ask); n_fill_a += 1; my_ask = None
        # ---- (re)quote at current best, back of queue
        want_b = q if inv_yes - inv_no < inv_cap else 0
        want_a = q if inv_no - inv_yes < inv_cap else 0
        if want_b and (my_bid is None or abs(my_bid - bb) > 1e-9):
            my_bid = bb; q_ahead_b = sum(s for p, s in bids if abs(p - bb) < 1e-9)
        if not want_b: my_bid = None
        if want_a and (my_ask is None or abs(my_ask - ba) > 1e-9):
            my_ask = ba; q_ahead_a = sum(s for p, s in offs if abs(p - ba) < 1e-9)
        if not want_a: my_ask = None
        # ---- reward for the interval since previous snapshot (uses current book incl. our quotes)
        dt = min(30.0, r.ts - prev_t) if prev_t else 0.0
        tb, mb, okb, pb = side_eval(bids, target, df, tick, my_bid, q if my_bid else 0, True)
        ta, ma, oka, pa = side_eval(offs, target, df, tick, my_ask, q if my_ask else 0, False)
        spread_ok = True
        if ms is not None:
            spread_ok = okb and oka and (pa - pb) <= 2 * ms + 1e-9
        if dt > 0 and not in_window(prog, r.ts):
            dt = 0.0
        if dt > 0:
            secs_q += dt
            if spread_ok:
                secs_ok += dt
                if okb and tb > 0: reward += per_side_rate * dt * mb / tb
                if oka and ta > 0: reward += per_side_rate * dt * ma / ta
        cap_used = max(cap_used, (q * my_bid if my_bid else 0) + (q * (1 - my_ask) if my_ask else 0) + cost)
        prev_vol = vol if vol is not None else prev_vol; prev_t = r.ts
    mark = settle_px if settle_px is not None else (mids[-1] if mids else 0.5)
    mtm = inv_yes * mark + inv_no * (1 - mark) - cost
    return dict(reward=reward, mtm=mtm, net=reward + mtm, fills_bid=n_fill_b, fills_ask=n_fill_a,
                inv_yes=inv_yes, inv_no=inv_no, capital=cap_used, hours_observed=secs_q / 3600,
                frac_qualifying=secs_ok / secs_q if secs_q else np.nan, pool=pool,
                period=prog.get("period"), period_hours=period_seconds(prog) / 3600,
                start_mid=mids[0] if mids else np.nan, end_mid=mids[-1] if mids else np.nan)


def main(q=200, inv_mult=2):
    books, sels = load()
    settles = json.loads((RAW / "settlements.json").read_text()) if (RAW / "settlements.json").exists() else {}
    rows = []
    for slug, g in books.groupby("slug"):
        if slug not in sels.index: continue
        prog = sels.loc[slug].to_dict()
        res = simulate(g, prog, q, q * inv_mult, settles.get(slug))
        # Docs: "Rewards under $1.00 are not paid out" (earnings are reported per market per ET day).
        hrs = res["hours_observed"]
        res["reward_per_day_proj"] = res["reward"] / hrs * 24 if hrs > 0 else 0.0
        res["paid_per_day_proj"] = res["reward_per_day_proj"] if res["reward_per_day_proj"] >= 1.0 else 0.0
        rows.append({"slug": slug, "category": prog.get("category"), "program": prog.get("programId"),
                     "n_mkts": prog.get("n_markets_in_program"), **res})
    df = pd.DataFrame(rows)
    df["reward_per_hour"] = df.reward / df.hours_observed
    df["net_per_hour"] = df.net / df.hours_observed
    return df


if __name__ == "__main__":
    q = float(sys.argv[1]) if len(sys.argv) > 1 else 200
    m = float(sys.argv[2]) if len(sys.argv) > 2 else 2
    df = main(q, m)
    pd.set_option("display.width", 250); pd.set_option("display.max_columns", 30)
    print(df.sort_values("net_per_hour", ascending=False).to_string(max_rows=80, float_format=lambda x: f"{x:.3f}"))
    print("\nTOTALS q=%g: hours=%.1f reward=$%.2f mtm=$%.2f net=$%.2f | sum per-market reward/h=$%.3f net/h=$%.3f" % (
        q, df.hours_observed.sum(), df.reward.sum(), df.mtm.sum(), df.net.sum(), df.reward_per_hour.sum(), df.net_per_hour.sum()))
    print(df.groupby("category")[["reward", "mtm", "net", "hours_observed", "capital"]].sum().round(3))
