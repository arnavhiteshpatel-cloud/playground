"""DEVELOPMENT-ONLY evaluation of single- vs multi-view 3D landmark reconstruction against harness ground truth.

Uses only the DEVELOPMENT split (identities base, id01, id02, id03): ``validation/out/datasets/dev`` yaw_sweep renders
(f35 50 mm, 0.8 m, 960x1280, yaw -60..60 step 10) and the rendered head-turn videos of ``video._dev_synth``.
Never touches held-out data. Outputs (git-ignored): ``validation/out/multiview_dev/results/``.

Error protocol
--------------
GT = harness 3D landmarks (``p_head_m``: MediaPipe frontal semantics back-projected onto the scan), converted to the
engine head frame (mm; X subject-left, Y down, Z into the head). Each estimate is similarity-aligned (Umeyama with
scale) to GT on the harness ``stable_core`` landmarks (well-defined, non-silhouette, non-eye points); errors are
reported on the same set: 3D Euclidean, depth-only |dZ| and lateral |dXY| (mm). A separate rigid alignment keeps the
method's own scale to report the scale error. Derived measurements are evaluated with
``measure.compute_from_landmarks(frame="frontal")`` on estimate and GT alike (profile/3D measurements and frontal
ratios); mm-valued measurements are compared after the similarity alignment (scale removed).

Run:  python -m aesthetica.reconstruct._dev_eval cache      # detect + pose on the dev yaw sweep (cached)
      python -m aesthetica.reconstruct._dev_eval eval       # tables -> results/multiview_eval.{json,md}
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT / "validation" / "out" / "multiview_dev"
CACHE = OUT / "cache"
RES = OUT / "results"
DEV_IDS = ("base", "id01", "id02", "id03")
YAWS = (-60, -50, -40, -30, -20, -10, 0, 10, 20, 30, 40, 50, 60)
TTA = 8


def _sys_path():
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))


def gt_to_engine_mm(p_head_m: np.ndarray) -> np.ndarray:
    """Harness head frame (m; x subject-left, y up, z towards camera) -> engine head frame (mm; Y down, Z into head)."""
    return np.asarray(p_head_m, float) * np.array([1.0, -1.0, -1.0]) * 1000.0


# ------------------------------------------------------------------------------------------------ per-view analysis
def analyse_image(path_or_img, input_id: str, tta: int = TTA) -> dict | None:
    from aesthetica.io import load_image
    from aesthetica.detect import detect_faces
    from aesthetica.geometry import estimate_camera_pose, normalize_face, normalize_mp3d
    img = load_image(str(path_or_img), input_id) if not hasattr(path_or_img, "rgb") else path_or_img
    faces = detect_faces(img, tta=tta)
    if not faces:
        return None
    face = faces[0]
    pose = estimate_camera_pose(img, face)
    nf = normalize_face(img, face, pose)
    mp3 = normalize_mp3d(face)
    foc = pose.meta["focal"]["posterior"]
    return {"landmarks": face.landmarks, "landmark_sd": face.landmark_sd, "landmark_samples": face.landmark_samples,
            "visibility": face.visibility, "R": pose.R, "t": pose.t, "f_px": pose.f_px, "f_px_sd": pose.f_px_sd,
            "f_log_sd": foc.get("log_sd", 0.3), "cx": pose.cx, "cy": pose.cy, "yaw": pose.yaw, "pitch": pose.pitch,
            "roll": pose.roll, "f35": pose.f35, "W": img.width, "H": img.height,
            "norm": nf.landmarks_frontal, "norm_units": nf.units, "mp3d": mp3.landmarks_frontal,
            "blendshapes": json.dumps(face.blendshapes), "iod_px": face.meta.get("iod_px")}


def cache_yaw_sweep(ids=DEV_IDS):
    _sys_path()
    from validation.harness.dataset import Dataset
    ds = Dataset("dev")
    CACHE.mkdir(parents=True, exist_ok=True)
    for rec in ds.records(experiment="yaw_sweep"):
        if rec.identity not in ids:
            continue
        p = CACHE / f"{rec.item_id}.npz"
        if p.exists():
            continue
        t0 = time.time()
        a = analyse_image(rec.image_path, rec.item_id)
        if a is None:
            print("no face", rec.item_id)
            continue
        np.savez_compressed(p, **{k: np.asarray(v) for k, v in a.items()})
        print(rec.item_id, f"{time.time() - t0:.2f}s", flush=True)


def load_cached(item_id: str) -> dict | None:
    p = CACHE / f"{item_id}.npz"
    if not p.exists():
        return None
    d = dict(np.load(p, allow_pickle=False))
    for k in ("f_px", "f_px_sd", "f_log_sd", "cx", "cy", "yaw", "pitch", "roll", "f35", "W", "H", "iod_px"):
        if k in d:
            d[k] = float(d[k])
    return d


def to_view(d: dict, input_id: str, group: str | None = None):
    from .multiview import ViewObs
    return ViewObs(input_id=input_id, uv=d["landmarks"][:, :2], sd=d["landmark_sd"], vis=d["visibility"],
                   f_px=d["f_px"], f_log_sd=max(d["f_log_sd"], 0.02), cx=d["cx"], cy=d["cy"], R=d["R"], t=d["t"],
                   group=group or input_id, width=int(d["W"]), height=int(d["H"]),
                   meta={"yaw": d["yaw"], "pitch": d["pitch"], "roll": d["roll"], "f35": d["f35"]})


# ------------------------------------------------------------------------------------------------ metrics
def similarity_errors(X: np.ndarray, Xgt: np.ndarray, core: np.ndarray) -> dict:
    from aesthetica.geometry.shape import umeyama
    s, R, t = umeyama(X[core], Xgt[core])
    Xa = (s * (R @ X.T)).T + t
    e = Xa - Xgt
    e3 = np.linalg.norm(e[core], axis=1)
    sr, Rr, tr = umeyama(X[core], Xgt[core], with_scale=False)
    return {"median_mm": float(np.median(e3)), "mean_mm": float(np.mean(e3)), "p90_mm": float(np.percentile(e3, 90)),
            "depth_median_mm": float(np.median(np.abs(e[core, 2]))),
            "lateral_median_mm": float(np.median(np.linalg.norm(e[core, :2], axis=1))),
            "scale_factor": float(s), "aligned": Xa, "per_landmark": np.linalg.norm(e, axis=1)}


def measurement_ids() -> tuple[list[str], list[str]]:
    from aesthetica.measure import measurement_specs
    specs = measurement_specs()
    prof = [s["id"] for s in specs if s.get("dims") == "3d"]
    fr = [s["id"] for s in specs if s.get("dims") != "3d" and s.get("view") == "frontal"
          and not s.get("absolute_scale_required")]
    return prof, fr


def measure_all(L: np.ndarray, ids: list[str]) -> dict:
    from aesthetica.measure import compute_from_landmarks
    out = {}
    for mid in ids:
        try:
            v = compute_from_landmarks(mid, L, frame="frontal", mm_per_unit=1.0)
            out[mid] = float(v) if np.isfinite(v) else None
        except Exception:
            out[mid] = None
    return out


def _angle_like(mid: str) -> bool:
    return mid.endswith("_deg")


def meas_errors(est: dict, gt: dict) -> dict:
    out = {}
    for k, g in gt.items():
        e = est.get(k)
        if e is None or g is None:
            continue
        out[k] = abs(e - g)
    return out


# ------------------------------------------------------------------------------------------------ main evaluation
VIEW_SETS = {
    "1 view (yaw 0)": (0,),
    "1 view (yaw 30)": (30,),
    "2 views (0, +30)": (0, 30),
    "2 views (-20, +20)": (-20, 20),
    "2 views (-30, +30)": (-30, 30),
    "3 views (-30, 0, +30)": (-30, 0, 30),
    "5 views (-40..+40 step 20)": (-40, -20, 0, 20, 40),
    "5 views (-60, -30, 0, 30, 60)": (-60, -30, 0, 30, 60),
    "13 views (-60..+60 step 10)": YAWS,
}


def evaluate(ids=DEV_IDS, include_video: bool = True) -> dict:
    _sys_path()
    from validation.harness.dataset import Dataset
    from aesthetica.geometry.shape import ipd_proxy
    from . import multiview as mv
    ds = Dataset("dev")
    prof_ids, fr_ids = measurement_ids()
    rows = []
    meas_rows = []
    for ident in ids:
        recs = {int(r.d["view"].get("yaw", 0)): r for r in ds.records(experiment="yaw_sweep", identity=ident)}
        cached = {y: load_cached(recs[y].item_id) for y in YAWS if y in recs}
        g = recs[0].gt()
        Xgt = gt_to_engine_mm(g["p_head_m"])
        core = g["stable_core"].astype(bool)
        gt_prof = measure_all(Xgt, prof_ids)
        gt_fr = measure_all(Xgt, fr_ids)
        true_f = float(recs[0].K[0, 0])

        def record(method, X, extra=None):
            if X is None:
                return
            e = similarity_errors(X, Xgt, core)
            Xa = e.pop("aligned")
            e.pop("per_landmark")
            rows.append({"identity": ident, "method": method, **e, **(extra or {})})
            mp = meas_errors(measure_all(Xa, prof_ids), gt_prof)
            mf = meas_errors(measure_all(Xa, fr_ids), gt_fr)
            meas_rows.append({"identity": ident, "method": method, "profile": mp, "frontal": mf})

        # single-view baselines from the frontal (yaw 0) and yaw 30 photos
        for y in (0, 30):
            d = cached.get(y)
            if d is None:
                continue
            Xn = d["norm"] * (63.0 if str(d["norm_units"]) == "ipd" else 1.0)
            record(f"single view yaw {y}: back-projection, canonical depth (geometry.normalize_face)", Xn)
            Xm = d["mp3d"] * 63.0
            record(f"single view yaw {y}: MediaPipe 3D landmarks (normalize_mp3d)", Xm)
        for name, ys in VIEW_SETS.items():
            vs = [to_view(cached[y], f"y{y}") for y in ys if cached.get(y) is not None]
            if not vs:
                continue
            # the yaw sweep is one camera: share the focal (one group) - realistic for a burst/video,
            # separate groups for independent photos (reported both)
            for mode in ("separate", "shared", "exif"):
                if len(vs) == 1 and mode == "shared":
                    continue
                if mode == "exif":   # oracle: true focal given as EXIF would (3 % prior SD), shared camera
                    vv = [mv.ViewObs(**{**v.__dict__, "group": "cam", "f_px": true_f, "f_log_sd": 0.03}) for v in vs]
                else:
                    vv = [mv.ViewObs(**{**v.__dict__, "group": "cam" if mode == "shared" else v.group}) for v in vs]
                t0 = time.perf_counter()
                res = mv.refine(vv)
                dt = time.perf_counter() - t0
                fo = res["focal"][0]
                label = {"separate": "", "shared": " shared focal", "exif": " true focal (EXIF-like)"}[mode]
                record(f"BA {name}" + label, res["X"],
                       {"seconds": dt, "f_px_est": fo["f_px"], "f_px_true": true_f,
                        "n_observed_3d": int((res["flags"] == 2).sum()), "n_inferred": int((res["flags"] == 0).sum()),
                        "median_vertex_sd_mm": float(np.median(res["vertex_sd_mm"][core]))})
        # video
        if include_video:
            vrow = evaluate_video(ident, Xgt, core, prof_ids, fr_ids, gt_prof, gt_fr)
            for r in vrow.get("rows", []):
                rows.append(r)
            for r in vrow.get("meas", []):
                meas_rows.append(r)
    return {"rows": rows, "meas": meas_rows}


def evaluate_video(ident, Xgt, core, prof_ids, fr_ids, gt_prof, gt_fr) -> dict:
    """Head-turn video (if rendered for this identity): selected frames -> full-res TTA analysis -> BA."""
    from aesthetica.video import analyze_video
    from . import multiview as mv
    d = OUT / "head_turn" / ident
    mp4 = d / f"head_turn_{ident}.mp4"
    if not mp4.exists():
        return {}
    rows, meas = [], []
    for max_frames in (8, 16):
        t0 = time.perf_counter()
        sel = analyze_video(str(mp4), max_frames=max_frames, video_id="vid0")
        t_sel = time.perf_counter() - t0
        views = []
        t1 = time.perf_counter()
        for fr in sel.frames:
            a = analyse_image(fr, fr.input_id)
            if a is not None:
                views.append(to_view(a, fr.input_id, group="vid0"))
        t_an = time.perf_counter() - t1
        for label, vs in ((f"video: {len(views)} selected frames, BA shared focal", views),
                          ("video: best frontal selected frame only, BA", views[:1])):
            if not vs:
                continue
            t2 = time.perf_counter()
            res = mv.refine(vs)
            dt = time.perf_counter() - t2
            e = similarity_errors(res["X"], Xgt, core)
            Xa = e.pop("aligned")
            e.pop("per_landmark")
            rows.append({"identity": ident, "method": label + f" (max_frames={max_frames})", **e, "seconds": dt,
                         "selection_seconds": t_sel, "analysis_seconds": t_an,
                         "f_px_est": res["focal"][0]["f_px"], "n_observed_3d": int((res["flags"] == 2).sum()),
                         "selected_yaws": [round(float(v.meta["yaw"]), 1) for v in vs]})
            meas.append({"identity": ident, "method": label + f" (max_frames={max_frames})",
                         "profile": meas_errors(measure_all(Xa, prof_ids), gt_prof),
                         "frontal": meas_errors(measure_all(Xa, fr_ids), gt_fr)})
    return {"rows": rows, "meas": meas}


def summarise(out: dict) -> str:
    import collections
    rows = out["rows"]
    by = collections.OrderedDict()
    for r in rows:
        by.setdefault(r["method"], []).append(r)
    lines = ["| method | n ids | 3D median (mm) | 3D mean | 3D p90 | depth median | lateral median | scale | time (s) |",
             "|---|---|---|---|---|---|---|---|---|"]
    for m, rs in by.items():
        f = lambda k: np.mean([x[k] for x in rs if x.get(k) is not None]) if any(x.get(k) is not None for x in rs) else float("nan")
        lines.append(f"| {m} | {len(rs)} | {f('median_mm'):.2f} | {f('mean_mm'):.2f} | {f('p90_mm'):.2f} | "
                     f"{f('depth_median_mm'):.2f} | {f('lateral_median_mm'):.2f} | {f('scale_factor'):.3f} | "
                     f"{f('seconds') if any('seconds' in x for x in rs) else float('nan'):.2f} |")
    # measurements
    mby = collections.OrderedDict()
    for r in out["meas"]:
        mby.setdefault(r["method"], []).append(r)
    lines += ["", "Derived-measurement mean absolute error (averaged over identities; deg for angles, ratio units else)", "",
              "| method | profile/3D angles (deg) | profile ratios | frontal ratios (x100 for indices) | frontal angles (deg) |",
              "|---|---|---|---|---|"]
    for m, rs in mby.items():
        pa = [v for r in rs for k, v in r["profile"].items() if _angle_like(k)]
        pr = [v for r in rs for k, v in r["profile"].items() if not _angle_like(k) and not k.endswith("_mm")]
        fa = [v for r in rs for k, v in r["frontal"].items() if _angle_like(k)]
        fr = [v for r in rs for k, v in r["frontal"].items() if not _angle_like(k)]
        g = lambda a: f"{np.mean(a):.3f} (n={len(a)})" if a else "-"
        lines.append(f"| {m} | {g(pa)} | {g(pr)} | {g(fr)} | {g(fa)} |")
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("what", choices=["cache", "eval"])
    ap.add_argument("--ids", default=",".join(DEV_IDS))
    ap.add_argument("--no-video", action="store_true")
    a = ap.parse_args(argv)
    ids = tuple(x for x in a.ids.split(",") if x in DEV_IDS)
    if a.what == "cache":
        cache_yaw_sweep(ids)
        return
    out = evaluate(ids, include_video=not a.no_video)
    RES.mkdir(parents=True, exist_ok=True)
    (RES / "multiview_eval.json").write_text(json.dumps(out, indent=1, default=float))
    md = summarise(out)
    (RES / "multiview_eval.md").write_text(md + "\n")
    print(md)


if __name__ == "__main__":
    main()
