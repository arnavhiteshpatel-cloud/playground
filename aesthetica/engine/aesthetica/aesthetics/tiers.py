"""Score scale, percentile wording and community-tier probability math.

Scale (registry/tier_frameworks.yaml `recommended_app_framework`, a community CONVENTION):
    score10 = clip(5 + Phi^-1(p), 1.0, 9.2)
where p is the position of the face's (estimated) panel-average rating within the reference faces of the same
sex presentation.  Our model predicts z = the within-(dataset, sex) standardised panel-average rating; the
reference distribution of z is consistent with a normal (Shapiro-Wilk p = .91 female / .38 male, see
docs/METHODOLOGY.md), so 5 + Phi^-1(Phi(z)) = 5 + z: one display point = one SD of panel-average ratings among
the reference faces.  This is a labelled display convention, not a claim that attractiveness is normal.
"""
from __future__ import annotations

import math
from typing import Optional

import numpy as np

SCORE_MIN, SCORE_MAX = 1.0, 9.2


def _phi(x):
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def z_to_score10(z: float) -> float:
    return float(min(SCORE_MAX, max(SCORE_MIN, 5.0 + z)))


def tier_probabilities(mean: float, sd: float, tiers: list[dict]) -> dict:
    """P(band) for a normal predictive distribution of the (unclipped) score10 = 5 + z.  Mass beyond the display
    cap is assigned to the highest *assignable* band (the score is clipped, so a never-assigned band gets 0) and
    mass below the floor to the lowest band.  Probabilities sum to 1."""
    sd = max(float(sd), 1e-6)
    out = {}
    assignable = [t for t in tiers if not t.get("never_assigned")]
    for t in tiers:
        lo, hi = t["score10_range"]
        lo = -math.inf if lo is None else lo
        hi = math.inf if hi is None else hi
        out[t["id"]] = 0.0 if t.get("never_assigned") else _phi((hi - mean) / sd) - _phi((lo - mean) / sd)
    # move mass of never-assigned bands into the nearest assignable band
    for t in tiers:
        if t.get("never_assigned"):
            lo, hi = t["score10_range"]
            lo = -math.inf if lo is None else lo
            hi = math.inf if hi is None else hi
            mass = _phi((hi - mean) / sd) - _phi((lo - mean) / sd)
            centre = lo if math.isfinite(lo) else hi
            near = min(assignable, key=lambda a: min(abs((a["score10_range"][0] or -99) - centre),
                                                     abs((a["score10_range"][1] or 99) - centre)))
            out[near["id"]] += mass
    s = sum(out.values())
    return {k: v / s for k, v in out.items()}


def bands_spanned(lo: float, hi: float, tiers: list[dict]) -> list[str]:
    ids = []
    for t in tiers:
        a, b = t["score10_range"]
        a = -math.inf if a is None else a
        b = math.inf if b is None else b
        if hi >= a and lo < b and not t.get("never_assigned"):
            ids.append(t["id"])
    return ids


def tier_label(probs: dict, interval80: tuple, tiers: list[dict], rules: dict, model_dominated: bool) -> dict:
    """Display rule (tier_frameworks.yaml uncertainty_to_tier_rules, adapted):
    * modal tier if P(modal) >= modal_min (0.6);
    * else boundary label if the two most probable tiers are adjacent and together >= boundary_min (0.8);
    * else 'indeterminate'.  If the 80 % interval spans >= 3 bands the label is 'indeterminate' as well.
    The reason distinguishes model-limited indeterminacy (the usual case: faces are only partly predictable from
    photos) from photo-limited indeterminacy (retaking photos would help)."""
    order = [t["id"] for t in tiers]
    by_id = {t["id"]: t for t in tiers}
    ranked = sorted(probs.items(), key=lambda kv: -kv[1])
    spanned = bands_spanned(interval80[0], interval80[1], tiers)
    res = {"display": None, "kind": None, "tier_ids": [], "reason": None, "bands_in_80pct_interval": spanned}
    top, p_top = ranked[0]
    if len(spanned) >= rules.get("indeterminate_if_interval_spans", 3):
        res.update(kind="indeterminate", reason=("the 80% interval spans %d tiers; " % len(spanned)) + (
            "this reflects how weakly appearance in photos predicts panel ratings, not a photo problem"
            if model_dominated else "photo-related uncertainty is large; better photos would narrow it"))
    elif p_top >= rules.get("modal_min", 0.6):
        res.update(kind="modal", tier_ids=[top])
    else:
        second, p2 = ranked[1]
        if abs(order.index(top) - order.index(second)) == 1 and p_top + p2 >= rules.get("boundary_min", 0.8):
            pair = sorted([top, second], key=order.index)
            res.update(kind="boundary", tier_ids=pair)
        else:
            res.update(kind="indeterminate", reason="no single tier or adjacent pair is sufficiently probable")
    if res["kind"] == "modal":
        t = by_id[res["tier_ids"][0]]
        res["display"] = t["neutral_label"]
    elif res["kind"] == "boundary":
        a, b = (by_id[i] for i in res["tier_ids"])
        res["display"] = f"{a['neutral_label']}–{b['neutral_label']} boundary"
    else:
        res["display"] = "Tier indeterminate"
    # never display the bottom band label (framework rule)
    if res["kind"] == "modal" and by_id[res["tier_ids"][0]].get("never_displayed"):
        res["display"] = "Below average (with uncertainty)"
    return res


def reference_percentile(z: float, ref_sorted: np.ndarray) -> Optional[float]:
    """Empirical position (0-100) of z among the reference faces' panel-average z values (mid-rank)."""
    if ref_sorted is None or len(ref_sorted) == 0 or not np.isfinite(z):
        return None
    below = np.searchsorted(ref_sorted, z, side="left")
    at = np.searchsorted(ref_sorted, z, side="right") - below
    return float(100.0 * (below + 0.5 * at) / len(ref_sorted))
