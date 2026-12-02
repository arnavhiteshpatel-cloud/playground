"""Combine true-profile results (aesthetica.profile.analyze_profile) with frontal measurement results.

Registry-driven (registry/measurements.yaml):
  * ``preferred_source.method == "profile_silhouette"``: the profile MeasurementResult is the reported value whenever it
    has a value; the frontal (MediaPipe-depth) estimate is kept only as a weight-0 per_input entry - never averaged.
  * ``preferred_source.method == "frontal"`` (shared vertical proportions): the frontal value is reported; profile
    values are kept as weight-0 per_input entries and used only when no frontal value exists (different menton
    definition on the silhouette).
  * ``profile_reliability_cap`` / ``profile_caveats`` from the registry are applied to profile results.
  * Several profile inputs (e.g. left and right profile): the best one is reported (status, reliability, then SD);
    the others are kept as weight-0 entries (left/right differences include true asymmetry, so they are not averaged).

``profile_fusion_input`` builds a per-input record for aesthetica.fusion so that its view tiers rank a lateral photo
first for ``view: profile`` measurements (view_override {view_class: profile, yaw: +-90}).
"""
from __future__ import annotations

from dataclasses import replace
from typing import Iterable, Optional

from ..types import MeasurementResult
from .registry import measurement_specs

PROFILE_METHOD = "profile_silhouette"
_REL = ("unavailable", "low", "moderate", "high")
_STATUS = {"corrected": 3, "measured": 2, "estimated": 1, "not_measurable": 0}


def _as_result(m) -> MeasurementResult:
    if isinstance(m, MeasurementResult):
        return m
    d = dict(m)
    ci = d.get("ci95")
    return MeasurementResult(id=d["id"], name=d.get("name", d["id"]), region=d.get("region", "profile"), value=d.get("value"),
                             unit=d.get("unit", ""), sd=d.get("sd"), ci95=tuple(ci) if ci else None,
                             status=d.get("status", "not_measurable"), reliability=d.get("reliability", "unavailable"),
                             reasons=list(d.get("reasons") or []), per_input=list(d.get("per_input") or []),
                             role=d.get("role", "descriptive"), manual_override=bool(d.get("manual_override", False)),
                             geometry=d.get("geometry"), attenuated=bool(d.get("attenuated", False)),
                             attenuation=d.get("attenuation"))


def _has_value(m: Optional[MeasurementResult]) -> bool:
    return m is not None and m.value is not None and m.status != "not_measurable" and m.reliability != "unavailable"


def _cap(m: MeasurementResult, cap: str, reason: str) -> MeasurementResult:
    if _REL.index(m.reliability) > _REL.index(cap):
        return replace(m, reliability=cap, reasons=list(m.reasons) + [reason])
    return m


def _apply_registry_caps(m: MeasurementResult, spec: dict, context: Optional[dict]) -> MeasurementResult:
    rc = spec.get("profile_reliability_cap")
    if rc and _has_value(m):
        m = _cap(m, rc.get("cap", "low"), rc.get("reason", "registry profile reliability cap"))
    dist = (context or {}).get("distance_m")
    for cv in spec.get("profile_caveats") or []:
        cond = str(cv.get("condition", ""))
        if cond.startswith("camera distance <=") and isinstance(dist, (int, float)):
            lim = float(cond.split("<=")[1].split("m")[0])
            if dist <= lim and _has_value(m):
                m = _cap(m, "low", f"{cond}: {cv.get('evidence', '')}")
    return m


def _rank(m: MeasurementResult):
    sd = m.sd if (m.sd is not None) else float("inf")
    return (_STATUS.get(m.status, 0), _REL.index(m.reliability) if m.reliability in _REL else 0, -sd)


def _weight0(m: MeasurementResult, why: str, method: Optional[str] = None) -> list:
    out = []
    for e in m.per_input or [{"input_id": None, "value": m.value, "sd": m.sd, "method": method or "raw2d"}]:
        d = dict(e)
        if d.get("value") is None and m.value is not None and len(m.per_input or []) <= 1:
            d["value"] = m.value
        d["weight"] = 0.0
        d["excluded_reason"] = why + (f" (was: {e.get('excluded_reason')})" if e.get("excluded_reason") else "")
        out.append(d)
    return out


def merge_profile_measurements(measurements: Iterable, profile_measurements: Iterable,
                               context: Optional[dict] = None) -> list:
    """Return the measurement list with true-profile results merged in (see module docstring).

    measurements: frontal / fused results (MeasurementResult or dicts); profile_measurements: results from one or more
    ProfileResult.measurements (MeasurementResult or dicts, per_input[0].method == 'profile_silhouette').
    context: optional {input_id: {"distance_m": float}} or {"distance_m": float} for registry profile caveats.
    Output items have the same type as the inputs where possible (dicts stay dicts)."""
    specs = {s["id"]: s for s in measurement_specs()}
    front_in = list(measurements or [])
    as_dict = bool(front_in) and isinstance(front_in[0], dict)
    front = {}
    order = []
    for m in front_in:
        r = _as_result(m)
        front[r.id] = r
        order.append(r.id)
    prof: dict[str, list] = {}
    for m in profile_measurements or []:
        r = _as_result(m)
        iid = (r.per_input[0].get("input_id") if r.per_input else None)
        ctx = (context or {}).get(iid, context) if isinstance(context, dict) and iid in (context or {}) else context
        r = _apply_registry_caps(r, specs.get(r.id, {}), ctx if isinstance(ctx, dict) else None)
        prof.setdefault(r.id, []).append(r)
        if r.id not in order:
            order.append(r.id)
    out = []
    for mid in order:
        spec = specs.get(mid, {})
        f = front.get(mid)
        ps = sorted(prof.get(mid, []), key=_rank, reverse=True)
        best = next((p for p in ps if _has_value(p)), None)
        others = [p for p in ps if p is not best]
        pref = (spec.get("preferred_source") or {}).get("method", "frontal" if f is not None else PROFILE_METHOD)
        if not ps:
            out.append(f)
            continue
        extra = []
        for p in others:
            extra += _weight0(p, "other lateral photo (best lateral value reported; left/right not averaged)", PROFILE_METHOD)
        if pref == PROFILE_METHOD and best is not None:
            if f is not None:
                extra += _weight0(f, "frontal MediaPipe-depth estimate superseded by the true-profile measurement")
            reasons = ["from a true lateral photo (profile silhouette; preferred source for this measurement)"] + list(best.reasons)
            out.append(replace(best, reasons=reasons, per_input=list(best.per_input) + extra,
                               role=spec.get("role", best.role), name=spec.get("name", best.name), region=spec.get("region", best.region)))
            continue
        if f is not None and _has_value(f):
            if best is not None:
                extra += _weight0(best, "lateral-photo value kept for reference: frontal value preferred for this measurement "
                                        "(different landmark definitions)", PROFILE_METHOD)
            out.append(replace(f, per_input=list(f.per_input) + extra))
            continue
        if best is not None:
            note = ("from a true lateral photo; no frontal value available" if pref != PROFILE_METHOD else
                    "from a true lateral photo")
            if pref == "frontal":
                note += " - profile definition (silhouette menton) differs from the frontal one"
            if f is not None:
                extra += _weight0(f, "frontal analysis: " + ("; ".join(f.reasons[:2]) or "not measurable"))
            out.append(replace(best, reasons=[note] + list(best.reasons), per_input=list(best.per_input) + extra,
                               role=spec.get("role", best.role), name=spec.get("name", best.name), region=spec.get("region", best.region)))
            continue
        # neither has a value: keep the frontal result (or the best profile refusal) and attach the other as context
        base = f if f is not None else ps[0]
        extra_nm = [] if f is None else [e for p in ps for e in _weight0(p, "lateral photo: " + ("; ".join(p.reasons[:2]) or "not measurable"), PROFILE_METHOD)]
        out.append(replace(base, per_input=list(base.per_input) + extra_nm + (extra if f is None else [])))
    from .attenuation import annotate_attenuation
    annotate_attenuation(out)   # validation v2 gain flags (fusion may have rebuilt results without them)
    if as_dict:
        from .compute import result_to_dict
        out = [result_to_dict(m) if isinstance(m, MeasurementResult) else m for m in out]
    return out


def profile_fusion_input(input_id: str, profile_measurements: Iterable, facing: Optional[str] = None, **extra) -> dict:
    """Per-input record for aesthetica.fusion: a lateral photo with view_override so that fusion's view tiers rank it
    first for view: profile measurements (and exclude it for frontal measurements when frontal evidence exists)."""
    yaw = -90.0 if str(facing or "").lower().startswith("l") else 90.0
    rec = {"input_id": input_id, "measurements": list(profile_measurements or []), "face": None, "pose": None,
           "normalized": None, "quality": None, "kind": "image", "summary": {"pose": {"yaw": yaw, "view_class": "profile"}},
           "view_override": {"view_class": "profile", "yaw": yaw}}
    rec.update(extra)
    return rec
