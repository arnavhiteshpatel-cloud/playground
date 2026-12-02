"""Run the engine (system under test) on the HELD-OUT synthetic split and store raw outputs for analysis.

Per item: detect_faces(tta=8) -> estimate_camera_pose without EXIF (renders carry none: device-mixture focal prior)
and with an EXIF-equivalent focal (effective f35 of the delivered image; for crop-equivalence items also the
*claimed*, wrong focal) -> normalize_face (persp_backproject_v1/model) for each -> normalize_mp3d (comparison).
Outputs (validation/out/engine_eval/): heldout_items.jsonl (scalars, ratios, registry values),
heldout_landmarks.npz (TTA landmark error vs GT and TTA SD per landmark, for calibration).
Engine version is recorded from aesthetica.__version__ and a hash of the engine source tree.
"""
from __future__ import annotations

import copy
import hashlib
import json
import os
import sys
import time
import traceback
from pathlib import Path

import numpy as np

os.environ.setdefault("AESTHETICA_VALIDATION_TEAM", "1")
from validation.harness.dataset import Dataset
from validation.harness.geometry import OUT_DIR, VALIDATION_ROOT
from validation.harness.landmark_sets import ratio_values

import aesthetica
from aesthetica.io import load_image
from aesthetica.detect import detect_faces
from aesthetica.geometry import estimate_camera_pose, normalize_face, normalize_mp3d
from aesthetica.measure import measurement_specs, compute_from_landmarks

OUTE = OUT_DIR / "engine_eval"
ENGINE_DIR = Path(aesthetica.__file__).resolve().parent


def engine_hash() -> str:
    h = hashlib.sha256()
    for p in sorted(ENGINE_DIR.rglob("*.py")):
        h.update(p.read_bytes())
    return h.hexdigest()[:16]


def frontal_specs():
    out = []
    for s in measurement_specs():
        if s.get("view") == "frontal" and s.get("dims") == "2d" and "mm" not in str(s.get("unit")):
            out.append(s["id"])
    return out


SPECS = frontal_specs()


def registry_values(L, frame):
    vals = {}
    for mid in SPECS:
        try:
            v = compute_from_landmarks(mid, L, frame=frame)
            vals[mid] = float(v) if np.isfinite(v) else None
        except Exception:
            vals[mid] = None
    return vals


def gt_engine_frame(gt, mirrored):
    """GT frontal-orthographic 3D landmarks (MediaPipe-semantic layer) in the engine head frame (mm; X subject-left,
    Y down, Z into head). Mirrored images: permuted indices and mirrored x."""
    p = gt["p_head_m"].astype(np.float64).copy()
    if mirrored:
        p = p[gt["index_perm"]] * np.array([-1.0, 1.0, 1.0])
    return p * np.array([1.0, -1.0, -1.0]) * 1000.0


def pose_dict(pose):
    post = pose.meta["focal"]["posterior"]
    return {"yaw": pose.yaw, "pitch": pose.pitch, "roll": pose.roll, "sd": list(pose.pose_sd),
            "f35": pose.f35, "f35_lo95": post["lo95"], "f35_hi95": post["hi95"], "f35_source": pose.f35_source,
            "dist_est": pose.distance_m["est"], "dist_lo": pose.distance_m["lo"], "dist_hi": pose.distance_m["hi"],
            "dist_method": pose.distance_m["method"], "view_class": pose.view_class,
            "depth_to_distance": pose.perspective_strength.get("depth_to_distance"),
            "rmse_px": pose.reprojection_rmse_px}


def main(split="heldout", limit=None):
    ds = Dataset(split)
    OUTE.mkdir(parents=True, exist_ok=True)
    out_jsonl = OUTE / f"{split}_items.jsonl"
    done = set()
    if out_jsonl.exists():
        done = {json.loads(l)["item_id"] for l in out_jsonl.read_text().splitlines()}
    fo = open(out_jsonl, "a")
    lm_path = OUTE / f"{split}_landmarks_partial.jsonl"
    flm = open(lm_path, "a")
    meta = {"engine_version": getattr(aesthetica, "__version__", None), "engine_src_sha256_16": engine_hash(),
            "date": time.strftime("%Y-%m-%d %H:%M"), "tta": 8, "n_registry_frontal_ratio_specs": len(SPECS)}
    (OUTE / f"{split}_run_meta.json").write_text(json.dumps(meta, indent=1))
    t0 = time.time()
    n = 0
    for rec in ds.records():
        if rec.item_id in done:
            continue
        if limit and n >= limit:
            break
        n += 1
        gt = rec.gt()
        mirrored = bool(rec.d.get("mirrored"))
        gpose = dict(rec.pose_rel_deg)
        if mirrored:
            gpose = {"yaw": -gpose["yaw"], "pitch": gpose["pitch"], "roll": -gpose["roll"]}
        f35_true = rec.d.get("f35_effective_image") or rec.d.get("f35_effective_render")
        r = {"item_id": rec.item_id, "experiment": rec.experiment, "condition": rec.condition, "identity": rec.identity,
             "params": rec.params, "mirrored": mirrored, "gt_pose": gpose, "gt_f35": f35_true,
             "gt_dist_lm4_m": float(np.linalg.norm(gt["p_cam_m"][4])), "scale_px": float(gt["scale_px"]),
             "exif_claimed": rec.d.get("exif_f35_claimed")}
        try:
            img = load_image(str(rec.image_path))
            faces = detect_faces(img, tta=8)
            r["n_faces"] = len(faces)
            if not faces:
                fo.write(json.dumps(r) + "\n"); fo.flush(); continue
            face = faces[0]
            L = face.landmarks
            err = L[:, :2] - gt["uv"]
            core = gt["stable_core"].astype(bool) & (gt["vis_class"] == 2)
            ed = np.linalg.norm(err, axis=1)
            r["localized"] = bool(np.median(ed[core]) < 0.25 * gt["scale_px"]) if core.any() else False
            r["nme_core_tta"] = float(100 * ed[core].mean() / gt["scale_px"]) if core.any() else None
            flm.write(json.dumps({"item_id": rec.item_id, "err": np.round(err, 3).tolist(),
                                  "sd": np.round(np.nan_to_num(face.landmark_sd, nan=-1), 4).tolist(),
                                  "vis_engine": np.round(face.visibility, 3).tolist()}) + "\n")
            ref = ratio_values(gt["p_head_m"][:, :2].astype(float))
            r["ratio_ref"] = ref
            r["ratio_raw_tta"] = ratio_values(L)
            gte = gt_engine_frame(gt, mirrored)
            r["reg_gt"] = registry_values(gte, "frontal")
            r["reg_raw"] = registry_values(L, "image")
            variants = {"noexif": img}
            im2 = copy.copy(img); im2.exif = dict(img.exif or {}); im2.exif["focal_35mm"] = float(f35_true)
            variants["exif"] = im2
            if r["exif_claimed"] and abs(float(r["exif_claimed"]) - float(f35_true)) > 0.5:
                im3 = copy.copy(img); im3.exif = dict(img.exif or {}); im3.exif["focal_35mm"] = float(r["exif_claimed"])
                variants["exif_claimed"] = im3
            for vn, im in variants.items():
                try:
                    pose = estimate_camera_pose(im, face)
                    r[f"pose_{vn}"] = pose_dict(pose)
                    nf = normalize_face(im, face, pose)
                    F = nf.landmarks_frontal
                    r[f"ratio_norm_{vn}"] = ratio_values(F)
                    r[f"reg_norm_{vn}"] = registry_values(F, "frontal")
                except Exception as e:
                    r[f"error_{vn}"] = f"{type(e).__name__}: {e}"
            try:
                m3 = normalize_mp3d(face)
                r["ratio_mp3d"] = ratio_values(m3.landmarks_frontal)
            except Exception as e:
                r["error_mp3d"] = str(e)
        except Exception as e:
            r["error"] = f"{type(e).__name__}: {e}"
            traceback.print_exc()
        fo.write(json.dumps(r) + "\n"); fo.flush(); flm.flush()
        if n % 50 == 0:
            print(f"[{split}] {n} items {time.time()-t0:.0f}s", flush=True)
    fo.close(); flm.close()
    print("done", n, f"{time.time()-t0:.0f}s")


if __name__ == "__main__":
    main(*(sys.argv[1:2] or ["heldout"]), limit=int(sys.argv[2]) if len(sys.argv) > 2 else None)
