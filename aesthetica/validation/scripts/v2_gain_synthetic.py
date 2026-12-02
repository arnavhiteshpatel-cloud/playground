"""Landmark/measurement 'gain' on the synthetic identities: all 9 geometries (base + id01..id08) rendered in the same
6 views, analysed by the full pipeline with trustworthy EXIF. Truth = deformation-true GT (base GT points carried by
the known deformation, `uv_transported` layer) through the engine's own registry formulas.
    gain(measure, identity, view) = (engine(identity) - engine(base)) / (truth(identity) - truth(base))
Output: validation/out/v2/gain_synthetic.jsonl
"""
from __future__ import annotations

import copy
import json
import os
import time

import numpy as np

os.environ.setdefault("AESTHETICA_VALIDATION_TEAM", "1")
from validation.harness.dataset import render_and_gt
from validation.harness.geometry import OUT_DIR
from validation.harness.gt_landmarks import load_definition
from validation.harness.render import Renderer
from validation.scripts.v2_make_jobs import with_exif
from validation.scripts.v2_guidance_fusion import run_one, BASE, EYE
from validation.scripts.engine_run_heldout import SPECS

from aesthetica.measure import compute_from_landmarks, get_spec

V2 = OUT_DIR / "v2"
IDENTS = ["base", "id01", "id02", "id03", "id04", "id05", "id06", "id07", "id08"]
VIEWS = {
    "frontal_50mm_0.8m": {},
    "yaw-15": {"yaw": -15}, "yaw+15": {"yaw": 15},
    "dolly_0.6m": {"dist": 0.6, "dolly": {"target_px": 180}},
    "dolly_1.2m": {"dist": 1.2, "dolly": {"target_px": 180}},
    "selfie_26mm_0.4m": {"f35": 26, "dist": 0.4, "cam_pitch": -8, "pitch": -3, "light": {"az": 15, "el": 30}, "key_I": 1.9, "amb_I": 0.7, "shadow_radius": 3},
}


def truth_values(ident, kind):
    d = load_definition(ident, "transported" if (kind == "transported" and ident != "base") else "mp")
    pts = d["p_head_m"].astype(float) * np.array([1.0, -1.0, -1.0]) * 1000.0
    out = {}
    for mid in SPECS:
        spec = get_spec(mid)
        if any(EYE.search(l) for l in spec.get("anatomical_landmarks", [])):
            continue
        try:
            out[mid] = float(compute_from_landmarks(mid, pts, frame="frontal"))
        except Exception:
            pass
    return out


def main():
    rows = []
    t0 = time.time()
    with Renderer() as r:
        for ident in IDENTS:
            tv = {"transported": truth_values(ident, "transported"), "mp": truth_values(ident, "mp")}
            for vname, vv in VIEWS.items():
                view = {**copy.deepcopy(BASE), **copy.deepcopy(vv), "identity": ident}
                if "dolly" in view:
                    view.pop("f35", None)
                png, side = render_and_gt(r, view, "heldout_v2", {})
                src = with_exif(png, V2 / "gain_inputs" / f"{ident}_{vname}", side["intrinsics"]["f35_effective"], view["W"], view["H"])
                c = run_one([str(src)])
                vals = {m["id"]: m["value"] for m in c["measurements"] if m.get("value") is not None and m["id"] in tv["mp"]}
                meth = {m["id"]: [x[1] for x in m["methods"] if (x[2] or 0) > 0] for m in c["measurements"] if m["id"] in tv["mp"]}
                rows.append({"identity": ident, "view": vname, "engine": vals, "methods": meth, "truth": tv, "status": c["status"]})
                print(ident, vname, f"{time.time()-t0:.0f}s", flush=True)
    with open(V2 / "gain_synthetic.jsonl", "w") as f:
        for x in rows:
            f.write(json.dumps(x) + "\n")
    print("done")


if __name__ == "__main__":
    main()
