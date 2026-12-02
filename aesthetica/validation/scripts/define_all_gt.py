"""Define GT landmarks for every identity in experiments/identities.yaml (canonical MediaPipe back-projection)
and compare with barycentric transport of the base definition. Writes harness/gt/<id>_landmarks.npz,
<id>_stability.json and results/gt_definition_summary.json."""
import json, sys, zlib
import numpy as np
from validation.harness.gt_landmarks import (define_identity, save_definition, stability_report, load_definition,
                                             symmetry_check)
from validation.harness.identities import load_spec
from validation.harness.geometry import GT_DIR, VALIDATION_ROOT
from validation.harness.render import Renderer
from validation.harness.mp_runner import MPLandmarker
from validation.harness.landmark_sets import NAMED

spec = load_spec(VALIDATION_ROOT / "experiments" / "identities.yaml")
only = sys.argv[1:] or list(spec["identities"])
summary = {}
with Renderer() as r, MPLandmarker(num_faces=1) as mp:
    for name in only:
        seed = 1234 if name == "base" else 1234 + zlib.crc32(name.encode()) % 1000   # deterministic
        res = define_identity(name, 24, seed, renderer=r, mp=mp)
        save_definition(res)
        rep = stability_report(res)
        (GT_DIR / f"{name}_stability.json").write_text(json.dumps(rep, indent=1))
        mpdef = load_definition(name, "mp"); tr = load_definition(name, "transported")
        core = mpdef["stable_core"]
        d = np.linalg.norm(mpdef["p_head_m"] - tr["p_head_m"], axis=1) * 1000
        summary[name] = {"seed": seed, "n_detected": rep["n_detected"], "stable_core_n": int(core.sum()),
                         "stable_core_rms_mm_median": rep["stable_core"]["rms_mm_median"],
                         "mp_vs_transported_mm_median_core": float(np.median(d[core])),
                         "mp_vs_transported_mm_p90_core": float(np.percentile(d[core], 90))}
        print(name, summary[name], flush=True)
(VALIDATION_ROOT / "results").mkdir(exist_ok=True)
p = VALIDATION_ROOT / "results" / "gt_definition_summary.json"
old = json.loads(p.read_text()) if p.exists() else {}
old.update(summary)
p.write_text(json.dumps(old, indent=1))
