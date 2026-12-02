"""Debug overlays for visual verification of segmentation and region polygons (dev tool; writes PNGs)."""
from __future__ import annotations
import numpy as np

CLASS_COLORS = {"background": (90, 90, 90), "hair": (220, 30, 30), "body_skin": (255, 170, 0),
                "face_skin": (0, 200, 0), "clothes": (40, 40, 230), "other": (255, 0, 255)}
REGION_COLORS = {
    "forehead": (255, 200, 0), "hairline_band": (255, 90, 0), "brow_r": (120, 60, 20), "brow_l": (120, 60, 20),
    "eye_r": (0, 220, 255), "eye_l": (0, 220, 255), "under_eye_r": (170, 0, 255), "under_eye_l": (170, 0, 255),
    "nose": (255, 255, 0), "cheek_r": (0, 255, 120), "cheek_l": (0, 255, 120), "temple_r": (0, 120, 255),
    "temple_l": (0, 120, 255), "upper_lip": (255, 0, 120), "lips": (255, 0, 0), "chin": (0, 160, 160),
    "jaw_zone": (140, 140, 255), "jawline_band": (255, 255, 255), "neck": (200, 120, 200),
    "face_oval": (255, 255, 255),
}


def _roi_rgb(img_rgb, masks):
    import cv2
    x0, y0, x1, y1 = masks.roi
    h, w = masks.roi_shape
    return cv2.resize(img_rgb[y0:y1, x0:x1], (w, h), interpolation=cv2.INTER_AREA)


def class_overlay(img_rgb: np.ndarray, masks) -> np.ndarray:
    base = _roi_rgb(img_rgb, masks).astype(np.float32)
    P = np.stack([masks.roi_mask(n) for n in CLASS_COLORS], -1)
    col = P @ np.array(list(CLASS_COLORS.values()), np.float32)
    return (0.45 * base + 0.55 * col).clip(0, 255).astype(np.uint8)


def hair_overlay(img_rgb: np.ndarray, masks) -> np.ndarray:
    base = _roi_rgb(img_rgb, masks).astype(np.float32)
    a = masks.roi_mask("hair")[..., None]
    b = masks.roi_mask("hair_segmenter")[..., None] if "hair_segmenter" in masks else np.zeros_like(a)
    out = base * (1 - 0.6 * np.maximum(a, b)) + 0.6 * (a * np.array([255, 0, 0]) + b * np.array([0, 0, 255]))
    return out.clip(0, 255).astype(np.uint8)


def region_overlay(img_rgb: np.ndarray, masks, names=None) -> np.ndarray:
    import cv2
    base = _roi_rgb(img_rgb, masks).astype(np.float32)
    names = names or [n for n in REGION_COLORS if n in masks]
    out = base.copy()
    for n in names:
        m = masks.roi_mask(n)[..., None]
        out = out * (1 - 0.35 * m) + 0.35 * m * np.array(REGION_COLORS[n], np.float32)
    out = out.clip(0, 255).astype(np.uint8)
    for n in names:
        m = (masks.roi_mask(n) > 0.5).astype(np.uint8)
        cnts, _ = cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        cv2.drawContours(out, cnts, -1, REGION_COLORS[n], 1, lineType=cv2.LINE_AA)
    return out


def save_panel(path, panels: list[np.ndarray], height: int = 512):
    import cv2
    ims = [cv2.resize(p, (int(p.shape[1] * height / p.shape[0]), height)) for p in panels]
    cv2.imwrite(str(path), cv2.cvtColor(np.hstack(ims), cv2.COLOR_RGB2BGR))
