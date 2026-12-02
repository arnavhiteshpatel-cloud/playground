"""Development evaluation of aesthetica.profile on renders of the CC-BY head scan (DEVELOPMENT identities only).

    python research/profile/tools/eval_renders.py render            # renders -> validation/out/profile_dev/renders
    python research/profile/tools/eval_renders.py run [--tta 5] [--refine edge] [--tag main] [--groups yaw,pitch]
    python research/profile/tools/eval_renders.py summary --tag main

Ground truth: research/profile/tools/profile_gt.py (exact midsagittal section, engine landmark definitions applied
in the scan's Frankfort frame; exact camera projection). Outputs: validation/out/profile_dev/eval_<tag>.jsonl
(per item, git-ignored) and research/profile/results/eval_<tag>_summary.json (aggregates, tracked).
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "engine")); sys.path.insert(0, str(Path(__file__).parent))

import profile_gt as G  # noqa: E402

OUT = ROOT / "validation" / "out" / "profile_dev"
REN = OUT / "renders"
RES = ROOT / "research" / "profile" / "results"
IDS = G.DEV_IDENTITIES
NOMINAL = {"W": 1500, "H": 2000, "f35": 85, "dist": 1.2, "yaw": 90, "pitch": 0, "light": {"az": 35, "el": 25},
           "key_I": 2.0, "amb_I": 0.6, "fill_I": 0.4, "fill_dir": {"az": -40, "el": 10}, "bg": [154, 154, 154]}


def _v(**kw):
    v = dict(NOMINAL)
    v.update(kw)
    return v


def conditions() -> list[dict]:
    C = []
    # yaw sweep (all dev identities, facing right) + mirrored facing for base/id03
    for ident in IDS:
        for yaw in (60, 65, 70, 75, 80, 85, 90, 95, 100, 105, 110):
            C.append({"group": "yaw", "identity": ident, "view": _v(yaw=yaw, identity=ident), "x": yaw})
    for ident in ("base", "id03"):
        for yaw in (-75, -90, -105):
            C.append({"group": "yaw_left", "identity": ident, "view": _v(yaw=yaw, identity=ident), "x": yaw})
    # pitch sweep at yaw 90 (+ = chin down)
    for ident in IDS:
        for p in (-15, -10, -5, 5, 10, 15):
            C.append({"group": "pitch", "identity": ident, "view": _v(pitch=p, identity=ident), "x": p})
    # combined residual yaw + pitch
    for ident in ("base", "id02"):
        for yaw, p in ((80, 10), (100, -10), (82, -8), (98, 8)):
            C.append({"group": "yaw_pitch", "identity": ident, "view": _v(yaw=yaw, pitch=p, identity=ident), "x": f"{yaw}/{p}"})
    # distance / focal with constant face size (dolly): outer-canthal ref imaged at the same px
    for ident in ("base", "id03"):
        for f35, d in ((24, 0.3), (26, 0.45), (50, 0.8), (85, 1.2), (135, 2.0), (200, 3.0)):
            fpx = 85 * np.hypot(1500, 2000) / 43.2666 * (d + 0.0945) / (1.2 + 0.0945)
            C.append({"group": "distance", "identity": ident, "view": _v(dist=d, f35=None, fpx=float(fpx), identity=ident),
                      "x": d})
    # lighting
    lights = {"front_soft": dict(light={"az": 0, "el": 10}, fill_I=0.8, amb_I=0.8),
              "side_hard_near": dict(light={"az": 80, "el": 10}, fill_I=0.0, amb_I=0.25, shadow_radius=1),
              "from_behind_rim": dict(light={"az": 150, "el": 20}, fill_I=0.2, amb_I=0.35),
              "top_hard": dict(light={"az": 0, "el": 70}, fill_I=0.0, amb_I=0.3),
              "dim": dict(key_I=0.7, fill_I=0.1, amb_I=0.25),
              "warm_3000K": dict(key_K=3000, amb_K=3000, fill_K=3000)}
    for ident in ("base", "id01"):
        for name, kw in lights.items():
            C.append({"group": "lighting", "identity": ident, "view": _v(identity=ident, **kw), "x": name})
    # background colour (uniform) and synthetic clutter (composited from the exact alpha matte)
    for ident in ("base", "id02"):
        for name, bg in (("dark", [25, 25, 30]), ("white", [245, 245, 245]), ("skin_like", [200, 150, 125])):
            C.append({"group": "background", "identity": ident, "view": _v(identity=ident, bg=bg), "x": name})
        for seed in (1, 2, 3):
            C.append({"group": "background", "identity": ident, "view": _v(identity=ident), "x": f"clutter{seed}",
                      "clutter": seed})
    # resolution: downscale the nominal render (face n'-me' ~430 px at nominal)
    for ident in IDS:
        for fac in (0.6, 0.4, 0.25, 0.18):
            C.append({"group": "resolution", "identity": ident, "view": _v(identity=ident), "x": fac, "resize": fac})
    # negatives for the "not a profile" gate: three-quarter views 45-55 deg and back / back-oblique views
    for ident in ("base", "id02"):
        for yaw in (45, 50, 55):
            C.append({"group": "negative", "identity": ident, "view": _v(yaw=yaw, identity=ident), "x": yaw})
    for yaw in (135, 160, 180):
        C.append({"group": "negative", "identity": "base", "view": _v(yaw=yaw, identity="base"), "x": yaw})
    for i, c in enumerate(C):
        c["name"] = f"{c['group']}_{c['identity']}_{str(c['x']).replace('/', 'p').replace('-', 'm')}"
    return C


def _clutter(H, W, seed):
    rng = np.random.default_rng(seed)
    img = np.zeros((H, W, 3), np.float32)
    img[:] = rng.uniform(60, 200, 3)
    for _ in range(60):
        col = rng.uniform(0, 255, 3)
        if rng.random() < 0.25:
            col = np.array([rng.uniform(170, 230), rng.uniform(120, 170), rng.uniform(100, 150)])   # skin-like
        kind = rng.integers(3)
        x, y = int(rng.uniform(0, W)), int(rng.uniform(0, H))
        if kind == 0:
            cv2.rectangle(img, (x, y), (x + int(rng.uniform(20, 400)), y + int(rng.uniform(20, 400))), col.tolist(), -1)
        elif kind == 1:
            cv2.line(img, (x, y), (int(rng.uniform(0, W)), int(rng.uniform(0, H))), col.tolist(), int(rng.uniform(2, 12)))
        else:
            cv2.circle(img, (x, y), int(rng.uniform(10, 150)), col.tolist(), -1)
    img = cv2.GaussianBlur(img, (0, 0), 2.0)
    img += rng.normal(0, 4, img.shape)
    return np.clip(img, 0, 255)


def render_all(conds):
    from validation.harness.render import Renderer, view_to_js, composite, build_sidecar
    REN.mkdir(parents=True, exist_ok=True)
    todo = [c for c in conds if not (REN / f"{c['name']}.png").exists()]
    print(f"{len(todo)} renders to do")
    with Renderer() as r:
        for c in todo:
            view = {k: v for k, v in c["view"].items() if v is not None}
            out = REN / f"{c['name']}.png"
            js = view_to_js(view)
            tmp = out.with_suffix(".rgba.png")
            resp = r._call({"cmd": "render", "view": js, "out": str(tmp)})
            rgba = cv2.imread(str(tmp), cv2.IMREAD_UNCHANGED)
            tmp.unlink(missing_ok=True)
            H, W = rgba.shape[:2]
            bg = _clutter(H, W, c["clutter"]) if c.get("clutter") else view.get("bg", [154, 154, 154])
            rgb, mask = composite(rgba, bg)
            side = build_sidecar({k: v for k, v in view.items() if k != "bg"} | {"bg": "clutter" if c.get("clutter") else view.get("bg")},
                                 js, resp["meta"], image=out.name)
            side["profile_condition"] = {k: v for k, v in c.items() if k != "view"}
            if c.get("resize"):
                fac = c["resize"]
                rgb = cv2.resize(rgb, None, fx=fac, fy=fac, interpolation=cv2.INTER_AREA)
                side["resize"] = fac
            cv2.imwrite(str(out), cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR), [cv2.IMWRITE_PNG_COMPRESSION, 3])
            out.with_suffix(".json").write_text(json.dumps(side))


def _scaled_vg(side):
    vg = G.view_geometry(side)
    return vg


def gt_for(side, identity):
    """GT image landmarks (resize applied), px-per-mm at the midsagittal plane, FH image angle."""
    fac = side.get("resize", 1.0)
    L = {k: v * fac for k, v in G.gt_image_landmarks(side, identity).items()}
    _, L3 = G.gt_landmarks(identity)
    pxmm = np.linalg.norm(L["n"] - L["me"]) / (np.linalg.norm(L3["n"] - L3["me"]) * 1000)
    return L, float(pxmm), G.gt_image_fh_angle_deg(side, identity)


def gt_measures(identity):
    from aesthetica.profile import measures as M
    lm, _ = G.gt_landmarks(identity)
    L = {k: h.xy for k, h in lm.hits.items()}
    L["_dorsum_mean_dev"] = lm.extras.get("dorsum_mean_dev")
    return M.point_values(L, 1.0)


def run(tag, groups=None, tta=5, refine="edge", limit=None, oracle=None):
    from aesthetica.io import load_image
    from aesthetica.profile import analyze_profile
    from aesthetica.profile import curve as PC
    conds = conditions()
    if groups:
        conds = [c for c in conds if c["group"] in groups]
    if limit:
        conds = conds[:limit]
    OUT.mkdir(parents=True, exist_ok=True)
    outp = OUT / f"eval_{tag}.jsonl"
    gtm = {i: gt_measures(i) for i in IDS}
    with open(outp, "w") as fo:
        for c in conds:
            p = REN / f"{c['name']}.png"
            side = json.loads(p.with_suffix(".json").read_text())
            img = load_image(str(p))
            L, pxmm, fh = gt_for(side, c["identity"])
            opts = {"tta": tta, "refine": refine}
            if oracle in ("pitch", "both"):
                opts["pitch_override_deg"] = fh
            if oracle in ("yaw", "both"):
                opts["yaw_offset_override_deg"] = abs(side["view"].get("yaw", 90)) - 90.0
            t = time.time()
            res = analyze_profile(img, options=opts)
            dt = time.time() - t
            rec = {"name": c["name"], "group": c["group"], "identity": c["identity"], "x": c["x"],
                   "status": res.status, "facing": res.facing, "time_s": dt, "px_per_mm": pxmm,
                   "true_facing": "right" if side["view"].get("yaw", 90) > 0 else "left",
                   "pitch_est": res.head_pitch.get("deg"), "pitch_sd": res.head_pitch.get("sd"), "pitch_gt": fh,
                   "view": {k: v for k, v in res.view.items() if k != "evidence"},
                   "ear_depth_ratio": res.view.get("evidence", {}).get("ear_depth_ratio"),
                   "ear_detected": res.flags.get("ear_visible", {}).get("value"),
                   "reasons": res.reasons, "flags": {k: v.get("value") for k, v in res.flags.items()},
                   "landmarks": {}, "measures": {}}
            for k, lmk in res.landmarks.items():
                if lmk.xy is None or k not in L:
                    rec["landmarks"][k] = None
                    continue
                e = lmk.xy - L[k]
                rec["landmarks"][k] = {"err_px": float(np.linalg.norm(e)), "err_mm": float(np.linalg.norm(e) / pxmm),
                                       "dx": float(e[0]), "dy": float(e[1]),
                                       "sd_px": [float(v) for v in lmk.sd_px]}
            for m in res.measurements:
                gv = gtm[c["identity"]].get(m.id)
                rec["measures"][m.id] = {"value": m.value, "sd": m.sd, "gt": gv, "status": m.status,
                                         "reliability": m.reliability,
                                         "err": (m.value - gv) if (m.value is not None and gv is not None) else None}
            # silhouette accuracy on the face section (g .. cer), vs the exact silhouette
            try:
                cnt, _ = G.exact_silhouette(side, c["identity"])
                cnt = cnt * side.get("resize", 1.0)
                A = res.silhouette_px
                if len(A) and "g" in L and "cer" in L:
                    i0 = PC.nearest_index(A, L["g"]); i1 = PC.nearest_index(A, L["cer"])
                    seg = A[min(i0, i1):max(i0, i1) + 1:2]
                    d = PC.project_onto_polyline(seg, np.r_[cnt, cnt[:1]])
                    rec["sil_err_px"] = {"median": float(np.median(d)), "p90": float(np.percentile(d, 90)),
                                         "max": float(d.max())}
                    rec["sil_err_mm_median"] = float(np.median(d) / pxmm)
            except Exception as e:  # pragma: no cover
                rec["sil_err_px"] = {"error": str(e)}
            fo.write(json.dumps(rec) + "\n")
            fo.flush()
            lmerr = [v["err_mm"] for v in rec["landmarks"].values() if v]
            print(f"{c['name']:32s} {res.status:9s} {res.facing} pitch {res.head_pitch.get('deg', np.nan):6.1f}/{fh:6.1f} "
                  f"lm med {np.median(lmerr) if lmerr else np.nan:5.2f} mm  sil {rec.get('sil_err_px', {}).get('median', np.nan):.2f}px  {dt:.1f}s",
                  flush=True)
    return outp


def load(tag):
    return [json.loads(l) for l in open(OUT / f"eval_{tag}.jsonl")]


def summarize(tag):
    recs = load(tag)
    from aesthetica.profile import LANDMARK_ORDER
    out = {"tag": tag, "n_items": len(recs), "groups": {}}
    groups = sorted(set(r["group"] for r in recs))
    for g in groups + ["_nominal_like"]:
        if g == "_nominal_like":
            R = [r for r in recs if (r["group"] == "yaw" and r["x"] in (85, 90, 95)) or r["group"] == "pitch"
                 and abs(r["x"]) <= 10 or r["group"] == "lighting"]
        else:
            R = [r for r in recs if r["group"] == g]
        xs = sorted(set(str(r["x"]) for r in R), key=lambda s: (len(s), s))
        G_ = {"n": len(R), "facing_correct": float(np.mean([r["facing"] == r["true_facing"] for r in R])) if R else None,
              "status": {s: sum(r["status"] == s for r in R) for s in set(r["status"] for r in R)}}
        # landmark error (mm) per landmark
        lmt = {}
        for k in LANDMARK_ORDER:
            e = [r["landmarks"][k]["err_mm"] for r in R if r["landmarks"].get(k)]
            if e:
                lmt[k] = {"median_mm": float(np.median(e)), "p90_mm": float(np.percentile(e, 90)), "n": len(e),
                          "missing": sum(1 for r in R if not r["landmarks"].get(k))}
            # along-SD calibration: fraction of errors within the reported 2-D 95 % ellipse (per axis 1.96 SD)
        G_["landmarks"] = lmt
        mt = {}
        mids = sorted(set(m for r in R for m in r["measures"]))
        for mid in mids:
            E = [r["measures"][mid] for r in R if r["measures"].get(mid) and r["measures"][mid]["err"] is not None]
            if not E:
                continue
            err = np.array([e["err"] for e in E])
            sd = np.array([e["sd"] if e["sd"] else np.nan for e in E])
            cov = np.mean(np.abs(err) <= 1.96 * sd) if np.isfinite(sd).any() else None
            mt[mid] = {"n": len(E), "mae": float(np.mean(np.abs(err))), "median_abs": float(np.median(np.abs(err))),
                       "bias": float(np.mean(err)), "p90_abs": float(np.percentile(np.abs(err), 90)),
                       "mean_sd": float(np.nanmean(sd)), "ci95_coverage": None if cov is None else float(cov)}
        G_["measures"] = mt
        pe = [r["pitch_est"] - r["pitch_gt"] for r in R if r.get("pitch_est") is not None]
        if pe:
            G_["pitch_err"] = {"mae": float(np.mean(np.abs(pe))), "bias": float(np.mean(pe)),
                               "max_abs": float(np.max(np.abs(pe)))}
        se = [r["sil_err_px"]["median"] for r in R if isinstance(r.get("sil_err_px"), dict) and "median" in r["sil_err_px"]]
        if se:
            G_["silhouette_err_px_median"] = float(np.median(se))
            G_["silhouette_err_mm_median"] = float(np.median([r["sil_err_mm_median"] for r in R if "sil_err_mm_median" in r]))
        # per-x breakdown: median landmark error and selected measure MAE
        byx = {}
        for x in xs:
            Rx = [r for r in R if str(r["x"]) == x]
            e = [v["err_mm"] for r in Rx for v in r["landmarks"].values() if v]
            mm = {}
            for mid in ("facial_convexity_angle_deg", "nasofrontal_angle_deg", "nasolabial_angle_deg",
                        "mentolabial_angle_deg", "nasomental_angle_deg", "cervicomental_angle", "e_line_upper_lip_ratio",
                        "e_line_lower_lip_ratio", "lower_face_proportion"):
                ee = [r["measures"][mid]["err"] for r in Rx if mid in r["measures"] and r["measures"][mid]["err"] is not None]
                if ee:
                    mm[mid] = float(np.mean(np.abs(ee)))
            pe = [r["pitch_est"] - r["pitch_gt"] for r in Rx if r.get("pitch_est") is not None]
            byx[x] = {"n": len(Rx), "lm_median_mm": float(np.median(e)) if e else None, "measure_mae": mm,
                      "pitch_mae": float(np.mean(np.abs(pe))) if pe else None,
                      "status": [r["status"] for r in Rx]}
        G_["by_x"] = byx
        out["groups"][g] = G_
    RES.mkdir(parents=True, exist_ok=True)
    (RES / f"eval_{tag}_summary.json").write_text(json.dumps(out, indent=1))
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["render", "run", "summary"])
    ap.add_argument("--tag", default="main")
    ap.add_argument("--tta", type=int, default=4)
    ap.add_argument("--refine", default="edge+grabcut")
    ap.add_argument("--groups", default=None)
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--oracle", default=None, choices=[None, "pitch", "yaw", "both"])
    a = ap.parse_args()
    if a.cmd == "render":
        render_all(conditions())
    elif a.cmd == "run":
        run(a.tag, a.groups.split(",") if a.groups else None, a.tta, a.refine, a.limit, a.oracle)
        summarize(a.tag)
    else:
        s = summarize(a.tag)
        print(json.dumps({g: {k: v for k, v in d.items() if k not in ("by_x",)} for g, d in s["groups"].items()}, indent=1)[:5000])
