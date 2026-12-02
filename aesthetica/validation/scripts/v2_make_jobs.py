"""Build v2 pipeline job lists (London, London degraded, held-out with/without EXIF).

EXIF-equivalent copies: the delivered image bytes are kept (PNG re-saved losslessly; JPEG gets an APP1 EXIF segment
spliced in without re-encoding) with FocalLengthIn35mmFilm = effective f35 of the delivered image (rounded to 1 mm, as
cameras store it) and PixelX/YDimension = the delivered size (consistent, i.e. trustworthy EXIF), Make/Model = a phone.
"""
from __future__ import annotations

import csv
import json
import os
import struct
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

os.environ.setdefault("AESTHETICA_VALIDATION_TEAM", "1")
from validation.harness.dataset import Dataset
from validation.harness.geometry import OUT_DIR, VALIDATION_ROOT
from validation.harness.degrade import srgb_to_lin, lin_to_srgb, op_white_balance

V2 = OUT_DIR / "v2"
LON = VALIDATION_ROOT.parent / "data" / "face_research_lab_london"
FOLDERS = ["neutral_front", "neutral_left_3quarter", "neutral_right_3quarter", "neutral_left_profile",
           "neutral_right_profile", "smiling_front", "smiling_left_3quarter", "smiling_right_3quarter",
           "smiling_left_profile", "smiling_right_profile"]


def exif_bytes(f35: float, W: int, H: int) -> bytes:
    ex = Image.Exif()
    ex[0x010F] = "Apple"; ex[0x0110] = "iPhone 13"
    ifd = ex.get_ifd(0x8769)
    ifd[0xA405] = int(round(f35)); ifd[0xA002] = int(W); ifd[0xA003] = int(H)
    return ex.tobytes()


def with_exif(src: Path, dst: Path, f35: float, W: int, H: int) -> Path:
    dst.parent.mkdir(parents=True, exist_ok=True)
    eb = exif_bytes(f35, W, H)
    data = src.read_bytes()
    if data[:2] == b"\xff\xd8":      # JPEG: splice APP1 after SOI (no re-encoding)
        seg = b"\xff\xe1" + struct.pack(">H", len(eb) + 2) + eb
        dst = dst.with_suffix(".jpg")
        dst.write_bytes(data[:2] + seg + data[2:])
    else:                             # PNG: lossless re-save with eXIf
        dst = dst.with_suffix(".png")
        Image.open(src).save(dst, exif=eb)
    return dst


def london_jobs():
    info = {r["face_id"]: r for r in csv.DictReader(open(LON / "london_faces_info.csv"))}
    jobs = []
    for fd in FOLDERS:
        for jp in sorted((LON / "images" / fd).glob("*.jpg")):
            sid = jp.stem.split("_")[0]
            sex = info.get(sid, {}).get("face_gender", "unspecified")
            jobs.append({"job_id": f"london/{fd}/{jp.stem}", "paths": [str(jp)],
                         "options": {"sex_presentation": sex if sex in ("male", "female") else "unspecified"},
                         "meta": {"set": "london", "folder": fd, "subject": sid, "sex": sex}})
    return jobs


def side_light(rgb, strength=0.65, ev=-0.5):
    lin = srgb_to_lin(rgb)
    H, W = rgb.shape[:2]
    ramp = np.linspace(1.0 - strength, 1.0, W, dtype=np.float32)[None, :, None]
    return lin_to_srgb(lin * ramp * 2.0 ** ev)


DEGR = {
    "blur_s2": lambda im: cv2.GaussianBlur(im, (0, 0), 2.0),
    "blur_s5": lambda im: cv2.GaussianBlur(im, (0, 0), 5.0),
    "jpeg_q15": "jpeg15",
    "jpeg_q8": "jpeg8",
    "res_x0.4": lambda im: cv2.resize(im, None, fx=0.4, fy=0.4, interpolation=cv2.INTER_AREA),
    "res_x0.25": lambda im: cv2.resize(im, None, fx=0.25, fy=0.25, interpolation=cv2.INTER_AREA),
    "side_light": lambda im: side_light(im),
    "dark_noisy": lambda im: np.clip(lin_to_srgb(srgb_to_lin(im) * 0.3).astype(np.float32) +
                                     np.random.default_rng(0).normal(0, 8, im.shape), 0, 255).astype(np.uint8),
    "wb_3500": lambda im: op_white_balance(im, {}, {"kelvin": 3500}, None),
}


def london_degraded_jobs():
    info = {r["face_id"]: r for r in csv.DictReader(open(LON / "london_faces_info.csv"))}
    out = V2 / "london_degraded"
    out.mkdir(parents=True, exist_ok=True)
    jobs = []
    files = sorted((LON / "images" / "neutral_front").glob("*.jpg"))[::3]
    for jp in files:
        sid = jp.stem.split("_")[0]
        sex = info.get(sid, {}).get("face_gender", "unspecified")
        rgb = cv2.cvtColor(cv2.imread(str(jp)), cv2.COLOR_BGR2RGB)
        for name, fn in DEGR.items():
            dst = out / f"{jp.stem}__{name}"
            if fn in ("jpeg15", "jpeg8"):
                q = 15 if fn == "jpeg15" else 8
                dst = dst.with_suffix(".jpg")
                cv2.imwrite(str(dst), cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, q])
            else:
                dst = dst.with_suffix(".png")
                cv2.imwrite(str(dst), cv2.cvtColor(fn(rgb), cv2.COLOR_RGB2BGR))
            jobs.append({"job_id": f"london_degr/{jp.stem}/{name}", "paths": [str(dst)],
                         "options": {"sex_presentation": sex if sex in ("male", "female") else "unspecified"},
                         "meta": {"set": "london_degraded", "subject": sid, "condition": name, "sex": sex}})
    return jobs


HELDOUT_V1_EXPS = ("yaw_sweep", "pitch_sweep", "roll_sweep", "camera_height", "distance_dolly", "distance_fixed_26mm",
                   "distance_fixed_77mm", "focal_sweep", "scenario_selfie_armslength", "scenario_webcam",
                   "scenario_portrait_tele", "scenario_mirror_selfie", "crop_equivalence")


def heldout_jobs():
    jobs = []
    ds = Dataset("heldout")
    for r in ds.records():
        if r.experiment not in HELDOUT_V1_EXPS:
            continue
        if r.experiment in ("pitch_sweep", "roll_sweep") and list(r.params.values())[0] == 0:
            continue
        jobs.append({"job_id": f"heldout/noexif/{r.item_id}", "paths": [str(r.image_path)], "options": {"sex_presentation": "male"},
                     "meta": {"set": "heldout", "split": "heldout", "item_id": r.item_id, "exif": False}})
    ds2 = Dataset("heldout_v2")
    for r in ds2.records():
        jobs.append({"job_id": f"heldout_v2/noexif/{r.item_id}", "paths": [str(r.image_path)], "options": {"sex_presentation": "male"},
                     "meta": {"set": "heldout_v2", "split": "heldout_v2", "item_id": r.item_id, "exif": False}})
        f35 = r.d.get("f35_effective_image") or r.d.get("f35_effective_render")
        W, H = r.d["image_size"]
        dst = with_exif(r.image_path, V2 / "exif_copies" / r.item_id, f35, W, H)
        jobs.append({"job_id": f"heldout_v2/exif/{r.item_id}", "paths": [str(dst)], "options": {"sex_presentation": "male"},
                     "meta": {"set": "heldout_v2", "split": "heldout_v2", "item_id": r.item_id, "exif": True, "exif_f35": round(f35)}})
    return jobs


def write(jobs, name):
    p = V2 / f"jobs_{name}.jsonl"
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w") as f:
        for j in jobs:
            f.write(json.dumps(j) + "\n")
    print(name, len(jobs), p)


if __name__ == "__main__":
    import sys
    what = sys.argv[1:] or ["london", "london_degraded", "heldout"]
    if "london" in what:
        write(london_jobs(), "london")
    if "london_degraded" in what:
        write(london_degraded_jobs(), "london_degraded")
    if "heldout" in what:
        write(heldout_jobs(), "heldout")
