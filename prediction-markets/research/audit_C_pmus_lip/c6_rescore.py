"""Independent re-evaluation of team-09's PM-US LIP shadow data.
Differences from research/09_pmus_lip/evaluate_shadow.py (see AUDIT.md §2):
  1. pool divisor: markets of the same EVENT (game / per-event daily) in the program, vs coordinator's all program markets;
  2. every liquidity period of the market is considered at each snapshot (coordinator kept one period per slug);
  3. tick from market metadata; 4. fills capped by traded volume (coordinator filled q on any trade-through);
  5. placement variants: A = join best price even if it is a dust order, B = join first level with >=1% of target behind it.
Usage: python c6_rescore.py  -> out/rescore_markets.csv, prints summary."""
import glob, json, math, re, sys
from pathlib import Path
import numpy as np, pandas as pd
sys.path.insert(0, str(Path(__file__).parent))
from lipscore_pmus import snapshot_share
ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data/raw/09_pmus_lip"; AR = ROOT / "data/raw/audit_C_pmus_lip"; OUTD = Path(__file__).parent / "out"; OUTD.mkdir(exist_ok=True)
DAY = 86400.0


def load():
    fs = sorted(glob.glob(str(RAW / "books_*.parquet"))) + sorted(glob.glob(str(RAW / "targeted/books_*.parquet")))
    b = pd.concat([pd.read_parquet(f) for f in fs], ignore_index=True).drop_duplicates(["slug", "ts"]).sort_values(["slug", "ts"])
    pf = sorted(glob.glob(str(RAW / "programs_*.parquet")), key=lambda f: f[-17:])[-1]
    pr = pd.read_parquet(pf)
    em = pd.read_parquet(AR / "event_map.parquet")
    meta = pd.read_parquet(AR / "market_meta.parquet").set_index("slug")
    return b, pr, em, meta


def game_key(slug):
    m = re.match(r"^[a-z]+-([a-z0-9]+-[a-z0-9]+-[a-z0-9]+-\d{4}-\d{2}-\d{2})", slug)
    return m.group(1) if m else slug.rsplit("-", 1)[0]


def add_event_divisor(pr, em):
    pr = pr.merge(em[["slug", "event_slug"]], on="slug", how="left")
    sports = pr.category.eq("SPR") & pr.period.isin(["early", "day_of", "live"])
    pr["event_key"] = np.where(sports, pr.slug.map(game_key), pr.event_slug.fillna(pr.slug.map(lambda s: s.rsplit("-", 1)[0])))
    pr["n_prog"] = pr.groupby(["programId", "period"]).slug.transform("nunique")
    pr["n_event"] = pr.groupby(["programId", "period", "event_key"]).slug.transform("nunique")
    return pr


def window(row, t, created):
    """(in_window, period_seconds) for unix t."""
    per = row["period"]; ev = pd.Timestamp(row["eventStartTime"]).timestamp() if row.get("eventStartTime") else None
    if per in ("daily", "daily_event"): return True, DAY
    if ev is None: return False, None
    if per == "day_of": return (ev - 6 * 3600 <= t < ev), 6 * 3600.0
    if per == "early":
        L = (ev - 6 * 3600) - created if created else None
        return (t < ev - 6 * 3600), (L if L and L > 3600 else None)
    return False, None          # live (in-play) excluded


def place(levels, is_bid, target, mode):
    if not levels: return None
    if mode == "A": return levels[0][0]
    cum = 0.0
    for p, s in levels:          # best-first
        cum += s
        if cum >= 0.01 * target: return p
    return levels[-1][0]


def sim_market(g, rows, meta, q, mode, divisor, inv_mult=2, trunc_opt=False):
    tick = float(meta.get("tick") or 0.01)
    created = pd.Timestamp(meta["createdAt"]).timestamp() if isinstance(meta.get("createdAt"), str) else None
    ts = g.ts.values; n = len(ts)
    dts = np.minimum(np.diff(ts, append=ts[-1] + 30), 60.0)
    rew = 0.0; secs = 0.0; pays_secs = 0.0
    inv_y = inv_n = cost = 0.0; fills = []
    my_b = my_a = None; qa_b = qa_a = 0.0; prev_vol = None; mids = []
    for i, r in enumerate(g.itertuples()):
        bids = sorted([tuple(x) for x in json.loads(r.bids)], key=lambda x: -x[0])
        asks = sorted([tuple(x) for x in json.loads(r.offers)], key=lambda x: x[0])
        if not bids or not asks or r.state not in (None, "MARKET_STATE_OPEN"):
            continue
        bb, ba = bids[0][0], asks[0][0]; mid = (bb + ba) / 2; mids.append((r.ts, mid))
        vol = float(r.shares_traded) if r.shares_traded not in (None, "") else None
        dvol = max(0.0, vol - prev_vol) if (vol is not None and prev_vol is not None) else 0.0
        if vol is not None: prev_vol = vol
        lp = r.last_px
        # ---- fills on quotes resting since previous snapshot, capped by traded volume
        left = dvol
        if my_b is not None and left > 0:
            if bb < my_b - 1e-9 or ba <= my_b + 1e-9: f = min(q, left)
            elif lp is not None and abs(lp - my_b) < 1e-9: f = min(q, max(0.0, left - qa_b)); qa_b = max(0.0, qa_b - left)
            else: f = 0.0
            if f > 0: inv_y += f; cost += f * my_b; left -= f; fills.append((r.ts, "b", my_b, f, mid)); my_b = None
        if my_a is not None and left > 0:
            if ba > my_a + 1e-9 or bb >= my_a - 1e-9: f = min(q, left)
            elif lp is not None and abs(lp - my_a) < 1e-9: f = min(q, max(0.0, left - qa_a)); qa_a = max(0.0, qa_a - left)
            else: f = 0.0
            if f > 0: inv_n += f; cost += f * (1 - my_a); fills.append((r.ts, "a", my_a, f, mid)); my_a = None
        # ---- requote
        net = inv_y - inv_n; cap = q * inv_mult
        tb = place(bids, True, 1e9, "A") if False else None
        # target differs per program; use the largest-pool active row's target for placement B
        act = []
        for _, row in rows.iterrows():
            ok, L = window(row, r.ts, created)
            if ok and L: act.append((row, L))
        tgt = max([float(a[0]["targetSize"]) for a in act], default=1000.0)
        pb = place(bids, True, tgt, mode) if net < cap else None
        pa = place(asks, False, tgt, mode) if -net < cap else None
        if pb is None: my_b = None
        elif my_b is None or abs(my_b - pb) > 1e-9: my_b = pb; qa_b = sum(s for p, s in bids if abs(p - pb) < 1e-9)
        if pa is None: my_a = None
        elif my_a is None or abs(my_a - pa) > 1e-9: my_a = pa; qa_a = sum(s for p, s in asks if abs(p - pa) < 1e-9)
        # ---- reward for this snapshot's interval
        dt = dts[i]; secs += dt
        for row, L in act:
            ms = row["maxSpread"]; ms = None if ms is None or (isinstance(ms, float) and math.isnan(ms)) else float(ms)
            sb, sa, okb, oka = snapshot_share(bids, asks, float(row["targetSize"]), float(row["discountFactor"]), tick, ms,
                                              my_b, my_a, q, assume_reached_if_truncated=trunc_opt)
            rate = float(row["rewardPool"]) / float(row[divisor]) / 2.0 / L
            rew += rate * dt * ((sb if my_b is not None else 0) + (sa if my_a is not None else 0))
            pays_secs += dt * (okb + oka) / 2 / max(1, len(act))
    if not mids: return None
    end_mid = mids[-1][1]
    mtm = inv_y * end_mid + inv_n * (1 - end_mid) - cost
    # markouts per fill (vs mid 30 min later or end), per contract, + = good for us
    mk = []
    mt = np.array([m[0] for m in mids]); mv = np.array([m[1] for m in mids])
    for t, side, px, f, m0 in fills:
        j = np.searchsorted(mt, t + 1800); m1 = mv[min(j, len(mv) - 1)]
        mk.append(((m1 - px) if side == "b" else (px - m1), f))
    return dict(hours=secs / 3600, reward=rew, reward_per_day=rew / secs * DAY if secs else 0.0, mtm=mtm,
                n_fills=len(fills), filled_qty=sum(f for *_, f, _ in fills),
                markout30_per_contract=(sum(a * w for a, w in mk) / sum(w for _, w in mk)) if mk else np.nan,
                frac_side_qualifying=pays_secs / secs if secs else np.nan, capital=q * 1.0)


def main(qs=(50, 200, 1000)):
    b, pr, em, meta = load()
    pr = add_event_divisor(pr, em)
    out = []
    for slug, g in b.groupby("slug"):
        rows = pr[(pr.slug == slug)]
        if not len(rows) or slug not in meta.index: continue
        m = meta.loc[slug].to_dict()
        for q in qs:
            for mode in ("A", "B"):
                for div in ("n_prog", "n_event"):
                    r = sim_market(g, rows, m, q, mode, div)
                    if r is None: continue
                    out.append(dict(slug=slug, category=rows.category.iloc[0], periods="/".join(sorted(rows.period.unique())),
                                    q=q, mode=mode, divisor=div, n_prog=int(rows.n_prog.max()), n_event=int(rows.n_event.max()),
                                    **r))
    df = pd.DataFrame(out); df.to_csv(OUTD / "rescore_markets.csv", index=False)
    return df


if __name__ == "__main__":
    df = main()
    pd.set_option("display.width", 250)
    s = df.groupby(["q", "mode", "divisor"]).agg(markets=("slug", "nunique"), reward_day_sum=("reward_per_day", "sum"),
            reward_day_med=("reward_per_day", "median"), mtm=("mtm", "sum"), fills=("n_fills", "sum"), hours=("hours", "sum"))
    print(s.round(2))
