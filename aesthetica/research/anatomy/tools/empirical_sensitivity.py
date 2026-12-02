"""Empirical sensitivity + repeatability of every landmark-based registry measurement (Team 3).

Data (DEVELOPMENT data only - never the held-out split):
  * validation dev split renders (validation/out/datasets/dev; Team 16 harness): identities base, id01-id03 of the
    Lee Perry-Smith head scan with exact pose/distance/lighting/degradation conditions and GT landmarks
    (GT = MediaPipe frontal semantics transported in 3D; eyes CLOSED -> eyelid/iris measures excluded);
  * synthetic StyleGAN2 faces (data/dev_faces, data/dev_faces/team3_anatomy) for TTA repeatability and the
    between-face spread used to normalise drifts.

Outputs research/anatomy/empirical/sensitivity_results.json (consumed by update_empirical.py).
Run:  .venv/bin/python research/anatomy/tools/empirical_sensitivity.py
"""
from __future__ import annotations

import glob
import json
import sys
import time
from collections import defaultdict
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "engine"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import mp_util as mpu                                     # noqa: E402
from aesthetica.measure import compute_from_landmarks, measurement_specs   # noqa: E402
from validation.harness.dataset import Dataset             # noqa: E402

OUT = ROOT / "research" / "anatomy" / "empirical"
CACHE = ROOT / "validation" / "out" / "anatomy_dev" / "_mp_cache.npz"   # git-ignored detection cache
OUTER_CANTHAL_MM = 88.0                                    # base GT outer-canthal distance (harness README)
CLOSED_EYE_LMS = {"p_r", "p_l", "ps_r", "ps_l", "pi_r", "pi_l", "iris_lat_r", "iris_lat_l", "iris_med_r",
                  "iris_med_l", "iris_inf_r", "iris_inf_l"}
EXPS = ["yaw_sweep", "pitch_sweep", "roll_sweep", "distance_dolly", "light_azimuth", "light_elevation",
        "resolution", "occlusion", "blur", "compression", "noise_exposure_colour"]


def geometric_specs():
    out = []
    for s in measurement_specs():
        if s["compute"] in ("from_quality_metric", "not_available", "shape_distance_from_reference"):
            continue
        out.append(s)
    return out


def detect_all(ds):
    cache = dict(np.load(CACHE, allow_pickle=True)) if CACHE.exists() else {}
    changed = False
    recs = [r for e in EXPS for r in ds.records(experiment=e)]
    for i, r in enumerate(recs):
        if r.item_id in cache:
            continue
        d = mpu.detect(r.image())
        cache[r.item_id] = d["landmarks"] if d is not None else np.full((478, 3), np.nan)
        changed = True
    if changed:
        np.savez_compressed(CACHE, **cache)
    return recs, cache


def frontal_truth(gt):
    p = gt["p_head_m"]
    return np.stack([p[:, 0], -p[:, 1], -p[:, 2]], axis=1) * 1000.0   # mm, x subj-left, y down, z away


def val(spec, L, frame, mm):
    try:
        return float(compute_from_landmarks(spec["id"], L, frame=frame, mm_per_unit=mm if spec["absolute_scale_required"] else None))
    except Exception:
        return float("nan")


def main():
    t0 = time.time()
    OUT.mkdir(parents=True, exist_ok=True)
    ds = Dataset("dev")
    specs = geometric_specs()
    recs, cache = detect_all(ds)
    print(f"{len(recs)} records, detections cached ({time.time() - t0:.0f}s)")
    # ------------------------------------------------------------------ per-record values
    rows = []
    truth = {}
    for r in recs:
        L = cache[r.item_id]
        gt = r.gt()
        if r.identity not in truth:
            truth[r.identity] = {s["id"]: val(s, frontal_truth(gt), "frontal", 1.0) for s in specs}
        mm = OUTER_CANTHAL_MM / float(gt["scale_px"])
        uv = np.concatenate([gt["uv"], gt["depth_m"][:, None] * 0], axis=1)
        row = {"item": r.item_id, "exp": r.experiment, "cond": r.condition, "id": r.identity,
               "pose": r.pose_rel_deg, "detected": bool(np.isfinite(L).all()), "mp": {}, "gt2d": {}}
        for s in specs:
            if row["detected"]:
                row["mp"][s["id"]] = val(s, L, "image", mm)
            if s["dims"] == "2d":
                row["gt2d"][s["id"]] = val(s, uv, "image", mm)
        rows.append(row)
    print(f"values computed ({time.time() - t0:.0f}s)")

    # ------------------------------------------------------------------ synthetic faces: TTA + spread
    faces = sorted(glob.glob(str(ROOT / "data/dev_faces/*.jpg"))) + sorted(glob.glob(str(ROOT / "data/dev_faces/team3_anatomy/*.jpg")))
    tta_sd = defaultdict(list)
    face_vals = defaultdict(list)
    for f in faces:
        rgb = mpu.load_rgb(f)
        S = mpu.tta(rgb, k=12, seed=1)
        if S is None or len(S) < 4:
            continue
        hv = 0.5 * (np.linalg.norm(S[:, 471, :2] - S[:, 469, :2], axis=1) + np.linalg.norm(S[:, 474, :2] - S[:, 476, :2], axis=1))
        mmS = 11.7 / hv
        for s in specs:
            try:
                v = compute_from_landmarks(s["id"], S, frame="image", mm_per_unit=mmS if s["absolute_scale_required"] else None)
                v = np.asarray(v, dtype=float)
                v = v[np.isfinite(v)]
                if v.size >= 4:
                    tta_sd[s["id"]].append(float(np.std(v, ddof=1)))
                    face_vals[s["id"]].append(float(v[0]))
            except Exception:
                pass
    print(f"TTA on {len(faces)} synthetic faces ({time.time() - t0:.0f}s)")
    # TTA on the frontal renders (4 identities)
    tta_render = defaultdict(list)
    for r in ds.records(experiment="yaw_sweep"):
        if r.pose_rel_deg["yaw"] != 0:
            continue
        S = mpu.tta(r.image(), k=12, seed=2)
        mm = OUTER_CANTHAL_MM / float(r.gt()["scale_px"])
        for s in specs:
            try:
                v = np.asarray(compute_from_landmarks(s["id"], S, frame="image", mm_per_unit=mm if s["absolute_scale_required"] else None), float)
                v = v[np.isfinite(v)]
                if v.size >= 4:
                    tta_render[s["id"]].append(float(np.std(v, ddof=1)))
            except Exception:
                pass

    # ------------------------------------------------------------------ summarise
    by = defaultdict(dict)
    for row in rows:
        by[(row["exp"], row["id"])][row["cond"]] = row

    def ref_row(identity):
        for cond, row in by[("yaw_sweep", identity)].items():
            if row["pose"]["yaw"] == 0:
                return row
        return None

    identities = sorted({r["id"] for r in rows})
    res = {}
    for s in specs:
        mid = s["id"]
        closed_eye = bool(set(s["anatomical_landmarks"]) & CLOSED_EYE_LMS)
        d = {"unit": s["unit"], "closed_eye_render_invalid": closed_eye}
        # spread across synthetic faces
        fv = np.array(face_vals.get(mid, []))
        d["between_face_sd"] = float(np.std(fv, ddof=1)) if fv.size > 3 else None
        d["between_face_median"] = float(np.median(fv)) if fv.size else None
        d["n_faces"] = int(fv.size)
        ts = np.array(tta_sd.get(mid, []))
        d["tta_sd_median"] = float(np.median(ts)) if ts.size else None
        d["tta_sd_p90"] = float(np.percentile(ts, 90)) if ts.size else None
        tr = np.array(tta_render.get(mid, []))
        d["tta_sd_render_median"] = float(np.median(tr)) if tr.size else None
        if closed_eye:
            res[mid] = d
            continue
        # frontal error vs GT truth (MediaPipe-semantic GT, orthographic frontal)
        fe = []
        for idn in identities:
            rr = ref_row(idn)
            if rr and mid in rr["mp"] and np.isfinite(rr["mp"][mid]) and np.isfinite(truth[idn][mid]):
                fe.append(rr["mp"][mid] - truth[idn][mid])
        d["frontal_render_minus_truth"] = [float(x) for x in fe]
        d["truth_values"] = {k: truth[k][mid] for k in identities}

        def sweep(exp, key):
            out = defaultdict(list)
            proj = defaultdict(list)
            for idn in identities:
                rr = ref_row(idn)
                if rr is None or mid not in rr["mp"]:
                    continue
                for cond, row in by[(exp, idn)].items():
                    a = row["pose"][key]
                    if not row["detected"] or mid not in row["mp"]:
                        continue
                    out[a].append(row["mp"][mid] - rr["mp"][mid])
                    if mid in row["gt2d"] and mid in rr["gt2d"]:
                        proj[a].append(row["gt2d"][mid] - rr["gt2d"][mid])
            return ({str(k): float(np.nanmean(v)) for k, v in sorted(out.items())},
                    {str(k): float(np.nanmean(v)) for k, v in sorted(proj.items())})
        for exp, key in (("yaw_sweep", "yaw"), ("pitch_sweep", "pitch"), ("roll_sweep", "roll")):
            mpd, prd = sweep(exp, key)
            d[f"{key}_drift_mp"] = mpd
            d[f"{key}_drift_projection_only"] = prd
            pts = [(abs(float(a)), abs(v)) for a, v in mpd.items() if 0 < abs(float(a)) <= 20 and np.isfinite(v)]
            d[f"{key}_raw_drift_per_10deg"] = float(np.median([v / (a / 10) for a, v in pts])) if pts else None
        # distance (dolly; reference = 3.0 m)
        dd = defaultdict(list)
        for idn in identities:
            conds = by[("distance_dolly", idn)]
            ref = conds.get("dist=3.0")
            if not ref or not ref["detected"] or mid not in ref["mp"]:
                continue
            for cond, row in conds.items():
                if row["detected"] and mid in row["mp"]:
                    dd[cond.split("=")[1]].append(row["mp"][mid] - ref["mp"][mid])
        d["distance_drift_vs_3m"] = {k: float(np.nanmean(v)) for k, v in sorted(dd.items(), key=lambda kv: float(kv[0]))}
        # lighting: max |delta| vs frontal reference
        li = []
        for exp in ("light_azimuth", "light_elevation"):
            for idn in identities:
                rr = ref_row(idn)
                for cond, row in by[(exp, idn)].items():
                    if rr and row["detected"] and mid in row["mp"]:
                        li.append((cond, row["mp"][mid] - rr["mp"][mid]))
        d["lighting_max_abs_delta"] = float(np.nanmax([abs(v) for _, v in li])) if li else None
        d["lighting_median_abs_delta"] = float(np.nanmedian([abs(v) for _, v in li])) if li else None
        # resolution (frontal source): delta vs frontal reference by IOD target
        rs = defaultdict(list)
        for idn in identities:
            rr = ref_row(idn)
            for cond, row in by[("resolution", idn)].items():
                if cond.startswith("frontal/") and rr and row["detected"] and mid in row["mp"]:
                    rs[cond.split("/")[1]].append(row["mp"][mid] - rr["mp"][mid])
        d["resolution_delta"] = {k: float(np.nanmean(np.abs(v))) for k, v in rs.items()}
        # occlusion / blur / compression / noise (frontal source)
        for exp in ("occlusion", "blur", "compression", "noise_exposure_colour"):
            dl = defaultdict(list)
            for idn in identities:
                rr = ref_row(idn)
                for cond, row in by[(exp, idn)].items():
                    if cond.startswith("frontal/") and rr and row["detected"] and mid in row["mp"]:
                        dl[cond.split("/")[1]].append(row["mp"][mid] - rr["mp"][mid])
            d[f"{exp}_mean_abs_delta"] = {k: float(np.nanmean(np.abs(v))) for k, v in dl.items()}
        res[mid] = d
    det = {e: [sum(1 for r in rows if r["exp"] == e and r["detected"]), sum(1 for r in rows if r["exp"] == e)] for e in EXPS}
    meta = {"generated": time.strftime("%Y-%m-%d %H:%M"), "n_records": len(rows), "detections": det,
            "identities": identities, "n_synthetic_faces": len(faces),
            "notes": "drifts are MediaPipe-landmark measurement minus the same identity's frontal (yaw 0, 50 mm, 0.8 m) value; "
                     "projection_only = same using GT 2D projections (pure geometry); truth = GT head-frame (orthographic) value; "
                     "absolute values use the GT outer-canthal scale (88.0 mm) to isolate geometry from iris scaling"}
    json.dump({"meta": meta, "measurements": res}, open(OUT / "sensitivity_results.json", "w"), indent=1)
    print(f"done ({time.time() - t0:.0f}s)")


if __name__ == "__main__":
    main()
