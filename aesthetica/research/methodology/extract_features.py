"""Task 1 - feature extraction on the rated datasets (Team 9, methodology).

Runs the engine's per-input stages (io -> detect (TTA) -> geometry -> segment -> quality -> measure) exactly as
``aesthetica.pipeline`` does, and caches per image under data/derived/features/ (git-ignored):

  <key>.json : input summary (pipeline._input_json: landmarks, pose, camera, expression, quality metrics, region
               reliability), measurements (registry), skin statistics (aesthetics.skin), timings, errors
  <key>.npz  : landmarks (478,3), landmark_sd, landmark_samples (K,478,3), visibility, normalised frontal
               landmarks + samples, blendshapes

Usage:  .venv/bin/python research/methodology/extract_features.py [--workers 3] [--tta 8] [--sets london_nf,...]
Failures are recorded in data/derived/features/failures.jsonl.  Re-running skips cached images.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "engine"))
DATA = ROOT / "data"
OUT = DATA / "derived" / "features"

LONDON_POSES = {  # set id -> (subdir, suffix)
    "london_nf": ("neutral_front", "03"),
    "london_sf": ("smiling_front", "08"),
    "london_nl3": ("neutral_left_3quarter", "02"),
    "london_nr3": ("neutral_right_3quarter", "04"),
    "london_sl3": ("smiling_left_3quarter", "07"),
    "london_sr3": ("smiling_right_3quarter", "09"),
}


def build_jobs(sets: list[str]) -> list[tuple[str, str, str]]:
    jobs = []
    for s in sets:
        if s in LONDON_POSES:
            sub, _ = LONDON_POSES[s]
            d = DATA / "face_research_lab_london" / "images" / sub
            for p in sorted(d.glob("*.jpg")):
                jobs.append((s, p.stem.split("_")[0], str(p)))
        elif s == "3dsk":
            for sex in ("female", "male"):
                d = DATA / "3dsk_face_set" / "images" / sex
                for p in sorted(d.glob("*.jpg")):
                    jobs.append((s, p.stem, str(p)))
        else:
            raise SystemExit(f"unknown set {s}")
    return jobs


def run_one(job, tta: int) -> dict:
    import numpy as np
    from aesthetica import pipeline as P
    from aesthetica.io import load_image
    from aesthetica.jsonutil import to_jsonable
    from aesthetica.aesthetics.skin import skin_stats

    set_id, face_id, path = job
    key = f"{set_id}__{face_id}"
    jpath, npath = OUT / f"{key}.json", OUT / f"{key}.npz"
    if jpath.exists() and npath.exists():
        return {"key": key, "status": "cached"}
    t0 = time.perf_counter()
    ctx = P._Ctx(None, None, 1)
    opts = dict(P.DEFAULT_OPTIONS)
    opts["tta"] = tta
    img = load_image(path, "img0")
    rec = {"input_id": "img0", "kind": "image", "source_path": path, "img": img, "error": None}
    P._analyze_input(0, rec, opts, ctx)
    inp = P._input_json(rec)
    out = {"key": key, "set": set_id, "face_id": face_id, "path": os.path.relpath(path, ROOT),
           "usable": bool(rec.get("usable")), "reasons": rec.get("reasons"), "limitations": ctx.limitations,
           "stage_log": ctx.stage_log, "input": inp,
           "measurements": [to_jsonable(m) for m in (rec.get("measurements") or [])]}
    arrays = {}
    face = rec.get("face")
    if face is not None:
        arrays.update(landmarks=face.landmarks, landmark_sd=face.landmark_sd, landmark_samples=face.landmark_samples,
                      visibility=face.visibility,
                      blend_names=np.array(sorted(face.blendshapes)),
                      blend_vals=np.array([face.blendshapes[k] for k in sorted(face.blendshapes)]))
        if face.mp_transform is not None:
            arrays["mp_transform"] = np.asarray(face.mp_transform)
        nf = rec.get("normalized")
        if nf is not None:
            arrays.update(norm_frontal=nf.landmarks_frontal, norm_samples=nf.samples)
            out["normalized_meta"] = {"units": nf.units, "method": nf.method, "scale_known": nf.scale_known}
        try:
            fs = None
            masks = rec.get("masks")
            if masks is not None and "face_skin" in masks:
                fs = masks["face_skin"]
            out["skin"] = skin_stats(img.rgb, face.landmarks, fs)
        except Exception as e:  # noqa: BLE001
            out["skin"] = {"ok": False, "reason": f"{type(e).__name__}: {e}"}
        try:
            q = rec.get("quality")
            out["quality_full"] = to_jsonable(q.to_dict()) if q is not None and hasattr(q, "to_dict") else None
        except Exception:  # noqa: BLE001
            out["quality_full"] = None
    out["seconds"] = round(time.perf_counter() - t0, 3)
    OUT.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(npath, **arrays)
    from aesthetica.jsonutil import dumps
    jpath.write_text(dumps(to_jsonable(out)))
    return {"key": key, "status": "ok" if out["usable"] else "unusable", "seconds": out["seconds"],
            "reasons": out["reasons"]}


def worker(args):
    job, tta = args
    try:
        return run_one(job, tta)
    except Exception as e:  # noqa: BLE001
        return {"key": f"{job[0]}__{job[1]}", "status": "error", "error": f"{type(e).__name__}: {e}",
                "trace": traceback.format_exc()[-2000:]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--tta", type=int, default=8)
    ap.add_argument("--sets", default="london_nf,3dsk,london_sf,london_nl3,london_nr3,london_sl3,london_sr3")
    a = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    jobs = build_jobs(a.sets.split(","))
    print(f"{len(jobs)} jobs", flush=True)
    import multiprocessing as mp
    fail_log = OUT / "failures.jsonl"
    t0 = time.time()
    n = 0
    with mp.get_context("spawn").Pool(a.workers, maxtasksperchild=40) as pool:
        for r in pool.imap_unordered(worker, [(j, a.tta) for j in jobs], chunksize=1):
            n += 1
            if r["status"] in ("error", "unusable"):
                with open(fail_log, "a") as f:
                    f.write(json.dumps(r) + "\n")
            if n % 20 == 0 or r["status"] in ("error", "unusable"):
                print(f"[{n}/{len(jobs)} {time.time()-t0:.0f}s] {r['key']} {r['status']} {r.get('error','')}",
                      flush=True)
    print("done", time.time() - t0, flush=True)


if __name__ == "__main__":
    os.environ.setdefault("OMP_NUM_THREADS", "1")
    os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
    main()
