"""Profile (lateral-view) measurements from silhouette landmarks.

Landmark sets are dicts id -> (x, y) in the HEAD frame (x anterior, y down; pitch removed), in image px units
unless stated. Ids whose definition exists in registry/measurements.yaml use the registry id, name and region;
others are proposals (research/profile/proposed_registry_entries.yaml).

Each spec declares which landmarks it needs, whether it depends on the head frame orientation (pitch) and whether
it needs an absolute scale. Intrinsic angles and distances-to-lines are invariant to in-plane rotation and image
scale; vertical proportions and "vertical through nasion/subnasale" constructions depend on the estimated head
pitch and receive its uncertainty.
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from typing import Callable, Optional

import numpy as np

from aesthetica.types import MeasurementResult
from . import curve as C


def _p(L, k):
    return np.asarray(L[k], float)


def _signed_ant(L, pt, a, b):
    """Signed distance of pt from the line a->b, positive = anterior (in front of the line)."""
    return float(-C.point_line_signed(_p(L, pt)[None], _p(L, a), _p(L, b))[0])


def _convexity(L, a, v, b):
    ang = C.angle_at(_p(L, a), _p(L, v), _p(L, b))
    # vertex behind the line a->b = concave profile -> report > 180
    if C.point_line_signed(_p(L, v)[None], _p(L, a), _p(L, b))[0] > 0:
        return 360.0 - ang
    return ang


def _vdist(L, a, b):
    return abs(_p(L, b)[1] - _p(L, a)[1])


@dataclass(frozen=True)
class Spec:
    id: str
    name: str
    region: str
    unit: str
    needs: tuple
    fn: Callable
    frame_dependent: bool = False
    needs_scale: bool = False         # value in mm (fn returns curve units; multiplied by mm_per_unit)
    needs_vertical: bool = False      # needs a head vertical that is not derived from the facial line itself
    registry: bool = True
    thresholds: tuple = ("abs", 1.5, 4.0)   # reliability: (kind, high, moderate)
    role: str = "descriptive"
    note: str = ""


def _ratio_th():
    return ("cv", 0.02, 0.05)


SPECS: list[Spec] = [
    # --- registry ids --------------------------------------------------------------------------------------------
    Spec("facial_convexity_angle_deg", "Facial convexity angle (g-sn-pg)", "profile", "deg", ("g", "sn", "pg"),
         lambda L, c: _convexity(L, "g", "sn", "pg")),
    Spec("nasomental_angle_deg", "Nasomental angle", "profile", "deg", ("n", "prn", "pg"),
         lambda L, c: C.angle_at(_p(L, "n"), _p(L, "prn"), _p(L, "pg")), role="community"),
    Spec("nasofrontal_angle_deg", "Nasofrontal angle", "nose", "deg", ("g", "n", "prn"),
         lambda L, c: C.angle_at(_p(L, "g"), _p(L, "n"), _p(L, "prn"))),
    Spec("nasolabial_angle_deg", "Nasolabial angle", "nose", "deg", ("c", "sn", "ls"),
         lambda L, c: C.angle_at(_p(L, "c"), _p(L, "sn"), _p(L, "ls"))),
    Spec("nasofacial_angle_deg", "Nasofacial angle", "profile", "deg", ("g", "pg", "n", "prn"),
         lambda L, c: C.line_angle(_p(L, "g"), _p(L, "pg"), _p(L, "n"), _p(L, "prn")), role="community"),
    Spec("mentolabial_angle_deg", "Mentolabial angle", "chin", "deg", ("li", "sl", "pg"),
         lambda L, c: C.angle_at(_p(L, "li"), _p(L, "sl"), _p(L, "pg"))),
    Spec("cervicomental_angle", "Cervicomental angle", "neck", "deg", ("me", "cer", "nk"),
         lambda L, c: C.angle_at(_p(L, "me"), _p(L, "cer"), _p(L, "nk"))),
    Spec("e_line_upper_lip_mm", "Upper lip to E-line (Ricketts)", "profile", "mm", ("ls", "prn", "pg"),
         lambda L, c: _signed_ant(L, "ls", "prn", "pg"), needs_scale=True, thresholds=("abs", 0.5, 1.5)),
    Spec("e_line_lower_lip_mm", "Lower lip to E-line (Ricketts)", "profile", "mm", ("li", "prn", "pg"),
         lambda L, c: _signed_ant(L, "li", "prn", "pg"), needs_scale=True, thresholds=("abs", 0.5, 1.5)),
    Spec("lower_face_proportion", "Lower face proportion (sn-me / n-me)", "overall", "ratio", ("sn", "me", "n"),
         lambda L, c: _vdist(L, "sn", "me") / _vdist(L, "n", "me"), frame_dependent=True, thresholds=_ratio_th()),
    Spec("thirds_mid_to_lower_ratio", "Middle to lower third ratio (g-sn / sn-me)", "overall", "ratio", ("g", "sn", "me"),
         lambda L, c: _vdist(L, "g", "sn") / _vdist(L, "sn", "me"), frame_dependent=True, thresholds=_ratio_th()),
    Spec("lower_third_lip_chin_ratio", "Upper lip to lower lip+chin height (sn-sto / sto-me)", "lower_face", "ratio",
         ("sn", "sto", "me"), lambda L, c: _vdist(L, "sn", "sto") / _vdist(L, "sto", "me"), frame_dependent=True,
         thresholds=_ratio_th()),
    Spec("nasal_height_proportion", "Nasal height proportion (n-sn / n-me)", "nose", "ratio", ("n", "sn", "me"),
         lambda L, c: _vdist(L, "n", "sn") / _vdist(L, "n", "me"), frame_dependent=True, thresholds=_ratio_th()),
    Spec("chin_height_proportion", "Chin height proportion (sl-me / sn-me)", "chin", "ratio", ("sl", "me", "sn"),
         lambda L, c: _vdist(L, "sl", "me") / _vdist(L, "sn", "me"), frame_dependent=True, thresholds=_ratio_th()),
    # --- proposed ids (research/profile/proposed_registry_entries.yaml) ------------------------------------------
    Spec("total_facial_convexity_angle_deg", "Total facial convexity angle (g-prn-pg)", "profile", "deg",
         ("g", "prn", "pg"), lambda L, c: C.angle_at(_p(L, "g"), _p(L, "prn"), _p(L, "pg")), registry=True),
    Spec("e_line_upper_lip_ratio", "Upper lip to E-line (% of E-line length)", "lips", "% of prn-pg",
         ("ls", "prn", "pg"), lambda L, c: 100 * _signed_ant(L, "ls", "prn", "pg") / np.linalg.norm(_p(L, "prn") - _p(L, "pg")),
         registry=True, thresholds=("abs", 0.6, 1.5)),
    Spec("e_line_lower_lip_ratio", "Lower lip to E-line (% of E-line length)", "lips", "% of prn-pg",
         ("li", "prn", "pg"), lambda L, c: 100 * _signed_ant(L, "li", "prn", "pg") / np.linalg.norm(_p(L, "prn") - _p(L, "pg")),
         registry=True, thresholds=("abs", 0.6, 1.5)),
    Spec("s_line_upper_lip_ratio", "Upper lip to S-line (Steiner, % of S-line length)", "lips", "% of s-pg",
         ("ls", "s_pt", "pg"), lambda L, c: 100 * _signed_ant(L, "ls", "s_pt", "pg") / np.linalg.norm(_p(L, "s_pt") - _p(L, "pg")),
         registry=True, thresholds=("abs", 0.6, 1.5)),
    Spec("s_line_lower_lip_ratio", "Lower lip to S-line (Steiner, % of S-line length)", "lips", "% of s-pg",
         ("li", "s_pt", "pg"), lambda L, c: 100 * _signed_ant(L, "li", "s_pt", "pg") / np.linalg.norm(_p(L, "s_pt") - _p(L, "pg")),
         registry=True, thresholds=("abs", 0.6, 1.5)),
    Spec("s_line_upper_lip_mm", "Upper lip to S-line (Steiner)", "lips", "mm", ("ls", "s_pt", "pg"),
         lambda L, c: _signed_ant(L, "ls", "s_pt", "pg"), needs_scale=True, registry=True, thresholds=("abs", 0.5, 1.5)),
    Spec("s_line_lower_lip_mm", "Lower lip to S-line (Steiner)", "lips", "mm", ("li", "s_pt", "pg"),
         lambda L, c: _signed_ant(L, "li", "s_pt", "pg"), needs_scale=True, registry=True, thresholds=("abs", 0.5, 1.5)),
    Spec("chin_projection_zero_meridian_ratio", "Chin projection vs. nasion vertical (zero meridian, % of n-me height)",
         "chin", "% of n-me", ("pg", "n", "me"),
         lambda L, c: 100 * (_p(L, "pg")[0] - _p(L, "n")[0]) / _vdist(L, "n", "me"),
         frame_dependent=True, needs_vertical=True, registry=True, thresholds=("abs", 1.0, 2.5)),
    Spec("chin_projection_sn_vertical_ratio", "Chin projection vs. subnasale vertical (% of n-me height)", "chin",
         "% of n-me", ("pg", "sn", "n", "me"),
         lambda L, c: 100 * (_p(L, "pg")[0] - _p(L, "sn")[0]) / _vdist(L, "n", "me"),
         frame_dependent=True, needs_vertical=True, registry=True, thresholds=("abs", 1.0, 2.5)),
    Spec("nasal_dorsum_convexity_ratio", "Nasal dorsum mean deviation from the n-prn line over its central 60 % "
         "(% of nasal length; + = convex/hump, - = concave)", "nose", "% of n-prn", ("n", "prn", "_dorsum_mean_dev"),
         lambda L, c: 100 * float(L["_dorsum_mean_dev"]) / np.linalg.norm(_p(L, "prn") - _p(L, "n")),
         registry=True, thresholds=("abs", 0.6, 1.5)),
    Spec("nasal_tip_projection_sn_ratio", "Nasal tip projection from subnasale / nasal length (silhouette proxy)",
         "nose", "ratio", ("prn", "sn", "n"),
         lambda L, c: (_p(L, "prn")[0] - _p(L, "sn")[0]) / np.linalg.norm(_p(L, "prn") - _p(L, "n")),
         frame_dependent=True, registry=True, thresholds=_ratio_th()),
    Spec("lower_face_throat_angle_deg", "Lower face-throat angle (sn-gn-cer)", "neck", "deg", ("sn", "gn", "cer"),
         lambda L, c: C.angle_at(_p(L, "sn"), _p(L, "gn"), _p(L, "cer")), registry=True),
    Spec("lower_vertical_height_depth_ratio", "Lower vertical height-depth ratio (sn-gn / cer-gn)", "neck", "ratio",
         ("sn", "gn", "cer"),
         lambda L, c: np.linalg.norm(_p(L, "sn") - _p(L, "gn")) / np.linalg.norm(_p(L, "cer") - _p(L, "gn")),
         registry=True, thresholds=_ratio_th()),
    Spec("forehead_inclination_deg", "Forehead inclination from the head vertical (+ = sloping back)", "forehead",
         "deg", ("g", "fh_pt"),
         lambda L, c: float(np.degrees(np.arctan2(_p(L, "g")[0] - _p(L, "fh_pt")[0], _p(L, "g")[1] - _p(L, "fh_pt")[1]))),
         frame_dependent=True, registry=True, thresholds=("abs", 2.0, 5.0)),
]

NOT_MEASURABLE_FROM_SILHOUETTE = {
    "nasal_tip_projection_ratio": "Goode ratio needs the alar crease (alar-facial groove), which is not on the "
                                  "silhouette; see nasal_tip_projection_sn_ratio (silhouette proxy, not Goode)",
    "gonial_angle_softtissue_deg": "the soft-tissue jaw angle is an internal edge in a lateral photograph (not on the "
                                   "anterior silhouette); not implemented",
}

SPEC_BY_ID = {s.id: s for s in SPECS}


@lru_cache(maxsize=1)
def _registry_meta() -> dict:
    try:
        import yaml
        from aesthetica import paths
        doc = yaml.load((paths.registry_dir() / "measurements.yaml").read_text(), Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader))
        return {m["id"]: {"name": m.get("name"), "region": m.get("region"), "role": m.get("role"), "unit": m.get("unit")}
                for m in doc.get("measurements", [])}
    except Exception:
        return {}


def _reliability(sd, value, th) -> str:
    if sd is None or not np.isfinite(sd):
        return "unavailable"
    kind, hi, mo = th
    x = sd if kind == "abs" else sd / max(abs(value), 1e-9)
    return "high" if x <= hi else ("moderate" if x <= mo else "low")


def compute(samples: list[dict], ctx: dict, gates: Optional[dict] = None) -> list[MeasurementResult]:
    """samples: list of landmark sets (head frame, curve units); the first one is the point estimate basis
    (all samples are used for the spread). ctx: mm_per_unit (float|None), scale_source, vertical_ok (bool),
    vertical_reason, pitch_sd_deg (float), yaw (dict: offset_deg, sd_deg), sd_inflation (dict id->factor),
    input_id, extra_reasons (dict id->list), low_reliability (dict id->reason). gates: id -> reason (exclude)."""
    gates = gates or {}
    reg = _registry_meta()
    out: list[MeasurementResult] = []
    mmu = ctx.get("mm_per_unit")
    rng = np.random.default_rng(12345)
    pitch_sd = float(ctx.get("pitch_sd_deg") or 0.0)
    yaw = ctx.get("yaw") or {}
    infl = ctx.get("sd_inflation", {})
    extra = ctx.get("extra_reasons", {})
    lowrel = ctx.get("low_reliability", {})
    for sp in SPECS:
        meta = reg.get(sp.id, {}) if sp.registry else {}
        name = meta.get("name") or sp.name
        region = meta.get("region") or sp.region
        role = meta.get("role") or sp.role

        def nm(reasons):
            return MeasurementResult(id=sp.id, name=name, region=region, value=None, unit=sp.unit, sd=None, ci95=None,
                                     status="not_measurable", reliability="unavailable", reasons=list(reasons),
                                     per_input=[], role=role)
        if sp.id in gates:
            out.append(nm([gates[sp.id]]))
            continue
        missing = [k for k in sp.needs if k not in samples[0]]
        if missing:
            out.append(nm([f"landmark(s) not located: {', '.join(missing)}"] + extra.get("_missing", [])))
            continue
        if sp.needs_scale and not mmu:
            out.append(nm(["absolute scale unknown in a single lateral photograph (pass options['mm_per_px'] or a "
                           "metric pose); the scale-free *_ratio variant is reported instead"]))
            continue
        if sp.needs_vertical and not ctx.get("vertical_ok"):
            out.append(nm([ctx.get("vertical_reason") or "no independent head vertical (Frankfort horizontal) available"]))
            continue
        vals = []
        for k, L in enumerate(samples):
            if any(n_ not in L for n_ in sp.needs):
                continue
            Lk = L
            if sp.frame_dependent and pitch_sd > 0 and k > 0:
                ang = np.radians(rng.normal(0.0, pitch_sd))
                Lk = {n_: (v if n_.startswith("_") else C.rotate(np.asarray(v, float)[None], ang)[0])
                      for n_, v in L.items()}
            if yaw.get("sd_deg") or yaw.get("offset_deg"):
                d = np.radians(rng.normal(yaw.get("offset_deg") or 0.0, yaw.get("sd_deg") or 0.0)) if k > 0 else \
                    np.radians(yaw.get("offset_deg") or 0.0)
                x0 = np.mean([v[0] for n_, v in Lk.items() if not n_.startswith("_")])
                Lk = {n_: (v if n_.startswith("_") else np.array([x0 + (v[0] - x0) / max(np.cos(d), 0.2), v[1]]))
                      for n_, v in Lk.items()}
            try:
                v = float(sp.fn(Lk, ctx))
            except Exception:
                continue
            if np.isfinite(v):
                vals.append(v * (mmu if sp.needs_scale else 1.0))
        if not vals:
            out.append(nm(["measurement could not be evaluated"]))
            continue
        vals = np.asarray(vals)
        value = float(vals[0]) if len(vals) == 1 else float(np.median(vals))
        sd = float(np.std(vals, ddof=1)) if len(vals) > 2 else None
        if sd is not None:
            sd *= float(infl.get(sp.id, infl.get("_default", 1.0)))
            floor = ctx.get("sd_floor", {}).get(sp.id)
            if floor:
                sd = float(np.hypot(sd, floor))
        ci = (value - 1.96 * sd, value + 1.96 * sd) if sd is not None else None
        rel = _reliability(sd, value, sp.thresholds)
        reasons = list(extra.get(sp.id, []))
        if sp.id in lowrel:
            rel = "low"
            reasons.append(lowrel[sp.id])
        if sp.frame_dependent:
            reasons.append(f"depends on the estimated head pitch ({ctx.get('pitch_source', 'unknown')}, "
                           f"SD {pitch_sd:.1f} deg)")
        if sp.needs_scale:
            reasons.append(f"absolute scale from {ctx.get('scale_source')}")
        status = "measured"
        if yaw.get("offset_deg"):
            status = "corrected"
        out.append(MeasurementResult(
            id=sp.id, name=name, region=region, value=value, unit=sp.unit, sd=sd, ci95=ci, status=status,
            reliability=rel, reasons=reasons,
            per_input=[{"input_id": ctx.get("input_id"), "value": value, "sd": sd, "method": "profile_silhouette",
                        "weight": 1.0, "excluded_reason": None, "n_samples": int(len(vals)),
                        "registry_id": bool(sp.registry)}],
            role=role))
    for mid, why in NOT_MEASURABLE_FROM_SILHOUETTE.items():
        meta = reg.get(mid, {})
        out.append(MeasurementResult(id=mid, name=meta.get("name") or mid, region=meta.get("region") or "profile",
                                     value=None, unit=meta.get("unit") or "", sd=None, ci95=None,
                                     status="not_measurable", reliability="unavailable", reasons=[why], per_input=[],
                                     role=meta.get("role") or "descriptive"))
    return out


def point_values(L: dict, mm_per_unit: Optional[float] = None) -> dict:
    """Plain formula evaluation for one landmark set (used for ground truth and tests). mm specs use mm_per_unit
    (1.0 for GT curves in mm)."""
    out = {}
    for sp in SPECS:
        if any(k not in L for k in sp.needs):
            continue
        if sp.needs_scale and not mm_per_unit:
            continue
        try:
            v = float(sp.fn(L, {}))
        except Exception:
            continue
        out[sp.id] = v * (mm_per_unit if sp.needs_scale else 1.0)
    return out
