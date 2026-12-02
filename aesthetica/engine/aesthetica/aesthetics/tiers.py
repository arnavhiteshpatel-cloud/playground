"""Score scale, percentile wording and tier-probability math (Aesthetica convention v1, D-011/D-012).

Display scale (labelled CONVENTION, TRM-style "5 = median, 1 point = 1 SD"):
    score10 = 5 + z
where z is the estimated within-panel standardised panel-average rating.  The reference panel-mean z values are
consistent with a normal distribution (Shapiro-Wilk p = .90 female / .42 male), so 5 + Phi^-1(empirical
position) ~ 5 + z.  With ~100 reference faces per sex nothing beyond ~2 SD (bottom/top ~2 %) is resolvable, so
the displayed scale is capped at [3.0, 7.0]; values beyond the cap are reported as "below / above the reference
panel's measurable range" and never as extrapolated percentiles or top tiers (review_wave1 F-02).

Tier bands are the integer-rounding bins of the 5 + z scale (Aesthetica's own convention; community tier ORDER and
names mapped onto them; NOT taken from any forum post).  Tier probabilities are always reported; the display is
the most likely tier with its probability plus the plausible (80 %) range, never a blanket "indeterminate".
"""
from __future__ import annotations

import math
from typing import Optional

import numpy as np

DISPLAY_MIN, DISPLAY_MAX = 3.0, 7.0


def _phi(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def z_to_score10(z: float) -> float:
    """Unclipped convention score (internal); use display_score for what is shown."""
    return 5.0 + float(z)


def display_score(s: float) -> dict:
    """Clip to the panel's measurable range and say so."""
    if s >= DISPLAY_MAX:
        return {"value": DISPLAY_MAX, "beyond": "above", "text": f"{DISPLAY_MAX:.1f}+ (above the reference panel's measurable range, top ~2%)"}
    if s <= DISPLAY_MIN:
        return {"value": DISPLAY_MIN, "beyond": "below", "text": f"{DISPLAY_MIN:.1f} or below (bottom ~2% of the reference panel's range)"}
    return {"value": round(s, 1), "beyond": None, "text": f"{s:.1f}"}


def _edges(t):
    lo, hi = t["score10_range"]
    return (-math.inf if lo is None else float(lo)), (math.inf if hi is None else float(hi))


def tier_probabilities(mean: float, sd: float, tiers: list[dict]) -> dict:
    """P(band) under a normal predictive distribution of the (unclipped) score10 = 5 + z.  Bands tile the real
    line (first band open below, last open above), so the probabilities sum to 1."""
    sd = max(float(sd), 1e-6)
    out = {}
    for t in tiers:
        lo, hi = _edges(t)
        out[t["id"]] = max(0.0, _phi((hi - mean) / sd) - _phi((lo - mean) / sd))
    s = sum(out.values())
    return {k: v / s for k, v in out.items()}


def bands_spanned(lo: float, hi: float, tiers: list[dict]) -> list[str]:
    ids = []
    for t in tiers:
        a, b = _edges(t)
        if hi >= a and lo < b:
            ids.append(t["id"])
    return ids


def tier_display(probs: dict, interval80: tuple, tiers: list[dict], rules: dict) -> dict:
    """D-011 display rule:
    * 'single'    : most likely tier has P >= single_min (0.6)
    * 'boundary'  : two adjacent tiers together >= boundary_min (0.8)
    * 'most_likely_with_range' otherwise: most likely tier with its P, plus the tiers covered by the 80 % interval.
    Always accompanied by the full tier_probabilities (caller)."""
    order = [t["id"] for t in tiers]
    by_id = {t["id"]: t for t in tiers}
    ranked = sorted(probs.items(), key=lambda kv: (-kv[1], order.index(kv[0])))
    top, p_top = ranked[0]
    second, p2 = ranked[1]
    spanned = bands_spanned(interval80[0], interval80[1], tiers)
    lab = lambda i: by_id[i]["neutral_label"]  # noqa: E731
    res = {"most_likely": top, "most_likely_probability": round(p_top, 3), "plausible_range": spanned,
           "plausible_range_labels": [lab(i) for i in spanned]}
    if p_top >= rules.get("single_min", 0.6):
        res.update(kind="single", tier_ids=[top], text=f"{lab(top)} (probability {p_top:.0%})")
    elif abs(order.index(top) - order.index(second)) == 1 and p_top + p2 >= rules.get("boundary_min", 0.8):
        pair = sorted([top, second], key=order.index)
        res.update(kind="boundary", tier_ids=pair,
                   text=f"{lab(pair[0])}–{lab(pair[1])} boundary (combined probability {p_top + p2:.0%})")
    else:
        rng = (f"{lab(spanned[0])} to {lab(spanned[-1])}" if len(spanned) > 1 else lab(spanned[0])) if spanned else lab(top)
        res.update(kind="most_likely_with_range", tier_ids=[top],
                   text=f"Most likely {lab(top)} (probability {p_top:.0%}); plausible range {rng}")
    return res


def reference_percentile(z: float, ref_sorted: np.ndarray, cap: tuple = (2.0, 98.0)) -> Optional[dict]:
    """Empirical position (mid-rank, 0-100) of z among a reference panel's face z values, capped to the range the
    panel can resolve."""
    if ref_sorted is None or len(ref_sorted) == 0 or z is None or not np.isfinite(z):
        return None
    ref_sorted = np.asarray(ref_sorted, dtype=float)
    below = np.searchsorted(ref_sorted, z, side="left")
    at = np.searchsorted(ref_sorted, z, side="right") - below
    p = 100.0 * (below + 0.5 * at) / len(ref_sorted)
    if p > cap[1]:
        return {"value": cap[1], "beyond": "above", "n": int(len(ref_sorted))}
    if p < cap[0]:
        return {"value": cap[0], "beyond": "below", "n": int(len(ref_sorted))}
    return {"value": round(p), "beyond": None, "n": int(len(ref_sorted))}
