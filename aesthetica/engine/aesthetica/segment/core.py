"""segment(img, face) -> MaskSet: pixel classes (MediaPipe multiclass selfie + hair segmenter) and mesh regions.

Strategy
--------
* The multiclass selfie model works at 256x256 internally; on a full high-resolution photo a face may occupy only a
  few dozen model pixels. We therefore run it three times and blend:
    1. global pass on the whole image (context far from the face),
    2. context pass on a square crop of 3.5 x face size around the face,
    3. tight pass on a 2.2 x face-size crop (face ~45% of the model input -> ~115 model px across the face),
  The tight result is feathered into the context result (linear ramp over the outer 15% of the tight crop, except
  along image borders), the context result into the global one. Crops are clipped to the image (no padding:
  black padding was observed to be classified as "clothes"). Crop factors were chosen by visual comparison of
  1.4/2.0/2.6/3.4/full-image crops on dev faces (validation/out/quality_dev/seg_cropfactor.jpg): 1.4 over-extends
  hair and confuses neck/face; >=2.0 is stable.
* The hair segmenter (2-class, 512x512 input) is run on a 2.6 x face-size crop. In dev checks it labels beards as
  hair (the multiclass model labels beards as face-skin) but misses some dyed (blue) hair and short dark beards on
  dark skin; it also fires on fur collars. Both hair estimates are kept separately (``hair`` and ``hair_segmenter``).
* All masks live on an ROI grid (square of 3.2 x face size around the face, clipped to the image, at most
  1024 px on its longest side). ``MaskSet[name]`` materialises a full-image HxW float32 mask on demand; quality code
  uses ``roi_mask`` / ``resample`` to avoid allocating full-resolution arrays for large photos.
"""
from __future__ import annotations
import time
from collections.abc import Mapping
from typing import Iterator, Optional

import numpy as np

from aesthetica.types import FaceObservation, ImageInput
from . import models, regions

ROI_FACTOR = 3.2
ROI_MAX_SIDE = 1024
TIGHT_FACTOR = 2.2
CONTEXT_FACTOR = 3.5
HAIR_FACTOR = 2.6
GLOBAL_MAX_SIDE = 512
SEG_INPUT_MAX_SIDE = 1024   # crops are area-downscaled to this before the segmenters (models work at 256/512 px);
                            # no effect for crops <= 1024 px. None = previous behaviour (full-resolution crops).

SEG_CLASSES = models.MULTICLASS_LABELS


class MaskSet(Mapping):
    """Read-only mapping name -> mask. ``masks[name]`` returns a full-image HxW float32 array in [0, 1].

    Attributes: image_shape (H, W), roi (x0, y0, x1, y1) image px, scale (ROI grid px per image px),
    meta (models, timings, crop boxes, kinds of each mask).
    """

    def __init__(self, image_shape, roi, scale, roi_masks: dict, global_masks: dict, global_scale: float, meta: dict):
        self.image_shape = tuple(int(v) for v in image_shape[:2])
        self.roi = tuple(int(v) for v in roi)
        self.scale = float(scale)
        self._roi = roi_masks              # name -> uint8 or float16 array on the ROI grid
        self._global = global_masks        # name -> float16 small full-image array
        self._gscale = float(global_scale)
        self.meta = meta

    # Mapping protocol -------------------------------------------------------------------------------------------
    def __iter__(self) -> Iterator[str]:
        seen = list(self._roi.keys())
        return iter(seen + [k for k in self._global if k not in self._roi])

    def __len__(self) -> int:
        return len(set(self._roi) | set(self._global))

    def __contains__(self, k) -> bool:
        return k in self._roi or k in self._global

    def __getitem__(self, name: str) -> np.ndarray:
        import cv2
        H, W = self.image_shape
        if name not in self:
            raise KeyError(name)
        if name in self._global:
            full = cv2.resize(self._global[name].astype(np.float32), (W, H), interpolation=cv2.INTER_LINEAR)
        else:
            full = np.zeros((H, W), np.float32)
        if name in self._roi:
            x0, y0, x1, y1 = self.roi
            full[y0:y1, x0:x1] = self.resample(name, (x0, y0, x1, y1), (y1 - y0, x1 - x0))
        return full

    # Efficient access ------------------------------------------------------------------------------------------
    def roi_mask(self, name: str) -> np.ndarray:
        """Mask on the ROI grid (float32). Falls back to the resampled global mask."""
        if name in self._roi:
            a = self._roi[name]
            return a.astype(np.float32) / 255.0 if a.dtype == np.uint8 else a.astype(np.float32)
        x0, y0, x1, y1 = self.roi
        h, w = self.roi_shape
        return self.resample(name, self.roi, (h, w))

    @property
    def roi_shape(self) -> tuple[int, int]:
        a = next(iter(self._roi.values()), None)
        if a is not None:
            return a.shape[:2]
        x0, y0, x1, y1 = self.roi
        return (max(1, round((y1 - y0) * self.scale)), max(1, round((x1 - x0) * self.scale)))

    def resample(self, name: str, box: tuple, out_shape: tuple[int, int]) -> np.ndarray:
        """Mask sampled on an arbitrary image-px box (x0,y0,x1,y1) with output grid shape (h, w)."""
        import cv2
        x0, y0, x1, y1 = [float(v) for v in box]
        h, w = int(out_shape[0]), int(out_shape[1])
        out = np.zeros((h, w), np.float32)
        if name in self._global:
            g = self._global[name].astype(np.float32)
            sx = (x1 - x0) / w * self._gscale
            sy = (y1 - y0) / h * self._gscale
            M = np.array([[sx, 0, x0 * self._gscale + 0.5 * sx - 0.5], [0, sy, y0 * self._gscale + 0.5 * sy - 0.5]])
            out = cv2.warpAffine(g, M, (w, h), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP,
                                 borderMode=cv2.BORDER_REPLICATE)
        if name in self._roi:
            a = self.roi_mask(name)
            rx0, ry0 = self.roi[0], self.roi[1]
            sx = (x1 - x0) / w * self.scale
            sy = (y1 - y0) / h * self.scale
            M = np.array([[sx, 0, (x0 - rx0) * self.scale + 0.5 * sx - 0.5],
                          [0, sy, (y0 - ry0) * self.scale + 0.5 * sy - 0.5]])
            r = cv2.warpAffine(a, M, (w, h), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP,
                               borderMode=cv2.BORDER_CONSTANT, borderValue=-1.0)
            inside = r >= 0
            out = np.where(inside, r, out)
        return out

    def kind(self, name: str) -> str:
        return self.meta.get("mask_kind", {}).get(name, "unknown")


def _rgb(img) -> np.ndarray:
    a = img.rgb if isinstance(img, ImageInput) else np.asarray(img)
    if a.ndim == 2:
        a = np.repeat(a[..., None], 3, axis=2)
    return np.ascontiguousarray(a[..., :3], dtype=np.uint8)    # no copy when already contiguous uint8 RGB


def _box(cx, cy, side, W, H):
    h = side / 2
    x0, y0 = int(np.floor(max(0, cx - h))), int(np.floor(max(0, cy - h)))
    x1, y1 = int(np.ceil(min(W, cx + h))), int(np.ceil(min(H, cy + h)))
    return x0, y0, max(x1, x0 + 1), max(y1, y0 + 1)


def _feather(box, W, H, frac=0.15):
    """Weight map over a crop box: 1 in the interior, linear ramp to 0 over `frac` of the side, no ramp on image
    borders (nothing exists beyond them)."""
    x0, y0, x1, y1 = box
    w, h = x1 - x0, y1 - y0
    rx, ry = max(1.0, frac * w), max(1.0, frac * h)
    xs = np.arange(w) + 0.5
    ys = np.arange(h) + 0.5
    wx = np.ones(w)
    wy = np.ones(h)
    if x0 > 0:
        wx = np.minimum(wx, xs / rx)
    if x1 < W:
        wx = np.minimum(wx, (w - xs) / rx)
    if y0 > 0:
        wy = np.minimum(wy, ys / ry)
    if y1 < H:
        wy = np.minimum(wy, (h - ys) / ry)
    return np.clip(np.outer(wy, wx), 0, 1).astype(np.float32)


def _crop_on_grid(prob: np.ndarray, box, roi, scale, grid_shape):
    """Place a crop-resolution probability map (h,w,C) onto the ROI grid. Returns (grid (gh,gw,C), coverage (gh,gw))."""
    import cv2
    gh, gw = grid_shape
    x0, y0, x1, y1 = box
    ch, cw = prob.shape[:2]
    sx = (x1 - x0) / cw
    sy = (y1 - y0) / ch
    # grid pixel (u,v) -> image (roi0 + (u+0.5)/scale) -> crop px ((img - x0)/sx - 0.5)
    M = np.array([[1 / (scale * sx), 0, (roi[0] - x0) / sx + 0.5 / (scale * sx) - 0.5],
                  [0, 1 / (scale * sy), (roi[1] - y0) / sy + 0.5 / (scale * sy) - 0.5]])
    C = prob.shape[2]
    out = np.zeros((gh, gw, C), np.float32)
    for c in range(0, C, 4):
        chunk = np.ascontiguousarray(prob[..., c:c + 4])
        r = cv2.warpAffine(chunk, M, (gw, gh), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP,
                           borderMode=cv2.BORDER_CONSTANT, borderValue=0)
        if r.ndim == 2:
            r = r[..., None]
        out[..., c:c + 4] = r
    ones = np.ones((ch, cw), np.float32)
    cov = cv2.warpAffine(ones, M, (gw, gh), flags=cv2.INTER_NEAREST | cv2.WARP_INVERSE_MAP,
                         borderMode=cv2.BORDER_CONSTANT, borderValue=0)
    return out, cov


def _face_geometry(face: FaceObservation):
    L = np.asarray(face.landmarks, dtype=np.float64)
    P = L[regions.FACE_OVAL, :2]
    x0, y0 = P.min(0)
    x1, y1 = P.max(0)
    S = float(max(x1 - x0, y1 - y0))
    cx, cy = float((x0 + x1) / 2), float((y0 + y1) / 2)
    return L, S, cx, cy


def segment(img, face: Optional[FaceObservation] = None) -> MaskSet:
    """Segment an image around one face (contract entry point: aesthetica.segment.segment(img, face)).

    Returns a MaskSet (Mapping name -> HxW float32 in [0,1]) with keys:
      pixel classes: background, hair, body_skin, face_skin, clothes, other  (multiclass selfie model)
                     hair_segmenter (2-class hair model; also labels beards)
      mesh regions:  see aesthetica.segment.regions (forehead, brow_r/l, eye_r/l, eye_open_r/l, under_eye_r/l,
                     nose, cheek_r/l, temple_r/l, upper_lip, lips, mouth_aperture, chin, jaw_zone, unions
                     brows/eyes/under_eyes/cheeks/temples, derived hairline_band/jawline_band/neck/face_oval)
    With face=None only the pixel classes from the global pass are returned.
    """
    import cv2
    t0 = time.time()
    rgb = _rgb(img)
    H, W = rgb.shape[:2]
    timings = {}
    mask_kind = {}

    # ---- global pass ----
    gs = min(1.0, 1024 / max(H, W))
    small = cv2.resize(rgb, (max(1, round(W * gs)), max(1, round(H * gs))), interpolation=cv2.INTER_AREA) if gs < 1 else rgb
    gprob = models.run(models.MULTICLASS_MODEL, small)
    gstore = min(1.0, GLOBAL_MAX_SIDE / max(H, W))
    gsz = (max(1, round(W * gstore)), max(1, round(H * gstore)))
    if gprob.ndim == 2:
        gprob = gprob[..., None]
    if gprob.shape[:2] != (gsz[1], gsz[0]):   # per channel: cv2.resize supports at most 4 channels
        gprob_s = np.stack([cv2.resize(np.ascontiguousarray(gprob[..., c]), gsz, interpolation=cv2.INTER_AREA)
                            for c in range(gprob.shape[2])], axis=-1)
    else:
        gprob_s = gprob
    global_masks = {name: gprob_s[..., i].astype(np.float16) for i, name in enumerate(SEG_CLASSES)}
    for n in SEG_CLASSES:
        mask_kind[n] = "model_probability"
    timings["global_pass_s"] = round(time.time() - t0, 3)

    meta = {"models": [models.model_info(models.MULTICLASS_MODEL)], "timings": timings, "mask_kind": mask_kind,
            "passes": {"global": [0, 0, W, H]}}
    if face is None:
        return MaskSet((H, W), (0, 0, W, H), gstore, {}, global_masks, gstore, meta)

    L, S, cx, cy = _face_geometry(face)
    roi = _box(cx, cy + 0.1 * S, ROI_FACTOR * S, W, H)
    rw, rh = roi[2] - roi[0], roi[3] - roi[1]
    scale = min(1.0, ROI_MAX_SIDE / max(rw, rh))
    grid = (max(1, round(rh * scale)), max(1, round(rw * scale)))

    # global result on the ROI grid
    gm = MaskSet((H, W), roi, scale, {}, {k: v for k, v in global_masks.items()}, gstore, {})
    acc = np.stack([gm.resample(n, roi, grid) for n in SEG_CLASSES], axis=-1)

    t1 = time.time()
    for label, factor, yoff in (("context", CONTEXT_FACTOR, 0.1), ("tight", TIGHT_FACTOR, 0.05)):
        box = _box(cx, cy + yoff * S, factor * S, W, H)
        crop = rgb[box[1]:box[3], box[0]:box[2]]
        if min(crop.shape[:2]) < 8:
            continue
        p = models.run(models.MULTICLASS_MODEL, crop, max_side=SEG_INPUT_MAX_SIDE)
        g, cov = _crop_on_grid(p, box, roi, scale, grid)
        fw = _crop_on_grid(_feather(box, W, H)[..., None], box, roi, scale, grid)[0][..., 0] * cov
        acc = acc * (1 - fw[..., None]) + g * fw[..., None]
        meta["passes"][label] = list(box)
    acc /= np.clip(acc.sum(-1, keepdims=True), 1e-6, None)
    timings["face_passes_s"] = round(time.time() - t1, 3)

    roi_masks: dict[str, np.ndarray] = {n: acc[..., i].astype(np.float16) for i, n in enumerate(SEG_CLASSES)}

    # ---- hair segmenter ----
    t2 = time.time()
    try:
        hbox = _box(cx, cy, HAIR_FACTOR * S, W, H)
        hp = models.run(models.HAIR_MODEL, rgb[hbox[1]:hbox[3], hbox[0]:hbox[2]], max_side=SEG_INPUT_MAX_SIDE)
        hg, hcov = _crop_on_grid(hp[..., 1:2], hbox, roi, scale, grid)
        roi_masks["hair_segmenter"] = (hg[..., 0] * hcov).astype(np.float16)
        mask_kind["hair_segmenter"] = "model_probability"
        meta["passes"]["hair"] = list(hbox)
        meta["models"].append(models.model_info(models.HAIR_MODEL))
    except FileNotFoundError as e:
        meta["hair_segmenter_error"] = str(e)
    timings["hair_pass_s"] = round(time.time() - t2, 3)

    # ---- mesh regions ----
    t3 = time.time()
    polys = regions.region_polygons(L)
    for name, m in regions.rasterize(polys, roi, scale, grid).items():
        roi_masks[name] = np.round(m * 255).astype(np.uint8)
        mask_kind[name] = "landmark_extrapolated" if name in ("hairline_band", "jawline_band", "neck") else "landmark_polygon"
    timings["regions_s"] = round(time.time() - t3, 3)
    timings["total_s"] = round(time.time() - t0, 3)
    meta["face_size_px"] = S
    meta["polygons"] = {k: [p.tolist() for p in v] for k, v in polys.items()}
    return MaskSet((H, W), roi, scale, roi_masks, global_masks, gstore, meta)
