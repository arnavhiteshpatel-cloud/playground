"""3D face mesh (MediaPipe 478 topology) per analysis + multi-view refinement (see reconstruct/README.md).

Entry points:
    build_reconstruction(records, out_dir=None, options=None, cancel=None) -> (summary dict for result["reconstruction"],
                                                                             pseudo-input dict for fusion | None)
    refine(views) -> dict                          (multiview.refine: bundle adjustment over pose + shape + focal)
    build_mesh_record / write_mesh_json / write_obj (mesh export for the SceneKit viewer)

``records``: per-input dicts with keys input_id, img (ImageInput), face (FaceObservation), pose (CameraPose), kind,
[video_id]. Never a medical-grade scan; statistically inferred vertices are flagged.
"""
from __future__ import annotations

import time
from pathlib import Path
from typing import Optional

import numpy as np

from .mesh import (CAVEATS, FLAG_LEGEND, build_mesh_record, faces_478, validate_mesh_record, write_mesh_json,  # noqa: F401
                   write_obj)
from .multiview import ViewObs, refine, sample_shapes, view_from_analysis  # noqa: F401

MAX_VIEWS = 12
MIN_YAW_SPAN_DEG = 10.0
# Profile/3D measurements for which the multi-view reconstruction reduced the error vs the single-view MediaPipe
# depth (the measure module's raw3d) in EVERY multi-view configuration on the DEVELOPMENT renders (2, 3, 5, 13 views,
# head-turn video; reconstruct/README.md); only these are offered to fusion. Value = dev RMS error over those
# configurations (deg), added in quadrature to the posterior SD as a systematic term (60 configuration x identity rows).
MV3D_MEASUREMENTS: dict = {"facial_convexity_angle_deg": 1.9, "nasofacial_angle_deg": 3.47, "nasomental_angle_deg": 3.76}
MIN_DEPTH_OBSERVED_FRACTION = 0.8
MIN_YAW_SPAN_3D_MEASURES = 30.0     # dev evidence only covers spans >= 30 deg


def _choose_views(records: list[dict]) -> list[dict]:
    """Up to MAX_VIEWS records with a pose, preferring pose diversity (greedy farthest-yaw) then resolution."""
    ok = [r for r in records if r.get("face") is not None and r.get("pose") is not None
          and getattr(r["pose"], "R", None) is not None]
    if len(ok) <= MAX_VIEWS:
        return ok
    ok = sorted(ok, key=lambda r: (abs(r["pose"].yaw), -float(r["face"].meta.get("iod_px") or 0)))
    chosen = [ok[0]]
    while len(chosen) < MAX_VIEWS:
        rest = [r for r in ok if r not in chosen]
        nxt = max(rest, key=lambda r: min(abs(r["pose"].yaw - c["pose"].yaw) + 0.3 * abs(r["pose"].pitch - c["pose"].pitch)
                                          for c in chosen))
        chosen.append(nxt)
    return chosen


def build_reconstruction(records: list[dict], out_dir: Optional[Path] = None, options: Optional[dict] = None,
                         cancel=None) -> tuple[dict, Optional[dict]]:
    opts = dict(options or {})
    t0 = time.perf_counter()
    recs = _choose_views(records)
    if not recs:
        return ({"available": False, "mesh_path": None, "obj_path": None, "observed_vertex_mask": None, "method": None,
                 "caveats": ["no analysed face with a head pose: no 3D reconstruction"]}, None)
    yaws = [float(r["pose"].yaw) for r in recs]
    span = max(yaws) - min(yaws)
    multi = len(recs) >= 2 and span >= MIN_YAW_SPAN_DEG
    if not multi:
        best = sorted(recs, key=lambda r: (abs(r["pose"].yaw) > 20, -float(r["face"].meta.get("iod_px") or 0)))[0]
        recs = [best]
    views = []
    for r in recs:
        group = r.get("video_id") or r["input_id"]
        views.append(view_from_analysis(r["input_id"], r.get("img"), r["face"], r["pose"], group=group))
    res = refine(views, cancel=cancel)
    method = ("multiview_ba_v1 (joint pose + shape + focal bundle adjustment, canonical-face prior, "
              f"{len(views)} views)" if multi else
              "single_view_prior_v1 (one view: observed image positions + average-face depth prior)")
    extra = []
    if not multi:
        if len(records) >= 2:
            extra.append(f"Inputs span only {span:.0f} deg of head turn: depth could not be triangulated; add a "
                         "three-quarter view (~30-45 deg) for a multi-view reconstruction.")
        else:
            extra.append("Single input: all depth (front-to-back) information comes from the average-face prior.")
    if res["diagnostics"].get("status") == "cancelled":
        extra.append("refinement cancelled before convergence")
    views_json = [{k: (float(v) if isinstance(v, (np.floating, float)) else v) for k, v in pv.items() if k not in ("R", "t")}
                  for pv in res["views"]]
    diag = dict(res["diagnostics"])
    diag["focal"] = res["focal"]
    diag["ipd_target_mm"] = res["ipd_target_mm"]
    rec = build_mesh_record(res["X"], res["vertex_sd_mm"], res["flags"], method=method, scale_source=res["scale_source"],
                            n_views=len(views), views=views_json, depth_sd_mm=res["depth_sd_mm"],
                            extra_caveats=extra, diagnostics=diag)
    errs = validate_mesh_record(rec)
    mesh_path = obj_path = None
    if out_dir is not None and not errs:
        d = Path(out_dir) / "reconstruction"
        mesh_path = write_mesh_json(rec, d / "face_mesh.json")
        obj_path = write_obj(rec, d / "face_mesh.obj")
    flags = np.asarray(rec["vertex_flags"])
    summary = {
        "available": not errs, "method": method, "units": "mm", "frame": rec["frame"],
        "mesh_path": str(Path(mesh_path).relative_to(out_dir)) if mesh_path else None,
        "obj_path": str(Path(obj_path).relative_to(out_dir)) if obj_path else None,
        "observed_vertex_mask": rec["observed_vertex_mask"], "depth_observed_mask": rec["depth_observed_mask"],
        "vertex_flag_counts": rec["flag_counts"], "flag_legend": rec["flag_legend"],
        "median_vertex_sd_mm": float(np.median(res["vertex_sd_mm"])),
        "median_vertex_sd_mm_observed_3d": float(np.median(res["vertex_sd_mm"][flags == 2])) if (flags == 2).any() else None,
        "n_views": len(views), "views": views_json, "scale_source": res["scale_source"], "focal": res["focal"],
        "medical_grade": False, "caveats": rec["caveats"], "validation_errors": errs,
        "seconds": round(time.perf_counter() - t0, 3), "multi_view": multi,
    }
    pseudo = None
    if multi and span >= MIN_YAW_SPAN_3D_MEASURES and MV3D_MEASUREMENTS and not opts.get("skip_scoring"):
        try:
            pseudo = _measurement_pseudo_input(res, views)
        except Exception as e:  # noqa: BLE001 - measurement layer optional
            summary["caveats"] = summary["caveats"] + [f"3D-derived measurements unavailable ({type(e).__name__})"]
    summary["measurements_offered"] = [m.id for m in (pseudo or {}).get("measurements", []) if m.value is not None]
    return summary, pseudo


def _measurement_pseudo_input(res: dict, views: list) -> Optional[dict]:
    """Profile/3D measurements from the multi-view shape (MC over the posterior) as a fusion pseudo-input."""
    from ..measure import compute_from_landmarks, get_spec
    from ..measure.landmarks import FaceFrame
    from ..types import MeasurementResult
    S = sample_shapes(res, k=32)
    flags = np.asarray(res["flags"])
    out = []
    for mid in MV3D_MEASUREMENTS:
        try:
            spec = get_spec(mid)
        except Exception:
            continue
        F = FaceFrame(res["X"], kind="frontal3d")
        ids = []
        for lid in spec.get("anatomical_landmarks", []):
            ids += F.indices_for(lid)
        ids = sorted(set(i for i in ids if 0 <= i < 478))
        frac = float(np.mean(flags[ids] == 2)) if ids else 0.0
        try:
            v = float(compute_from_landmarks(mid, res["X"], frame="frontal", mm_per_unit=1.0))
            vs = np.asarray(compute_from_landmarks(mid, S, frame="frontal", mm_per_unit=1.0), float)
        except Exception as e:  # noqa: BLE001
            out.append(MeasurementResult(id=mid, name=spec["name"], region=spec["region"], value=None, unit=spec["unit"],
                                         sd=None, ci95=None, status="not_measurable", reliability="unavailable",
                                         reasons=[f"3D reconstruction: {type(e).__name__}: {e}"], per_input=[],
                                         role=spec.get("role", "descriptive")))
            continue
        vs = vs[np.isfinite(vs)]
        sd_mc = float(np.std(vs, ddof=1)) if vs.size > 2 else 0.0
        sd = float(np.hypot(sd_mc, MV3D_MEASUREMENTS[mid]))
        if frac < MIN_DEPTH_OBSERVED_FRACTION or not np.isfinite(v):
            out.append(MeasurementResult(id=mid, name=spec["name"], region=spec["region"], value=None, unit=spec["unit"],
                                         sd=None, ci95=None, status="not_measurable", reliability="unavailable",
                                         reasons=[f"3D reconstruction: depth of only {100 * frac:.0f} % of the involved "
                                                  "landmarks was triangulated"], per_input=[], role=spec.get("role", "descriptive")))
            continue
        ci = (v - 1.96 * sd, v + 1.96 * sd) if sd is not None else None
        out.append(MeasurementResult(
            id=mid, name=spec["name"], region=spec["region"], value=v, unit=spec["unit"], sd=sd, ci95=ci,
            status="estimated", reliability="moderate",
            reasons=[f"from the multi-view 3D reconstruction ({len(views)} views; depth triangulated for "
                     f"{100 * frac:.0f} % of the involved landmarks); dev-set evaluation only, not yet independently "
                     "validated",
                     f"uncertainty = posterior SD {sd_mc:.2g} combined with the dev-set RMS error "
                     f"{MV3D_MEASUREMENTS[mid]:.2g} {spec['unit']}"],
            per_input=[{"input_id": "mv3d", "value": v, "sd": sd, "method": "3d", "weight": 1.0, "excluded_reason": None}],
            role=spec.get("role", "descriptive")))
    if not out:
        return None
    yaws = [pv["yaw"] for pv in res["views"]]
    return {"input_id": "mv3d", "kind": "reconstruction", "measurements": out, "face": None, "pose": None,
            "normalized": None, "quality": None, "summary": {"source_name": "3D reconstruction"},
            "label": f"multi-view 3D reconstruction ({len(views)} views, yaw {min(yaws):+.0f}..{max(yaws):+.0f} deg)",
            "view_override": {"view_class": "3d", "yaw": None}}
