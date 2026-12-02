"""Apply the measurement-level consequences of the independent engine validation v2 to registry/measurements.yaml.

Source: validation/results/engine_validation_v2.{md,json} (Team 16), section 3 "Landmark 'gain'" (34 London neutral
fronts x 7 smooth 2D warps with exactly known forward maps; raw per-face rows validation/out/v2/gain_london_warps.jsonl)
and section 1.1 (residual landmark-SD factors on the fresh held-out split).

Writes (idempotent; re-running replaces only these fields):
  * per measurement with a v2 gain class: ``gain`` = {value (median gain of the limiting warp), ci95 (percentile
    bootstrap of that median over faces, B=4000, seed 0 - computed here from the validation team's raw rows, after
    checking that the per-face gains reproduce their median exactly), iqr, n, limiting_warp, range_over_warps,
    synthetic_gain_median, class, policy, population_center (median of the MediaPipe-measured values of the same 34
    London faces = the anchor of the attenuation), source}
    policy: strongly_attenuated -> not_graded; attenuated_stable -> widen; faithful -> as_is; unstable -> no_correction
  * conventions.gain_policy (what each policy does in aesthetica.measure)
  * conventions.landmark_sd_inflation.residual_v2 (brows x1.15, face-oval core x1.05, face-oval non-core x1.24;
    non-core face-oval indices = GT 'stable_core' False in >= 5 of the 9 validation identities)
Only numbers measured by the validation team (or recomputed from their raw rows) are used.
Run: .venv/bin/python research/anatomy/tools/apply_validation_v2.py
"""
from __future__ import annotations

import json
from collections import OrderedDict, defaultdict
from pathlib import Path

import numpy as np
import yaml

ROOT = Path(__file__).resolve().parents[3]
REG = ROOT / "registry" / "measurements.yaml"
VJ = ROOT / "validation" / "results" / "engine_validation_v2.json"
ROWS = ROOT / "validation" / "out" / "v2" / "gain_london_warps.jsonl"
GT = ROOT / "validation" / "harness" / "gt"
SRC = "validation/results/engine_validation_v2.md section 3 (Landmark 'gain')"
POLICY = {"strongly_attenuated": "not_graded", "attenuated_stable": "widen", "faithful": "as_is",
          "unstable": "no_correction"}
B = 4000


def r4(x):
    return None if x is None else float(f"{x:.4g}")


def per_face_gains(rows, mid, warp):
    """Same selection as validation/scripts/v2_analyze.py (detected; |true delta| >= 1.5 % of v0 for ratios)."""
    out = []
    for r in rows:
        if r["warp"] != warp or not r["detected"]:
            continue
        t, v0, v1 = r["m_true"].get(mid), r["m0"].get(mid), r["m_det"].get(mid)
        if None in (t, v0, v1):
            continue
        dt = t - v0
        unit_abs = mid.endswith("_deg")          # validation: abs_unit(spec) -> 0.5 unit threshold
        thr = 0.5 if unit_abs else 0.015 * abs(v0)
        if abs(dt) < thr:
            continue
        out.append((v1 - v0) / dt)
    return np.asarray(out, float)


def residual_sd():
    import sys
    sys.path.insert(0, str(ROOT / "validation"))
    from harness.landmark_sets import regions   # validation's own region definition (same as measure.topology)
    reg = regions()
    counts = defaultdict(int)
    n_id = 0
    for f in sorted(GT.glob("*_landmarks.npz")):
        with np.load(f) as d:
            if "stable_core" not in d.files:
                continue
            n_id += 1
            sc = d["stable_core"]
            for i in reg["face_oval"]:
                counts[int(i)] += int(not sc[i])
    nonc = sorted(i for i, c in counts.items() if c >= (n_id // 2 + 1))
    return {"source": "validation/results/engine_validation_v2.md section 1.1 (fresh heldout_v2: extra factor for 95 % "
                      "coverage of the calibrated landmark_sd)",
            "factors": {"brows": 1.15, "face_oval": 1.05, "face_oval_noncore": 1.24},
            "face_oval_noncore_indices": nonc,
            "noncore_definition": (f"face-oval landmarks whose ground-truth correspondence is not 'stable_core' (occluding "
                                   f"contour / depth-ambiguous / >1.5 mm RMS) in >= {n_id // 2 + 1} of the {n_id} validation "
                                   "identities (validation/harness/gt/*_landmarks.npz)"),
            "contract": ("Applied by aesthetica.measure on top of the core's calibrated (VAL-v1) inflation, as a per-landmark "
                         "multiplier of each sample's deviation from the point estimate; skipped when "
                         "FaceObservation.meta['landmark_sd_inflation'] reports residual_v2_applied: true or a source "
                         "mentioning VAL-v2 (core took it over) - never applied twice.")}


def main():
    V = json.load(open(VJ))
    GC = V["gain_classes"]
    LW = V["gain"]["london_warps"]
    rows = [json.loads(x) for x in open(ROWS)]
    doc = yaml.safe_load(open(REG))
    specs = {m["id"]: m for m in doc["measurements"]}
    rng = np.random.default_rng(0)
    done, skipped, checks = [], [], []
    for key, c in sorted(GC.items()):
        if not key.startswith("reg:"):
            skipped.append(key)          # validation-defined composite ratios: no registry id
            continue
        mid = key[4:]
        m = specs.get(mid)
        if m is None:
            skipped.append(key)
            continue
        w = c["limiting_warp"]
        g = per_face_gains(rows, key, w)
        ref = LW[key][w]
        ok = len(g) == ref["n"] and abs(float(np.median(g)) - ref["gain_median"]) < 1e-9
        checks.append((mid, ok))
        if not ok:
            raise SystemExit(f"per-face gains for {mid} do not reproduce the validation median - aborting")
        boots = np.median(g[rng.integers(0, len(g), (B, len(g)))], axis=1)
        lo, hi = np.percentile(boots, [2.5, 97.5])
        m0 = {}
        for r in rows:
            v = r["m0"].get(key)
            if v is not None:
                m0[r["image"]] = v
        center = float(np.median(list(m0.values()))) if m0 else None
        m["gain"] = OrderedDict([
            ("value", r4(c["gain_median"])),
            ("ci95", [r4(lo), r4(hi)]),
            ("ci95_method", f"percentile bootstrap of the median over faces (B={B}, seed 0) from the validation team's "
                            "raw rows; not reported by the validation team itself"),
            ("iqr", [r4(ref["gain_p25"]), r4(ref["gain_p75"])]),
            ("n", int(ref["n"])),
            ("limiting_warp", w),
            ("range_over_warps", [r4(x) for x in c["gain_range_over_warps"]] if c.get("gain_range_over_warps") else None),
            ("synthetic_gain_median", r4(c.get("synthetic_gain_median"))),
            ("class", c["class"]),
            ("policy", POLICY[c["class"]]),
            ("population_center", OrderedDict([
                ("value", r4(center)), ("n", len(m0)),
                ("population", "London Face Research Lab neutral fronts (every 3rd subject; adults, mixed ethnicity), "
                               "values as measured by this engine (MediaPipe landmarks)"),
                ("role", "anchor of the attenuation: true deviation from the population ~ measured deviation from this "
                         "centre / gain")])),
            ("source", SRC),
            ("definition", "gain = detected change / true change of the measurement under a known smooth warp of the "
                           "photo (1 = faithful; < 1 = MediaPipe pulls individual shapes toward its mean shape)"),
        ])
        done.append((mid, c["class"], POLICY[c["class"]]))
    conv = doc.setdefault("conventions", {})
    conv["gain_policy"] = OrderedDict([
        ("source", SRC),
        ("not_graded", "class strongly_attenuated (gain < 0.45): result carries attenuated: true and attenuation.policy "
                       "not_graded; role reported as descriptive; interpretation against norms / ideals / percentiles is "
                       "suppressed (interpretation_ci95 null) with the note that MediaPipe under-represents individual "
                       "differences for this feature. The value itself is reported unchanged."),
        ("widen", "class attenuated_stable (0.45 <= gain < 0.85, IQR <= 0.35): attenuated: true, value NOT rescaled (gain "
                  "CIs and warp-dependence too wide for a silent correction); attenuation.interpretation_ci95 widens the "
                  "ci95 away from the population centre c by 1/gain_lo: [min(a, c + (a - c)/g_lo), max(b, c + (b - c)/g_lo)] "
                  "where [a, b] is ci95 and g_lo the lower 95 % bound of the gain; deviation_factor [1, 1/g_lo] is given for "
                  "consumers that compare against other reference points. Use interpretation_ci95, not ci95, when grading "
                  "against norms or ideals."),
        ("as_is", "class faithful (0.85-1.15): no change (gain recorded for transparency)"),
        ("no_correction", "class unstable (IQR > 0.35): no correction, not flagged attenuated (validation: do not correct)"),
        ("consumers", "aesthetics (strengths / weaker points, region descriptions), recommend (observation mapping) and "
                      "report (reference rows) must read MeasurementResult.attenuated / attenuation (or "
                      "aesthetica.measure.attenuation_info(id)) - see engine/aesthetica/measure/README.md"),
    ])
    infl = conv.setdefault("landmark_sd_inflation", {})
    infl["residual_v2"] = residual_sd()

    class Dm(yaml.SafeDumper):
        def ignore_aliases(self, data):
            return True
    Dm.add_representer(OrderedDict, lambda dumper, data: dumper.represent_dict(data.items()))
    REG.write_text(yaml.dump(doc, Dumper=Dm, sort_keys=False, allow_unicode=True, width=140, default_flow_style=False))
    print(f"gain written for {len(done)} registry measurements; reproduction checks ok: {all(ok for _, ok in checks)}")
    for d in done:
        print("  ", *d)
    print("skipped (no registry id):", ", ".join(skipped))
    print("face_oval non-core:", infl["residual_v2"]["face_oval_noncore_indices"])


if __name__ == "__main__":
    main()
