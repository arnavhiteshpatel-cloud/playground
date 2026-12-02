"""Input-quality calibration (validation v2 finding: score shifted on degraded copies without the interval widening).

Creates degraded copies of reference photos (own copies in data/derived/degraded/, NOT the validation team's held-out
outputs), runs the engine's per-input stages + aesthetics.input_features on each, and records the quality-module
metrics together with the appearance-model and geometry-model estimates.  fit() then models the expected squared
same-person shift as a non-negative function of measured degradation, calibrated so that 80 % intervals cover it.

Run:  .venv/bin/python research/methodology/degrade_calib.py run [--workers 3]
      .venv/bin/python research/methodology/degrade_calib.py fit      -> results/quality_calibration.json
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import traceback

import numpy as np

from common import DERIVED, RESULTS, ROOT, face_table, feature_key, load_feature

sys.path.insert(0, str(ROOT / "engine"))
OUT = DERIVED / "degraded"
LOG = DERIVED / "degrade_calib.jsonl"


def _lin(x):
    x = x / 255.0
    return np.where(x <= 0.04045, x / 12.92, ((x + 0.055) / 1.055) ** 2.4)


def _srgb(x):
    x = np.clip(x, 0, 1)
    return 255.0 * np.where(x <= 0.0031308, 12.92 * x, 1.055 * x ** (1 / 2.4) - 0.055)


def side_light(rgb, strength):
    H, W = rgb.shape[:2]
    g = np.linspace(1 + strength, 1 - strength, W)[None, :, None]
    return _srgb(_lin(rgb.astype(np.float64)) * g)


DEGRADATIONS = {
    "blur_1.5": lambda im, rng: __import__("cv2").GaussianBlur(im, (0, 0), 1.5),
    "blur_3": lambda im, rng: __import__("cv2").GaussianBlur(im, (0, 0), 3.0),
    "blur_5": lambda im, rng: __import__("cv2").GaussianBlur(im, (0, 0), 5.0),
    "jpeg_40": None, "jpeg_15": None, "jpeg_8": None,                      # handled at write time
    "res_0.5": lambda im, rng: __import__("cv2").resize(im, None, fx=0.5, fy=0.5, interpolation=3),
    "res_0.3": lambda im, rng: __import__("cv2").resize(im, None, fx=0.3, fy=0.3, interpolation=3),
    "res_0.2": lambda im, rng: __import__("cv2").resize(im, None, fx=0.2, fy=0.2, interpolation=3),
    "dark_noisy_mild": lambda im, rng: _srgb(_lin(im.astype(np.float64)) * 0.45) + rng.normal(0, 4, im.shape),
    "dark_noisy_strong": lambda im, rng: _srgb(_lin(im.astype(np.float64)) * 0.25) + rng.normal(0, 8, im.shape),
    "side_light_0.4": lambda im, rng: side_light(im, 0.4),
    "side_light_0.7": lambda im, rng: side_light(im, 0.7),
    "wb_warm": lambda im, rng: im.astype(np.float64) * np.array([1.12, 1.0, 0.78]),
    "wb_cool": lambda im, rng: im.astype(np.float64) * np.array([0.82, 0.97, 1.15]),
    "bright_1.6": lambda im, rng: _srgb(_lin(im.astype(np.float64)) * 1.6),
    "bright_2.5": lambda im, rng: _srgb(_lin(im.astype(np.float64)) * 2.5),
    "dark_0.3": lambda im, rng: _srgb(_lin(im.astype(np.float64)) * 0.3),          # darkening without added noise
    "phone_combo": lambda im, rng: __import__("cv2").GaussianBlur(
        __import__("cv2").resize(im, None, fx=0.4, fy=0.4, interpolation=3), (0, 0), 1.0),  # + jpeg 30 at write
}


def make_copy(src: str, cond: str, out_base: str, seed: int) -> str:
    import cv2
    from PIL import Image
    rgb = np.asarray(Image.open(src).convert("RGB"))
    rng = np.random.default_rng(seed)
    if cond == "orig":
        return src
    q = None
    if cond.startswith("jpeg_"):
        q, im = int(cond.split("_")[1]), rgb
    else:
        im = DEGRADATIONS[cond](rgb, rng)
        if cond == "phone_combo":
            q = 30
    im = np.clip(np.asarray(im, dtype=np.float64), 0, 255).astype(np.uint8)
    if q is not None:
        path = out_base + ".jpg"
        cv2.imwrite(path, cv2.cvtColor(im, cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, q])
    else:
        path = out_base + ".png"
        cv2.imwrite(path, cv2.cvtColor(im, cv2.COLOR_RGB2BGR))
    return path


def run_job(job):
    key, sex, src, cond, seed = job
    try:
        from aesthetica import pipeline as P
        from aesthetica.io import load_image
        from aesthetica.aesthetics import input_features
        import importlib
        AS = importlib.import_module("aesthetica.aesthetics.assess")
        OUT.mkdir(parents=True, exist_ok=True)
        path = make_copy(src, cond, str(OUT / f"{key}__{cond}"), seed)
        ctx = P._Ctx(None, None, 1)
        opts = dict(P.DEFAULT_OPTIONS)
        img = load_image(path, "img0")
        rec = {"input_id": "img0", "kind": "image", "source_path": path, "img": img, "error": None}
        P._analyze_input(0, rec, opts, ctx)
        if not rec.get("usable"):
            return {"key": key, "cond": cond, "usable": False, "reasons": rec.get("reasons")}
        from aesthetica.jsonutil import to_jsonable
        inp = to_jsonable(P._input_json(rec))
        feats = input_features(img, rec["face"], rec.get("masks"))
        inp["aesthetic_features"] = feats
        inp["selected"] = True
        cfg, Pm = AS.load_model()
        meas = AS._meas_dict([__import__("aesthetica.jsonutil", fromlist=["to_jsonable"]).to_jsonable(m)
                              for m in (rec.get("measurements") or [])])
        rng = np.random.default_rng(0)
        pa = AS.predict_input(inp, meas, sex, cfg, Pm, rng, n_mc=8)
        geo_inp = dict(inp)
        geo_inp.pop("aesthetic_features")
        pg = AS.predict_input(geo_inp, meas, sex, cfg, Pm, rng, n_mc=8)
        q = inp["quality"]
        return {"key": key, "sex": sex, "cond": cond, "usable": True, "z_app": pa["z"], "z_geo": pg["z"],
                "metrics": q.get("metrics"), "issues": [{"id": i.get("id"), "severity": i.get("severity")}
                                                         for i in (q.get("issues") or [])],
                "skin_label": ((inp.get("region_reliability") or {}).get("skin") or {}).get("label"),
                "expr": (inp.get("expression") or {}).get("state"), "off_axis": (inp.get("pose") or {}).get("off_axis_deg")}
    except Exception as e:  # noqa: BLE001
        return {"key": key, "cond": cond, "usable": False, "error": f"{type(e).__name__}: {e}",
                "trace": traceback.format_exc()[-800:]}


def run(workers: int, n_per: int):
    ft = face_table()
    rng = np.random.default_rng(11)
    jobs = []
    done = set()
    if LOG.exists():
        for line in LOG.read_text().splitlines():
            d = json.loads(line)
            done.add((d["key"], d["cond"]))
    picks = []
    for ds in ("london", "3dsk"):            # draw ALL face picks first so the selection does not depend on the
        for sex in ("female", "male"):       # list of conditions (it did in the first run; seeds below are per job)
            sub = ft[(ft.dataset == ds) & (ft.sex == sex)]
            picks.append((sex, sub.sample(n_per, random_state=int(rng.integers(0, 10 ** 6)))))
    # first-run compatibility: reproduce the faces actually used (keys present in the log)
    used = sorted({k for k, _ in done})
    if used:
        picks = [(None, ft[ft.apply(lambda r: feature_key(r["dataset"], r["face_id"]) in used, axis=1)])]
    for _sex, pick in picks:
        if True:
            for _, r in pick.iterrows():
                key = feature_key(r["dataset"], r["face_id"])
                js, _ = load_feature(key)
                src = str(ROOT / js["path"])
                for cond in ["orig"] + list(DEGRADATIONS):
                    if (key, cond) not in done:
                        jobs.append((key, r["sex"], src, cond, int(rng.integers(0, 10 ** 6))))
    print(len(jobs), "jobs", flush=True)
    import multiprocessing as mp
    t0 = time.time()
    with mp.get_context("spawn").Pool(workers, maxtasksperchild=30) as pool:
        for k, res in enumerate(pool.imap_unordered(run_job, jobs, chunksize=1)):
            with open(LOG, "a") as f:
                f.write(json.dumps(res, default=lambda o: o.tolist() if hasattr(o, "tolist") else str(o)) + "\n")
            if k % 20 == 0:
                print(k, f"{time.time() - t0:.0f}s", res.get("key"), res.get("cond"), res.get("error", ""), flush=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["run", "fit"])
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--n_per", type=int, default=10)
    a = ap.parse_args()
    os.environ.setdefault("OMP_NUM_THREADS", "1")
    if a.mode == "run":
        run(a.workers, a.n_per)
    else:
        from quality_fit import fit
        fit()
