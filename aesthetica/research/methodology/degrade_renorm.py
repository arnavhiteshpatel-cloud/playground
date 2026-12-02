"""Re-score the degradation-calibration copies with the exposure-normalised appearance model ('expnorm_v1').
Landmarks are re-detected on each copy (TTA 4) as at runtime.  Output: data/derived/degrade_calib_n.jsonl
(key, cond, z_app_n, z_app_plain_redetect, crop skin luminance and the normalisation gain)."""
from __future__ import annotations

import json
import sys

import numpy as np

from common import DERIVED, ROOT, load_feature

sys.path.insert(0, str(ROOT / "engine"))


def main():
    from aesthetica.aesthetics import appearance as A
    from aesthetica.detect import detect_faces
    from aesthetica.io import load_image
    from exposure_test import fit_app
    pn, pp = fit_app("siglipb16n_loose"), fit_app("siglipb16_loose")
    sess = A._session(threads=2)
    rows = [json.loads(l) for l in (DERIVED / "degrade_calib.jsonl").read_text().splitlines()]
    rows = [r for r in rows if r.get("usable")]
    outp = DERIVED / "degrade_calib_n.jsonl"
    done = set()
    if outp.exists():
        done = {(d["key"], d["cond"]) for d in map(json.loads, outp.read_text().splitlines())}
    shard, nshard = (int(x) for x in (sys.argv[1].split("/") if len(sys.argv) > 1 else ("0", "1")))
    for i, r in enumerate(rows):
        if (r["key"], r["cond"]) in done or i % nshard != shard:
            continue
        if r["cond"] == "orig":
            js, _ = load_feature(r["key"])
            path = ROOT / js["path"]
        else:
            base = str(DERIVED / "degraded" / f"{r['key']}__{r['cond']}")
            path = base + ".jpg" if __import__("os").path.exists(base + ".jpg") else base + ".png"
        img = load_image(str(path))
        faces = detect_faces(img, tta=4)
        if not faces:
            continue
        lm = faces[0].landmarks
        cr = A.aligned_crop(img.rgb, lm)
        y = A.skin_luminance(cr, A.skin_mask_in_crop(lm))
        _, g = A.exposure_normalise(cr, lm)
        male = r["sex"] == "male"
        rec = {"key": r["key"], "cond": r["cond"], "sex": r["sex"], "skin_Y": y, "gain": g,
               "z_app_n": pn(A.embed_face(img.rgb, lm, sess, preproc="expnorm_v1"), male),
               "z_app_plain_redetect": pp(A.embed_face(img.rgb, lm, sess, preproc="plain"), male)}
        with open(outp, "a") as f:
            f.write(json.dumps(rec) + "\n")
        if i % 50 == 0:
            print(i, r["key"], r["cond"], flush=True)


if __name__ == "__main__":
    main()
