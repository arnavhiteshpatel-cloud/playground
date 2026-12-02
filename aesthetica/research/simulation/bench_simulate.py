"""Benchmark of aesthetica.simulate (Team 11). Development data only (synthetic GAN faces, text-to-image faces kept
local, validation-harness DEV renders of the CC-BY head scan) - never the held-out validation sets.

Measures per feature: runtime, peak numpy/Python allocation (tracemalloc) and process peak RSS, preservation
(pixels changed outside the declared edit mask; SSIM of the unaffected region), landmark displacement of
re-detected landmarks outside the edited region (% inter-ocular distance), repeatability (byte-identical PNG),
hair-segmentation diagnostics on failure-prone cases, glasses pose vs harness ground truth, detector sensitivity to
educational warps. Writes research/simulation/results/bench.json and showcase grids (synthetic tpdne faces and
renders only) to research/simulation/showcase/.

    .venv/bin/python research/simulation/bench_simulate.py [--quick]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import resource
import shutil
import sys
import tempfile
import time
import tracemalloc
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "engine"))
OUT = ROOT / "research" / "simulation"

DEV = ROOT / "data" / "dev_faces"
FACES = {  # name -> (path, tags) ; showcase=True only for MIT-tagged GAN faces and CC-BY renders
    "tpdne_1": (DEV / "tpdne_1.jpg", {"long_straight", "fringe"}, True),
    "tpdne_13": (DEV / "tpdne_13.jpg", {"short_dark"}, True),
    "tpdne_144": (DEV / "tpdne_144.jpg", {"curly", "red"}, True),
    "tpdne_3": (DEV / "tpdne_3.jpg", {"short_wavy"}, True),
    "tpdne_5": (DEV / "tpdne_5.jpg", {"short", "stubble"}, True),
    "tpdne_55": (DEV / "tpdne_55.jpg", {"long_black", "busy_background"}, True),
    "tpdne_9508": (DEV / "team3_anatomy" / "tpdne_9508.jpg", {"very_short_coily", "dark_skin"}, True),
    "tpdne_9619": (DEV / "team3_anatomy" / "tpdne_9619.jpg", {"bald_scalp"}, True),
    "tpdne_6765": (DEV / "team3_anatomy" / "tpdne_6765.jpg", {"curly", "second_person"}, True),
    "sfhq_braids": (DEV / "quality_sfhq_t2i" / "sfhq_t2i_FLUX1_dev_image_0000719.jpg", {"braids", "dark_skin", "dark_bg"}, False),
    "sfhq_darkbg": (DEV / "quality_sfhq_t2i" / "sfhq_t2i_FLUX1_pro_image_0001024.jpg", {"dark_hair_dark_bg", "beard"}, False),
    "sfhq_beard": (DEV / "quality_sfhq_t2i" / "sfhq_t2i_FLUX1_dev_image_0003699.jpg", {"full_beard", "dark_bg"}, False),
    "sfhq_coily_blue": (DEV / "quality_sfhq_t2i" / "sfhq_t2i_FLUX1_pro_image_0000753.jpg", {"dyed", "dark_skin"}, False),
}
RENDERS = {  # validation/renders/dev/base (dev identity only), yaw from the sidecar
    "r_yaw10": "5125112ea93f5088", "r_yaw20": "48f2856b822072d1", "r_yaw30": "15b8c560881d1d8f",
    "r_yaw40": "cc984a9394e547e4", "r_yaw-30": "89b11c7b1ad217ec",
}

CONFIGS = [
    ("hair_colour", {"preset": "dark_brown"}, "hair"), ("hair_colour", {"preset": "copper"}, "hair"),
    ("hair_colour", {"preset": "ash_blonde"}, "hair"), ("hair_colour", {"preset": "salt_and_pepper"}, "hair"),
    ("glasses", {"style": "rectangular"}, "eyes"), ("glasses", {"style": "aviator", "lens_tint": "grey"}, "eyes"),
    ("glasses", {"style": "round", "frame_color": "gold"}, "eyes"),
    ("facial_hair", {"style": "heavy_stubble"}, "lower"), ("facial_hair", {"style": "short_beard"}, "lower"),
    ("facial_hair", {"style": "moustache"}, "lower"), ("facial_hair", {"style": "clean_shaven"}, "lower"),
    ("brows", {"thickness_delta": 0.6, "fill": 0.6}, "brows"), ("brows", {"arch_lift_mm": 1.5}, "brows"),
    ("makeup", {"lip_tint": "rose", "under_eye_strength": 0.5}, "lips_eyes"),
    ("geometry_warp", {"feature": "nose_width", "amount": 0.08, "compare": False}, "nose"),
    ("geometry_warp", {"feature": "jaw_width", "amount": 0.06, "compare": False}, "jaw"),
    ("geometry_warp", {"feature": "lip_fullness", "amount": 0.2, "compare": False}, "lips"),
    ("geometry_warp", {"feature": "eye_spacing", "amount": 0.05, "compare": False}, "eyes"),
    ("geometry_warp", {"feature": "chin_projection", "amount": 0.08, "compare": False}, "chin"),
    ("hairstyle", {"top_volume_mm": 10, "side_volume_mm": 6}, "hair"),
]
# landmarks NOT expected to move for each edited region (outside the edit): checked after re-detection
STABLE = {
    "hair": [33, 133, 362, 263, 1, 4, 61, 291, 152, 0, 17],
    "eyes": [1, 4, 61, 291, 0, 17, 152],
    "lower": [33, 133, 362, 263, 159, 386, 70, 300, 105, 334],
    "brows": [1, 4, 61, 291, 0, 17, 152, 133, 362],
    "lips_eyes": [1, 4, 152, 70, 300],
    "nose": [33, 133, 362, 263, 61, 291, 152],
    "jaw": [33, 133, 362, 263, 1, 4, 0, 17],
    "lips": [33, 133, 362, 263, 1, 4, 152],
    "chin": [33, 133, 362, 263, 1, 4],
}


def ssim_gray(a: np.ndarray, b: np.ndarray, m: np.ndarray) -> float:
    import cv2
    a = cv2.cvtColor(a, cv2.COLOR_RGB2GRAY).astype(np.float64)
    b = cv2.cvtColor(b, cv2.COLOR_RGB2GRAY).astype(np.float64)
    C1, C2 = (0.01 * 255) ** 2, (0.03 * 255) ** 2
    mu1, mu2 = cv2.GaussianBlur(a, (11, 11), 1.5), cv2.GaussianBlur(b, (11, 11), 1.5)
    s11 = cv2.GaussianBlur(a * a, (11, 11), 1.5) - mu1 ** 2
    s22 = cv2.GaussianBlur(b * b, (11, 11), 1.5) - mu2 ** 2
    s12 = cv2.GaussianBlur(a * b, (11, 11), 1.5) - mu1 * mu2
    s = ((2 * mu1 * mu2 + C1) * (2 * s12 + C2)) / ((mu1 ** 2 + mu2 ** 2 + C1) * (s11 + s22 + C2))
    return float(s[m].mean()) if m.any() else 1.0


def make_analysis(work: Path, name: str, src: Path) -> Path:
    from aesthetica.pipeline import analyze
    d = work / name
    if (d / "result.json").exists():
        return d
    (d / "inputs").mkdir(parents=True, exist_ok=True)
    dst = d / "inputs" / src.name
    shutil.copy(src, dst)
    analyze([str(dst)], {"output_dir": str(d), "tta": 2})
    return d


def main():
    import cv2
    from PIL import Image
    from aesthetica.detect import detect_faces
    from aesthetica.io import load_image
    from aesthetica.simulate import simulate
    from aesthetica.simulate.errors import FeatureUnavailableError, SimulationParamError
    from aesthetica.types import ImageInput
    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--work", default=None)
    args = ap.parse_args()
    work = Path(args.work or tempfile.mkdtemp(prefix="simbench_"))
    load = os.getloadavg()
    res = {"host": {"cpus": os.cpu_count(), "loadavg_start": load, "platform": sys.platform},
           "runs": [], "hair_segmentation": {}, "glasses_pose": [], "warp_detector": [], "repeatability": {}}
    faces = dict(FACES)
    for k, h in RENDERS.items():
        faces[k] = (ROOT / "validation" / "renders" / "dev" / "base" / f"{h}.png", {"render"}, True)
    if args.quick:
        faces = {k: faces[k] for k in ("tpdne_13", "tpdne_144", "r_yaw30")}
    dirs = {}
    for name, (src, tags, _) in faces.items():
        if src.exists():
            t0 = time.time()
            dirs[name] = make_analysis(work, name, src)
            print(f"analysis {name}: {time.time() - t0:.1f}s", flush=True)
    det_cache = {}

    def lms(img, key):
        if key not in det_cache:
            f = detect_faces(ImageInput(key, "image", "", img), tta=1)
            det_cache[key] = f[0].landmarks if f else None
        return det_cache[key]

    for name, d in dirs.items():
        src = next(iter((d / "inputs").glob("*.*[gG]")))
        orig = load_image(str(src)).rgb
        l0 = lms(orig, name)
        iod = float(np.linalg.norm((l0[33] + l0[133]) / 2 - (l0[362] + l0[263]) / 2)) if l0 is not None else np.nan
        for kind, params, region in CONFIGS:
            if name.startswith("r_") and kind in ("hair_colour", "hairstyle", "makeup"):
                continue   # bald, closed-eye render: not meaningful
            tracemalloc.start()
            t0 = time.perf_counter()
            entry = {"face": name, "kind": kind, "params": params, "tags": sorted(faces[name][1])}
            try:
                r = simulate(str(d), "img0", kind, dict(params))
                entry["ok"] = True
            except (FeatureUnavailableError, SimulationParamError) as e:
                entry.update({"ok": False, "error": f"{type(e).__name__}: {e}"[:200]})
                tracemalloc.stop()
                res["runs"].append(entry)
                continue
            entry["runtime_s"] = round(time.perf_counter() - t0, 3)
            entry["tracemalloc_peak_mb"] = round(tracemalloc.get_traced_memory()[1] / 2 ** 20, 1)
            tracemalloc.stop()
            sim = np.asarray(Image.open(r["path"]).convert("RGB"))
            pres = r["preservation"]
            entry.update({"changed_outside_mask": pres["changed_pixels_outside_mask"],
                          "edit_area_fraction": pres["edit_area_fraction"],
                          "warnings": r["warnings"], "diagnostics": {k: v for k, v in r["diagnostics"].items()
                                                                     if isinstance(v, (int, float, str))}})
            # SSIM outside the (dilated) edit mask, badge corner excluded
            H, W = orig.shape[:2]
            if sim.shape == orig.shape:
                from aesthetica.simulate.context import load_context
                diffm = np.abs(sim.astype(int) - orig.astype(int)).max(-1) > 0
                badge = np.zeros((H, W), bool)
                badge[int(H * 0.84):, int(W * 0.45):] = True
                edited = cv2.dilate((diffm & ~badge).astype(np.uint8), np.ones((15, 15), np.uint8)) > 0
                entry["ssim_unaffected"] = round(ssim_gray(orig, sim, ~edited & ~badge), 5)
                l1 = lms(sim, r["path"])
                if l0 is not None and l1 is not None:
                    ids = STABLE[region]
                    dd = np.linalg.norm(l1[ids, :2] - l0[ids, :2], axis=1) / iod * 100
                    entry["stable_landmark_shift_pct_iod"] = {"median": round(float(np.median(dd)), 3),
                                                              "max": round(float(dd.max()), 3)}
            res["runs"].append(entry)
            (OUT / "results").mkdir(parents=True, exist_ok=True)
            (OUT / "results" / "bench_partial.json").write_text(json.dumps(res, indent=1))
            print(f"{name:14s} {kind:13s} {json.dumps(params)[:48]:48s} {entry['runtime_s']:6.2f}s "
                  f"ssim_out={entry.get('ssim_unaffected')} lm={entry.get('stable_landmark_shift_pct_iod')}",
                  flush=True)
        # hair segmentation diagnostics
        if not name.startswith("r_"):
            from aesthetica.simulate.context import load_context
            from aesthetica.simulate.hair_colour import hair_matte
            ctx = load_context(d, "img0")
            box = ctx.roi(3.4, 0.05)
            a, diag = hair_matte(ctx, box)
            res["hair_segmentation"][name] = {"tags": sorted(faces[name][1]), **{k: round(v, 4) for k, v in diag.items()}}
            x0, y0, x1, y1 = box
            vis = np.asarray(ctx.rgb[y0:y1, x0:x1]).astype(np.float32)
            vis = (vis * 0.45 + np.array([255, 0, 160]) * 0.55 * a[..., None] + vis * 0.55 * (1 - a[..., None]))
            seg_dir = work / "segvis"
            seg_dir.mkdir(exist_ok=True)
            cv2.imwrite(str(seg_dir / f"{name}.jpg"), cv2.cvtColor(np.clip(vis, 0, 255).astype(np.uint8),
                                                                    cv2.COLOR_RGB2BGR))
    # repeatability (byte-identical) on two kinds
    for kind, params in (("glasses", {"style": "cat_eye", "frame_color": "tortoise"}),
                         ("facial_hair", {"style": "short_beard"}), ("hair_colour", {"preset": "auburn"})):
        name = "tpdne_13" if "tpdne_13" in dirs else next(iter(dirs))
        hs = []
        for _ in range(2):
            r = simulate(str(dirs[name]), "img0", kind, dict(params))
            hs.append(hashlib.sha256(Path(r["path"]).read_bytes()).hexdigest())
        res["repeatability"][kind] = {"byte_identical": hs[0] == hs[1]}
    # glasses pose: analysis pose vs harness ground truth
    for name in [n for n in dirs if n.startswith("r_")]:
        sc = json.loads((ROOT / "validation/renders/dev/base" / f"{RENDERS[name]}.json").read_text())
        gt = sc["head"]["pose_rel_deg"]
        gt = [gt[k] for k in ("yaw", "pitch", "roll")] if isinstance(gt, dict) else gt
        est = json.loads((dirs[name] / "result.json").read_text())["inputs"][0]["pose"]
        res["glasses_pose"].append({"render": name, "gt_yaw": gt[0], "est_yaw": round(est["yaw"], 2),
                                    "gt_pitch": gt[1], "est_pitch": round(est["pitch"], 2)})
    # educational warp vs detector re-measurement
    pairs = {"nose_width": (129, 358), "jaw_width": (172, 397), "eye_spacing": (133, 362),
             "chin_projection": (17, 152), "face_width": (234, 454)}
    for name in [n for n in ("tpdne_5", "tpdne_13", "tpdne_3") if n in dirs]:
        src = next(iter((dirs[name] / "inputs").glob("*.jpg")))
        orig = load_image(str(src)).rgb
        l0 = lms(orig, name)
        from aesthetica.simulate.geometry_warp import FEATURES
        for feat, (i, j) in pairs.items():
            amt = min(0.08, FEATURES[feat])
            r = simulate(str(dirs[name]), "img0", "geometry_warp", {"feature": feat, "amount": amt, "compare": False})
            sim = np.asarray(Image.open(r["path"]).convert("RGB"))
            l1 = lms(sim, r["path"])
            det = float(np.linalg.norm(l1[i, :2] - l1[j, :2]) / np.linalg.norm(l0[i, :2] - l0[j, :2]) - 1)
            res["warp_detector"].append({"face": name, "feature": feat, "requested": amt,
                                         "achieved_2d": r["info"]["achieved_change_2d"],
                                         "detector_registered": round(det, 4)})
    res["host"]["loadavg_end"] = os.getloadavg()
    res["host"]["peak_rss_mb"] = round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 1)
    (OUT / "results").mkdir(parents=True, exist_ok=True)
    (OUT / "results" / ("bench_quick.json" if args.quick else "bench.json")).write_text(json.dumps(res, indent=1))
    print("work dir:", work)


if __name__ == "__main__":
    main()
