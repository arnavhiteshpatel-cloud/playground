"""D-013 absolute-scale check on real faces (London neutral + smiling front, 102 subjects).

Iris-based scale as implemented by the engine's calibration: mm_per_px = HVID (11.7 mm) / (MediaPipe horizontal iris
diameter / 1.06). Tested quantities:
  * implied inter-pupillary distance (iris-centre distance 468-473 x mm_per_px) per image, vs adult norms;
  * same-person re-test: neutral front vs smiling front (same session, camera, distance) -> per-image scale noise;
  * the same with the MANUAL template iris and pupil annotations (neutral only) for comparison;
  * engine eye-open gate outcome (blink scores) as reported by the detector.
Output: validation/out/v2/iris_scale.jsonl (numbers only).
"""
from __future__ import annotations

import csv
import json
from pathlib import Path

import numpy as np

from validation.harness.geometry import OUT_DIR, VALIDATION_ROOT
from aesthetica.io import load_image
from aesthetica.detect import detect_faces
from aesthetica.geometry.calibration import HVID_MM, MP_IRIS_OVER_ANATOMICAL

LON = VALIDATION_ROOT.parent / "data" / "face_research_lab_london"


def main():
    info = {r["face_id"]: r for r in csv.DictReader(open(LON / "london_faces_info.csv"))}
    tem = {json.loads(l)["image"].split("_")[0]: json.loads(l) for l in (OUT_DIR / "london" / "london_template_rows.jsonl").read_text().splitlines()}
    out = open(OUT_DIR / "v2" / "iris_scale.jsonl", "w")
    for fd in ("neutral_front", "smiling_front"):
        for jp in sorted((LON / "images" / fd).glob("*.jpg")):
            sid = jp.stem.split("_")[0]
            img = load_image(str(jp))
            faces = detect_faces(img, tta=8)
            r = {"folder": fd, "subject": sid, "sex": info.get(sid, {}).get("face_gender"), "eth": info.get(sid, {}).get("face_eth")}
            if faces:
                L = faces[0].landmarks
                iris = [float(np.linalg.norm(L[469, :2] - L[471, :2])), float(np.linalg.norm(L[474, :2] - L[476, :2]))]
                ipd = float(np.linalg.norm(L[468, :2] - L[473, :2]))
                mm_px = HVID_MM / (np.mean(iris) / MP_IRIS_OVER_ANATOMICAL)
                r.update({"iris_px": iris, "ipd_px": ipd, "implied_ipd_mm": ipd * mm_px,
                          "iris_lr_ratio": iris[0] / iris[1],
                          "blink": {k: (faces[0].blendshapes or {}).get(k) for k in ("eyeBlinkLeft", "eyeBlinkRight")}})
                if fd == "neutral_front" and sid in tem:
                    t = tem[sid]
                    r["manual_implied_ipd_mm"] = HVID_MM * t["ipd_manual_px"] / float(np.mean(t["iris_manual_px"]))
            out.write(json.dumps(r) + "\n"); out.flush()
        print(fd, "done", flush=True)


if __name__ == "__main__":
    main()
