"""Personalised retake / capture guidance (Guidance & Recommendation Engine team).

Pipeline contract (engine/aesthetica/pipeline.py):  ``generate(inputs_json, measurements, assessment) -> list[dict]``.

How items are ranked (expected value for reducing the analysis' dominant uncertainty)
-------------------------------------------------------------------------------------
For every input, every detected photographic factor k (head yaw, camera distance, lighting, glasses, ...) is
turned into a *benefit* per measurement m: how much of m's information would be recovered if k were fixed, on a
0..1 "information loss" scale where 1 = the measurement is lost (not measurable) and a drift equal to one
between-face SD also counts as 1 (capped):

* pose / distance: |drift_m(x)| / SD_between,m from the anatomy team's empirical sensitivity curves (harness DEV
  renders), averaged over the factor's own uncertainty (pose SD, distance log-SD), minus the same quantity at the
  target (yaw = pitch = roll = 0, distance 1.5 m);
* other quality issues: the quality team's per-region penalty of that issue x the measurement's registry
  sensitivity level for the issue's dimension (high 1, medium 0.6, low 0.2);
* a measurement that is ``not_measurable`` because of factor k (parsed from its reasons) gets benefit 1.

EV_k = P(issue real) x usage(input) x sum_m role_weight_m x benefit_m,k. P0 blockers (no face, unreadable, face
below the hard size limit, ambiguous subject) always come first; everything else is ordered by EV_k, ties by the
photography spec's priority class (ROBUSTNESS_SPEC_DRAFT part e.2). Engine limitations (e.g. no hairline model)
are never attributed to the photo.

Quantities are stated only when the data support them: pose amounts when |angle| >= 2 SD and SD <= 4 deg (pitch adds a
3 deg reference uncertainty, spec c.2), distances only when the 95 % interval is narrow (EXIF focal length present),
amounts rounded to 5 deg / 10 cm steps (spec e.1 rule 4); otherwise direction only.
"""
from __future__ import annotations

import importlib
import math
from dataclasses import dataclass, field
from typing import Optional

from ._common import (DETECTION_P, ENGINE_LIMIT_PATTERNS, FACTORS, LEVEL_W, ROLE_W, SEVERITY_RANK, as_dict,
                      factor_for_issue, finite, fmt_m, get, issues_of, metric, region_penalties, round_to, uniq)
from ._data import interp, measurement_specs, sensitivity_table

PITCH_REF_SD = 3.0          # deg, spec c.2: pitch relative to the natural head position is uncertain by 3-4 deg
YAW_OK, PITCH_OK, ROLL_OK = 3.0, 3.0, 5.0     # spec Part a I05/I06/I07 'pass' limits (TBC)
DIST_WARN, DIST_RETAKE, DIST_TARGET = 1.2, 0.7, 1.5   # spec I01 / f.2 (TBC)
IPD_HARD, IPD_MIN, IPD_PREF = 53.0, 90.0, 180.0       # spec I17 (model limit / ISO / preferred)
COVERAGE_WEIGHT = 0.5      # a measurement that becomes measurable at all [heuristic]: missing values are reported as
                           # 'not measurable' (transparent), biased values are shown -> bias reduction weighted 2:1
OBLIQUE_MIN = 25.0          # |yaw| above which an input is treated as an intended oblique/profile view
VIEW_TARGETS = {"three_quarter": (45.0, 5.0), "profile": (90.0, 5.0)}   # spec f.1 acceptance windows (40-50, 85-95)


def _phi(z: float) -> float:
    return 0.5 * (1.0 + math.erf(z / math.sqrt(2.0)))


@dataclass
class Finding:
    factor: str
    input_id: Optional[str]
    issue_ids: list = field(default_factory=list)
    p_real: float = 1.0
    detection: str = "measured"
    severity: int = 2
    data: dict = field(default_factory=dict)
    blocking: bool = False          # P0 for this input
    informational: bool = False     # no action requested


# ------------------------------------------------------------------------------------------------ helpers
def _fusion_available() -> bool:
    try:
        mod = importlib.import_module("aesthetica.fusion")
        return callable(getattr(mod, "fuse", None))
    except Exception:  # noqa: BLE001
        return False


def _pose(inp: dict) -> Optional[dict]:
    p = inp.get("pose")
    if not p:
        return None
    sd = list(p.get("sd") or [2.0, 2.0, 1.0]) + [2.0, 2.0, 1.0]
    yaw = finite(p.get("view_yaw")) if finite(p.get("view_yaw")) is not None else finite(p.get("yaw"))
    # [heuristic] the reported yaw SD under-covers at large yaw (engine README: |yaw| 25-45 deg MAE 3.7, bias -2.9;
    # audit v1: 26/35 quantified statements within 2 SD) -> add 10% of |yaw| in quadrature
    sd[0] = math.hypot(finite(sd[0]) or 2.0, 0.1 * abs(yaw or 0.0))
    pitch = finite(p.get("view_pitch")) if finite(p.get("view_pitch")) is not None else finite(p.get("pitch"))
    return {"yaw": yaw or 0.0, "pitch": pitch or 0.0, "roll": finite(p.get("roll")) or 0.0,
            "head_yaw": finite(p.get("yaw")) or 0.0, "head_pitch": finite(p.get("pitch")) or 0.0,
            "sd_yaw": finite(sd[0]) or 2.0, "sd_pitch": finite(sd[1]) or 2.0, "sd_roll": finite(sd[2]) or 1.0,
            "view_class": p.get("view_class")}


def _distance(inp: dict) -> Optional[dict]:
    cam = inp.get("camera") or {}
    d = cam.get("distance_m") or {}
    est = finite(d.get("est"))
    lo, hi = finite(d.get("lo")), finite(d.get("hi"))
    if (not est or est <= 0) and lo and hi and lo > 0:
        est = math.sqrt(lo * hi)      # geometry reports no number without EXIF: bounds only (never shown as a number)
    if not est or est <= 0:
        return None
    lsd = finite(d.get("log_sd"))
    if lsd is None and lo and hi and lo > 0:
        lsd = (math.log(hi) - math.log(lo)) / (2 * 1.96)
    lsd = lsd if lsd is not None else 0.5
    ps = cam.get("perspective_strength") or {}
    return {"est": est, "lo": lo or est * math.exp(-1.96 * lsd), "hi": hi or est * math.exp(1.96 * lsd),
            "log_sd": lsd, "method": d.get("method") or "", "f35": finite(cam.get("f35")),
            "f35_source": cam.get("f35_source"), "f_px": finite(cam.get("f_px")),
            "nose_pct": finite(ps.get("nose_magnification_pct")), "nose_lo": finite(ps.get("nose_magnification_lo")),
            "nose_hi": finite(ps.get("nose_magnification_hi"))}


def _p_below(dist: dict, x: float) -> float:
    return _phi((math.log(x) - math.log(dist["est"])) / max(dist["log_sd"], 1e-3))


def _ipd(inp: dict) -> Optional[float]:
    v = finite(metric(inp, "resolution", "iod_px"))
    if v:
        return v
    oc = finite(get(inp, "detection", "iod_px"))
    return oc * 0.72 if oc else None     # outer-canthal -> interpupillary (~63/88 on the canonical face)


def _lr_words(inp: dict) -> str:
    """Caveat for left/right statements when the image might be a mirrored selfie (spec I29)."""
    ex = inp.get("exif") or {}
    lens = str(ex.get("lens_model") or "").lower()
    if "front" in lens or not ex.get("focal_35mm"):
        return " (If your camera app mirrors selfies, swap left and right.)"
    return ""


def _human_region(r: str) -> str:
    return {"hairline_band": "hairline", "temple_r": "right temple", "temple_l": "left temple", "brow_r": "right brow",
            "brow_l": "left brow", "eye_r": "right eye", "eye_l": "left eye", "cheek_r": "right cheek",
            "cheek_l": "left cheek", "jaw_zone": "jaw", "jawline_band": "jawline", "face_oval": "face outline",
            "under_eye_r": "under the right eye", "under_eye_l": "under the left eye", "upper_lip": "upper lip"
            }.get(r, r.replace("_", " "))


# ------------------------------------------------------------------------------------------------ findings
def extract_findings(inp: dict, all_inputs: list[dict]) -> list[Finding]:
    """Turn one input's measured properties and quality issues into factor findings."""
    iid = inp.get("input_id")
    out: list[Finding] = []
    if inp.get("error"):
        return [Finding("unreadable", iid, blocking=True, severity=4,
                        data={"message": get(inp, "error", "message") or str(inp.get("error"))})]
    if not inp.get("face_detected"):
        return [Finding("no_face", iid, blocking=True, severity=4, data={"reasons": inp.get("reasons") or []})]
    issues = issues_of(inp)
    by_factor: dict[str, list[dict]] = {}
    for i in issues:
        f = factor_for_issue(i.get("id", ""), i.get("type", ""))
        if f:
            by_factor.setdefault(f, []).append(i)

    def best(f):
        lst = by_factor.get(f, [])
        if not lst:
            return None
        return max(lst, key=lambda i: (SEVERITY_RANK.get(i.get("severity"), 0), DETECTION_P.get(i.get("detection"), 0.5)))

    def add(f, lst=None, **kw):
        lst = lst if lst is not None else by_factor.get(f, [])
        det = max((DETECTION_P.get(i.get("detection"), 0.5) for i in lst), default=1.0)
        sev = max((SEVERITY_RANK.get(i.get("severity"), 0) for i in lst), default=2)
        name = next((k for k, v in DETECTION_P.items() if v == det), "measured")
        fd = Finding(f, iid, issue_ids=[i.get("id") for i in lst], p_real=kw.pop("p_real", det), detection=name,
                     severity=sev, **kw)
        out.append(fd)
        return fd

    # ---- subject / framing
    n_faces = int(inp.get("n_faces") or 1)
    others = get(inp, "detection", "other_faces") or []
    rel = max([finite(o.get("relative_area")) or 0.0 for o in others] or [0.0])
    if n_faces > 1 and rel >= 0.25:
        add("multiple_faces", by_factor.get("multiple_faces", []), blocking=rel >= 0.70,
            data={"n_faces": n_faces, "relative_area": rel})
    ipd = _ipd(inp)
    res_issue = best("resolution")
    if ipd is not None and (ipd < IPD_MIN or res_issue is not None):
        add("resolution", blocking=ipd < IPD_HARD, data={"ipd_px": ipd, "issue": res_issue})
    if best("blur") is not None:
        b = best("blur")
        ev = b.get("evidence") or {}
        add("blur", blocking=b.get("severity") == "critical",
            data={"motion": "motion" in (b.get("id") or ""), "excess": finite(ev.get("excess")),
                  "direction_deg": finite(metric(inp, "sharpness", "motion_direction_deg"))})
    # ---- camera geometry
    pose = _pose(inp)
    dist = _distance(inp)
    ex = inp.get("exif") or {}
    if dist is not None:
        p_warn = _p_below(dist, DIST_WARN)
        cp = get(inp, "camera", "distance_m", "class_probabilities")
        if not finite(get(inp, "camera", "distance_m", "est")) and isinstance(cp, dict) and cp:
            # geometry withholds the number without EXIF and reports class probabilities: use its own statement
            p_warn = float(sum(v for k, v in cp.items() if not str(k).startswith("far")))
        if p_warn >= 0.5 or by_factor.get("distance"):
            lens_kind = None
            f35_exif = finite(ex.get("focal_35mm"))
            lm = str(ex.get("lens_model") or "").lower()
            if f35_exif and f35_exif <= 16:
                lens_kind = "ultra-wide"
            elif "front" in lm:
                lens_kind = "front"
            elif f35_exif and f35_exif <= 30:
                lens_kind = "wide"
            cav = ("Iris-based distances may read up to ~12% short until the photographic iris scale is validated "
                   "(engine README 'Iris scale discrepancy'; review_wave1 F-09)." if "iris" in dist["method"] else None)
            p_d = max(p_warn, 0.5) if dist.get("f35_source") == "exif" else min(max(p_warn, 0.5), 0.7)
            add("distance", by_factor.get("distance", []), p_real=p_d,
                data={**dist, "p_warn": p_warn, "p_retake": _p_below(dist, DIST_RETAKE),
                      "lens_kind": lens_kind, "f35_exif": f35_exif, "ipd_px": ipd, "caveat": cav})
        if dist.get("f35_source") == "prior" and not finite(ex.get("focal_35mm")):
            add("intrinsics", [], p_real=1.0, data={"log_sd": dist["log_sd"], "f35_interval": get(inp, "camera", "f35_interval95")})
    if dist is not None and dist.get("f35_source") == "exif" and dist.get("f_px") and inp.get("bbox") and inp.get("width"):
        x0, y0, x1, y1 = inp["bbox"]
        cx, cy = (x0 + x1) / 2 - inp["width"] / 2, (y0 + y1) / 2 - inp["height"] / 2
        beta = math.degrees(math.atan(math.hypot(cx, cy) / dist["f_px"]))
        if beta > 10.0:
            edge = ("left" if cx < 0 else "right") if abs(cx) >= abs(cy) else ("top" if cy < 0 else "bottom")
            add("off_centre", [], data={"beta_deg": beta, "stretch_pct": 100 * (1 / math.cos(math.radians(beta)) - 1),
                                        "edge": edge})
    if pose is not None:
        ay = abs(pose["yaw"])
        frontal_elsewhere = any(abs(_pose(o)["yaw"]) <= 10 for o in all_inputs
                                if o is not inp and o.get("face_detected") and _pose(o))
        if ay > OBLIQUE_MIN and frontal_elsewhere:
            target = "profile" if ay > 67.5 else "three_quarter"
            tgt, tol = VIEW_TARGETS[target]
            if abs(ay - tgt) > tol:
                add("yaw", by_factor.get("yaw", []), p_real=_phi((abs(ay - tgt) - tol) / pose["sd_yaw"]),
                    data={**pose, "mode": "view", "target_view": target, "target_yaw": tgt, "tol": tol})
        elif ay > YAW_OK:
            p = _phi((ay - YAW_OK) / max(pose["sd_yaw"], 0.5))
            if p >= 0.7:
                add("yaw", by_factor.get("yaw", []), p_real=p, data={**pose, "mode": "frontal"})
        sd_pt = math.hypot(pose["sd_pitch"], PITCH_REF_SD)
        ap = abs(pose["pitch"])
        if ap >= 5.0:
            p = _phi((ap - PITCH_OK) / sd_pt)
            if p >= 0.7:
                add("pitch", by_factor.get("pitch", []), p_real=p, data={**pose, "sd_total": sd_pt})
        if abs(pose["roll"]) > ROLL_OK:
            add("roll", by_factor.get("roll", []), data=dict(pose))
    # ---- expression, occlusion, light, integrity: one finding per factor from the issues
    for f in ("smile", "open_mouth", "eyes_closed", "squint", "brow", "gaze", "asymmetric_expression", "lips",
              "glasses", "object", "facial_hair", "ears", "backlit", "exposure", "light_harsh", "light_overhead",
              "light_below", "light_under_eye", "specular", "colour_cast", "colour_processing", "compression",
              "noise", "filter", "edited", "resolution_texture", "hair", "cropped"):
        lst = by_factor.get(f)
        if not lst:
            continue
        lst = [i for i in lst if i.get("severity") != "info" or f in ("facial_hair",)]
        if f == "cropped":
            # a tight crop that only loses part of the neck/ears is reported but rarely matters
            lst = [i for i in lst if SEVERITY_RANK.get(i.get("severity"), 0) >= 1]
        if not lst:
            continue
        data = {"issues": lst}
        if f == "light_harsh":
            data["lighting"] = get(inp, "quality", "metrics", "lighting", "values") or {}
        if f in ("exposure", "backlit"):
            data["exposure"] = get(inp, "quality", "metrics", "exposure", "values") or {}
        if f == "smile":
            data["scores"] = get(inp, "quality", "metrics", "expression", "values", "scores") or {}
        add(f, lst, data=data, informational=(f in ("facial_hair", "ears")))
    return out


# ------------------------------------------------------------------------------------------------ benefits
def _curve_loss(curve, x, sd, between):
    """E|drift(x')|/SD_between over x' ~ N(x, sd), capped at 1."""
    if not curve or not between:
        return None
    zs = (-2.0, -1.0, 0.0, 1.0, 2.0)
    ws = (0.054, 0.244, 0.403, 0.244, 0.054)
    tot = sum(w * min(1.0, abs(interp(curve, x + z * sd) or 0.0) / between) for z, w in zip(zs, ws))
    return tot / sum(ws)


def _dist_loss(curve, dist, between):
    if not curve or not between:
        return None
    zs = (-1.5, -0.75, 0.0, 0.75, 1.5)
    ws = (0.13, 0.23, 0.28, 0.23, 0.13)
    tot = 0.0
    for z, w in zip(zs, ws):
        d = dist["est"] * math.exp(z * dist["log_sd"])
        tot += w * min(1.0, abs(interp(curve, d) or 0.0) / between)
    return tot / sum(ws)


def _blocked_by(m: dict, inp: dict, spec: Optional[dict] = None) -> list[str]:
    """Factors that made measurement m not measurable (parsed from its reasons); [] for engine limitations.
    A profile-view measurement in a non-profile photo is attributed to the missing view, whatever else is wrong."""
    rs = [str(r) for r in (m.get("reasons") or [])]
    if any(p in r for r in rs for p in ENGINE_LIMIT_PATTERNS):
        return []
    pose = _pose(inp) or {"yaw": 0.0, "pitch": 0.0}
    if spec and spec.get("view") == "profile" and abs(pose["yaw"]) < 60:
        return ["view_profile"]
    out = []
    for r in rs:
        if r.startswith("expression invalidates") or r.startswith("expression degrades"):
            bs = r.split(":", 1)[1].split("=")[0].strip()
            out.append("smile" if "Smile" in bs else "open_mouth" if "jaw" in bs.lower() or "mouth" in bs.lower()
                       else "eyes_closed" if "Blink" in bs else "squint" if "Squint" in bs
                       else "brow" if "brow" in bs.lower() else "asymmetric_expression")
        elif r.startswith("requires mouthSmile"):
            out.append("smile_photo")
        elif r.startswith("region '") and "unusable" in r:
            region = r.split("'")[1]
            hits = [m_.group(1) for m_ in __import__("re").finditer(
                r"([A-Za-z_]+\.[A-Za-z0-9_.]+) \((?:measured|reliable_detection|suspected), -", r)]
            fs = uniq(factor_for_issue(h) for h in hits)
            if region == "profile" or "view_profile" in fs:
                out.append("view_profile")
            else:
                out.extend(fs[:1] or [])
        elif r.startswith("quality issue "):
            iid = r.split()[2]
            f = factor_for_issue(iid)
            if f:
                out.append(f)
        elif "pose outside raw limits" in r or "unsuitable for a frontal measurement" in r:
            out.append("yaw" if abs(pose["yaw"]) / 10 >= abs(pose["pitch"]) / 8 else "pitch")
        elif r.startswith("resolution too low"):
            out.append("resolution")
        elif r.startswith("required landmark") and "not visible" in r:
            out.append("yaw" if abs(pose["yaw"]) > 10 else "object")
        elif "no face landmarks" in r:
            out.append("no_face")
    return uniq(out)


def benefits(finding: Finding, inp: dict, measurements: list[dict], ctx: dict) -> dict:
    """{measurement_id: benefit 0..1} for fixing this finding."""
    specs, sens = ctx["specs"], ctx["sens"]
    pen = ctx["penalties"].get(inp.get("input_id"), {})
    f = finding.factor
    dim = FACTORS.get(f, (None, None, None))[1]
    out = {}
    used_here = ctx["used_by"]
    for m in measurements:
        mid = m.get("id")
        spec = specs.get(mid, {})
        if not spec:
            continue
        # does this measurement come from this input? (fused lists: any per_input entry with weight > 0)
        srcs = used_here.get(mid)
        if (srcs is not None and inp.get("input_id") not in srcs and m.get("status") != "not_measurable"
                and finding.data.get("mode") != "view"):
            continue
        if m.get("status") == "not_measurable":
            if f in _blocked_by(m, inp, spec):
                out[mid] = COVERAGE_WEIGHT
            continue
        s = sens.get(mid, {})
        between = s.get("between_sd") or spec.get("between_sd")
        b = None
        if f in ("yaw", "pitch", "roll") and finding.data.get("mode", "frontal") != "view":
            x = finding.data.get(f, 0.0)
            sd = finding.data.get("sd_" + f, 2.0)
            cur = _curve_loss(s.get(f), x, sd, between)
            if cur is not None:
                b = max(0.0, cur)          # target 0 deg -> zero drift by construction of the curves
        elif f == "distance":
            cur = _dist_loss(s.get("distance"), finding.data, between)
            if cur is not None:
                tgt = min(1.0, abs(interp(s.get("distance"), DIST_TARGET) or 0.0) / between) if between else 0.0
                b = max(0.0, cur - tgt)
        if b is None and f == "yaw" and finding.data.get("mode") == "view":
            # [heuristic] an oblique/profile view off its target window: profile measurements (profile target) or
            # contour measurements (three-quarter target) lose value in proportion to the miss beyond tolerance
            miss = min(1.0, max(0.0, abs(abs(finding.data["yaw"]) - finding.data["target_yaw"]) - finding.data["tol"]) / 10.0)
            if finding.data["target_view"] == "profile":
                b = COVERAGE_WEIGHT * miss if spec.get("view") == "profile" else 0.0
            else:
                b = 0.25 * miss if "contour" in spec.get("tags", []) else 0.0
        if b is None and f == "intrinsics":
            # heuristic: a known focal length narrows the distance estimate (log-SD ~0.5 -> ~0.1), which matters for
            # perspective-sensitive measurements (corrections / honest intervals); not an empirical number
            lvl = (spec.get("levels") or {}).get("perspective_distance", "low")
            b = {"high": 0.1, "medium": 0.05}.get(lvl, 0.0)
        if b is None:
            # generic: quality team's region penalty x registry sensitivity level for the issue's dimension
            p = 0.0
            regions = spec.get("depends_on_regions") or [spec.get("region")]
            for iid in finding.issue_ids:
                pr = pen.get(iid, {})
                p = max([p] + [pr.get(r, 0.0) for r in regions])
            if p == 0.0 and finding.issue_ids and not pen:
                # no penalties available (older quality output): severity-based default on affected regions
                for i in finding.data.get("issues", []) or []:
                    if set(i.get("affected_regions") or []) & set(regions):
                        p = max(p, 0.1 * SEVERITY_RANK.get(i.get("severity"), 1))
            lvl = (spec.get("levels") or {}).get(dim, "medium") if dim else "medium"
            b = p * LEVEL_W.get(lvl, 0.6)
        if b and b > 0.005:
            out[mid] = round(float(b), 4)
    return out


def value(finding: Finding, ben: dict, ctx: dict, usage: float) -> float:
    w = sum(ROLE_W.get(ctx["specs"].get(mid, {}).get("role", "descriptive"), 0.8) * b for mid, b in ben.items())
    return float(finding.p_real * usage * w)
