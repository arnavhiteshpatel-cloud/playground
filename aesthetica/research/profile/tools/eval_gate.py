"""Positive-evidence gate ('not_a_profile') evaluation: negatives must be refused with NO measurements, true
profiles must pass.

    python research/profile/tools/eval_gate.py       # -> research/profile/results/gate_eval.json

Negatives: upside-down / 90-deg-rotated frontal faces (self-test face, 15 dev GAN faces, 20 London frontal photos),
upside-down / rotated profiles (CC-BY fixture, 20 London profiles rotated 180 deg), synthetic non-face objects,
back-of-head and back-oblique renders (135/160/180 deg), three-quarter renders (45/50/55 deg) and 40 London
three-quarter photos. Positives: London profiles (first 50 subjects, all 4 photos) are evaluated by eval_london.py;
renders by eval_renders.py (status counts). Images are processed in memory; nothing is written except aggregates.
"""
from __future__ import annotations

import glob
import io as pyio
import json
import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "engine"))
from aesthetica.types import ImageInput  # noqa: E402
from aesthetica.profile import analyze_profile  # noqa: E402

LON = ROOT / "data" / "face_research_lab_london" / "images"
REN = ROOT / "validation" / "out" / "profile_dev" / "renders"


def objects():
    rng = np.random.default_rng(3)
    out = {}
    for k in range(6):
        img = np.full((900, 700, 3), rng.uniform(60, 220, 3), np.float32)
        for _ in range(12):
            col = rng.uniform(0, 255, 3).tolist()
            if rng.random() < 0.4:
                col = [rng.uniform(170, 230), rng.uniform(120, 170), rng.uniform(100, 150)]   # skin-like
            c = (int(rng.uniform(100, 600)), int(rng.uniform(100, 800)))
            if rng.random() < 0.5:
                cv2.ellipse(img, c, (int(rng.uniform(40, 220)), int(rng.uniform(40, 300))), rng.uniform(0, 180), 0, 360, col, -1)
            else:
                cv2.rectangle(img, c, (c[0] + int(rng.uniform(30, 300)), c[1] + int(rng.uniform(30, 300))), col, -1)
        out[f"object_shapes_{k}"] = np.clip(cv2.GaussianBlur(img, (0, 0), 1.5), 0, 255).astype(np.uint8)
    # a skin-coloured vase-like silhouette with a spout (protrusion) on a grey background
    img = np.full((900, 700, 3), 150, np.uint8)
    pts = np.array([[300, 150], [380, 150], [400, 300], [470, 330], [410, 360], [440, 600], [380, 800], [300, 800],
                    [260, 600], [280, 300]], np.int32)
    cv2.fillPoly(img, [pts], (200, 150, 125))
    out["object_vase_with_spout"] = cv2.GaussianBlur(img, (0, 0), 1.2)
    return out


def cases():
    from aesthetica.detect._selftest_image import jpeg_bytes
    from PIL import Image
    C = {}
    st = np.asarray(Image.open(pyio.BytesIO(jpeg_bytes())).convert("RGB"))
    C["selftest_rot180"] = st[::-1, ::-1]; C["selftest_rot90"] = np.rot90(st); C["selftest_rot270"] = np.rot90(st, 3)
    fx = cv2.imread(str(ROOT / "research/profile/fixtures/render_base_yaw90.jpg"))[..., ::-1]
    C["fixture_rot180"] = fx[::-1, ::-1]; C["fixture_rot90"] = np.rot90(fx); C["fixture_rot270"] = np.rot90(fx, 3)
    C["fixture_flipud"] = fx[::-1]
    for p in sorted(glob.glob(str(ROOT / "data/dev_faces/*.jpg")))[:15]:
        im = cv2.imread(p)[..., ::-1]
        n = Path(p).stem
        C[f"devface_{n}_rot180"] = im[::-1, ::-1]; C[f"devface_{n}_rot90"] = np.rot90(im)
    for p in sorted(glob.glob(str(LON / "neutral_front/*.jpg")))[:20]:
        im = cv2.imread(p)[..., ::-1]; n = Path(p).stem
        C[f"london_front_{n}"] = im; C[f"london_front_{n}_rot180"] = im[::-1, ::-1]
    for p in sorted(glob.glob(str(LON / "neutral_left_profile/*.jpg")))[:20]:
        im = cv2.imread(p)[..., ::-1]; n = Path(p).stem
        C[f"london_profile_{n}_rot180"] = im[::-1, ::-1]; C[f"london_profile_{n}_rot90"] = np.rot90(im)
    for side in ("left", "right"):
        for p in sorted(glob.glob(str(LON / f"neutral_{side}_3quarter/*.jpg")))[:20]:
            C[f"london_3q_{side}_{Path(p).stem}"] = cv2.imread(p)[..., ::-1]
    for p in sorted(glob.glob(str(REN / "negative_*.png"))):
        C[f"render_{Path(p).stem}"] = cv2.imread(p)[..., ::-1]
    C.update(objects())
    return C


def main():
    res = {}
    for name, rgb in cases().items():
        img = ImageInput(input_id=name, kind="image", source_path="", rgb=np.ascontiguousarray(rgb))
        r = analyze_profile(img, options={"tta": 1})
        nm = sum(m.value is not None for m in r.measurements)
        res[name] = {"status": r.status, "n_measured": nm, "reasons": r.reasons[:3]}
        print(f"{name:45s} {r.status:14s} measured={nm:2d}  {r.reasons[:1]}", flush=True)
    groups = {}
    for name, v in res.items():
        g = name.split("_")[0] + ("_" + name.split("_")[1] if name.startswith(("london", "render", "object")) else "")
        if name.startswith("render_negative"):
            yaw = int(name.split("_")[-1]); g = "render_back_of_head" if yaw >= 135 else "render_3quarter_45_55"
        d = groups.setdefault(g, {"n": 0, "refused_no_measurements": 0, "measured_any": 0, "examples_measured": []})
        d["n"] += 1
        if v["n_measured"] == 0 and v["status"] in ("not_a_profile", "failed"):
            d["refused_no_measurements"] += 1
        if v["n_measured"] > 0:
            d["measured_any"] += 1
            d["examples_measured"].append(name)
    out = {"groups": groups, "n": len(res)}
    (ROOT / "research/profile/results/gate_eval.json").write_text(json.dumps(out, indent=1))
    print(json.dumps(groups, indent=1))


if __name__ == "__main__":
    main()
