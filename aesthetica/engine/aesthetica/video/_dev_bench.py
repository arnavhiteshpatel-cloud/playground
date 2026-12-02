"""DEVELOPMENT-ONLY benchmark of the video module (runtime, screening accuracy, selection, occlusion detection,
inter-frame error correlation) on the synthetic clips of ``video._dev_synth``. Outputs (git-ignored):
``validation/out/multiview_dev/results/video_bench.{json,md}``.

Run: python -m aesthetica.video._dev_bench [--skip-corr]
"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import cv2
import numpy as np

from ._dev_synth import OUT

RES = OUT / "results"


def bench_decode(path: Path, stride: int = 15) -> dict:
    from .decode import iter_screen_frames, probe_video
    meta = probe_video(str(path))
    n = int(meta["n_frames"])
    targets = list(range(stride // 2, n, stride))
    out = {"n_frames": n, "n_targets": len(targets), "stride": stride,
           "size": [meta.get("display_width"), meta.get("display_height")]}
    for mode in ("sequential", "seek", "ffmpeg"):
        t0 = time.perf_counter()
        if mode == "ffmpeg":
            from .decode import _ffmpeg_stream
            k = sum(1 for _ in _ffmpeg_stream(str(path), meta, targets, 640))
        else:
            k = sum(1 for _ in iter_screen_frames(str(path), meta, targets, 640, mode=mode))
        out[f"{mode}_s"] = round(time.perf_counter() - t0, 2)
        out[f"{mode}_frames"] = k
    # naive reference: decode + colour-convert every frame at full resolution
    t0 = time.perf_counter()
    cap = cv2.VideoCapture(str(path))
    k = 0
    while True:
        ok, fr = cap.read()
        if not ok:
            break
        cv2.cvtColor(fr, cv2.COLOR_BGR2RGB)
        k += 1
    cap.release()
    out["naive_full_decode_all_s"] = round(time.perf_counter() - t0, 2)
    out["naive_frames"] = k
    return out


def bench_analyze(path: Path, gt: dict | None = None, max_frames: int = 8) -> dict:
    from . import analyze_video
    t0 = time.perf_counter()
    va = analyze_video(str(path), max_frames=max_frames)
    wall = time.perf_counter() - t0
    sel = va.selection
    d = {"clip": path.name, "wall_s": round(wall, 2), "timing": va.timing, "plan": {k: v for k, v in va.plan.items() if k != "targets"},
         "n_screened": len(sel.frames), "n_face": sum(r.face for r in sel.frames), "ess_all": sel.ess_all,
         "ess_selected": sel.ess_selected, "n_clusters": len(sel.clusters),
         "selected": [{"index": getattr(r, "index_final", r.index), "screened": r.index, "bin": r.bin,
                       "yaw_est": r.yaw, "pitch_est": r.pitch, "quality": r.quality} for r in sel.selected],
         "notes": sel.notes}
    if gt is not None:
        yaw_t, pitch_t = gt["yaw"], gt["pitch"]
        fr = [r for r in sel.frames if r.face and r.yaw is not None]
        d["screen_pose_mae_deg"] = {"yaw": float(np.mean([abs(r.yaw - yaw_t[r.index]) for r in fr])),
                                    "pitch": float(np.mean([abs(r.pitch - pitch_t[r.index]) for r in fr]))}
        for s in d["selected"]:
            s["yaw_true"] = float(yaw_t[s["index"]])
            s["pitch_true"] = float(pitch_t[s["index"]])
        occ_gt = set(int(i) for i in gt["occluded_frames"])
        shake = set(int(i) for i in gt["shake_frames"])
        scr = [r for r in sel.frames if r.face]
        tp = sum(1 for r in scr if r.index in occ_gt and "mouth" in r.occluded)
        pos = sum(1 for r in scr if r.index in occ_gt)
        fp = sum(1 for r in scr if r.index not in occ_gt and r.occluded)
        neg = sum(1 for r in scr if r.index not in occ_gt)
        d["occlusion_detection"] = {"recall_mouth": f"{tp}/{pos}", "false_positive_frames": f"{fp}/{neg}",
                                    "false_positive_detail": [(r.index, r.occluded) for r in scr if r.index not in occ_gt and r.occluded]}
        d["avoided_occluded_or_shaken"] = all(s["index"] not in occ_gt and s["index"] not in shake for s in d["selected"])
        sh = [r for r in scr if r.index in shake]
        d["shake_rel_sharpness"] = [round(r.rel_sharpness, 2) for r in sh if r.rel_sharpness is not None]
        d["median_rel_sharpness_clean"] = float(np.median([r.rel_sharpness for r in scr if r.rel_sharpness is not None
                                                          and r.index not in shake]))
    return d


def interframe_correlation(ident: str = "base", step: int = 3) -> dict:
    """Errors of raw 2D ratio measurements vs GT per frame (TTA-1 full-res detection on every ``step``-th frame);
    correlation of the error between frame pairs binned by |d yaw| and |d t|."""
    from ..detect import detect_faces
    from ..types import ImageInput
    from ..measure import compute_from_landmarks
    d = OUT / "head_turn" / ident
    gt = np.load(d / "gt_frames.npz")
    mp4 = d / f"head_turn_{ident}.mp4"
    cap = cv2.VideoCapture(str(mp4))
    mids = ["fwhr", "facial_index", "lower_face_proportion", "nasal_index", "midface_ratio", "chin_height_proportion",
            "nose_to_mouth_width_ratio", "intercanthal_index"]
    errs = {m: [] for m in mids}
    idxs = []
    k = 0
    while True:
        ok, fr = cap.read()
        if not ok:
            break
        if k % step == 0 and abs(gt["yaw"][k]) <= 20 and not (30 <= k <= 44) and not (20 <= k <= 25):
            img = ImageInput(f"f{k}", "video_frame", str(mp4), cv2.cvtColor(fr, cv2.COLOR_BGR2RGB), exif={})
            faces = detect_faces(img, tta=1)
            if faces:
                L = faces[0].landmarks
                G = np.c_[gt["uv"][k], L[:, 2]]   # GT 2D + detector depth (only 2D used by these ratios)
                for m in mids:
                    try:
                        errs[m].append(compute_from_landmarks(m, L, frame="image") - compute_from_landmarks(m, G, frame="image"))
                    except Exception:
                        errs[m].append(np.nan)
                idxs.append(k)
        k += 1
    cap.release()
    idxs = np.array(idxs)
    yaw = gt["yaw"][idxs]
    E = np.array([errs[m] for m in mids]).T            # (frames, measurements)
    E = (E - np.nanmean(E, 0)) / np.nanstd(E, 0)       # centre per measurement (removes the common bias)
    E_raw = np.array([errs[m] for m in mids]).T
    out = {"n_frames": int(len(idxs)), "measurements": mids, "bins": []}
    for lo, hi in ((0, 2), (2, 5), (5, 10), (10, 20), (20, 40)):
        pairs = [(i, j) for i in range(len(idxs)) for j in range(i + 1, len(idxs)) if lo <= abs(yaw[i] - yaw[j]) < hi]
        if len(pairs) < 10:
            continue
        a = np.concatenate([E[i] for i, j in pairs])
        b = np.concatenate([E[j] for i, j in pairs])
        ok = np.isfinite(a) & np.isfinite(b)
        ar = np.concatenate([E_raw[i] for i, j in pairs])
        br = np.concatenate([E_raw[j] for i, j in pairs])
        okr = np.isfinite(ar) & np.isfinite(br)
        # uncentred error correlation (includes the shared systematic bias) - what matters for fusion
        rho_unc = float(np.sum(ar[okr] * br[okr]) / np.sqrt(np.sum(ar[okr] ** 2) * np.sum(br[okr] ** 2)))
        out["bins"].append({"dyaw_deg": [lo, hi], "n_pairs": len(pairs), "rho_centred": float(np.corrcoef(a[ok], b[ok])[0, 1]),
                            "rho_uncentred": rho_unc})
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--skip-corr", action="store_true")
    ap.add_argument("--skip-decode", action="store_true")
    a = ap.parse_args(argv)
    RES.mkdir(parents=True, exist_ok=True)
    res = {}
    long = OUT / "head_turn" / "base" / "long_base_2min_1920p.mp4"
    if long.exists():
        if not a.skip_decode:
            res["decode_long"] = [bench_decode(long, s) for s in (5, 15, 60)]
            print(json.dumps(res["decode_long"]), flush=True)
        res["analyze_long"] = bench_analyze(long)
        print(json.dumps({k: v for k, v in res["analyze_long"].items() if k != "selected"}, default=str), flush=True)
    for ident in ("base", "id03"):
        p = OUT / "head_turn" / ident / f"head_turn_{ident}.mp4"
        if p.exists():
            res[f"analyze_head_turn_{ident}"] = bench_analyze(p, dict(np.load(OUT / "head_turn" / ident / "gt_frames.npz")))
            print(json.dumps({k: v for k, v in res[f"analyze_head_turn_{ident}"].items() if k != "selected"}, default=str), flush=True)
    w = OUT / "warp" / "warp_synthetic.mp4"
    if w.exists():
        res["analyze_warp_synthetic_LABELLED_2D_WARP"] = bench_analyze(w)
        print(json.dumps({k: v for k, v in res["analyze_warp_synthetic_LABELLED_2D_WARP"].items() if k != "selected"},
                         default=str), flush=True)
    if not a.skip_corr:
        res["interframe_correlation_base"] = interframe_correlation("base")
        print(json.dumps(res["interframe_correlation_base"]), flush=True)
    import os
    res["load_average_at_end"] = os.getloadavg()
    (RES / "video_bench.json").write_text(json.dumps(res, indent=1, default=str))


if __name__ == "__main__":
    main()
