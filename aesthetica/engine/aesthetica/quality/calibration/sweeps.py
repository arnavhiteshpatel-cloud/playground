"""Controlled synthetic sweeps for calibrating / validating quality detectors.

Run:  python -m aesthetica.quality.calibration.sweeps [exp ...]     (default: all)
Outputs: validation/out/quality_dev/calib/<exp>.csv, <exp>.png and summary.json (git-ignored).
All inputs are synthetic (harness renders of a CC-BY head scan; GAN / text-to-image dev faces).
"""
from __future__ import annotations
import csv
import json
import sys
import time
from pathlib import Path

import cv2
import numpy as np

from aesthetica.types import ImageInput
from aesthetica.quality.common import Context, config
from aesthetica.quality import sharpness as SH, noise as NZ, compression as CP, exposure as EX
from aesthetica.quality import lighting as LG, occlusion as OC, integrity as IN, expression as EP
from aesthetica.segment import segment
from . import harness as H
from . import devdetect
from .sources import load_sources, OUT, RENDERS

CAL = OUT / "calib"
COLORS = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17"]


def _ctx(rgb, face, masks=None, exif=None, pose=None):
    return Context(ImageInput("cal", "image", "", rgb, exif or {}), face, pose, masks, config())


def _save_csv(name, rows):
    CAL.mkdir(parents=True, exist_ok=True)
    if not rows:
        return
    keys = list(rows[0].keys())
    for r in rows[1:]:
        for k in r:
            if k not in keys:
                keys.append(k)
    with open(CAL / f"{name}.csv", "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=keys)
        w.writeheader()
        for r in rows:
            w.writerow({k: (round(v, 5) if isinstance(v, float) else v) for k, v in r.items()})


def _plot(name, series: dict, xlabel, ylabel, title, logx=False, hline=None):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots(figsize=(6.4, 4.2), dpi=110)
    for i, (lab, (x, y)) in enumerate(series.items()):
        ax.plot(x, y, "-o", lw=2, ms=4, color=COLORS[i % len(COLORS)], label=lab)
    if hline is not None:
        ax.axhline(hline, color="#9c9c9c", lw=1, ls="--")
    if logx:
        ax.set_xscale("log")
    ax.set_xlabel(xlabel)
    ax.set_ylabel(ylabel)
    ax.set_title(title, fontsize=10)
    ax.grid(alpha=0.25)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    if len(series) >= 2:
        ax.legend(fontsize=8, frameon=False)
    fig.tight_layout()
    fig.savefig(CAL / f"{name}.png")
    plt.close(fig)


def _spearman(x, y):
    from scipy.stats import spearmanr
    return float(spearmanr(x, y).correlation)


# --------------------------------------------------------------------------------------------- blur
def exp_blur(sources):
    rows = []
    levels = [0, 0.25, 0.5, 0.75, 1.0, 1.5, 2.0, 3.0, 4.0]
    for s in sources:
        ctx0 = _ctx(s.rgb, s.face)
        iod = ctx0.iod
        for lv in levels:
            sn = lv * iod / 100.0
            b = s.rgb if lv == 0 else cv2.GaussianBlur(s.rgb, (0, 0), sn)
            if s.kind == "harness" and lv > 0:
                b = np.clip(b + np.random.default_rng(int(lv * 100)).normal(0, 1.0, b.shape), 0, 255).astype(np.uint8)
            r = SH.assess_sharpness(_ctx(b, s.face))
            v = r.values
            rows.append({"source": s.name, "iod": iod, "applied_sigma_canon": lv, "sigma_canon": v["sigma_canon_px"],
                         "lapvar": v.get("laplacian_var_norm"), "tenengrad": v.get("tenengrad_norm"),
                         "hf_ratio": v.get("hf_mid_energy_ratio"), "fine_sigma": v["fine_sigma_px"],
                         "anisotropy": v["anisotropy"], "issue": ";".join(i.id + ":" + i.severity for i in r.issues)})
    _save_csv("blur", rows)
    # monotonicity + accuracy
    summ = {"n_sources": len(sources), "levels": levels, "spearman": {}, "abs_err_canon_px": {}}
    for m in ("sigma_canon", "lapvar", "tenengrad", "hf_ratio"):
        rhos = []
        for s in sources:
            rr = [r for r in rows if r["source"] == s.name]
            rhos.append(_spearman([r["applied_sigma_canon"] for r in rr], [r[m] for r in rr]))
        summ["spearman"][m] = {"median": float(np.median(rhos)), "min" if m == "sigma_canon" else "max":
                               float(np.min(rhos) if m == "sigma_canon" else np.max(rhos))}
    errs = []
    for s in sources:
        rr = [r for r in rows if r["source"] == s.name]
        s0 = rr[0]["sigma_canon"]
        for r in rr[1:]:
            gt = np.sqrt(s0 ** 2 + r["applied_sigma_canon"] ** 2)
            errs.append((r["applied_sigma_canon"], r["sigma_canon"] - gt))
    errs = np.array(errs)
    for lv in levels[1:]:
        e = errs[errs[:, 0] == lv, 1]
        summ["abs_err_canon_px"][str(lv)] = {"median_signed": float(np.median(e)), "mae": float(np.mean(np.abs(e)))}
    base = [r["sigma_canon"] for r in rows if r["applied_sigma_canon"] == 0]
    summ["sharp_sigma_canon"] = {"min": float(np.min(base)), "median": float(np.median(base)), "max": float(np.max(base))}
    series = {}
    for i, s in enumerate(sources[:6]):
        rr = [r for r in rows if r["source"] == s.name]
        series[s.name] = ([r["applied_sigma_canon"] for r in rr], [r["sigma_canon"] for r in rr])
    _plot("blur", series, "applied Gaussian blur (SD, px at 100 px IPD)", "estimated edge-width SD (canonical px)",
          "Blur estimate vs applied blur (first 6 sources)")
    return summ


def exp_motion(sources):
    rows = []
    for s in sources[:8]:
        iod = _ctx(s.rgb, s.face).iod
        for ln in (3, 5, 8, 12):
            for ang in (0, 30, 60, 90, 135):
                Ln = ln * iod / 100.0
                k = int(np.ceil(Ln)) | 1
                K = np.zeros((k + 2, k + 2), np.float32)
                c = (k + 1) / 2
                for t in np.linspace(-Ln / 2, Ln / 2, 4 * k + 1):
                    x, y = c + t * np.cos(np.radians(ang)), c + t * np.sin(np.radians(ang))
                    x0, y0 = int(np.floor(x)), int(np.floor(y))
                    fx, fy = x - x0, y - y0
                    for dx, dy, w in ((0, 0, (1 - fx) * (1 - fy)), (1, 0, fx * (1 - fy)), (0, 1, (1 - fx) * fy), (1, 1, fx * fy)):
                        if 0 <= y0 + dy < K.shape[0] and 0 <= x0 + dx < K.shape[1]:
                            K[y0 + dy, x0 + dx] += w
                K /= K.sum()
                b = cv2.filter2D(s.rgb, -1, K, borderType=cv2.BORDER_REFLECT)
                r = SH.assess_sharpness(_ctx(b, s.face))
                v = r.values
                # Gaussian of matched SD (box of length L has SD L/sqrt(12)) as a defocus control
                g = cv2.GaussianBlur(s.rgb, (0, 0), max(Ln / np.sqrt(12), 0.3))
                vg = SH.assess_sharpness(_ctx(g, s.face)).values
                d = abs(((v["motion_direction_deg"] - ang) + 90) % 180 - 90) if np.isfinite(v["motion_direction_deg"]) else np.nan
                rows.append({"source": s.name, "length_canon": ln, "angle": ang, "anisotropy": v["anisotropy"],
                             "dir_est": v["motion_direction_deg"], "dir_err": d, "sigma_canon": v["sigma_canon_px"],
                             "gauss_anisotropy": vg["anisotropy"], "motion_issue": any(i.type == "integrity.motion_blur" for i in r.issues)})
    _save_csv("motion", rows)
    summ = {}
    for ln in (3, 5, 8, 12):
        rr = [r for r in rows if r["length_canon"] == ln]
        summ[str(ln)] = {"median_dir_err_deg": float(np.nanmedian([r["dir_err"] for r in rr])),
                         "median_anisotropy": float(np.median([r["anisotropy"] for r in rr])),
                         "median_gauss_anisotropy": float(np.median([r["gauss_anisotropy"] for r in rr])),
                         "motion_flag_rate": float(np.mean([r["motion_issue"] for r in rr]))}
    thr = config()["sharpness"]["motion_anisotropy"]
    summ["gauss_false_motion_rate_at_thr"] = float(np.mean([r["gauss_anisotropy"] >= thr for r in rows]))
    _plot("motion", {"motion blur": ([4, 5, 8, 12], [summ[str(l)]["median_anisotropy"] for l in (3, 5, 8, 12)]),
                     "matched Gaussian": ([4, 5, 8, 12], [summ[str(l)]["median_gauss_anisotropy"] for l in (3, 5, 8, 12)])},
          "blur length (canonical px)", "median anisotropy", "Motion vs defocus anisotropy", hline=thr)
    return summ


# --------------------------------------------------------------------------- resolution & landmarks
def exp_resolution(sources):
    rows = []
    targets = [16, 22, 30, 40, 55, 75, 100, 140]
    blurs = [0.0, 1.0, 2.0, 3.0]
    for s in sources:
        ctx0 = _ctx(s.rgb, s.face)
        iod0 = ctx0.iod
        ref = s.face.landmarks[:468, :2]
        for bl in blurs:
            base = s.rgb if bl == 0 else cv2.GaussianBlur(s.rgb, (0, 0), bl * iod0 / 100.0)
            for t in targets:
                if t > iod0 * 0.98:
                    continue
                k = t / iod0
                small = cv2.resize(base, (max(8, int(round(s.rgb.shape[1] * k))), max(8, int(round(s.rgb.shape[0] * k)))),
                                   interpolation=cv2.INTER_AREA)
                fs = devdetect.detect(small)
                if not fs:
                    rows.append({"source": s.name, "iod_target": t, "blur_canon": bl, "detected": False})
                    continue
                f = fs[0]
                L = f.landmarks[:468, :2] / k
                d = np.linalg.norm(L - ref, axis=1)
                rms = float(np.sqrt(np.mean(d ** 2)) / iod0 * 100)
                v = SH.assess_sharpness(_ctx(small, f)).values
                rows.append({"source": s.name, "iod_target": t, "blur_canon": bl, "detected": True,
                             "rms_iod_pct": rms, "sigma_canon": v["sigma_canon_px"]})
    _save_csv("resolution_landmarks", rows)
    summ = {"iod_px": targets, "blur_canon": blurs, "rms_pct_median": [], "detect_rate": [], "sigma_floor": []}
    for t in targets:
        row, dr = [], []
        for bl in blurs:
            rr = [r for r in rows if r["iod_target"] == t and r["blur_canon"] == bl]
            dr.append(float(np.mean([r["detected"] for r in rr])) if rr else float("nan"))
            vals = [r["rms_iod_pct"] for r in rr if r.get("detected")]
            row.append(float(np.median(vals)) if vals else float("nan"))
        summ["rms_pct_median"].append(row)
        summ["detect_rate"].append(dr)
        fl = [r["sigma_canon"] for r in rows if r["iod_target"] == t and r["blur_canon"] == 0 and r.get("detected")]
        summ["sigma_floor"].append(float(np.median(fl)) if fl else float("nan"))
    _plot("resolution_landmarks", {f"blur {b:g}": (targets, [summ["rms_pct_median"][i][j] for i in range(len(targets))])
                                   for j, b in enumerate(blurs)},
          "inter-pupillary distance (px)", "landmark RMS displacement (% IPD)",
          "Landmark displacement vs face size and blur (median over sources)", logx=True)
    return summ


# ------------------------------------------------------------------------------------------ jpeg
def exp_jpeg(sources):
    rows = []
    qs = [5, 10, 15, 20, 30, 40, 50, 60, 70, 80, 90, 95]
    hs = [s for s in sources if s.kind == "harness"]
    # extra lossless harness renders (different light) for more variety
    extra = sorted(RENDERS.glob("cal_a*_y0.png"))[:6]
    imgs = [(s.name, s.rgb, s.face) for s in hs]
    for p in extra:
        rgb = np.clip(H.load_rgb(p) + np.random.default_rng(0).normal(0, 1.0, (2048, 2048, 3)), 0, 255).astype(np.uint8)
        fs = devdetect.detect(rgb)
        if fs:
            imgs.append((p.stem, rgb, fs[0]))
    for name, rgb, face in imgs:
        for q in [None] + qs:
            if q is None:
                b = rgb
            else:
                ok, enc = cv2.imencode(".jpg", cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, q])
                b = cv2.cvtColor(cv2.imdecode(enc, 1), cv2.COLOR_BGR2RGB)
            ctx = _ctx(b, face, exif={"file_format": "png"})
            x0, y0, x1, y1 = ctx.box
            x0, y0 = x0 - x0 % 8, y0 - y0 % 8
            g = CP.luma(b) * 255
            bf = CP.blockiness(g[y0:y1, x0:x1])
            bi = CP.blockiness(g)
            rows.append({"image": name, "quality": q if q is not None else 101, "ratio_face": bf["ratio"],
                         "ratio_image": bi["ratio"], "phase": f'{bi["x"]["phase"]},{bi["y"]["phase"]}'})
    _save_csv("jpeg", rows)
    table = []
    for q in qs + [101]:
        rr = [r["ratio_face"] for r in rows if r["quality"] == q]
        table.append([q, float(np.median(rr))])
    unc = [r["ratio_image"] for r in rows if r["quality"] == 101]
    det = {}
    thr = config()["compression"]["grid_ratio_detect"]
    for q in qs:
        det[str(q)] = float(np.mean([r["ratio_image"] >= thr for r in rows if r["quality"] == q]))
    summ = {"table_quality_vs_median_face_ratio": table, "uncompressed_ratio_max": float(np.max(unc)),
            "detect_rate_at_threshold": det, "threshold": thr, "n_images": len(imgs)}
    _plot("jpeg", {"face box": ([t[0] for t in table[:-1]], [t[1] for t in table[:-1]])}, "JPEG quality (libjpeg)",
          "8x8 blockiness ratio (median)", "Blockiness vs JPEG quality (lossless harness renders)", hline=thr)
    return summ


# ------------------------------------------------------------------------------------------ noise
def exp_noise(sources_clean):
    rows = []
    levels = [0, 1, 2, 3, 5, 8, 12, 16]
    for s in sources_clean:
        for lv in levels:
            b = s.rgb if lv == 0 else np.clip(s.rgb + np.random.default_rng(lv).normal(0, lv, s.rgb.shape), 0, 255).astype(np.uint8)
            v = NZ.assess_noise(_ctx(b, s.face)).values
            rows.append({"source": s.name, "kind": s.kind, "added_sd": lv, "est_sd": v["noise_sd_luma"],
                         "grid_scale": v.get("grid_scale"), "est_native_equiv": v.get("noise_sd_native_equiv")})
    _save_csv("noise", rows)
    summ = {}
    errs = []
    for s in sources_clean:
        rr = [r for r in rows if r["source"] == s.name]
        base = rr[0]["est_sd"]
        for r in rr[1:]:
            # added RGB noise of SD n per channel -> luma noise SD = n*sqrt(.2126^2+.7152^2+.0722^2) = 0.7535 n
            # then area-downsampling by grid_scale g reduces white-noise SD by ~g
            g = r["grid_scale"] or 1.0
            gt = np.sqrt(base ** 2 + (0.7535 * r["added_sd"] * g) ** 2)
            errs.append((r["added_sd"], r["est_sd"] / gt - 1))
    errs = np.array(errs)
    for lv in levels[1:]:
        e = errs[errs[:, 0] == lv, 1]
        summ[str(lv)] = {"median_rel_err": float(np.median(e)), "mad_rel_err": float(np.median(np.abs(e)))}
    summ["spearman_min"] = float(min(_spearman([r["added_sd"] for r in rows if r["source"] == s.name],
                                               [r["est_sd"] for r in rows if r["source"] == s.name]) for s in sources_clean))
    _plot("noise", {s.name: ([r["added_sd"] for r in rows if r["source"] == s.name],
                             [r["est_sd"] for r in rows if r["source"] == s.name]) for s in sources_clean[:6]},
          "added Gaussian noise SD (8-bit, per channel)", "estimated luma noise SD on analysis grid",
          "Noise estimate vs added noise")
    return summ


# ------------------------------------------------------------------------------------------ upscale
def exp_upscale(sources):
    rows = []
    cfg = config()["compression"]
    for s in sources:
        variants = {"original": s.rgb,
                    "blurred_neg": cv2.GaussianBlur(s.rgb, (0, 0), 1.5),
                    "jpeg85_neg": cv2.cvtColor(cv2.imdecode(cv2.imencode(".jpg", cv2.cvtColor(s.rgb, cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, 85])[1], 1), cv2.COLOR_BGR2RGB)}
        H0, W0 = s.rgb.shape[:2]
        for k in (1.5, 2.0, 3.0, 4.0):
            small = cv2.resize(s.rgb, (int(W0 / k), int(H0 / k)), interpolation=cv2.INTER_AREA)
            for interp, nm in ((cv2.INTER_CUBIC, "cubic"), (cv2.INTER_LINEAR, "linear")):
                up = cv2.resize(small, (W0, H0), interpolation=interp)
                variants[f"up{k}_{nm}"] = up
                if nm == "cubic":
                    enc = cv2.imencode(".jpg", cv2.cvtColor(up, cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, 90])[1]
                    variants[f"up{k}_cubic_jpeg90"] = cv2.cvtColor(cv2.imdecode(enc, 1), cv2.COLOR_BGR2RGB)
        for vn, im in variants.items():
            r = CP.assess_compression(_ctx(im, s.face, exif={"file_format": "jpeg", "make": "x"}))
            rows.append({"source": s.name, "variant": vn, "positive": vn.startswith("up"),
                         "hi_mid": r.values["spectrum"]["hi_mid_ratio"], "per_z": r.values["interpolation"]["peak_z"],
                         "per_f": r.values["interpolation"]["peak_freq"],
                         "flag": any(i.id == "integrity.upscaled" for i in r.issues)})
    _save_csv("upscale", rows)
    pos = [r for r in rows if r["positive"]]
    neg = [r for r in rows if not r["positive"]]
    summ = {"tpr": float(np.mean([r["flag"] for r in pos])), "fpr": float(np.mean([r["flag"] for r in neg])),
            "tpr_by_factor": {}, "fpr_by_variant": {}}
    for k in ("1.5", "2.0", "3.0", "4.0"):
        rr = [r for r in pos if r["variant"].startswith(f"up{k}_")]
        summ["tpr_by_factor"][k] = float(np.mean([r["flag"] for r in rr]))
    for vn in ("original", "blurred_neg", "jpeg85_neg"):
        summ["fpr_by_variant"][vn] = float(np.mean([r["flag"] for r in neg if r["variant"] == vn]))
    return summ


# ------------------------------------------------------------------------------------------ exposure
def exp_exposure(sources):
    rows = []
    for s in sources:
        masks = segment(s.rgb, s.face)
        lin = (s.rgb.astype(np.float32) / 255.0)
        lin = np.where(lin <= 0.04045, lin / 12.92, ((lin + 0.055) / 1.055) ** 2.4)
        for st in (-3, -2, -1.5, -1, 0, 0.5, 1, 1.5, 2):
            l2 = np.clip(lin * 2.0 ** st, 0, 1)
            enc = np.where(l2 <= 0.0031308, 12.92 * l2, 1.055 * l2 ** (1 / 2.4) - 0.055)
            im = (enc * 255 + 0.5).astype(np.uint8)
            r = EX.assess_exposure(_ctx(im, s.face, masks))
            v = r.values
            rows.append({"source": s.name, "stops": st, "skin_L": v.get("skin_L_median"), "clip_hi": v.get("skin_clip_high_frac"),
                         "clip_lo": v.get("skin_clip_low_frac"), "image_p99_Y": v.get("image_p99_Y"),
                         "issues": ";".join(i.id for i in r.issues)})
    _save_csv("exposure", rows)
    summ = {}
    for st in (-3, -2, -1.5, -1, 0, 0.5, 1, 1.5, 2):
        rr = [r for r in rows if r["stops"] == st]
        ids = [r["issues"] for r in rr]
        summ[str(st)] = {"any_exposure_issue_rate": float(np.mean([bool(x) and any(k in x for k in ("exposure.", "light.backlit")) for x in ids])),
                         "underexposed_rate": float(np.mean(["exposure.underexposed" in x or "shadow_clipping" in x for x in ids])),
                         "over_rate": float(np.mean(["highlight_clipping" in x or "overexposed" in x for x in ids])),
                         "median_skin_L": float(np.median([r["skin_L"] for r in rr]))}
    return summ


def exp_backlight(sources):
    """Harness renders composited over backgrounds of increasing brightness."""
    rows = []
    from .sources import harness_views
    for vw in harness_views():
        p = RENDERS / f"{vw['name']}.png"
        for bgv in (60, 120, 180, 230, 255):
            rgb = H.load_rgb(p, background=(bgv, bgv, bgv))
            fs = devdetect.detect(rgb)
            if not fs:
                continue
            masks = segment(rgb, fs[0])
            r = EX.assess_exposure(_ctx(rgb, fs[0], masks))
            rows.append({"view": vw["name"], "bg": bgv, "backlight_stops": r.values.get("backlight_ratio_stops"),
                         "flag": any(i.id == "light.backlit" for i in r.issues)})
    _save_csv("backlight", rows)
    return {str(b): {"median_stops": float(np.median([r["backlight_stops"] for r in rows if r["bg"] == b])),
                     "flag_rate": float(np.mean([r["flag"] for r in rows if r["bg"] == b]))} for b in (60, 120, 180, 230, 255)}


# ------------------------------------------------------------------------------------------ lighting
def lighting_views():
    vs = []
    for az in range(-75, 76, 15):
        for el in (-30, -15, 0, 15, 30, 45, 60):
            vs.append(dict(name=f"lt_a{az}_e{el}_y0", W=1024, H=1024, f35=85, dist=1.0, yaw=0, pitch=0, roll=0,
                           light=H.light_from_angles(az, el), keyI=2.0, ambI=0.6, _az=az, _el=el, _yaw=0, _amb=0.6))
    for yaw in (-25, 25):
        for az in (-60, -30, 0, 30, 60):
            for el in (0, 30):
                vs.append(dict(name=f"lt_a{az}_e{el}_y{yaw}", W=1024, H=1024, f35=85, dist=1.0, yaw=yaw, pitch=0, roll=0,
                               light=H.light_from_angles(az, el), keyI=2.0, ambI=0.6, _az=az, _el=el, _yaw=yaw, _amb=0.6))
    for amb in (0.2, 0.4, 1.0, 1.6):
        for az, el in ((45, 30), (-60, 15), (0, 45)):
            vs.append(dict(name=f"lt_a{az}_e{el}_y0_amb{amb}", W=1024, H=1024, f35=85, dist=1.0, yaw=0, pitch=0, roll=0,
                           light=H.light_from_angles(az, el), keyI=2.0, ambI=amb, _az=az, _el=el, _yaw=0, _amb=amb))
    # soft light: large shadow radius + fill light
    for az, el in ((45, 30), (-60, 15)):
        vs.append(dict(name=f"lt_a{az}_e{el}_y0_soft", W=1024, H=1024, f35=85, dist=1.0, yaw=0, pitch=0, roll=0,
                       light=H.light_from_angles(az, el), keyI=1.4, ambI=0.6, fillI=0.9, fillLight=H.light_from_angles(-az, 10),
                       shadowRadius=8, _az=az, _el=el, _yaw=0, _amb=0.6, _soft=True))
    return vs


def exp_lighting(_sources=None):
    vs = lighting_views()
    H.render([{k: v for k, v in x.items() if not k.startswith("_")} for x in vs], RENDERS)
    rows = []
    for vw in vs:
        rgb = H.load_rgb(RENDERS / f"{vw['name']}.png")
        fs = devdetect.detect(rgb)
        if not fs:
            rows.append({"view": vw["name"], "detected": False})
            continue
        masks = segment(rgb, fs[0])
        r = LG.assess_lighting(_ctx(rgb, fs[0], masks))
        v = r.values
        gt = np.array(H.light_from_angles(vw["_az"], vw["_el"]))
        l = np.array(v["light_dir_cam"])
        l1 = np.array(v["sh1_dir_cam"])
        rows.append({"view": vw["name"], "detected": True, "az": vw["_az"], "el": vw["_el"], "yaw": vw["_yaw"], "amb": vw["_amb"],
                     "soft": vw.get("_soft", False), "est_az": v["azimuth_deg"], "est_el": v["elevation_deg"],
                     "err_deg": float(np.degrees(np.arccos(np.clip(l @ gt, -1, 1)))),
                     "err_sh1_deg": float(np.degrees(np.arccos(np.clip(l1 @ gt, -1, 1)))),
                     "lr_stops": v.get("lr_asymmetry_stops"), "tb_stops": v.get("tb_asymmetry_stops"),
                     "contrast": v["shading_contrast_stops"], "dir_frac": v["directional_fraction"], "r2": v["fit_r2"],
                     "under_eye": v.get("under_eye_vs_cheek_stops"), "issues": ";".join(i.id for i in r.issues)})
    _save_csv("lighting", rows)
    ok = [r for r in rows if r.get("detected")]
    main = [r for r in ok if r["amb"] == 0.6 and not r["soft"]]
    e = np.array([r["err_deg"] for r in main])
    e1 = np.array([r["err_sh1_deg"] for r in main])
    summ = {"n_views": len(rows), "n_detected": len(ok),
            "clamped_cosine": {"median": float(np.median(e)), "mean": float(np.mean(e)), "p90": float(np.percentile(e, 90)), "max": float(e.max())},
            "sh1_linear": {"median": float(np.median(e1)), "mean": float(np.mean(e1)), "p90": float(np.percentile(e1, 90))},
            "by_elevation": {}, "by_yaw": {}, "azimuth_bias": {}}
    for el in (-30, -15, 0, 15, 30, 45, 60):
        ee = [r["err_deg"] for r in main if r["el"] == el and r["yaw"] == 0]
        summ["by_elevation"][str(el)] = {"median": float(np.median(ee)), "est_el_median": float(np.median([r["est_el"] for r in main if r["el"] == el and r["yaw"] == 0]))}
    for yaw in (-25, 0, 25):
        ee = [r["err_deg"] for r in main if r["yaw"] == yaw]
        summ["by_yaw"][str(yaw)] = float(np.median(ee))
    fr = [r for r in main if r["yaw"] == 0]
    summ["lr_vs_azimuth_spearman"] = _spearman([r["az"] for r in fr], [r["lr_stops"] for r in fr])
    summ["est_vs_true_azimuth_slope"] = float(np.polyfit([r["az"] for r in fr], [r["est_az"] for r in fr], 1)[0])
    summ["est_vs_true_elevation_slope"] = float(np.polyfit([r["el"] for r in fr], [r["est_el"] for r in fr], 1)[0])
    amb = {}
    for a in (0.2, 0.4, 0.6, 1.0, 1.6):
        rr = [r for r in ok if r["amb"] == a and r["az"] == 45 and r["el"] == 30 and not r["soft"]]
        if rr:
            amb[str(a)] = {"contrast": rr[0]["contrast"], "dir_frac": rr[0]["dir_frac"], "issues": rr[0]["issues"]}
    summ["ambient_sweep_a45_e30"] = amb
    summ["soft"] = {r["view"]: {"contrast": r["contrast"], "dir_frac": r["dir_frac"], "issues": r["issues"], "err": r["err_deg"]}
                    for r in ok if r["soft"]}
    els = sorted(set(r["el"] for r in fr))
    _plot("lighting", {"clamped-cosine fit": (els, [summ["by_elevation"][str(x)]["median"] for x in els]),
                       "first-order SH": (els, [float(np.median([r["err_sh1_deg"] for r in fr if r["el"] == x])) for x in els])},
          "true light elevation (deg)", "median angular error (deg)", "Light-direction error on harness renders (yaw 0)")
    return summ


# ------------------------------------------------------------------------------------------ occluders
def _paste(rgb, mask, patch):
    m = mask[..., None].astype(np.float32)
    return np.clip(rgb * (1 - m) + patch * m, 0, 255).astype(np.uint8)


def exp_occluders(sources):
    rng = np.random.default_rng(7)
    rows = []
    # hair texture donor: a dev image with clear dark hair
    donor = None
    for s in sources:
        if s.kind == "dev":
            m = segment(s.rgb, s.face)
            hp = m["hair"]
            ys, xs = np.nonzero(hp > 0.9)
            if len(ys) > 5000:
                y0, x0 = ys.min(), xs.min()
                donor = (s.rgb, hp)
                break
    sel = [x for x in sources if x.kind == "harness"][:3] + [x for x in sources if x.kind == "dev"][:3]
    for s in sel:
        ctx = _ctx(s.rgb, s.face)
        polys = OC.R.region_polygons(s.face.landmarks)
        H0, W0 = s.rgb.shape[:2]
        for region in ("forehead", "cheek_l", "chin", "eye_r"):
            poly = polys[region][0]
            rm = np.zeros((H0, W0), np.uint8)
            cv2.fillPoly(rm, [np.round(poly).astype(np.int32)], 1)
            ys, xs = np.nonzero(rm)
            if len(ys) < 50:
                continue
            for kind in ("hand", "phone", "fabric", "hair"):
                if kind == "hair" and (donor is None or region not in ("forehead", "eye_r")):
                    continue
                for cov in (0.0, 0.3, 0.6, 0.9):
                    occ = np.zeros((H0, W0), np.float32)
                    if cov > 0:
                        # occluder enters from one side of the region: threshold along a random direction
                        ang = rng.uniform(0, 2 * np.pi) if kind != "hair" else np.pi / 2
                        proj = (xs - xs.mean()) * np.cos(ang) + (ys - ys.mean()) * np.sin(ang)
                        cut = np.quantile(proj, 1 - cov)
                        # extend the occluder beyond the region (real occluders are not region-shaped)
                        yy, xx = np.mgrid[0:H0, 0:W0]
                        pp = (xx - xs.mean()) * np.cos(ang) + (yy - ys.mean()) * np.sin(ang)
                        ext = 0.6 * max(np.ptp(xs), np.ptp(ys))
                        dperp = np.abs(-(xx - xs.mean()) * np.sin(ang) + (yy - ys.mean()) * np.cos(ang))
                        occ = ((pp >= cut) & (pp <= cut + 2.5 * ext) & (dperp <= 1.1 * ext)).astype(np.float32)
                        occ = cv2.GaussianBlur(occ, (0, 0), 1.5)
                    if kind == "hand":
                        lab = cv2.cvtColor(s.rgb, cv2.COLOR_RGB2Lab).reshape(-1, 3)[rm.ravel() > 0].mean(0)
                        col = cv2.cvtColor(np.uint8([[lab + [8, 6, 4]]]), cv2.COLOR_Lab2RGB)[0, 0].astype(np.float32)
                        patch = col + rng.normal(0, 4, (H0, W0, 3))
                        patch *= (0.85 + 0.15 * cv2.GaussianBlur(rng.random((H0, W0)).astype(np.float32), (0, 0), 20)[..., None] * 2)
                    elif kind == "phone":
                        patch = np.full((H0, W0, 3), 25, np.float32) + rng.normal(0, 2, (H0, W0, 3))
                    elif kind == "fabric":
                        yy, xx = np.mgrid[0:H0, 0:W0]
                        stripe = ((xx + yy) // max(4, int(ctx.iod / 12)) % 2).astype(np.float32)
                        patch = np.stack([60 + 120 * stripe, 40 + 30 * stripe, 120 - 60 * stripe], -1) + rng.normal(0, 6, (H0, W0, 3))
                    else:
                        drgb, dh = donor
                        ys2, xs2 = np.nonzero(dh > 0.95)
                        cy, cx = int(np.median(ys2)), int(np.median(xs2))
                        tile = drgb[max(0, cy - 60):cy + 60, max(0, cx - 60):cx + 60]
                        patch = cv2.resize(tile, (W0, H0), interpolation=cv2.INTER_LINEAR).astype(np.float32)
                    im = _paste(s.rgb, occ, patch) if cov > 0 else s.rgb
                    true_cov = float((occ * rm).sum() / rm.sum())
                    masks = segment(im, s.face)
                    r = OC.assess_occlusion(_ctx(im, s.face, masks))
                    ids = [i.id for i in r.issues]
                    hit = any(region in i for i in ids if i.startswith(("occlusion.object", "occlusion.hair", "occlusion.glasses", "occlusion.sunglasses")))
                    fo = r.values.get("foreign_occlusion", {}).get("regions", {}).get(region, {})
                    hc = max(r.values["hair_cov_multiclass"].get(region, 0) or 0, r.values["hair_cov_hairseg"].get(region, 0) or 0)
                    rows.append({"source": s.name, "region": region, "kind": kind, "target_cov": cov, "true_cov": true_cov,
                                 "est_object_cov": fo.get("coverage"), "est_hair_cov": hc, "flag_region": hit,
                                 "issues": ";".join(ids)})
    _save_csv("occluders", rows)
    summ = {}
    for kind in ("hand", "phone", "fabric", "hair"):
        rr = [r for r in rows if r["kind"] == kind]
        if not rr:
            continue
        d = {}
        for cov in (0.0, 0.3, 0.6, 0.9):
            q = [r for r in rr if r["target_cov"] == cov]
            est = [(r["est_hair_cov"] if kind == "hair" else (r["est_object_cov"] or 0)) for r in q]
            d[str(cov)] = {"flag_rate": float(np.mean([r["flag_region"] for r in q])), "n": len(q),
                           "median_true_cov": float(np.median([r["true_cov"] for r in q])),
                           "median_est_cov": float(np.median(est))}
        summ[kind] = d
    return summ


def exp_glasses():
    D = Path(__file__).resolve().parents[4] / "data" / "dev_faces"
    # labels assigned by visual inspection of the images (quality team, 2026-12-02)
    labels = {"quality_sfhq_t2i/sfhq_t2i_FLUX1_dev_image_0002261.jpg": "glasses",
              "quality_sfhq_t2i/sfhq_t2i_FLUX1_dev_image_0005828.jpg": "glasses",
              "quality_sfhq_t2i/sfhq_t2i_FLUX1_dev_image_0006866.jpg": "glasses",
              "quality_sfhq_t2i/sfhq_t2i_FLUX1_dev_image_0000879.jpg": "glasses",
              "quality_sfhq_t2i/sfhq_t2i_FLUX1_pro_image_0000039.jpg": "sunglasses",
              "tpdne_8.jpg": "glasses"}
    files = sorted(D.glob("quality_sfhq_t2i/*.jpg")) + sorted(D.glob("tpdne_*.jpg"))
    rows = []
    for p in files:
        rel = str(p.relative_to(D))
        rgb = cv2.cvtColor(cv2.imread(str(p)), cv2.COLOR_BGR2RGB)
        fs = devdetect.detect(rgb)
        if not fs:
            continue
        masks = segment(rgb, fs[0])
        r = OC.assess_occlusion(_ctx(rgb, fs[0], masks))
        g = r.values["glasses"]
        rows.append({"file": rel, "label": labels.get(rel, "none"), "pred": g["state"], "detection": g["detection"],
                     "other_cov": g["other_class_coverage"], "bridge": g["bridge_edge_ratio"], "rim": g["rim_edge_ratio"],
                     "eye_dark": g["eye_vs_skin_darkness_L"]})
    _save_csv("glasses", rows)
    pos = [r for r in rows if r["label"] != "none"]
    neg = [r for r in rows if r["label"] == "none"]
    return {"n_pos": len(pos), "n_neg": len(neg), "tp": sum(r["pred"] != "none" for r in pos),
            "fp": sum(r["pred"] != "none" for r in neg),
            "sunglasses_correct": sum(r["pred"] == "sunglasses" for r in pos if r["label"] == "sunglasses"),
            "errors": [(r["file"], r["label"], r["pred"]) for r in rows if (r["label"] == "none") != (r["pred"] == "none")]}


# ------------------------------------------------------------------------------------------ retouch
def exp_retouch(sources_clean):
    rows = []
    rng = np.random.default_rng(3)
    import copy
    for s in [x for x in sources_clean if x.kind == "harness"] + [x for x in sources_clean if x.kind == "dev"][:6]:
        # memory: resample large sources so that IPD ~ 220 px (still above the smoothing detector's 150 px minimum)
        iod0 = _ctx(s.rgb, s.face).iod
        if iod0 > 240:
            k = 220.0 / iod0
            s = copy.copy(s)
            s.rgb = cv2.resize(s.rgb, (int(s.rgb.shape[1] * k), int(s.rgb.shape[0] * k)), interpolation=cv2.INTER_AREA)
            s.face = devdetect.detect(s.rgb)[0]
        masks0 = segment(s.rgb, s.face)
        iod = _ctx(s.rgb, s.face).iod
        base = s.rgb.astype(np.float32)
        if s.kind == "harness":
            base = base + rng.normal(0, 2.5, base.shape)   # camera-like noise everywhere
        # beauty filters smooth skin but keep feature edges: skin mask minus dilated eyes/brows/lips
        feat = np.maximum.reduce([masks0[k] for k in ("eyes", "brows", "lips", "mouth_aperture")]) > 0.3
        k = max(3, int(0.08 * iod)) | 1
        feat = cv2.dilate(feat.astype(np.uint8), np.ones((k, k), np.uint8)) > 0
        skin = ((masks0["face_skin"] > 0.5) & ~feat).astype(np.float32)
        skin = cv2.GaussianBlur(skin, (0, 0), 3)
        for mode in ("none", "skin_only", "global_denoise"):
            for strength in ((0.0,) if mode == "none" else (0.35, 0.7, 1.0)):
                im = base.copy()
                if mode != "none":
                    sm = cv2.bilateralFilter(np.clip(base, 0, 255).astype(np.uint8), d=0, sigmaColor=18,
                                             sigmaSpace=max(2.0, 0.04 * iod)).astype(np.float32)
                    sm = cv2.GaussianBlur(sm, (0, 0), max(0.8, 0.01 * iod))
                    w = (skin if mode == "skin_only" else np.ones_like(skin))[..., None] * strength
                    im = im * (1 - w) + sm * w
                im = np.clip(im, 0, 255).astype(np.uint8)
                enc = cv2.imencode(".jpg", cv2.cvtColor(im, cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, 92])[1]
                im = cv2.cvtColor(cv2.imdecode(enc, 1), cv2.COLOR_BGR2RGB)
                ctx = _ctx(im, s.face, masks0)
                sv = SH.assess_sharpness(ctx).values
                r = IN.assess_integrity(ctx, sv)
                v = r.values
                rows.append({"source": s.name, "kind": s.kind, "mode": mode, "strength": strength,
                             "skin_sd": v.get("skin_texture_sd"), "nonskin_sd": v.get("nonskin_texture_sd"),
                             "ratio_nonskin": v.get("skin_to_nonskin_ratio"), "ratio_brow": v.get("skin_to_brow_ratio"),
                             "rel": v.get("skin_texture_rel"),
                             "flag": any(i.id == "integrity.skin_smoothing" for i in r.issues)})
    _save_csv("retouch", rows)
    summ = {}
    for kind in ("harness", "dev"):
        for mode in ("none", "skin_only", "global_denoise"):
            for st in (0.0, 0.35, 0.7, 1.0):
                rr = [r for r in rows if r["kind"] == kind and r["mode"] == mode and r["strength"] == st]
                if rr:
                    summ[f"{kind}/{mode}/{st}"] = {"flag_rate": float(np.mean([r["flag"] for r in rr])), "n": len(rr),
                                                   "median_ratio_nonskin": float(np.nanmedian([r["ratio_nonskin"] if r["ratio_nonskin"] is not None else np.nan for r in rr]))}
    return summ


# ------------------------------------------------------------------------------------------ warp
def _line_background(H0, W0, rng):
    bg = np.full((H0, W0, 3), 175, np.float32)
    for _ in range(14):
        if rng.random() < 0.5:
            x = rng.integers(0, W0)
            bg[:, max(0, x - 2):x + 2] = rng.uniform(40, 110)
        else:
            y = rng.integers(0, H0)
            bg[max(0, y - 2):y + 2, :] = rng.uniform(40, 110)
    bg += rng.normal(0, 1.5, bg.shape)
    return np.clip(bg, 0, 255)


def _radial_warp(img, centre, radius, strength):
    """Liquify-like push towards the centre (face slimming) inside a Gaussian falloff."""
    H0, W0 = img.shape[:2]
    yy, xx = np.mgrid[0:H0, 0:W0].astype(np.float32)
    dx, dy = xx - centre[0], yy - centre[1]
    r = np.sqrt(dx ** 2 + dy ** 2) + 1e-6
    f = strength * np.exp(-(r / radius) ** 2)
    mapx = xx + dx / r * f * radius
    mapy = yy + dy / r * f * radius * 0.3
    return cv2.remap(img, mapx.astype(np.float32), mapy.astype(np.float32), cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)


def exp_warp(_sources=None):
    from .sources import harness_views
    rows = []
    rng = np.random.default_rng(11)
    for vw in harness_views():
        p = RENDERS / f"{vw['name']}.png"
        a = H.load_alpha(p)
        for trial in range(4):
            bg = _line_background(a.shape[0], a.shape[1], rng)
            rgb = H.load_rgb(p, background=bg.astype(np.uint8))
            fs = devdetect.detect(rgb)
            if not fs:
                continue
            f = fs[0]
            P = f.landmarks[:, :2]
            fw = np.linalg.norm(P[234] - P[454])
            for strength in (0.0, 0.03, 0.06, 0.1):
                im = rgb
                if strength > 0:
                    # warp centred on each jaw side (pushes the outline and nearby background inwards)
                    for side in (172, 397):
                        im = _radial_warp(im, P[side], 0.45 * fw, strength if side == 172 else -strength)
                masks = segment(im, f)
                from .warp_experimental import warp_lines
                w = warp_lines(_ctx(im, f, masks))
                rows.append({"view": vw["name"], "trial": trial, "strength": strength, **{k: w.get(k) for k in ("assessable", "n_long_lines", "n_straight", "n_bent", "suspected")}})
    _save_csv("warp", rows)
    return {str(st): {"suspected_rate": float(np.mean([bool(r["suspected"]) for r in rows if r["strength"] == st])),
                      "median_bent": float(np.median([r["n_bent"] or 0 for r in rows if r["strength"] == st])),
                      "n": len([r for r in rows if r["strength"] == st])} for st in (0.0, 0.03, 0.06, 0.1)}


# ------------------------------------------------------------------------------------------ expression
def _dataset_faces(paths, limit=None):
    out = []
    for p in paths[:limit]:
        im = cv2.imread(str(p))
        if im is None:
            continue
        rgb = cv2.cvtColor(im, cv2.COLOR_BGR2RGB)
        fs = devdetect.detect(rgb)
        if fs:
            out.append((p.name, fs[0]))
    return out


def exp_expression():
    """Calibration set: 3DSK (neutral, frontal; CC BY 4.0). Held-out evaluation: London Set neutral vs smiling
    front views (CC BY 4.0). Thresholds were fixed before the London run (see README for the protocol)."""
    root = Path(__file__).resolve().parents[4] / "data"
    cfg = config()["expression"]
    cal = _dataset_faces(sorted((root / "3dsk_face_set/images").glob("*/*.jpg")))
    rows = []
    for name, f in cal:
        out = EP.classify(f.blendshapes, EP.geometry_cues(f.landmarks), cfg)
        rows.append({"set": "3dsk_neutral", "file": name, "state": out["state"], "states": "|".join(out["states"]),
                     **{k: round(v, 4) for k, v in out["scores"].items()},
                     **{k: round(v, 4) for k, v in out["geometry"].items()}})
    neu = _dataset_faces(sorted((root / "face_research_lab_london/images/neutral_front").glob("*.jpg")))
    smi = _dataset_faces(sorted((root / "face_research_lab_london/images/smiling_front").glob("*.jpg")))
    for tag, lst in (("london_neutral", neu), ("london_smiling", smi)):
        for name, f in lst:
            out = EP.classify(f.blendshapes, EP.geometry_cues(f.landmarks), cfg)
            rows.append({"set": tag, "file": name, "state": out["state"], "states": "|".join(out["states"]),
                         **{k: round(v, 4) for k, v in out["scores"].items()},
                         **{k: round(v, 4) for k, v in out["geometry"].items()}})
    _save_csv("expression", rows)
    summ = {"n": {}}
    for tag in ("3dsk_neutral", "london_neutral", "london_smiling"):
        rr = [r for r in rows if r["set"] == tag]
        summ["n"][tag] = len(rr)
        states = {}
        for r in rr:
            for s in (r["states"].split("|") if r["states"] else []):
                states[s] = states.get(s, 0) + 1
        summ[tag] = {"primary_neutral_rate": float(np.mean([r["state"] == "neutral" for r in rr])),
                     "state_rates": {k: v / len(rr) for k, v in sorted(states.items())},
                     "score_p95": {k: float(np.percentile([r[k] for r in rr], 95)) for k in
                                   ("smile", "jaw_open", "pucker", "blink_r", "blink_l", "squint", "brow_up", "brow_down", "smile_asym")}}
    sm = [r for r in rows if r["set"] == "london_smiling"]
    ne = [r for r in rows if r["set"] == "london_neutral"]
    is_smile = lambda r: any(x in (r["states"] or "") for x in ("smile", "broad_smile"))
    summ["london_smile_detection"] = {"sensitivity": float(np.mean([is_smile(r) for r in sm])),
                                      "specificity": float(np.mean([not is_smile(r) for r in ne]))}
    return summ


# ------------------------------------------------------------------------------------------ colour
def exp_colour():
    from .sources import harness_views
    rows = []
    tints = {"neutral": [1, 1, 1], "warm_mild": [1.0, 0.9, 0.75], "warm_strong": [1.0, 0.78, 0.5],
             "cool_mild": [0.8, 0.9, 1.0], "cool_strong": [0.6, 0.8, 1.0], "green": [0.8, 1.0, 0.75], "magenta": [1.0, 0.75, 1.0]}
    vs = []
    for tn, c in tints.items():
        vs.append(dict(name=f"col_{tn}", W=1024, H=1024, f35=85, dist=1.0, yaw=0, pitch=0, roll=0,
                       light=H.light_from_angles(-20, 25), keyI=2.0, ambI=0.6, keyColor=c, ambColor=c))
    H.render(vs, RENDERS)
    for vw, tn in zip(vs, tints):
        rgb = H.load_rgb(RENDERS / f"{vw['name']}.png")
        fs = devdetect.detect(rgb)
        if not fs:
            continue
        masks = segment(rgb, fs[0])
        r = LG.assess_lighting(_ctx(rgb, fs[0], masks))
        v = r.values
        rows.append({"tint": tn, "skin_hue": v.get("skin_hue_deg"), "skin_chroma": v.get("skin_chroma"),
                     "cast_mag": v.get("cast_magnitude"), "method": v.get("cast_method"), "dir": v.get("cast_direction"),
                     "flag": any(i.id == "light.colour_cast" for i in r.issues)})
    _save_csv("colour", rows)
    return {r["tint"]: {k: r[k] for k in ("skin_hue", "skin_chroma", "cast_mag", "dir", "flag")} for r in rows}


EXPERIMENTS = {"blur": exp_blur, "motion": exp_motion, "resolution": exp_resolution, "jpeg": exp_jpeg,
               "noise": exp_noise, "upscale": exp_upscale, "exposure": exp_exposure, "backlight": exp_backlight,
               "lighting": exp_lighting, "occluders": exp_occluders, "glasses": exp_glasses, "retouch": exp_retouch,
               "warp": exp_warp, "expression": exp_expression, "colour": exp_colour}


def main(argv=None):
    argv = argv if argv is not None else sys.argv[1:]
    names = argv or list(EXPERIMENTS)
    CAL.mkdir(parents=True, exist_ok=True)
    summary_path = CAL / "summary.json"
    summary = json.loads(summary_path.read_text()) if summary_path.exists() else {}
    src = None
    src_clean = None
    for n in names:
        t = time.time()
        fn = EXPERIMENTS[n]
        if n in ("noise", "retouch"):
            src_clean = src_clean or load_sources(sensor_noise=0.0)
            out = fn(src_clean)
        elif n in ("glasses", "expression", "colour", "lighting", "warp"):
            out = fn() if n in ("glasses", "expression", "colour") else fn(None)
        else:
            src = src or load_sources()
            out = fn(src)
        summary[n] = {"result": out, "seconds": round(time.time() - t, 1), "run_at": time.strftime("%Y-%m-%d %H:%M")}
        summary_path.write_text(json.dumps(summary, indent=1, default=lambda o: float(o) if isinstance(o, np.floating) else str(o)))
        print(f"[{n}] done in {time.time() - t:.0f}s", flush=True)


if __name__ == "__main__":
    main()
