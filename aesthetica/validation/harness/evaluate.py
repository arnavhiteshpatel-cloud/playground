"""Evaluate engine outputs against the synthetic ground truth (Team 16).

Predictions file (JSONL, one line per dataset item; missing items count as "no output"):
  {"item_id": "...",
   "landmarks": [[x, y], ... 478] | null,            # image px, corner convention (MediaPipe x*W, y*H)
   "pose": {"yaw": .., "pitch": .., "roll": ..},       # optional, degrees, harness sign convention (geometry.py)
   "frontal_landmarks": [[x, y, z], ... 478],          # optional: NormalizedFace.landmarks_frontal (any units)
   "ratios": {"face_width_height": .., ...},           # optional: engine's estimate of the harness ratios
   "ratio_ci95": {"face_width_height": [lo, hi], ...}  # optional: predicted 95 % intervals (calibration)
  }

    python -m validation.harness.evaluate --split dev --pred preds.jsonl --out my_eval.json [--baseline]

--baseline also compares against the raw-MediaPipe baseline (validation/out/baseline/per_item_<split>.jsonl) with the
acceptance rule of VALIDATION_PLAN.md section 6: a correction is "accepted" for an experiment only if the median
absolute error decreases AND the 90th-percentile absolute error does not increase by more than 5 % (relative) AND
the paired Wilcoxon signed-rank test (items paired) has p < 0.05. Engine teams: run this on the DEV split only;
the validation team runs the same code on the held-out split.
"""
from __future__ import annotations

import argparse
import json
from collections import defaultdict
from pathlib import Path

import numpy as np

from .dataset import Dataset
from .geometry import OUT_DIR
from .landmark_sets import ratio_values, RATIOS


def procrustes_2d(src: np.ndarray, dst: np.ndarray, w=None):
    """Similarity (scale, rotation, translation) aligning src (N,2) to dst (N,2). Returns aligned src."""
    w = np.ones(len(src)) if w is None else w
    ws = w / w.sum()
    ms, md = (ws[:, None] * src).sum(0), (ws[:, None] * dst).sum(0)
    a, b = src - ms, dst - md
    C = (ws[:, None, None] * a[:, :, None] * b[:, None, :]).sum(0)
    U, S, Vt = np.linalg.svd(C)
    D = np.diag([1, np.sign(np.linalg.det(U @ Vt))])
    R = (U @ D @ Vt).T
    s = (S * np.diag(D)).sum() / (ws * (a ** 2).sum(1)).sum()
    return (s * a @ R.T) + md


def evaluate(split: str, pred_path: str | Path):
    ds = Dataset(split)
    preds = {}
    for line in Path(pred_path).read_text().splitlines():
        if line.strip():
            d = json.loads(line); preds[d["item_id"]] = d
    rows = []
    for rec in ds.records():
        p = preds.get(rec.item_id)
        gt = rec.gt()
        scale = float(gt["scale_px"])
        core = gt["stable_core"].astype(bool) & (gt["vis_class"] == 2)
        r = {"item_id": rec.item_id, "experiment": rec.experiment, "condition": rec.condition, "identity": rec.identity,
             "has_output": p is not None and p.get("landmarks") is not None}
        ref = ratio_values(gt["p_head_m"][:, :2].astype(float))
        if r["has_output"]:
            lm = np.asarray(p["landmarks"], float)[:, :2]
            err = np.linalg.norm(lm - gt["uv"], axis=1)
            r["nme_core_visible"] = float(100 * err[core].mean() / scale) if core.any() else None
            rr = ratio_values(lm)
            r["ratio_abs_err_pct_landmarks"] = {k: abs(100 * (rr[k] / ref[k] - 1)) for k in ref}
        if p and p.get("pose"):
            gp = rec.pose_rel_deg
            r["pose_abs_err_deg"] = {k: abs(float(p["pose"][k]) - gp[k]) for k in ("yaw", "pitch", "roll") if k in p["pose"]}
        if p and p.get("frontal_landmarks") is not None:
            fl0 = np.asarray(p["frontal_landmarks"], float)[:, :2]
            g2 = gt["p_head_m"][:, :2].astype(float)
            perm = gt.get("index_perm")
            if perm is not None and rec.d.get("mirrored"):
                g2 = g2[perm] * np.array([-1, 1])
            w = gt["stable_core"].astype(float)
            best = None
            for flip in (np.array([1, -1]), np.array([1, 1])):      # y-down (image-style) or y-up frontal frames
                fl = fl0 * flip
                al = procrustes_2d(fl, g2, w + 1e-9)
                dd = np.linalg.norm(al - g2, axis=1)
                if best is None or dd[w > 0].mean() < best[0][w > 0].mean():
                    best = (dd, fl)
            d, fl = best
            ioc = np.linalg.norm(g2[33] - g2[263])
            r["frontal_nme_core"] = float(100 * d[gt["stable_core"].astype(bool)].mean() / ioc)
            rf = ratio_values(fl)
            r["ratio_abs_err_pct_frontal"] = {k: abs(100 * (rf[k] / ref[k] - 1)) for k in ref}
        if p and p.get("ratios"):
            r["ratio_abs_err_pct_reported"] = {k: abs(100 * (float(v) / ref[k] - 1)) for k, v in p["ratios"].items() if k in ref}
            if p.get("ratio_ci95"):
                r["ratio_ci_covered"] = {k: bool(lo <= ref[k] <= hi) for k, (lo, hi) in p["ratio_ci95"].items() if k in ref}
                r["ratio_ci_width_rel"] = {k: (hi - lo) / ref[k] for k, (lo, hi) in p["ratio_ci95"].items() if k in ref}
        rows.append(r)
    return rows


def summarize(rows):
    by = defaultdict(list)
    for r in rows:
        by[r["experiment"]].append(r)
    out = {}
    for exp, rs in sorted(by.items()):
        e = {"n": len(rs), "output_rate": float(np.mean([r["has_output"] for r in rs]))}
        v = [r["nme_core_visible"] for r in rs if r.get("nme_core_visible") is not None]
        if v:
            e["nme_core_visible_median"] = float(np.median(v)); e["nme_core_visible_p90"] = float(np.percentile(v, 90))
        for key in ("ratio_abs_err_pct_landmarks", "ratio_abs_err_pct_frontal", "ratio_abs_err_pct_reported"):
            vals = defaultdict(list)
            for r in rs:
                for k, x in (r.get(key) or {}).items():
                    vals[k].append(x)
            if vals:
                e[key] = {k: {"median": float(np.median(x)), "p90": float(np.percentile(x, 90))} for k, x in vals.items()}
        cov = defaultdict(list)
        for r in rs:
            for k, x in (r.get("ratio_ci_covered") or {}).items():
                cov[k].append(x)
        if cov:
            e["ci95_coverage"] = {k: float(np.mean(x)) for k, x in cov.items()}
        pe = [r["pose_abs_err_deg"] for r in rs if r.get("pose_abs_err_deg")]
        if pe:
            e["pose_abs_err_deg_median"] = {k: float(np.median([x[k] for x in pe if k in x])) for k in pe[0]}
        out[exp] = e
    return out


def acceptance(raw_rows, new_rows, key="ratio_abs_err_pct_landmarks", new_key="ratio_abs_err_pct_frontal"):
    """Per experiment and ratio: paired comparison of absolute errors, raw baseline vs corrected output."""
    from scipy.stats import wilcoxon
    raw = {r["item_id"]: r for r in raw_rows}
    by = defaultdict(lambda: defaultdict(lambda: ([], [])))
    for r in new_rows:
        b = raw.get(r["item_id"])
        if not b or not r.get(new_key) or not b.get(key):
            continue
        for k in r[new_key]:
            if k in b[key]:
                by[r["experiment"]][k][0].append(b[key][k]); by[r["experiment"]][k][1].append(r[new_key][k])
    res = {}
    for exp, d in by.items():
        res[exp] = {}
        for k, (a, c) in d.items():
            a, c = np.array(a), np.array(c)
            if len(a) < 6:
                continue
            p = float(wilcoxon(a, c).pvalue) if np.any(a != c) else 1.0
            med_ok = np.median(c) < np.median(a)
            tail_ok = np.percentile(c, 90) <= 1.05 * np.percentile(a, 90)
            res[exp][k] = {"n": int(len(a)), "median_raw": float(np.median(a)), "median_new": float(np.median(c)),
                           "p90_raw": float(np.percentile(a, 90)), "p90_new": float(np.percentile(c, 90)),
                           "wilcoxon_p": p, "accepted": bool(med_ok and tail_ok and p < 0.05)}
    return res


def baseline_rows(split):
    """Raw-MediaPipe baseline in the evaluate() row format (ratio errors from raw 2D landmarks)."""
    rows = []
    for line in (OUT_DIR / "baseline" / f"per_item_{split}.jsonl").read_text().splitlines():
        b = json.loads(line)
        r = {"item_id": b["item_id"], "experiment": b["experiment"]}
        if b.get("drift_raw_pct"):
            r["ratio_abs_err_pct_landmarks"] = {k: abs(v) for k, v in b["drift_raw_pct"].items()}
        rows.append(r)
    return rows


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", default="dev")
    ap.add_argument("--pred", required=True)
    ap.add_argument("--out")
    ap.add_argument("--baseline", action="store_true")
    a = ap.parse_args(argv)
    rows = evaluate(a.split, a.pred)
    res = {"split": a.split, "summary": summarize(rows)}
    if a.baseline:
        res["acceptance_vs_raw"] = acceptance(baseline_rows(a.split), rows)
    s = json.dumps(res, indent=1)
    if a.out:
        Path(a.out).write_text(s)
    print(s[:4000])


if __name__ == "__main__":
    main()
