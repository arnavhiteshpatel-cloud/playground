"""Real-face validation on the Face Research Lab London Set (CC BY 4.0; data/face_research_lab_london).

1. Landmark accuracy of raw MediaPipe (single pass, harness runner) and the engine (detect_faces, TTA 8) vs the
   189-point manual WebMorph templates (neutral front only), for template points with an unambiguous MediaPipe
   counterpart (TEMPLATE_MAP; identified visually on labelled crops, see TEMPLATE_NOTES).
2. Engine on all 10 folders (neutral/smiling x front, left/right 3/4, left/right profile): pose (no EXIF; device
   prior), normalize_face; harness ratios + registry frontal non-mm measurements, raw 2D and normalised.
3. Iris scale: manual and MediaPipe horizontal iris diameters vs inter-pupillary and inter-canthal distances.

Outputs: validation/out/london/london_rows.jsonl (per image), london_template_errors.npz. No face images or
figures with faces are written to validation/results (public repo).
"""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

import numpy as np

from validation.harness.geometry import OUT_DIR
from validation.harness.landmark_sets import ratio_values
from validation.harness.mp_runner import MPLandmarker, read_rgb

from aesthetica.io import load_image
from aesthetica.detect import detect_faces
from aesthetica.geometry import estimate_camera_pose, normalize_face
from validation.scripts.engine_run_heldout import registry_values, SPECS

ROOT = Path(__file__).resolve().parents[2] / "data" / "face_research_lab_london"
IMG = ROOT / "images"
OUTL = OUT_DIR / "london"
FOLDERS = ["neutral_front", "neutral_left_3quarter", "neutral_right_3quarter", "neutral_left_profile",
           "neutral_right_profile", "smiling_front", "smiling_left_3quarter", "smiling_right_3quarter",
           "smiling_left_profile", "smiling_right_profile"]

# template index -> MediaPipe index (or tuple = mean of several). Sides are the SUBJECT's.
TEMPLATE_MAP = {
    "pupil_r": (0, 468), "pupil_l": (1, 473),
    "exocanthion_r": (18, 33), "endocanthion_r": (22, 133), "endocanthion_l": (23, 362), "exocanthion_l": (27, 263),
    "cheilion_r": (87, 61), "cheilion_l": (93, 291), "labrale_superius": (90, 0), "labrale_inferius": (106, 17),
    "stomion": ((96, 101), (13, 14)), "subnasale": (55, 2), "menton": (129, 152),
}
TEMPLATE_NOTES = {
    "pupil": "template 0/1 = pupil centre (singleton points); MediaPipe 468/473 = iris centre",
    "canthi": "template eye-contour loops 2-9/10-17 are IRIS contours; eyelid corners are 18 (subject-right outer), "
              "22 (right inner), 23 (left inner), 27 (left outer); lids 19-21/28-30, 24-26/31-33",
    "mouth": "87/93 mouth corners; 90 upper-lip top midline; 106 lower-lip bottom midline; 96/101 = midline of the "
             "upper/lower inner lip lines (coincide for closed mouths)",
    "subnasale": "55 = common end point of the nostril/columella polylines (moderate ambiguity vs MediaPipe 2)",
    "menton": "129 = lowest point of the chin outline (moderate ambiguity: outline point vs MediaPipe 152)",
    "iris": "horizontal iris diameter: template |4-8| (subject-right), |12-16| (left); MediaPipe |469-471|, |474-476|",
    "not_mapped": "brows, nasal alae, jaw/cheek outline, ears and hairline have no 1:1 MediaPipe counterpart and are "
                  "not used for accuracy",
}


def read_tem(p: Path) -> np.ndarray:
    L = p.read_text().split("\n")
    n = int(L[0])
    return np.array([[float(v) for v in L[1 + i].split()] for i in range(n)])


def pts(P, spec):
    if isinstance(spec, tuple):
        return np.mean([P[i, :2] for i in spec], axis=0)
    return P[spec, :2]


def template_rows(mp):
    rows = []
    for jp in sorted((IMG / "neutral_front").glob("*.jpg")):
        tem = read_tem(jp.with_suffix(".tem"))
        rgb = read_rgb(jp)
        det = mp.detect(rgb)
        img = load_image(str(jp))
        faces = detect_faces(img, tta=8)
        r = {"image": jp.stem, "ipd_manual_px": float(np.linalg.norm(tem[0] - tem[1])),
             "iris_manual_px": [float(np.linalg.norm(tem[4] - tem[8])), float(np.linalg.norm(tem[12] - tem[16]))],
             "enen_manual_px": float(np.linalg.norm(tem[22] - tem[23])),
             "exex_manual_px": float(np.linalg.norm(tem[18] - tem[27]))}
        for tag, L in (("mp", det["faces"][0]["lm"] if det["n_faces"] else None),
                       ("eng", faces[0].landmarks if faces else None)):
            if L is None:
                r[f"{tag}_detected"] = False
                continue
            r[f"{tag}_detected"] = True
            r[f"{tag}_err_px"] = {k: (pts(L, m) - pts(tem, t)).tolist() for k, (t, m) in TEMPLATE_MAP.items()}
            r[f"{tag}_iris_px"] = [float(np.linalg.norm(L[469, :2] - L[471, :2])), float(np.linalg.norm(L[474, :2] - L[476, :2]))]
            r[f"{tag}_ipd_px"] = float(np.linalg.norm(L[468, :2] - L[473, :2]))
            r[f"{tag}_enen_px"] = float(np.linalg.norm(L[133, :2] - L[362, :2]))
            r[f"{tag}_exex_px"] = float(np.linalg.norm(L[33, :2] - L[263, :2]))
            fc_r = (L[33, :2] + L[133, :2]) / 2; fc_l = (L[362, :2] + L[263, :2]) / 2
            r[f"{tag}_fissure_ctr_px"] = float(np.linalg.norm(fc_r - fc_l))
            if tag == "eng":
                r["eng_sd_px"] = {k: (np.nanmean([faces[0].landmark_sd[i] for i in (m if isinstance(m, tuple) else (m,))], axis=0)).tolist()
                                  for k, (t, m) in TEMPLATE_MAP.items()}
                r["eng_blink"] = {k: faces[0].blendshapes.get(k) for k in ("eyeBlinkLeft", "eyeBlinkRight")} if faces[0].blendshapes else None
        rows.append(r)
    return rows


def engine_rows():
    out = []
    for fd in FOLDERS:
        for jp in sorted((IMG / fd).glob("*.jpg")):
            r = {"folder": fd, "image": jp.stem, "subject": jp.stem.split("_")[0]}
            try:
                img = load_image(str(jp))
                faces = detect_faces(img, tta=8)
                r["n_faces"] = len(faces)
                if faces:
                    f = faces[0]
                    L = f.landmarks
                    r["ratio_raw"] = ratio_values(L)
                    r["reg_raw"] = registry_values(L, "image")
                    pose = estimate_camera_pose(img, f)
                    r["pose"] = {"yaw": pose.yaw, "pitch": pose.pitch, "roll": pose.roll, "sd": list(pose.pose_sd),
                                 "f35": pose.f35, "f35_source": pose.f35_source, "view_class": pose.view_class,
                                 "dist_est": pose.distance_m["est"], "dist_method": pose.distance_m["method"],
                                 "iris_valid": bool((pose.distance_m.get("iris") or {}).get("valid"))}
                    nf = normalize_face(img, f, pose)
                    r["ratio_norm"] = ratio_values(nf.landmarks_frontal)
                    r["reg_norm"] = registry_values(nf.landmarks_frontal, "frontal")
                    r["vis_mean"] = float(np.mean(f.visibility))
                    r["blend"] = {k: f.blendshapes.get(k) for k in ("mouthSmileLeft", "mouthSmileRight", "eyeBlinkLeft",
                                                                     "eyeBlinkRight", "jawOpen")} if f.blendshapes else None
            except Exception as e:
                r["error"] = f"{type(e).__name__}: {e}"
            out.append(r)
        print(fd, "done", flush=True)
    return out


def main(what="all"):
    OUTL.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    if what in ("all", "template"):
        with MPLandmarker(num_faces=2) as mp:
            rows = template_rows(mp)
        with open(OUTL / "london_template_rows.jsonl", "w") as f:
            for r in rows:
                f.write(json.dumps(r) + "\n")
        print("template rows", len(rows), f"{time.time()-t0:.0f}s", flush=True)
    if what in ("all", "engine"):
        rows = engine_rows()
        with open(OUTL / "london_engine_rows.jsonl", "w") as f:
            for r in rows:
                f.write(json.dumps(r) + "\n")
        print("engine rows", len(rows), f"{time.time()-t0:.0f}s")


if __name__ == "__main__":
    main(*(sys.argv[1:2] or ["all"]))
