"""Video analysis: efficient screening, tracking, per-frame quality, redundancy handling and informative frame
selection (see video/README.md).

Entry points (docs/ARCHITECTURE.md §8):
    select_frames(frames, faces, poses, qualities) -> Selection
    analyze_video(path, max_frames=8, video_id="vid0", ...) -> VideoAnalysis   # screening + selection + full-res decode

Long videos are never decoded at full resolution frame by frame: screening runs on reduced-resolution frames
(<= 6 fps, <= 240 frames), and only short windows around the chosen frames are decoded at full resolution (local
sharpness refinement), which become the per-input analysis inputs.
"""
from __future__ import annotations

import math
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import cv2
import numpy as np

from ..errors import InputError
from ..types import ImageInput
from .decode import decode_windows, probe_video, screening_plan
from .select import Selection, select_frames, ess, BINS, BIN_LABEL  # noqa: F401
from .track import FrameRecord, screen  # noqa: F401

FINE_IOD = 128.0


@dataclass
class VideoAnalysis:
    video_id: str
    path: str
    meta: dict
    plan: dict
    selection: Selection
    frames: list                       # ImageInput (full resolution) for the selected frames, temporal order
    timing: dict = field(default_factory=dict)

    def to_json(self, include_frames: bool = True) -> dict:
        m = {k: self.meta.get(k) for k in ("fps", "duration_s", "n_frames", "codec", "rotation_deg", "display_width",
                                           "display_height", "container")}
        return {"video_id": self.video_id, "source_name": Path(self.path).name, "meta": m,
                "screening": {k: v for k, v in self.plan.items() if k != "targets"},
                "selection": self.selection.to_json(include_frames=include_frames), "timing": self.timing,
                "selected_input_ids": [f.input_id for f in self.frames]}


def _fine_sharpness(rgb: np.ndarray, L: np.ndarray) -> float:
    """Variance of the Laplacian of the inner face at full resolution, resampled to IOD <= FINE_IOD px."""
    g = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    iod = float(np.linalg.norm(L[33, :2] - L[263, :2]))
    x0, y0 = np.floor(L[:468, :2].min(0)).astype(int)
    x1, y1 = np.ceil(L[:468, :2].max(0)).astype(int)
    H, W = g.shape
    x0, y0, x1, y1 = max(0, x0), max(0, y0), min(W, x1), min(H, y1)
    if x1 - x0 < 16 or y1 - y0 < 16 or iod < 8:
        return float("nan")
    crop = g[y0:y1, x0:x1]
    k = min(1.0, FINE_IOD / iod)
    if k < 1:
        crop = cv2.resize(crop, (max(16, int(crop.shape[1] * k)), max(16, int(crop.shape[0] * k))), interpolation=cv2.INTER_AREA)
    hull = cv2.convexHull(((L[:468, :2] - [x0, y0]) * k).astype(np.float32)).astype(np.int32)
    m = np.zeros(crop.shape, np.uint8)
    cv2.fillConvexPoly(m, hull, 1)
    m = cv2.erode(m, np.ones((5, 5), np.uint8)) > 0
    lap = cv2.Laplacian(crop.astype(np.float32), cv2.CV_32F, ksize=3)
    return float(lap[m].var()) if m.sum() > 50 else float("nan")


def _exif_for(meta: dict, rgb: np.ndarray) -> dict:
    fps = meta.get("fps") or None
    return {"has_exif": False, "video": True, "codec": meta.get("codec"), "fps": fps,
            "rotation_deg": meta.get("rotation_deg"), "orientation": 1, "focal_mm": None, "focal_35mm": None,
            "make": None, "model": None, "lens_model": None, "software": None, "digital_zoom": None, "datetime": None,
            "decode_scale": (rgb.shape[1] / meta["display_width"]) if meta.get("display_width") else None}


def analyze_video(path: str, max_frames: int = 8, video_id: str = "vid0", screen_side: int = 640,
                  max_screen: int = 240, screen_fps: float = 6.0, refine_radius: int = 2, max_side: int = 1920,
                  progress=None, cancel=None) -> VideoAnalysis:
    """Screen a video cheaply, select informative frames and decode them at full resolution.

    ``progress(fraction, message)`` is called with fractions in [0, 1]; ``cancel()`` -> True aborts (returns early;
    the caller raises its own CancelledError).
    """
    t0 = time.perf_counter()
    p = Path(path)
    if not p.exists() or not p.is_file():
        raise InputError(f"File not found: {p.name}", "not_found", {"path": str(p)})
    if p.stat().st_size == 0:
        raise InputError(f"{p.name} is empty", "no_image_data", {"path": str(p)})
    meta = probe_video(str(p))
    if not meta.get("width") and not meta.get("n_frames"):
        raise InputError(f"{p.name}: no decodable video stream", "unsupported_format", {"path": str(p)})
    plan = screening_plan(meta, max_screen=max_screen, screen_fps=screen_fps)
    if not plan["targets"]:
        raise InputError(f"{p.name}: no frames to decode", "video_decode_failed", {"path": str(p)})
    sub = (lambda f, m: progress(0.8 * f, m)) if progress else None
    recs, tim = screen(str(p), meta, plan, screen_side=screen_side, progress=sub, cancel=cancel)
    if cancel is not None and cancel():
        return VideoAnalysis(video_id, str(p), meta, plan, Selection([], recs), [], {"cancelled": True})
    if not recs:
        raise InputError(f"{p.name}: could not decode any frame", "video_decode_failed", {"path": str(p)})
    t1 = time.perf_counter()
    sel = select_frames(recs, max_frames=max_frames)
    t_sel = time.perf_counter() - t1
    if progress:
        progress(0.85, f"selected {len(sel.selected)} frame(s)")
    # ---- full-resolution decode of windows around the chosen frames; keep the sharpest frame of each window
    t2 = time.perf_counter()
    centres = [r.index for r in sel.selected]
    win = decode_windows(str(p), meta, centres, radius=refine_radius, max_side=max_side, cancel=cancel) if centres else {}
    fps = float(meta.get("fps") or plan.get("fps") or 30.0)
    out_frames: list[ImageInput] = []
    used = set()
    for r in sel.selected:
        best_idx = None
        if r.landmarks is not None:
            vals = {}
            for d in range(-refine_radius, refine_radius + 1):
                j = r.index + d
                if j in win and j not in used:
                    vals[j] = _fine_sharpness(win[j], r.landmarks)
            fin = {j: v for j, v in vals.items() if np.isfinite(v)}
            if fin:
                best_idx = max(fin, key=lambda j: (fin[j], -abs(j - r.index)))
                if r.index in fin and fin[best_idx] < 1.02 * fin[r.index]:
                    best_idx = r.index          # keep the screened frame unless clearly sharper (> 2 %)
        if best_idx is None:
            best_idx = r.index if r.index in win else None
        if best_idx is None:
            continue
        if best_idx != r.index:
            r.refined_from = r.index
            r.reason = (r.reason or "") + (f" Locally refined: frame {best_idx} ({best_idx - r.index:+d}) is sharper at "
                                           "full resolution than the screened frame.")
        used.add(best_idx)
        rgb = win[best_idx]
        out_frames.append(ImageInput(input_id=f"{video_id}_f{best_idx:05d}", kind="video_frame", source_path=str(p),
                                     rgb=np.ascontiguousarray(rgb), exif=_exif_for(meta, rgb), frame_index=int(best_idx),
                                     timestamp_s=best_idx / fps if fps else None))
        r.index_final = best_idx  # type: ignore[attr-defined]
    t_dec = time.perf_counter() - t2
    timing = dict(tim)
    timing.update({"selection_s": round(t_sel, 3), "full_res_decode_s": round(t_dec, 3),
                   "n_full_res_decoded": len(win), "total_s": round(time.perf_counter() - t0, 3)})
    if progress:
        progress(1.0, f"{len(out_frames)} frame(s) decoded at full resolution")
    return VideoAnalysis(video_id=video_id, path=str(p), meta=meta, plan=plan, selection=sel, frames=out_frames,
                         timing=timing)
