"""Shared analysis context for quality detectors: colour conversions, face crops at canonical scale, masks."""
from __future__ import annotations
from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path
from typing import Optional

import numpy as np
import yaml

from aesthetica.types import FaceObservation, ImageInput, CameraPose
from aesthetica.segment import regions as R

_CFG = None
CANON_IOD = 100.0        # px: canonical inter-pupillary distance for scale-normalised measures (1 px ~ 0.63 mm)
FINE_IOD_MAX = 400.0     # px: cap on the inter-pupillary distance for native-scale (texture/noise) analysis


def config() -> dict:
    global _CFG
    if _CFG is None:
        with open(Path(__file__).with_name("thresholds.yaml")) as fh:
            _CFG = yaml.load(fh, Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader))
    return _CFG


def srgb_to_linear(x: np.ndarray) -> np.ndarray:
    x = np.asarray(x, np.float32)
    return np.where(x <= 0.04045, x / 12.92, ((x + 0.055) / 1.055) ** 2.4).astype(np.float32)


def luma(rgb: np.ndarray) -> np.ndarray:
    """Rec.709 luma of sRGB-encoded values, float32 in [0,1] (display-referred, used for gradients/stats)."""
    a = rgb.astype(np.float32) / 255.0
    return (0.2126 * a[..., 0] + 0.7152 * a[..., 1] + 0.0722 * a[..., 2]).astype(np.float32)


def rel_luminance(rgb: np.ndarray) -> np.ndarray:
    """Linear-light relative luminance Y in [0,1] (assumes sRGB encoding)."""
    lin = srgb_to_linear(rgb.astype(np.float32) / 255.0)
    return (0.2126 * lin[..., 0] + 0.7152 * lin[..., 1] + 0.0722 * lin[..., 2]).astype(np.float32)


def rgb_to_lab(rgb: np.ndarray) -> np.ndarray:
    """CIELAB (D65) via OpenCV's float path; L in [0,100]."""
    import cv2
    return cv2.cvtColor(rgb.astype(np.float32) / 255.0, cv2.COLOR_RGB2Lab)


def weighted_quantile(x: np.ndarray, w: np.ndarray, q) -> np.ndarray:
    x = np.asarray(x, np.float64).ravel()
    w = np.asarray(w, np.float64).ravel()
    m = w > 0
    x, w = x[m], w[m]
    if x.size == 0:
        return np.full(np.shape(q), np.nan)
    o = np.argsort(x)
    x, w = x[o], w[o]
    c = np.cumsum(w)
    c /= c[-1]
    return np.interp(q, c, x)


@dataclass
class Context:
    img: ImageInput
    face: Optional[FaceObservation]
    pose: Optional[CameraPose]
    masks: Optional[object]               # MaskSet or plain dict of full-size arrays
    cfg: dict = field(default_factory=config)

    # ---- image-level ----
    @cached_property
    def rgb(self) -> np.ndarray:
        a = np.asarray(self.img.rgb)
        if a.ndim == 2:
            a = np.repeat(a[..., None], 3, axis=2)
        return np.ascontiguousarray(a[..., :3]).astype(np.uint8)

    @property
    def H(self) -> int:
        return self.rgb.shape[0]

    @property
    def W(self) -> int:
        return self.rgb.shape[1]

    @cached_property
    def is_grayscale(self) -> bool:
        a = self.rgb[::4, ::4].astype(np.int16)
        return bool(np.abs(a[..., 0] - a[..., 1]).max() <= 2 and np.abs(a[..., 1] - a[..., 2]).max() <= 2)

    # ---- face geometry ----
    @cached_property
    def L(self) -> Optional[np.ndarray]:
        return None if self.face is None else np.asarray(self.face.landmarks, np.float64)

    @cached_property
    def scale(self) -> dict:
        return {} if self.L is None else R.face_scale(self.L)

    @cached_property
    def iod(self) -> float:
        """Scale in 'inter-pupillary px', robust to head turn: the measured iris-centre distance, unless it is
        foreshortened (< 85% of the value implied by the nasion-menton length; frontal dev faces: IPD/(nasion-menton)
        = 0.56 +- 0.03, n=36), in which case the vertical estimate is used."""
        s = self.scale
        v = s.get("iod_px", float("nan"))
        if not np.isfinite(v) or v <= 1:
            v = s.get("biocular_px", float("nan")) * 0.66   # outer-canthal ~ 1.5 x IPD (approximation)
        P = self.L[:, :2]
        vert = 0.56 * float(np.linalg.norm(P[168] - P[152]))
        if np.isfinite(vert) and v < 0.85 * vert:
            v = vert
        return float(v)

    @cached_property
    def face_size(self) -> float:
        P = self.L[R.FACE_OVAL, :2]
        return float(max(np.ptp(P[:, 0]), np.ptp(P[:, 1])))

    @cached_property
    def box(self) -> tuple[int, int, int, int]:
        """Analysis box in image px: the MaskSet ROI if available, else 3.2 x face size around the face."""
        if self.masks is not None and hasattr(self.masks, "roi") and self.face is not None:
            return tuple(int(v) for v in self.masks.roi)
        if self.face is None:
            return (0, 0, self.W, self.H)
        P = self.L[R.FACE_OVAL, :2]
        cx, cy = P.mean(0)
        h = 1.6 * self.face_size
        cy += 0.1 * self.face_size
        x0, y0 = int(max(0, cx - h)), int(max(0, cy - h))
        x1, y1 = int(min(self.W, cx + h)), int(min(self.H, cy + h))
        return (x0, y0, max(x1, x0 + 1), max(y1, y0 + 1))

    def view(self, scale_factor: float) -> "View":
        """Face box resampled by scale_factor (grid px per image px)."""
        return View(self, scale_factor)

    @cached_property
    def canon(self) -> "View":
        """Box resampled so that IOD = CANON_IOD px (up- or down-sampled)."""
        return View(self, CANON_IOD / self.iod)

    @cached_property
    def fine(self) -> "View":
        """Box at native resolution, or downsampled so that IOD <= FINE_IOD_MAX."""
        return View(self, min(1.0, FINE_IOD_MAX / self.iod))

    def has_seg(self) -> bool:
        return self.masks is not None and "face_skin" in self.masks

    def mask_on(self, name: str, box, shape) -> Optional[np.ndarray]:
        """Sample a mask (from MaskSet or a plain dict of full-size arrays) on a box grid; None if unavailable."""
        import cv2
        if self.masks is None or name not in self.masks:
            return None
        if hasattr(self.masks, "resample"):
            return self.masks.resample(name, box, shape)
        full = np.asarray(self.masks[name], np.float32)
        x0, y0, x1, y1 = box
        crop = full[int(y0):int(y1), int(x0):int(x1)]
        return cv2.resize(crop, (shape[1], shape[0]), interpolation=cv2.INTER_LINEAR)


class View:
    """A resampled analysis grid over ctx.box with lazily computed image arrays and masks."""

    def __init__(self, ctx: Context, s: float):
        self.ctx = ctx
        self.s = float(s)
        x0, y0, x1, y1 = ctx.box
        self.box = (x0, y0, x1, y1)
        self.shape = (max(4, int(round((y1 - y0) * s))), max(4, int(round((x1 - x0) * s))))
        self._cache: dict = {}

    @cached_property
    def rgb(self) -> np.ndarray:
        import cv2
        x0, y0, x1, y1 = self.box
        crop = self.ctx.rgb[y0:y1, x0:x1]
        interp = cv2.INTER_AREA if self.s < 1 else cv2.INTER_CUBIC
        if abs(self.s - 1) < 1e-6:
            return crop.copy()
        return cv2.resize(crop, (self.shape[1], self.shape[0]), interpolation=interp)

    @cached_property
    def gray(self) -> np.ndarray:
        return luma(self.rgb)

    @cached_property
    def Y(self) -> np.ndarray:
        return rel_luminance(self.rgb)

    @cached_property
    def lab(self) -> np.ndarray:
        return rgb_to_lab(self.rgb)

    def to_grid(self, pts: np.ndarray) -> np.ndarray:
        return (np.asarray(pts)[..., :2] - [self.box[0], self.box[1]]) * self.s

    @cached_property
    def landmarks(self) -> Optional[np.ndarray]:
        if self.ctx.L is None:
            return None
        L = self.ctx.L.copy()
        L[:, :2] = self.to_grid(L)
        L[:, 2] *= self.s
        return L

    def region(self, name: str) -> np.ndarray:
        """Mesh-region mask on this grid (rasterised lazily from landmarks; independent of segmentation)."""
        if self.ctx.L is None:
            return np.zeros(self.shape, np.float32)
        if "_polys" not in self._cache:
            self._cache["_polys"] = R.region_polygons(self.ctx.L)
        key = "region:" + name
        if key not in self._cache:
            polys = self._cache["_polys"]
            if name not in polys:
                return np.zeros(self.shape, np.float32)
            self._cache[key] = R.rasterize({name: polys[name]}, self.box, self.s, self.shape)[name]
        return self._cache[key]

    def seg(self, name: str) -> Optional[np.ndarray]:
        key = "seg:" + name
        if key not in self._cache:
            self._cache[key] = self.ctx.mask_on(name, self.box, self.shape)
        return self._cache[key]

    @cached_property
    def hair_prob(self) -> np.ndarray:
        """Combined hair probability: max of multiclass hair and hair segmenter (zeros if no segmentation)."""
        a = self.seg("hair")
        b = self.seg("hair_segmenter")
        if a is None and b is None:
            return np.zeros(self.shape, np.float32)
        if a is None:
            return b
        if b is None:
            return a
        return np.maximum(a, b)

    @cached_property
    def feature_mask(self) -> np.ndarray:
        """Non-skin facial features: eye openings + lid margins, brows, lips, mouth aperture, nostril zone."""
        m = np.zeros(self.shape, np.float32)
        for n in ("eye_r", "eye_l", "brow_r", "brow_l", "lips", "mouth_aperture"):
            m = np.maximum(m, self.region(n))
        # nostrils: lower part of the nose polygon around the alar base
        if self.landmarks is not None:
            import cv2
            P = self.landmarks[:, :2]
            nost = np.zeros(self.shape, np.uint8)
            hull = cv2.convexHull(np.round(P[R.NOSTRIL_ZONE]).astype(np.int32))
            cv2.fillConvexPoly(nost, hull, 1)
            m = np.maximum(m, nost.astype(np.float32))
        return m

    @cached_property
    def skin_weight(self) -> np.ndarray:
        """Soft weight of 'clean facial skin' pixels: face oval minus features, times P(face_skin) and
        (1 - P(hair)) when segmentation is available."""
        w = self.region("face_oval") * (1 - self.feature_mask)
        fs = self.seg("face_skin")
        if fs is not None:
            w = w * np.clip((fs - 0.3) / 0.4, 0, 1)
        w = w * (1 - np.clip((self.hair_prob - 0.3) / 0.4, 0, 1))
        return w.astype(np.float32)
