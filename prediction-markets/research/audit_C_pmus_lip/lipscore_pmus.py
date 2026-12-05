"""Independent Polymarket-US LIP scorer, written from docs.polymarket.us/incentives/liquidity (fetched 2026-12-05)
and polymarket.us/rewards FAQ (rendered 2026-12-05):
  * per random second, each side walked from best price outward until cumulative RAW size >= targetSize; all orders
    at price levels inside that range score DF**ticks * size (level granularity: docs example "25,000 at best with
    target 20,000 -> second-best scores zero" implies the whole crossing level scores);
  * each side normalised to 1.0 per snapshot if target reached; maxSpread (half-width, $) pass/fail on the two
    size-adjusted prices (walk end prices); failed seconds forfeit.
  * tick = market orderPriceMinTickSize (NOT inferred from book gaps).
"""
from __future__ import annotations


def walk_side(levels, is_bid, target, df, tick, our_px=None, q=0.0):
    """levels: [(px, qty)] any order. Returns dict(total, ours, reached, adj_px, best)."""
    lv = {}
    for p, s in levels:
        if s > 0:
            k = round(p, 6); lv[k] = lv.get(k, 0.0) + s
    if our_px is not None and q > 0:
        k = round(our_px, 6); lv[k] = lv.get(k, 0.0) + q
    if not lv:
        return dict(total=0.0, ours=0.0, reached=False, adj_px=None, best=None)
    pxs = sorted(lv, reverse=is_bid)
    best = pxs[0]; cum = tot = ours = 0.0
    for p in pxs:
        w = df ** round(abs(best - p) / tick)
        tot += w * lv[p]
        if our_px is not None and abs(p - our_px) < 1e-9:
            ours = w * q
        cum += lv[p]
        if cum >= target - 1e-9:
            return dict(total=tot, ours=ours, reached=True, adj_px=p, best=best)
    return dict(total=tot, ours=ours, reached=False, adj_px=None, best=best)


def snapshot_share(bids, asks, target, df, tick, max_spread=None, bid_px=None, ask_px=None, q=0.0,
                   assume_reached_if_truncated=False, depth_cap=15):
    """Our normalised share (0..1) of each side for one snapshot. Returns (share_bid, share_ask, pays_bid, pays_ask)."""
    b = walk_side(bids, True, target, df, tick, bid_px, q)
    a = walk_side(asks, False, target, df, tick, ask_px, q)
    if assume_reached_if_truncated:   # stored books are cut at 15 levels: deeper levels carry weight <= df**15
        if not b["reached"] and len(bids) >= depth_cap: b["reached"] = True; b["adj_px"] = min(p for p, _ in bids)
        if not a["reached"] and len(asks) >= depth_cap: a["reached"] = True; a["adj_px"] = max(p for p, _ in asks)
    pays_b, pays_a = b["reached"], a["reached"]
    if max_spread is not None:
        ok = b["reached"] and a["reached"] and (a["adj_px"] - b["adj_px"]) <= 2 * max_spread + 1e-9
        pays_b = pays_a = ok
    sb = b["ours"] / b["total"] if pays_b and b["total"] > 0 else 0.0
    sa = a["ours"] / a["total"] if pays_a and a["total"] > 0 else 0.0
    return sb, sa, pays_b, pays_a


if __name__ == "__main__":   # doc examples
    lv = [(0.50, 1000), (0.49, 1000), (0.48, 1000), (0.47, 1000)]
    r = walk_side(lv, True, 4000, 0.30, 0.01)
    assert abs(1000 / r["total"] - 0.706) < 1e-3, r
    r = walk_side([(0.5, 25000), (0.49, 5000)], True, 20000, 0.3, 0.01)
    assert r["adj_px"] == 0.5 and r["total"] == 25000
    # max spread example: target 1000, bids reach by 49c, asks by 57c, ms 3.5c -> fail; 47/54 -> pass
    assert snapshot_share([(0.49, 1000)], [(0.57, 1000)], 1000, 0.3, 0.01, 0.035)[2] is False
    assert snapshot_share([(0.47, 1000)], [(0.54, 1000)], 1000, 0.3, 0.01, 0.035)[2] is True
    print("doc examples OK")
