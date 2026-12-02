"""Write region / segmentation overlay PNGs for visual verification (validation/out/quality_dev/overlays/).

python -m aesthetica.quality.calibration.overlays
"""
from __future__ import annotations
import glob

import cv2

from aesthetica.segment import segment, overlay
from . import devdetect, harness as H
from .sources import OUT, RENDERS, DEV


def main():
    out = OUT / "overlays"
    out.mkdir(parents=True, exist_ok=True)
    files = [RENDERS / "src_front_2048.png", RENDERS / "src_yaw25_1536.png"]
    files += [DEV / f for f in ("quality_sfhq_t2i/sfhq_t2i_FLUX1_dev_image_0003699.jpg",
                                "quality_sfhq_t2i/sfhq_t2i_FLUX1_pro_image_0001725.jpg",
                                "quality_sfhq_t2i/sfhq_t2i_FLUX1_dev_image_0002261.jpg",
                                "quality_sfhq_t2i/sfhq_t2i_SDXL_image_0001092.jpg",
                                "tpdne_2.jpg", "tpdne_13.jpg")]
    for p in files:
        if not p.exists():
            continue
        rgb = H.load_rgb(p) if p.suffix == ".png" else cv2.cvtColor(cv2.imread(str(p)), cv2.COLOR_BGR2RGB)
        fs = devdetect.detect(rgb)
        if not fs:
            continue
        m = segment(rgb, fs[0])
        overlay.save_panel(out / f"{p.stem}.png", [overlay.region_overlay(rgb, m), overlay.class_overlay(rgb, m),
                                                    overlay.hair_overlay(rgb, m)])
        print(p.stem)


if __name__ == "__main__":
    main()
