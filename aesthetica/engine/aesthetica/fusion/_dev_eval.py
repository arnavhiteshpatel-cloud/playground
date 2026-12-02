"""DEVELOPMENT-ONLY evaluation of measurement-level fusion on the harness DEVELOPMENT split (identities base, id01,
id02, id03), following VALIDATION_PLAN 5.7: fused error vs the frontal photo / the median input / the best input,
95 % interval coverage, and the duplicate-input check.

Each development item is analysed ONCE on its own by the full pipeline (TTA 8, no EXIF) and its per-input record
(measurements + capture descriptors) is cached; photo sets are then fused offline - identical to what
``pipeline.analyze`` does with several inputs, because every input is analysed independently before fusion.
Sets per identity (dev analogues of the validation team's held-out sets; dev has no yaw 25 / pitch 15 / 0.28 m):
  orig6          frontal 0.8 m, yaw +10, yaw -10, yaw +20, pitch +20, frontal with a hand over the mouth
  mixed_quality  frontal 0.8 m, yaw +20, 26 mm at 0.30 m, pitch +20
  mixed_quality2 frontal 0.8 m, yaw +30, 26 mm at 0.25 m, pitch +10
  moderate       yaw +10, yaw -10, pitch -10, dolly 1.0 m
GT per measurement: ``measure.compute_from_landmarks(frame="frontal")`` on the GT 3D landmarks (frontal orthographic
geometry). Scored: frontal 2D scale-free measurements. Variants: the fusion as shipped vs without the Birge
inflation / systematic floor (``fuse_with_report`` options) to document what each part does.
Outputs (git-ignored): validation/out/multiview_dev/results/fusion_eval.{json,md}, cache/fusion_items_<id>.pkl.

Run: python -m aesthetica.fusion._dev_eval cache base   (one process per identity: memory)
     python -m aesthetica.fusion._dev_eval eval
"""
from __future__ import annotations

import json
import pickle
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT / "validation" / "out" / "multiview_dev"
DEV_IDS = ("base", "id01", "id02", "id03")
ITEMS = {"f0": ("yaw_sweep", "yaw=0"), "y10": ("yaw_sweep", "yaw=10"), "y-10": ("yaw_sweep", "yaw=-10"),
         "y20": ("yaw_sweep", "yaw=20"), "y30": ("yaw_sweep", "yaw=30"), "p20": ("pitch_sweep", "pitch=20"),
         "p10": ("pitch_sweep", "pitch=10"), "p-10": ("pitch_sweep", "pitch=-10"),
         "s030": ("distance_fixed_26mm", "dist=0.3"), "s025": ("distance_fixed_26mm", "dist=0.25"),
         "d100": ("distance_dolly", "dist=1.0"), "hand": ("occlusion", "frontal/hand_mouth")}
SETS = {"orig6": ("f0", "y10", "y-10", "y20", "p20", "hand"), "mixed_quality": ("f0", "y20", "s030", "p20"),
        "mixed_quality2": ("f0", "y30", "s025", "p10"), "moderate": ("y10", "y-10", "p-10", "d100")}
VARIANTS = {"shipped: RE + Birge + jackknife + floor 0.5 + x1.2": {},
            "shipped without x1.2": {"sd_inflation": 1.0},
            "x1.2 only (no Birge, jackknife, floor)": {"systematic_floor": False, "birge": False, "jackknife": False},
            "previous v0.1 (none of these)": {"systematic_floor": False, "birge": False, "jackknife": False,
                                              "sd_inflation": 1.0}}


def _sys_path():
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))


def _light(p: dict) -> dict:
    """Picklable per-input record with what fusion reads."""
    pose, face, q = p.get("pose"), p.get("face"), p.get("quality")
    g = lambda o, k, d=None: (o.get(k, d) if isinstance(o, dict) else getattr(o, k, d)) if o is not None else d
    metrics = g(q, "metrics", {}) or {}
    return {"input_id": p["input_id"], "kind": p.get("kind"), "measurements": list(p.get("measurements") or []),
            "face": SimpleNamespace(blendshapes=dict(g(face, "blendshapes", {}) or {}),
                                    meta={"iod_px": (g(face, "meta", {}) or {}).get("iod_px")}) if face is not None else None,
            "pose": SimpleNamespace(yaw=pose.yaw, pitch=pose.pitch, roll=pose.roll, view_class=pose.view_class,
                                    distance_m={"est": (pose.distance_m or {}).get("est")}) if pose is not None else None,
            "quality": {"metrics": {k: metrics.get(k) for k in ("sharpness", "resolution") if k in metrics},
                        "region_reliability": dict(g(q, "region_reliability", {}) or {})},
            "summary": {"source_name": (p.get("summary") or {}).get("source_name"),
                        "exif": {"file_sha256": ((p.get("summary") or {}).get("exif") or {}).get("file_sha256")}}}


def cache_identity(ident: str):
    _sys_path()
    import aesthetica.fusion as fmod
    from validation.harness.dataset import Dataset
    from aesthetica.pipeline import analyze
    out_p = OUT / "cache" / f"fusion_items_{ident}.pkl"
    have = pickle.loads(out_p.read_bytes()) if out_p.exists() else {}
    ds = Dataset("dev")
    recs = {}
    for r in ds.records(identity=ident):
        for key, (exp, cond) in ITEMS.items():
            if r.experiment == exp and r.condition == cond:
                recs[key] = r
    orig = fmod.fuse_with_report
    captured = {}

    def spy(per_input, options=None):
        captured["p"] = _light(per_input[0])
        return orig(per_input, options)
    fmod.fuse_with_report = spy
    try:
        for key, rec in recs.items():
            if key in have:
                continue
            t0 = time.time()
            analyze([str(rec.image_path)], {"tta": 8, "write_artifacts": False, "reconstruct": False})
            have[key] = captured.pop("p", None)
            print(ident, key, f"{time.time() - t0:.1f}s", flush=True)
            out_p.parent.mkdir(parents=True, exist_ok=True)
            out_p.write_bytes(pickle.dumps(have))
    finally:
        fmod.fuse_with_report = orig
    gt = recs["f0"].gt()
    (OUT / "cache" / f"fusion_gt_{ident}.npy").write_bytes(pickle.dumps(gt["p_head_m"]))


def evaluate(ids=DEV_IDS) -> dict:
    from aesthetica.fusion import fuse_with_report
    from aesthetica.measure import compute_from_landmarks, measurement_specs
    from aesthetica.reconstruct._dev_eval import gt_to_engine_mm
    specs = {s["id"]: s for s in measurement_specs()}
    scored = [m for m, s in specs.items() if s.get("view") == "frontal" and s.get("dims") != "3d"
              and not s.get("absolute_scale_required")]
    rows = []
    dup = []
    for ident in ids:
        cp = OUT / "cache" / f"fusion_items_{ident}.pkl"
        if not cp.exists():
            continue
        items = pickle.loads(cp.read_bytes())
        Xgt = gt_to_engine_mm(pickle.loads((OUT / "cache" / f"fusion_gt_{ident}.npy").read_bytes()))
        gt = {}
        for m in scored:
            try:
                gt[m] = float(compute_from_landmarks(m, Xgt, frame="frontal"))
            except Exception:
                pass
        for set_name, keys in SETS.items():
            if not all(items.get(k) for k in keys):
                continue
            per = []
            for j, k in enumerate(keys):
                d = dict(items[k])
                d["input_id"] = f"img{j}"
                d["summary"] = dict(d["summary"], exif={"file_sha256": f"{ident}-{k}"})
                per.append(d)
            singles = {f"img{j}": {m.id: m for m in items[k]["measurements"]} for j, k in enumerate(keys)}
            for vname, vopt in VARIANTS.items():
                fused, rep = fuse_with_report(per, vopt)
                for m in fused:
                    if m.id not in gt or m.value is None:
                        continue
                    g = gt[m.id]
                    errs = {iid: abs(sm[m.id].value - g) for iid, sm in singles.items()
                            if m.id in sm and sm[m.id].value is not None}
                    single_cov = [sm[m.id].ci95[0] <= g <= sm[m.id].ci95[1] for sm in singles.values()
                                  if m.id in sm and sm[m.id].ci95]
                    used = [e["input_id"] for e in m.per_input if (e.get("weight") or 0) > 0]
                    rows.append({"identity": ident, "set": set_name, "variant": vname, "id": m.id, "gt": g,
                                 "fused": m.value, "sd": m.sd, "fused_err": abs(m.value - g), "n_used": len(used),
                                 "covered": bool(m.ci95 and m.ci95[0] <= g <= m.ci95[1]),
                                 "frontal_err": errs.get("img0"), "median_err": float(np.median(list(errs.values()))) if errs else None,
                                 "best_err": min(errs.values()) if errs else None, "single_cov": single_cov,
                                 "single_sd_median": float(np.median([sm[m.id].sd for sm in singles.values()
                                                                      if m.id in sm and sm[m.id].sd])) if errs else None})
        # duplicate check (shipped variant): frontal photo twice
        d0 = dict(items["f0"], input_id="img0")
        d1 = dict(items["f0"], input_id="img1")
        fused, _ = fuse_with_report([d0, d1])
        one = {m.id: m.sd for m in items["f0"]["measurements"] if m.sd}
        r = [m.sd / one[m.id] for m in fused if m.sd and m.id in one]
        dup.append({"identity": ident, "median_sd_ratio_twice_vs_once": float(np.median(r)) if r else None})
    return {"rows": rows, "duplicate_check": dup}


def summarise(out: dict) -> str:
    import collections
    rows = [r for r in out["rows"] if r["n_used"] >= 2]
    lines = ["| set | variant | n (id x measure, >= 2 inputs) | coverage fused ci95 | coverage single ci95 | "
             "fused SD / median single SD | geo-mean err ratio fused/frontal | fused/median input | fused <= median input |",
             "|---|---|---|---|---|---|---|---|---|"]
    g = collections.OrderedDict()
    for r in rows:
        g.setdefault((r["set"], r["variant"]), []).append(r)
    for (sname, vname), rs in g.items():
        cov = np.mean([r["covered"] for r in rs])
        scov = np.mean([c for r in rs for c in r["single_cov"]])
        wr = np.median([r["sd"] / r["single_sd_median"] for r in rs if r["single_sd_median"]])
        rf = [r["fused_err"] / r["frontal_err"] for r in rs if r["frontal_err"]]
        rm = [r["fused_err"] / r["median_err"] for r in rs if r["median_err"]]
        gm = lambda a: float(np.exp(np.mean(np.log(np.asarray(a) + 1e-9)))) if a else float("nan")
        le = np.mean([r["fused_err"] <= r["median_err"] + 1e-12 for r in rs if r["median_err"] is not None])
        lines.append(f"| {sname} | {vname} | {len(rs)} | {cov:.3f} | {scov:.3f} | {wr:.2f} | {gm(rf):.3f} | {gm(rm):.3f} | {le:.2f} |")
    for d in out["duplicate_check"]:
        lines.append(f"* {d['identity']}: same photo twice -> median SD ratio vs once = {d['median_sd_ratio_twice_vs_once']:.3f}")
    return "\n".join(lines)


def main():
    a = sys.argv[1:]
    if a and a[0] == "cache":
        for ident in (a[1:] or DEV_IDS):
            cache_identity(ident)
        return
    _sys_path()
    out = evaluate()
    res = OUT / "results"
    res.mkdir(parents=True, exist_ok=True)
    (res / "fusion_eval.json").write_text(json.dumps(out, indent=1, default=float))
    md = summarise(out)
    (res / "fusion_eval.md").write_text(md + "\n")
    print(md)


if __name__ == "__main__":
    main()
