"""Measurement-uncertainty experiment: re-run detection + embedding on photometrically / geometrically perturbed
copies of rated photos (same person, same moment) to measure how much the model inputs move for reasons
unrelated to the face: exposure/gamma, white balance, JPEG compression, downscaling, slight blur, small in-plane
rotation and re-cropping.  Cached in data/derived/jitter.npz (landmarks + embeddings per variant).
Run: .venv/bin/python research/methodology/photo_jitter.py [--n 60]
"""
from __future__ import annotations

import argparse
import sys

import cv2
import numpy as np

from common import DERIVED, ROOT, face_table, feature_key, load_feature

sys.path.insert(0, str(ROOT / "engine"))


def perturb(rgb: np.ndarray, rng) -> tuple[np.ndarray, dict]:
    H, W = rgb.shape[:2]
    p = {"gamma": float(rng.uniform(0.8, 1.25)), "gain": float(rng.uniform(0.85, 1.15)),
         "wb": rng.uniform(0.93, 1.07, 3).tolist(), "scale": float(rng.uniform(0.45, 1.0)),
         "rot": float(rng.uniform(-4, 4)), "shift": rng.uniform(-0.04, 0.04, 2).tolist(),
         "blur": float(rng.choice([0, 0, 0.8, 1.5])), "jpeg": int(rng.integers(55, 96))}
    x = rgb.astype(np.float32) / 255.0
    x = np.clip(p["gain"] * (x ** p["gamma"]) * np.array(p["wb"], np.float32), 0, 1)
    M = cv2.getRotationMatrix2D((W / 2, H / 2), p["rot"], 1.0)
    M[:, 2] += np.array(p["shift"]) * [W, H]
    x = cv2.warpAffine(x, M, (W, H), borderMode=cv2.BORDER_REFLECT)
    if p["blur"] > 0:
        x = cv2.GaussianBlur(x, (0, 0), p["blur"])
    x = cv2.resize(x, (int(W * p["scale"]), int(H * p["scale"])), interpolation=cv2.INTER_AREA)
    u8 = (x * 255 + 0.5).astype(np.uint8)
    ok, buf = cv2.imencode(".jpg", cv2.cvtColor(u8, cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, p["jpeg"]])
    out = cv2.cvtColor(cv2.imdecode(buf, cv2.IMREAD_COLOR), cv2.COLOR_BGR2RGB)
    return out, p


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=60)
    ap.add_argument("--k", type=int, default=6)
    a = ap.parse_args()
    from aesthetica.aesthetics import appearance as A
    from aesthetica.detect import detect_faces
    from aesthetica.io import load_image
    from aesthetica.types import ImageInput
    ft = face_table()
    rng = np.random.default_rng(5)
    pick = ft.groupby(["dataset", "sex"], group_keys=False).apply(lambda d: d.sample(a.n // 4, random_state=3))
    sess = A._session(threads=2)
    keys, var, lms, embs, params = [], [], [], [], []
    for _, r in pick.iterrows():
        key = feature_key(r["dataset"], r["face_id"])
        js, arr = load_feature(key)
        if js is None:
            continue
        img = load_image(str(ROOT / js["path"]))
        for k in range(a.k):
            rgb, p = perturb(img.rgb, rng)
            im2 = ImageInput(input_id="j", kind="image", source_path="", rgb=rgb, exif={})
            faces = detect_faces(im2, tta=4)
            if not faces:
                continue
            lm = faces[0].landmarks
            # map landmarks back to the original frame is unnecessary: all features are similarity invariant
            keys.append(key)
            var.append(k)
            lms.append(lm.astype(np.float32))
            embs.append(A.embed_face(rgb, lm, sess).astype(np.float32))
            params.append(p)
        print(key, flush=True)
    np.savez_compressed(DERIVED / "jitter.npz", keys=np.array(keys), var=np.array(var), lms=np.stack(lms),
                        embs=np.stack(embs), params=np.array([str(p) for p in params]))


if __name__ == "__main__":
    main()
