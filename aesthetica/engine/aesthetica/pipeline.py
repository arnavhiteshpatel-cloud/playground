"""Analysis orchestrator (docs/ARCHITECTURE.md §4, §8).

    analyze(paths, options, progress_cb, cancel_token) -> dict   # the §4 result JSON (also written to output_dir)

Order: per input  io -> detect -> geometry -> segment -> quality -> measure ;  then  reconstruct (multi-view 3D) ->
fusion -> aesthetics -> guidance -> recommend -> report artefacts. Every input is analysed independently first.
Videos are screened at reduced resolution and only the informative frames chosen by ``aesthetica.video`` become
inputs (each with its selection reason); fusion works at the measurement level (``aesthetica.fusion``) and the
aesthetics stage runs once on the fused measurements (overall ratings are never averaged across inputs).

Graceful degradation: each stage call is wrapped; a module that is missing / raises NotImplementedError is
recorded once as "<stage> unavailable" in ``limitations``; any other exception is recorded with its type and
message (traceback to the stderr log only) and the analysis continues. Input errors (unreadable, corrupted,
no face, face too small, ...) are reported per input with specific reasons. A numeric score is never emitted
when no face was analysed or when ``assessment.overall.withheld_reason`` is set.

Cancellation: ``cancel_token`` may be a ``threading.Event``, any object with ``is_set()``/``cancelled``, or a
zero-argument callable; it is polled between stages and inside TTA-free points; raises
:class:`aesthetica.errors.CancelledError`.
Progress: ``progress_cb(stage, fraction, message)`` with fraction in [0, 1] monotonically increasing.
"""
from __future__ import annotations

import datetime as _dt
import hashlib
import importlib
import logging
import os
import time
import traceback
import uuid
from pathlib import Path
from typing import Any, Callable, Optional

import numpy as np

from . import METHODOLOGY_VERSION, SCHEMA_VERSION, __version__
from .errors import AestheticaError, CancelledError, InputError
from .jsonutil import dumps, to_jsonable

log = logging.getLogger("aesthetica.pipeline")

MIN_IOD_PX = 25.0        # outer-canthal distance below which landmarks are not usable (face ~60 px wide)
LOW_RES_IOD_PX = 60.0    # below this: low-resolution limitation
MULTI_FACE_REL_AREA = 0.25   # a second face larger than this fraction of the primary is reported
AMBIGUOUS_REL_AREA = 0.70    # ... and above this the subject is ambiguous

DEFAULT_OPTIONS = {
    "sex_presentation": "unspecified", "frameworks": [], "user_prefs": {}, "output_dir": None, "tta": 8,
    "max_video_frames": 8, "write_artifacts": True, "shape_model": "canonical", "max_faces": 5,
    "skip_scoring": False, "reconstruct": True,
}

PER_INPUT_STAGES = (("load", 0.05), ("detect", 0.35), ("geometry", 0.15), ("segment", 0.15), ("quality", 0.15),
                    ("measure", 0.15))
GLOBAL_STAGES = (("reconstruct", 0.1), ("fusion", 0.2), ("aesthetics", 0.3), ("guidance", 0.1), ("recommend", 0.15),
                 ("report", 0.15))
PER_INPUT_SHARE = 0.8
VIDEO_SHARE = 0.15       # progress share of video screening (only when a video is among the inputs)


class StageUnavailable(Exception):
    pass


def _is_cancelled(tok) -> bool:
    if tok is None:
        return False
    if callable(getattr(tok, "is_set", None)):
        return bool(tok.is_set())
    if hasattr(tok, "cancelled"):
        c = tok.cancelled
        return bool(c() if callable(c) else c)
    if callable(tok):
        return bool(tok())
    return False


def _resolve(module: str, attr: str) -> Callable:
    try:
        mod = importlib.import_module(f"aesthetica.{module}")
    except ImportError as e:
        raise StageUnavailable(f"aesthetica.{module} not importable ({e})") from e
    fn = getattr(mod, attr, None)
    if fn is None or not callable(fn):
        raise StageUnavailable(f"aesthetica.{module}.{attr} not implemented")
    return fn


def _get(obj, key, default=None):
    if obj is None:
        return default
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


class _Ctx:
    def __init__(self, progress_cb, cancel_token, n_inputs: int):
        self.progress_cb = progress_cb
        self.cancel_token = cancel_token
        self.limitations: list[str] = []
        self.unavailable: set[str] = set()
        self.failed: list[dict] = []
        self.stage_log: list[dict] = []
        self.n_inputs = max(1, n_inputs)
        self._frac = 0.0
        self.pre_share = 0.0     # progress used by video screening before the per-input stages
        self.videos: list = []   # aesthetica.video.VideoAnalysis per screened video

    def check_cancel(self):
        if _is_cancelled(self.cancel_token):
            raise CancelledError("analysis cancelled", "cancelled")

    def limit(self, msg: str):
        if msg not in self.limitations:
            self.limitations.append(msg)

    def progress(self, stage: str, fraction: float, message: str = ""):
        self._frac = max(self._frac, min(1.0, float(fraction)))
        if self.progress_cb:
            try:
                self.progress_cb(stage, self._frac, message)
            except Exception:  # a broken progress sink must never break the analysis
                log.debug("progress callback failed", exc_info=True)

    def per_input_progress(self, i: int, stage: str, message: str = ""):
        acc = 0.0
        for name, w in PER_INPUT_STAGES:
            acc += w
            if name == stage:
                break
        self.progress(stage, self.pre_share + (PER_INPUT_SHARE - self.pre_share) * (i + acc) / self.n_inputs, message)

    def global_progress(self, stage: str, message: str = ""):
        acc = 0.0  # fraction at the *start* of the stage
        for name, w in GLOBAL_STAGES:
            if name == stage:
                break
            acc += w
        self.progress(stage, PER_INPUT_SHARE + (1 - PER_INPUT_SHARE) * acc, message)

    def run(self, stage: str, input_id: Optional[str], module: str, attr: str, *args, **kw):
        """Call aesthetica.<module>.<attr>(*args) with graceful degradation. Returns None on failure."""
        self.check_cancel()
        t0 = time.perf_counter()
        entry = {"stage": stage, "input_id": input_id, "status": "ok"}
        try:
            fn = _resolve(module, attr)
            out = fn(*args, **kw)
            return out
        except CancelledError:
            raise
        except (StageUnavailable, NotImplementedError) as e:
            entry["status"] = "unavailable"
            if stage not in self.unavailable:
                self.unavailable.add(stage)
                self.limit(f"{stage}: module unavailable in this engine build ({e.__class__.__name__}: "
                           f"{str(e)[:160] or 'not implemented'})")
            return None
        except Exception as e:  # noqa: BLE001 - graceful degradation is the contract
            entry["status"] = "failed"
            entry["error"] = f"{type(e).__name__}: {str(e)[:200]}"
            self.failed.append(entry)
            where = f" for {input_id}" if input_id else ""
            self.limit(f"{stage} failed{where} ({type(e).__name__}: {str(e)[:160]})")
            log.error("stage %s failed%s: %s\n%s", stage, where, e, traceback.format_exc())
            return None
        finally:
            entry["seconds"] = round(time.perf_counter() - t0, 4)
            self.stage_log.append(entry)


# ------------------------------------------------------------------------------------------------ inputs
def _video_inputs(p: str, vid: str, k_video: int, n_videos: int, opts: dict, ctx: _Ctx) -> list[dict]:
    """Screen a video and return input records for the selected frames (aesthetica.video); falls back to uniform
    sampling (io.load_video_frames) when the video module is unavailable or fails."""
    from .io import load_video_frames
    lo = ctx.pre_share * k_video / max(1, n_videos)
    hi = ctx.pre_share * (k_video + 1) / max(1, n_videos)
    try:
        vmod = importlib.import_module("aesthetica.video")
        analyze_video = getattr(vmod, "analyze_video")
    except (ImportError, AttributeError) as e:
        analyze_video = None
        ctx.limit(f"video: frame-selection module unavailable ({type(e).__name__}); uniformly sampled frames used")
    if analyze_video is not None:
        try:
            va = analyze_video(p, max_frames=int(opts["max_video_frames"]), video_id=vid,
                               progress=lambda f, m: ctx.progress("video", lo + (hi - lo) * f, f"{vid}: {m}"),
                               cancel=lambda: _is_cancelled(ctx.cancel_token))
            ctx.check_cancel()
            ctx.videos.append(va)
            meta = dict(va.meta)
            meta["decoder"] = "opencv (screening + windowed full-resolution decode)"
            by_final = {getattr(r, "index_final", r.index): r for r in va.selection.selected}
            out = []
            for fr in va.frames:
                r = by_final.get(fr.frame_index)
                out.append({"input_id": fr.input_id, "source_path": p, "img": fr, "error": None, "kind": "video_frame",
                            "video_meta": meta, "video_id": vid,
                            "video_selection": {"reason": r.reason if r else None, "bin": r.bin if r else None,
                                                "quality": r.quality if r else None,
                                                "screened_index": r.index if r else None}})
            if not out:
                ctx.limit(f"{vid} ({os.path.basename(p)}): no usable face found in the screened frames")
                out.append({"input_id": vid, "source_path": p, "img": None, "kind": "video",
                            "error": InputError("no usable face in the video", "no_face", {"path": p})})
            for note in va.selection.notes:
                ctx.limit(f"{vid}: {note}")
            return out
        except InputError:
            raise
        except CancelledError:
            raise
        except Exception as e:  # noqa: BLE001 - degrade to uniform sampling
            ctx.limit(f"video frame selection failed for {vid} ({type(e).__name__}: {str(e)[:120]}); uniformly "
                      "sampled frames used")
            log.error("video selection failed: %s\n%s", e, traceback.format_exc())
    frames, meta = load_video_frames(p, max_frames=int(opts["max_video_frames"]), video_id=vid)
    return [{"input_id": fr.input_id, "source_path": p, "img": fr, "error": None, "kind": "video_frame",
             "video_meta": meta, "video_id": vid} for fr in frames]


def _expand_inputs(paths: list[str], opts: dict, ctx: _Ctx) -> list[dict]:
    """Decode all inputs. Returns records {input_id, source_path, img|None, error|None, kind}."""
    from .io import is_video_path, load_image
    recs = []
    ni = nv = 0
    n_videos = sum(1 for p in paths if is_video_path(p))
    ctx.pre_share = VIDEO_SHARE if n_videos else 0.0
    for p in paths:
        ctx.check_cancel()
        if is_video_path(p):
            vid = f"vid{nv}"
            nv += 1
            try:
                recs += _video_inputs(p, vid, nv - 1, n_videos, opts, ctx)
            except InputError as e:
                recs.append({"input_id": vid, "source_path": p, "img": None, "error": e, "kind": "video"})
        else:
            iid = f"img{ni}"
            ni += 1
            try:
                recs.append({"input_id": iid, "source_path": p, "img": load_image(p, iid), "error": None,
                             "kind": "image"})
            except InputError as e:
                recs.append({"input_id": iid, "source_path": p, "img": None, "error": e, "kind": "image"})
    return recs


def _blendshapes_top(bs: dict, n: int = 8) -> dict:
    items = sorted(((k, v) for k, v in (bs or {}).items() if k != "_neutral"), key=lambda kv: -kv[1])[:n]
    return {k: round(float(v), 4) for k, v in items}


IRIS_BLOCK_TYPES = ("occlusion.glasses", "occlusion.sunglasses")
IRIS_BLOCK_LIGHT_TYPES = ("light.harsh_side", "light.harsh", "light.backlit", "exposure.under", "exposure.underexposed",
                          "exposure.shadow_clipping")


def _iris_block_reasons(quality) -> list:
    """Quality-module findings that make the iris scale untrustworthy (spectacle-lens refraction, shading)."""
    out = []
    for iss in (_get(quality, "issues", []) or []):
        t = _get(iss, "type") or _get(iss, "id") or ""
        sev = _get(iss, "severity") or ""
        if t in IRIS_BLOCK_TYPES:
            out.append(f"quality: {t} ({_get(iss, 'detection') or 'detected'})")
        elif t in IRIS_BLOCK_LIGHT_TYPES and sev in ("moderate", "major", "critical"):
            out.append(f"quality: {t} ({sev})")
    return out


def _profile_fn():
    for modname in ("aesthetica.profile", "aesthetica.profile.analyze"):
        try:
            fn = getattr(importlib.import_module(modname), "analyze_profile", None)
        except Exception:  # noqa: BLE001
            fn = None
        if callable(fn):
            return fn
    return None


PROFILE_OPTIONS = {"tta": 3}   # profile team's recommended setting (research/profile/README.md section 1)


def _run_profile(rec: dict, ctx: _Ctx, face=None, pose=None, use: bool = True, not_used_reason: str = "") -> None:
    """Lateral-view analysis (profile team's module) - called for every input as the profile team recommends; the
    module refuses frontal / three-quarter views itself. Its measurements are USED only when ``use`` (the core view
    classification says lateral/profile, or no frontal face was found); otherwise the result is recorded with
    ``not_used_reason`` (e.g. the 35-53 deg oblique band, where neither frontal nor profile measurements are reliable)."""
    fn = _profile_fn()
    iid = rec["input_id"]
    if fn is None:
        if "profile" not in ctx.unavailable:
            ctx.unavailable.add("profile")
            ctx.limit("profile: lateral-view analysis module unavailable in this engine build")
        return
    ctx.check_cancel()
    t0 = time.perf_counter()
    try:
        res = fn(rec["img"], face, pose, dict(PROFILE_OPTIONS))
    except CancelledError:
        raise
    except Exception as e:  # noqa: BLE001
        ctx.limit(f"profile failed for {iid} ({type(e).__name__}: {str(e)[:160]})")
        log.error("profile failed: %s\n%s", e, traceback.format_exc())
        ctx.stage_log.append({"stage": "profile", "input_id": iid, "status": "failed",
                              "seconds": round(time.perf_counter() - t0, 4)})
        return
    ctx.stage_log.append({"stage": "profile", "input_id": iid, "status": "ok",
                          "seconds": round(time.perf_counter() - t0, 4)})
    rec["profile"] = res
    analysed = _get(res, "status") in ("analyzed", "partial")
    if analysed and use:
        rec["profile_usable"] = True
        rec["profile_measurements"] = list(_get(res, "measurements", []) or [])
        rec["profile_issues"] = list(_get(res, "quality_issues", []) or [])
        rec["profile_note"] = "lateral view analysed by the profile module; results used"
    elif analysed:
        rec["profile_note"] = "profile module analysed this image but its results are NOT used: " + not_used_reason
        ctx.limit(f"{iid}: lateral-view results not used ({not_used_reason})")
    else:
        rec["profile_note"] = "profile module: " + str(_get(res, "status")) + (
            " (" + "; ".join(map(str, _get(res, "reasons", []) or []))[:200] + ")" if _get(res, "reasons") else "")


def _analyze_input(i: int, rec: dict, opts: dict, ctx: _Ctx) -> dict:
    """Per-input stages. Fills rec with faces/pose/normalized/masks/quality/measurements/reasons."""
    from .detect import detect_faces
    from .geometry import estimate_camera_pose, normalize_face, normalize_roll_2d
    img = rec["img"]
    iid = rec["input_id"]
    rec.update({"faces": [], "face": None, "pose": None, "normalized": None, "roll2d": None, "masks": None,
                "quality": None, "measurements": None, "reasons": [], "usable": False})
    ctx.per_input_progress(i, "load", f"{iid} decoded")
    ctx.check_cancel()
    t0 = time.perf_counter()
    try:
        faces = detect_faces(img, tta=int(opts["tta"]), max_faces=int(opts["max_faces"]))
    except AestheticaError:
        raise
    except Exception as e:  # noqa: BLE001
        ctx.limit(f"detect failed for {iid} ({type(e).__name__}: {str(e)[:160]})")
        log.error("detect failed: %s\n%s", e, traceback.format_exc())
        faces = []
    rec["detect_seconds"] = time.perf_counter() - t0
    rec["faces"] = faces
    ctx.per_input_progress(i, "detect", f"{iid}: {len(faces)} face(s)")
    if not faces:
        rec["reasons"].append("no face detected")
        if not opts.get("skip_scoring"):
            _run_profile(rec, ctx)   # a true profile is usually not found by the frontal-topology detector
        return rec
    face = faces[0]
    rec["face"] = face
    iod = float(face.meta.get("iod_px") or 0.0)
    if len(faces) > 1:
        rel = faces[1].meta.get("relative_area") or 0.0
        if rel >= AMBIGUOUS_REL_AREA:
            rec["reasons_soft"] = rec.get("reasons_soft", []) + [
                f"{len(faces)} faces of similar size: analysed the largest; make sure only you are in the photo"]
            ctx.limit(f"{iid}: {len(faces)} faces of similar size; subject ambiguous, the largest face was analysed")
        elif rel >= MULTI_FACE_REL_AREA:
            ctx.limit(f"{iid}: {len(faces)} faces detected; the largest was analysed")
    if iod < MIN_IOD_PX:
        rec["reasons"].append(f"face too small ({iod:.0f}px between outer eye corners; minimum {MIN_IOD_PX:.0f}px)")
        return rec
    if iod < LOW_RES_IOD_PX:
        ctx.limit(f"{iid}: low face resolution ({iod:.0f}px between outer eye corners); fine measurements unreliable")
    if face.meta.get("truncated"):
        ctx.limit(f"{iid}: face extends beyond the image border; landmarks near the border are extrapolated")
    rec["usable"] = True

    # geometry
    ctx.check_cancel()
    try:
        pose = estimate_camera_pose(img, face, shape=opts.get("shape_model", "canonical"))
        rec["pose"] = pose
        rec["normalized"] = normalize_face(img, face, pose)
    except Exception as e:  # noqa: BLE001
        ctx.limit(f"geometry failed for {iid} ({type(e).__name__}: {str(e)[:160]})")
        log.error("geometry failed: %s\n%s", e, traceback.format_exc())
    try:
        rec["roll2d"] = normalize_roll_2d(face)
    except Exception:  # pragma: no cover
        pass
    ctx.per_input_progress(i, "geometry", f"{iid}: pose estimated")
    pose = rec.get("pose")
    pmeta = (pose.meta if pose is not None else {}) or {}
    lat = pmeta.get("lateral") or {}
    is_profile = bool(pose is not None and pose.view_class == "profile")
    for fl in pmeta.get("camera_flags") or []:
        ctx.limit(f"{iid}: {fl.get('impact')}")
    if is_profile:
        why = "; ".join(lat.get("reasons") or []) or "lateral view"
        rec["usable"] = False
        rec["reasons"].append("lateral/profile view - frontal measurements not computed (" + why + ")")
        rec["view"] = "profile"
        ctx.limit(f"{iid}: classified as a lateral/profile view; frontal analysis skipped ({why})")

    rec["masks"] = ctx.run("segment", iid, "segment", "segment", img, face)
    ctx.per_input_progress(i, "segment", f"{iid}: segmentation")
    rec["quality"] = ctx.run("quality", iid, "quality", "assess", img, face, rec["pose"], rec["masks"])
    ctx.per_input_progress(i, "quality", f"{iid}: quality assessed")
    # iris scale must not be used with spectacles or poor light (quality module findings) -> recompute geometry
    blk = _iris_block_reasons(rec["quality"])
    if blk and pose is not None and (pmeta.get("iris_scale") or {}).get("used"):
        try:
            pose = estimate_camera_pose(img, face, shape=opts.get("shape_model", "canonical"), iris_allowed=False,
                                        iris_block_reasons=blk)
            rec["pose"] = pose
            rec["normalized"] = normalize_face(img, face, pose)
            ctx.limit(f"{iid}: iris scale not used ({'; '.join(blk)})")
        except Exception as e:  # noqa: BLE001
            ctx.limit(f"geometry recompute failed for {iid} ({type(e).__name__}: {str(e)[:160]})")
    if not opts.get("skip_scoring"):
        frontal_ok = bool(pmeta.get("frontal_measurements_allowed", True)) if pose is not None else True
        # D-016: the profile module (~2.5-3 s/input) only runs when its result can be used (lateral view, or no
        # frontal face found - see above). For frontal/oblique inputs it is skipped unless options.profile_always
        # is set (diagnostics), because its output would be discarded anyway.
        if is_profile:
            _run_profile(rec, ctx, face, pose, use=True)
        elif opts.get("profile_always"):
            if not frontal_ok:
                _run_profile(rec, ctx, face, pose, use=False,
                             not_used_reason="oblique view band (estimated |yaw| >= 35 deg but not lateral): neither "
                                             "frontal nor profile measurements are reliable")
            else:
                _run_profile(rec, ctx, face, pose, use=False,
                             not_used_reason="the core view classification found a frontal/three-quarter face")
        else:
            rec["profile_note"] = ("profile module not run: " +
                                   ("oblique view band (|yaw| >= 35 deg but not lateral)" if not frontal_ok
                                    else "frontal/three-quarter view (lateral analysis needs a side-profile photo)"))
    if not is_profile and not opts.get("skip_scoring"):
        normalized = rec["normalized"]
        if pose is not None and not pmeta.get("frontal_measurements_allowed", True):
            normalized = None   # oblique band: no frontalised fallback for frontal measurements
            ctx.limit(f"{iid}: " + "; ".join(pmeta.get("frontal_exclusion_reasons") or []) +
                      " - frontal measurements excluded")
        rec["measurements"] = ctx.run("measure", iid, "measure", "compute_all", img, face, rec["pose"],
                                      normalized, rec["quality"])
        # Appearance features for the selected aesthetic model (docs/METHODOLOGY.md). Kept in memory only: the
        # embedding is passed to aesthetics.assess() but never written to result.json (privacy).
        if pose is None or pmeta.get("frontal_measurements_allowed", True):
            rec["aesthetic_features"] = ctx.run("aesthetics", iid, "aesthetics", "input_features", img, face,
                                                rec.get("masks"))
    ctx.per_input_progress(i, "measure", f"{iid}: measurements")
    return rec


def _pose_json(pose) -> Optional[dict]:
    if pose is None:
        return None
    return {"yaw": pose.yaw, "pitch": pose.pitch, "roll": pose.roll, "sd": list(pose.pose_sd),
            "view_class": pose.view_class, "view_yaw": pose.meta.get("view_yaw"),
            "view_pitch": pose.meta.get("view_pitch"), "off_axis_deg": pose.meta.get("off_axis_deg"),
            "sd_band": pose.meta.get("pose_sd_band"), "yaw_is_lower_bound": pose.meta.get("yaw_is_lower_bound"),
            "frontal_measurements_allowed": pose.meta.get("frontal_measurements_allowed"),
            "frontal_exclusion_reasons": pose.meta.get("frontal_exclusion_reasons"),
            "lateral": {k: v for k, v in (pose.meta.get("lateral") or {}).items()},
            "conventions": pose.meta.get("conventions")}


def _camera_json(pose) -> Optional[dict]:
    if pose is None:
        return None
    dist = {k: v for k, v in pose.distance_m.items() if k not in ("iris",)}
    foc = pose.meta.get("focal", {})
    return {"f35": pose.f35, "f35_source": pose.f35_source, "f_px": pose.f_px, "f_px_sd": pose.f_px_sd,
            "f35_interval95": [foc.get("posterior", {}).get("lo95"), foc.get("posterior", {}).get("hi95")],
            "focal_prior_notes": foc.get("prior_notes"), "principal_point_uncertain": foc.get("pp_uncertain"),
            "distance_m": dist, "iris": pose.distance_m.get("iris"),
            "perspective_strength": pose.perspective_strength, "reprojection_rmse_px": pose.reprojection_rmse_px,
            "shape_model": pose.meta.get("shape_model"), "exif_trusted": pose.meta.get("exif_trusted"),
            "flags": pose.meta.get("camera_flags") or [], "iris_scale": pose.meta.get("iris_scale")}


def _input_json(rec: dict, include_landmarks: bool = True) -> dict:
    img = rec.get("img")
    face = rec.get("face")
    pose = rec.get("pose")
    q = rec.get("quality")
    err = rec.get("error")
    exif = {k: v for k, v in (img.exif.items() if img is not None else []) if k != "raw"}
    entry: dict[str, Any] = {
        "input_id": rec["input_id"], "kind": rec.get("kind", "image"), "source_name": os.path.basename(rec["source_path"]),
        "width": img.width if img is not None else None, "height": img.height if img is not None else None,
        "frame_index": getattr(img, "frame_index", None), "timestamp_s": getattr(img, "timestamp_s", None),
        "exif": exif, "face_detected": bool(rec.get("faces")), "n_faces": len(rec.get("faces") or []),
        "bbox": list(face.bbox) if face is not None else None,
        "landmarks": face.landmarks if (face is not None and include_landmarks) else None,
        "landmark_sd": face.landmark_sd if (face is not None and include_landmarks) else None,
        "visibility": face.visibility if face is not None else None,
        "pose": _pose_json(pose), "camera": _camera_json(pose),
        "expression": {"state": _get(_get(q, "expression"), "state", "unknown"),
                       "blendshapes_top": _blendshapes_top(face.blendshapes) if face is not None else {}},
        "quality": {"issues": (list(_get(q, "issues", []) or []) +
                               list(((pose.meta or {}).get("camera_flags") or []) if pose is not None else [])),
                    "metrics": _get(q, "metrics", {}) or {}, "overall_label": _get(q, "overall_label", None)},
        "region_reliability": _get(q, "region_reliability", {}) or {},
        "used_for": [], "selected": False, "selection_reason": None,
        "detection": None, "error": None, "reasons": list(rec.get("reasons") or []) + list(rec.get("reasons_soft") or []),
    }
    if face is not None:
        tta = face.meta.get("tta", {})
        entry["detection"] = {"strategy": face.meta.get("strategy"), "tta_passes_requested": tta.get("n_requested"),
                              "tta_passes_kept": tta.get("n_kept"), "iod_px": face.meta.get("iod_px"),
                              "face_width_px": face.meta.get("face_width_px"), "truncated": face.meta.get("truncated"),
                              "landmark_sd_median_px": (float(np.nanmedian(face.landmark_sd))
                                                        if np.isfinite(face.landmark_sd).any() else None),
                              "other_faces": [{"bbox": list(f.bbox), "relative_area": f.meta.get("relative_area")}
                                              for f in rec.get("faces", [])[1:]]}
    if err is not None:
        entry["error"] = err.to_dict() if isinstance(err, AestheticaError) else {"message": str(err)}
    if rec.get("view"):
        entry["view"] = rec["view"]
    if rec.get("profile") is None and rec.get("profile_note"):
        entry["profile"] = {"status": "not_run", "used": False, "note": rec.get("profile_note")}   # D-016
    if rec.get("profile") is not None:
        pr = rec["profile"]
        entry["profile"] = pr.to_dict() if hasattr(pr, "to_dict") else pr
        if isinstance(entry["profile"], dict):
            entry["profile"]["used"] = bool(rec.get("profile_usable"))
            entry["profile"]["note"] = rec.get("profile_note")
        if rec.get("profile_usable"):
            entry["quality"]["issues"] = list(entry["quality"]["issues"]) + list(rec.get("profile_issues") or [])
    if rec.get("video_meta"):
        vm = rec["video_meta"]
        entry["video"] = {k: vm.get(k) for k in ("fps", "duration_s", "n_frames", "codec", "rotation_deg", "decoder")}
        entry["video"]["video_id"] = rec.get("video_id")
        if rec.get("video_selection"):
            entry["video"]["selection"] = rec["video_selection"]
            entry["selection_reason"] = rec["video_selection"].get("reason")
    return entry


def _measurement_list(ms) -> list:
    return [to_jsonable(m) for m in (ms or [])]


def _empty_assessment(reason: str) -> dict:
    return {"status": "withheld",
            "overall": {"score": None, "interval": None, "scale_id": None, "confidence_label": None, "basis": None,
                        "withheld_reason": reason},
            "components": [], "frameworks": [], "strengths": [], "weaker_points": [], "interactions": [],
            "explanation_trace": [], "sensitivity": {}, "limitations": [reason]}


def _sha256_file(path: Path) -> Optional[str]:
    try:
        h = hashlib.sha256()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        return h.hexdigest()
    except OSError:
        return None


_PROV_CACHE: dict = {}


def provenance() -> dict:
    if "p" in _PROV_CACHE:
        return _PROV_CACHE["p"]
    from .detect.landmarker import _resolve_model
    from .paths import registry_dir
    models = []
    mp = Path(_resolve_model())
    models.append({"id": "mediapipe_face_landmarker", "version": "float16 (registry/models.yaml)",
                   "file": mp.name, "sha256": _sha256_file(mp)})
    try:   # appearance model of the selected aesthetic methodology (D-017), if installed
        from .aesthetics import appearance as _app
        ap = _app.model_path()
        if ap is not None:
            models.append({"id": "siglip_b16_vision_onnx", "version": "SigLIP-B/16 vision, fp32 ONNX (registry/models.yaml)",
                           "file": Path(ap).name, "sha256": _sha256_file(Path(ap))})
    except Exception:  # noqa: BLE001
        pass
    try:   # segmentation models (quality/segment)
        from .paths import models_dir as _md
        for mid, rel in (("mediapipe_selfie_multiclass_256", "mediapipe/selfie_multiclass_256x256.tflite"),
                         ("mediapipe_hair_segmenter", "mediapipe/hair_segmenter.tflite")):
            fp = Path(_md()) / rel
            if fp.is_file():
                models.append({"id": mid, "version": "registry/models.yaml", "file": fp.name, "sha256": _sha256_file(fp)})
    except Exception:  # noqa: BLE001
        pass
    reg = {}
    try:
        import yaml
        for f in sorted(registry_dir().glob("*.yaml")):
            try:
                d = yaml.load(f.read_text(), Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader)) or {}
                reg[f.stem] = d.get("version") or d.get("schema_version") or d.get("registry_version")
            except Exception:
                reg[f.stem] = None
    except Exception:
        pass
    p = {"models": models, "registry_versions": reg, "engine_version": __version__,
         "canonical_face_model": "MediaPipe canonical_face_model.obj (Apache-2.0)"}
    _PROV_CACHE["p"] = p
    return p


def _write_artifacts(out_dir: Path, recs: list[dict], ctx: _Ctx) -> dict:
    import cv2
    from .detect.overlay import draw_normalized, draw_overlay
    arts = {"annotated": [], "normalized": [], "geometry": []}
    adir = out_dir / "artifacts"
    adir.mkdir(parents=True, exist_ok=True)
    for rec in recs:
        if rec.get("img") is None or not rec.get("faces"):
            continue
        ctx.check_cancel()
        iid = rec["input_id"]
        try:
            ov = draw_overlay(rec["img"].rgb, rec["faces"], [rec.get("pose")])
            p = adir / f"{iid}_landmarks.png"
            cv2.imwrite(str(p), cv2.cvtColor(ov, cv2.COLOR_RGB2BGR))
            arts["annotated"].append({"input_id": iid, "path": str(p.relative_to(out_dir)), "kind": "landmarks"})
            nf = rec.get("normalized")
            if nf is not None:
                p = adir / f"{iid}_normalized.png"
                cv2.imwrite(str(p), cv2.cvtColor(draw_normalized(nf), cv2.COLOR_RGB2BGR))
                arts["normalized"].append({"input_id": iid, "path": str(p.relative_to(out_dir)),
                                           "method": nf.method, "units": nf.units})
            face, pose = rec["face"], rec.get("pose")
            g = {"landmarks": face.landmarks, "landmark_sd": face.landmark_sd, "landmark_samples": face.landmark_samples,
                 "visibility": face.visibility, "bbox": np.asarray(face.bbox)}
            if pose is not None:
                g.update({"R": pose.R, "t": pose.t, "f_px": pose.f_px, "cx": pose.cx, "cy": pose.cy})
            if nf is not None:
                g.update({"normalized": nf.landmarks_frontal, "normalized_samples": nf.samples})
            p = out_dir / "inputs" / f"{iid}_geometry.npz"
            p.parent.mkdir(parents=True, exist_ok=True)
            np.savez_compressed(p, **{k: np.asarray(v) for k, v in g.items()})
            arts["geometry"].append({"input_id": iid, "path": str(p.relative_to(out_dir))})
        except Exception as e:  # noqa: BLE001
            ctx.limit(f"report artefacts failed for {iid} ({type(e).__name__}: {str(e)[:120]})")
            log.error("artefacts failed: %s\n%s", e, traceback.format_exc())
    return arts


def _atomic_write(path: Path, text: str):
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def _select_primary(usable: list[dict]) -> Optional[dict]:
    """Best single input when no fusion module is available: frontal-most, then highest resolution."""
    if not usable:
        return None

    def key(r):
        pose = r.get("pose")
        off = pose.meta.get("off_axis_deg", 90.0) if pose is not None else 90.0
        return (off > 20.0, -float(r["face"].meta.get("iod_px", 0.0)), off)
    return sorted(usable, key=key)[0]


def _run_reconstruction(usable: list[dict], opts: dict, ctx: _Ctx) -> tuple[Optional[dict], Optional[dict]]:
    """Multi-view (or single-view) 3D mesh; graceful degradation like every other stage."""
    if not opts.get("reconstruct", True):
        return None, None
    out_dir = Path(opts["output_dir"]) if (opts.get("output_dir") and opts.get("write_artifacts", True)) else None
    recs3d = [{"input_id": r["input_id"], "img": r.get("img"), "face": r.get("face"), "pose": r.get("pose"),
               "kind": r.get("kind"), "video_id": r.get("video_id")} for r in usable]
    res = ctx.run("reconstruct", None, "reconstruct", "build_reconstruction", recs3d, out_dir,
                  {"skip_scoring": opts.get("skip_scoring")}, lambda: _is_cancelled(ctx.cancel_token))
    if res is None:
        return None, None
    return res


def _annotate_selection(usable: list[dict], by_id: dict, report: Optional[dict], recon: Optional[dict] = None):
    """inputs[].selected / used_for / selection_reason after fusion (video frames keep their selection reason)."""
    per = {p["input_id"]: p for p in ((report or {}).get("inputs") or [])}
    in_3d = {v.get("input_id") for v in ((recon or {}).get("views") or [])} if (recon or {}).get("available") else set()
    for r in usable:
        e = by_id[r["input_id"]]
        p = per.get(r["input_id"])
        used = (p or {}).get("n_used", 1)
        e["used_for"] = (["measurements"] if used else []) + (["reconstruction"] if r["input_id"] in in_3d else [])
        e["selected"] = bool(e["used_for"])
        if p is not None and not p["n_used"]:
            txt = ("not used for any measurement (all its values were excluded: view complementarity "
                   f"{p.get('n_excluded_view', 0)}, not measurable {p.get('n_excluded_quality', 0)}, outlier "
                   f"{p.get('n_outlier', 0)})")
        elif p is not None:
            txt = (f"used in fusion for {p['n_used']} measurement(s); most informative input for "
                   f"{p['n_most_informative']}")
            if p.get("n_excluded_view"):
                txt += f"; {p['n_excluded_view']} excluded by view complementarity"
            if p.get("n_outlier"):
                txt += f"; {p['n_outlier']} flagged as outlier(s)"
        else:
            txt = "fused"
        prev = e.get("selection_reason")
        e["selection_reason"] = (prev + " " if prev else "") + txt[0].upper() + txt[1:] + "."


AMBIGUOUS_VIDEO_SHARE = 0.6    # the video module's own "no person dominates the video clearly" threshold


def _ambiguous_video_subject(ctx: "_Ctx", usable: list) -> Optional[str]:
    """Reason to withhold the score when a video used for the analysis shows several people and none dominates."""
    used = {r.get("video_id") for r in usable if r.get("video_id")}
    for va in ctx.videos:
        ident = getattr(va, "identity", None) or {}
        share = ident.get("main_share_of_face_frames")
        if (getattr(va, "video_id", None) in used and ident.get("status") == "several_people"
                and share is not None and share < AMBIGUOUS_VIDEO_SHARE):
            return (f"The video {va.video_id} shows more than one person and none clearly dominates ({100 * share:.0f} % "
                    "of face frames for the most frequent one), so it is not clear who the subject is: measurements "
                    "are from the person visible longest, but no overall score is given. Record a video of one person.")
    return None


def _check_output_dir(opts: dict, existed_at_start: bool) -> None:
    """A-13: abort (as cancelled, nothing written) if the output folder that existed at the start was deleted."""
    od = opts.get("output_dir")
    if existed_at_start and od and not Path(od).is_dir():
        raise CancelledError("the analysis folder was deleted while the analysis was running; nothing was written",
                             "cancelled")


class OptionError(AestheticaError, ValueError):
    """Invalid analysis option (JSON-RPC -32602)."""

    code = "invalid_option"


# (min, max) for integer options. Adversarial audit A-10: tta="abc" crashed after the whole analysis had run,
# max_faces=0 surfaced as a misleading "model_init_failed" ModelError, and unbounded tta / max_video_frames let a
# single request run for hours.
_INT_OPTION_RANGES = {"tta": (1, 32), "max_faces": (1, 10), "max_video_frames": (1, 64)}


def _validate_options(opts: dict) -> None:
    for k, (lo, hi) in _INT_OPTION_RANGES.items():
        v = opts.get(k)
        if isinstance(v, bool) or not isinstance(v, (int, float)) or v != v or int(v) != v:
            raise OptionError(f"option {k} must be an integer in [{lo}, {hi}], got {v!r}", details={"option": k})
        if not lo <= int(v) <= hi:
            raise OptionError(f"option {k} must be in [{lo}, {hi}], got {v!r}", details={"option": k})
        opts[k] = int(v)
    if opts.get("output_dir") is not None and not isinstance(opts["output_dir"], (str, os.PathLike)):
        raise OptionError("option output_dir must be a path string", details={"option": "output_dir"})
    if not isinstance(opts.get("frameworks") or [], list):
        raise OptionError("option frameworks must be a list", details={"option": "frameworks"})
    if not isinstance(opts.get("user_prefs") or {}, dict):
        raise OptionError("option user_prefs must be an object", details={"option": "user_prefs"})


def _input_label(rec: dict) -> str:
    name = os.path.basename(rec.get("source_path") or "")
    if rec.get("kind") == "video_frame":
        ts = getattr(rec.get("img"), "timestamp_s", None)
        return f"video frame at {ts:.1f} s ({name})" if ts is not None else f"video frame ({name})"
    iid = str(rec.get("input_id") or "")
    k = int(iid[3:]) + 1 if iid.startswith("img") and iid[3:].isdigit() else None
    return f"photo {k} ({name})" if k else name


def _run_same_subject(usable: list[dict], opts: dict, ctx: _Ctx) -> Optional[dict]:
    """Same-subject consistency check among this analysis' own inputs (audit B-01). Embeddings stay in memory."""
    if len(usable) < 2 or opts.get("same_subject_check") is False:
        return None
    items = []
    for r in usable:
        pose, face, nf = r.get("pose"), r.get("face"), r.get("normalized")
        yaw = float(pose.yaw) if pose is not None else None
        iod = float((getattr(face, "meta", {}) or {}).get("iod_px") or 0.0) if face is not None else 0.0
        items.append({"input_id": r["input_id"], "label": _input_label(r), "yaw": yaw,
                      "source": r.get("video_id") or r["input_id"],
                      "quality_key": (yaw is not None and abs(yaw) > 20, -iod, abs(yaw or 0.0)),
                      "embedding": (r.get("aesthetic_features") or {}).get("embedding"),
                      "shape": getattr(nf, "landmarks_frontal", None), "img": r.get("img"), "face": face})
    try:
        ident_mod = importlib.import_module("aesthetica.fusion.identity")
    except ImportError as e:
        ctx.limit(f"same-subject check unavailable ({e}); make sure all inputs show the same person")
        return None
    return ctx.run("same_subject", None, "fusion.identity", "same_subject_check", items, ident_mod.embed_input)


def analyze(paths, options: Optional[dict] = None, progress_cb: Optional[Callable] = None,
            cancel_token: Any = None) -> dict:
    """Run the full analysis on image/video paths. Returns the §4 result dict (JSON-serialisable)."""
    t_start = time.perf_counter()
    try:   # once per process: cap BLAS (and optionally OpenCV) pools - oversubscription cost 2-10x (docs/PERFORMANCE.md)
        from .perf import apply_runtime
        apply_runtime()
    except Exception:  # noqa: BLE001 - performance settings must never break an analysis
        pass
    if isinstance(paths, (str, os.PathLike)):
        paths = [str(paths)]
    paths = [str(p) for p in paths]
    opts = dict(DEFAULT_OPTIONS)
    opts.update({k: v for k, v in (options or {}).items() if v is not None})
    if opts["sex_presentation"] not in ("male", "female", "unspecified"):
        opts["sex_presentation"] = "unspecified"
    _validate_options(opts)
    ctx = _Ctx(progress_cb, cancel_token, len(paths))
    # A-13: the app creates the analysis folder before calling analyze and deletes it when the user deletes the
    # analysis; if that happens mid-run, the engine must not re-create the folder and write landmarks/results into it.
    out_dir_existed = bool(opts.get("output_dir")) and Path(opts["output_dir"]).is_dir()
    ctx.progress("start", 0.0, f"{len(paths)} input(s)")
    if not paths:
        ctx.limit("no inputs given")

    recs = _expand_inputs(paths, opts, ctx)
    ctx.n_inputs = max(1, len(recs))
    for i, rec in enumerate(recs):
        ctx.check_cancel()
        if rec["img"] is None:
            e = rec["error"]
            rec.update({"faces": [], "face": None, "pose": None, "usable": False,
                        "reasons": [f"{e.code}: {e.message}" if isinstance(e, AestheticaError) else str(e)]})
            ctx.per_input_progress(i, "measure", f"{rec['input_id']}: input error")
            continue
        _analyze_input(i, rec, opts, ctx)

    usable = [r for r in recs if r.get("usable")]
    profiled = [r for r in recs if r.get("profile_usable")]
    inputs_json = [_input_json(r) for r in recs]
    by_id = {e["input_id"]: e for e in inputs_json}
    for r in recs:
        if r.get("reasons") and not r.get("usable"):
            what = "analysed as a lateral (profile) view only" if r.get("profile_usable") else "not analysed"
            ctx.limit(f"{r['input_id']} ({os.path.basename(r['source_path'])}) {what}: " + "; ".join(r["reasons"]))

    # ---- same-subject consistency (before anything is combined): exclude other-person inputs / withhold
    same_subject = None if opts.get("skip_scoring") else _run_same_subject(usable, opts, ctx)
    # Adversarial audit v2 (V2-09): side-profile photos are never compared by the same-subject check (no embedding
    # comparison across >60 deg), yet their measurements are merged; a profile of ANOTHER person was merged silently
    # (22 measurements, preferred over the frontal values). Until a profile-capable check exists: say so, loudly.
    if profiled and (len(usable) + len(profiled)) > 1 and not opts.get("skip_scoring"):
        for r in profiled:
            msg = (f"Only include photos of the same person. {r['input_id']} ({os.path.basename(r['source_path'])}) is "
                   "a side-profile photo merged WITHOUT a same-person check (profile views cannot be compared with "
                   "the other photos); its profile measurements were merged into this analysis. If it shows someone "
                   "else, remove it and run the analysis again.")
            ctx.limit(msg)
            by_id[r["input_id"]]["identity_check"] = "not_possible_profile_view"
    separate_analyses: list = []
    if same_subject:
        for note in same_subject.get("notes") or []:
            ctx.limit(note)
        excl = {e["input_id"]: e for e in same_subject.get("excluded") or []}
        if same_subject.get("status") == "majority":
            for r in usable:
                if r["input_id"] in excl:
                    e = by_id[r["input_id"]]
                    reason = excl[r["input_id"]]["reason"]
                    r["identity_excluded"] = reason
                    e.update({"selected": False, "used_for": [],
                              "selection_reason": f"Excluded: {reason}; not used for any measurement or score."})
                    ctx.limit(f"{r['input_id']} ({excl[r['input_id']].get('label')}) excluded: {reason}")
            usable = [r for r in usable if not r.get("identity_excluded")]
        elif same_subject.get("status") == "no_majority":
            ctx.limit("The inputs appear to show different people and no single person is in the majority: each input "
                      "was analysed separately; no combined measurements and no overall score.")
            for r in usable:
                by_id[r["input_id"]].update({"selected": False, "used_for": ["separate_analysis"],
                                             "selection_reason": "Analysed separately: the inputs appear to show "
                                                                 "different people, so nothing was combined."})
                separate_analyses.append({"input_id": r["input_id"], "label": _input_label(r),
                                          "measurements": _measurement_list(r.get("measurements"))})

    measurements: list = []
    fusion_report: Optional[dict] = None
    recon: Optional[dict] = None
    assessment: Optional[dict] = None
    guidance: list = []
    recommendations: list = []
    regions: list = []
    if usable and opts.get("skip_scoring"):
        assessment = _empty_assessment("scoring not requested (photo lab / quality-only run)")
    elif usable and separate_analyses:
        assessment = _empty_assessment(
            "These photos/frames appear to show different people. They were analysed separately (see "
            "separate_analyses) and no combined measurements or overall score are given. Analyse photos of one person "
            "together.")
    elif usable:
        # ---- multi-view 3D (before fusion: may contribute profile/3D measurements)
        ctx.global_progress("reconstruct", "3D reconstruction")
        _check_output_dir(opts, out_dir_existed)
        recon, recon_pseudo = _run_reconstruction(usable, opts, ctx)
        # ---- fusion (or best-single-input fallback)
        ctx.global_progress("fusion", "combining inputs")
        per_input = [{"input_id": r["input_id"], "measurements": r.get("measurements") or [], "face": r["face"],
                      "pose": r.get("pose"), "normalized": r.get("normalized"), "quality": r.get("quality"),
                      "kind": r.get("kind"), "summary": by_id[r["input_id"]], "video_id": r.get("video_id"),
                      "timestamp_s": getattr(r.get("img"), "timestamp_s", None)} for r in usable]
        if recon_pseudo is not None:
            per_input.append(recon_pseudo)
        fused = None
        if any(p["measurements"] for p in per_input):
            fr = ctx.run("fusion", None, "fusion", "fuse_with_report", per_input)
            if fr is None and "fusion" in ctx.unavailable:
                ctx.unavailable.discard("fusion")
                ctx.limitations = [x for x in ctx.limitations if not x.startswith("fusion: module unavailable")]
                fr = ctx.run("fusion", None, "fusion", "fuse", per_input)
                fr = (fr, None) if fr is not None else None
            if fr is not None:
                fused, fusion_report = fr
        if fused is not None:
            measurements = _measurement_list(fused)
            _annotate_selection(usable, by_id, fusion_report, recon)
        else:
            prim = _select_primary([r for r in usable if r.get("measurements")]) or _select_primary(usable)
            if prim is not None:
                measurements = _measurement_list(prim.get("measurements"))
                e = by_id[prim["input_id"]]
                e["selected"] = True
                e["used_for"] = ["measurements"] if measurements else ["geometry"]
                e["selection_reason"] = "best single input (frontal-most, highest resolution)"
                if len(usable) > 1:
                    ctx.limit(f"multi-input fusion unavailable: results are from {prim['input_id']} only")
        # ---- re-attach per-measurement drawing geometry (fusion rebuilds results without it): take it from the
        # most frontal usable input that produced the measurement; then (re)apply attenuation flags (validation v2).
        _geo = {}
        for r in sorted([r for r in usable if r.get("measurements")],
                        key=lambda r: abs(float(getattr(r.get("pose"), "yaw", 0.0) or 0.0))):
            for m in _measurement_list(r.get("measurements")):
                if m.get("geometry") and m.get("id") not in _geo:
                    _geo[m["id"]] = m["geometry"]
        for m in measurements:
            if isinstance(m, dict) and not m.get("geometry") and m.get("id") in _geo:
                m["geometry"] = _geo[m["id"]]
        ctx.run("attenuation", None, "measure", "annotate_attenuation", measurements)
        # ---- true-profile measurements merged BEFORE methodology/guidance/recommendations (profile values preferred
        # for profile ids; frontal estimates kept at weight 0 - measure/profile_merge.py)
        if profiled:
            prof_ms = [m for r in profiled for m in (r.get("profile_measurements") or [])]
            dist_ctx = {}
            for r in profiled:
                dm = (_camera_json(r.get("pose")) or {}).get("distance_m") or {}
                if isinstance(dm, dict) and dm.get("est") is not None:
                    dist_ctx[r["input_id"]] = {"distance_m": dm["est"]}
            merged = ctx.run("profile_merge", None, "measure", "merge_profile_measurements", measurements, prof_ms,
                             dist_ctx or None)
            if merged is not None:
                measurements = _measurement_list(merged)
                ctx.run("attenuation", None, "measure", "annotate_attenuation", measurements)
        # ---- methodology
        ctx.global_progress("aesthetics", "assessment")
        a_opts = {k: opts[k] for k in ("sex_presentation", "frameworks", "user_prefs")}
        _feat = {r["input_id"]: r.get("aesthetic_features") for r in recs}
        _excl = {r["input_id"] for r in recs if r.get("identity_excluded")}
        a_inputs = [dict(e, aesthetic_features=_feat.get(e["input_id"])) for e in inputs_json
                    if e["input_id"] not in _excl]                                       # not persisted
        assessment = ctx.run("aesthetics", None, "aesthetics", "assess", measurements, a_inputs, a_opts)
        if isinstance(assessment, dict):
            regions = assessment.pop("regions", None) or []
        ctx.global_progress("guidance", "guidance")
        g = ctx.run("guidance", None, "guidance", "generate", inputs_json, measurements, assessment)
        guidance = list(g or [])
        ctx.global_progress("recommend", "recommendations")
        rc = ctx.run("recommend", None, "recommend", "generate", measurements, regions, assessment, a_opts)
        recommendations = list(rc or [])

    # ---- lateral-view (profile) measurements: appended (ids not produced by the frontal analysis)
    if profiled:
        have = {(_get(m, "id") if not isinstance(m, dict) else m.get("id")) for m in measurements}
        for r in profiled:
            for m in _measurement_list(r.get("profile_measurements")):
                if m.get("id") not in have:
                    measurements.append(m)
                    have.add(m.get("id"))
            e = by_id[r["input_id"]]
            e["used_for"] = sorted(set(e.get("used_for") or []) | {"profile_measurements"})
            e["selected"] = True
            e["selection_reason"] = (e.get("selection_reason") or "") + "lateral view analysed by the profile module."

    # ---- status & score withholding rules
    if not usable and profiled:
        assessment = _empty_assessment("only lateral (profile) views could be analysed; the overall assessment needs "
                                       "a frontal photo")
        status = "qualitative_only"
    elif not usable:
        reasons = []
        for r in recs:
            reasons += [f"{r['input_id']}: {x}" for x in (r.get("reasons") or [])]
        reason = "no analysable face: " + ("; ".join(reasons) if reasons else "no inputs")
        assessment = _empty_assessment(reason)
        status = "insufficient"
    else:
        if opts.get("skip_scoring") or separate_analyses:
            status = "qualitative_only"
        elif not isinstance(assessment, dict):
            assessment = _empty_assessment("assessment unavailable: " + (
                "aesthetics module unavailable" if "aesthetics" in ctx.unavailable else "aesthetics stage failed"))
            status = "partial"
        else:
            ov = assessment.setdefault("overall", {})
            amb = _ambiguous_video_subject(ctx, usable)
            if amb and not ov.get("withheld_reason"):
                # adversarial audit v2 (V2-05): a clip split ~50/50 between two people was scored "complete" for
                # whichever person had a few more frames, while the result itself said "no person dominates".
                ov["withheld_reason"] = amb
                assessment["frameworks"] = []
                assessment.setdefault("limitations", []).append(amb)
            if ov.get("withheld_reason"):
                ov["score"] = None
                ov["interval"] = None
                status = "qualitative_only"
            elif ov.get("score") is None:
                status = "qualitative_only"
            else:
                status = "complete"
            if status == "complete" and (ctx.failed or ctx.unavailable or len(usable) < len(recs)):
                status = "partial"
        for k in ("status", "components", "frameworks", "strengths", "weaker_points", "interactions",
                  "explanation_trace", "sensitivity", "limitations"):
            assessment.setdefault(k, [] if k not in ("status", "sensitivity") else ({} if k == "sensitivity" else status))

    out_dir = Path(opts["output_dir"]) if opts.get("output_dir") else None
    _check_output_dir(opts, out_dir_existed)
    artifacts = {"annotated": [], "normalized": []}
    if out_dir is not None and opts.get("write_artifacts", True):
        ctx.global_progress("report", "writing artefacts")
        out_dir.mkdir(parents=True, exist_ok=True)
        artifacts = _write_artifacts(out_dir, recs, ctx)

    result = {
        "schema_version": SCHEMA_VERSION, "engine_version": __version__, "methodology_version": METHODOLOGY_VERSION,
        "created_at": _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds"),
        "analysis_id": str(uuid.uuid4()),
        "options": {"sex_presentation": opts["sex_presentation"], "frameworks": list(opts.get("frameworks") or []),
                    "user_prefs": dict(opts.get("user_prefs") or {}), "tta": int(opts["tta"])},
        "status": status, "inputs": inputs_json, "measurements": measurements, "regions": regions,
        "assessment": assessment, "guidance": guidance, "recommendations": recommendations,
        "reconstruction": recon or {"available": False, "mesh_path": None, "observed_vertex_mask": None, "method": None,
                                    "caveats": ["3D reconstruction not run (no analysable face, scoring skipped or "
                                                "module unavailable)"]},
        "fusion": fusion_report or {}, "videos": [v.to_json() for v in ctx.videos],
        "same_subject_check": same_subject or {"status": "not_run", "notes": []},
        "separate_analyses": separate_analyses,
        "artifacts": artifacts, "limitations": list(ctx.limitations), "provenance": provenance(),
        "diagnostics": {"stages": ctx.stage_log, "seconds_total": round(time.perf_counter() - t_start, 3),
                        "unavailable_stages": sorted(ctx.unavailable)},
    }
    result = to_jsonable(result)
    if out_dir is not None:
        _check_output_dir(opts, out_dir_existed)
        out_dir.mkdir(parents=True, exist_ok=True)
        _atomic_write(out_dir / "result.json", dumps(result, indent=1))
        result["result_path"] = str(out_dir / "result.json")
    ctx.progress("done", 1.0, status)
    return result


# ------------------------------------------------------------------------------------------------ light tasks
def quick_check(path: str) -> dict:
    """Fast single-frame check (capture-assistant fallback): decode, detect (no TTA), pose, quality if present."""
    from .detect import detect_faces
    from .geometry import estimate_camera_pose
    from .io import load_image
    t0 = time.perf_counter()
    img = load_image(path, "img0")
    faces = detect_faces(img, tta=1)
    out: dict[str, Any] = {"face_detected": bool(faces), "n_faces": len(faces), "width": img.width, "height": img.height}
    if faces:
        f = faces[0]
        out["bbox"] = list(f.bbox)
        out["iod_px"] = f.meta.get("iod_px")
        try:
            pose = estimate_camera_pose(img, f)
            out["pose"] = _pose_json(pose)
            out["camera"] = {"distance_m": {k: v for k, v in pose.distance_m.items() if k != "iris"},
                             "f35": pose.f35, "f35_source": pose.f35_source,
                             "perspective_strength": pose.perspective_strength}
        except Exception as e:  # noqa: BLE001
            out["pose_error"] = f"{type(e).__name__}: {e}"
            pose = None
        try:
            q = _resolve("quality", "assess")(img, f, pose, None)
            out["quality"] = {"issues": _get(q, "issues", []), "overall_label": _get(q, "overall_label")}
        except (StageUnavailable, NotImplementedError):
            out["quality"] = None
        except Exception as e:  # noqa: BLE001
            out["quality_error"] = f"{type(e).__name__}: {e}"
        out["expression_top"] = _blendshapes_top(f.blendshapes, 5)
    out["seconds"] = round(time.perf_counter() - t0, 3)
    return to_jsonable(out)


def photo_lab(paths: list[str], progress_cb: Optional[Callable] = None, cancel_token: Any = None) -> dict:
    """Per-photo presentation/quality comparison without scoring (io -> detect -> geometry -> quality)."""
    res = analyze(paths, {"write_artifacts": False, "skip_scoring": True}, progress_cb, cancel_token)
    keep = ("input_id", "source_name", "width", "height", "face_detected", "n_faces", "pose", "camera", "expression",
            "quality", "region_reliability", "detection", "error", "reasons")
    return {"inputs": [{k: e.get(k) for k in keep} for e in res["inputs"]], "limitations": res["limitations"]}
