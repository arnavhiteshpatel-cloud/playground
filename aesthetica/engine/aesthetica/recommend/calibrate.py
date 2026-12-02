"""Calibrate structure-key cutpoints on REAL faces (3DSK set) and write them into registry/observation_mapping.yaml.

    python -m aesthetica.recommend.calibrate [--results validation/out/guidance_recommend_dev/3dsk/results] [--write]

Cutpoints = empirical 10th / 90th percentiles (|x|: 90th percentile of the absolute value) of the pipeline's
measurement values on the 3DSK frontal photos (real adults, studio, no EXIF), using measurements with status
measured/corrected/estimated and reliability >= moderate (all measured values if fewer than 30 qualify). The London
set is NOT used here; it remains the verification set (same split as the quality team: 3DSK = calibration,
London = held out). The resolved numbers are stored in ``calibration_3dsk.json`` next to this file and copied into the
mapping; a test checks they agree.
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

import numpy as np

from ..paths import registry_dir, repo_root

HERE = Path(__file__).resolve().parent
CAL_PATH = HERE / "calibration_3dsk.json"
Q = (10, 90)


def compute(results_dir: Path) -> dict:
    from ..recommend import load_registries
    mk = load_registries()["mapping"]["keys"]
    keys = {k: v for k, v in mk.items() if v.get("method") == "measurement_levels" and v.get("status") in
            ("implemented", "implemented_proxy") and v.get("measurement")}
    vals = {k: {"good": [], "all": []} for k in keys}
    n_img = 0
    for p in sorted(Path(results_dir).glob("*.json")):
        r = json.loads(p.read_text())
        if not r.get("inputs") or not r["inputs"][0].get("face_detected"):
            continue
        n_img += 1
        meas = {m["id"]: m for m in r.get("measurements") or []}
        for k, spec in keys.items():
            m = meas.get(spec["measurement"])
            if not m or m.get("status") == "not_measurable" or m.get("value") is None:
                continue
            v = abs(m["value"]) if spec.get("abs") else float(m["value"])
            vals[k]["all"].append(v)
            if m.get("reliability") in ("moderate", "high"):
                vals[k]["good"].append(v)
    out = {"source": str(results_dir), "n_images": n_img, "quantiles": list(Q), "keys": {}}
    for k, spec in keys.items():
        use = vals[k]["good"] if len(vals[k]["good"]) >= 30 else vals[k]["all"]
        if len(use) < 20:
            out["keys"][k] = {"measurement": spec["measurement"], "n": len(use), "cutpoints": None}
            continue
        a = np.asarray(use)
        cuts = [round(float(np.percentile(a, 90)), 4)] if spec.get("abs") else \
            [round(float(np.percentile(a, Q[0])), 4), round(float(np.percentile(a, Q[1])), 4)]
        out["keys"][k] = {"measurement": spec["measurement"], "n": len(use), "cutpoints": cuts,
                          "median": round(float(np.median(a)), 4), "basis": "reliability>=moderate" if use is vals[k]["good"] else "all measured"}
    return out


def write_mapping(cal: dict):
    p = registry_dir() / "observation_mapping.yaml"
    txt = p.read_text()
    for k, c in cal["keys"].items():
        if not c.get("cutpoints"):
            continue
        # replace the 'cutpoints:' and 'provenance:' lines inside this key's block only
        m = re.search(r"(?m)^  " + re.escape(k) + r":\n((?:    .*\n|      .*\n)+)", txt)
        if not m:
            continue
        block = m.group(1)
        nb = re.sub(r"(?m)^    cutpoints: .*$", f"    cutpoints: {c['cutpoints']}", block)
        prov = (f"[real-calibration] {'90th pct of |x|' if len(c['cutpoints']) == 1 else '10th/90th pct'} of "
                f"{c['measurement']} on the 3DSK frontal photos (real adults, studio, no EXIF; n={c['n']}, "
                f"{c['basis']}; median {c['median']}); sex-pooled, mostly young European adults - population caveat")
        nb = re.sub(r'(?m)^    provenance: .*$', f'    provenance: "{prov}"', nb)
        txt = txt[:m.start(1)] + nb + txt[m.end(1):]
    p.write_text(txt)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--results", default=str(repo_root() / "validation/out/guidance_recommend_dev/3dsk/results"))
    ap.add_argument("--write", action="store_true")
    a = ap.parse_args(argv)
    cal = compute(Path(a.results))
    print(json.dumps(cal, indent=1))
    if a.write:
        CAL_PATH.write_text(json.dumps(cal, indent=1))
        write_mapping(cal)


if __name__ == "__main__":
    main()
