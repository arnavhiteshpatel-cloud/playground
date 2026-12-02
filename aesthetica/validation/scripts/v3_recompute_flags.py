"""v3 tasks 3 + 4 on real faces (London neutral fronts of 3 v3 subjects; outputs in validation/out/v3/recompute/):

Task 3 (attenuation flags): which measurements carry `attenuated`/policy in result.json; compare with v2 gain classes;
check that not_graded measurements never appear as basis of strengths, weaker points, region observations or
recommendations (recursive search of the basis structures for measurement ids).
Task 4 (recompute): override one landmark (pronasale-area / alar point) -> which measurements change vs the engine's own
dependency sets; result.json byte-identical before/after; overriding back to the original coordinates reproduces the
original values.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np

from validation.harness.geometry import OUT_DIR, VALIDATION_ROOT
from aesthetica.pipeline import analyze
from aesthetica.measure import measurement_specs
from aesthetica.measure.recompute import recompute, measurement_dependencies

ROOT = VALIDATION_ROOT.parent
LON = ROOT / "data" / "face_research_lab_london" / "images" / "neutral_front"
OUT = OUT_DIR / "v3" / "recompute"


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def ids_in(obj, ids):
    found = set()
    def walk(o):
        if isinstance(o, dict):
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
        elif isinstance(o, str) and o in ids:
            found.add(o)
    walk(obj)
    return found


def main():
    subs = json.loads((OUT_DIR / "v3" / "london_subjects.json").read_text())["subjects"][:3]
    info = {}
    import csv
    for r in csv.DictReader(open(ROOT / "data" / "face_research_lab_london" / "london_faces_info.csv")):
        info[r["face_id"]] = r["face_gender"]
    gain = json.loads((VALIDATION_ROOT / "results" / "engine_validation_v2.json").read_text()).get("gain_classes", {})
    exp_ng = {k.split(":", 1)[1] for k, d in gain.items() if k.startswith("reg:") and d["class"] == "strongly_attenuated"}
    exp_w = {k.split(":", 1)[1] for k, d in gain.items() if k.startswith("reg:") and d["class"] == "attenuated_stable"}
    specs = {s["id"]: s for s in measurement_specs()}
    report = {"subjects": subs, "items": []}
    for sid in subs:
        src = sorted(LON.glob(f"{sid}_*.jpg"))[0]
        adir = OUT / sid
        adir.mkdir(parents=True, exist_ok=True)
        res = analyze([str(src)], {"output_dir": str(adir), "write_artifacts": True, "reconstruct": False,
                                   "sex_presentation": info[sid]})
        rp = adir / "result.json"
        if not rp.exists():
            (adir / "result.json").write_text(json.dumps(res))
        R = json.loads(rp.read_text())
        ms = R["measurements"]
        flagged = {m["id"]: (m.get("attenuation") or {}).get("policy") if isinstance(m.get("attenuation"), dict) else m.get("attenuation")
                   for m in ms if m.get("attenuated")}
        ng = {k for k, v in flagged.items() if v == "not_graded"}
        wd = {k for k, v in flagged.items() if v == "widen"}
        a = R.get("assessment") or {}
        uses = {"strengths": ids_in(a.get("strengths"), ng), "weaker_points": ids_in(a.get("weaker_points"), ng),
                "components": ids_in(a.get("components"), ng), "regions": ids_in(R.get("regions"), ng),
                "recommendations": ids_in(R.get("recommendations"), ng)}
        interp_ng = [m["id"] for m in ms if m["id"] in ng and isinstance(m.get("interpretation"), dict)
                     and (m["interpretation"].get("text") or m["interpretation"].get("framework"))]
        role_ng = {m["id"]: m.get("role") for m in ms if m["id"] in ng}
        item = {"subject": sid, "n_measurements": len(ms), "not_graded_flagged": sorted(ng), "widen_flagged": sorted(wd),
                "expected_not_graded_missing": sorted((exp_ng & set(specs)) - ng),
                "expected_widen_missing": sorted((exp_w & set(specs)) - wd - ng),
                "flagged_not_in_v2_lists": sorted(set(flagged) - exp_ng - exp_w),
                "not_graded_used_in": {k: sorted(v) for k, v in uses.items()},
                "not_graded_with_interpretation": interp_ng, "not_graded_roles": role_ng,
                "score": (a.get("overall") or {}).get("score")}
        # ---- recompute
        h0 = sha(rp)
        e0 = next(e for e in R["inputs"] if e.get("landmarks"))
        iid = e0["input_id"]
        L = np.asarray(e0["landmarks"], float)
        idx = 129                                    # alar crease (subject right)
        iod = float(np.linalg.norm(L[33, :2] - L[263, :2]))
        moved = [float(L[idx, 0] - 0.04 * iod), float(L[idx, 1])]   # 4 % IOD outward
        try:
            r1 = recompute(str(adir), {iid: {str(idx): moved}})
            changed = {m["id"] for m in r1["measurements"] if m.get("manual_override")}
            dep = {mid for mid, s in specs.items() if idx in measurement_dependencies(s)}
            orig = {m["id"]: m for m in ms}
            new = {m["id"]: m for m in r1["measurements"]}
            unchanged_ok = all((orig[k].get("value") == new[k].get("value")) for k in orig if k in new and k not in changed)
            r2 = recompute(str(adir), {iid: {str(idx): [float(L[idx, 0]), float(L[idx, 1])]}})
            diffs = []
            for m in r2["measurements"]:
                o = orig.get(m["id"])
                if o and o.get("value") is not None and m.get("value") is not None:
                    diffs.append(abs(m["value"] - o["value"]) / (abs(o["value"]) + 1e-9))
            item["recompute"] = {"input_id": iid, "landmark": idx, "shift_px": 0.04 * iod,
                                 "n_changed": len(changed), "n_dependent_by_engine": len(dep),
                                 "changed_not_dependent": sorted(changed - dep), "dependent_not_changed": sorted(dep - changed)[:40],
                                 "non_changed_values_identical": bool(unchanged_ok),
                                 "result_json_unchanged": sha(rp) == h0,
                                 "result_manual_written": (adir / "result_manual.json").exists(),
                                 "revert_max_rel_diff": float(max(diffs)) if diffs else None,
                                 "revert_n_rel_diff_gt_1e-6": int(sum(d > 1e-6 for d in diffs)),
                                 "score_before": (R.get("assessment") or {}).get("overall", {}).get("score"),
                                 "score_after_override": ((r1.get("assessment") or {}).get("overall") or {}).get("score"),
                                 "score_after_revert": ((r2.get("assessment") or {}).get("overall") or {}).get("score")}
        except Exception as ex:
            import traceback
            item["recompute"] = {"error": f"{type(ex).__name__}: {ex}", "trace": traceback.format_exc()[-800:]}
        report["items"].append(item)
        print(sid, json.dumps(item)[:400], flush=True)
    (OUT_DIR / "v3" / "recompute_flags.json").write_text(json.dumps(report, indent=1, default=str))


if __name__ == "__main__":
    main()
