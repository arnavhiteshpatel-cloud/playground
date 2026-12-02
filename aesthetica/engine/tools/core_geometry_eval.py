"""Core-engine development evaluation on synthetic renders (DEVELOPMENT identities only).

Uses the validation team's renderer (validation/harness/render.py) with *our own* camera grid and only the
identities marked ``split: dev`` in validation/experiments/identities.yaml (base, id01, id02, id03). Never use the
held-out identities here.

Evaluates: pose accuracy vs the exact sidecar pose, focal-length identifiability (profile likelihood / posterior),
distance (model-size prior; forced iris estimate - the scan's eyes are CLOSED so the iris gate fails by design),
and drift of simple landmark ratios across yaw / distance for raw 2D, roll-only 2D, MediaPipe-3D rotation and the
perspective back-projection normalisation, relative to the harness GT (3D GT landmarks projected orthographically).

Usage:
  python engine/tools/core_geometry_eval.py render OUTDIR [--identities base,id03]
  python engine/tools/core_geometry_eval.py eval OUTDIR [--tta K] [--json results.json]
  python engine/tools/core_geometry_eval.py summary results.json
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve()
REPO = HERE.parents[2]
sys.path.insert(0, str(REPO / "engine"))
sys.path.insert(0, str(REPO))

DEV_IDENTITIES = ("base", "id01", "id02", "id03")
W, H = 960, 1280


def views(identities) -> list[dict]:
    out = []
    for ident in identities:
        tag = ident
        # A: focal x distance grid, frontal
        for f35 in (24, 35, 50, 85, 135):
            for d in (0.3, 0.5, 1.0, 2.0):
                fpx = f35 * np.hypot(W, H) / 43.2666
                face_px = fpx * 0.15 / d
                if face_px > 0.8 * W or face_px < 70:
                    continue
                out.append({"name": f"{tag}_A_f{f35}_d{d}", "W": W, "H": H, "f35": f35, "dist": d, "identity": ident})
        # B: yaw x distance at 26 mm (phone) and 50 mm
        for f35, ds in ((26, (0.3, 0.5, 1.0, 2.0)), (50, (0.5, 1.0, 2.0))):
            for d in ds:
                for yaw in (0, 10, 20, 30, 40):
                    out.append({"name": f"{tag}_B_f{f35}_d{d}_y{yaw}", "W": W, "H": H, "f35": f35, "dist": d,
                                "yaw": yaw, "identity": ident})
        # C: pitch / roll / negative yaw combos
        for f35, d in ((26, 0.5), (50, 1.0)):
            for (y, p, r) in ((-20, 0, 0), (0, 15, 0), (0, -15, 0), (0, 0, 10), (15, 10, -8), (-30, -10, 5)):
                out.append({"name": f"{tag}_C_f{f35}_d{d}_y{y}_p{p}_r{r}", "W": W, "H": H, "f35": f35, "dist": d,
                            "yaw": y, "pitch": p, "roll": r, "identity": ident})
        # D: off-centre face in a wide frame (tx, ty shift)
        out.append({"name": f"{tag}_D_f26_d0.4_off", "W": W, "H": H, "f35": 26, "dist": 0.4, "tx": 0.07, "ty": -0.05,
                    "identity": ident})
    return out


def render(outdir: str, identities) -> None:
    from validation.harness.render import Renderer
    out = Path(outdir)
    out.mkdir(parents=True, exist_ok=True)
    vs = views(identities)
    (out / "views.json").write_text(json.dumps(vs, indent=1))
    t0 = time.time()
    with Renderer() as r:
        for v in vs:
            r.render({k: val for k, val in v.items() if k != "name"}, out / f"{v['name']}.png", write_mask=False)
    print(f"rendered {len(vs)} views in {time.time() - t0:.1f}s")


# Ratios built from landmarks that the harness GT marks as "stable_core" (non-silhouette, low definition scatter)
# for the base identity: cheek 111/340 (~110 mm), nasal 98/327, mouth 61/291, 10-152, 168, 2, 133/362.
RATIOS = [
    ("nose_w/cheek_w", (98, 327), (111, 340)),
    ("mouth_w/cheek_w", (61, 291), (111, 340)),
    ("face_h/cheek_w", (10, 152), (111, 340)),
    ("lower/total_face_h", (2, 152), (168, 152)),
    ("nose_w/mouth_w", (98, 327), (61, 291)),
    ("intercanthal/cheek_w", (133, 362), (111, 340)),
    ("nose_len/face_h", (168, 2), (10, 152)),
    ("mouth_w/face_h", (61, 291), (10, 152)),
]
# Silhouette-based ratios (face-oval 234/454, alar 129/358): their 3D point moves with viewpoint (occluding
# contour), so no fixed GT exists; reported separately to document the limitation.
SIL_RATIOS = [
    ("nose_w(129)/face_w(234)", (129, 358), (234, 454)),
    ("face_h/face_w(234)", (10, 152), (234, 454)),
]


def ratios(P: np.ndarray, which=None) -> dict:
    P = np.asarray(P)[:, :2]
    return {n: float(np.linalg.norm(P[a] - P[b]) / np.linalg.norm(P[c] - P[d])) for n, (a, b), (c, d) in (which or RATIOS)}


def gt_ratios(identity: str, which=None) -> dict:
    z = np.load(REPO / f"validation/harness/gt/{identity}_landmarks.npz")
    return ratios(z["p_head_m"], which)  # head frame: orthographic frontal projection = drop z


def evaluate(outdir: str, tta: int, out_json: str | None) -> dict:
    from aesthetica.detect import detect_faces
    from aesthetica.geometry import estimate_camera_pose, normalize_face, normalize_mp3d, normalize_roll_2d
    from aesthetica.geometry.intrinsics import focal_prior
    from aesthetica.geometry.iris import HVID_MM
    from aesthetica.io import load_image

    vs = json.loads((Path(outdir) / "views.json").read_text())
    rows = []
    gtr = {}
    for v in vs:
        ident = v.get("identity", "base")
        assert ident in DEV_IDENTITIES, "held-out identity in dev evaluation"
        if ident not in gtr:
            gtr[ident] = gt_ratios(ident)
        p = Path(outdir) / f"{v['name']}.png"
        side = json.loads(p.with_suffix(".json").read_text())
        img = load_image(str(p), v["name"])
        t0 = time.perf_counter()
        faces = detect_faces(img, tta=tta)
        t_det = time.perf_counter() - t0
        gt = {"f35": side["intrinsics"]["f35_effective"], "fpx": side["intrinsics"]["fx"],
              "dist": side["distances"]["camera_to_nose_tip_m"], **side["head"]["pose_rel_deg"]}
        row = {"name": v["name"], "identity": ident, "view": v, "detected": bool(faces), "t_detect": t_det, "gt": gt}
        if not faces:
            rows.append(row)
            print(f"{v['name']:32s} NOT DETECTED", flush=True)
            continue
        F = faces[0]
        row["iod_px"] = F.meta["iod_px"]
        row["sd_median_px"] = float(np.nanmedian(F.landmark_sd)) if tta > 1 else None
        row["sd_median_rel_iod"] = (row["sd_median_px"] / F.meta["iod_px"]) if tta > 1 else None
        row["n_kept"] = F.meta["tta"]["n_kept"]
        for shape in ("canonical", "person"):
            t0 = time.perf_counter()
            pose = estimate_camera_pose(img, F, shape=shape)
            dt = time.perf_counter() - t0
            post = pose.meta["focal"]["posterior"]
            prof = pose.meta["focal"]
            fmin = prof["profile_f35"][int(np.argmin(prof["profile_rel_sse"]))]
            row[shape] = {"yaw": pose.yaw, "pitch": pose.pitch, "roll": pose.roll, "pose_sd": pose.pose_sd,
                          "f35_med": post["median"], "f35_lo": post["lo95"], "f35_hi": post["hi95"], "f35_sse_min": fmin,
                          "dist_est": pose.distance_m["est"], "dist_lo": pose.distance_m["lo"],
                          "dist_hi": pose.distance_m["hi"], "rmse_px": pose.reprojection_rmse_px, "t_pose": dt,
                          "profile": [prof["profile_f35"], prof["profile_rel_sse"]], "view_class": pose.view_class,
                          "persp": pose.perspective_strength}
            if shape == "canonical":
                pr = focal_prior({"focal_35mm": float(gt["f35"])}, img.width, img.height)
                pose_ex = estimate_camera_pose(img, F, shape="canonical", prior=pr)
                row["canonical_exif"] = {"yaw": pose_ex.yaw, "pitch": pose_ex.pitch, "roll": pose_ex.roll,
                                         "dist_est": pose_ex.distance_m["est"], "dist_lo": pose_ex.distance_m["lo"],
                                         "dist_hi": pose_ex.distance_m["hi"], "persp": pose_ex.perspective_strength}
                L = F.landmarks
                dh = (np.linalg.norm(L[469, :2] - L[471, :2]) + np.linalg.norm(L[474, :2] - L[476, :2])) / 2
                z_iris = gt["fpx"] * HVID_MM / dh / 1000.0
                row["iris_forced"] = {"diam_px": float(dh), "z_iris_m": float(z_iris),
                                      "blink": [F.blendshapes.get("eyeBlinkLeft"), F.blendshapes.get("eyeBlinkRight")],
                                      "gate": pose_ex.distance_m["iris"]["valid"]}
                nf = normalize_face(img, F, pose_ex, "model")
                nf2 = normalize_face(img, F, pose_ex, "mp_affine")
                nf_fit = normalize_face(img, F, pose, "model")
                nf_fit2 = normalize_face(img, F, pose, "mp_affine")
                row["ratios"] = {"raw2d": ratios(F.landmarks),
                                 "roll2d": ratios(normalize_roll_2d(F).landmarks_frontal),
                                 "mp3d": ratios(normalize_mp3d(F).landmarks_frontal),
                                 "persp_model_exif": ratios(nf.landmarks_frontal),
                                 "persp_mpz_exif": ratios(nf2.landmarks_frontal),
                                 "persp_model_nofocal": ratios(nf_fit.landmarks_frontal),
                                 "persp_mpz_nofocal": ratios(nf_fit2.landmarks_frontal)}
                row["gt_ratios"] = gtr[ident]
                row["sil_ratios"] = {"raw2d": ratios(F.landmarks, SIL_RATIOS),
                                     "persp_model_exif": ratios(nf.landmarks_frontal, SIL_RATIOS),
                                     "gt": gt_ratios(ident, SIL_RATIOS)}
        rows.append(row)
        c = row["canonical"]
        print(f"{v['name']:32s} y/p/r {c['yaw']:6.1f}/{c['pitch']:5.1f}/{c['roll']:5.1f} gt {gt['yaw']:5.1f}/{gt['pitch']:5.1f}"
              f"/{gt['roll']:5.1f} | f35 gt {gt['f35']:4.0f} post {c['f35_med']:6.1f} [{c['f35_lo']:.0f},{c['f35_hi']:.0f}] "
              f"min {c['f35_sse_min']:.0f} | d gt {gt['dist']:.2f} fit {c['dist_est']:.2f} exif "
              f"{row['canonical_exif']['dist_est']:.2f} iris* {row['iris_forced']['z_iris_m']:.2f}", flush=True)
    res = {"rows": rows, "tta": tta}
    if out_json:
        Path(out_json).write_text(json.dumps(res, default=lambda o: o.tolist() if hasattr(o, "tolist") else str(o)))
    return res


def summary(path: str) -> dict:
    res = json.loads(Path(path).read_text())
    rows = [r for r in res["rows"] if r.get("detected")]
    out = {"n_views": len(res["rows"]), "n_detected": len(rows)}
    # pose errors
    for shape in ("canonical", "person", "canonical_exif"):
        e = np.array([[r[shape]["yaw"] - r["gt"]["yaw"], r[shape]["pitch"] - r["gt"]["pitch"],
                       r[shape]["roll"] - r["gt"]["roll"]] for r in rows])
        out[f"pose_err_{shape}"] = {"mae": np.abs(e).mean(0).round(2).tolist(), "bias": e.mean(0).round(2).tolist(),
                                    "max": np.abs(e).max(0).round(2).tolist()}
    # focal identifiability (no-EXIF posterior)
    for shape in ("canonical", "person"):
        lr = np.array([np.log(r[shape]["f35_med"] / r["gt"]["f35"]) for r in rows])
        lm = np.array([np.log(r[shape]["f35_sse_min"] / r["gt"]["f35"]) for r in rows])
        cov = np.mean([r[shape]["f35_lo"] <= r["gt"]["f35"] <= r[shape]["f35_hi"] for r in rows])
        by_d = {}
        for d in sorted({r["view"]["dist"] for r in rows}):
            sel = [i for i, r in enumerate(rows) if r["view"]["dist"] == d]
            by_d[str(d)] = {"median_abs_log_err_post": float(np.median(np.abs(lr[sel]))),
                            "median_abs_log_err_ssemin": float(np.median(np.abs(lm[sel]))),
                            "median_signed_log_err_ssemin": float(np.median(lm[sel])), "n": len(sel)}
        out[f"focal_{shape}"] = {"median_abs_log_err_post": float(np.median(np.abs(lr))),
                                 "coverage95": float(cov), "by_distance": by_d}
    # distance
    for key in ("canonical", "canonical_exif"):
        rel = np.array([r[key]["dist_est"] / r["gt"]["dist"] - 1 for r in rows])
        cov = np.mean([r[key]["dist_lo"] <= r["gt"]["dist"] <= r[key]["dist_hi"] for r in rows])
        out[f"distance_{key}"] = {"median_rel_err": float(np.median(rel)), "mae_rel": float(np.mean(np.abs(rel))),
                                  "coverage95": float(cov)}
    ir = np.array([r["iris_forced"]["z_iris_m"] / r["gt"]["dist"] for r in rows])
    out["iris_forced_ratio_est_over_gt"] = {"median": float(np.median(ir)), "cv": float(np.std(ir) / np.mean(ir)),
                                            "gate_passed": int(sum(r["iris_forced"]["gate"] for r in rows))}
    # ratio drift vs GT (orthographic frontal)
    methods = list(rows[0]["ratios"].keys())
    drift = {}
    for m in methods:
        errs = np.array([[r["ratios"][m][k] / r["gt_ratios"][k] - 1 for k in r["gt_ratios"]] for r in rows])
        d = {"mean_abs_pct": float(100 * np.abs(errs).mean())}
        for grp, key in (("yaw", lambda r: abs(r["gt"]["yaw"])), ("dist", lambda r: r["view"]["dist"])):
            g = {}
            for val in sorted({round(key(r)) if grp == "yaw" else key(r) for r in rows}):
                sel = [i for i, r in enumerate(rows) if (round(key(r)) if grp == "yaw" else key(r)) == val]
                g[str(val)] = float(100 * np.abs(errs[sel]).mean())
            d[f"by_{grp}"] = g
        d["per_ratio"] = {k: float(100 * np.abs(errs[:, j]).mean()) for j, k in enumerate(rows[0]["gt_ratios"])}
        drift[m] = d
    out["ratio_drift_vs_gt_pct"] = drift
    sil = {}
    for m in ("raw2d", "persp_model_exif"):
        errs = np.array([[r["sil_ratios"][m][k] / r["sil_ratios"]["gt"][k] - 1 for k in r["sil_ratios"]["gt"]]
                         for r in rows])
        sil[m] = float(100 * np.abs(errs).mean())
    out["silhouette_ratio_drift_pct"] = sil
    sd = [r["sd_median_rel_iod"] for r in rows if r.get("sd_median_rel_iod")]
    if sd:
        out["tta_sd_median_rel_iod_pct"] = float(100 * np.median(sd))
        out["tta_sd_median_px"] = float(np.median([r["sd_median_px"] for r in rows]))
    out["t_detect_median_s"] = float(np.median([r["t_detect"] for r in rows]))
    out["t_pose_median_s"] = float(np.median([r["canonical"]["t_pose"] for r in rows]))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["render", "eval", "summary"])
    ap.add_argument("path")
    ap.add_argument("--tta", type=int, default=8)
    ap.add_argument("--json", default=None)
    ap.add_argument("--identities", default="base")
    a = ap.parse_args()
    if a.cmd == "render":
        ids = [x for x in a.identities.split(",") if x]
        bad = [x for x in ids if x not in DEV_IDENTITIES]
        if bad:
            raise SystemExit(f"refusing non-dev identities: {bad}")
        render(a.path, ids)
    elif a.cmd == "eval":
        evaluate(a.path, a.tta, a.json)
    else:
        print(json.dumps(summary(a.path), indent=1))


if __name__ == "__main__":
    main()
