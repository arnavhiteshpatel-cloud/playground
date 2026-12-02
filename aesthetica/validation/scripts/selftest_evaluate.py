"""Self-test of evaluate.py's acceptance logic with two fake 'engines' on the DEV split:
(a) null correction: frontal_landmarks = raw MediaPipe 2D landmarks (must NOT be accepted anywhere it matters);
(b) oracle correction: frontal_landmarks = GT frontal-orthographic landmarks + 0.5 mm noise (must be accepted where
    raw drift is large), with ratio_ci95 from a deliberately over-confident interval (coverage must come out low)."""
import json
import numpy as np
from validation.harness.dataset import Dataset
from validation.harness.evaluate import evaluate, summarize, acceptance, baseline_rows
from validation.harness.landmark_sets import ratio_values
from validation.harness.geometry import OUT_DIR, VALIDATION_ROOT

ds = Dataset("dev")
raw = {}
errs = np.load(OUT_DIR / "baseline" / "errors_dev.npz")
base = {json.loads(l)["item_id"]: json.loads(l) for l in (OUT_DIR / "baseline" / "per_item_dev.jsonl").read_text().splitlines()}
rng = np.random.default_rng(0)
tmp = OUT_DIR / "baseline"
fa, fb = open(tmp / "fake_null.jsonl", "w"), open(tmp / "fake_oracle.jsonl", "w")
from validation.harness.mp_runner import MPLandmarker
with MPLandmarker() as mp:
    for rec in ds.records():
        if rec.experiment not in ("yaw_sweep", "distance_dolly", "pitch_sweep"):
            continue
        det = mp.detect(rec.image())
        if not det["n_faces"]:
            continue
        lm = det["faces"][0]["lm"][:, :2]
        g = rec.gt()
        fa.write(json.dumps({"item_id": rec.item_id, "landmarks": lm.tolist(), "frontal_landmarks": lm.tolist()}) + "\n")
        p = g["p_head_m"][:, :2].astype(float) + rng.normal(0, 0.0005, (478, 2))
        fl = p * np.array([1, -1])
        r = ratio_values(p)
        ci = {k: [v * 0.995, v * 1.005] for k, v in r.items()}       # over-confident +-0.5 %
        fb.write(json.dumps({"item_id": rec.item_id, "landmarks": lm.tolist(), "frontal_landmarks": fl.tolist(),
                             "ratios": r, "ratio_ci95": ci}) + "\n")
fa.close(); fb.close()
out = {}
for name in ("fake_null", "fake_oracle"):
    rows = evaluate("dev", tmp / f"{name}.jsonl")
    acc = acceptance(baseline_rows("dev"), rows)
    s = summarize(rows)
    out[name] = {"accepted": {e: {k: v["accepted"] for k, v in d.items()} for e, d in acc.items()},
                 "coverage": {e: s[e].get("ci95_coverage") for e in s if s[e].get("ci95_coverage")}}
    n_acc = sum(v for d in out[name]["accepted"].values() for v in d.values())
    n_all = sum(len(d) for d in out[name]["accepted"].values())
    print(name, f"accepted {n_acc}/{n_all} (experiment x ratio)", json.dumps(out[name]["coverage"])[:300])
(VALIDATION_ROOT / "results" / "evaluate_selftest.json").write_text(json.dumps(out, indent=1))
