"""Manual landmark overrides -> recomputed measurements (JSON-RPC ``recompute``, docs/ARCHITECTURE.md section 5).

    recompute(analysis_dir, landmark_overrides) -> updated result dict
        landmark_overrides = {input_id: {landmark_index (int or str, 0..477): [x, y]}}   (original-image px)

Each call is relative to the ORIGINAL analysis (``result.json``, never modified): send the complete set of overrides.

Procedure (no detection is re-run):
  1. load ``result.json`` and, per overridden input, ``inputs/<input_id>_geometry.npz`` (TTA landmark samples,
     visibility, camera R/t/f, frontalised landmarks); validate the overrides (known input with landmarks, not a
     lateral/profile view, index 0..477, finite numeric x/y inside the image) - invalid requests raise
     :class:`OverrideError` (an InputError; code ``invalid_landmark_override``) listing every problem;
  2. apply the overrides to the stored landmarks and to every stored sample. A manual point gets the manual position
     plus a small fixed spread: SD = max(MANUAL_SD_MIN_PX, MANUAL_SD_FRAC_IOD x inter-ocular distance). This is an
     ASSUMED manual-placement precision (not measured); it is not TTA-calibrated, so it is never SD-inflated;
  3. rebuild the per-input state (pose/camera and quality from result.json; frontalised landmarks re-derived from
     the stored camera fit with the same back-projection as geometry.normalize - only after checking that the stored
     frontalisation is reproduced exactly; otherwise the frontalised path is dropped and said so);
  4. compute every measurement twice from that rebuilt state - with the original landmarks (baseline) and with the
     overrides. A measurement is "changed" when its construction uses an overridden landmark
     (:func:`measurement_dependencies`) or when its status/reliability differs from the baseline or its value/SD by more
     than INDIRECT_FRAC_SD x its SD (indirect dependencies: roll alignment, normalisation origin, iris scale). Changed measurements get the new result, ``manual_override:
     true`` and ``original`` (the previous value from result.json); all others keep their original result.
     Measurements whose reported value comes from a true-profile silhouette are kept (landmarks are not used);
  5. re-fuse changed measurements across inputs (aesthetica.fusion) when several inputs contributed;
  6. re-run aesthetics.assess / guidance.generate / recommend.generate on the updated measurement set. The image-model
     features are not stored with an analysis (privacy): they are recomputed from the original photo when it is
     present at ``analysis_dir/inputs/<source_name>``; otherwise a previous appearance-model assessment is reused
     unchanged (its score does not depend on the measurements) and only the measurement-driven parts are updated;
  7. write ``result_manual.json`` and ``overrides.json`` next to ``result.json`` and return the updated result.
"""
from __future__ import annotations

import copy
import datetime as _dt
import json
import math
import os
from numbers import Real
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Optional

import numpy as np

from ..errors import InputError
from ..types import FaceObservation, NormalizedFace
from . import topology as topo
from .attenuation import annotate_attenuation
from .compute import compute_all, result_to_dict
from .landmarks import load_landmark_map
from .registry import measurement_specs

MANUAL_SD_FRAC_IOD = 0.005      # ASSUMED manual placement precision: 0.5 % of the inter-ocular distance (not measured)
MANUAL_SD_MIN_PX = 0.5
DEFAULT_K = 8                   # samples rebuilt from landmark_sd when the TTA samples were not stored
PROFILE_METHOD = "profile_silhouette"
_REL_TOL = 1e-7
INDIRECT_FRAC_SD = 0.05         # indirect effects (roll alignment, normalisation origin) below 5 % of the SD are ignored


class OverrideError(InputError):
    """Invalid ``recompute`` request (missing analysis, bad landmark overrides)."""
    code = "invalid_landmark_override"


# ------------------------------------------------------------------------------------------------ dependencies
def measurement_dependencies(spec: dict, landmarks=None, lmap: Optional[dict] = None) -> set:
    """MediaPipe landmark indices a measurement's construction actually uses: the formula is evaluated once on
    ``landmarks`` ((478,3) image px; default a synthetic canonical face) and every anatomical landmark it reads
    (FaceFrame.accessed, incl. data-dependent constructions such as extreme / widest pair / contour) is expanded to
    its MediaPipe indices; plus the fixed index sets formulas use directly (bilateral/midline sets, face-oval
    levels, shape subsets) and, for absolute values, the iris-scale landmarks. Indirect effects (roll alignment,
    normalisation origin) are detected numerically by :func:`recompute`."""
    from . import defs
    from .compute import _frame_kind
    from .landmarks import FaceFrame
    lmap = lmap if lmap is not None else load_landmark_map()
    L = np.asarray(landmarks, dtype=np.float64) if landmarks is not None else _canonical_face()
    fn = spec.get("compute")
    p = spec.get("compute_params") or {}
    idx: set = set()
    F = FaceFrame(L, kind=_frame_kind(spec, "image"), mm_per_unit=1.0, lmap=lmap)
    try:
        getattr(defs, fn)(F, **p)
    except Exception:  # noqa: BLE001 - not evaluable here (e.g. needs a quality metric): landmarks read so far count
        pass
    for lid in list(F.accessed) + list(spec.get("anatomical_landmarks") or []):
        idx.update(int(i) for i in F.indices_for(lid))
    if fn in ("midline_offset", "hemiface_width_asymmetry", "axis_deviation_deg"):
        r = topo.BILATERAL_RIGHT_ALL
        idx.update(int(i) for i in r)
        idx.update(int(topo.SYMMETRY_PERM[i]) for i in r)
    if fn == "procrustes_asymmetry":
        from .defs import REGION_SUBSETS
        sub = p.get("subset", "all")
        r = list(REGION_SUBSETS[sub]) if sub in REGION_SUBSETS else list(topo.BILATERAL_RIGHT_ALL)
        idx.update(int(i) for i in r)
        idx.update(int(topo.SYMMETRY_PERM[i]) for i in r)
    if fn == "face_width_level":
        right = [21, 162, 127, 234, 93, 132, 58, 172]
        idx.update(right)
        idx.update(int(topo.SYMMETRY_PERM[i]) for i in right)
    if fn == "shape_distance_from_reference":
        from .defs import STABLE_SHAPE_SUBSET
        idx.update(int(i) for i in STABLE_SHAPE_SUBSET)
    if idx and (spec.get("absolute_scale_required") or spec.get("unit") == "mm"):
        idx.update([469, 471, 474, 476, 33, 133, 159, 145, 263, 362, 386, 374])   # iris scale + eye-open gate
    return idx


def _canonical_face(scale: float = 20.0) -> np.ndarray:
    """Mirror-symmetric 478x3 face in image-like axes (MediaPipe canonical mesh + synthetic irises)."""
    V = np.load(Path(__file__).with_name("data") / "mediapipe_canonical_face_468.npy")
    L = np.zeros((topo.N_LANDMARKS, 3))
    L[:468] = np.stack([V[:, 0], -V[:, 1], -V[:, 2]], axis=1) * scale
    for centre, ring, eye in ((468, (469, 470, 471, 472), (33, 133, 159, 145)),
                              (473, (476, 475, 474, 477), (263, 362, 386, 374))):
        c = L[list(eye)].mean(axis=0)
        s = 1.0 if centre == 468 else -1.0
        L[centre] = c
        for j, d in zip(ring, ([s, 0, 0], [0, -1, 0], [-s, 0, 0], [0, 1, 0])):
            L[j] = c + 0.55 * scale * np.asarray(d, float)
    L[:, 0] += 500.0
    L[:, 1] += 600.0
    return L


# ------------------------------------------------------------------------------------------------ validation
def _is_num(v) -> bool:
    return isinstance(v, Real) and not isinstance(v, bool)


MAX_PROBLEMS_REPORTED = 20      # adversarial audit v2 (V2-04): 1e5 bad keys produced a 15 MB error message
MAX_DISPLACEMENT_IOD = 1.0      # a "correction" further than one eye spacing from the detection is not a correction
_LR_PAIRS = ((33, 263), (133, 362), (61, 291), (234, 454))      # subject's right (image left) -> left
_VERTICAL_CHAIN = ((10,), (105, 334), (33, 133, 263, 362), (1,), (13,), (152,))   # top -> bottom of the face


def _face_axes(L: np.ndarray):
    r = 0.5 * (L[33, :2] + L[133, :2])
    l = 0.5 * (L[263, :2] + L[362, :2])
    d = l - r
    n = float(np.linalg.norm(d))
    if not math.isfinite(n) or n < 1e-6:
        return None
    u = d / n
    return u, np.array([-u[1], u[0]]), n


def _plausibility_problems(iid: str, L0: np.ndarray, pts: dict) -> list[str]:
    """V2-03: absurd overrides (all points collapsed, eyes swapped left/right, chin above the eyes) were accepted
    and reported as 'measured' values. Reject overrides that break the face's own left/right and top-to-bottom order
    (only relations that hold in the detected landmarks are enforced), collapse or explode the eye spacing, or move a
    point further than MAX_DISPLACEMENT_IOD eye spacings from its detected position."""
    L1 = L0.copy()
    for i, (x, y) in pts.items():
        L1[i, 0], L1[i, 1] = x, y
    a0, a1 = _face_axes(L0), _face_axes(L1)
    if a0 is None:
        return []
    out = []
    if a1 is None or not (0.5 <= a1[2] / a0[2] <= 2.0):
        out.append(f"input '{iid}': the overrides change the eye spacing from {a0[2]:.0f} px to "
                   f"{0.0 if a1 is None else a1[2]:.0f} px (allowed 0.5x-2x) - collapsed or implausible landmarks")
        return out
    far = [i for i in pts if np.linalg.norm(L1[i, :2] - L0[i, :2]) > MAX_DISPLACEMENT_IOD * a0[2]]
    if far:
        out.append(f"input '{iid}': landmark(s) {', '.join(map(str, sorted(far)[:10]))} moved more than "
                   f"{MAX_DISPLACEMENT_IOD:g}x the eye spacing from the detected position - re-take the photo instead")
    for a, b in _LR_PAIRS:
        if (L0[b, :2] - L0[a, :2]) @ a0[0] > 0 and not ((L1[b, :2] - L1[a, :2]) @ a1[0] > 0):
            out.append(f"input '{iid}': landmarks {a} and {b} would swap the face's left and right side")
    lv0 = [float(np.mean([L0[i, :2] @ a0[1] for i in g])) for g in _VERTICAL_CHAIN]
    lv1 = [float(np.mean([L1[i, :2] @ a1[1] for i in g])) for g in _VERTICAL_CHAIN]
    for k in range(len(_VERTICAL_CHAIN) - 1):
        if lv0[k] < lv0[k + 1] and not lv1[k] < lv1[k + 1]:
            out.append(f"input '{iid}': landmarks {_VERTICAL_CHAIN[k]} would no longer be above "
                       f"{_VERTICAL_CHAIN[k + 1]} (forehead > brows > eyes > nose > lip > chin order)")
    return out


def _excluded_inputs(result: dict) -> dict:
    ex = {}
    for e in ((result.get("same_subject_check") or {}).get("excluded") or []):
        if isinstance(e, dict) and e.get("input_id") is not None:
            ex[e["input_id"]] = e.get("reason") or "excluded by the same-subject check"
    for e in result.get("inputs") or []:
        if "separate_analysis" in (e.get("used_for") or []):
            ex.setdefault(e.get("input_id"), "analysed separately (the inputs appear to show different people)")
    return ex


def _raise_problems(problems: list) -> None:
    shown = problems[:MAX_PROBLEMS_REPORTED]
    more = len(problems) - len(shown)
    raise OverrideError("invalid landmark overrides: " + "; ".join(shown) + (f"; ... and {more} more" if more else ""),
                        details={"problems": shown, "n_problems": len(problems)})


def _validate(result: dict, overrides: Any) -> dict:
    if not isinstance(overrides, dict) or not overrides:
        raise OverrideError("landmark_overrides must be a non-empty object {input_id: {landmark_index: [x, y]}}")
    inputs = {e.get("input_id"): e for e in result.get("inputs") or []}
    excluded = _excluded_inputs(result)
    problems: list[str] = []
    clean: dict = {}
    for iid, pts in overrides.items():
        e = inputs.get(iid)
        if e is None:
            problems.append(f"unknown input_id '{str(iid)[:40]}' (known: {', '.join(map(str, inputs)) or 'none'})")
            continue
        if iid in excluded:   # V2-02: never let corrections pull an excluded (other-person) input back in
            problems.append(f"input '{iid}' is not part of this analysis' combined result ({excluded[iid]}); "
                            "landmark corrections cannot be applied to it")
            continue
        if isinstance(pts, dict) and len(pts) > topo.N_LANDMARKS:
            problems.append(f"input '{iid}': {len(pts)} overrides given, at most {topo.N_LANDMARKS} landmarks exist")
            continue
        if e.get("landmarks") is None:
            problems.append(f"input '{iid}' has no stored landmarks (no face was analysed in it)")
            continue
        if e.get("view") == "profile" or ((e.get("profile") or {}).get("used")):
            problems.append(f"input '{iid}' is a lateral/profile view: its measurements come from the silhouette, "
                            "landmark overrides do not apply")
            continue
        if not isinstance(pts, dict) or not pts:
            problems.append(f"input '{iid}': overrides must be a non-empty object {{landmark_index: [x, y]}}")
            continue
        W, H = e.get("width"), e.get("height")
        out: dict = {}
        for k, xy in pts.items():
            ks = str(k).strip()
            if isinstance(k, bool) or not (isinstance(k, int) or (ks.isdigit() and str(int(ks)) == ks)):
                problems.append(f"input '{iid}': landmark index '{k}' is not a non-negative integer")
                continue
            i = int(ks)
            if not 0 <= i < topo.N_LANDMARKS:
                problems.append(f"input '{iid}': landmark index {i} outside 0..{topo.N_LANDMARKS - 1}")
                continue
            if i in out:
                problems.append(f"input '{iid}': landmark index {i} given more than once")
                continue
            if not isinstance(xy, (list, tuple)) or len(xy) != 2 or not all(_is_num(v) for v in xy):
                problems.append(f"input '{iid}' landmark {i}: expected [x, y] with two numbers")
                continue
            try:
                x, y = float(xy[0]), float(xy[1])
            except OverflowError:          # V2-04: a 400-digit JSON integer raised OverflowError (-32603)
                x = y = float("inf")
            if not (math.isfinite(x) and math.isfinite(y)):
                problems.append(f"input '{iid}' landmark {i}: coordinates must be finite")
                continue
            if W is None or H is None:
                problems.append(f"input '{iid}': image size unknown - cannot check the override bounds")
                continue
            if not (0.0 <= x <= float(W) and 0.0 <= y <= float(H)):
                problems.append(f"input '{iid}' landmark {i}: ({x:g}, {y:g}) is outside the image (0..{W} x 0..{H} px)")
                continue
            out[i] = (x, y)
        if out:
            L0 = np.asarray(e["landmarks"], dtype=np.float64)
            if L0.ndim == 2 and L0.shape[0] >= topo.N_LANDMARKS and L0.shape[1] >= 2 and np.isfinite(L0[:, :2]).all():
                bad = _plausibility_problems(iid, L0, out)
                if bad:
                    problems += bad
                    continue
            clean[iid] = out
    if problems:
        _raise_problems(problems)
    return clean


# ------------------------------------------------------------------------------------------------ state rebuild
def _iod(L: np.ndarray) -> float:
    r = 0.5 * (L[33, :2] + L[133, :2])
    l = 0.5 * (L[263, :2] + L[362, :2])
    return float(np.linalg.norm(l - r))


def _load_npz(adir: Path, result: dict, iid: str) -> dict:
    cands = [adir / a["path"] for a in ((result.get("artifacts") or {}).get("geometry") or [])
             if isinstance(a, dict) and a.get("input_id") == iid and a.get("path")]
    cands.append(adir / "inputs" / f"{iid}_geometry.npz")
    root = adir.resolve()
    for p in cands:
        try:
            p = p.resolve()
            if p.is_file() and root in p.parents:
                with np.load(p, allow_pickle=False) as z:
                    return {k: z[k] for k in z.files}
        except (OSError, ValueError):
            continue
    return {}


def _faces(e: dict, g: dict, ov: dict, seed: int = 0) -> tuple[FaceObservation, FaceObservation, list[str], float]:
    """(baseline face, overridden face, notes, manual SD px) rebuilt from the stored state."""
    notes: list[str] = []
    L0 = np.asarray(g["landmarks"] if g.get("landmarks") is not None else e["landmarks"], dtype=np.float64)
    S = g.get("landmark_samples")
    if S is not None and np.ndim(S) == 3 and len(S) >= 2:
        S0 = np.asarray(S, dtype=np.float64)
    else:   # TTA samples not stored: rebuild a spread from the stored per-landmark SD (independent axes)
        sd = g.get("landmark_sd") if g.get("landmark_sd") is not None else e.get("landmark_sd")
        sd = np.asarray(sd if sd is not None else np.full((topo.N_LANDMARKS, 2), np.nan), dtype=np.float64)
        S0 = np.repeat(L0[None], DEFAULT_K, axis=0)
        if sd.shape == (L0.shape[0], 2) and np.isfinite(sd).any():
            S0[:, :, :2] += np.random.default_rng(seed).normal(size=(DEFAULT_K, L0.shape[0], 2)) * np.nan_to_num(sd)[None]
            notes.append("landmark samples rebuilt from the stored per-landmark SD (TTA samples not stored)")
        else:
            S0 = L0[None].copy()
    msd = max(MANUAL_SD_MIN_PX, MANUAL_SD_FRAC_IOD * _iod(L0))
    L1, S1 = L0.copy(), S0.copy()
    rng = np.random.default_rng(seed + 1)
    for i, (x, y) in sorted(ov.items()):
        L1[i, 0], L1[i, 1] = x, y          # depth (z) of a manual point: unchanged (not observable in 2D)
        d = rng.normal(0.0, msd, (len(S1), 2))
        if len(S1) > 1:
            d -= d.mean(axis=0)            # sample mean exactly at the manual position
        S1[:, i, 0], S1[:, i, 1] = x + d[:, 0], y + d[:, 1]
    vis0 = g.get("visibility") if g.get("visibility") is not None else e.get("visibility")
    vis0 = np.asarray(vis0 if vis0 is not None else np.ones(L0.shape[0]), dtype=np.float64)
    vis1 = vis0.copy()
    vis1[sorted(ov)] = 1.0                 # the user placed (i.e. saw) these landmarks
    bs = dict(((e.get("expression") or {}).get("blendshapes_top") or {}))
    # stored samples/SD are the core's per-region inflated ones (detect_faces default, VAL-v1 section 6)
    infl = {"applied_to_samples": True, "source": "stored analysis (detect_faces default inflation)"}
    common = dict(input_id=e["input_id"], face_index=0, n_faces_in_image=int(e.get("n_faces") or 1),
                  bbox=tuple(e.get("bbox") or (0, 0, 0, 0)), landmark_sd=np.full((L0.shape[0], 2), np.nan),
                  blendshapes=bs, mp_transform=None)
    f0 = FaceObservation(landmarks=L0, landmark_samples=S0, visibility=vis0,
                         meta={"landmark_sd_inflation": infl, "iod_px": _iod(L0)}, **common)
    f1 = FaceObservation(landmarks=L1, landmark_samples=S1, visibility=vis1,
                         meta={"landmark_sd_inflation": infl, "iod_px": _iod(L1), "manual_landmark_indices": sorted(ov),
                               "manual_sd_px": msd}, **common)
    notes.append(f"{len(ov)} landmark(s) placed manually (assumed placement SD {msd:.2f} px)")
    return f0, f1, notes, msd


def _pose(e: dict) -> Optional[dict]:
    p = e.get("pose")
    if not p:
        return None
    cam = e.get("camera") or {}
    meta = {k: v for k, v in (("exif_trusted", cam.get("exif_trusted")), ("iris_scale", cam.get("iris_scale")),
                              ("view_yaw", p.get("view_yaw")), ("lateral", p.get("lateral")),
                              ("frontal_measurements_allowed", p.get("frontal_measurements_allowed")))
            if v is not None}
    return {"yaw": float(p.get("yaw") or 0.0), "pitch": float(p.get("pitch") or 0.0), "roll": float(p.get("roll") or 0.0),
            "view_class": p.get("view_class"), "f35_source": cam.get("f35_source") or "",
            "distance_m": dict(cam.get("distance_m") or {}), "meta": meta}


def _quality(e: dict) -> dict:
    q = e.get("quality") or {}
    flags = (e.get("camera") or {}).get("flags") or []
    issues = [i for i in (q.get("issues") or []) if i not in flags]   # camera flags were appended for the summary only
    return {"issues": issues, "metrics": q.get("metrics") or {}, "region_reliability": e.get("region_reliability") or {}}


def _normalized(e: dict, g: dict, f0: FaceObservation, f1: FaceObservation, ov: dict
                ) -> tuple[Optional[NormalizedFace], Optional[NormalizedFace], str]:
    """Frontalised landmarks (baseline, overridden) re-derived with geometry.normalize's back-projection from the
    stored camera fit; only when the stored frontalisation is reproduced exactly."""
    pj = e.get("pose") or {}
    if not pj:
        return None, None, "no camera pose stored: raw-image methods only"
    if pj.get("frontal_measurements_allowed") is False:
        return None, None, "oblique view band: no frontalised landmarks (as in the original analysis)"
    need = ("R", "t", "f_px", "cx", "cy", "normalized")
    if any(g.get(k) is None for k in need):
        return None, None, "frontalised landmarks / camera fit not stored: raw-image methods only"
    try:
        from ..geometry.normalize import _frame, backproject, validated_envelope
        from ..geometry.pose import shape_points
        from ..geometry.shape import eye_centres, ipd_proxy
        cam = e.get("camera") or {}
        shape = cam.get("shape_model") or "canonical"
        Xm = shape_points(f0, shape)        # model of the original fit (the pose is not refitted)
        R, t = np.asarray(g["R"], float), np.asarray(g["t"], float).ravel()
        f, cx, cy = float(g["f_px"]), float(g["cx"]), float(g["cy"])
        dist = cam.get("distance_m") or {}
        k_scale = dist.get("scale_factor_vs_canonical")
        iris_used = bool(dist.get("iris_used", str(dist.get("method", "")).startswith("iris")))
        scale = float(k_scale) if (iris_used and k_scale) else None
        stored = np.asarray(g["normalized"], float)
        main0 = _frame(backproject(f0.landmarks, f, cx, cy, R, t, Xm), scale)
        tol = 1e-6 * max(1.0, float(np.nanmax(np.abs(stored))))
        if main0.shape != stored.shape or not np.all(np.abs(main0 - stored) <= tol):
            return None, None, "stored frontalisation not reproducible from the stored camera fit: raw-image methods only"
        Xh1 = backproject(f1.landmarks, f, cx, cy, R, t, Xm)
        main1 = _frame(Xh1, scale)
        r, l = eye_centres(Xh1)
        origin = (r + l) / 2.0
        fac = scale if scale is not None else 1.0 / (ipd_proxy(Xh1) + 1e-12)
        ns = g.get("normalized_samples")
        ns = np.asarray(ns, float) if ns is not None and np.ndim(ns) == 3 else main0[None]
        ns1 = ns + (main1 - main0)[None]
        idx = sorted(ov)
        for k in range(len(ns1)):   # manual points: their manual spread propagated through the stored camera fit
            Xk = backproject(f1.landmark_samples[k % len(f1.landmark_samples)], f, cx, cy, R, t, Xm)
            ns1[k, idx] = (Xk[idx] - origin) * fac
        env = validated_envelope(SimpleNamespace(yaw=float(pj.get("yaw") or 0.0),
                                                 distance_m=dict(cam.get("distance_m") or {}), meta=_pose(e)["meta"]))
        meta = {"samples_inflated": True, "scale_validated": False, "validated_envelope": env,
                "rebuilt_by": "measure.recompute (stored camera fit; pose not refitted)"}
        units = "mm" if scale is not None else "ipd"
        method = "persp_backproject_v1/model"
        n0 = NormalizedFace(landmarks_frontal=main0, samples=ns, scale_known=scale is not None, units=units,
                            method=method, validated=False, meta=dict(meta))
        n1 = NormalizedFace(landmarks_frontal=main1, samples=ns1, scale_known=scale is not None, units=units,
                            method=method, validated=False, meta=dict(meta))
        return n0, n1, "frontalised landmarks re-derived from the stored camera fit (pose not refitted)"
    except Exception as ex:  # noqa: BLE001
        return None, None, f"frontalisation not rebuilt ({type(ex).__name__}): raw-image methods only"


def _differs(a, b, frac_sd: float = INDIRECT_FRAC_SD) -> bool:
    """Material difference between two results of one measurement: status/reliability, availability, or a value/SD
    change larger than ``frac_sd`` x the measurement SD (relative 1e-4 when no SD) - used for indirect effects."""
    if (a.status, a.reliability) != (b.status, b.reliability):
        return True
    sd = a.sd if (a.sd is not None and np.isfinite(a.sd) and a.sd > 0) else None
    for x, y in ((a.value, b.value), (a.sd, b.sd)):
        if (x is None) != (y is None):
            return True
        if x is None:
            continue
        tol = frac_sd * sd if sd is not None else 1e-4 * max(1.0, abs(float(x)))
        if abs(float(x) - float(y)) > max(tol, _REL_TOL * max(1.0, abs(float(x)))):
            return True
    return False


def _profile_preferred(m: dict) -> bool:
    return any(isinstance(p, dict) and p.get("method") == PROFILE_METHOD and (p.get("weight") or 0) > 0
               for p in m.get("per_input") or [])


def _entry_result(m: dict, entry: dict):
    """Per-input result rebuilt from a fused measurement's per_input entry (inputs that were not overridden)."""
    from ..types import MeasurementResult
    v = entry.get("value")
    ok = v is not None and entry.get("status") not in (None, "not_measurable")
    pi = dict({k: entry.get(k) for k in ("input_id", "value", "sd", "method")}, weight=1.0, excluded_reason=None)
    return MeasurementResult(id=m["id"], name=m.get("name", m["id"]), region=m.get("region", "overall"),
                             value=v if ok else None, unit=m.get("unit", ""), sd=entry.get("sd") if ok else None, ci95=None,
                             status=entry.get("status") if ok else "not_measurable",
                             reliability=(entry.get("reliability") or "low") if ok else "unavailable",
                             reasons=[] if ok else [str(entry.get("excluded_reason") or "not measurable")],
                             per_input=[pi] if ok else [], role=m.get("role", "descriptive"))


# ------------------------------------------------------------------------------------------------ main
def recompute(analysis_dir: str, landmark_overrides: dict) -> dict:
    """Apply manual landmark overrides to a saved analysis and write ``result_manual.json`` (see module doc)."""
    if not isinstance(analysis_dir, (str, os.PathLike)) or not str(analysis_dir):
        raise OverrideError("analysis_dir must be a directory path", code="not_found")
    adir = Path(analysis_dir)
    if adir.is_file() and adir.name == "result.json":
        adir = adir.parent
    rpath = adir / "result.json"
    if not rpath.is_file():
        raise OverrideError(f"no result.json in '{analysis_dir}'", code="not_found")
    try:
        original = json.loads(rpath.read_text(encoding="utf-8"))
    except (OSError, ValueError) as ex:
        raise OverrideError(f"result.json unreadable ({type(ex).__name__})", code="corrupted")
    ov = _validate(original, landmark_overrides)
    res = copy.deepcopy(original)
    inputs = {e["input_id"]: e for e in res.get("inputs") or []}
    specs = {s["id"]: s for s in measurement_specs()}
    lmap = load_landmark_map()
    meas = list(res.get("measurements") or [])
    by_id = {m.get("id"): k for k, m in enumerate(meas)}
    limitations: list[str] = []
    diag: dict = {}

    # ---- 1. per overridden input: baseline + overridden recomputation from the stored state
    new_per_input: dict[str, dict] = {}
    changed: set = set()
    for iid, pts in ov.items():
        e = inputs[iid]
        g = _load_npz(adir, original, iid)
        f0, f1, notes, msd = _faces(e, g, pts)
        n0, n1, nnote = _normalized(e, g, f0, f1, pts)
        pose, qual = _pose(e), _quality(e)
        img = SimpleNamespace(input_id=iid, width=e.get("width"), height=e.get("height"))
        ids = [mid for mid in by_id if mid in specs and specs[mid].get("compute") != "profile_silhouette_only"]
        base = {r.id: r for r in compute_all(img, f0, pose, n0, qual, measure_ids=ids)} if ids else {}
        new = {r.id: r for r in compute_all(img, f1, pose, n1, qual, measure_ids=ids)} if ids else {}
        direct = {mid for mid in ids if measurement_dependencies(specs[mid], f1.landmarks, lmap) & set(pts)}
        numeric = {mid for mid in ids if mid in base and mid in new and _differs(base[mid], new[mid])}
        mine = {mid for mid in (direct | numeric) if mid in new and not _profile_preferred(meas[by_id[mid]])}
        skipped = sorted(mid for mid in (direct | numeric) if mid in by_id and _profile_preferred(meas[by_id[mid]]))
        if skipped:
            limitations.append(f"{iid}: {', '.join(skipped)} keep their true-profile (silhouette) value - landmark "
                               "overrides on the frontal photo do not change it")
        # reproduction check of the original single-input results (diagnostic for the rebuilt state)
        rep, n_status = [], 0
        for mid, r in base.items():
            m = meas[by_id[mid]]
            n_status += int((r.status, r.reliability) != (m.get("status"), m.get("reliability")))
            pi = [p for p in m.get("per_input") or [] if isinstance(p, dict) and p.get("input_id") == iid]
            if pi and len(m.get("per_input") or []) == len(pi) and m.get("value") is not None and r.value is not None:
                rep.append(abs(float(r.value) - float(m["value"])) / max(1e-9, abs(float(m["value"]))))
        diag[iid] = {"n_overridden": len(pts), "manual_sd_px": round(msd, 3), "normalized": nnote,
                     "n_direct_dependents": len(direct & mine), "n_indirect_dependents": len(mine - direct),
                     "baseline_reproduction": {"n_compared": len(rep),
                                               "n_rel_diff_over_1e-6": int(sum(x > 1e-6 for x in rep)),
                                               "n_status_or_reliability_differs": n_status,
                                               "max_rel_diff": float(max(rep)) if rep else None}}
        for mid in mine:
            r = new[mid]
            r.reasons = list(r.reasons) + notes + ([] if "re-derived" in nnote else [nnote])
            if mid not in direct:
                r.reasons.append("indirectly affected by the manual landmark(s) (alignment / normalisation / scale)")
        new_per_input[iid] = {mid: new[mid] for mid in mine}
        changed |= mine
        # inputs_summary for the downstream stages
        L = np.asarray(e["landmarks"], dtype=float)
        sd = np.asarray(e["landmark_sd"], dtype=float) if e.get("landmark_sd") is not None else None
        for i, (x, y) in pts.items():
            L[i, 0], L[i, 1] = x, y
            if sd is not None and sd.shape == (L.shape[0], 2):
                sd[i] = msd
        e["landmarks"] = L.tolist()
        if sd is not None:
            e["landmark_sd"] = sd.tolist()
        if e.get("visibility") is not None:
            v = np.asarray(e["visibility"], dtype=float)
            v[sorted(pts)] = 1.0
            e["visibility"] = v.tolist()
        e["manual_landmarks"] = {str(i): [x, y] for i, (x, y) in sorted(pts.items())}
        if not (e.get("expression") or {}).get("blendshapes_top"):
            limitations.append(f"{iid}: no stored blendshapes - expression gating could not be re-applied")

    # ---- 2. fuse (several contributing inputs) or take the overridden input's result
    contrib = {p.get("input_id") for m in meas for p in (m.get("per_input") or [])
               if isinstance(p, dict) and p.get("method") != PROFILE_METHOD and p.get("input_id") is not None}
    final: dict = {}
    if len(contrib) > 1 and changed:
        try:
            from ..fusion import fuse_with_report
            order = list(inputs)
            per_input = []
            for iid in sorted(contrib, key=lambda x: order.index(x) if x in order else len(order)):
                e = inputs.get(iid) or {"input_id": iid, "kind": "reconstruction"}
                ms = []
                for mid in sorted(changed):
                    if iid in new_per_input and mid in new_per_input[iid]:
                        ms.append(new_per_input[iid][mid])
                        continue
                    m = meas[by_id[mid]]
                    ent = [p for p in m.get("per_input") or [] if isinstance(p, dict) and p.get("input_id") == iid
                           and p.get("method") != PROFILE_METHOD]
                    if ent:
                        ms.append(_entry_result(m, max(ent, key=lambda p: p.get("weight") or 0)))
                per_input.append({"input_id": iid, "measurements": ms, "face": None, "pose": _pose(e), "normalized": None,
                                  "quality": None, "kind": e.get("kind", "image"), "summary": e,
                                  "video_id": (e.get("video") or {}).get("video_id"), "timestamp_s": e.get("timestamp_s")})
            fused, _rep = fuse_with_report(per_input)
            final = {m.id: m for m in fused}
        except Exception as ex:  # noqa: BLE001
            limitations.append(f"re-fusion failed ({type(ex).__name__}: {str(ex)[:120]}); values from the overridden "
                               "input only")
    for iid in new_per_input:
        for mid, r in new_per_input[iid].items():
            final.setdefault(mid, r)
    for mid in sorted(changed):
        r = final.get(mid)
        if r is None:
            continue
        d = result_to_dict(r)
        old = meas[by_id[mid]]
        if not d.get("geometry"):   # fusion builds new results: drawing geometry from the overridden input
            gid = (old.get("geometry") or {}).get("input_id")
            src = new_per_input.get(gid, {}).get(mid) if gid else None
            src = src or next((new_per_input[i][mid] for i in new_per_input if mid in new_per_input[i]), None)
            d["geometry"] = (getattr(src, "geometry", None) if src is not None else None) or old.get("geometry")
        for k in ("reference", "percentile_claim", "interpretation"):
            if old.get(k) is not None and d.get(k) is None:
                d[k] = old[k]
        d["original"] = {k: old.get(k) for k in ("value", "sd", "ci95", "status", "reliability", "geometry")}
        d["manual_override"] = True
        meas[by_id[mid]] = d
    annotate_attenuation(meas)   # validation v2 gain flags (fusion rebuilds results without them)
    res["measurements"] = meas
    changed_ids = sorted(mid for mid in changed if mid in final)

    # ---- 3. downstream stages on the updated measurement set
    opts = dict(res.get("options") or {})
    a_opts = {"sex_presentation": opts.get("sex_presentation") or "unspecified",
              "frameworks": list(opts.get("frameworks") or []), "user_prefs": dict(opts.get("user_prefs") or {})}
    summary = res.get("inputs") or []
    if meas:
        _downstream(adir, original, res, summary, a_opts, limitations)
    else:
        limitations.append("the original analysis has no measurements: assessment, guidance and recommendations not re-run")

    # ---- 4. write
    stamp = _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds")
    ov_json = {iid: {str(i): [float(x), float(y)] for i, (x, y) in sorted(p.items())} for iid, p in ov.items()}
    res["manual_overrides"] = {
        "applied_at": stamp, "overrides": ov_json, "changed_measurements": changed_ids,
        "original_result": "result.json",
        "manual_sd_model": (f"max({MANUAL_SD_MIN_PX} px, {MANUAL_SD_FRAC_IOD} x inter-ocular distance) per axis - "
                            "assumed manual placement precision, not measured"),
        "per_input": diag}
    res["limitations"] = list(res.get("limitations") or []) + [
        f"Manual landmark overrides on {', '.join(sorted(ov))}: {len(changed_ids)} measurement(s) recomputed "
        "(flagged manual_override; previous values under 'original'). Detection and the camera fit were not re-run."
    ] + limitations
    res.pop("result_path", None)
    from ..jsonutil import dumps, to_jsonable
    res = to_jsonable(res)
    out = adir / "result_manual.json"
    tmp = out.with_name(out.name + ".tmp")
    tmp.write_text(dumps(res, indent=1), encoding="utf-8")
    os.replace(tmp, out)
    otmp = adir / "overrides.json.tmp"
    otmp.write_text(dumps({"schema_version": "1.0", "analysis_id": res.get("analysis_id"), "created_at": stamp,
                           "coordinates": "original-image pixels", "landmark_overrides": ov_json}, indent=1),
                    encoding="utf-8")
    os.replace(otmp, adir / "overrides.json")
    res["result_path"] = str(out)
    return res


def _downstream(adir: Path, original: dict, res: dict, summary: list, a_opts: dict, limitations: list) -> None:
    """aesthetics.assess -> guidance.generate -> recommend.generate (pipeline order) on the updated result."""
    features: dict = {}
    eligible = [e for e in summary if e.get("landmarks") is not None and e.get("view") != "profile"
                and (e.get("pose") or {}).get("frontal_measurements_allowed", True) is not False]
    for e in eligible:
        name = os.path.basename(str(e.get("source_name") or ""))
        src = adir / "inputs" / name
        if not name or not src.is_file():
            continue
        try:
            from ..aesthetics import input_features
            from ..io import load_image
            img = load_image(str(src), input_id=e["input_id"])
            if (img.width, img.height) != (e.get("width"), e.get("height")):
                limitations.append(f"{e['input_id']}: stored photo size differs from the analysed image - appearance "
                                   "features not recomputed")
                continue
            features[e["input_id"]] = input_features(img, SimpleNamespace(landmarks=np.asarray(e["landmarks"], float)), None)
        except Exception as ex:  # noqa: BLE001
            limitations.append(f"{e['input_id']}: appearance features not recomputed ({type(ex).__name__})")
    prev = original.get("assessment") or {}
    prev_mode = (prev.get("overall") or {}).get("model_mode") or (
        "appearance" if any((c or {}).get("id") == "holistic_appearance" for c in prev.get("components") or []) else None)
    all_feats = bool(eligible) and len(features) == len(eligible)
    try:
        from ..aesthetics import assess
        a_inputs = [dict(e, aesthetic_features=features.get(e.get("input_id"))) for e in summary]
        fresh = assess(res["measurements"], a_inputs, a_opts)
        regions = (fresh.pop("regions", None) or []) if isinstance(fresh, dict) else []
        if prev_mode == "appearance" and not all_feats:
            # the score is the image model, which needs the (unstored) photo: reuse it unchanged
            assessment = copy.deepcopy(prev)
            assessment.setdefault("limitations", []).append(
                "Manual landmark override: the image-model (appearance) assessment was reused from the original "
                "analysis - the original photo is not stored with the analysis (place it at inputs/<file name> to "
                "recompute it). Measurements, regions, guidance and recommendations were recomputed.")
            limitations.append("appearance-model assessment reused from the original analysis (photo not stored)")
        else:
            assessment = fresh
            if features:
                limitations.append("appearance features recomputed from the stored original photo(s) with the manual "
                                   "landmarks")
        res["assessment"], res["regions"] = assessment, regions
        ovl = (res["assessment"] or {}).get("overall") or {}
        if res.get("status") in ("complete", "partial", "qualitative_only") and isinstance(res["assessment"], dict):
            if ovl.get("score") is None:
                res["status"] = "qualitative_only"
            elif res.get("status") == "qualitative_only":
                res["status"] = "complete"
    except Exception as ex:  # noqa: BLE001
        limitations.append(f"assessment not recomputed ({type(ex).__name__}: {str(ex)[:120]}); previous assessment kept")
    try:
        from ..guidance import generate as g_generate
        res["guidance"] = list(g_generate(summary, res["measurements"], res.get("assessment")) or [])
    except Exception as ex:  # noqa: BLE001
        limitations.append(f"guidance not recomputed ({type(ex).__name__}); previous guidance kept")
    try:
        from ..recommend import generate as r_generate
        res["recommendations"] = list(r_generate(res["measurements"], res.get("regions"), res.get("assessment"),
                                                 a_opts) or [])
    except Exception as ex:  # noqa: BLE001
        limitations.append(f"recommendations not recomputed ({type(ex).__name__}); previous recommendations kept")
