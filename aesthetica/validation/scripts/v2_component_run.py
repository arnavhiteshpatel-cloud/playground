"""v2 component-level re-run of the v1 checks on the CURRENT engine (detect TTA 8 -> estimate_camera_pose without EXIF,
with trustworthy EXIF, and with a stale pre-crop EXIF -> normalize_face envelope). Splits: heldout (v1 items; note the
engine was calibrated on v1 statistics) and heldout_v2 (fresh views). Output: validation/out/v2/component_<split>.jsonl
and component_<split>_lm.jsonl (per-landmark error, calibrated SD, raw TTA SD)."""
from __future__ import annotations

import copy
import json
import os
import sys
import time

import numpy as np

os.environ.setdefault("AESTHETICA_VALIDATION_TEAM", "1")
from validation.harness.dataset import Dataset
from validation.harness.geometry import OUT_DIR

from aesthetica.io import load_image
from aesthetica.detect import detect_faces
from aesthetica.geometry import estimate_camera_pose, normalize_face

V2 = OUT_DIR / ("v3" if os.environ.get("V3_OUT") else "v2")


def pose_d(p):
    m = p.meta or {}
    return {"yaw": p.yaw, "pitch": p.pitch, "roll": p.roll, "sd": list(p.pose_sd), "f35": p.f35, "f35_source": p.f35_source,
            "f35_lo95": m.get("focal", {}).get("posterior", {}).get("lo95"), "f35_hi95": m.get("focal", {}).get("posterior", {}).get("hi95"),
            "dist": {k: p.distance_m.get(k) for k in ("est", "lo", "hi", "method", "numeric")},
            "view_class": p.view_class, "frontal_allowed": m.get("frontal_measurements_allowed"),
            "yaw_lower_bound": m.get("yaw_is_lower_bound"), "exif_trusted": m.get("exif_trusted"),
            "flags": [f.get("id") for f in (m.get("camera_flags") or [])],
            "iris_used": bool((m.get("iris_scale") or {}).get("used")),
            "lateral": {k: (m.get("lateral") or {}).get(k) for k in ("is_lateral", "reasons")}}


def main(split):
    ds = Dataset(split)
    V2.mkdir(parents=True, exist_ok=True)
    fo = open(V2 / f"component_{split}.jsonl", "w"); fl = open(V2 / f"component_{split}_lm.jsonl", "w")
    t0 = time.time()
    for k, rec in enumerate(ds.records()):
        gt = rec.gt()
        mirrored = bool(rec.d.get("mirrored"))
        gp = dict(rec.pose_rel_deg)
        if mirrored:
            gp = {"yaw": -gp["yaw"], "pitch": gp["pitch"], "roll": -gp["roll"]}
        f35 = rec.d.get("f35_effective_image") or rec.d.get("f35_effective_render")
        W, H = rec.d["image_size"]
        r = {"item_id": rec.item_id, "split": split, "experiment": rec.experiment, "params": rec.params, "gt_pose": gp,
             "gt_f35": f35, "gt_dist_lm4_m": float(np.linalg.norm(gt["p_cam_m"][4])), "scale_px": float(gt["scale_px"])}
        try:
            img = load_image(str(rec.image_path))
            faces = detect_faces(img, tta=8)
            r["n_faces"] = len(faces)
            if faces:
                f = faces[0]
                err = f.landmarks[:, :2] - gt["uv"]
                core = gt["stable_core"].astype(bool) & (gt["vis_class"] == 2)
                r["localized"] = bool(core.any() and np.median(np.linalg.norm(err, axis=1)[core]) < 0.25 * gt["scale_px"])
                sd_raw = f.meta.get("landmark_sd_tta")
                fl.write(json.dumps({"item_id": rec.item_id, "err": np.round(err, 3).tolist(),
                                     "sd": np.round(np.nan_to_num(f.landmark_sd, nan=-1), 4).tolist(),
                                     "sd_tta": np.round(np.nan_to_num(sd_raw, nan=-1), 4).tolist() if sd_raw is not None else None}) + "\n")
                variants = {"noexif": {}, "exif": {"focal_35mm": float(round(f35)), "exif_pixel_width": W, "exif_pixel_height": H,
                                                   "make": "Apple", "model": "iPhone 13"}}
                claimed = rec.d.get("exif_f35_claimed")
                if claimed and abs(claimed - f35) > 0.5:
                    variants["stale"] = {"focal_35mm": float(claimed), "exif_pixel_width": 2 * W, "exif_pixel_height": 2 * H,
                                         "make": "Apple", "model": "iPhone 13"}
                for vn, ex in variants.items():
                    im = copy.copy(img); im.exif = dict(img.exif or {}); im.exif.update(ex)
                    try:
                        p = estimate_camera_pose(im, f)
                        r[f"pose_{vn}"] = pose_d(p)
                        nf = normalize_face(im, f, p)
                        env = (nf.meta or {}).get("validated_envelope") or {}
                        r[f"envelope_{vn}"] = {k: env.get(k) for k in ("inside", "interior_ratios_ok", "lateral_contour_ok", "width_measures_ok")}
                    except Exception as e:
                        r[f"error_{vn}"] = f"{type(e).__name__}: {e}"
        except Exception as e:
            r["error"] = f"{type(e).__name__}: {e}"
        fo.write(json.dumps(r) + "\n"); fo.flush(); fl.flush()
        if (k + 1) % 100 == 0:
            print(split, k + 1, f"{time.time()-t0:.0f}s", flush=True)
    fo.close(); fl.close()
    print("done", split, f"{time.time()-t0:.0f}s")


if __name__ == "__main__":
    for s in (sys.argv[1:] or ["heldout_v2", "heldout"]):
        main(s)
