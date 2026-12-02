"""Run the full engine pipeline (aesthetica.pipeline.analyze) on a list of jobs and store compact summaries.

Job file: JSONL, one job per line: {"job_id", "paths": [...], "options": {...}, "meta": {...}}.
    python -m validation.scripts.v2_pipeline_batch JOBS.jsonl OUT.jsonl --shard i --nshards n
Each output line: job_id, meta, status, per-input summaries (pose, camera, distance, view/profile routing, reasons),
measurements (id, value, sd, ci95, status, reliability, per-input methods/weights), assessment (overall score,
interval, confidence, withheld_reason, frameworks/tiers), guidance (all items, compact), fusion summary, limitations,
runtime. Resumable (skips job_ids already in OUT).
"""
from __future__ import annotations

import argparse
import json
import os
import time
import traceback
from pathlib import Path

os.environ.setdefault("AESTHETICA_VALIDATION_TEAM", "1")


def compact(res: dict) -> dict:
    out = {"status": res.get("status"), "limitations": res.get("limitations", [])[:40]}
    ins = []
    for i in res.get("inputs", []):
        prof = i.get("profile") or {}
        ins.append({"input_id": i.get("input_id"), "source_name": i.get("source_name"), "face_detected": i.get("face_detected"),
                    "n_faces": i.get("n_faces"), "pose": i.get("pose"), "camera": i.get("camera"),
                    "expression_state": (i.get("expression") or {}).get("state"), "reasons": i.get("reasons"),
                    "used_for": i.get("used_for"), "selected": i.get("selected"),
                    "quality_label": (i.get("quality") or {}).get("overall_label"),
                    "quality_issues": [q.get("id") or q.get("type") for q in ((i.get("quality") or {}).get("issues") or [])],
                    "profile": {k: prof.get(k) for k in ("status", "used", "note", "view", "reason", "reasons") if k in prof},
                    "region_reliability": {k: (v or {}).get("label") for k, v in (i.get("region_reliability") or {}).items()}})
    out["inputs"] = ins
    ms = []
    for m in res.get("measurements", []):
        ms.append({k: m.get(k) for k in ("id", "value", "unit", "sd", "ci95", "status", "reliability", "role", "attenuated")} |
                  {"attenuation_policy": (m.get("attenuation") or {}).get("policy") if isinstance(m.get("attenuation"), dict) else m.get("attenuation"),
                   "interpretation_present": bool((m.get("interpretation") or {}).get("text")) if isinstance(m.get("interpretation"), dict) else bool(m.get("interpretation"))} |
                  {"methods": [(p.get("input_id"), p.get("method"), p.get("weight"), p.get("value"), p.get("excluded_reason"))
                               for p in (m.get("per_input") or [])],
                   "reasons": (m.get("reasons") or [])[:6]})
    out["measurements"] = ms
    a = res.get("assessment") or {}
    o = a.get("overall") or {}
    out["assessment"] = {"status": a.get("status"), "score": o.get("score"), "interval": o.get("interval"),
                         "confidence_label": o.get("confidence_label"), "withheld_reason": o.get("withheld_reason"),
                         "basis": o.get("basis"),
                         "interval_components": o.get("interval_components") or o.get("uncertainty"),
                         "frameworks": [{k: f.get(k) for k in ("framework_id", "score", "interval", "tier", "tier_probabilities")}
                                        for f in (a.get("frameworks") or [])]}
    out["assessment"]["overall_full"] = {k: v for k, v in o.items() if len(json.dumps(v, default=str)) < 4000}
    out["assessment"]["strengths"] = [{"title": x.get("title"), "basis": x.get("basis")} for x in (a.get("strengths") or [])]
    out["assessment"]["weaker_points"] = [{"title": x.get("title"), "basis": x.get("basis"), "category": x.get("category")}
                                          for x in (a.get("weaker_points") or [])]
    out["assessment"]["components"] = [{"id": c.get("id"), "contributing_measurements": c.get("contributing_measurements")}
                                       for c in (a.get("components") or [])]
    out["recommendations"] = [{"rule_id": r.get("rule_id"), "category": r.get("category"), "domain": r.get("domain"),
                               "observation_basis": r.get("observation_basis")} for r in (res.get("recommendations") or [])]
    out["regions_obs_basis"] = [b for rg in (res.get("regions") or []) for ob in (rg.get("observations") or [])
                                for b in (ob.get("basis_measurements") or [])]
    fu2 = res.get("fusion") or {}
    if isinstance(fu2, dict):
        out["fusion_identity"] = fu2.get("same_subject") or fu2.get("identity") or fu2.get("subject_check")
    ssc = res.get("same_subject_check") or (res.get("diagnostics") or {}).get("same_subject_check") if isinstance(res.get("diagnostics"), dict) else res.get("same_subject_check")
    if ssc:
        out["same_subject_check"] = {k: ssc.get(k) for k in ("status", "groups", "main", "excluded", "pairs")}
    out["guidance"] = [{k: g.get(k) for k in ("priority", "id", "scope", "input_ids", "factor", "priority_class", "kind",
                                               "title", "target", "quantified", "confidence", "blocking", "informational",
                                               "affected_measurements")} | {"benefit_score": (g.get("benefit") or {}).get("score")}
                       for g in (res.get("guidance") or [])]
    fu = res.get("fusion")
    if isinstance(fu, dict):
        out["fusion"] = {k: fu.get(k) for k in list(fu.keys())[:12] if not isinstance(fu.get(k), (list, dict)) or len(str(fu.get(k))) < 2000}
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("jobs"); ap.add_argument("out")
    ap.add_argument("--shard", type=int, default=0); ap.add_argument("--nshards", type=int, default=1)
    a = ap.parse_args()
    from aesthetica.pipeline import analyze
    jobs = [json.loads(l) for l in Path(a.jobs).read_text().splitlines() if l.strip()]
    jobs = [j for k, j in enumerate(jobs) if k % a.nshards == a.shard]
    done = set()
    outp = Path(a.out)
    if outp.exists():
        done = {json.loads(l)["job_id"] for l in outp.read_text().splitlines() if l.strip()}
    t0 = time.time(); n = 0
    with open(outp, "a") as fo:
        for j in jobs:
            if j["job_id"] in done:
                continue
            opts = {"write_artifacts": False, "reconstruct": False, **(j.get("options") or {})}
            t = time.time()
            try:
                res = analyze(j["paths"], opts)
                rec = {"job_id": j["job_id"], "meta": j.get("meta"), **compact(res)}
            except Exception as e:
                rec = {"job_id": j["job_id"], "meta": j.get("meta"), "error": f"{type(e).__name__}: {e}",
                       "trace": traceback.format_exc()[-1500:]}
            rec["runtime_s"] = time.time() - t
            fo.write(json.dumps(rec, default=str) + "\n"); fo.flush()
            n += 1
            if n % 20 == 0:
                print(f"[{a.shard}/{a.nshards}] {n}/{len(jobs)} {time.time()-t0:.0f}s", flush=True)
    print("done", n, f"{time.time()-t0:.0f}s")


if __name__ == "__main__":
    main()
