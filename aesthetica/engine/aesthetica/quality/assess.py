"""aesthetica.quality.assess(img, face|None, pose|None, masks|None) -> QualityReport (contract §8)."""
from __future__ import annotations
import time
import traceback
from typing import Optional

import numpy as np

from aesthetica.types import ImageInput, FaceObservation, CameraPose
from .common import Context, config
from .report import QualityReport, DetectorResult, combine_region_reliability, _jsonable
from .noise import assess_noise
from .sharpness import assess_sharpness
from .resolution import assess_resolution
from .compression import assess_compression
from .exposure import assess_exposure
from .lighting import assess_lighting
from .expression import assess_expression
from .occlusion import assess_occlusion
from .view import assess_view
from .integrity import assess_integrity
from .plausibility import assess_plausibility

CORE_REGIONS = ("eyes", "brows", "nose", "lips", "chin", "jaw", "cheekbones", "forehead")


def _yaw(ctx):
    if ctx.pose is not None:
        return float(ctx.pose.yaw)
    if ctx.face is not None and ctx.face.mp_transform is not None:
        from .view import mp_euler
        return mp_euler(ctx.face.mp_transform)[0]
    return None


def _as_image(img) -> ImageInput:
    if isinstance(img, ImageInput):
        return img
    a = np.asarray(img)
    return ImageInput(input_id="img", kind="image", source_path="", rgb=a)


def assess(img, face: Optional[FaceObservation] = None, pose: Optional[CameraPose] = None, masks=None,
           detectors: Optional[list] = None) -> QualityReport:
    """Assess input quality. Never raises for bad images: a detector that fails is recorded in metrics with
    detection='error' and the others still run. With face=None only image-level metrics are produced and every
    region is 'unusable' with reason 'no face detected'."""
    t0 = time.time()
    image = _as_image(img)
    ctx = Context(image, face, pose, masks, config())
    results: list[DetectorResult] = []
    metrics: dict = {}
    expression: dict = {"state": "unknown", "states": {}, "scores": {}}
    timings = {}

    def run(name, fn, *a, **k):
        if detectors is not None and name not in detectors:
            return None
        t = time.time()
        try:
            r = fn(*a, **k)
        except Exception as e:  # graceful degradation
            metrics[name] = {"detection": "error", "error": f"{type(e).__name__}: {e}",
                             "trace": traceback.format_exc(limit=3)}
            return None
        finally:
            timings[name] = round(time.time() - t, 3)
        if isinstance(r, tuple):
            r, extra = r
            nonlocal expression
            expression = extra
        results.append(r)
        metrics[name] = r.to_dict()
        return r

    nz = run("noise", assess_noise, ctx)
    noise_canon = 0.0
    if nz is not None and ctx.face is not None:
        n = nz.values.get("noise_sd_luma", float("nan"))
        s_fine = nz.values.get("grid_scale", 1.0)
        if np.isfinite(n):
            # white-noise SD after area-downsampling to the canonical grid (scale ratio r): ~ n * r / 255
            r_ = min(1.0, ctx.canon.s / max(s_fine, 1e-6))
            noise_canon = float(n * r_ / 255.0)
    sh = run("sharpness", assess_sharpness, ctx, noise_canon)
    sig = sh.values.get("sigma_excess_canon_px", float("nan")) if sh is not None else float("nan")
    run("resolution", assess_resolution, ctx, sig)
    run("compression", assess_compression, ctx)
    run("exposure", assess_exposure, ctx)
    if face is not None:
        yaw = _yaw(ctx)
        pl = run("plausibility", assess_plausibility, ctx)
        implausible = pl is not None and bool(pl.issues)
        if implausible or (yaw is not None and abs(yaw) > ctx.cfg["view"]["oblique_deg"]):
            # profile: outside the landmark model's scope for these detectors (London profile views produced
            # spurious light/hair/expression issues) -> reported as not assessable, no issues
            for name in ("lighting", "expression", "occlusion"):
                metrics[name] = {"detection": "not_assessable", "values": {"head_yaw_deg": yaw},
                                 "notes": ("landmark mesh implausible (does not cover the visible face)" if implausible
                                           else "profile view: mesh-region detectors are not reliable beyond 60 deg yaw")}
        else:
            run("lighting", assess_lighting, ctx)
            run("expression", assess_expression, ctx)
            run("occlusion", assess_occlusion, ctx)
        run("view", assess_view, ctx)
    run("integrity", assess_integrity, ctx, sh.values if sh is not None else None, nz.values if nz is not None else None)

    rep = QualityReport(face_detected=face is not None)
    if face is None:
        nf = DetectorResult("face", "measured")
        nf.add_issue(id="face.not_detected", type="face.not_detected", detection="measured",
                     penalty_by_region={"overall": 1.0}, evidence={"image_size": [ctx.W, ctx.H]},
                     affected_measurements=["all"], severity="critical",
                     impact="No face was found, so no facial measurement is possible. Image-level quality metrics "
                            "are still reported to explain why (e.g. blur, exposure, resolution).")
        results.append(nf)
    elif getattr(face, "n_faces_in_image", 1) > 1:
        mf = DetectorResult("faces", "measured")
        mf.add_issue(id="framing.multiple_faces", type="framing.multiple_faces", detection="measured",
                     penalty_by_region={}, evidence={"n_faces": face.n_faces_in_image, "analysed_face_index": face.face_index},
                     affected_measurements=[], severity="info",
                     impact=f"{face.n_faces_in_image} faces found; the analysis uses face #{face.face_index} (largest first).")
        results.append(mf)
    for r in results:
        rep.issues.extend(r.issues)
        rep.region_penalties.update(r.region_penalties)
    rep.metrics = _jsonable(metrics)
    rep.metrics["_timings_s"] = {**timings, "total": round(time.time() - t0, 3)}
    if masks is not None and hasattr(masks, "meta"):
        rep.metrics["_segmentation"] = _jsonable({k: masks.meta.get(k) for k in ("models", "timings", "passes")})
    rep.region_reliability = combine_region_reliability(results, ctx.cfg, face is not None)
    rep.expression = _jsonable(expression)
    rep.overall_label = overall_label(rep)
    return rep


def overall_label(rep: QualityReport) -> str:
    """Categorical summary derived from the core regions' reliability labels (no global score):
    'insufficient' (no face, or >= 4 core regions unusable) | 'limited' (>= 3 core regions low/unusable) |
    'usable_with_limitations' (any core region below 'high') | 'good'. A single critical issue (e.g. closed eyes)
    lowers its own regions, not the whole input."""
    if not rep.face_detected:
        return "insufficient"
    rr = rep.region_reliability
    labels = [rr[r]["label"] for r in CORE_REGIONS if r in rr]
    if sum(l == "unusable" for l in labels) >= 4:
        return "insufficient"
    if sum(l in ("low", "unusable") for l in labels) >= 3:
        return "limited"
    if any(l != "high" for l in labels):
        return "usable_with_limitations"
    return "good"
