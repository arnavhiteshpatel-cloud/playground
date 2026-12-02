"""Registry-driven measurement computation with uncertainty propagation and validity gating.

Public entry points (docs/ARCHITECTURE.md section 8):

* ``compute_from_landmarks(measure_id, landmarks, frame="frontal"|"image")`` - formula only.
* ``compute_all(img, face, pose, normalized, quality_report)`` -> list[MeasurementResult].

Design rules
------------
* Missing / unsuitable inputs give ``status="not_measurable"`` with explicit reasons - values are never imputed.
* Frame choice per measurement: validated frontalised landmarks (``status=corrected``) if available; raw image
  landmarks (2D roll-aligned, ``status=measured``) when the view satisfies the measurement's raw-pose limits;
  unvalidated frontalisation only as an explicitly labelled fallback (``status=estimated``, reliability low).
  Absolute (mm) values use an iris-diameter scale prior unless metric normalisation is available -> ``estimated``.
  Profile/3D quantities from single photos use MediaPipe's inferred depth -> ``estimated``, reliability <= low.
* Uncertainty: the measurement is evaluated on every landmark sample (TTA / Monte Carlo); sd = sample SD,
  combined in quadrature with documented systematic terms (iris scale prior; empirical raw pose drift).
* Reliability = the worst of (precision class from sd, view, expression, quality issues, region reliability,
  landmark visibility/fidelity, resolution) - each downgrade carries a reason string.
"""
from __future__ import annotations

import math
from typing import Any, Iterable, Optional

import numpy as np

from ..types import MeasurementResult
from . import defs
from . import topology as topo
from .landmarks import FaceFrame, LandmarkUnavailable, load_landmark_map, transverse_axis, _as_samples
from .registry import default_thresholds, get_spec, load_registry, measurement_specs

IRIS_HVID_MM = 11.7
IRIS_HVID_REL_SD = math.hypot(0.45, 0.2) / 11.7          # population prior + boundary-definition systematic
RELIABILITY_ORDER = ("unavailable", "low", "moderate", "high")
VIEW_CLASSES = ((10.0, "frontal"), (20.0, "near_frontal"), (60.0, "oblique"), (180.0, "profile"))


# ============================================================================================ formula-only API
def _uses_head3d(spec: dict) -> bool:
    """3D head frame for depth (profile) quantities and for frontal-plane quantities that the registry computes
    after pose normalisation (compute_frame: head3d, e.g. symmetry)."""
    return spec.get("dims") == "3d" or spec.get("compute_frame") == "head3d"


def _frame_kind(spec: dict, frame: str) -> str:
    if frame == "frontal":
        return "frontal3d" if _uses_head3d(spec) else "frontal"
    return "image3d" if _uses_head3d(spec) else "image"


def compute_from_landmarks(measure_id: str, landmarks, frame: str = "frontal", mm_per_unit=None,
                           external: Optional[dict] = None, extra_points: Optional[dict] = None):
    """Evaluate one registry formula on raw landmark arrays.

    landmarks: (478,3) or (K,478,3). frame: "frontal" (already frontalised/normalised landmarks; aligned in 3D)
    or "image" (raw image pixels; roll-aligned 2D, or 3D head frame from MediaPipe depth for 3D measures).
    mm_per_unit: scale for absolute measurements (mm per landmark unit); without it absolute measurements raise
    ``defs.ScaleUnavailable``. Returns a float for (478,3) input, else an array (K,).
    """
    if frame not in ("frontal", "image"):
        raise ValueError("frame must be 'frontal' or 'image'")
    spec = get_spec(measure_id)
    single = np.asarray(landmarks).ndim == 2
    F = FaceFrame(landmarks, kind=_frame_kind(spec, frame), mm_per_unit=mm_per_unit, external=external,
                  extra_points=extra_points)
    fn = getattr(defs, spec["compute"])
    out = np.asarray(fn(F, **(spec.get("compute_params") or {})), dtype=np.float64)
    return float(out[0]) if single else out


# ============================================================================================== helpers
def _get(obj, key, default=None):
    if obj is None:
        return default
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _worse(a: str, b: str) -> str:
    return a if RELIABILITY_ORDER.index(a) <= RELIABILITY_ORDER.index(b) else b


def _view_class(yaw: float, pitch: float) -> str:
    ang = max(abs(yaw), abs(pitch) * 0.0)  # view class is defined by yaw (pitch handled separately)
    for lim, name in VIEW_CLASSES:
        if ang <= lim:
            return name
    return "profile"


LANDMARK_PITCH_OFFSET_DEG = 10.5   # anatomical nasion->menton depth slope at zero pitch (render calibration, 1 scan)


def pose_from_mp_transform(T) -> Optional[dict]:
    """Yaw/pitch/roll (deg) from MediaPipe's facial transformation matrix. Verified against the validation
    harness renders (dev split): yaw + = nose toward image right, pitch + = chin down, roll + = counter-clockwise,
    errors <= ~2 deg within +-30 deg (yaw under-estimated by ~15% beyond 40 deg)."""
    if T is None:
        return None
    R = np.asarray(T, dtype=np.float64)
    if R.shape[0] < 3 or R.shape[1] < 3 or not np.isfinite(R[:3, :3]).all():
        return None
    R = R[:3, :3]
    yaw = math.degrees(math.atan2(R[0, 2], R[2, 2]))
    pitch = math.degrees(math.asin(float(np.clip(-R[1, 2], -1.0, 1.0))))
    roll = math.degrees(math.atan2(R[1, 0], R[1, 1]))
    return {"yaw": yaw, "pitch": pitch, "roll": roll, "source": "mediapipe_transform"}


def estimate_pose_from_landmarks(landmarks: np.ndarray) -> dict:
    """Crude head pose (deg) from MediaPipe landmarks incl. relative depth (fallback when neither CameraPose nor
    the MediaPipe transform is available): yaw from the depth component of the bilateral transverse axis, pitch
    from the depth slope of nasion->menton minus an anatomical offset, roll from the 2D transverse axis.
    Same sign conventions as pose_from_mp_transform. Accuracy (renders): yaw within ~2 deg up to 30 deg; pitch
    offset is face-dependent (inclination of the facial profile), expect +-5-10 deg."""
    S = _as_samples(landmarks)[:1]
    u3 = transverse_axis(S, 3)[0]
    u2 = transverse_axis(S, 2)[0]
    yaw = math.degrees(math.atan2(u3[2], math.hypot(u3[0], u3[1])))
    d = S[0, 152] - S[0, 168]
    pitch = math.degrees(math.atan2(d[2], math.hypot(d[0], d[1]))) - LANDMARK_PITCH_OFFSET_DEG
    roll = -math.degrees(math.atan2(u2[1], u2[0]))
    return {"yaw": yaw, "pitch": pitch, "roll": roll, "source": "landmarks"}


def _hvid_px(samples: np.ndarray) -> np.ndarray:
    def d(a, b):
        return np.linalg.norm(samples[:, a, :2] - samples[:, b, :2], axis=1)
    return 0.5 * (d(471, 469) + d(474, 476))


def _iod_px(lm: np.ndarray) -> float:
    r = 0.5 * (lm[33, :2] + lm[133, :2])
    l = 0.5 * (lm[263, :2] + lm[362, :2])
    return float(np.linalg.norm(l - r))


def _landmark_indices(spec: dict, F: FaceFrame) -> list[int]:
    idx: list[int] = []
    for lid in spec.get("anatomical_landmarks", []):
        if lid in F.lmap:
            idx += F.indices_for(lid)
    return sorted(set(i for i in idx if 0 <= i < topo.N_LANDMARKS))


def _fidelities(spec: dict, lmap: dict) -> dict:
    return {lid: lmap[lid].get("fidelity") for lid in spec.get("anatomical_landmarks", []) if lid in lmap}


def _landmark_visibility(spec: dict, lmap: dict, vis: np.ndarray) -> tuple[dict, dict]:
    """Per anatomical landmark visibility (0..1) from MediaPipe-vertex visibility: required vertices use the minimum,
    candidate sets (extreme / widest_pair / contour) the maximum (only the selected candidate must be seen).
    Returns ({lid: v} for inner landmarks, {lid: v} for face-outline landmarks)."""
    inner, outline = {}, {}
    oval = set(topo.FACE_OVAL)
    for lid in spec.get("anatomical_landmarks", []):
        c = (lmap.get(lid) or {}).get("mediapipe_construction")
        if not c:
            continue
        t = c["type"]
        if t == "index":
            ids = [c["index"]]
            v = float(vis[ids[0]])
        elif t in ("midpoint", "mean"):
            ids = list(c["indices"])
            v = float(np.nanmin(vis[ids]))
        elif t == "extreme":
            ids = list(c["indices"])
            v = float(np.nanmax(vis[ids]))
        elif t == "widest_pair":
            r = np.asarray(c["indices"], dtype=np.int64)
            ids = list(r) if c["side"] == "r" else list(topo.SYMMETRY_PERM[r])
            v = float(np.nanmax(vis[ids]))
        elif t == "contour_at":
            ids = list(c["contour"])
            v = float(np.nanmedian(vis[ids]))
        else:
            continue
        if not np.isfinite(v):
            continue
        (outline if all(i in oval for i in ids) else inner)[lid] = v
    return inner, outline


ISSUE_DIMENSION = (
    ("pose.yaw", "yaw"), ("pose.pitch", "pitch"), ("pose.roll", "roll"), ("pose", "yaw"),
    ("camera.close", "perspective_distance"), ("camera.perspective", "perspective_distance"),
    ("camera.distance", "perspective_distance"), ("camera.lens", "lens_distortion"), ("camera.wide", "lens_distortion"),
    ("camera.distortion", "lens_distortion"), ("light", "lighting"), ("lighting", "lighting"), ("exposure", "lighting"),
    ("color", "lighting"), ("colour", "lighting"), ("expression", "expression"), ("occlusion", "occlusion"),
    ("integrity.blur", "resolution"), ("integrity.resolution", "resolution"), ("resolution", "resolution"),
    ("blur", "resolution"), ("compression", "resolution"), ("integrity", "resolution"),
)
SEVERITY_EFFECT = {  # (severity, sensitivity level) -> effect ; 'exclude*' = exclude only for missing-data issues
    ("critical", "high"): "exclude", ("critical", "medium"): "exclude", ("critical", "low"): "low",
    ("major", "high"): "exclude*", ("major", "medium"): "low", ("major", "low"): "moderate",
    ("moderate", "high"): "low", ("moderate", "medium"): "moderate", ("moderate", "low"): None,
    ("minor", "high"): "moderate", ("minor", "medium"): None, ("minor", "low"): None,
}
# issue dimensions where the data is missing/altered (exclusion appropriate) vs. a quantifiable geometric bias
# (pose, perspective, lens, lighting, resolution: reported with reduced reliability instead of being withheld)
MISSING_DATA_DIMS = (None, "occlusion", "expression")
_EFFECT_ORDER = (None, "moderate", "low", "exclude")


def _soften(effect):
    i = _EFFECT_ORDER.index(effect)
    return _EFFECT_ORDER[max(0, i - 1)]


def _issue_dimension(itype: str) -> Optional[str]:
    t = (itype or "").lower()
    for prefix, dim in ISSUE_DIMENSION:
        if t.startswith(prefix):
            return dim
    return None


def _issue_effect(issue, spec: dict, method: str) -> tuple[Optional[str], str]:
    """Effect of one QualityIssue on one measurement: (None|'moderate'|'low'|'exclude', reason)."""
    itype = _get(issue, "type", "") or ""
    sev = _get(issue, "severity", "info") or "info"
    if sev == "info":
        return None, ""
    tags = set(spec.get("tags", [])) | {spec["id"], spec["region"]}
    regs = set(spec.get("depends_on_regions", [spec["region"]]))
    aff_m = set(_get(issue, "affected_measurements", []) or [])
    aff_r = set(_get(issue, "affected_regions", []) or [])
    explicit = spec["id"] in aff_m
    # an issue scopes itself by regions AND measurement types: both must match when both are given
    m_ok = (not aff_m) or "all" in aff_m or bool(aff_m & tags)
    r_ok = (not aff_r) or bool(aff_r & regs) or "overall" in aff_r
    relevant = explicit or ((aff_m or aff_r) and m_ok and r_ok)
    dim = _issue_dimension(itype)
    if not relevant and (aff_m or aff_r or dim is None):
        return None, ""
    level = "high" if explicit else ((spec.get("sensitivity") or {}).get(dim, {}).get("level", "medium") if dim else "medium")
    effect = SEVERITY_EFFECT.get((sev, level))
    if effect == "exclude*":
        effect = "exclude" if dim in MISSING_DATA_DIMS else "low"
    if effect is None:
        return None, ""
    corr = _get(issue, "correction", {}) or {}
    note = ""
    if corr.get("performed") and corr.get("validated") and method == "normalized" and dim in ("yaw", "pitch", "roll", "perspective_distance", "lens_distortion"):
        effect, note = _soften(effect), " (validated correction applied)"
    if _get(issue, "detection", "measured") == "suspected":
        effect, note = _soften(effect), note + " (suspected only)"
    if effect is None:
        return None, ""
    iid = _get(issue, "id", itype)
    return effect, f"quality issue {iid} [{itype}, {sev}] affects {dim or 'region'} (sensitivity {level}){note}"


def _expression_gate(spec: dict, bs: dict) -> tuple[Optional[str], list[str]]:
    """Returns (effect, reasons). effect: None | 'low' | 'exclude'."""
    ex = (spec.get("sensitivity") or {}).get("expression") or {}
    reasons: list[str] = []
    if not bs:
        if ex.get("requires"):
            return "exclude", ["expression requirement cannot be checked (no blendshapes)"]
        if ex.get("level") == "high":
            return "moderate", ["expression state unknown (no blendshapes) for an expression-sensitive measurement"]
        return None, []
    effect = None
    for r in ex.get("requires", []) or []:
        v = bs.get(r["blendshape"])
        if v is None or v < r["gte"]:
            return "exclude", [f"requires {r['blendshape']} >= {r['gte']} (observed {v if v is None else round(v, 2)})"]
    for r in ex.get("invalidate_if", []) or []:
        v = bs.get(r["blendshape"])
        if v is not None and v > r["gt"]:
            reasons.append(f"expression invalidates: {r['blendshape']}={v:.2f} > {r['gt']}")
            effect = "exclude"
    if effect == "exclude":
        return effect, reasons
    for r in ex.get("degrade_if", []) or []:
        v = bs.get(r["blendshape"])
        if v is not None and v > r["gt"]:
            reasons.append(f"expression degrades: {r['blendshape']}={v:.2f} > {r['gt']}")
            effect = "low"
    return effect, reasons


def _precision_class(spec: dict, doc: dict, value: float, sd: Optional[float]) -> tuple[str, str]:
    if sd is None or not np.isfinite(sd):
        return "moderate", "no landmark samples: localisation uncertainty unknown (TTA disabled)"
    th = spec.get("reliability_thresholds") or default_thresholds(doc, spec.get("unit", ""))
    if th.get("kind") == "abs":
        x = sd
        txt = f"sd {sd:.3g}"
    else:
        x = sd / max(abs(value), 1e-9)
        txt = f"cv {x:.3f}"
    if x <= th["high"]:
        return "high", ""
    if x <= th["moderate"]:
        return "moderate", f"precision moderate ({txt})"
    return "low", f"precision low ({txt})"


def _systematic_pose_sd(spec: dict, yaw: float, pitch: float) -> float:
    s = 0.0
    sens = spec.get("sensitivity") or {}
    for dim, ang in (("yaw", yaw), ("pitch", pitch)):
        obs = (sens.get(dim) or {}).get("observed") or {}
        d10 = obs.get("raw_drift_per_10deg")
        if isinstance(d10, (int, float)) and np.isfinite(d10):
            s = math.hypot(s, abs(d10) * abs(ang) / 10.0)
    return s


# ================================================================================================ compute_all
class _Ctx:
    pass


def _build_context(img, face, pose, normalized, quality_report, options) -> _Ctx:
    c = _Ctx()
    c.doc = load_registry()
    c.lmap = load_landmark_map()
    c.input_id = _get(face, "input_id", _get(img, "input_id", "input"))
    c.reasons_global: list[str] = []
    lm = np.asarray(_get(face, "landmarks"), dtype=np.float64)
    c.lm = lm
    smp = _get(face, "landmark_samples")
    smp = np.asarray(smp, dtype=np.float64) if smp is not None else None
    if smp is None or smp.ndim != 3 or smp.shape[0] < 2 or not np.isfinite(smp[..., :2]).all():
        c.samples = None
    else:
        c.samples = smp
    c.bs = dict(_get(face, "blendshapes", {}) or {})
    vis = _get(face, "visibility")
    c.visibility = np.asarray(vis, dtype=np.float64) if vis is not None else None
    # ---- pose / view
    if pose is not None:
        c.yaw, c.pitch, c.roll = float(_get(pose, "yaw", 0.0)), float(_get(pose, "pitch", 0.0)), float(_get(pose, "roll", 0.0))
        c.view_class = _get(pose, "view_class") or _view_class(c.yaw, c.pitch)
        c.pose_source = "camera_pose"
    else:
        p = pose_from_mp_transform(_get(face, "mp_transform")) or estimate_pose_from_landmarks(lm)
        c.yaw, c.pitch, c.roll = p["yaw"], p["pitch"], p["roll"]
        c.view_class = _view_class(c.yaw, c.pitch)
        c.pose_source = p["source"]
        c.reasons_global.append(f"no CameraPose: view estimated from {p['source']} (yaw {c.yaw:.0f}, pitch {c.pitch:.0f} deg; approximate)")
    # ---- quality report
    c.issues = list(_get(quality_report, "issues", []) or [])
    c.region_rel = dict(_get(quality_report, "region_reliability", {}) or {})
    c.metrics = dict(_get(quality_report, "metrics", {}) or {})
    # ---- resolution
    c.iod_px = _iod_px(lm)
    # ---- iris scale (raw image)
    blink = max(c.bs.get("eyeBlinkLeft", 0.0), c.bs.get("eyeBlinkRight", 0.0)) if c.bs else 0.0
    hv = _hvid_px(lm[None])[0]
    c.scale_raw = None
    c.scale_note = ""
    if blink > 0.5:
        c.scale_note = f"iris scale unavailable: eyes closed (eyeBlink {blink:.2f})"
    elif not np.isfinite(hv) or hv < 6.0:
        c.scale_note = f"iris scale unavailable: iris too small ({hv:.1f} px)"
    else:
        hv_s = _hvid_px(c.samples) if c.samples is not None else np.array([hv])
        c.scale_raw = {"main": IRIS_HVID_MM / hv, "samples": IRIS_HVID_MM / hv_s,
                       "rel_sd": IRIS_HVID_REL_SD, "note": f"iris-diameter scale (HVID {hv:.1f} px; prior 11.7 +/- 0.45 mm)"}
    # ---- hairline (optional upstream)
    tr = c.metrics.get("hairline.trichion_px")
    if isinstance(tr, dict):
        tr = tr.get("value")
    c.extra_raw = {"tr": tr} if tr is not None else None
    # ---- normalised face
    c.norm = None
    if normalized is not None:
        lf = _get(normalized, "landmarks_frontal")
        if lf is not None:
            ns = _get(normalized, "samples")
            ns = np.asarray(ns, dtype=np.float64) if ns is not None else None
            if ns is not None and (ns.ndim != 3 or ns.shape[0] < 2):
                ns = None
            units = _get(normalized, "units", "mm" if _get(normalized, "scale_known", False) else "ipd")
            c.norm = {"lm": np.asarray(lf, dtype=np.float64), "samples": ns, "validated": bool(_get(normalized, "validated", False)),
                      "scale_known": bool(_get(normalized, "scale_known", False)), "units": units,
                      "method": _get(normalized, "method", "unknown")}
    return c


def _make_frames(c: _Ctx, spec: dict, method: str):
    """Return (F_main, F_samples or None, scale_info) for method in {'raw2d','raw3d','normalized'}."""
    ext = {"__metrics__": c.metrics}
    abs_req = bool(spec.get("absolute_scale_required"))
    if method == "normalized":
        n = c.norm
        kind = _frame_kind(spec, "frontal")
        mm_main = mm_s = None
        scale = None
        if abs_req:
            if n["scale_known"] and n["units"] == "mm":
                mm_main = mm_s = 1.0
                scale = {"rel_sd": 0.0, "note": f"metric normalisation ({n['method']})"}
            elif c.scale_raw is not None:
                # normalised units -> mm via the raw-image iris scale applied to the IPD-equivalent ratio
                ipd_n = np.linalg.norm(n["lm"][473] - n["lm"][468])
                ipd_px = np.linalg.norm(c.lm[473, :2] - c.lm[468, :2])
                mm_main = ipd_px * c.scale_raw["main"] / max(ipd_n, 1e-9)
                mm_s = mm_main
                scale = {"rel_sd": c.scale_raw["rel_sd"], "note": c.scale_raw["note"] + " transferred to normalised frame"}
        Fm = FaceFrame(n["lm"], kind=kind, mm_per_unit=mm_main, lmap=c.lmap, external=ext)
        Fs = FaceFrame(n["samples"], kind=kind, mm_per_unit=mm_s, lmap=c.lmap, external=ext) if n["samples"] is not None else None
        return Fm, Fs, scale
    kind = _frame_kind(spec, "image")
    mm_main = mm_s = None
    scale = None
    if abs_req and c.scale_raw is not None:
        mm_main, mm_s = c.scale_raw["main"], c.scale_raw["samples"]
        scale = {"rel_sd": c.scale_raw["rel_sd"], "note": c.scale_raw["note"]}
    extra = c.extra_raw
    Fm = FaceFrame(c.lm, kind=kind, mm_per_unit=mm_main, lmap=c.lmap, external=ext, extra_points=extra)
    Fs = FaceFrame(c.samples, kind=kind, mm_per_unit=mm_s, lmap=c.lmap, external=ext, extra_points=extra) if c.samples is not None else None
    return Fm, Fs, scale


def _raw_view_check(c: _Ctx, spec: dict) -> tuple[Optional[str], str]:
    """For raw-image methods: (None|'low'|'exclude', reason) from the measurement's view/pose limits."""
    view = spec.get("view", "frontal")
    q = spec.get("required_image_quality") or {}
    if view == "any":
        return None, ""
    if view == "profile":
        return None, ""
    my = float(q.get("max_abs_yaw_deg_raw", 10))
    mp = float(q.get("max_abs_pitch_deg_raw", 10))
    ay, ap = abs(c.yaw), abs(c.pitch)
    if c.view_class in ("oblique", "profile") and view == "frontal":
        if ay > 2 * my:
            return "exclude", f"view {c.view_class} (yaw {c.yaw:.0f} deg) unsuitable for a frontal measurement"
    if ay > 2 * my or ap > 2 * mp:
        return "exclude", f"pose outside raw limits (|yaw| {ay:.0f} > {2 * my:.0f} or |pitch| {ap:.0f} > {2 * mp:.0f} deg)"
    if ay > my or ap > mp:
        return "low", f"pose near raw limits (|yaw| {ay:.0f}/{my:.0f}, |pitch| {ap:.0f}/{mp:.0f} deg): uncorrected projection bias"
    return None, ""


def _evaluate(spec: dict, Fm: FaceFrame, Fs: Optional[FaceFrame]):
    fn = getattr(defs, spec["compute"])
    params = spec.get("compute_params") or {}
    with np.errstate(all="ignore"):
        v = np.asarray(fn(Fm, **params), dtype=np.float64)
        s = np.asarray(fn(Fs, **params), dtype=np.float64) if Fs is not None else None
    val = float(v[0])
    if not np.isfinite(val):
        raise defs.NotAvailable("formula returned a non-finite value (degenerate landmark configuration)")
    sd = None
    if s is not None:
        s = s[np.isfinite(s)]
        if s.size >= 2:
            sd = float(np.std(s, ddof=1))
    return val, sd, s


def _one(c: _Ctx, spec: dict) -> MeasurementResult:
    mid = spec["id"]
    reasons: list[str] = []
    per_input: list[dict] = []
    caps: list[tuple[str, str]] = []           # (reliability cap, reason)
    excluded: Optional[str] = None
    dims = spec.get("dims", "2d")
    view = spec.get("view", "frontal")
    abs_req = bool(spec.get("absolute_scale_required"))

    def nm(reason_list):
        return MeasurementResult(id=mid, name=spec["name"], region=spec["region"], value=None, unit=spec["unit"], sd=None,
                                 ci95=None, status="not_measurable", reliability="unavailable",
                                 reasons=list(dict.fromkeys(reason_list)), per_input=per_input, role=spec.get("role", "descriptive"))

    # ---------------- expression gate (independent of frame)
    eff, rs = _expression_gate(spec, c.bs)
    if eff == "exclude":
        return nm(rs)
    if eff:
        caps.append((eff, "; ".join(rs)))
    # ---------------- quality issues
    # (method-dependent softening is applied below once the method is known)
    # ---------------- region reliability
    for r in spec.get("depends_on_regions", [spec["region"]]):
        rr = c.region_rel.get(r)
        if not rr:
            continue
        lab = _get(rr, "label")
        why = "; ".join(_get(rr, "reasons", []) or [])
        if lab == "unusable":
            return nm([f"region '{r}' unusable" + (f": {why}" if why else "")])
        if lab in ("low", "moderate"):
            caps.append((lab, f"region '{r}' reliability {lab}" + (f": {why}" if why else "")))
    # ---------------- resolution
    q = spec.get("required_image_quality") or {}
    min_iod = float(q.get("min_iod_px", 60))
    if c.iod_px < min_iod:
        return nm([f"resolution too low: inter-ocular distance {c.iod_px:.0f} px < {min_iod:.0f} px required"])
    if c.iod_px < 1.5 * min_iod:
        caps.append(("low", f"resolution marginal: inter-ocular distance {c.iod_px:.0f} px < {1.5 * min_iod:.0f} px"))
    # ---------------- choose method
    candidates: list[tuple[str, str, Optional[str], str]] = []   # (method, status, cap, reason)
    if c.norm is not None and c.norm["validated"]:
        candidates.append(("normalized", "estimated" if dims == "3d" else "corrected", "moderate" if dims == "3d" else None,
                           "3D quantity from frontalised landmarks (depth inferred)" if dims == "3d" else ""))
    raw_method = "raw3d" if dims == "3d" else "raw2d"
    vc, vreason = _raw_view_check(c, spec)
    if vc != "exclude":
        if dims == "3d":
            candidates.append((raw_method, "estimated", "low", "3D quantity from MediaPipe's single-image depth estimate (not observed)"))
        else:
            candidates.append((raw_method, "measured", vc, vreason))
    if c.norm is not None and not c.norm["validated"]:
        candidates.append(("normalized", "estimated", "low", f"frontalisation '{c.norm['method']}' not validated (NormalizedFace.validated=False)"))
    if not candidates:
        return nm([vreason] if vreason else ["no suitable landmark frame for this view"])

    chosen = None
    errors: list[str] = []
    for method, status, cap, why in candidates:
        try:
            Fm, Fs, scale = _make_frames(c, spec, method)
            if abs_req and scale is None:
                raise defs.ScaleUnavailable(c.scale_note or "absolute scale unavailable")
            val, sd, s = _evaluate(spec, Fm, Fs)
        except (defs.ScaleUnavailable, defs.NotAvailable, LandmarkUnavailable, KeyError, ValueError, FloatingPointError) as e:
            errors.append(f"{method}: {e}")
            per_input.append({"input_id": c.input_id, "value": None, "sd": None, "method": "3d" if method == "raw3d" else method.replace("raw2d", "raw2d"),
                              "weight": 0.0, "excluded_reason": str(e)})
            continue
        entry = {"input_id": c.input_id, "value": val, "sd": sd, "method": {"raw2d": "raw2d", "raw3d": "3d", "normalized": "normalized"}[method],
                 "weight": 0.0, "excluded_reason": None}
        per_input.append(entry)
        if chosen is None:
            chosen = (method, status, cap, why, val, sd, s, scale, Fm, entry)
        else:
            entry["excluded_reason"] = "secondary method (not used for the reported value)"
    if chosen is None:
        if vc == "exclude" and vreason:
            errors.insert(0, vreason)
        return nm(errors or ["not computable"])
    method, status, cap, why, val, sd, s, scale, Fm, entry = chosen
    entry["weight"] = 1.0
    if cap:
        caps.append((cap, why))
    elif why:
        reasons.append(why)
    if spec.get("compute_frame") == "head3d" and method == "raw2d":
        reasons.append("pose-normalised: computed in a 3D head frame built from MediaPipe landmark depth")
    # ---------------- quality issues (now that the method is known)
    for issue in c.issues:
        eff, why = _issue_effect(issue, spec, "normalized" if method == "normalized" else "raw")
        if eff == "exclude":
            return nm([why])
        if eff:
            caps.append((eff, why))
    # ---------------- landmark visibility / fidelity
    if c.visibility is not None and c.visibility.size >= topo.N_LANDMARKS - 10 and method != "normalized":
        inner, outline = _landmark_visibility(spec, c.lmap, c.visibility)
        if inner:
            lid, vmin = min(inner.items(), key=lambda kv: kv[1])
            if vmin < 0.3:
                return nm([f"required landmark '{lid}' not visible (visibility {vmin:.2f})"])
            if vmin < 0.6:
                caps.append(("low", f"required landmark '{lid}' partly occluded (visibility {vmin:.2f})"))
        if outline:
            # face-oval vertices are occluding-contour (silhouette) points: a low self-occlusion visibility means the
            # outline is seen tangentially / on the far side - the width is still observed but biased -> reliability cap
            lid, vmin = min(outline.items(), key=lambda kv: kv[1])
            if vmin < 0.3:
                caps.append(("low", f"face-outline landmark '{lid}' on a grazing/far-side contour (visibility {vmin:.2f})"))
    fid = _fidelities(spec, c.lmap)
    poor = sorted(k for k, v in fid.items() if v == "poor")
    if poor:
        caps.append(("low", f"landmark fidelity poor for {', '.join(poor)} (MediaPipe proxy)"))
    # ---------------- uncertainty
    sd_total = sd
    comps = []
    if scale is not None and abs_req:
        status = "estimated" if status != "corrected" or scale["rel_sd"] > 0 else status
        ssd = abs(val) * scale["rel_sd"]
        sd_total = math.hypot(sd_total or 0.0, ssd)
        comps.append(f"absolute scale: {scale['note']} (+/-{100 * scale['rel_sd']:.1f}%)")
    if method in ("raw2d", "raw3d"):
        psd = _systematic_pose_sd(spec, c.yaw, c.pitch)
        if psd > 0:
            sd_total = math.hypot(sd_total or 0.0, psd)
            comps.append(f"pose-drift uncertainty {psd:.3g} {spec['unit']} from empirical sensitivity at yaw {c.yaw:.0f}, pitch {c.pitch:.0f} deg")
    reasons += comps
    if sd is None and not comps:
        sd_total = None
    prec, pwhy = _precision_class(spec, c.doc, val, sd_total)
    reliability = prec
    if pwhy:
        reasons.append(pwhy)
    for cp, why in caps:
        if cp == "exclude":
            return nm([why])
        if RELIABILITY_ORDER.index(cp) < RELIABILITY_ORDER.index(reliability):
            reliability = cp
        if why:
            reasons.append(why)
    if sd_total is not None:
        lo, hi = val - 1.96 * sd_total, val + 1.96 * sd_total
        if spec.get("compute") in ("procrustes_asymmetry", "shape_distance_from_reference"):
            lo = max(lo, 0.0)
        ci = (lo, hi)
    else:
        ci = None
    entry["sd"] = sd_total if sd_total is not None else entry["sd"]
    reasons = list(dict.fromkeys(r for r in c.reasons_global + reasons if r))
    return MeasurementResult(id=mid, name=spec["name"], region=spec["region"], value=val, unit=spec["unit"], sd=sd_total,
                             ci95=ci, status=status, reliability=reliability, reasons=reasons, per_input=per_input,
                             role=spec.get("role", "descriptive"))


def compute_all(img, face, pose=None, normalized=None, quality_report=None, options: Optional[dict] = None,
                measure_ids: Optional[Iterable[str]] = None) -> list[MeasurementResult]:
    """Compute every registry measurement for one face observation (graceful with pose/normalized/quality None)."""
    if face is None or _get(face, "landmarks") is None:
        specs = measurement_specs()
        return [MeasurementResult(id=s["id"], name=s["name"], region=s["region"], value=None, unit=s["unit"], sd=None,
                                  ci95=None, status="not_measurable", reliability="unavailable",
                                  reasons=["no face landmarks"], per_input=[], role=s.get("role", "descriptive"))
                for s in specs]
    c = _build_context(img, face, pose, normalized, quality_report, options or {})
    wanted = set(measure_ids) if measure_ids else None
    out = []
    for spec in measurement_specs():
        if wanted is not None and spec["id"] not in wanted:
            continue
        try:
            out.append(_one(c, spec))
        except Exception as e:  # never let one formula break the stage
            out.append(MeasurementResult(id=spec["id"], name=spec["name"], region=spec["region"], value=None, unit=spec["unit"],
                                         sd=None, ci95=None, status="not_measurable", reliability="unavailable",
                                         reasons=[f"internal error: {type(e).__name__}: {e}"], per_input=[],
                                         role=spec.get("role", "descriptive")))
    return out


def result_to_dict(r: MeasurementResult, spec: Optional[dict] = None) -> dict:
    """Serialise to the analysis-result JSON shape (docs/ARCHITECTURE.md section 4); reference/interpretation are
    left for the methodology layer (reference carries population-specific norms only when the caller selects them)."""
    d = {"id": r.id, "name": r.name, "region": r.region, "value": r.value, "unit": r.unit, "sd": r.sd,
         "ci95": list(r.ci95) if r.ci95 else None, "status": r.status, "reliability": r.reliability,
         "reasons": list(r.reasons), "per_input": list(r.per_input), "role": r.role,
         "reference": None, "percentile_claim": None, "interpretation": None, "manual_override": r.manual_override}
    return d
