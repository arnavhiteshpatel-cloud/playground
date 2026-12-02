"""Measurement-level fusion of independently analysed inputs (photos, selected video frames, a multi-view 3D
reconstruction) + consistency report.

Principles
----------
* Every input is analysed on its own first (pipeline per-input stages); fusion only sees the per-input
  ``MeasurementResult`` lists, never overall ratings. The aesthetics stage runs once on the fused measurements.
* View complementarity (gating by the registry ``view`` / ``dims`` of each measurement):
    - frontal 2D measurements: only frontal / near-frontal inputs whose value is ``measured``/``corrected``; oblique
      inputs that only provide the unvalidated frontalised fallback (``estimated``) are excluded when such frontal
      evidence exists;
    - profile / 3D measurements: the best available evidence tier is used, in the order profile view (|yaw| >= 60)
      > multi-view 3D reconstruction (when it observed the depth of the involved landmarks) > oblique view
      (30-60 deg) > near-frontal view (depth inferred by the landmark model); lower tiers are excluded with a reason;
    - ``any``-view measurements: all inputs.
* Reliability gating: ``unavailable`` / ``not_measurable`` inputs are excluded; variances are inflated by the
  reliability class (high x1, moderate x2, low x4 - a documented heuristic, not fitted); inputs without an SD get a
  conservative SD (2x the largest SD of the other inputs, or 10 % of |value|).
* Correlation model between inputs i, j (``correlation_matrix``): identical files rho = 1; otherwise
  rho = k_pose * k_expr * [rho_sys + (1 - rho_sys) exp(-|dt| / TAU_T)] for frames of the same video and
  k_pose * k_expr * rho_sys for separate photos, with k_pose = exp(-0.5 [(dyaw/15)^2 + (dpitch/10)^2 + (droll/15)^2]),
  k_expr = exp(-0.5 (|d blendshapes| / 0.25)^2), rho_sys = 0.5 (default of research/photography ROBUSTNESS_SPEC C10
  until measured). The core then down-weights redundant inputs and computes the honest variance.
* Robust estimate + outliers: see ``fusion.core`` (Huber IRLS, random effects, leave-one-out z > 3).
* Every outlier / disagreement gets a likely cause by comparing the input's capture conditions (pose, distance,
  expression, sharpness, resolution, regional quality) with the other inputs, weighted by the measurement's registry
  sensitivity: e.g. "photo 3 disagrees on jaw width likely due to pitch 18 deg (others ~2 deg)".
"""
from __future__ import annotations

import math
import os
import re
from dataclasses import replace
from typing import Optional

import numpy as np

from ..types import MeasurementResult
from . import core

RELIABILITY_ORDER = ("unavailable", "low", "moderate", "high")
VAR_INFLATION = {"high": 1.0, "moderate": 2.0, "low": 4.0}
STATUS_RANK = {"corrected": 3, "measured": 2, "estimated": 1, "not_measurable": 0}
RHO_SYS = 0.5
SD_INFLATION = 1.2       # empirical calibration factor of multi-input fused SDs (dev mixed-quality sets, README)
RHO_FLOOR = 0.5          # share of the best input's variance treated as systematic (floor); see README calibration
TAU_T = 0.5
SIG_YAW, SIG_PITCH, SIG_ROLL, SIG_EXPR = 15.0, 10.0, 15.0, 0.25
EXPR_KEYS = ("smile", "jaw_open", "blink", "brow_up", "squint")
FRONTAL_VIEWS = ("frontal", "near_frontal")


def _get(obj, key, default=None):
    if obj is None:
        return default
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _as_result(m) -> MeasurementResult:
    if isinstance(m, MeasurementResult):
        return m
    d = dict(m)
    ci = d.get("ci95")
    return MeasurementResult(id=d["id"], name=d.get("name", d["id"]), region=d.get("region", "overall"),
                             value=d.get("value"), unit=d.get("unit", ""), sd=d.get("sd"),
                             ci95=tuple(ci) if ci else None, status=d.get("status", "not_measurable"),
                             reliability=d.get("reliability", "unavailable"), reasons=list(d.get("reasons") or []),
                             per_input=list(d.get("per_input") or []), role=d.get("role", "descriptive"),
                             manual_override=bool(d.get("manual_override", False)))


# ------------------------------------------------------------------------------------------------ input info
def _expression(face, summary) -> dict:
    bs = dict(_get(face, "blendshapes", {}) or {})
    if not bs and summary:
        bs = dict((_get(summary, "expression") or {}).get("blendshapes_top") or {})
    g = lambda *k: max([float(bs.get(x, 0.0) or 0.0) for x in k] + [0.0])
    return {"smile": g("mouthSmileLeft", "mouthSmileRight"), "jaw_open": g("jawOpen"),
            "blink": g("eyeBlinkLeft", "eyeBlinkRight"), "brow_up": g("browInnerUp", "browOuterUpLeft", "browOuterUpRight"),
            "squint": g("eyeSquintLeft", "eyeSquintRight"), "brow_down": g("browDownLeft", "browDownRight"),
            "has_blendshapes": bool(bs)}


def input_info(k: int, p: dict) -> dict:
    """Capture descriptors of one per-input record (pipeline format) used for gating, correlation and
    explanations."""
    summ = p.get("summary") or {}
    pose = p.get("pose")
    q = p.get("quality")
    kind = p.get("kind") or _get(summ, "kind") or "image"
    iid = p["input_id"]
    yaw = pitch = roll = None
    vclass = None
    dist = None
    if pose is not None:
        yaw, pitch, roll = float(_get(pose, "yaw", 0.0)), float(_get(pose, "pitch", 0.0)), float(_get(pose, "roll", 0.0))
        vclass = _get(pose, "view_class")
        dm = _get(pose, "distance_m") or {}
        dist = dm.get("est") if isinstance(dm, dict) else None
    elif _get(summ, "pose"):
        sp_ = summ["pose"]
        yaw, pitch, roll, vclass = sp_.get("yaw"), sp_.get("pitch"), sp_.get("roll"), sp_.get("view_class")
    if p.get("view_override"):
        vclass = p["view_override"].get("view_class", vclass)
        yaw = p["view_override"].get("yaw", yaw)
    metrics = _get(q, "metrics", None) or (_get(summ, "quality") or {}).get("metrics") or {}
    sharp = ((metrics.get("sharpness") or {}).get("values") or {}) if isinstance(metrics, dict) else {}
    res = ((metrics.get("resolution") or {}).get("values") or {}) if isinstance(metrics, dict) else {}
    face = p.get("face")
    iod = (face.meta.get("iod_px") if face is not None and hasattr(face, "meta") else None) or res.get("iod_px")
    rr = _get(q, "region_reliability", None) or _get(summ, "region_reliability") or {}
    exif = _get(summ, "exif") or {}
    src = _get(summ, "source_name") or os.path.basename(str(p.get("source_path") or "")) or iid
    ts = p.get("timestamp_s", _get(summ, "timestamp_s"))
    vid = p.get("video_id")
    if vid is None and kind == "video_frame" and "_f" in iid:
        vid = iid.rsplit("_f", 1)[0]
    if kind == "video_frame":
        label = f"video frame at {ts:.1f} s ({src})" if ts is not None else f"video frame {iid} ({src})"
    elif kind == "reconstruction":
        label = p.get("label") or "multi-view 3D reconstruction"
    else:
        label = f"photo {k + 1} ({src})"
    return {"input_id": iid, "index": k, "kind": kind, "label": label, "yaw": yaw, "pitch": pitch, "roll": roll,
            "view_class": vclass, "distance_m": dist, "expr": _expression(face, summ), "iod_px": iod,
            "blur_sigma": sharp.get("sigma_excess_canon_px"), "region_reliability": rr,
            "sha256": exif.get("file_sha256"), "video_id": vid, "t": ts}


def correlation_matrix(infos: list[dict], rho_sys: float = RHO_SYS, tau_t: float = TAU_T) -> np.ndarray:
    n = len(infos)
    R = np.eye(n)
    for i in range(n):
        for j in range(i + 1, n):
            a, b = infos[i], infos[j]
            if a.get("sha256") and a.get("sha256") == b.get("sha256"):
                r = 1.0
            elif "reconstruction" in (a["kind"], b["kind"]):
                r = 0.3 * rho_sys    # shares the photos' landmarks, but adds geometric constraints
            else:
                d2 = 0.0
                for key, s in (("yaw", SIG_YAW), ("pitch", SIG_PITCH), ("roll", SIG_ROLL)):
                    if a.get(key) is not None and b.get(key) is not None:
                        d2 += ((a[key] - b[key]) / s) ** 2
                de = math.sqrt(sum((a["expr"][k] - b["expr"][k]) ** 2 for k in EXPR_KEYS))
                k_pose = math.exp(-0.5 * d2)
                k_expr = math.exp(-0.5 * (de / SIG_EXPR) ** 2)
                if a.get("video_id") and a.get("video_id") == b.get("video_id") and a.get("t") is not None and b.get("t") is not None:
                    tt = math.exp(-abs(a["t"] - b["t"]) / tau_t)
                    r = k_pose * k_expr * (rho_sys + (1 - rho_sys) * tt)
                else:
                    r = k_pose * k_expr * rho_sys
            R[i, j] = R[j, i] = r
    return R


# ------------------------------------------------------------------------------------------------ explanations
_FACTORS = (
    # key, sensitivity dimension, materiality, label
    ("pitch", "pitch", 8.0, "head pitch"),
    ("yaw", "yaw", 10.0, "head turn (yaw)"),
    ("roll", "roll", 12.0, "head tilt (roll)"),
    ("distance", "perspective_distance", 0.4, "camera distance"),
    ("smile", "expression", 0.2, "smile"),
    ("jaw_open", "expression", 0.15, "open mouth"),
    ("blink", "expression", 0.35, "eyes closing"),
    ("brow_up", "expression", 0.25, "raised brows"),
    ("blur", "resolution", 1.0, "blur"),
    ("iod", "resolution", 0.5, "lower resolution"),
    ("region", "occlusion", 1.0, "regional quality (occlusion/lighting)"),
)
_LEVEL_W = {"high": 1.0, "medium": 0.7, "low": 0.4}
_REL_SCORE = {"high": 0.0, "moderate": 1.0, "low": 2.0, "unusable": 3.0}


def _factor_value(info: dict, key: str, spec: dict):
    if key in ("pitch", "yaw", "roll"):
        return info.get(key)
    if key == "distance":
        d = info.get("distance_m")
        return math.log(d) if d else None
    if key in ("smile", "jaw_open", "blink", "brow_up"):
        return info["expr"].get(key) if info["expr"].get("has_blendshapes") else None
    if key == "blur":
        return info.get("blur_sigma")
    if key == "iod":
        return math.log(info["iod_px"]) if info.get("iod_px") else None
    if key == "region":
        rr = info.get("region_reliability") or {}
        regs = spec.get("depends_on_regions") or [spec.get("region")]
        vals = [_REL_SCORE.get(_get(rr.get(r), "label"), None) for r in regs if rr.get(r)]
        vals = [v for v in vals if v is not None]
        return max(vals) if vals else None
    return None


def _fmt_factor(key: str, val, others_med) -> str:
    if key in ("pitch", "yaw", "roll"):
        return f"{key} {val:+.0f} deg (others ~{others_med:+.0f} deg)"
    if key == "distance":
        return f"camera distance {math.exp(val):.2f} m (others ~{math.exp(others_med):.2f} m): different perspective"
    if key in ("smile", "jaw_open", "blink", "brow_up"):
        name = {"smile": "smile", "jaw_open": "open mouth", "blink": "eyes partly closed", "brow_up": "raised brows"}[key]
        return f"{name} (blendshape {val:.2f} vs ~{others_med:.2f})"
    if key == "blur":
        return f"blur (excess blur {val:.1f} vs ~{others_med:.1f} canonical px)"
    if key == "iod":
        return f"lower resolution ({math.exp(val):.0f} px vs ~{math.exp(others_med):.0f} px between the eyes)"
    if key == "region":
        return "lower regional quality for this measurement (occlusion / lighting / hair) in this input"
    return key


def explain(i: int, others: list[int], infos: list[dict], spec: dict) -> tuple[str, list[dict]]:
    """Most likely capture-condition cause(s) for input i differing from the others on measurement ``spec``."""
    sens = spec.get("sensitivity") or {}
    cands = []
    for key, dim, mat, _ in _FACTORS:
        vi = _factor_value(infos[i], key, spec)
        vo = [x for x in (_factor_value(infos[j], key, spec) for j in others) if x is not None]
        if vi is None or not vo:
            continue
        med = float(np.median(vo))
        if key in ("pitch", "yaw", "roll"):
            diff = abs(abs(vi) - abs(med)) if key != "pitch" else abs(vi - med)
        elif key == "iod":
            diff = max(0.0, med - vi) / math.log(1 / 0.6) * mat if vi < med else 0.0
        elif key in ("smile", "jaw_open", "blink", "brow_up", "blur", "region"):
            diff = max(0.0, vi - med)
        else:
            diff = abs(vi - med)
        level = (sens.get(dim) or {}).get("level", "medium") if dim else "medium"
        score = diff / mat * _LEVEL_W.get(level, 0.7)
        if score >= 1.0:
            cands.append({"factor": key, "score": round(score, 2), "value": vi, "others_median": med,
                          "sensitivity": level, "text": _fmt_factor(key, vi, med)})
    cands.sort(key=lambda c: -c["score"])
    if not cands:
        return "no obvious difference in capture conditions - possibly a landmark localisation error; inspect this input", []
    return "likely due to " + " and ".join(c["text"] for c in cands[:2]), cands[:3]


# ------------------------------------------------------------------------------------------------ gating
def _tier(spec: dict, info: dict, m: MeasurementResult, method: str) -> tuple[int, str]:
    """Evidence tier (lower = better) for view complementarity, with the human-readable reason."""
    view = spec.get("view", "frontal")
    dims = spec.get("dims", "2d")
    vc = info.get("view_class")
    ay = abs(info["yaw"]) if info.get("yaw") is not None else None
    if info["kind"] == "reconstruction":
        if dims == "3d" or view == "profile":
            return (1, "multi-view 3D reconstruction")
        return (9, "3D reconstruction is only used for profile/3D measurements")
    if dims == "3d" or view == "profile":
        if ay is None:
            return (3, "view unknown")
        if ay >= 60:
            return (0, f"profile view (yaw {info['yaw']:+.0f} deg): depth seen directly")
        if ay >= 30:
            return (2, f"oblique view (yaw {info['yaw']:+.0f} deg): depth partly observed")
        return (3, f"near-frontal view (yaw {info['yaw']:+.0f} deg): depth inferred by the landmark model")
    if view == "frontal":
        if vc in FRONTAL_VIEWS and m.status in ("measured", "corrected"):
            return (0, "frontal view")
        if vc in FRONTAL_VIEWS:
            return (1, f"{vc} view, {m.status} value")
        return (2, f"{vc or 'unknown'} view (yaw {info['yaw']:+.0f} deg): only an unvalidated frontalised estimate"
                if info.get("yaw") is not None else f"{vc or 'unknown'} view")
    return (0, "any view")


def _secondary_entries(m: MeasurementResult, input_id: str) -> list:
    """The measurement module's alternative-method entries (weight 0), kept for transparency."""
    out = []
    for e in m.per_input or []:
        if (e.get("weight") or 0) > 0:
            continue
        d = dict(e)
        d["input_id"] = d.get("input_id") or input_id
        d["weight"] = 0.0
        d["excluded_reason"] = d.get("excluded_reason") or "secondary method (not used)"
        out.append(d)
    return out


_RE_POSE = re.compile(r"pose-drift uncertainty ([0-9.eE+-]+)")
_RE_SCALE = re.compile(r"absolute scale: .*\(\+/-([0-9.]+)%\)")


def systematic_sd(m: MeasurementResult, rho_sys: float = RHO_SYS) -> tuple[float, str]:
    """Systematic (non-averaging) part of one input's SD: the larger of (a) the correlated share of its variance
    under the fusion correlation model, sqrt(rho_sys) * SD, and (b) the explicit systematic terms the measurement
    module reports (empirical pose drift, absolute-scale prior) combined in quadrature."""
    if m.sd is None or not np.isfinite(m.sd):
        return 0.0, ""
    a = math.sqrt(rho_sys) * float(m.sd)
    pose = scale = 0.0
    for r in m.reasons or []:
        mm = _RE_POSE.search(r)
        if mm:
            try:
                pose = max(pose, abs(float(mm.group(1))))
            except ValueError:
                pass
        mm = _RE_SCALE.search(r)
        if mm and m.value is not None:
            scale = max(scale, abs(float(m.value)) * float(mm.group(1)) / 100.0)
    b = math.hypot(pose, scale)
    if b > a:
        return min(b, float(m.sd)), "pose-drift / scale terms reported by the measurement"
    return a, f"correlated share sqrt({rho_sys:g}) of its SD"


def _primary_method(m: MeasurementResult) -> str:
    for e in m.per_input or []:
        if (e.get("weight") or 0) > 0 and e.get("value") is not None:
            return e.get("method") or "raw2d"
    return (m.per_input[0].get("method") if m.per_input else None) or "raw2d"


def _rel_inflation(rel: str) -> float:
    return VAR_INFLATION.get(rel, 4.0)


def _better(a: str, b: str) -> str:
    return a if RELIABILITY_ORDER.index(a) >= RELIABILITY_ORDER.index(b) else b


def _downgrade(rel: str) -> str:
    i = RELIABILITY_ORDER.index(rel)
    return RELIABILITY_ORDER[max(1, i - 1)] if i > 0 else rel


# ------------------------------------------------------------------------------------------------ main
def fuse_with_report(per_input: list[dict], options: Optional[dict] = None) -> tuple[list[MeasurementResult], dict]:
    """Fuse per-input measurement lists. Returns (fused measurements, consistency report)."""
    from ..measure import get_spec
    opts = dict(options or {})
    rho_sys = float(opts.get("rho_sys", RHO_SYS))
    use_birge = bool(opts.get("birge", True))
    use_floor = bool(opts.get("systematic_floor", True))
    rho_floor = float(opts.get("rho_floor", RHO_FLOOR))
    use_jk = bool(opts.get("jackknife", True))
    sd_infl = float(opts.get("sd_inflation", SD_INFLATION))
    infos = [input_info(k, p) for k, p in enumerate(per_input)]
    by_input: list[dict] = []
    order: list[str] = []
    for p in per_input:
        d = {}
        for m in p.get("measurements") or []:
            r = _as_result(m)
            d[r.id] = r
            if r.id not in order:
                order.append(r.id)
        by_input.append(d)
    R_all = correlation_matrix(infos, rho_sys=rho_sys)
    single_input = len(per_input) == 1
    fused: list[MeasurementResult] = []
    outliers: list[dict] = []
    vary: list[dict] = []
    agree: list[str] = []
    most_inf: dict[str, str] = {}
    usage = {inf["input_id"]: {"used": 0, "excluded_view": 0, "excluded_quality": 0, "outlier": 0, "weight_sum": 0.0,
                                "most_informative_for": []} for inf in infos}
    loo_z: dict[str, list] = {inf["input_id"]: [] for inf in infos}
    for mid in order:
        try:
            spec = get_spec(mid)
        except Exception:
            spec = {"id": mid, "view": "any", "dims": "2d"}
        ms = [(k, by_input[k][mid]) for k in range(len(per_input)) if mid in by_input[k]]
        if single_input:          # nothing to fuse: keep the measurement module's result untouched
            m0 = ms[0][1]
            fused.append(m0)
            if m0.value is not None:
                usage[infos[0]["input_id"]]["used"] += 1
                usage[infos[0]["input_id"]]["weight_sum"] += 1.0
                most_inf[mid] = infos[0]["input_id"]
            else:
                usage[infos[0]["input_id"]]["excluded_quality"] += 1
            continue
        secondary = [e for k, m in ms for e in _secondary_entries(m, infos[k]["input_id"])]
        entries: dict[int, dict] = {}
        cands = []
        for k, m in ms:
            meth = _primary_method(m)
            e = {"input_id": infos[k]["input_id"], "value": m.value, "sd": m.sd, "method": meth, "weight": 0.0,
                 "excluded_reason": None, "status": m.status, "reliability": m.reliability,
                 "view_class": infos[k].get("view_class"), "yaw": infos[k].get("yaw"), "z": None}
            entries[k] = e
            if m.status == "not_measurable" or m.value is None or not np.isfinite(m.value):
                e["excluded_reason"] = "not measurable in this input: " + ("; ".join(m.reasons[:2]) or "no value")
                usage[infos[k]["input_id"]]["excluded_quality"] += 1
                continue
            if m.reliability == "unavailable":
                e["excluded_reason"] = "reliability unavailable in this input"
                usage[infos[k]["input_id"]]["excluded_quality"] += 1
                continue
            cands.append(k)
        # ---- view complementarity
        if cands:
            tiers = {k: _tier(spec, infos[k], by_input[k][mid], entries[k]["method"]) for k in cands}
            best = min(t for t, _ in tiers.values())
            kept = []
            for k in cands:
                t, why = tiers[k]
                if t > best:
                    better = next(w for kk, (tt, w) in tiers.items() if tt == best)
                    entries[k]["excluded_reason"] = (f"view complementarity: {why}; better evidence available "
                                                     f"({better})")
                    usage[infos[k]["input_id"]]["excluded_view"] += 1
                else:
                    kept.append(k)
            cands = kept
        base = ms[0][1]
        if not cands:
            reasons = ["not measurable in any input"]
            for k, e in entries.items():
                if e["excluded_reason"]:
                    reasons.append(f"{infos[k]['label']}: {e['excluded_reason']}")
            fused.append(MeasurementResult(id=mid, name=base.name, region=base.region, value=None, unit=base.unit,
                                           sd=None, ci95=None, status="not_measurable", reliability="unavailable",
                                           reasons=reasons[:6], per_input=[entries[k] for k in sorted(entries)] + secondary,
                                           role=base.role))
            continue
        if len(cands) == 1:
            k = cands[0]
            m = by_input[k][mid]
            entries[k]["weight"] = 1.0
            usage[infos[k]["input_id"]]["used"] += 1
            usage[infos[k]["input_id"]]["weight_sum"] += 1.0
            most_inf[mid] = infos[k]["input_id"]
            reasons = list(m.reasons)
            if len(ms) > 1:
                reasons = [f"from {infos[k]['label']} only (other inputs excluded: see per_input)"] + reasons
            fused.append(replace(m, reasons=reasons, per_input=[entries[kk] for kk in sorted(entries)] + secondary))
            continue
        # ---- numerical fusion
        x = np.array([by_input[k][mid].value for k in cands], float)
        sds = [by_input[k][mid].sd for k in cands]
        finite = [s for s in sds if s is not None and np.isfinite(s) and s > 0]
        fallback = (2.0 * max(finite)) if finite else None
        v, v_rep = [], []
        notes = []
        for k, s in zip(cands, sds):
            if s is None or not np.isfinite(s) or s <= 0:
                s = fallback if fallback else max(0.1 * abs(by_input[k][mid].value), 1e-6)
                notes.append(f"{infos[k]['label']}: no uncertainty reported, conservative SD {s:.3g} assumed")
            v.append(s ** 2 * _rel_inflation(by_input[k][mid].reliability))   # weighting
            v_rep.append(s ** 2)                                                # reported uncertainty
        v = np.array(v)
        v_rep = np.array(v_rep)
        rho = R_all[np.ix_(cands, cands)]
        res = core.fuse_with_outliers(x, v, rho, v_report=v_rep, birge=use_birge, jackknife=use_jk)
        z = res["z_loo"]
        unit = base.unit
        for j, k in enumerate(cands):
            entries[k]["z"] = float(z[j])
            loo_z[infos[k]["input_id"]].append(float(z[j]))
            entries[k]["weight"] = float(res["weights_all"][j])
        reasons = []
        out_txt = []
        for j in res["outliers"]:
            k = cands[j]
            others = [cands[q] for q in range(len(cands)) if res["keep"][q]]
            mu_o = float(np.average(x[res["keep"]], weights=1.0 / v[res["keep"]]))   # consensus of the kept inputs
            why, causes = explain(k, others, infos, spec)
            txt = (f"{infos[k]['label']} disagrees on {base.name.split(' (')[0].lower()} ({x[j]:.3g} vs ~{mu_o:.3g} "
                   f"{unit} from the other inputs, z = {z[j]:+.1f}); {why}")
            entries[k]["excluded_reason"] = "outlier: " + txt
            usage[infos[k]["input_id"]]["outlier"] += 1
            outliers.append({"measurement_id": mid, "input_id": infos[k]["input_id"], "value": float(x[j]),
                             "consensus": mu_o, "z": float(z[j]), "explanation": txt, "causes": causes,
                             "action": "excluded"})
            out_txt.append(txt)
        kept = [cands[j] for j in range(len(cands)) if res["keep"][j]]
        for k in kept:
            usage[infos[k]["input_id"]]["used"] += 1
            usage[infos[k]["input_id"]]["weight_sum"] += entries[k]["weight"]
        if len(kept) == 2 and abs(z[[j for j in range(len(cands)) if res["keep"][j]][0]]) > core.OUTLIER_Z:
            a, b = kept
            why_a, ca = explain(a, [b], infos, spec)
            why_b, cb = explain(b, [a], infos, spec)
            sa = sum(c["score"] for c in ca)
            sb = sum(c["score"] for c in cb)
            k_sus, why = (a, why_a) if sa >= sb else (b, why_b)
            txt = (f"the two inputs disagree on {base.name.split(' (')[0].lower()} beyond their uncertainty; "
                   f"{infos[k_sus]['label']} is the more likely cause: {why}. Interval widened (random effects)")
            outliers.append({"measurement_id": mid, "input_id": infos[k_sus]["input_id"], "value": float(by_input[k_sus][mid].value),
                             "consensus": None, "z": float(entries[k_sus]["z"] or 0.0), "explanation": txt,
                             "causes": ca if k_sus == a else cb, "action": "flagged"})
            out_txt.append(txt)
        mu, sd = res["mu"], res["sd"]
        p_q = core.q_test_p(res["Q"], res["df"])
        heterogeneous = res["I2"] > 0.5 and p_q is not None and p_q < 0.05
        reasons.append(f"fused from {len(kept)} inputs (effective n = {res['n_eff']:.1f} after correlation; "
                       + ", ".join(f"{infos[k]['input_id']} {entries[k]['weight']:.2f}" for k in kept) + ")")
        if heterogeneous:
            reasons.append(f"inputs vary more than their stated uncertainty (I2 = {100 * res['I2']:.0f} %); "
                           f"interval widened by the between-input spread")
        reasons += out_txt + notes
        kbest = max(kept, key=lambda k: entries[k]["weight"])
        most_inf[mid] = infos[kbest]["input_id"]
        if res.get("birge2", 1.0) > 1.0 and res["var_birge"] >= res["var_re"] and res["var_birge"] > 0:
            reasons.append(f"interval widened by the Birge ratio ({math.sqrt(res['birge2']):.2f}): inputs disagree "
                           "beyond their stated SDs")
        if res.get("jackknife_floor"):
            reasons.append("interval widened to the leave-one-input-out (jackknife) spread of the fused value")
        sys_floor, sys_note = systematic_sd(by_input[kbest][mid], rho_floor)
        if sd_infl != 1.0 and res["n_eff"] > 1.05:     # only when distinct evidence was combined
            sd = sd * sd_infl
            reasons.append(f"SD x{sd_infl:g}: empirical calibration of fused intervals (development mixed-quality "
                           "photo sets, fusion/README.md)")
        if use_floor and sys_floor > sd:
            reasons.append(f"SD floored at the systematic uncertainty of the best input ({sys_floor:.3g} {unit}; "
                           f"{sys_note}): systematic errors do not average out across photos taken the same way")
            sd = sys_floor
        reasons += [f"[{infos[kbest]['input_id']}] {r}" for r in by_input[kbest][mid].reasons[:3]]
        status = max((by_input[k][mid].status for k in kept), key=lambda s: STATUS_RANK.get(s, 0))
        rel = "unavailable"
        for k in kept:
            rel = _better(rel, by_input[k][mid].reliability)
        if heterogeneous:
            rel = _downgrade(rel)
        lo, hi = mu - 1.96 * sd, mu + 1.96 * sd
        if spec.get("compute") in ("procrustes_asymmetry", "shape_distance_from_reference"):
            lo = max(lo, 0.0)       # non-negative quantities (same rule as measure.compute)
        fused.append(MeasurementResult(id=mid, name=base.name, region=base.region, value=float(mu), unit=unit, sd=float(sd),
                                       ci95=(float(lo), float(hi)), status=status, reliability=rel,
                                       reasons=list(dict.fromkeys(reasons)),
                                       per_input=[entries[k] for k in sorted(entries)] + secondary, role=base.role))
        spread = float(np.std(x[res["keep"]], ddof=1)) if len(kept) >= 2 else 0.0
        if heterogeneous or res["outliers"]:
            likely = [o["explanation"] for o in outliers if o["measurement_id"] == mid]
            if not likely and len(kept) >= 2:
                k_far = max(kept, key=lambda k: abs(entries[k]["z"] or 0.0))
                likely = [f"{infos[k_far]['label']} deviates most ({x[cands.index(k_far)]:.3g} {unit}); "
                          + explain(k_far, [k for k in kept if k != k_far], infos, spec)[0]]
            vary.append({"id": mid, "name": base.name, "n_inputs": len(cands), "n_used": len(kept),
                         "spread_sd": spread, "expected_sd": float(np.sqrt(np.mean(v_rep[res["keep"]]))),
                         "I2": res["I2"], "Q_p": p_q, "likely_reasons": likely})
        else:
            agree.append(mid)
    for mid, iid in most_inf.items():
        usage[iid]["most_informative_for"].append(mid)
    report = consistency_report(infos, usage, agree, vary, outliers, most_inf, loo_z, R_all, rho_sys)
    return fused, report


def identity_consistency(infos: list[dict], loo_z: dict) -> dict:
    """Shape-consistency check (NOT face recognition): an input whose measurements disagree with the others across
    many measurements at once (RMS leave-one-out z) may show a different person or a very different capture."""
    out = []
    for inf in infos:
        zs = np.array([z for z in loo_z.get(inf["input_id"], []) if z is not None and np.isfinite(z)])
        if len(zs) < 8:
            continue
        rms = float(np.sqrt(np.mean(zs ** 2)))
        frac = float(np.mean(np.abs(zs) > 2.0))
        flag = rms > 2.5 and frac > 0.3
        out.append({"input_id": inf["input_id"], "label": inf["label"], "rms_z": rms, "frac_abs_z_gt2": frac,
                    "n_measurements": int(len(zs)), "flag": flag})
    flagged = [o for o in out if o["flag"]]
    return {"method": "RMS of leave-one-out z-scores over all fused measurements (shape consistency; not face "
                      "recognition; thresholds rms_z > 2.5 and > 30 % of |z| > 2 are uncalibrated heuristics)",
            "per_input": out,
            "warnings": [f"{o['label']} is inconsistent with the other inputs on {100 * o['frac_abs_z_gt2']:.0f} % of "
                         f"measurements (RMS z {o['rms_z']:.1f}): check that it shows the same person, a neutral "
                         f"expression and a comparable pose" for o in flagged]}


def consistency_report(infos, usage, agree, vary, outliers, most_inf, loo_z, R_all, rho_sys) -> dict:
    per = []
    for inf in infos:
        u = usage[inf["input_id"]]
        per.append({"input_id": inf["input_id"], "label": inf["label"], "kind": inf["kind"],
                    "view_class": inf.get("view_class"), "yaw": inf.get("yaw"), "pitch": inf.get("pitch"),
                    "n_used": u["used"], "n_excluded_view": u["excluded_view"],
                    "n_excluded_quality": u["excluded_quality"], "n_outlier": u["outlier"],
                    "mean_weight_when_used": (u["weight_sum"] / u["used"]) if u["used"] else 0.0,
                    "most_informative_for": u["most_informative_for"],
                    "n_most_informative": len(u["most_informative_for"])})
    n_multi = len(agree) + len(vary)
    summary = []
    if n_multi:
        summary.append(f"{len(agree)} of {n_multi} measurements available from several inputs agree within their "
                       f"uncertainty; {len(vary)} vary.")
    for o in outliers[:8]:
        summary.append(o["explanation"])
    if per:
        top = max(per, key=lambda p: p["n_most_informative"])
        if top["n_most_informative"]:
            summary.append(f"{top['label']} is the most informative input for {top['n_most_informative']} measurements.")
    idc = identity_consistency(infos, loo_z)
    summary += idc["warnings"]
    return {"method": "measurement-level fusion: per-input analysis first; view-gated, reliability-weighted, "
                      "correlation-aware robust inverse-variance weighting (fusion.core)",
            "n_inputs": len(infos), "inputs": per, "agree": agree, "vary": vary, "outliers": outliers,
            "most_informative": most_inf, "identity_check": idc,
            "correlation_model": {"rho_sys": rho_sys, "tau_t_s": TAU_T, "sigma_yaw_deg": SIG_YAW,
                                  "sigma_pitch_deg": SIG_PITCH, "sigma_roll_deg": SIG_ROLL,
                                  "sigma_expression": SIG_EXPR, "matrix": np.round(R_all, 3).tolist(),
                                  "input_ids": [i["input_id"] for i in infos]},
            "summary": summary,
            "note": "Overall ratings are never averaged across inputs: the assessment runs once on these fused "
                    "measurements."}
