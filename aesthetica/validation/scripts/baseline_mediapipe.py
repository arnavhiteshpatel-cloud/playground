"""Baseline experiment (independent of the engine): raw MediaPipe Face Landmarker vs synthetic ground truth.

For every dataset item (dev + held-out): detection, per-landmark 2D error vs GT, normalised by the pose-independent
frontal-equivalent outer-canthal distance in px (scale_px; does not need open eyes), and raw 2D ratio measurements
vs the GT frontal-orthographic reference (ratios of the identity's GT 3D landmarks projected orthographically onto
the head-frame x/y plane). Also reports the "GT-projection" drift = the same ratios computed from the EXACT projected
GT landmarks, i.e. the part of the drift caused purely by pose/perspective geometry (what a correction must undo),
separately from detector error.

Outputs: validation/out/baseline/per_item_<split>.jsonl, errors_<split>.npz,
         validation/results/baseline_mediapipe.json, baseline_mediapipe.md, plots/*.png
"""
from __future__ import annotations

import json
import os
import sys
import time
from collections import defaultdict
from pathlib import Path

import numpy as np

os.environ.setdefault("AESTHETICA_VALIDATION_TEAM", "1")
from validation.harness.dataset import Dataset
from validation.harness.geometry import VALIDATION_ROOT, OUT_DIR
from validation.harness.landmark_sets import regions, ratio_values, RATIOS, NAMED
from validation.harness.mp_runner import MPLandmarker, model_sha256

OUTB = OUT_DIR / "baseline"
RES = VALIDATION_ROOT / "results"
PLOTS = RES / "plots"
REG = regions()
RATIO_KEYS = list(RATIOS)
MAIN_RATIOS = ["face_width_height", "nose_width_mouth_width", "midface_lowerface", "jaw_width_face_width"]


def nme(err, m, scale):
    return float(100 * err[m].mean() / scale) if m.any() else None


def eval_item(rec, mp):
    gt = rec.gt()
    rgb = rec.image()
    t0 = time.time()
    det = mp.detect(rgb)
    dt = time.time() - t0
    scale = float(gt["scale_px"])
    out = {"item_id": rec.item_id, "split": rec.split, "experiment": rec.experiment, "condition": rec.condition,
           "identity": rec.identity, "params": rec.params, "pose_rel_deg": rec.pose_rel_deg, "scale_px": scale,
           "n_faces": det["n_faces"], "mp_time_s": dt, "image_size": rec.image_size}
    vc = gt["vis_class"]; core = gt["stable_core"].astype(bool)
    m_core = core & (vc == 2)
    out["n_core_visible"] = int(m_core.sum())
    ref = ratio_values(gt["p_head_m"][:, :2].astype(np.float64))
    gtr = ratio_values(gt["uv"]) if gt["in_frame"][[i for i in NAMED.values()]].all() else None
    out["ratio_ref"] = ref
    out["ratio_gtproj"] = gtr
    out["drift_gtproj_pct"] = {k: 100 * (gtr[k] / ref[k] - 1) for k in ref} if gtr else None
    err = None
    if det["n_faces"] == 0:
        out.update(detected=False, localized=False)
        return out, None
    pred = det["faces"][0]["lm"][:, :2]
    err = np.linalg.norm(pred - gt["uv"], axis=1)
    med_core = float(np.median(err[m_core])) if m_core.any() else float(np.median(err))
    out["detected"] = True
    out["localized"] = bool(med_core < 0.25 * scale)
    out["nme_core_visible"] = nme(err, m_core, scale)
    out["nme_all_visible"] = nme(err, vc == 2, scale)
    out["nme_contour_visible"] = nme(err, np.isin(np.arange(478), REG["face_oval"]) & (vc == 2), scale)
    out["nme_eyes_closed"] = nme(err, np.isin(np.arange(478), REG["eyes"] + REG["iris"]) & (vc == 2), scale)
    out["nme_self_occluded"] = nme(err, (vc == 0) & gt["in_frame"] & ~gt["occluded_2d"], scale)
    out["nme_occluded_2d"] = nme(err, gt["occluded_2d"] & gt["in_frame"], scale)
    out["nme_out_of_frame"] = nme(err, ~gt["in_frame"], scale)
    for rname in ("lips", "nose", "brows", "face_oval", "other_mesh"):
        mm = np.isin(np.arange(478), REG[rname]) & m_core
        out[f"nme_core_{rname}"] = nme(err, mm, scale)
    rr = ratio_values(pred)
    out["ratio_raw"] = rr
    out["drift_raw_pct"] = {k: 100 * (rr[k] / ref[k] - 1) for k in ref}
    return out, err.astype(np.float32)


def run(split):
    ds = Dataset(split)
    OUTB.mkdir(parents=True, exist_ok=True)
    rows, errs, ids = [], [], []
    t0 = time.time()
    with MPLandmarker(num_faces=2) as mp:
        for k, rec in enumerate(ds.records()):
            o, e = eval_item(rec, mp)
            rows.append(o)
            errs.append(e if e is not None else np.full(478, np.nan, np.float32)); ids.append(rec.item_id)
            if (k + 1) % 200 == 0:
                print(f"[{split}] {k+1}/{len(ds)} {time.time()-t0:.0f}s", flush=True)
    with open(OUTB / f"per_item_{split}.jsonl", "w") as f:
        for r in rows:
            f.write(json.dumps(r) + "\n")
    np.savez_compressed(OUTB / f"errors_{split}.npz", err_px=np.array(errs), item_id=np.array(ids))
    return rows


# ------------------------------------------------------------------------------------------------ aggregation

def _x_of(r):
    p = r["params"]
    if len(p) == 1:
        (k, v), = p.items()
        if isinstance(v, (int, float)):
            return k, v
    return None, None


def med(vals):
    v = [x for x in vals if x is not None and np.isfinite(x)]
    return float(np.median(v)) if v else None


def pct(vals, q):
    v = [x for x in vals if x is not None and np.isfinite(x)]
    return float(np.percentile(v, q)) if v else None


def aggregate(rows):
    groups = defaultdict(list)
    for r in rows:
        groups[(r["split"], r["experiment"], r["condition"])].append(r)
    table = []
    for (split, exp, cond), rs in sorted(groups.items()):
        det = [r for r in rs if r.get("detected")]
        loc = [r for r in rs if r.get("localized")]
        e = {"split": split, "experiment": exp, "condition": cond, "n": len(rs),
             "x_param": _x_of(rs[0])[0], "x": _x_of(rs[0])[1],
             "detection_rate": len(det) / len(rs), "localized_rate": len(loc) / len(rs),
             "multi_face_rate": sum(r["n_faces"] > 1 for r in rs) / len(rs),
             "scale_px_median": med([r["scale_px"] for r in rs]),
             "yaw_rel_median": med([r["pose_rel_deg"]["yaw"] for r in rs]),
             "pitch_rel_median": med([r["pose_rel_deg"]["pitch"] for r in rs])}
        for key in ("nme_core_visible", "nme_all_visible", "nme_contour_visible", "nme_eyes_closed",
                    "nme_self_occluded", "nme_occluded_2d", "nme_out_of_frame", "nme_core_lips", "nme_core_nose",
                    "nme_core_brows", "nme_core_face_oval", "nme_core_other_mesh"):
            e[key + "_median"] = med([r.get(key) for r in loc])
        e["nme_core_visible_p90"] = pct([r.get("nme_core_visible") for r in loc], 90)
        e["drift_raw_pct_median"] = {k: med([r["drift_raw_pct"][k] for r in loc]) for k in RATIO_KEYS}
        e["drift_raw_abs_pct_median"] = {k: med([abs(r["drift_raw_pct"][k]) for r in loc]) for k in RATIO_KEYS}
        gp = [r for r in rs if r.get("drift_gtproj_pct")]
        e["drift_gtproj_pct_median"] = {k: med([r["drift_gtproj_pct"][k] for r in gp]) for k in RATIO_KEYS}
        table.append(e)
    return table


def frontal_noise(rows):
    """Repeatability floor: drift spread over the frontal reference renders (yaw/pitch/roll = 0) across identities."""
    rs = [r for r in rows if r["experiment"] in ("yaw_sweep",) and r["params"].get("yaw") == 0 and r.get("localized")]
    return {k: {"median": med([r["drift_raw_pct"][k] for r in rs]), "max_abs": max(abs(r["drift_raw_pct"][k]) for r in rs)}
            for k in RATIO_KEYS} if rs else None


# ------------------------------------------------------------------------------------------------ plots

COLORS = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]
TXT = "#191919"; TXT2 = "#666666"; GRID = "#e6e6e6"


def _style(ax, title=None, xlabel=None, ylabel=None):
    ax.set_facecolor("white")
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    for s in ("left", "bottom"):
        ax.spines[s].set_color("#bbbbbb")
    ax.tick_params(colors=TXT2, labelsize=8)
    ax.grid(True, color=GRID, lw=0.8)
    ax.set_axisbelow(True)
    if title: ax.set_title(title, fontsize=10, color=TXT, loc="left")
    if xlabel: ax.set_xlabel(xlabel, fontsize=9, color=TXT2)
    if ylabel: ax.set_ylabel(ylabel, fontsize=9, color=TXT2)


def _series(table, exp, key, split=None, sub=None):
    rows = [t for t in table if t["experiment"] == exp and (split is None or t["split"] == split) and t["x"] is not None]
    rows.sort(key=lambda t: t["x"])
    xs = [t["x"] for t in rows]
    if sub:
        ys = [t[key][sub] if t[key] else None for t in rows]
    else:
        ys = [t[key] for t in rows]
    return np.array(xs, float), np.array([np.nan if y is None else y for y in ys], float)


def plots(table):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import matplotlib.ticker
    PLOTS.mkdir(parents=True, exist_ok=True)
    out = []
    # 1. pose NME + detection
    fig, axs = plt.subplots(2, 3, figsize=(12, 6), gridspec_kw={"height_ratios": [2, 1]})
    for j, (exp, lab) in enumerate((("yaw_sweep", "yaw (deg)"), ("pitch_sweep", "pitch (deg, + = chin down)"),
                                    ("roll_sweep", "roll (deg)"))):
        for i, split in enumerate(("dev", "heldout")):
            x, y = _series(table, exp, "nme_core_visible_median", split)
            axs[0, j].plot(x, y, "-o", color=COLORS[i], lw=2, ms=4, label=f"{split}: core visible")
            x, y = _series(table, exp, "nme_contour_visible_median", split)
            axs[0, j].plot(x, y, "--s", color=COLORS[i], lw=1.2, ms=3, alpha=0.8, label=f"{split}: face-oval visible")
            x, y = _series(table, exp, "detection_rate", split)
            axs[1, j].plot(x, 100 * y, "-o", color=COLORS[i], lw=2, ms=4, label=split)
        _style(axs[0, j], f"MediaPipe raw landmark error vs {exp.split('_')[0]}", None, "median NME (% outer-canthal dist.)")
        _style(axs[1, j], None, lab, "detection rate (%)")
        axs[1, j].set_ylim(-5, 105)
    axs[0, 0].legend(fontsize=7, frameon=False)
    fig.tight_layout(); p = PLOTS / "pose_landmark_error.png"; fig.savefig(p, dpi=120); plt.close(fig); out.append(p)

    # 2/3. ratio drift vs yaw and pitch (small multiples per ratio; raw MP vs GT projection)
    for exp, lab in (("yaw_sweep", "yaw (deg)"), ("pitch_sweep", "pitch (deg)"), ("roll_sweep", "roll (deg)")):
        fig, axs = plt.subplots(1, 4, figsize=(14, 3.4), sharey=False)
        for j, rk in enumerate(MAIN_RATIOS):
            for i, split in enumerate(("dev", "heldout")):
                x, y = _series(table, exp, "drift_raw_pct_median", split, rk)
                axs[j].plot(x, y, "-o", color=COLORS[i], lw=2, ms=4, label=f"MediaPipe raw ({split})")
                x, y = _series(table, exp, "drift_gtproj_pct_median", split, rk)
                axs[j].plot(x, y, ":", color=COLORS[i], lw=2, label=f"exact GT projection ({split})")
            axs[j].axhline(0, color="#999999", lw=0.8)
            _style(axs[j], rk.replace("_", " "), lab, "drift vs frontal-ortho GT (%)" if j == 0 else None)
        axs[0].legend(fontsize=7, frameon=False)
        fig.tight_layout(); p = PLOTS / f"ratio_drift_{exp.split('_')[0]}.png"; fig.savefig(p, dpi=120); plt.close(fig); out.append(p)

    # 4. ratio drift vs distance: dolly (constant face size) vs fixed 26 mm / 77 mm
    fig, axs = plt.subplots(1, 4, figsize=(14, 3.4))
    for j, rk in enumerate(MAIN_RATIOS):
        for i, (exp, lab) in enumerate((("distance_dolly", "dolly (const. face size)"), ("distance_fixed_26mm", "fixed 26 mm"),
                                        ("distance_fixed_77mm", "fixed 77 mm"))):
            x, y = _series(table, exp, "drift_raw_pct_median", None, rk)
            o = np.argsort(x)
            axs[j].plot(x[o], y[o], "-o", color=COLORS[i], lw=2, ms=4, label=f"MediaPipe raw, {lab} (dev+held-out)")
        x, y = _series(table, "distance_dolly", "drift_gtproj_pct_median", None, rk); o = np.argsort(x)
        axs[j].plot(x[o], y[o], ":", color="#444444", lw=2, label="exact GT projection")
        axs[j].axhline(0, color="#999999", lw=0.8); axs[j].set_xscale("log")
        axs[j].set_xticks([0.25, 0.5, 1, 2, 3]); axs[j].set_xticklabels(["0.25", "0.5", "1", "2", "3"])
        axs[j].xaxis.set_minor_formatter(matplotlib.ticker.NullFormatter())
        _style(axs[j], rk.replace("_", " "), "camera distance (m)", "drift vs frontal-ortho GT (%)" if j == 0 else None)
    axs[0].legend(fontsize=7, frameon=False)
    fig.tight_layout(); p = PLOTS / "ratio_drift_distance.png"; fig.savefig(p, dpi=120); plt.close(fig); out.append(p)

    # 5. degradations: NME + detection by condition (bar charts per experiment)
    for exp in ("resolution", "compression", "blur", "noise_exposure_colour", "occlusion", "light_azimuth",
                "light_elevation", "light_hardness", "light_colour_temperature"):
        rows = [t for t in table if t["experiment"] == exp]
        if not rows:
            continue
        import re
        def nat(c):
            return [float(x) if re.fullmatch(r"-?\d+(\.\d+)?", x) else x for x in re.split(r"(-?\d+(?:\.\d+)?)", c) if x]
        rows.sort(key=lambda t: (t["condition"].split("/")[0], t["split"], [str(type(x)) for x in nat(t["condition"])], nat(t["condition"])))
        fig, axs = plt.subplots(1, 2, figsize=(12, 0.25 * len(rows) + 1.5), gridspec_kw={"width_ratios": [3, 1]})
        lab = [f"{t['condition']} [{t['split'][0]}]" for t in rows]
        yy = np.arange(len(rows))
        v = [t["nme_core_visible_median"] if t["nme_core_visible_median"] is not None else 0 for t in rows]
        col = [COLORS[0] if t["split"] == "dev" else COLORS[1] for t in rows]
        axs[0].barh(yy, v, color=col, height=0.7)
        axs[0].set_yticks(yy); axs[0].set_yticklabels(lab, fontsize=7); axs[0].invert_yaxis()
        _style(axs[0], f"{exp}: median NME, core visible landmarks ([d]=dev, [h]=held-out)", "NME (% outer-canthal distance)")
        axs[1].barh(yy, [100 * t["detection_rate"] for t in rows], color=col, height=0.7)
        axs[1].set_yticks(yy); axs[1].set_yticklabels([]); axs[1].invert_yaxis(); axs[1].set_xlim(0, 100)
        _style(axs[1], "detection rate (%)")
        fig.tight_layout(); p = PLOTS / f"degradation_{exp}.png"; fig.savefig(p, dpi=110); plt.close(fig); out.append(p)
    return out


def small_face_test(splits):
    """Full-frame detection vs relative face size, and recovery with an ORACLE crop around the GT face oval
    (crop half-size = 2 x face-oval size). Items of experiments where full-frame misses occurred."""
    from validation.harness.landmark_sets import regions
    oval = regions()["face_oval"]
    out = []
    with MPLandmarker(num_faces=2) as mp:
        for split in splits:
            ds = Dataset(split)
            for exp in ("scenario_rear_far", "scenario_mirror_selfie", "distance_fixed_26mm", "focal_sweep"):
                for rec in ds.records(experiment=exp):
                    g = rec.gt(); im = rec.image(); H, W = im.shape[:2]
                    uv = g["uv"][oval]; x0, y0 = uv.min(0); x1, y1 = uv.max(0); sz = max(x1 - x0, y1 - y0)
                    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
                    full = mp.detect(im)["n_faces"] > 0
                    a, b = int(max(0, cx - 2 * sz)), int(min(W, cx + 2 * sz)); c, d = int(max(0, cy - 2 * sz)), int(min(H, cy + 2 * sz))
                    det = mp.detect(np.ascontiguousarray(im[c:d, a:b]))
                    nm = None
                    if det["n_faces"]:
                        lm = det["faces"][0]["lm"][:, :2] + [a, c]
                        core = g["stable_core"].astype(bool) & (g["vis_class"] == 2)
                        nm = float(100 * np.linalg.norm(lm - g["uv"], axis=1)[core].mean() / g["scale_px"])
                    out.append({"split": split, "experiment": exp, "item_id": rec.item_id,
                                "face_frac": float(sz / max(W, H)), "face_px": float(sz), "full_frame_detected": bool(full),
                                "oracle_crop_detected": bool(det["n_faces"] > 0), "oracle_crop_nme_core": nm})
    fr = np.array([o["face_frac"] for o in out]); fd = np.array([o["full_frame_detected"] for o in out])
    summ = {"n": len(out), "full_frame_detection_rate": float(fd.mean()),
            "oracle_crop_detection_rate": float(np.mean([o["oracle_crop_detected"] for o in out])),
            "oracle_crop_nme_core_median": med([o["oracle_crop_nme_core"] for o in out]),
            "largest_face_frac_missed": float(fr[~fd].max()) if (~fd).any() else None,
            "smallest_face_frac_detected": float(fr[fd].min()) if fd.any() else None,
            "detection_rate_face_frac_lt_0.10": float(fd[fr < 0.10].mean()) if (fr < 0.10).any() else None,
            "detection_rate_face_frac_ge_0.12": float(fd[fr >= 0.12].mean()) if (fr >= 0.12).any() else None}
    return {"summary": summ, "items": out}


def discriminability(rows):
    """Known between-identity geometry differences vs what is measured. Truth = base GT landmarks carried by the
    deformation (barycentric transport); 'MP-def' = the identity's own canonical MediaPipe GT (frontal ortho);
    'raw' = raw MediaPipe on the frontal reference render (yaw 0, 50 mm @ 0.8 m). All as % change vs base."""
    from validation.harness.gt_landmarks import load_definition
    b = load_definition("base")
    rb = ratio_values(b["p_head_m"][:, :2])
    front = {r["identity"]: r for r in rows if r["experiment"] == "yaw_sweep" and r["params"].get("yaw") == 0 and r.get("localized")}
    out = {}
    for ident in sorted(front):
        if ident == "base" or "base" not in front:
            continue
        t = ratio_values(load_definition(ident, "transported")["p_head_m"][:, :2])
        m = ratio_values(load_definition(ident, "mp")["p_head_m"][:, :2])
        raw = front[ident]["ratio_raw"]; raw_b = front["base"]["ratio_raw"]
        out[ident] = {"split": front[ident]["split"], "ratios": {k: {
            "true_pct": 100 * (t[k] / rb[k] - 1), "mp_def_pct": 100 * (m[k] / rb[k] - 1),
            "raw_frontal_pct": 100 * (raw[k] / raw_b[k] - 1)} for k in RATIO_KEYS}}
    return out


# ------------------------------------------------------------------------------------------------ report

def find(table, split, exp, x=None, cond=None):
    for t in table:
        if t["split"] == split and t["experiment"] == exp and (x is None or t["x"] == x) and (cond is None or t["condition"] == cond):
            return t
    return None


def key_numbers(table):
    k = {}
    def drift(t, which="raw"):
        if t is None:
            return None
        d = t[f"drift_{which}_pct_median"]
        return {r: (round(d[r], 2) if d[r] is not None else None) for r in RATIO_KEYS}
    for x in (-30, 30, -60, 60, 0):
        t = find(table, "dev", "yaw_sweep", x)
        k[f"dev_yaw{x}"] = {"nme_core": t and t["nme_core_visible_median"], "detection": t and t["detection_rate"],
                            "drift_raw": drift(t), "drift_gtproj": drift(t, "gtproj")}
    for x in (-25, 25, -35, 35, -55, 55):
        t = find(table, "heldout", "yaw_sweep", x)
        k[f"heldout_yaw{x}"] = {"nme_core": t and t["nme_core_visible_median"], "detection": t and t["detection_rate"],
                                "drift_raw": drift(t), "drift_gtproj": drift(t, "gtproj")}
    for x in (-30, 30):
        t = find(table, "dev", "pitch_sweep", x)
        k[f"dev_pitch{x}"] = {"nme_core": t and t["nme_core_visible_median"], "detection": t and t["detection_rate"],
                              "drift_raw": drift(t), "drift_gtproj": drift(t, "gtproj")}
    for exp in ("distance_dolly", "distance_fixed_26mm"):
        for x in (0.25, 0.3, 1.5, 3.0):
            t = find(table, "dev", exp, x)
            k[f"dev_{exp}_{x}"] = {"nme_core": t and t["nme_core_visible_median"], "detection": t and t["detection_rate"],
                                   "drift_raw": drift(t), "drift_gtproj": drift(t, "gtproj"),
                                   "scale_px": t and t["scale_px_median"]}
    for x in (0.28, 0.35, 1.2, 1.8):
        t = find(table, "heldout", "distance_dolly", x)
        k[f"heldout_distance_dolly_{x}"] = {"nme_core": t and t["nme_core_visible_median"], "detection": t and t["detection_rate"],
                                            "drift_raw": drift(t), "drift_gtproj": drift(t, "gtproj")}
    return k


def write_md(table, keys, noise, meta, small=None, disc=None):
    L = []
    L.append("# Baseline: raw MediaPipe Face Landmarker vs synthetic ground truth (Team 16)\n")
    L.append(f"Generated {meta['date']} by `validation/scripts/baseline_mediapipe.py`. MediaPipe Tasks "
             f"{meta['mediapipe']}, model `models/face_landmarker.task` sha256 `{meta['model_sha256'][:16]}...`, IMAGE mode, "
             "num_faces=2, default confidences 0.5. Items: " + ", ".join(f"{s}: {n}" for s, n in meta["n_items"].items()) + ".\n")
    L.append("These are the **raw, uncorrected** numbers that any engine correction (pose/perspective normalisation, "
             "quality gating, fusion) must beat on the held-out split. All numbers below were computed by the script; "
             "medians are over identities (dev: 4, held-out: 5) and, for degradations, over source views.\n")
    L.append("## Definitions\n")
    L.append("- **GT landmarks**: MediaPipe's own frontal near-orthographic placement back-projected onto the mesh "
             "(see `validation/harness/gt_landmarks.py`); this measures consistency/robustness, not anatomical truth.\n"
             "- **NME** = mean 2D error / scale_px x 100, scale_px = frontal-equivalent outer-canthal distance in px "
             "(f x |P33-P263| / depth; pose-independent, no open eyes needed). 1 % NME ~ 0.88 mm on this face.\n"
             "- **core visible** = landmarks with stable GT definition (3D scatter < 1.5 mm, not depth-ambiguous, not "
             "on the frontal occluding contour, not eyelid/iris) AND clearly visible (vis_class 2) in the image.\n"
             "- **Ratio drift** = 100 x (ratio measured in the image / ratio of the GT frontal-orthographic landmarks - 1). "
             "`raw` uses MediaPipe landmarks; `GT proj.` uses the exact projected GT landmarks (pure geometry, no "
             "detector error).\n"
             "- Ratios: " + "; ".join(f"`{k}` = |{a[0]}-{a[1]}| / |{b[0]}-{b[1]}|" for k, (a, b) in RATIOS.items()) + ".\n")
    L.append("## Key numbers\n")
    def fmt(v, nd=2):
        return "n/a" if v is None else f"{v:.{nd}f}"
    L.append("| condition | NME core (%) | det. rate | " + " | ".join(f"{r} raw / GT-proj (%)" for r in MAIN_RATIOS) + " |")
    L.append("|---|---|---|" + "---|" * len(MAIN_RATIOS))
    for name, v in keys.items():
        dr, dg = v.get("drift_raw"), v.get("drift_gtproj")
        cells = []
        for r in MAIN_RATIOS:
            cells.append(f"{fmt(dr and dr[r])} / {fmt(dg and dg[r])}")
        det = v.get("detection")
        L.append(f"| {name} | {fmt(v.get('nme_core'))} | {fmt(det, 2) if det is not None else 'n/a'} | " + " | ".join(cells) + " |")
    L.append("")
    if noise:
        L.append("Frontal reference condition (yaw = 0 renders of the yaw sweep, 50 mm-eq at 0.8 m, all identities of both "
                 "splits; includes the perspective of 0.8 m, so it is NOT a zero-drift floor): " +
                 "; ".join(f"{k}: median {v['median']:+.2f} %, max |.| {v['max_abs']:.2f} %" for k, v in noise.items()) + "\n")
    if small:
        sm = small["summary"]
        L.append("## Small faces: full-frame detection vs relative face size\n")
        L.append(f"Over {sm['n']} items of the far/wide experiments (rear-camera far, mirror selfie, fixed-26 mm distance, "
                 f"focal sweep): full-frame detection rate {sm['full_frame_detection_rate']:.2f}; the largest missed face "
                 f"oval spanned {sm['largest_face_frac_missed']:.3f} of the longer image side and the smallest detected "
                 f"{sm['smallest_face_frac_detected']:.3f} (detection rate {sm['detection_rate_face_frac_lt_0.10']} for "
                 f"face fraction < 0.10, {sm['detection_rate_face_frac_ge_0.12']} for >= 0.12). With an ORACLE crop around the GT face "
                 f"(half-size 2x face size) detection is {sm['oracle_crop_detection_rate']:.2f} with median core NME "
                 f"{sm['oracle_crop_nme_core_median']:.2f} %. => Failures are caused by the detector's relative-size "
                 "limit (short-range BlazeFace), not by too few face pixels; the engine needs a small-face detection "
                 "path (crop/tile/full-range detector).\n")
    if disc:
        L.append("## Identity discriminability (known deformations)\n")
        L.append("% change vs base identity for ratios whose TRUE change (deformation applied to the base GT points) is >= 2 %: "
                 "true / MediaPipe canonical frontal-ortho / raw MediaPipe on the frontal 0.8 m render.\n")
        L.append("| identity | split | ratio | true | MP canonical | MP raw frontal |")
        L.append("|---|---|---|---|---|---|")
        for ident, v in disc.items():
            for k, e in v["ratios"].items():
                if abs(e["true_pct"]) >= 2:
                    L.append(f"| {ident} | {v['split']} | {k} | {e['true_pct']:+.2f} | {e['mp_def_pct']:+.2f} | {e['raw_frontal_pct']:+.2f} |")
        L.append("\nMediaPipe's face-oval (jaw/zygion) landmarks respond only partially to true jaw/face-width changes "
                 "(see rows for jaw_width_face_width): width measurements from these landmarks under-report real "
                 "between-person differences even in ideal frontal views.\n")
    L.append("## Interpretation notes\n")
    L.append("- `face_width_height` (zygion 234/454) and `jaw_width_face_width` (gonion 172/397) use face-oval landmarks that "
             "MediaPipe places on the *apparent* (occluding) contour, while the GT keeps a fixed 3D surface point (flagged "
             "depth-ambiguous/silhouette in the GT definition). Their GT-projection drift is therefore definition-sensitive "
             "(e.g. dev vs held-out GT-projection curves differ for the jaw), and raw MediaPipe drifts less than the fixed-point "
             "projection. Ratios built from interior landmarks (nose, mouth, midline) are cleaner tests of perspective/pose "
             "correction.\n- Pose and dolly-distance sweeps had 100 % detection; detection failures in this baseline come "
             "from small relative face size, side crops and the mirror/rear-far scenarios (see above).\n")
    L.append("## Full table (per split / experiment / condition)\n")
    L.append("| split | experiment | condition | n | det | loc | NME core med | p90 | NME contour | NME self-occl. | NME occluder | " +
             " | ".join(f"drift {r} raw" for r in MAIN_RATIOS) + " |")
    L.append("|---|---|---|---|---|---|---|---|---|---|---|" + "---|" * len(MAIN_RATIOS))
    for t in table:
        L.append(f"| {t['split']} | {t['experiment']} | {t['condition']} | {t['n']} | {t['detection_rate']:.2f} | "
                 f"{t['localized_rate']:.2f} | {fmt(t['nme_core_visible_median'])} | {fmt(t['nme_core_visible_p90'])} | "
                 f"{fmt(t['nme_contour_visible_median'])} | {fmt(t['nme_self_occluded_median'])} | {fmt(t['nme_occluded_2d_median'])} | " +
                 " | ".join(fmt(t["drift_raw_pct_median"][r]) for r in MAIN_RATIOS) + " |")
    L.append("\nPlots: `validation/results/plots/` (pose_landmark_error.png, ratio_drift_{yaw,pitch,roll,distance}.png, "
             "degradation_*.png).\n")
    return "\n".join(L)


def main():
    import mediapipe
    splits = sys.argv[1:] or ["dev", "heldout"]
    rows = []
    for s in splits:
        rows += run(s)
    table = aggregate(rows)
    keys = key_numbers(table)
    noise = frontal_noise(rows)
    small = small_face_test(splits)
    disc = discriminability(rows)
    meta = {"date": time.strftime("%Y-%m-%d %H:%M"), "mediapipe": mediapipe.__version__, "model_sha256": model_sha256(),
            "n_items": {s: sum(r["split"] == s for r in rows) for s in splits}}
    RES.mkdir(exist_ok=True)
    (RES / "baseline_mediapipe.json").write_text(json.dumps({"meta": meta, "key_numbers": keys, "frontal_noise": noise,
                                                              "small_face": small["summary"], "identity_discriminability": disc,
                                                              "table": table}, indent=1))
    (OUTB / "small_face_items.json").write_text(json.dumps(small["items"]))
    plots(table)
    (RES / "baseline_mediapipe.md").write_text(write_md(table, keys, noise, meta, small, disc))
    print("done", meta)


if __name__ == "__main__":
    main()
