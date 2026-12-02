"""Overlay geometry for annotated photos (renderer-independent).

Produces, in analysis-image pixel coordinates, the feature contours, landmark points and measurement construction
lines (from each measurement's registry ``compute_params``) for one full-face figure and per-region crops. The PDF
and HTML renderers draw this geometry as *vector* graphics on top of the (raster) photo, so lines stay sharp.

Nothing here measures anything: values shown next to construction lines are the engine's reported values.
"""
from __future__ import annotations

import logging
from typing import Optional

import numpy as np

from . import refdata

log = logging.getLogger("aesthetica.report")

# MediaPipe Face Landmarker feature contours as polylines (topology constants of the 478-point mesh).
CONTOURS = {
    "oval": [[10, 338, 297, 332, 284, 251, 389, 356, 454, 323, 361, 288, 397, 365, 379, 378, 400, 377, 152, 148,
              176, 149, 150, 136, 172, 58, 132, 93, 234, 127, 162, 21, 54, 103, 67, 109, 10]],
    "eyes": [[263, 249, 390, 373, 374, 380, 381, 382, 362], [263, 466, 388, 387, 386, 385, 384, 398, 362],
             [33, 7, 163, 144, 145, 153, 154, 155, 133], [33, 246, 161, 160, 159, 158, 157, 173, 133]],
    "brows": [[276, 283, 282, 295, 285], [300, 293, 334, 296, 336], [46, 53, 52, 65, 55], [70, 63, 105, 66, 107]],
    "lips": [[61, 146, 91, 181, 84, 17, 314, 405, 321, 375, 291], [61, 185, 40, 39, 37, 0, 267, 269, 270, 409, 291],
             [78, 95, 88, 178, 87, 14, 317, 402, 318, 324, 308], [78, 191, 80, 81, 82, 13, 312, 311, 310, 415, 308]],
    "nose": [[168, 6, 197, 195, 5, 4, 1, 19, 94, 2],
             [98, 97, 2, 326, 327, 294, 278, 344, 440, 275, 4, 45, 220, 115, 48, 64, 98]],
}
IRIS = ((468, 469, 471), (473, 474, 476))  # centre, horizontal extremes

# Figure groups: (key, title, measurement regions, contour keys, aspect w/h)
FIGURE_GROUPS = (
    ("proportions", "Proportions & face outline",
     {"overall", "upper_face", "forehead", "hairline", "temples", "midface", "lower_face", "cheekbones", "jaw"},
     ("oval", "eyes", "brows", "nose", "lips"), 0.8),
    ("eyes", "Eyes & eyebrows", {"eyes", "brows", "periorbital"}, ("eyes", "brows"), 2.0),
    ("nose", "Nose", {"nose"}, ("nose",), 1.0),
    ("mouth", "Lips, mouth & chin", {"lips", "mouth", "philtrum", "chin", "smile"}, ("lips",), 1.3),
)
MAX_ITEMS_PER_FIGURE = 5
_REL_RANK = {"high": 0, "moderate": 1, "low": 2}
_PAIR_KEYS = (("a", "b"), ("a1", "b1"), ("a2", "b2"), ("medial", "lateral"), ("top", "bottom"), ("upper", "lower"),
              ("point_r", "point_l"))


def landmarks_array(inp: dict) -> Optional[np.ndarray]:
    lm = inp.get("landmarks")
    if not lm:
        return None
    try:
        a = np.asarray([[np.nan if v is None else v for v in p] for p in lm], dtype=np.float64)
    except (TypeError, ValueError):
        return None
    if a.ndim != 2 or a.shape[0] < 468 or a.shape[1] < 2:
        return None
    if a.shape[1] == 2:
        a = np.concatenate([a, np.zeros((a.shape[0], 1))], axis=1)
    return a


def spec_segments(spec: dict) -> list[list[str]]:
    """Construction polylines (lists of anatomical landmark ids) for one measurement spec."""
    segs: list[list[str]] = []

    def add(ids):
        ids = [i for i in ids if isinstance(i, str)]
        if len(ids) >= 2 and ids not in segs:
            segs.append(ids)

    def walk(o):
        if not isinstance(o, dict):
            return
        if isinstance(o.get("pts"), list):
            add(o["pts"])
        if all(isinstance(o.get(k), str) for k in ("a", "vertex", "b")):
            add([o["a"], o["vertex"], o["b"]])
        else:
            for ka, kb in _PAIR_KEYS:
                va, vb = o.get(ka), o.get(kb)
                if isinstance(va, str) and isinstance(vb, str):
                    add([va, vb])
                elif isinstance(va, list) and isinstance(vb, list):
                    add(va)
                    add(vb)
        for v in o.values():
            if isinstance(v, dict):
                walk(v)

    walk(spec.get("compute_params") or {})
    lmap = refdata.landmark_map()
    mirrored = []
    for s in segs:
        if all(i.endswith("_r") for i in s):
            m = [i[:-2] + "_l" for i in s]
            if all(i in lmap for i in m) and m not in segs:
                mirrored.append(m)
    return segs + mirrored


class _Resolver:
    """Anatomical landmark id -> image px, via the measurement module's frame logic (falls back to simple
    index/midpoint/mean constructions if that module is unavailable)."""

    def __init__(self, L: np.ndarray):
        self.L = L
        self.cache: dict = {}
        self.frame = None
        try:
            from ..measure.landmarks import FaceFrame
            self.frame = FaceFrame(L[None, :, :3], kind="image")
        except Exception as e:  # noqa: BLE001
            log.debug("report: FaceFrame unavailable (%s); using simple landmark constructions", e)

    def __call__(self, lid: str) -> Optional[tuple[float, float]]:
        if lid in self.cache:
            return self.cache[lid]
        pt = None
        try:
            if self.frame is not None:
                p = self.frame.raw_point(lid)[0]
                if np.isfinite(p[:2]).all():
                    pt = (float(p[0]), float(p[1]))
            else:
                pt = self._simple(lid)
        except Exception:  # noqa: BLE001 - not_available / unknown landmark
            pt = None
        self.cache[lid] = pt
        return pt

    def _simple(self, lid: str):
        c = (refdata.landmark_map().get(lid) or {}).get("mediapipe_construction") or {}
        t = c.get("type")
        if t == "index":
            p = self.L[int(c["index"])]
        elif t in ("midpoint", "mean"):
            p = self.L[[int(i) for i in c["indices"]]].mean(axis=0)
        else:
            return None
        return (float(p[0]), float(p[1])) if np.isfinite(p[:2]).all() else None


def _box_around(pts: np.ndarray, pad: float, aspect: float, min_w: float, W: float, H: float):
    x0, y0 = np.nanmin(pts, axis=0)
    x1, y1 = np.nanmax(pts, axis=0)
    w, h = (x1 - x0) * (1 + 2 * pad), (y1 - y0) * (1 + 2 * pad)
    w = max(w, min_w)
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    if w / max(h, 1e-6) < aspect:
        w = h * aspect
    else:
        h = w / aspect
    # shift inside the image where possible (keep size)
    bx0, by0 = cx - w / 2, cy - h / 2
    if W:
        bx0 = min(max(bx0, 0.0), max(0.0, W - w)) if w <= W else (W - w) / 2
    if H:
        by0 = min(max(by0, 0.0), max(0.0, H - h)) if h <= H else (H - h) / 2
    return [float(bx0), float(by0), float(bx0 + w), float(by0 + h)]


def build_figures(inp: dict, measurements: list[dict]) -> list[dict]:
    """Figures for one input: a full-face overview plus region crops with measurement construction lines.

    Each figure: {key, title, box:[x0,y0,x1,y1] (analysis px), contours:[[(x,y),...]], irises:[(cx,cy,r)],
    items:[{n, measurement_id, polylines:[[(x,y),...]], anchor:(x,y)}]}.
    """
    L = landmarks_array(inp)
    if L is None:
        return []
    W, H = float(inp.get("width") or 0), float(inp.get("height") or 0)
    res = _Resolver(L)
    specs = refdata.measurement_specs()
    iod = float(np.hypot(*(L[263, :2] - L[33, :2]))) or 100.0

    def contour_lines(keys):
        out = []
        for k in keys:
            for chain in CONTOURS[k]:
                pts = L[chain, :2]
                if np.isfinite(pts).all():
                    out.append([(float(x), float(y)) for x, y in pts])
        return out

    irises = []
    for c, a, b in IRIS:
        if L.shape[0] > max(c, a, b) and np.isfinite(L[[c, a, b], :2]).all():
            irises.append((float(L[c, 0]), float(L[c, 1]), float(np.hypot(*(L[a, :2] - L[b, :2])) / 2)))

    figs = []
    oval = L[CONTOURS["oval"][0], :2]
    full_box = _box_around(oval, 0.12, 0.8, iod * 2.4, W, H)
    figs.append({"key": "overview", "title": "Landmarks", "box": full_box,
                 "contours": contour_lines(("oval", "eyes", "brows", "nose", "lips")), "irises": irises, "items": []})

    usable = [m for m in measurements if m.get("value") is not None and m.get("status") != "not_measurable"]
    for key, title, regions, ckeys, aspect in FIGURE_GROUPS:
        cand = []
        for order, m in enumerate(usable):
            if m.get("region") not in regions:
                continue
            spec = specs.get(m.get("id")) or {}
            if spec.get("view") == "profile" or str(spec.get("compute_frame", "")).endswith("3d"):
                continue
            polys = []
            for seg in spec_segments(spec):
                pts = [res(i) for i in seg]
                if all(p is not None for p in pts):
                    polys.append(pts)
            if polys:
                cand.append((_REL_RANK.get(m.get("reliability"), 3), order, m, polys))
        cand.sort(key=lambda t: (t[0], t[1]))
        cont = contour_lines(ckeys)
        if key == "proportions":
            box = full_box
        else:
            cpts = np.asarray([p for c in cont for p in c]) if cont else None
            if cpts is None or not len(cpts):
                continue
            box = _box_around(cpts, 0.22, aspect, iod * (0.55 if key != "eyes" else 1.6), W, H)
        bw, bh = box[2] - box[0], box[3] - box[1]
        lim = (box[0] - 0.08 * bw, box[1] - 0.08 * bh, box[2] + 0.08 * bw, box[3] + 0.08 * bh)
        items = []
        for _, _, m, polys in cand:
            if len(items) >= MAX_ITEMS_PER_FIGURE:
                break
            if not all(lim[0] <= x <= lim[2] and lim[1] <= y <= lim[3] for pl in polys for x, y in pl):
                continue  # construction spans beyond this crop (shown in the proportions figure instead)
            p0, p1 = polys[0][0], polys[0][-1]
            items.append({"n": len(items) + 1, "measurement_id": m["id"], "polylines": polys,
                          "anchor": ((p0[0] + p1[0]) / 2, (p0[1] + p1[1]) / 2)})
        if not items:
            continue
        figs.append({"key": key, "title": title, "box": box, "contours": cont,
                     "irises": irises if key == "eyes" else [], "items": items})
    return figs
