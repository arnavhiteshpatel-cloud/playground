"""Efficient video access for screening + selection.

* ``screening_plan``: which frame indices to screen. Stride = max(round(fps / screen_fps), ceil(n / max_screen)),
  so a clip is screened at <= ``screen_fps`` (default 6 fps) and never more than ``max_screen`` frames whatever its
  length; targets are the stride-bin centres.
* ``iter_screen_frames``: yields (index, small RGB) at reduced resolution (long side ``screen_side``, INTER_AREA,
  display rotation applied). Decoding mode:
    - ``sequential``: ``grab()`` every frame, ``retrieve()`` (colour conversion) + resize only the targets -
      cheapest when targets are dense (stride <= ``SEQ_MAX_STRIDE``) because inter-frame codecs must decode every
      frame anyway;
    - ``seek``: ``CAP_PROP_POS_FRAMES`` per target (keyframe seek + forward decode inside FFmpeg) - for sparse
      targets in long clips; cost ~ (GOP/2) decoded frames per target instead of every frame;
    - ``ffmpeg``: fallback when OpenCV cannot open the file (``ffmpeg`` CLI, select filter + area scaling, raw RGB
      over a pipe).
  Full-resolution frames are never materialised during screening except transiently inside the decoder.
* ``decode_windows``: full-resolution decode of short windows around the chosen frames only (local sharpness
  refinement), and ``decode_indices`` for single frames. Rotation and the 1920 px cap follow ``aesthetica.io.video``.
"""
from __future__ import annotations

import math
import shutil
import subprocess
from typing import Iterator, Optional

import cv2
import numpy as np

from ..io.video import _decode_ffmpeg, _downscale, _rotate, probe_video  # noqa: F401  (reuse Core Engine helpers)

SEQ_MAX_STRIDE = 48         # sequential decoding unless sparser than every 48th frame (benchmark: README; GOP ~30-60)


def screening_plan(meta: dict, max_screen: int = 240, screen_fps: float = 6.0) -> dict:
    n = int(meta.get("n_frames") or 0)
    fps = float(meta.get("fps") or 30.0)
    if n <= 0:
        return {"stride": 1, "targets": [], "n_frames": 0, "fps": fps, "mode": "none"}
    stride = max(1, int(round(fps / max(screen_fps, 0.1))), int(math.ceil(n / max(1, max_screen))))
    targets = list(range(stride // 2, n, stride))
    mode = "sequential" if stride <= SEQ_MAX_STRIDE else "seek"
    return {"stride": stride, "targets": targets, "n_frames": n, "fps": fps, "mode": mode,
            "screen_fps_effective": fps / stride}


def _small(rgb: np.ndarray, side: int) -> np.ndarray:
    return _downscale(rgb, side)


def iter_screen_frames(path: str, meta: dict, targets: list[int], screen_side: int = 640, mode: str = "auto",
                       cancel=None) -> Iterator[tuple[int, np.ndarray]]:
    """Yield (frame_index, RGB uint8 at reduced resolution) for the targets, in increasing order."""
    if not targets:
        return
    rot = int(meta.get("rotation_deg") or 0)
    n = int(meta.get("n_frames") or 0)
    if mode == "auto":
        stride = (targets[-1] - targets[0]) / max(1, len(targets) - 1) if len(targets) > 1 else 1
        mode = "sequential" if stride <= SEQ_MAX_STRIDE or n < 300 else "seek"
    cap = cv2.VideoCapture(str(path))
    ok_open = cap.isOpened()
    if ok_open:
        try:
            cap.set(cv2.CAP_PROP_ORIENTATION_AUTO, 0)
        except Exception:
            pass
    got_any = False
    try:
        if ok_open and mode == "sequential":
            want = set(targets)
            last = targets[-1]
            idx = 0
            while idx <= last:
                if cancel is not None and cancel():
                    return
                if not cap.grab():
                    break
                if idx in want:
                    ok, fr = cap.retrieve()
                    if ok and fr is not None:
                        got_any = True
                        yield idx, _small(_rotate(_to_rgb(fr), rot), screen_side)
                idx += 1
        elif ok_open and mode == "seek":
            for t in targets:
                if cancel is not None and cancel():
                    return
                cap.set(cv2.CAP_PROP_POS_FRAMES, t)
                ok, fr = cap.read()
                if ok and fr is not None:
                    got_any = True
                    yield t, _small(_rotate(_to_rgb(fr), rot), screen_side)
    finally:
        cap.release()
    if not got_any:
        yield from _ffmpeg_stream(path, meta, targets, screen_side, cancel)


def _to_rgb(fr: np.ndarray) -> np.ndarray:
    if fr.ndim == 2:
        fr = cv2.cvtColor(fr, cv2.COLOR_GRAY2BGR)
    return cv2.cvtColor(fr, cv2.COLOR_BGR2RGB)


def _ffmpeg_stream(path: str, meta: dict, targets: list[int], side: int, cancel=None):
    """Stream the target frames through the ffmpeg CLI (select by frame number, area-scaled, autorotated)."""
    ffmpeg = shutil.which("ffmpeg")
    w, h = meta.get("display_width"), meta.get("display_height")
    if not ffmpeg or not (w and h):
        return
    k = min(1.0, side / max(w, h))
    w2, h2 = max(2, int(round(w * k)) // 2 * 2), max(2, int(round(h * k)) // 2 * 2)
    stride = (targets[1] - targets[0]) if len(targets) > 1 else 1
    off = targets[0]
    sel = f"select='gte(n\\,{off})*not(mod(n-{off}\\,{stride}))'"
    cmd = [ffmpeg, "-v", "error", "-i", str(path), "-vf", f"{sel},scale={w2}:{h2}:flags=area", "-vsync", "0",
           "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
    try:
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    except OSError:
        return
    nbytes = w2 * h2 * 3
    try:
        for t in targets:
            if cancel is not None and cancel():
                break
            buf = proc.stdout.read(nbytes)
            if len(buf) < nbytes:
                break
            yield t, np.frombuffer(buf, np.uint8).reshape(h2, w2, 3).copy()
    finally:
        proc.kill()
        proc.wait()


def decode_windows(path: str, meta: dict, centers: list[int], radius: int = 2, max_side: Optional[int] = 1920,
                   cancel=None) -> dict[int, np.ndarray]:
    """Full-resolution frames for the windows [c - radius, c + radius] around each centre: {index: RGB}."""
    n = int(meta.get("n_frames") or 0)
    want = sorted({min(max(0, c + d), max(0, n - 1)) for c in centers for d in range(-radius, radius + 1)})
    return decode_indices(path, meta, want, max_side=max_side, cancel=cancel)


def decode_indices(path: str, meta: dict, indices: list[int], max_side: Optional[int] = 1920, cancel=None) -> dict[int, np.ndarray]:
    if not indices:
        return {}
    rot = int(meta.get("rotation_deg") or 0)
    indices = sorted(set(int(i) for i in indices))
    out: dict[int, np.ndarray] = {}
    cap = cv2.VideoCapture(str(path))
    if cap.isOpened():
        try:
            cap.set(cv2.CAP_PROP_ORIENTATION_AUTO, 0)
        except Exception:
            pass
        try:
            # group contiguous runs: one seek per run, then sequential reads
            runs = []
            for i in indices:
                if runs and i - runs[-1][-1] <= 3:
                    runs[-1].append(i)
                else:
                    runs.append([i])
            n = int(meta.get("n_frames") or 0)
            sequential = n and n < 300
            pos = 0
            for run in runs:
                if cancel is not None and cancel():
                    break
                start, stop = run[0], run[-1]
                if sequential:
                    if pos > start:
                        cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                        pos = 0
                    while pos < start:
                        if not cap.grab():
                            break
                        pos += 1
                else:
                    cap.set(cv2.CAP_PROP_POS_FRAMES, start)
                    pos = start
                while pos <= stop:
                    ok, fr = cap.read()
                    if not ok or fr is None:
                        break
                    if pos in run:
                        out[pos] = _downscale(_rotate(_to_rgb(fr), rot), max_side)
                    pos += 1
        finally:
            cap.release()
    missing = [i for i in indices if i not in out]
    if missing:
        for idx, rgb in _decode_ffmpeg(str(path), meta, missing, max_side):
            out[idx] = rgb
    return out
