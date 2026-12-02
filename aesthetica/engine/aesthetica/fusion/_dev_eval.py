"""DEVELOPMENT-ONLY evaluation of measurement-level fusion on the harness DEVELOPMENT split (identities base, id01,
id02, id03), following VALIDATION_PLAN 5.7: fused error vs the best single input (oracle) and vs the median of the
inputs, interval coverage, robustness to a degraded input, and the duplicate-input (correlation) check.

Input set per identity (6 photos, analysed independently by the full pipeline, no EXIF):
  frontal 50 mm @ 0.8 m (yaw 0), yaw +10, yaw -10, yaw +20, pitch +20, and frontal with a hand over the mouth.
Ground truth per measurement: ``measure.compute_from_landmarks(frame="frontal")`` on the GT 3D landmarks (engine
head frame, i.e. the orthographic frontal geometry). Only frontal 2D scale-free measurements (ratios, indices,
angles) are scored; mm measurements need an absolute scale that the renders cannot validate (closed eyes, no iris).
Outputs (git-ignored): validation/out/multiview_dev/results/fusion_eval.{json,md}.

Run: python -m aesthetica.fusion._dev_eval
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT / "validation" / "out" / "multiview_dev"
DEV_IDS = ("base", "id01", "id02", "id03")
SET = (("yaw_sweep", "yaw=0"), ("yaw_sweep", "yaw=10"), ("yaw_sweep", "yaw=-10"), ("yaw_sweep", "yaw=20"),
       ("pitch_sweep", "pitch=20"), ("occlusion", "frontal/hand_mouth"))


def _sys_path():
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))


def run(ids=DEV_IDS) -> dict:
    """Per identity (cached in results/fusion_eval_<id>.json so that a killed run can resume)."""
    rows, dup = [], []
    for ident in ids:
        p = OUT / "results" / f"fusion_eval_{ident}.json"
        if not p.exists():
            r = run_one(ident)
            if r is None:
                continue
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(json.dumps(r, default=float))
        r = json.loads(p.read_text())
        rows += r["rows"]
        dup += r["duplicate_check"]
    return {"rows": rows, "duplicate_check": dup}


def run_one(ident: str) -> dict | None:
    _sys_path()
    from validation.harness.dataset import Dataset
    from aesthetica.measure import compute_from_landmarks, measurement_specs
    from aesthetica.pipeline import analyze
    from aesthetica.reconstruct._dev_eval import gt_to_engine_mm
    ds = Dataset("dev")
    ids = (ident,)
    specs = {s["id"]: s for s in measurement_specs()}
    scored = [m for m, s in specs.items() if s.get("view") == "frontal" and s.get("dims") != "3d"
              and not s.get("absolute_scale_required")]
    rows = []
    dup = []
    for ident in ids:
        recs = {}
        for r in ds.records(identity=ident):
            for exp, cond in SET:
                if r.experiment == exp and r.condition == cond:
                    recs[(exp, cond)] = r
        if len(recs) < len(SET):
            print("missing items for", ident, [k for k in SET if k not in recs])
            continue
        order = [recs[k] for k in SET]
        Xgt = gt_to_engine_mm(order[0].gt()["p_head_m"])
        gt = {}
        for m in scored:
            try:
                gt[m] = float(compute_from_landmarks(m, Xgt, frame="frontal"))
            except Exception:
                pass
        t0 = time.time()
        res = analyze([str(r.image_path) for r in order], {"tta": 8, "write_artifacts": False, "reconstruct": False})
        dt = time.time() - t0
        ids_in = [e["input_id"] for e in res["inputs"]]
        for m in res["measurements"]:
            if m["id"] not in gt or m["value"] is None:
                continue
            g = gt[m["id"]]
            per = {}
            for p in m["per_input"]:          # first entry per input = its primary value (secondaries follow)
                if p.get("value") is not None and not str(p.get("excluded_reason") or "").startswith("secondary"):
                    per.setdefault(p["input_id"], p)
            errs = {k: abs(p["value"] - g) for k, p in per.items()}
            used = [k for k, p in per.items() if (p.get("weight") or 0) > 0]
            rows.append({"identity": ident, "id": m["id"], "unit": m["unit"], "gt": g, "fused": m["value"],
                         "fused_err": abs(m["value"] - g), "sd": m["sd"],
                         "covered": (m["ci95"] is not None and m["ci95"][0] <= g <= m["ci95"][1]),
                         "n_used": len(used), "per_input_err": errs,
                         "frontal_err": errs.get(ids_in[0]), "best_err": min(errs.values()) if errs else None,
                         "median_err": float(np.median(list(errs.values()))) if errs else None,
                         "used_inputs": used})
        # duplicate check: the frontal photo twice vs once
        one = analyze([str(order[0].image_path)], {"tta": 8, "write_artifacts": False, "reconstruct": False})
        two = analyze([str(order[0].image_path)] * 2, {"tta": 8, "write_artifacts": False, "reconstruct": False})
        s1 = {m["id"]: m["sd"] for m in one["measurements"] if m["sd"]}
        s2 = {m["id"]: m["sd"] for m in two["measurements"] if m["sd"]}
        dup.append({"identity": ident, "median_sd_ratio_twice_vs_once": float(np.median([s2[k] / s1[k] for k in s1 if k in s2]))})
        rows.append({"identity": ident, "_timing_s": dt, "_outliers": res["fusion"].get("outliers", []),
                     "_summary": res["fusion"].get("summary", [])})
        print(ident, f"{dt:.1f}s", flush=True)
    return {"rows": rows, "duplicate_check": dup}


def summarise(out: dict) -> str:
    rows = [r for r in out["rows"] if "id" in r]
    multi = [r for r in rows if r["n_used"] >= 2]
    f = lambda k, rs: float(np.median([r[k] for r in rs if r.get(k) is not None]))
    rel = lambda rs, k: float(np.median([r["fused_err"] / max(r[k], 1e-9) for r in rs if r.get(k) not in (None, 0)]))
    lines = ["| set | n (identity x measurement) | median |err| fused | frontal photo only | median of inputs | "
             "best single input (oracle) | fused <= frontal-only (share) | 95 % CI coverage |", "|---|---|---|---|---|---|---|---|"]
    for name, rs in (("all fused measurements", rows), ("measurements fused from >= 2 inputs", multi)):
        if not rs:
            continue
        share = float(np.mean([r["fused_err"] <= r["frontal_err"] + 1e-12 for r in rs if r.get("frontal_err") is not None]))
        cov = float(np.mean([r["covered"] for r in rs]))
        lines.append(f"| {name} | {len(rs)} | {f('fused_err', rs):.4f} | {f('frontal_err', rs):.4f} | "
                     f"{f('median_err', rs):.4f} | {f('best_err', rs):.4f} | {share:.2f} | {cov:.2f} |")
    lines.append("")
    lines.append("Median per-measurement ratio fused error / frontal-only error: "
                 f"{rel(multi, 'frontal_err'):.2f}; / median-of-inputs error: {rel(multi, 'median_err'):.2f}")
    for d in out["duplicate_check"]:
        lines.append(f"* {d['identity']}: same photo given twice -> median SD ratio vs once = {d['median_sd_ratio_twice_vs_once']:.3f}")
    outl = [o for r in out["rows"] if "_outliers" in r for o in r["_outliers"]]
    lines.append(f"* outliers flagged/excluded: {len(outl)}; examples:")
    for o in outl[:6]:
        lines.append(f"  - {o['explanation']}")
    return "\n".join(lines)


def main():
    ids = tuple(a for a in sys.argv[1:] if a in DEV_IDS) or DEV_IDS
    out = run(ids)
    res = OUT / "results"
    res.mkdir(parents=True, exist_ok=True)
    (res / "fusion_eval.json").write_text(json.dumps(out, indent=1, default=float))
    md = summarise(out)
    (res / "fusion_eval.md").write_text(md + "\n")
    print(md)


if __name__ == "__main__":
    main()
