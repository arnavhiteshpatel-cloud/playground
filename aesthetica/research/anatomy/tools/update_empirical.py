"""Write empirical results (research/anatomy/empirical/sensitivity_results.json) into registry/measurements.yaml
and regenerate research/anatomy/measurement_sensitivity.md.

Only empirical sub-fields are touched: expected_measurement_error and sensitivity.<dim>.observed (+ level raised
when the observation is clearly worse than the declared level - never lowered on the basis of one scan).
Run: .venv/bin/python research/anatomy/tools/update_empirical.py
"""
from __future__ import annotations

import json
from collections import OrderedDict
from pathlib import Path

import numpy as np
import yaml

ROOT = Path(__file__).resolve().parents[3]
REG = ROOT / "registry" / "measurements.yaml"
RES = ROOT / "research" / "anatomy" / "empirical" / "sensitivity_results.json"
MD = ROOT / "research" / "anatomy" / "measurement_sensitivity.md"
LEVELS = ["low", "medium", "high"]
SRC = "research/anatomy/measurement_sensitivity.md"


def lvl(r):
    if r is None or not np.isfinite(r):
        return None
    return "low" if r < 0.15 else ("medium" if r < 0.5 else "high")


def g(d, *keys):
    for k in keys:
        if d is None:
            return None
        d = d.get(k) if isinstance(d, dict) else None
    return d


def near(dct, target):
    if not dct:
        return None
    for k, v in dct.items():
        if abs(float(k) - target) < 1e-6:
            return v
    return None


def r3(x):
    return None if x is None or not np.isfinite(x) else float(f"{x:.4g}")


def main():
    res = json.load(open(RES))
    meta, R = res["meta"], res["measurements"]
    doc = yaml.safe_load(open(REG))
    table = []
    for m in doc["measurements"]:
        e = R.get(m["id"])
        if e is None:
            continue
        sd_b = e.get("between_face_sd")
        closed = e.get("closed_eye_render_invalid")
        bias = e.get("frontal_render_minus_truth") or []
        prev = m.get("expected_measurement_error") if isinstance(m.get("expected_measurement_error"), dict) else {}
        m["expected_measurement_error"] = OrderedDict([
            ("tta_sd_median_synthetic", r3(e.get("tta_sd_median"))),
            ("tta_sd_p90_synthetic", r3(e.get("tta_sd_p90"))),
            ("tta_sd_median_render", None if closed else r3(e.get("tta_sd_render_median"))),
            ("frontal_render_minus_gt_mean", None if closed or not bias else r3(float(np.mean(bias)))),
            ("between_face_sd_synthetic", r3(sd_b)),
            ("unit", m["unit"]),
            ("method", f"TTA: 12 random similarity transforms (+-3 deg, +-4% scale, +-2% shift) on {meta['n_synthetic_faces']} synthetic StyleGAN2 faces and 4 frontal renders; "
                       "render bias = MediaPipe value at 50 mm / 0.8 m minus the orthographic value of the same MediaPipe-semantic GT landmarks (validation dev split)"),
            ("status", "empirical_dev_only (not a validation result)" if not closed else "TTA only; render checks impossible (scan has closed eyes)"),
            ("source", SRC),
        ])
        for k_, v_ in prev.items():          # keep fields written by other tools (e.g. validation_v1)
            if k_ not in m["expected_measurement_error"]:
                m["expected_measurement_error"][k_] = v_
        sens = m["sensitivity"]
        obs_rows = {}
        if not closed:
            for dim, key in (("yaw", "yaw"), ("pitch", "pitch")):
                per10 = e.get(f"{key}_raw_drift_per_10deg")
                drift = e.get(f"{key}_drift_mp") or {}
                proj = e.get(f"{key}_drift_projection_only") or {}
                ratio = (per10 / sd_b) if (per10 is not None and sd_b) else None
                o = OrderedDict([("raw_drift_per_10deg", r3(per10)),
                                 ("drift_at_deg", {str(a): r3(near(drift, a)) for a in (-30, -20, -10, 10, 20, 30)}),
                                 ("projection_only_drift_at_20deg", r3(near(proj, 20))),
                                 ("drift_over_between_face_sd_per_10deg", r3(ratio)),
                                 ("observed_level", lvl(ratio)), ("source", SRC)])
                sens[dim]["observed"] = o
                obs_rows[dim] = (per10, ratio)
            roll = e.get("roll_drift_mp") or {}
            rmax = max([abs(v) for k, v in roll.items() if abs(float(k)) <= 30 and v is not None], default=None)
            r10 = e.get("roll_raw_drift_per_10deg")
            sens["roll"]["observed"] = OrderedDict([("raw_drift_per_10deg", r3(r10)), ("max_abs_drift_within_30deg", r3(rmax)),
                                                    ("observed_level", lvl(r10 / sd_b) if (r10 is not None and sd_b) else None),
                                                    ("note", "after in-plane alignment the residual is MediaPipe's response to a rotated face (not geometry)"),
                                                    ("source", SRC)])
            dd = e.get("distance_drift_vs_3m") or {}
            d40 = near(dd, 0.4)
            sens["perspective_distance"]["observed"] = OrderedDict([
                ("drift_vs_3m_at_m", {k: r3(v) for k, v in dd.items()}),
                ("drift_at_0_4m_over_between_face_sd", r3(abs(d40) / sd_b) if (d40 is not None and sd_b) else None),
                ("observed_level", lvl(abs(d40) / sd_b) if (d40 is not None and sd_b) else None),
                ("note", "dolly zoom (face size constant), Lee Perry-Smith scan, 4 identities"), ("source", SRC)])
            lm = e.get("lighting_max_abs_delta")
            lmed = e.get("lighting_median_abs_delta")
            sens["lighting"]["observed"] = OrderedDict([("max_abs_delta_12_light_directions", r3(lm)),
                                                        ("median_abs_delta", r3(lmed)),
                                                        ("max_over_between_face_sd", r3(lm / sd_b) if (lm is not None and sd_b) else None),
                                                        ("observed_level", lvl(lmed / sd_b) if (lmed is not None and sd_b) else None),
                                                        ("note", "level judged on the median over light directions (az -90..90, el -30..80); the max is the extreme side/under-light case"),
                                                        ("source", SRC)])
            rs = e.get("resolution_delta") or {}
            sens["resolution"]["observed"] = OrderedDict([("mean_abs_delta_by_iod_px", {k: r3(v) for k, v in sorted(rs.items(), key=lambda kv: kv[0])}),
                                                          ("observed_level", lvl(rs.get("iod32", np.nan) / sd_b) if (sd_b and "iod32" in rs) else None),
                                                          ("note", "IOD here = harness frontal-equivalent outer-canthal px; level judged at 32 px"), ("source", SRC)])
            oc = e.get("occlusion_mean_abs_delta") or {}
            keep = {k: r3(v) for k, v in oc.items() if k in ("hair0.8", "hair1.15", "glasses", "glasses_thick", "sunglasses", "hand_cheek_l", "hand_jaw", "hand_mouth", "crop_chin_0.85")}
            sens["occlusion"]["observed"] = OrderedDict([("mean_abs_delta_synthetic_occluders", keep),
                                                         ("note", "2D overlays on renders (validation degrade.py); landmark extrapolation under occlusion"), ("source", SRC)])
            # raise declared level if clearly worse (2 steps would be needed to lower - we never lower)
            for dim in ("yaw", "pitch", "perspective_distance", "lighting", "resolution", "roll"):
                ol = sens[dim]["observed"].get("observed_level")
                if ol and LEVELS.index(ol) > LEVELS.index(sens[dim]["level"]):
                    sens[dim]["reason"] = sens[dim]["reason"] + f" [level raised from {sens[dim]['level']} to {ol} by render observation]"
                    sens[dim]["level"] = ol
        table.append((m, e, obs_rows))
    doc["empirical_update"] = {"generated": meta["generated"], "results": "research/anatomy/empirical/sensitivity_results.json",
                               "tool": "research/anatomy/tools/update_empirical.py"}

    class D(yaml.SafeDumper):
        def ignore_aliases(self, data):
            return True
    D.add_representer(OrderedDict, lambda dumper, data: dumper.represent_dict(data.items()))
    REG.write_text(yaml.dump(doc, Dumper=D, sort_keys=False, allow_unicode=True, width=140, default_flow_style=False))
    write_md(meta, table)


def f(x, nd=3):
    if x is None or (isinstance(x, float) and not np.isfinite(x)):
        return "-"
    return f"{x:.{nd}g}"


def write_md(meta, table):
    L = []
    L.append("# Measurement sensitivity and repeatability (empirical, development data)\n")
    L.append(f"Generated {meta['generated']} by `research/anatomy/tools/empirical_sensitivity.py` + `update_empirical.py`. "
             "Values are also written into `registry/measurements.yaml` (`expected_measurement_error`, `sensitivity.<dim>.observed`).\n")
    L.append("## Data and method\n")
    L.append(f"* **Renders**: validation harness dev split (Team 16) - Lee Perry-Smith head scan, identities {', '.join(meta['identities'])} "
             "(smooth anatomical deformations), base view 50 mm-eq. at 0.8 m. Sweeps: yaw -60..60, pitch -30..30, roll -30..30 deg; dolly-zoom "
             "distance 0.25-3.0 m (face size constant); 12 light directions; downscaling to 16-200 px outer-canthal distance; synthetic occluders, "
             "blur, JPEG/WebP, noise/exposure. MediaPipe Face Landmarker detections: " + ", ".join(f"{k} {v[0]}/{v[1]}" for k, v in meta["detections"].items()) + ".")
    L.append("* **Drift** = measurement on MediaPipe landmarks in the raw image (roll-aligned 2D frame; symmetry measures in the "
             "pose-normalised head frame) minus the same identity's frontal value; averaged over the 4 identities. "
             "*Projection-only* drift uses the exact GT 2D projections (geometry alone, no detector error).")
    L.append(f"* **Between-face SD** = SD across {meta['n_synthetic_faces']} synthetic StyleGAN2 faces (data/dev_faces) - a rough proxy "
             "for how much faces differ; it is inflated by their own pose/expression variation (many are smiling), so drift/SD ratios "
             "are optimistic for expression-sensitive measures. Observed level: drift/SD < 0.15 low, < 0.5 medium, otherwise high.")
    L.append("* **TTA SD** = SD over 12 random similarity transforms (+-3 deg, +-4 % scale, +-2 % shift) of the image re-run through "
             "MediaPipe (landmark repeatability, not accuracy).")
    L.append("* **Render bias** = MediaPipe frontal value minus the orthographic value of the GT landmarks (GT = MediaPipe's own frontal "
             "semantics transported onto the mesh; so this is mainly perspective at 0.8 m + detector error, not anatomical validity).")
    L.append("* Eyes are closed in the scan: eyelid/iris/pupil measurements are excluded from render checks (TTA only).")
    L.append("* Absolute (mm) measurements use the harness's known outer-canthal scale here (to isolate geometry); the engine's iris-based "
             "scale adds its own error (+-4.2 % prior; see 'Iris scale' below).\n")
    L.append("**These are development checks on one scan and synthetic faces - not validation results.** The independent validation team "
             "owns acceptance testing (held-out split).\n")
    L.append("## Table 1 - repeatability, render bias, yaw/pitch drift\n")
    L.append("| measurement | unit | between-face SD | TTA SD (synth, median) | TTA SD (render) | render bias | yaw drift /10deg | yaw /SD | pitch drift /10deg | pitch /SD |")
    L.append("|---|---|---|---|---|---|---|---|---|---|")
    for m, e, obs in table:
        closed = e.get("closed_eye_render_invalid")
        b = e.get("frontal_render_minus_truth") or []
        yaw = obs.get("yaw", (None, None)); pit = obs.get("pitch", (None, None))
        L.append(f"| {m['id']} | {m['unit']} | {f(e.get('between_face_sd'))} | {f(e.get('tta_sd_median'))} | "
                 f"{'closed eyes' if closed else f(e.get('tta_sd_render_median'))} | {'-' if closed or not b else f(float(np.mean(b)))} | "
                 f"{f(yaw[0])} | {f(yaw[1], 2)} | {f(pit[0])} | {f(pit[1], 2)} |")
    L.append("\n## Table 2 - perspective, lighting, resolution, occlusion (raw drift)\n")
    L.append("| measurement | 0.3 m vs 3 m | 0.5 m vs 3 m | 1.0 m vs 3 m | lighting max abs | res. 32 px | res. 24 px | hair fringe 0.8 | glasses | hand on cheek |")
    L.append("|---|---|---|---|---|---|---|---|---|---|")
    for m, e, obs in table:
        if e.get("closed_eye_render_invalid"):
            continue
        dd = e.get("distance_drift_vs_3m") or {}
        rs = e.get("resolution_delta") or {}
        oc = e.get("occlusion_mean_abs_delta") or {}
        L.append(f"| {m['id']} | {f(near(dd, 0.3))} | {f(near(dd, 0.5))} | {f(near(dd, 1.0))} | {f(e.get('lighting_max_abs_delta'))} | "
                 f"{f(rs.get('iod32'))} | {f(rs.get('iod24'))} | {f(oc.get('hair0.8'))} | {f(oc.get('glasses'))} | {f(oc.get('hand_cheek_l'))} |")
    MD.write_text("\n".join(L) + "\n\n" + MD_TAIL)


MD_TAIL = """## Notes

Interpretation and caveats per measurement are in the registry (`notes`, `sensitivity.<dim>.reason`); the Team 3 report
(research/anatomy/REPORT.md) summarises the highlights. Numbers above are regenerated by the tools.
"""

if __name__ == "__main__":
    main()
