"""Landmark 'gain' (attenuation) flags from engine validation v2 (registry ``gain`` field, conventions.gain_policy).

MediaPipe pulls individual face shapes toward its mean shape: for some measurements a real difference between faces
shows up only partially in the landmarks (gain = detected change / true change, measured with known warps of 34
London faces; validation/results/engine_validation_v2.md section 3).

    attenuation_info(measure_id) -> dict | None      registry gain + policy (for consumers that only have an id)
    annotate_attenuation(results) -> results          sets attenuated / attenuation (+ role, note) on
                                                      MeasurementResult objects or result dicts; idempotent

Policies (values are never rescaled):
  not_graded  (gain < 0.45)       attenuated; role -> descriptive; interpretation vs norms / ideals suppressed
  widen       (0.45 <= gain < 0.85) attenuated; attenuation.interpretation_ci95 = ci95 widened away from the
                                  population centre c by 1/gain_lo: [min(a, c+(a-c)/g_lo), max(b, c+(b-c)/g_lo)]
  as_is / no_correction           not flagged (gain recorded in the registry only)
"""
from __future__ import annotations

import math
from typing import Any, Optional

from .registry import load_registry

ATTENUATED_POLICIES = ("not_graded", "widen")
NOTE_NOT_GRADED = ("Not graded: MediaPipe landmarks under-represent individual differences for this feature (engine "
                   "validation v2: a real difference shows up only about {pct} in the measurement). Shown as a descriptive "
                   "value only - no comparison with norms, ideals or percentiles.")
NOTE_WIDEN = ("Attenuated: MediaPipe landmarks under-represent individual differences for this feature (engine validation "
              "v2 gain {g} [95% CI {lo}-{hi}]); differences from typical faces are compressed, so the interpretation "
              "interval (attenuation.interpretation_ci95) is wider than the measurement ci95. The value is not rescaled.")


def _gain_table() -> dict:
    doc = load_registry()
    return {m["id"]: m["gain"] for m in doc.get("measurements", []) if isinstance(m.get("gain"), dict)}


def attenuation_info(measure_id: str) -> Optional[dict]:
    """Registry gain summary for a measurement whose policy flags it attenuated (not_graded / widen), else None."""
    g = _gain_table().get(measure_id)
    if not g or g.get("policy") not in ATTENUATED_POLICIES:
        return None
    pc = g.get("population_center") or {}
    return {"policy": g["policy"], "gain": g.get("value"), "gain_ci95": g.get("ci95"), "gain_class": g.get("class"),
            "limiting_component": g.get("limiting_warp"), "population_center": pc.get("value"),
            "population_center_n": pc.get("n"), "interpretation": "suppressed" if g["policy"] == "not_graded" else "widened",
            "source": g.get("source")}


def _fmt(x) -> str:
    return "n/a" if x is None else f"{x:.2f}"


def interpretation_interval(value, ci95, center, g_lo) -> Optional[list]:
    """ci95 (or the value) widened away from the population centre by 1/g_lo (never narrowed)."""
    if value is None or center is None or not g_lo or g_lo <= 0:
        return None
    a, b = (ci95[0], ci95[1]) if ci95 and None not in (ci95[0], ci95[1]) else (value, value)
    if not all(isinstance(x, (int, float)) and math.isfinite(x) for x in (a, b, center)):
        return None
    ea, eb = center + (a - center) / g_lo, center + (b - center) / g_lo
    return [float(min(a, ea, eb)), float(max(b, ea, eb))]


def _annotate_one(r: Any, info: dict) -> None:
    is_dict = isinstance(r, dict)
    get = (lambda k, d=None: r.get(k, d)) if is_dict else (lambda k, d=None: getattr(r, k, d))

    def put(k, v):
        if is_dict:
            r[k] = v
        else:
            setattr(r, k, v)

    gci = info.get("gain_ci95") or [None, None]
    att = dict(info)
    if info["policy"] == "not_graded":
        note = NOTE_NOT_GRADED.format(pct=f"{100 * info['gain']:.0f} %" if info.get("gain") else "partially")
        att.update(interpretation_ci95=None, deviation_factor=None, note=note)
        put("role", "descriptive")
    else:
        note = NOTE_WIDEN.format(g=_fmt(info.get("gain")), lo=_fmt(gci[0]), hi=_fmt(gci[1]))
        ci = get("ci95")
        att.update(interpretation_ci95=interpretation_interval(get("value"), list(ci) if ci else None,
                                                               info.get("population_center"), gci[0]),
                   deviation_factor=[1.0, round(1.0 / gci[0], 4)] if gci[0] else None, note=note)
    put("attenuated", True)
    put("attenuation", att)
    reasons = list(get("reasons") or [])
    if note not in reasons:
        reasons.append(note)
        put("reasons", reasons)


def annotate_attenuation(results):
    """Set ``attenuated`` / ``attenuation`` on MeasurementResult objects or result dicts (single item or iterable).
    Safe to call repeatedly (after fusion, merges, recompute)."""
    single = isinstance(results, dict) or hasattr(results, "id")
    items = [results] if single else list(results or [])
    table = None
    for r in items:
        mid = r.get("id") if isinstance(r, dict) else getattr(r, "id", None)
        if mid is None:
            continue
        if table is None:
            table = {k for k, g in _gain_table().items() if g.get("policy") in ATTENUATED_POLICIES}
        if mid in table:
            _annotate_one(r, attenuation_info(mid))
    return results if single else items
