"""Validation v3 job lists.

London (real faces, CC BY 4.0): 15 subjects NOT among the 20 London faces used by the methodology team's quality-term
calibration (data/derived/degrade_calib.jsonl); 6 views each (neutral/smiling x front, left 3/4, right 3/4) + 10
profiles; 9 degraded copies of each neutral front with parameters that differ from the calibration set
(exposure -1.5/-0.75/+0.75/+1.5 EV, blur sigma 4, JPEG q20, x0.25 resolution, 3200 K / 9000 K white-balance casts).
Held-out v3 (fresh synthetic views): singles (random views 8/identity with EXIF, fusion-pool members with EXIF,
shared-close members without EXIF) and multi-photo sets (3 pool sets of 4 per identity with EXIF; 1 shared-close set
of 4 per identity without EXIF).
"""
from __future__ import annotations

import csv
import json
import os
import random
from pathlib import Path

import cv2
import numpy as np

os.environ.setdefault("AESTHETICA_VALIDATION_TEAM", "1")
from validation.harness.dataset import Dataset
from validation.harness.geometry import OUT_DIR, VALIDATION_ROOT
from validation.harness.degrade import srgb_to_lin, lin_to_srgb, op_white_balance
from validation.scripts.v2_make_jobs import with_exif

V3 = OUT_DIR / "v3"
ROOT = VALIDATION_ROOT.parent
LON = ROOT / "data" / "face_research_lab_london"
VIEWS = {"nf": ("neutral_front", "03"), "sf": ("smiling_front", "08"), "nl3": ("neutral_left_3quarter", "02"),
         "nr3": ("neutral_right_3quarter", "04"), "sl3": ("smiling_left_3quarter", "07"), "sr3": ("smiling_right_3quarter", "09")}


def calib_excluded():
    keys = set()
    p = ROOT / "data" / "derived" / "degrade_calib.jsonl"
    if p.exists():
        for l in p.read_text().splitlines():
            keys.add(json.loads(l)["key"])
    return {k.split("__")[1] for k in keys if k.startswith("london")}


def subjects():
    excl = calib_excluded()
    all_s = sorted(p.stem.split("_")[0] for p in (LON / "images" / "neutral_front").glob("*.jpg"))
    cand = [s for s in all_s if s not in excl]
    return cand[::max(1, len(cand) // 15)][:15], sorted(excl)


def img_path(view, sid):
    fd, _ = VIEWS[view]
    m = sorted((LON / "images" / fd).glob(f"{sid}_*.jpg"))
    return m[0] if m else None


DEGR = {
    "ev-1.5": lambda im: lin_to_srgb(srgb_to_lin(im) * 2 ** -1.5),
    "ev-0.75": lambda im: lin_to_srgb(srgb_to_lin(im) * 2 ** -0.75),
    "ev+0.75": lambda im: lin_to_srgb(srgb_to_lin(im) * 2 ** 0.75),
    "ev+1.5": lambda im: lin_to_srgb(srgb_to_lin(im) * 2 ** 1.5),
    "blur_s4": lambda im: cv2.GaussianBlur(im, (0, 0), 4.0),
    "jpeg_q20": "jpeg20",
    "res_x0.25": lambda im: cv2.resize(im, None, fx=0.25, fy=0.25, interpolation=cv2.INTER_AREA),
    "cast_3200K": lambda im: op_white_balance(im, {}, {"kelvin": 3200}, None),
    "cast_9000K": lambda im: op_white_balance(im, {}, {"kelvin": 9000}, None),
}


def london_jobs():
    info = {r["face_id"]: r for r in csv.DictReader(open(LON / "london_faces_info.csv"))}
    subs, excl = subjects()
    jobs = []
    for sid in subs:
        sex = info[sid]["face_gender"]
        for v in VIEWS:
            p = img_path(v, sid)
            if p:
                jobs.append({"job_id": f"london/{v}/{sid}", "paths": [str(p)], "options": {"sex_presentation": sex},
                             "meta": {"set": "london", "view": v, "subject": sid, "sex": sex}})
    for k, sid in enumerate(subs[:10]):
        fd = "neutral_left_profile" if k % 2 == 0 else "neutral_right_profile"
        m = sorted((LON / "images" / fd).glob(f"{sid}_*.jpg"))
        if m:
            jobs.append({"job_id": f"london/profile/{sid}", "paths": [str(m[0])], "options": {"sex_presentation": info[sid]["face_gender"]},
                         "meta": {"set": "london", "view": fd, "subject": sid, "sex": info[sid]["face_gender"]}})
    out = V3 / "london_degraded"; out.mkdir(parents=True, exist_ok=True)
    for sid in subs:
        sex = info[sid]["face_gender"]
        src = img_path("nf", sid)
        rgb = cv2.cvtColor(cv2.imread(str(src)), cv2.COLOR_BGR2RGB)
        for name, fn in DEGR.items():
            if fn == "jpeg20":
                dst = out / f"{sid}__{name}.jpg"
                cv2.imwrite(str(dst), cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, 20])
            else:
                dst = out / f"{sid}__{name}.png"
                cv2.imwrite(str(dst), cv2.cvtColor(fn(rgb), cv2.COLOR_RGB2BGR))
            jobs.append({"job_id": f"london_degr/{sid}/{name}", "paths": [str(dst)], "options": {"sex_presentation": sex},
                         "meta": {"set": "london_degraded", "subject": sid, "condition": name, "sex": sex}})
    return jobs, {"subjects": subs, "excluded_calibration_subjects": excl}


def heldout_jobs():
    ds = Dataset("heldout_v3")
    recs = list(ds.records())
    by = {}
    for r in recs:
        by.setdefault((r.experiment, r.identity), []).append(r)
    jobs = []

    def ex(r):
        f35 = r.d.get("f35_effective_image") or r.d.get("f35_effective_render")
        W, H = r.d["image_size"]
        return str(with_exif(r.image_path, V3 / "exif_copies" / r.item_id, f35, W, H))
    for (exp, ident), rs in sorted(by.items()):
        rs = sorted(rs, key=lambda r: r.item_id)
        if exp == "v3_random_views":
            for r in rs[:8]:
                jobs.append({"job_id": f"single/exif/{r.item_id}", "paths": [ex(r)], "options": {"sex_presentation": "male"},
                             "meta": {"set": "heldout_v3", "kind": "single", "exif": True, "item_ids": [r.item_id], "experiment": exp}})
        elif exp == "v3_fusion_pool":
            for r in rs:
                jobs.append({"job_id": f"single/exif/{r.item_id}", "paths": [ex(r)], "options": {"sex_presentation": "male"},
                             "meta": {"set": "heldout_v3", "kind": "single", "exif": True, "item_ids": [r.item_id], "experiment": exp}})
            for k in range(0, len(rs), 4):
                g = rs[k:k + 4]
                jobs.append({"job_id": f"fused/exif/{exp}/{ident}/set{k//4}", "paths": [ex(r) for r in g], "options": {"sex_presentation": "male"},
                             "meta": {"set": "heldout_v3", "kind": "fused", "exif": True, "item_ids": [r.item_id for r in g], "experiment": exp}})
        elif exp == "v3_shared_close":
            for r in rs:
                jobs.append({"job_id": f"single/noexif/{r.item_id}", "paths": [str(r.image_path)], "options": {"sex_presentation": "male"},
                             "meta": {"set": "heldout_v3", "kind": "single", "exif": False, "item_ids": [r.item_id], "experiment": exp}})
            jobs.append({"job_id": f"fused/noexif/{exp}/{ident}/set0", "paths": [str(r.image_path) for r in rs], "options": {"sex_presentation": "male"},
                         "meta": {"set": "heldout_v3", "kind": "fused", "exif": False, "item_ids": [r.item_id for r in rs], "experiment": exp}})
    return jobs


def write(jobs, name, shuffle=True):
    if shuffle:
        random.Random(3).shuffle(jobs)
    V3.mkdir(parents=True, exist_ok=True)
    with open(V3 / f"jobs_{name}.jsonl", "w") as f:
        for j in jobs:
            f.write(json.dumps(j) + "\n")
    print(name, len(jobs))


if __name__ == "__main__":
    import sys
    what = sys.argv[1:] or ["london", "heldout"]
    if "london" in what:
        j, info = london_jobs()
        (V3 / "london_subjects.json").write_text(json.dumps(info))
        write(j, "london")
    if "heldout" in what:
        write(heldout_jobs(), "heldout")
