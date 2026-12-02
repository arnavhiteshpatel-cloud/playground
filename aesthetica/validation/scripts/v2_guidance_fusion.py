"""v2 tasks 5 (retake-guidance loop) and 6 (multi-photo fusion) on held-out identities (id04-id08).

Guidance loop: render a distorted view, analyse it (pipeline, trustworthy EXIF), take the engine's top
'measured_adjustment' guidance item (eyes_closed skipped: the scan's eyes are closed by construction; the literal top
item is recorded too), map it to a change of the render parameters, re-render, re-analyse, compare accuracy (registry
frontal ratio/angle measurements vs GT) and reliability before/after.
Fusion: sets of held-out renders of one identity analysed together vs each member alone.
Outputs: validation/out/v2/guidance_loop.jsonl, fusion.jsonl. Renders: validation/renders/heldout_v2/.
"""
from __future__ import annotations

import copy
import json
import os
import re
import time
from pathlib import Path

import numpy as np

os.environ.setdefault("AESTHETICA_VALIDATION_TEAM", "1")
from validation.harness.dataset import Dataset, render_and_gt, view_hash, RENDER_ROOT
from validation.harness.geometry import OUT_DIR
from validation.harness.render import Renderer
from validation.scripts.v2_make_jobs import with_exif
from validation.scripts.v2_pipeline_batch import compact
from validation.scripts.engine_run_heldout import gt_engine_frame, SPECS

from aesthetica.pipeline import analyze
from aesthetica.measure import compute_from_landmarks, get_spec

V2 = OUT_DIR / "v2"
IDS = ["id04", "id05", "id06", "id07", "id08"]
BASE = {"W": 960, "H": 1280, "f35": 50, "dist": 0.8, "light": {"az": 20, "el": 25}, "key_I": 2.0, "amb_I": 0.6, "shadow_radius": 2}
DISTORT = {
    "too_close": {"f35": 26, "dist": 0.28},
    "yaw30": {"yaw": 30},
    "pitch_down20": {"pitch": 20},
    "camera_low": {"cam_pitch": -20},
    "side_light": {"light": {"az": 75, "el": 15}, "key_I": 3.2, "amb_I": 0.1, "shadow_radius": 1},
}
EXPECTED_FACTOR = {"too_close": {"distance"}, "yaw30": {"yaw"}, "pitch_down20": {"pitch"}, "camera_low": {"pitch"},
                   "side_light": {"light_harsh", "exposure"}}
EYE = re.compile(r"^(ps_|pi_|p_|iris_|sci_|eyelid_crease)|at_pupil")


def fix_for(factor: str, view: dict, target: str | None) -> dict | None:
    v = copy.deepcopy(view)
    if factor == "distance":
        v["dist"] = 1.5; v["f35"] = 52      # 'camera 1.5-2 m ... rear camera 2x'
    elif factor == "yaw":
        v["yaw"] = 0.0; v["cam_yaw"] = 0.0
    elif factor == "pitch":
        v["pitch"] = 0.0; v["cam_pitch"] = 0.0
    elif factor == "roll":
        v["roll"] = 0.0; v["cam_roll"] = 0.0
    elif factor in ("light_harsh", "light_overhead", "light_below", "exposure", "backlit", "light_under_eye", "specular"):
        v.update({"light": {"az": 0, "el": 20}, "key_I": 1.8, "amb_I": 0.8, "shadow_radius": 3})
    elif factor == "off_centre":
        v["tx"] = 0.0; v["ty"] = 0.0
    elif factor == "resolution":
        v["W"], v["H"] = int(v["W"] * 1.5), int(v["H"] * 1.5)
    else:
        return None
    return v


def abs_unit(spec):
    u = str(spec.get("unit"))
    return ("deg" in u) or ("% of" in u) or ("fraction" in u) or any(w in spec["id"] for w in ("asymmetry", "deviation", "difference"))


_GT_CACHE = {}


def gt_values(rec_gt, mirrored=False):
    pts = gt_engine_frame(rec_gt, mirrored)
    out = {}
    for mid in SPECS:
        spec = get_spec(mid)
        if any(EYE.search(l) for l in spec.get("anatomical_landmarks", [])):
            continue
        try:
            out[mid] = float(compute_from_landmarks(mid, pts, frame="frontal"))
        except Exception:
            pass
    return out


def errors(res_c, gtv):
    errs, cov, widths = {}, {}, {}
    for m in res_c["measurements"]:
        mid = m["id"]
        if mid not in gtv or m.get("value") is None or m.get("status") not in ("measured", "corrected", "estimated"):
            continue
        g = gtv[mid]; spec = get_spec(mid)
        if abs_unit(spec):
            e = abs(m["value"] - g)
        elif abs(g) > 1e-9:
            e = abs(100 * (m["value"] / g - 1))
        else:
            continue
        errs[mid] = e
        if m.get("ci95"):
            lo, hi = m["ci95"]
            cov[mid] = bool(lo <= g <= hi)
            widths[mid] = (hi - lo) if abs_unit(spec) else 100 * (hi - lo) / abs(g)
    return errs, cov, widths


def run_one(paths, sex="male"):
    res = analyze(paths, {"write_artifacts": False, "reconstruct": False, "sex_presentation": sex})
    return compact(res)


class SafeRenderer:
    """Renderer that is (re)started on demand and restarted once if Chromium crashes (long idle periods while the
    pipeline runs under heavy CPU load crashed the tab once)."""
    def __init__(self):
        self.r = None

    def get(self):
        if self.r is None:
            self.r = Renderer().start()
        return self.r

    def render_and_gt(self, view, split, cache):
        for attempt in range(2):
            try:
                return render_and_gt(self.get(), view, split, cache)
            except Exception:
                try:
                    self.r.close()
                except Exception:
                    pass
                self.r = None
                if attempt:
                    raise

    def close(self):
        if self.r is not None:
            self.r.close()


def guidance_loop(r, done=None, fo=None):
    out = []
    gt_cache = {}
    done = done or set()
    for ident in IDS:
        for dname, dv in DISTORT.items():
            if (ident, dname) in done:
                continue
            view = {**copy.deepcopy(BASE), **copy.deepcopy(dv), "identity": ident}
            png, side = r.render_and_gt(view, "heldout_v2", gt_cache)
            g = dict(np.load(png.with_suffix(".gt.npz")))
            gtv = gt_values(g)
            src = with_exif(png, V2 / "guidance_inputs" / f"{ident}_{dname}_before", side["intrinsics"]["f35_effective"], view["W"], view["H"])
            c0 = run_one([str(src)])
            e0, cov0, w0 = errors(c0, gtv)
            ma = [x for x in c0["guidance"] if x.get("kind") == "measured_adjustment"]
            ma_noeye = [x for x in ma if x.get("factor") not in ("eyes_closed",)]
            top_literal = c0["guidance"][0] if c0["guidance"] else None
            chosen = None; v2 = None
            for x in ma_noeye:
                v2 = fix_for(x.get("factor"), view, x.get("target"))
                if v2 is not None:
                    chosen = x; break
            rec = {"identity": ident, "distortion": dname, "view": view, "status_before": c0["status"],
                   "top_literal": {k: (top_literal or {}).get(k) for k in ("id", "factor", "kind", "title", "priority_class")},
                   "measured_adjustments": [(x.get("factor"), x.get("priority"), x.get("title")) for x in ma],
                   "chosen": {k: (chosen or {}).get(k) for k in ("id", "factor", "title", "target", "priority")} if chosen else None,
                   "expected_factor": sorted(EXPECTED_FACTOR[dname]),
                   "targets_dominant": bool(chosen and chosen.get("factor") in EXPECTED_FACTOR[dname]),
                   "dominant_rank_among_adjustments": next((k + 1 for k, x in enumerate(ma_noeye) if x.get("factor") in EXPECTED_FACTOR[dname]), None),
                   "before": {"errors": e0, "coverage": cov0, "widths": w0,
                              "n_high_mod": sum(1 for m in c0["measurements"] if m.get("reliability") in ("high", "moderate")),
                              "pose": (c0["inputs"][0] or {}).get("pose") if c0["inputs"] else None}}
            if v2 is not None:
                png2, side2 = r.render_and_gt(v2, "heldout_v2", gt_cache)
                src2 = with_exif(png2, V2 / "guidance_inputs" / f"{ident}_{dname}_after", side2["intrinsics"]["f35_effective"], v2["W"], v2["H"])
                c1 = run_one([str(src2)])
                e1, cov1, w1 = errors(c1, gtv)
                rec["view_after"] = v2
                rec["after"] = {"errors": e1, "coverage": cov1, "widths": w1,
                                "n_high_mod": sum(1 for m in c1["measurements"] if m.get("reliability") in ("high", "moderate")),
                                "guidance_factors": [x.get("factor") for x in c1["guidance"] if x.get("kind") == "measured_adjustment"]}
            out.append(rec)
            if fo is not None:
                fo.write(json.dumps(rec, default=str) + "\n"); fo.flush()
            print("guidance", ident, dname, rec["chosen"] and rec["chosen"]["factor"], flush=True)
    return out


FUSION_SETS = {
    "mixed_quality": [("yaw_sweep", {"yaw": 0}), ("yaw_sweep", {"yaw": 25}), ("distance_fixed_26mm", {"dist": 0.28}), ("pitch_sweep", {"pitch": 15})],
    "moderate": [("yaw_sweep", {"yaw": -15}), ("yaw_sweep", {"yaw": 15}), ("pitch_sweep", {"pitch": -5}), ("distance_dolly", {"dist": 1.2})],
}


def fusion(done=None, fo=None):
    ds = Dataset("heldout")
    out = []
    done = done or set()
    ids = os.environ.get("V2_FUSION_IDS", ",".join(IDS)).split(",")
    for ident in ids:
        for sname, members in FUSION_SETS.items():
            if (ident, sname) in done:
                continue
            recs = []
            for exp, par in members:
                cand = [r for r in ds.records(experiment=exp, identity=ident) if all(r.params.get(k) == v for k, v in par.items())]
                if cand:
                    recs.append(cand[0])
            gtv = gt_values(recs[0].gt())
            singles = []
            for r in recs:
                c = run_one([str(r.image_path)])
                e, cv, w = errors(c, gtv)
                singles.append({"item_id": r.item_id, "errors": e, "coverage": cv, "widths": w, "status": c["status"]})
            cf = run_one([str(r.image_path) for r in recs])
            ef, cvf, wf = errors(cf, gtv)
            out.append({"identity": ident, "set": sname, "members": [r.item_id for r in recs], "singles": singles,
                        "fused": {"errors": ef, "coverage": cvf, "widths": wf, "status": cf["status"],
                                  "inputs_used": [(i.get("input_id"), i.get("used_for"), i.get("selected")) for i in cf["inputs"]]}})
            if fo is not None:
                fo.write(json.dumps(out[-1], default=str) + "\n"); fo.flush()
            print("fusion", ident, sname, flush=True)
    return out


def main():
    V2.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    import sys
    if "fusion_only" in sys.argv[1:]:
        fp = V2 / "fusion.jsonl"
        done = {(json.loads(l)["identity"], json.loads(l)["set"]) for l in fp.read_text().splitlines()} if fp.exists() else set()
        with open(fp, "a") as fo:
            fusion(done, fo)
        print("done", f"{time.time()-t0:.0f}s")
        return
    gp = V2 / "guidance_loop.jsonl"
    done = {(json.loads(l)["identity"], json.loads(l)["distortion"]) for l in gp.read_text().splitlines()} if gp.exists() else set()
    r = SafeRenderer()
    with open(gp, "a") as fo:
        guidance_loop(r, done, fo)
    r.close()
    print("guidance done", f"{time.time()-t0:.0f}s", flush=True)
    fp = V2 / "fusion.jsonl"
    done = {(json.loads(l)["identity"], json.loads(l)["set"]) for l in fp.read_text().splitlines()} if fp.exists() else set()
    with open(fp, "a") as fo:
        fusion(done, fo)
    print("done", f"{time.time()-t0:.0f}s")


if __name__ == "__main__":
    main()
