"""Benchmark of simulation recognition (fingerprint.py, adversarial audit B-03).

Detection: simulations (11 dev faces/renders x 10 configurations + 15 London faces x 2, plus compare images) are
re-encoded / resized / screenshotted / cropped and checked. False positives: every real photo available locally
(London set 1,122 images incl. 3/4 and profile views; 3DSK 100; dev faces) and the ORIGINALS of all simulated photos,
also after JPEG / resize / crop. All simulations are written to a scratch work dir; nothing from data/ is copied
into tracked folders. Writes research/simulation/results/fingerprint.json.

    AESTHETICA_APP_SUPPORT=<fresh tmp dir> .venv/bin/python research/simulation/bench_fingerprint.py --work <bench work dir>
"""
from __future__ import annotations

import argparse
import io
import json
import os
import shutil
import sys
import time
from collections import defaultdict
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "engine"))
OUT = ROOT / "research" / "simulation" / "results"

FACES = ["tpdne_1", "tpdne_13", "tpdne_144", "tpdne_3", "tpdne_5", "tpdne_55", "tpdne_9508", "tpdne_9619",
         "tpdne_6765", "r_yaw20", "r_yaw-30"]
CONFIGS = [("hair_colour", {"preset": "copper"}), ("hair_colour", {"preset": "dark_brown"}),
           ("glasses", {"style": "rectangular"}), ("glasses", {"style": "aviator", "lens_tint": "grey"}),
           ("facial_hair", {"style": "short_beard"}), ("facial_hair", {"style": "heavy_stubble"}),
           ("brows", {"thickness_delta": 0.6}), ("makeup", {"lip_tint": "rose"}),
           ("geometry_warp", {"feature": "nose_width", "amount": 0.08, "compare": False}),
           ("geometry_warp", {"feature": "jaw_width", "amount": 0.06})]          # -> compare image too


def transforms(img):
    from PIL import Image
    w, h = img.size

    def jpg(im, q):
        b = io.BytesIO()
        im.save(b, "JPEG", quality=q)
        return Image.open(b).convert("RGB")
    out = {"png_copy": img, "jpeg_q70": jpg(img, 70),
           "resize50": jpg(img.resize((w // 2, h // 2), Image.BICUBIC), 85)}
    # screenshot-like: displayed at 80 %, inside window chrome (title bar + margins), slight gamma, PNG then JPEG
    sc = img.resize((int(w * 0.8), int(h * 0.8)), Image.BILINEAR)
    canvas = Image.new("RGB", (sc.width + 32, sc.height + 56), (236, 236, 236))
    canvas.paste((60, 60, 64), (0, 0, canvas.width, 40))
    canvas.paste(sc, (16, 40))
    arr = (255 * (np.asarray(canvas, np.float32) / 255) ** 0.95).astype(np.uint8)
    out["screenshot"] = jpg(Image.fromarray(arr), 90)
    out["crop5"] = jpg(img.crop((int(.05 * w), int(.03 * h), int(.97 * w), int(.95 * h))), 90)
    out["crop10"] = jpg(img.crop((int(.1 * w), int(.1 * h), int(.9 * w), int(.9 * h))), 90)
    out["crop_badge_off"] = jpg(img.crop((0, 0, w, int(.85 * h))), 90)          # bottom band (badge) removed
    return out


def main():
    from PIL import Image
    from aesthetica.simulate import simulate
    from aesthetica.simulate.fingerprint import app_support_dir, check
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", required=True)
    ap.add_argument("--london", type=int, default=15)
    ap.add_argument("--reuse", action="store_true", help="reuse simulations already registered in the work dir")
    args = ap.parse_args()
    work = Path(args.work)
    print("app support:", app_support_dir())
    q = work / "fp_queries"
    shutil.rmtree(q, ignore_errors=True)
    q.mkdir(parents=True)
    sims, originals = [], []
    t0 = time.time()
    if args.reuse:
        for reg in sorted(work.glob("*/simulations/registry.json")):
            d = reg.parent.parent
            ents = json.loads(reg.read_text())["entries"]
            if not ents:
                continue
            originals.append(next(p for p in (d / "inputs").iterdir() if p.suffix.lower() in (".jpg", ".png")))
            for e in ents:
                sims.append((d.name, e["kind"] + ("_compare" if "compare" in e["file"] else ""),
                             str(reg.parent / e["file"])))
    for f in ([] if args.reuse else FACES):
        d = work / f
        if not d.is_dir():
            continue
        originals.append(next(p for p in (d / "inputs").iterdir() if p.suffix.lower() in (".jpg", ".png")))
        for kind, params in CONFIGS:
            try:
                r = simulate(str(d), "img0", kind, dict(params))
            except Exception as e:  # noqa: BLE001
                print("skip", f, kind, e)
                continue
            sims.append((f, kind, r["path"]))
            if r.get("compare_path"):
                sims.append((f, kind + "_compare", r["compare_path"]))
    # London: same framing / background for all subjects -> hardest case for global hashes
    lon = [] if args.reuse else sorted((ROOT / "data/face_research_lab_london/images/neutral_front").glob("*.jpg"))[:args.london]
    for p in lon:
        d = work / f"london_{p.stem}"
        (d / "inputs").mkdir(parents=True, exist_ok=True)
        shutil.copy(p, d / "inputs" / p.name)
        (d / "result.json").write_text(json.dumps({"inputs": [{"input_id": "img0", "source_name": p.name}]}))
        originals.append(d / "inputs" / p.name)
        for kind, params in (("hair_colour", {"preset": "copper"}), ("glasses", {"style": "round"})):
            try:
                r = simulate(str(d), "img0", kind, dict(params))
                sims.append((f"london_{p.stem}", kind, r["path"]))
            except Exception as e:  # noqa: BLE001
                print("skip", p.name, kind, e)
    print(f"{len(sims)} simulation images in {time.time() - t0:.0f}s", flush=True)

    det = defaultdict(lambda: defaultdict(int))
    tot = defaultdict(int)
    badge_scores_sim = []
    per_kind = defaultdict(lambda: defaultdict(int))
    for i, (face, kind, path) in enumerate(sims):
        img = Image.open(path).convert("RGB")
        for tname, timg in transforms(img).items():
            qp = q / f"s{i}_{tname}.{'png' if tname == 'png_copy' else 'jpg'}"
            if tname == "png_copy":
                shutil.copy(path, qp)
            else:
                timg.save(qp, quality=95)
            c = check(qp)
            tot[tname] += 1
            for r in c["reasons"]:
                det[tname][r] += 1
            det[tname]["any"] += int(c["is_simulation"])
            det[tname]["badge_or_hash"] += int(("visible_badge" in c["reasons"]) or ("registry_match" in c["reasons"]))
            per_kind[(kind.replace("_compare", ""), tname)]["n"] += 1
            per_kind[(kind.replace("_compare", ""), tname)]["hit"] += int(c["is_simulation"])
            if tname in ("jpeg_q70", "resize50", "screenshot"):
                badge_scores_sim.append(c["badge"]["score"])
            qp.unlink()
    print("detection done", flush=True)

    # ---- false positives
    fp = defaultdict(lambda: defaultdict(int))
    fpn = defaultdict(int)
    real_badge = []
    examples = []

    def run_fp(group, path):
        c = check(path)
        fpn[group] += 1
        real_badge.append(c["badge"]["score"])
        for r in c["reasons"]:
            fp[group][r] += 1
        if c["is_simulation"]:
            fp[group]["any"] += 1
            examples.append({"group": group, "file": Path(path).name, "reasons": c["reasons"],
                             "registry": c.get("registry")})
    for p in sorted((ROOT / "data/face_research_lab_london/images").rglob("*.jpg")):
        run_fp("london_all", p)
    for p in sorted((ROOT / "data/3dsk_face_set/images").rglob("*.jpg")):
        run_fp("3dsk", p)
    for p in sorted((ROOT / "data/dev_faces").rglob("*.jpg")):
        run_fp("dev_faces", p)
    for j, p in enumerate(originals):
        img = Image.open(p).convert("RGB")
        for tname, timg in transforms(img).items():
            if tname == "png_copy":
                run_fp("originals_of_simulated", p)
                continue
            qp = q / f"o{j}_{tname}.jpg"
            timg.save(qp, quality=95)
            run_fp(f"originals_{tname}", qp)
            qp.unlink()
    res = {"n_sim_images": len(sims), "detection": {t: {**det[t], "n": tot[t]} for t in tot},
           "per_kind": {f"{k}|{t}": v for (k, t), v in per_kind.items()},
           "false_positives": {g: {**fp[g], "n": fpn[g]} for g in fpn},
           "badge_score_sim_min": float(np.min(badge_scores_sim)) if badge_scores_sim else None,
           "badge_score_sim_p05": float(np.percentile(badge_scores_sim, 5)) if badge_scores_sim else None,
           "badge_score_real_max": float(np.max(real_badge)), "badge_score_real_p99": float(np.percentile(real_badge, 99)),
           "fp_examples": examples[:20]}
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "fingerprint.json").write_text(json.dumps(res, indent=1, default=str))
    print(json.dumps({k: v for k, v in res.items() if k not in ("per_kind",)}, indent=1, default=str))


if __name__ == "__main__":
    main()
