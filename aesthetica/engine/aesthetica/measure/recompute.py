"""Manual landmark overrides -> recomputed measurements (JSON-RPC ``recompute``, docs/ARCHITECTURE.md section 5).

    recompute(analysis_dir, landmark_overrides) -> updated result dict
        landmark_overrides = {input_id: {landmark_index (int or str, 0..477): [x, y]}}   (original-image px)

Procedure (no detection is re-run):
  1. load ``result.json`` (+ ``inputs/<input_id>_geometry.npz`` when present: TTA landmark samples, visibility,
     frontalised landmarks); validate the overrides (known input with landmarks, index 0..477, finite x/y inside the
     image) - invalid requests raise :class:`OverrideError` (an InputError, code ``invalid_landmark_override``);
  2. apply the overrides to the stored landmarks and to every stored sample: a manual point gets the manual position
     plus a small fixed spread (MANUAL_SD_FRAC_IOD x inter-ocular distance, floor MANUAL_SD_MIN_PX; an ASSUMED
     manual-placement precision, not a measured one) and is excluded from the TTA-calibrated SD inflation;
  3. recompute, for each overridden input, every measurement whose construction uses an overridden landmark
     (measurement_dependencies); others keep their original result. The frontalised landmarks are NOT recomputed for
     an input with overrides (no detection/geometry rerun), so dependent values come from the raw image frame;
  4. re-fuse dependent measurements across inputs (aesthetica.fusion) when the analysis had several inputs;
  5. re-run aesthetics.assess / guidance.generate / recommend.generate on the updated measurement set;
  6. write ``result_manual.json`` and ``overrides.json`` next to ``result.json`` (which is never modified) and return
     the updated result. Changed measurements carry ``manual_override: true`` and ``original`` (the previous value).
"""
from __future__ import annotations

import copy
import datetime as _dt
import json
import math
import os
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Optional

import numpy as np

from ..errors import InputError
from ..types import FaceObservation, MeasurementResult
from . import topology as topo
from .compute import compute_all, result_to_dict
from .landmarks import FaceFrame, load_landmark_map
from .registry import measurement_specs

MANUAL_SD_FRAC_IOD = 0.005      # assumed manual placement precision: 0.5 % of the inter-ocular distance (not measured)
MANUAL_SD_MIN_PX = 0.5
DEFAULT_K = 8


class OverrideError(InputError):
    """Invalid ``recompute`` request (bad analysis directory or landmark overrides)."""
    code = "invalid_landmark_override"


# ------------------------------------------------------------------------------------------------ helpers
def _iod(L: np.ndarray) -> float:
    r = 0.5 * (L[33, :2] + L[133, :2])
    l = 0.5 * (L[263, :2] + L[362, :2])
    return float(np.linalg.norm(l - r))


def measurement_dependencies(spec: dict, lmap: Optional[dict] = None) -> set:
    """MediaPipe landmark indices a measurement's construction uses directly (anatomical landmarks + fixed index sets
    of the formula: normalisers, symmetry subsets/midline, face-oval levels, iris scale for absolute values)."""
    lmap = lmap if lmap is not None else load_landmark_map()
    F = SimpleNamespace(lmap=lmap)
    idx: set = set()

    def from_lid(lid):
        c = (lmap.get(lid) or {}).get("mediapipe_construction") or {}
        t = c.get("type")
        if t == "index":
            idx.add(int(c["index"]))
        elif t in ("midpoint", "mean", "extreme"):
            idx.update(int(i) for i in c["indices"])
        elif t == "widest_pair":
            r = [int(i) for i in c["indices"]]
            idx.update(r)
            idx.update(int(topo.SYMMETRY_PERM[i]) for i in r)
        elif t == "contour_at":
            idx.update(int(i) for i in c["contour"])
            from_lid(c["at"])

    for lid in spec.get("anatomical_landmarks", []):
        from_lid(lid)
    fn = spec.get("compute")
    p = spec.get("compute_params") or {}
    bio = {33, 263}
    if fn in ("vertical_gap_ratio", "brow_thickness_ratio", "pair_height_difference", "brow_height_difference",
              "midline_offset", "procrustes_asymmetry"):
        idx |= bio
        for lid in (p.get("normalizer") or []):
            if isinstance(lid, str):
                from_lid(lid)
    if fn in ("midline_offset", "hemiface_width_asymmetry"):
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
    if fn == "vertical_offset_ratio":
        for lid in (p.get("normalizer") or ("sn", "me")):
            from_lid(lid)
    if spec.get("absolute_scale_required"):
        idx.update([469, 471, 474, 476, 33, 133, 159, 145, 263, 362, 386, 374])   # iris scale + eye-open gate
    return idx


def _validate(result: dict, overrides: Any) -> dict:
    if not isinstance(overrides, dict) or not overrides:
        raise OverrideError("landmark_overrides must be a non-empty object {input_id: {landmark_index: [x, y]}}")
    inputs = {e.get("input_id"): e for e in result.get("inputs") or []}
    problems = []
    clean: dict = {}
    for iid, pts in overrides.items():
        e = inputs.get(iid)
        if e is None:
            problems.append(f"unknown input_id '{iid}' (known: {', '.join(map(str, inputs))})")
            continue
        if e.get("landmarks") is None:
            problems.append(f"input '{iid}' has no stored landmarks (no face was analysed)")
            continue
        if not isinstance(pts, dict) or not pts:
            problems.append(f"input '{iid}': overrides must be a non-empty object {{landmark_index: [x, y]}}")
            continue
        W, H = e.get("width"), e.get("height")
        out = {}
        for k, xy in pts.items():
            try:
                i = int(str(k).strip())
                if str(i) != str(k).strip() and not isinstance(k, int):
                    raise ValueError
            except (TypeError, ValueError):
                problems.append(f"input '{iid}': landmark index '{k}' is not an integer")
                continue
            if not 0 <= i < topo.N_LANDMARKS:
                problems.append(f"input '{iid}': landmark index {i} outside 0..{topo.N_LANDMARKS - 1}")
                continue
            if not isinstance(xy, (list, tuple)) or len(xy) != 2:
                problems.append(f"input '{iid}' landmark {i}: expected [x, y]")
                continue
            try:
                x, y = float(xy[0]), float(xy[1])
            except (TypeError, ValueError):
                problems.append(f"input '{iid}' landmark {i}: coordinates must be numbers")
                continue
            if not (math.isfinite(x) and math.isfinite(y)):
                problems.append(f"input '{iid}' landmark {i}: coordinates must be finite")
                continue
            if W is not None and H is not None and not (0.0 <= x <= float(W) and 0.0 <= y <= float(H)):
                problems.append(f"input '{iid}' landmark {i}: ({x:.1f}, {y:.1f}) outside the image (0..{W} x 0..{H} px)")
                continue
            out[i] = (x, y)
        if out:
            clean[iid] = out
    if problems:
        raise OverrideError("invalid landmark overrides: " + "; ".join(problems), details={"problems": problems})
    return clean


def _load_npz(adir: Path, result: dict, iid: str) -> dict:
    for a in (result.get("artifacts") or {}).get("geometry") or []:
        if a.get("input_id") == iid:
            p = adir / a["path"]
            if p.is_file():
                return dict(np.load(p, allow_pickle=False))
    p = adir / "inputs" / f"{iid}_geometry.npz"
    return dict(np.load(p, allow_pickle=False)) if p.is_file() else {}


def _face_with_overrides(e: dict, g: dict, ov: dict, seed: int = 0) -> tuple[FaceObservation, list[str]]:
    notes = []
    L = np.asarray(g.get("landmarks") if g.get("landmarks") is not None else e["landmarks"], dtype=np.float64).copy()
    S = g.get("landmark_samples")
    if S is not None and np.ndim(S) == 3 and len(S) >= 2:
        S = np.asarray(S, dtype=np.float64).copy()
    else:   # no stored samples: rebuild a spread from the stored per-landmark SD (independent axes)
        sd = np.asarray(g.get("landmark_sd") if g.get("landmark_sd") is not None else e.get("landmark_sd") or np.full((478, 2), np.nan), float)
        rng = np.random.default_rng(seed)
        S = np.repeat(L[None], DEFAULT_K, axis=0)
        if np.isfinite(sd).any():
            S[:, :, :2] += rng.normal(0.0, 1.0, (DEFAULT_K, L.shape[0], 2)) * np.nan_to_num(sd)[None]
            notes.append("landmark samples rebuilt from the stored per-landmark SD (TTA samples not stored)")
        else:
            S = L[None].copy()
    msd = max(MANUAL_SD_MIN_PX, MANUAL_SD_FRAC_IOD * _iod(L))
    rng = np.random.default_rng(seed + 1)
    for i, (x, y) in ov.items():
        L[i, 0], L[i, 1] = x, y
        S[:, i, 0] = x + rng.normal(0.0, msd, len(S))
        S[:, i, 1] = y + rng.normal(0.0, msd, len(S))
        if len(S) > 1:   # keep the sample mean exactly at the manual position
            S[:, i, 0] += x - S[:, i, 0].mean()
            S[:, i, 1] += y - S[:, i, 1].mean()
    vis = g.get("visibility")
    vis = np.asarray(vis if vis is not None else (e.get("visibility") or np.ones(478)), dtype=np.float64).copy()
    vis[list(ov)] = 1.0          # the user placed (i.e. saw) these landmarks
    bs = dict(((e.get("expression") or {}).get("blendshapes_top") or {}))
    notes.append(f"{len(ov)} landmark(s) placed manually (assumed placement SD {msd:.2f} px)")
    face = FaceObservation(input_id=e["input_id"], face_index=0, n_faces_in_image=int(e.get("n_faces") or 1),
                           bbox=tuple(e.get("bbox") or (0, 0, 0, 0)), landmarks=L,
                           landmark_sd=np.full((478, 2), np.nan), landmark_samples=S, visibility=vis, blendshapes=bs,
                           mp_transform=None, meta={"manual_landmark_indices": sorted(ov), "manual_sd_px": msd,
                                                    "iod_px": _iod(L)})
    return face, notes


def _pose_from_json(e: dict) -> Optional[dict]:
    p = e.get("pose")
    if not p:
        return None
    cam = e.get("camera") or {}
    return {"yaw": p.get("yaw", 0.0), "pitch": p.get("pitch", 0.0), "roll": p.get("roll", 0.0), "view_class": p.get("view_class"),
            "f35_source": cam.get("f35_source") or "", "distance_m": cam.get("distance_m") or {},
            "meta": {"exif_trusted": cam.get("exif_trusted"), "iris_scale": cam.get("iris_scale") or {}}}


def _quality_from_json(e: dict) -> dict:
    q = e.get("quality") or {}
    return {"issues": list(q.get("issues") or []), "metrics": q.get("metrics") or {},
            "region_reliability": e.get("region_reliability") or {}}


def _entry_result(m: dict, entry: dict) -> MeasurementResult:
    """Per-input result rebuilt from a fused measurement's per_input entry (for re-fusion)."""
    v = entry.get("value")
    st = entry.get("status") or ("measured" if v is not None else "not_measurable")
    rel = entry.get("reliability") or (m.get("reliability") if v is not None else "unavailable")
    return MeasurementResult(id=m["id"], name=m.get("name", m["id"]), region=m.get("region", "overall"), value=v, unit=m.get("unit", ""),
                             sd=entry.get("sd"), ci95=None, status=st if v is not None else "not_measurable",
                             reliability=rel if v is not None else "unavailable",
                             reasons=[entry["excluded_reason"]] if entry.get("excluded_reason") else [],
                             per_input=[dict(entry, weight=1.0, excluded_reason=None)] if v is not None else [], role=m.get("role", "descriptive"))


def _uses_appearance(assessment: dict) -> bool:
    comps = (assessment or {}).get("components") or []
    return any((c or {}).get("id") == "holistic_appearance" for c in comps)


# ------------------------------------------------------------------------------------------------ main
def recompute(analysis_dir: str, landmark_overrides: dict, options: Optional[dict] = None) -> dict:
    adir = Path(analysis_dir)
    rpath = adir / "result.json"
    if not rpath.is_file():
        raise OverrideError(f"no result.json in '{analysis_dir}'", code="not_found")
    try:
        original = json.loads(rpath.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise OverrideError(f"result.json unreadable ({e})", code="corrupted")
    ov = _validate(original, landmark_overrides)
    res = copy.deepcopy(original)
    inputs = {e["input_id"]: e for e in res.get("inputs") or []}
    specs = {s["id"]: s for s in measurement_specs()}
    lmap = load_landmark_map()
    deps = {mid: measurement_dependencies(s, lmap) for mid, s in specs.items()}
    limitations = []
    # ---- per-input recomputation
    new_per_input: dict[str, dict] = {}
    affected: set = set()
    for iid, pts in ov.items():
        e = inputs[iid]
        g = _load_npz(adir, original, iid)
        face, notes = _face_with_overrides(e, g, pts)
        ids = [mid for mid, d in deps.items() if d & set(pts) and specs[mid]["compute"] not in ("profile_silhouette_only",)]
        affected |= set(ids)
        img = SimpleNamespace(input_id=iid, width=e.get("width"), height=e.get("height"))
        rs = compute_all(img, face, _pose_from_json(e), None, _quality_from_json(e), measure_ids=ids)
        for r in rs:
            r.reasons = list(r.reasons) + notes + ["manual landmark override: frontalised landmarks not recomputed - value from "
                                                   "the raw image frame with the manually placed landmark(s)"]
        new_per_input[iid] = {r.id: r for r in rs}
        # keep the summary landmarks in sync (inputs_summary for the downstream stages)
        L = np.asarray(e["landmarks"], dtype=float)
        for i, (x, y) in pts.items():
            L[i, 0], L[i, 1] = x, y
        e["landmarks"] = L.tolist()
        e["manual_landmarks"] = {str(i): [x, y] for i, (x, y) in sorted(pts.items())}
        if not (e.get("expression") or {}).get("blendshapes_top"):
            limitations.append(f"{iid}: no stored blendshapes - expression gating not applied in the recomputation")
    # ---- merge into the measurement list (re-fuse when several inputs contributed)
    meas = res.get("measurements") or []
    by_id = {m["id"]: i for i, m in enumerate(meas)}
    n_inputs = len([e for e in res.get("inputs") or [] if e.get("landmarks") is not None])
    fused_new: dict[str, MeasurementResult] = {}
    if n_inputs > 1 and affected:
        try:
            from ..fusion import fuse_with_report
            per_input = []
            for iid, e in inputs.items():
                if e.get("landmarks") is None:
                    continue
                ms = []
                for mid in affected:
                    if iid in new_per_input and mid in new_per_input[iid]:
                        ms.append(new_per_input[iid][mid])
                    elif mid in by_id:
                        m = meas[by_id[mid]]
                        ent = next((x for x in m.get("per_input") or [] if x.get("input_id") == iid and "status" in x), None) or \
                            next((x for x in m.get("per_input") or [] if x.get("input_id") == iid), None)
                        if ent is not None:
                            ms.append(_entry_result(m, ent))
                per_input.append({"input_id": iid, "measurements": ms, "face": None, "pose": _pose_from_json(e), "normalized": None,
                                  "quality": None, "kind": e.get("kind", "image"), "summary": e})
            fused, _rep = fuse_with_report(per_input)
            fused_new = {m.id: m for m in fused}
        except Exception as ex:  # noqa: BLE001
            limitations.append(f"re-fusion failed ({type(ex).__name__}: {str(ex)[:120]}); values from the overridden input only")
    if not fused_new:
        for iid in new_per_input:
            for mid, r in new_per_input[iid].items():
                fused_new.setdefault(mid, r)
    changed = []
    for mid in sorted(affected):
        r = fused_new.get(mid)
        if r is None:
            continue
        d = result_to_dict(r)
        old = meas[by_id[mid]] if mid in by_id else None
        if old is not None:
            for k in ("reference", "percentile_claim", "interpretation"):
                if old.get(k) is not None:
                    d[k] = old[k]
            d["original"] = {k: old.get(k) for k in ("value", "sd", "ci95", "status", "reliability", "geometry")}
            if old.get("geometry") and not d.get("geometry"):
                d["geometry"] = old["geometry"]
        d["manual_override"] = True
        if mid in by_id:
            meas[by_id[mid]] = d
        else:
            meas.append(d)
        changed.append(mid)
    res["measurements"] = meas
    # ---- downstream stages
    opts = dict(res.get("options") or {})
    a_opts = {k: opts.get(k) for k in ("sex_presentation", "frameworks", "user_prefs")}
    a_opts["sex_presentation"] = a_opts.get("sex_presentation") or "unspecified"
    summary = res.get("inputs") or []
    features = {}
    for e in summary:
        if e.get("landmarks") is None:
            continue
        src = adir / "inputs" / str(e.get("source_name") or "")
        if e.get("source_name") and src.is_file():
            try:
                from ..aesthetics import input_features
                from ..io import load_image
                img = load_image(str(src), input_id=e["input_id"])
                if img.width == e.get("width") and img.height == e.get("height"):
                    face = SimpleNamespace(landmarks=np.asarray(e["landmarks"], float))
                    features[e["input_id"]] = input_features(img, face, None)
            except Exception as ex:  # noqa: BLE001
                limitations.append(f"{e['input_id']}: appearance features not recomputed ({type(ex).__name__})")
    prev = original.get("assessment") or {}
    reuse_prev = _uses_appearance(prev) and len(features) < len([e for e in summary if e.get("landmarks") is not None])
    try:
        from ..aesthetics import assess
        if reuse_prev:
            assessment = copy.deepcopy(prev)
            assessment.setdefault("limitations", []).append(
                "Manual landmark override: the image-model (appearance) assessment was reused unchanged - the original photo "
                "is not stored with the analysis and the appearance embedding depends on the landmarks only through the "
                "face crop; measurements, guidance and recommendations were recomputed.")
            regions = res.get("regions") or []
        else:
            a_inputs = [dict(e, aesthetic_features=features.get(e.get("input_id"))) for e in summary]
            assessment = assess(res["measurements"], a_inputs, a_opts)
            regions = assessment.pop("regions", None) or [] if isinstance(assessment, dict) else []
            if features:
                limitations.append("appearance features recomputed from the stored original photo(s)")
        res["assessment"], res["regions"] = assessment, regions
    except Exception as ex:  # noqa: BLE001
        limitations.append(f"assessment not recomputed ({type(ex).__name__}: {str(ex)[:120]}); previous assessment kept")
    try:
        from ..guidance import generate as g_generate
        res["guidance"] = list(g_generate(summary, res["measurements"], res.get("assessment")) or [])
    except Exception as ex:  # noqa: BLE001
        limitations.append(f"guidance not recomputed ({type(ex).__name__})")
    try:
        from ..recommend import generate as r_generate
        res["recommendations"] = list(r_generate(res["measurements"], res.get("regions"), res.get("assessment"), a_opts) or [])
    except Exception as ex:  # noqa: BLE001
        limitations.append(f"recommendations not recomputed ({type(ex).__name__})")
    # ---- write
    stamp = _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds")
    res["manual_overrides"] = {"applied_at": stamp, "overrides": {iid: {str(i): list(xy) for i, xy in sorted(p.items())} for iid, p in ov.items()},
                               "changed_measurements": changed, "original_result": "result.json",
                               "manual_sd_model": f"max({MANUAL_SD_MIN_PX} px, {MANUAL_SD_FRAC_IOD} x inter-ocular distance) - assumed"}
    res["limitations"] = list(res.get("limitations") or []) + [
        f"Manual landmark overrides applied to {', '.join(sorted(ov))}: {len(changed)} measurement(s) recomputed "
        "(flagged manual_override)."] + limitations
    from ..jsonutil import to_jsonable
    res = to_jsonable(res)
    out = adir / "result_manual.json"
    tmp = out.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(res, indent=1, allow_nan=False), encoding="utf-8")
    os.replace(tmp, out)
    (adir / "overrides.json").write_text(json.dumps({"schema_version": "1.0", "created_at": stamp,
                                                     "landmark_overrides": res["manual_overrides"]["overrides"]}, indent=1),
                                         encoding="utf-8")
    res["result_path"] = str(out)
    return res
