"""Calibration sources: harness renders (ground-truth light/pose) and synthetic dev faces, with cached landmarks.

All sources are synthetic (CC-BY head-scan renders, StyleGAN2 / text-to-image faces); no real-person photos.
"""
from __future__ import annotations
import glob
import pickle
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from aesthetica.paths import repo_root
from . import harness as H
from . import devdetect

OUT = repo_root() / "validation" / "out" / "quality_dev"
RENDERS = OUT / "renders"
CACHE = OUT / "cache"
DEV = repo_root() / "data" / "dev_faces"


@dataclass
class Source:
    name: str
    rgb: np.ndarray
    face: object
    kind: str           # "harness" | "dev"
    meta: dict


def _add_sensor_noise(rgb: np.ndarray, sd: float, seed: int) -> np.ndarray:
    rng = np.random.default_rng(seed)
    return np.clip(rgb.astype(np.float32) + rng.normal(0, sd, rgb.shape), 0, 255).round().astype(np.uint8)


def harness_views() -> list[dict]:
    return [dict(name="src_front_2048", W=2048, H=2048, f35=85, dist=1.0, yaw=0, pitch=0, roll=0,
                 light=H.light_from_angles(-20, 25), keyI=2.0, ambI=0.6),
            dict(name="src_yaw25_1536", W=1536, H=1536, f35=85, dist=1.0, yaw=25, pitch=-5, roll=0,
                 light=H.light_from_angles(30, 30), keyI=2.0, ambI=0.6),
            dict(name="src_side_1536", W=1536, H=1536, f35=50, dist=0.8, yaw=-10, pitch=5, roll=3,
                 light=H.light_from_angles(-60, 15), keyI=2.2, ambI=0.5)]


DEV_FILES = ["tpdne_1.jpg", "tpdne_2.jpg", "tpdne_3.jpg", "tpdne_5.jpg", "tpdne_13.jpg", "tpdne_21.jpg",
             "quality_sfhq_t2i/sfhq_t2i_FLUX1_dev_image_0000129.jpg", "quality_sfhq_t2i/sfhq_t2i_FLUX1_dev_image_0001799.jpg",
             "quality_sfhq_t2i/sfhq_t2i_FLUX1_pro_image_0000753.jpg", "quality_sfhq_t2i/sfhq_t2i_FLUX1_pro_image_0001256.jpg",
             "quality_sfhq_t2i/sfhq_t2i_SDXL_image_0012281.jpg", "quality_sfhq_t2i/sfhq_t2i_FLUX1_dev_image_0003728.jpg"]


def load_sources(include_dev: bool = True, sensor_noise: float = 1.0) -> list[Source]:
    CACHE.mkdir(parents=True, exist_ok=True)
    out = []
    views = harness_views()
    paths = H.render(views, RENDERS)
    items = [(v["name"], p, "harness", v) for v, p in zip(views, paths)]
    if include_dev:
        for f in DEV_FILES:
            p = DEV / f
            if p.exists():
                items.append((Path(f).stem, p, "dev", {}))
    for i, (name, p, kind, meta) in enumerate(items):
        if kind == "harness":
            rgb = _add_sensor_noise(H.load_rgb(p), sensor_noise, i) if sensor_noise > 0 else H.load_rgb(p)
        else:
            rgb = cv2.cvtColor(cv2.imread(str(p)), cv2.COLOR_BGR2RGB)
        cp = CACHE / f"{name}_face.pkl"
        if cp.exists():
            face = pickle.loads(cp.read_bytes())
        else:
            fs = devdetect.detect(rgb)
            if not fs:
                continue
            face = fs[0]
            cp.write_bytes(pickle.dumps(face))
        out.append(Source(name, rgb, face, kind, meta))
    return out
