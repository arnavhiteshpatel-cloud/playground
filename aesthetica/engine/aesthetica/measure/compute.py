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
from .geometry_draw import measurement_geometry
from .attenuation import annotate_attenuation

IRIS_HVID_MM = 11.7
IRIS_HVID_REL_SD = math.hypot(0.45, 0.2) / 11.7          # population prior + boundary-definition systematic
MP_IRIS_BIAS = 1.062            # MediaPipe iris diameter / manual iris diameter (validation v1, London, 204 eyes)
IRIS_MAX_BLINK, IRIS_MIN_APERTURE, IRIS_MIN_PX, IRIS_MAX_YAW = 0.4, 0.18, 12.0, 45.0   # same gate as geometry/iris.py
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
    # ---- landmark-SD inflation (validation v1 section 6) - coordinated with the core engine (no double inflation)
    c.sd_inflation_note = ""
    infl_cfg = (c.doc.get("conventions") or {}).get("landmark_sd_inflation") or {}
    fmeta = _get(face, "meta", {}) or {}
    core_infl = fmeta.get("landmark_sd_inflation") if isinstance(fmeta, dict) else None
    core_applied = bool(isinstance(fmeta, dict) and (fmeta.get("samples_inflated") or
                        (isinstance(core_infl, dict) and core_infl.get("applied_to_samples"))))
    c.k_landmark = None
    if c.samples is not None:
        if core_applied:
            c.sd_inflation_note = "landmark samples already inflated by the core engine (FaceObservation.meta) - not re-inflated"
        elif infl_cfg.get("k95_by_region"):
            reg = topo.region_of_landmark()
            kr = infl_cfg["k95_by_region"]
            c.k_landmark = np.array([float(kr.get(r_, kr.get("other_mesh", 1.0))) for r_ in reg])
            manual = [int(i) for i in (fmeta.get("manual_landmark_indices") or []) if 0 <= int(i) < len(c.k_landmark)]
            if manual:   # manually placed landmarks carry their own (manual-precision) spread: not TTA-calibrated
                c.k_landmark[manual] = 1.0
            c.samples = _inflate(c.samples, lm, c.k_landmark)
            c.sd_inflation_note = ("landmark sample spread inflated per region (validation v1 k95: "
                                   + ", ".join(f"{k} {v:.2g}" for k, v in kr.items()) + ")")
    # ---- residual landmark-SD factors (validation v2 section 1.1: brows, face oval) on top of the v1 calibration
    c.k_resid = None
    resid = infl_cfg.get("residual_v2") or {}
    core_src = str((core_infl or {}).get("source", "")) if isinstance(core_infl, dict) else ""
    core_resid = bool(isinstance(core_infl, dict) and (core_infl.get("residual_v2_applied") or "v2" in core_src.lower()))
    if c.samples is not None and resid.get("factors") and not core_resid:
        c.k_resid = residual_sd_factors(resid, fmeta.get("manual_landmark_indices") if isinstance(fmeta, dict) else None)
        c.samples = _inflate(c.samples, lm, c.k_resid)
        c.sd_inflation_note = (c.sd_inflation_note + "; " if c.sd_inflation_note else "") + (
            "residual factors (validation v2): " + ", ".join(f"{k} x{v:g}" for k, v in resid["factors"].items()))
    # ---- absolute scale (iris); validation v1: iris metric scale DISABLED pending re-validation
    c.abs_policy = (c.doc.get("conventions") or {}).get("absolute_scale_policy") or {}
    pmeta = (_get(pose, "meta", {}) or {}) if pose is not None else {}
    core_iris = pmeta.get("iris_scale") if isinstance(pmeta, dict) else None
    c.core_scale_validated = bool(isinstance(core_iris, dict) and core_iris.get("validated"))
    c.scale_raw = None
    c.scale_note = ""
    blink = max(c.bs.get("eyeBlinkLeft", 0.0), c.bs.get("eyeBlinkRight", 0.0)) if c.bs else 0.0
    hv = _hvid_px(lm[None])[0]
    aperture = _aperture(lm)
    eye_vis = float(np.nanmin(c.visibility[[33, 133, 263, 362]])) if c.visibility is not None and c.visibility.size >= 478 else 1.0
    if blink >= IRIS_MAX_BLINK:
        c.scale_note = f"iris scale unavailable: eyes (partly) closed (eyeBlink {blink:.2f})"
    elif aperture <= IRIS_MIN_APERTURE:
        c.scale_note = f"iris scale unavailable: palpebral aperture {aperture:.2f} <= {IRIS_MIN_APERTURE}"
    elif not np.isfinite(hv) or hv < IRIS_MIN_PX:
        c.scale_note = f"iris scale unavailable: iris too small ({hv:.1f} px)"
    elif eye_vis < 0.5:
        c.scale_note = f"iris scale unavailable: eye region not visible ({eye_vis:.2f})"
    elif abs(c.yaw) > IRIS_MAX_YAW:
        c.scale_note = f"iris scale unavailable: |yaw| {abs(c.yaw):.0f} > {IRIS_MAX_YAW:.0f} deg"
    else:
        hv_s = _hvid_px(c.samples) if c.samples is not None else np.array([hv])
        c.scale_raw = {"main": IRIS_HVID_MM * MP_IRIS_BIAS / hv, "samples": IRIS_HVID_MM * MP_IRIS_BIAS / hv_s,
                       "rel_sd": IRIS_HVID_REL_SD,
                       "note": f"iris-diameter scale (MediaPipe HVID {hv:.1f} px / {MP_IRIS_BIAS} bias; prior 11.7 +/- 0.45 mm)"}
    c.abs_allowed = (c.abs_policy.get("status", "enabled") == "enabled") or c.core_scale_validated
    # ---- camera: trusted EXIF and distance (validation v1: distance only with trusted EXIF)
    c.exif_trusted, c.exif_note = _exif_trusted(pose)
    dist = (_get(pose, "distance_m", {}) or {}) if pose is not None else {}
    est = dist.get("est") if isinstance(dist, dict) else None
    c.distance_m = float(est) if (c.exif_trusted and isinstance(est, (int, float)) and np.isfinite(est)) else None
    # ---- hairline (optional upstream)
    tr = c.metrics.get("hairline.trichion_px")
    if isinstance(tr, dict):
        tr = tr.get("value")
    c.extra_raw = {"tr": tr} if tr is not None else None
    # ---- drawing frame (raw image landmarks) for per-measurement geometry
    try:
        c.F_draw = FaceFrame(lm, kind="image", lmap=c.lmap, external={"__metrics__": c.metrics}, extra_points=c.extra_raw)
    except Exception:  # pragma: no cover
        c.F_draw = None
    # ---- normalised face (+ core 'validated operating envelope')
    c.norm = None
    if normalized is not None:
        lf = _get(normalized, "landmarks_frontal")
        if lf is not None:
            ns = _get(normalized, "samples")
            ns = np.asarray(ns, dtype=np.float64) if ns is not None else None
            if ns is not None and (ns.ndim != 3 or ns.shape[0] < 2):
                ns = None
            lf = np.asarray(lf, dtype=np.float64)
            nmeta = _get(normalized, "meta", {}) or {}
            n_core_inflated = core_applied or bool(isinstance(nmeta, dict) and nmeta.get("samples_inflated"))
            if ns is not None and c.k_landmark is not None and not n_core_inflated:
                ns = _inflate(ns, lf, c.k_landmark)
            if ns is not None and c.k_resid is not None and not (isinstance(nmeta, dict) and nmeta.get("residual_v2_applied")):
                ns = _inflate(ns, lf, c.k_resid)
            units = _get(normalized, "units", "mm" if _get(normalized, "scale_known", False) else "ipd")
            inside, env_reasons, env = _envelope(normalized)
            if isinstance(env, dict) and env.get("exif_trusted") is False:
                c.exif_trusted, c.exif_note, c.distance_m = False, "EXIF focal not trusted (NormalizedFace envelope)", None
            c.norm = {"lm": lf, "samples": ns, "validated": bool(_get(normalized, "validated", False)),
                      "scale_known": bool(_get(normalized, "scale_known", False)), "units": units,
                      "method": _get(normalized, "method", "unknown"), "inside": inside, "env_reasons": env_reasons,
                      "scale_validated": bool(isinstance(nmeta, dict) and nmeta.get("scale_validated"))}
    return c


def residual_sd_factors(resid: dict, manual=None) -> np.ndarray:
    """(478,) per-landmark residual SD factors (registry conventions.landmark_sd_inflation.residual_v2)."""
    f = resid.get("factors") or {}
    k = np.ones(topo.N_LANDMARKS)
    k[topo.SD_REGIONS["brows"]] = float(f.get("brows", 1.0))
    k[topo.SD_REGIONS["face_oval"]] = float(f.get("face_oval", 1.0))
    nonc = [int(i) for i in resid.get("face_oval_noncore_indices") or []]
    if nonc:
        k[nonc] = float(f.get("face_oval_noncore", f.get("face_oval", 1.0)))
    for i in manual or []:      # manually placed landmarks carry their own (manual-precision) spread
        if 0 <= int(i) < len(k):
            k[int(i)] = 1.0
    return k


def _inflate(samples: np.ndarray, centre: np.ndarray, k: np.ndarray) -> np.ndarray:
    """Scale each sample's deviation from the point estimate by the per-landmark factor k (478,)."""
    out = samples.copy()
    n = min(samples.shape[1], k.shape[0], centre.shape[0])
    out[:, :n, :] = centre[None, :n, :] + (samples[:, :n, :] - centre[None, :n, :]) * k[None, :n, None]
    return out


def _aperture(lm: np.ndarray) -> float:
    """Mean palpebral aperture (lid gap / eye width) of both eyes - same definition as geometry/iris.py."""
    def one(a, b, u, d):
        w = np.linalg.norm(lm[a, :2] - lm[b, :2])
        return float(np.linalg.norm(lm[u, :2] - lm[d, :2]) / w) if w > 0 else 0.0
    return 0.5 * (one(33, 133, 159, 145) + one(263, 362, 386, 374))


def _exif_trusted(pose) -> tuple[bool, str]:
    """Trusted focal length (validation v1: normalisation and distance only with trustworthy EXIF; stale crops are not)."""
    if pose is None:
        return False, "no camera model"
    src = str(_get(pose, "f35_source", "") or "")
    meta = _get(pose, "meta", {}) or {}
    if not src.startswith("exif"):
        return False, f"focal length from '{src or 'unknown'}', not EXIF"
    if isinstance(meta, dict):
        for k in ("exif_trusted", "exif_verified", "focal_trusted"):
            if k in meta and not meta[k]:
                return False, f"EXIF focal flagged untrusted (pose.meta['{k}'])"
        for k in ("exif_stale", "exif_suspect", "stale_exif"):
            if meta.get(k):
                return False, f"EXIF focal flagged (pose.meta['{k}'])"
    return True, "EXIF focal length"


def _envelope(normalized) -> tuple[Optional[bool], list, Optional[dict]]:
    """(inside, reasons, envelope) from NormalizedFace.meta['validated_envelope'] (aliases accepted); falls back to the
    legacy NormalizedFace.validated flag when the core provides no envelope."""
    meta = _get(normalized, "meta", {}) or {}
    env = None
    if isinstance(meta, dict):
        for k in ("validated_envelope", "operating_envelope", "envelope"):
            if k in meta:
                env = meta[k]
                break
    if isinstance(env, bool):
        return env, [], None
    if isinstance(env, dict):
        inside = env.get("inside", env.get("within", env.get("in_envelope")))
        reasons = list(env.get("reasons") or env.get("violations") or [])
        if inside is not None:
            return bool(inside), reasons, env
    return (True if bool(_get(normalized, "validated", False)) else None), [], env if isinstance(env, dict) else None


def _policy_check(c, spec: dict) -> tuple[bool, list[str], list[tuple[str, str]], float]:
    """May the normalised value be primary (status 'corrected') for this measurement and photo?
    Returns (allowed, reasons, caps, extra_sd) - extra_sd in measurement units (selfie-distance tail caveat)."""
    pol = spec.get("normalization_policy") or {"mode": "disable"}
    mode = pol.get("mode", "disable")
    if c.norm is None:
        return False, ["no normalised landmarks"], [], 0.0
    if mode not in ("enable", "limit"):
        return False, [f"normalisation {mode}d for this measurement (validation v1)"], [], 0.0
    cond = pol.get("conditions") or {}
    why = []
    if cond.get("requires_inside_core_envelope", True):
        if c.norm["inside"] is None:
            why.append("no validated operating envelope from the core (NormalizedFace.meta)")
        elif not c.norm["inside"]:
            why.append("outside the core's validated normalisation envelope" + (f" ({'; '.join(map(str, c.norm['env_reasons']))})" if c.norm["env_reasons"] else ""))
    if cond.get("requires_trusted_exif") and not c.exif_trusted:
        why.append(f"needs trusted EXIF focal length ({c.exif_note})")
    if cond.get("requires_trusted_distance") or cond.get("max_distance_m") is not None:
        if c.distance_m is None:
            why.append("needs a trusted camera distance")
        elif cond.get("max_distance_m") is not None and c.distance_m >= float(cond["max_distance_m"]):
            why.append(f"camera distance {c.distance_m:.2f} m >= {cond['max_distance_m']} m (outline widths: keep raw)")
    if cond.get("max_abs_yaw_deg") is not None and abs(c.yaw) > float(cond["max_abs_yaw_deg"]):
        why.append(f"|yaw| {abs(c.yaw):.0f} > {cond['max_abs_yaw_deg']:.0f} deg (real-face 3/4 consistency worse when normalised)")
    if why:
        return False, why, [], 0.0
    caps, extra = [], 0.0
    sc = pol.get("selfie_distance_caveat") or {}
    if sc and c.distance_m is not None and c.distance_m < float(sc.get("below_m", 0.4)):
        caps.append((sc.get("reliability_cap", "moderate"), f"camera {c.distance_m:.2f} m < {sc.get('below_m', 0.4)} m: normalisation tail caveat (interval widened)"))
        extra = float(sc.get("extra_sd") or 0.0)
        if sc.get("extra_sd_kind") == "relative_pct":
            extra = -extra            # negative = relative (percent of value); resolved by the caller
    return True, [f"normalised (validation v1 '{mode}', inside the core envelope, trusted EXIF)"], caps, extra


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
                ok = n["scale_validated"] or c.abs_allowed
                scale = {"rel_sd": 0.0, "note": f"metric normalisation ({n['method']})", "withheld": not ok}
            elif c.scale_raw is not None:
                # normalised IPD-proxy units -> mm via the raw-image iris scale applied to the fissure-centre spacing
                def fc(L):
                    return np.linalg.norm(0.5 * (L[263, :2] + L[362, :2]) - 0.5 * (L[33, :2] + L[133, :2]))
                mm_main = fc(c.lm) * c.scale_raw["main"] / max(fc(n["lm"]), 1e-9)
                mm_s = mm_main
                scale = {"rel_sd": c.scale_raw["rel_sd"], "note": c.scale_raw["note"] + " transferred to normalised frame",
                         "withheld": not c.abs_allowed}
        Fm = FaceFrame(n["lm"], kind=kind, mm_per_unit=mm_main, lmap=c.lmap, external=ext)
        Fs = FaceFrame(n["samples"], kind=kind, mm_per_unit=mm_s, lmap=c.lmap, external=ext) if n["samples"] is not None else None
        return Fm, Fs, scale
    kind = _frame_kind(spec, "image")
    mm_main = mm_s = None
    scale = None
    if abs_req and c.scale_raw is not None:
        mm_main, mm_s = c.scale_raw["main"], c.scale_raw["samples"]
        scale = {"rel_sd": c.scale_raw["rel_sd"], "note": c.scale_raw["note"], "withheld": not c.abs_allowed}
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
    # ---------------- choose method (normalization_policy from validation v1)
    # candidates: (method, status, cap, reason, may_be_primary, extra_caps, extra_sd)
    candidates: list[tuple] = []
    pol = spec.get("normalization_policy") or {"mode": "disable", "fallback_when_raw_unusable": True}
    n_ok, n_why, n_caps, n_extra = _policy_check(c, spec) if c.norm is not None else (False, [], [], 0.0)
    if n_ok:
        candidates.append(("normalized", "estimated" if dims == "3d" else "corrected", "moderate" if dims == "3d" else None,
                           "; ".join(n_why), True, n_caps, n_extra))
    raw_method = "raw3d" if dims == "3d" else "raw2d"
    vc, vreason = _raw_view_check(c, spec)
    if vc != "exclude":
        if dims == "3d":
            candidates.append((raw_method, "estimated", "low", "3D quantity from MediaPipe's single-image depth estimate (not observed)", True, [], 0.0))
        else:
            candidates.append((raw_method, "measured", vc, vreason, True, [], 0.0))
    if c.norm is not None and not n_ok:
        fb = bool(pol.get("fallback_when_raw_unusable", False)) and vc == "exclude"
        candidates.append(("normalized", "estimated", "low",
                           f"fallback: frontalised landmarks used outside validated conditions ({'; '.join(n_why)})", fb, [], 0.0))
    if not any(cand[4] for cand in candidates):
        if c.norm is not None and vc == "exclude":
            return nm([vreason, "normalised value not usable for this measurement: " + "; ".join(n_why)])
        return nm([vreason] if vreason else ["no suitable landmark frame for this view"])

    chosen = None
    errors: list[str] = []
    for method, status, cap, why, primary_ok, xcaps, xsd in candidates:
        try:
            Fm, Fs, scale = _make_frames(c, spec, method)
            if abs_req and scale is None:
                raise defs.ScaleUnavailable(c.scale_note or "absolute scale unavailable")
            val, sd, s = _evaluate(spec, Fm, Fs)
        except (defs.ScaleUnavailable, defs.NotAvailable, LandmarkUnavailable, KeyError, ValueError, FloatingPointError) as e:
            errors.append(f"{method}: {e}")
            per_input.append({"input_id": c.input_id, "value": None, "sd": None, "method": {"raw2d": "raw2d", "raw3d": "3d", "normalized": "normalized"}[method],
                              "weight": 0.0, "excluded_reason": str(e)})
            continue
        entry = {"input_id": c.input_id, "value": val, "sd": sd, "method": {"raw2d": "raw2d", "raw3d": "3d", "normalized": "normalized"}[method],
                 "weight": 0.0, "excluded_reason": None}
        per_input.append(entry)
        if abs_req and scale is not None and scale.get("withheld"):
            entry["excluded_reason"] = ("absolute scale withheld: iris metric scale disabled by engine validation v1 "
                                        "(gate false positives, MediaPipe iris +6 % bias) - value shown for transparency only")
            errors.append(entry["excluded_reason"])
            continue
        if chosen is None and primary_ok:
            chosen = (method, status, cap, why, val, sd, s, scale, Fm, entry, xcaps, xsd)
        elif chosen is None and not primary_ok:
            entry["excluded_reason"] = why
        else:
            entry["excluded_reason"] = "secondary method (not used for the reported value)" + (
                f": {why}" if method == "normalized" and not primary_ok else "")
    if chosen is None:
        if vc == "exclude" and vreason:
            errors.insert(0, vreason)
        return nm(errors or ["not computable"])
    method, status, cap, why, val, sd, s, scale, Fm, entry, xcaps, xsd = chosen
    entry["weight"] = 1.0
    if cap:
        caps.append((cap, why))
    elif why:
        reasons.append(why)
    caps.extend(xcaps)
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
    if xsd:
        esd = abs(val) * (-xsd) / 100.0 if xsd < 0 else xsd
        sd_total = math.hypot(sd_total or 0.0, esd)
        comps.append(f"selfie-distance normalisation tail: +{esd:.3g} {spec['unit']} (held-out p90 / 1.645)")
    if c.sd_inflation_note and sd is not None:
        comps.append(c.sd_inflation_note)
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
    geom = measurement_geometry(spec, c.F_draw, c.input_id) if c.F_draw is not None else None
    return MeasurementResult(id=mid, name=spec["name"], region=spec["region"], value=val, unit=spec["unit"], sd=sd_total,
                             ci95=ci, status=status, reliability=reliability, reasons=reasons, per_input=per_input,
                             role=spec.get("role", "descriptive"), geometry=geom)


def compute_all(img, face, pose=None, normalized=None, quality_report=None, options: Optional[dict] = None,
                measure_ids: Optional[Iterable[str]] = None) -> list[MeasurementResult]:
    """Compute every registry measurement for one face observation (graceful with pose/normalized/quality None)."""
    if face is None or _get(face, "landmarks") is None:
        specs = measurement_specs()
        return annotate_attenuation([MeasurementResult(id=s["id"], name=s["name"], region=s["region"], value=None,
                                                       unit=s["unit"], sd=None, ci95=None, status="not_measurable",
                                                       reliability="unavailable", reasons=["no face landmarks"],
                                                       per_input=[], role=s.get("role", "descriptive"))
                                     for s in specs])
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
    annotate_attenuation(out)   # validation v2 landmark gain: attenuated / attenuation (+ role for not_graded)
    return out


def result_to_dict(r: MeasurementResult, spec: Optional[dict] = None) -> dict:
    """Serialise to the analysis-result JSON shape (docs/ARCHITECTURE.md section 4); reference/interpretation are
    left for the methodology layer (reference carries population-specific norms only when the caller selects them)."""
    d = {"id": r.id, "name": r.name, "region": r.region, "value": r.value, "unit": r.unit, "sd": r.sd,
         "ci95": list(r.ci95) if r.ci95 else None, "status": r.status, "reliability": r.reliability,
         "reasons": list(r.reasons), "per_input": list(r.per_input), "role": r.role,
         "reference": None, "percentile_claim": None, "interpretation": None, "manual_override": r.manual_override,
         "geometry": getattr(r, "geometry", None), "attenuated": bool(getattr(r, "attenuated", False)),
         "attenuation": getattr(r, "attenuation", None)}
    return d
