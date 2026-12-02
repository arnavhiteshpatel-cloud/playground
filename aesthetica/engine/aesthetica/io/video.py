"""Video decoding with rotation handling and efficient frame sampling.

Strategy
--------
* Metadata from ``ffprobe`` when available (codec, fps, duration, frame count, display rotation), else OpenCV.
* Rotation: OpenCV's automatic orientation is disabled and the display-matrix rotation is applied explicitly,
  so behaviour does not depend on the OpenCV/FFmpeg build.
* Sampling (``strategy``):
    - ``"uniform"``: ``max_frames`` timestamps evenly spread over the clip (default).
    - ``"all"``: every frame up to ``max_frames`` (short clips / tests).
  For long clips (> 4x the requested frames) we *seek* to each target (keyframe seek + forward decode inside
  OpenCV) instead of decoding the whole stream; for short clips we ``grab()`` sequentially and only
  ``retrieve()`` (colour-convert) the selected frames.
* Frames are downscaled (INTER_AREA) so that the long side is <= ``max_side``.
* Fallback: if OpenCV cannot open/decode the file, frames are extracted with the ``ffmpeg`` CLI
  (``-ss`` input seeking, raw RGB over a pipe; ffmpeg applies rotation itself).
"""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from typing import Optional

import cv2
import numpy as np

from ..errors import InputError
from ..types import ImageInput


def probe_video(path: str) -> dict:
    """Return container/stream metadata. Keys: fps, duration_s, n_frames, codec, width, height (coded),
    rotation_deg (clockwise display rotation to apply), display_width, display_height, backend."""
    meta = {"fps": None, "duration_s": None, "n_frames": None, "codec": None, "width": None, "height": None,
            "rotation_deg": 0, "backend": None, "container": None}
    ffprobe = shutil.which("ffprobe")
    if ffprobe:
        try:
            r = subprocess.run([ffprobe, "-v", "error", "-select_streams", "v:0", "-show_streams", "-show_format",
                                "-of", "json", str(path)], capture_output=True, timeout=30)
            if r.returncode == 0:
                d = json.loads(r.stdout.decode("utf-8", errors="ignore") or "{}")
                st = (d.get("streams") or [{}])[0]
                fmt = d.get("format") or {}
                meta["codec"] = st.get("codec_name")
                meta["width"], meta["height"] = st.get("width"), st.get("height")
                rate = st.get("avg_frame_rate") or st.get("r_frame_rate") or "0/0"
                try:
                    num, den = rate.split("/")
                    meta["fps"] = float(num) / float(den) if float(den) else None
                except Exception:
                    meta["fps"] = None
                dur = st.get("duration") or fmt.get("duration")
                meta["duration_s"] = float(dur) if dur not in (None, "N/A") else None
                nb = st.get("nb_frames")
                meta["n_frames"] = int(nb) if nb not in (None, "N/A") else None
                meta["container"] = fmt.get("format_name")
                rot = 0.0
                tags = st.get("tags") or {}
                if "rotate" in tags:
                    rot = float(tags["rotate"])  # legacy tag: clockwise degrees
                for sd in st.get("side_data_list") or []:
                    if "rotation" in sd:
                        rot = -float(sd["rotation"])  # display matrix: counter-clockwise degrees
                meta["rotation_deg"] = int(round(rot)) % 360
                meta["backend"] = "ffprobe"
        except (subprocess.TimeoutExpired, OSError, ValueError, json.JSONDecodeError):
            pass
    if meta["backend"] is None:
        cap = cv2.VideoCapture(str(path))
        if cap.isOpened():
            meta["fps"] = cap.get(cv2.CAP_PROP_FPS) or None
            n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
            meta["n_frames"] = n or None
            meta["width"] = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)) or None
            meta["height"] = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)) or None
            if meta["fps"] and n:
                meta["duration_s"] = n / meta["fps"]
            try:
                meta["rotation_deg"] = int(cap.get(cv2.CAP_PROP_ORIENTATION_META) or 0) % 360
            except Exception:
                pass
            fourcc = int(cap.get(cv2.CAP_PROP_FOURCC) or 0)
            meta["codec"] = "".join(chr((fourcc >> 8 * i) & 0xFF) for i in range(4)).strip() or None
            meta["backend"] = "opencv"
        cap.release()
    if meta["n_frames"] is None and meta["fps"] and meta["duration_s"]:
        meta["n_frames"] = int(round(meta["fps"] * meta["duration_s"]))
    w, h = meta["width"], meta["height"]
    if w and h and meta["rotation_deg"] in (90, 270):
        w, h = h, w
    meta["display_width"], meta["display_height"] = w, h
    return meta


def _rotate(frame: np.ndarray, rot_cw: int) -> np.ndarray:
    if rot_cw == 90:
        return cv2.rotate(frame, cv2.ROTATE_90_CLOCKWISE)
    if rot_cw == 180:
        return cv2.rotate(frame, cv2.ROTATE_180)
    if rot_cw == 270:
        return cv2.rotate(frame, cv2.ROTATE_90_COUNTERCLOCKWISE)
    return frame


def _downscale(rgb: np.ndarray, max_side: Optional[int]) -> np.ndarray:
    if not max_side:
        return rgb
    h, w = rgb.shape[:2]
    s = max(h, w)
    if s <= max_side:
        return rgb
    k = max_side / s
    return cv2.resize(rgb, (max(1, int(round(w * k))), max(1, int(round(h * k)))), interpolation=cv2.INTER_AREA)


def _targets(meta: dict, max_frames: int, strategy: str) -> list[int]:
    n = meta.get("n_frames") or 0
    if n <= 0:
        return []
    if strategy == "all" or n <= max_frames:
        return list(range(min(n, max_frames)))
    # uniform: centres of max_frames equal bins (avoids the very first/last frame, often black/blurred)
    return sorted({int((i + 0.5) * n / max_frames) for i in range(max_frames)})


def _decode_opencv(path: str, meta: dict, targets: list[int], max_side: Optional[int]) -> list[tuple[int, np.ndarray]]:
    cap = cv2.VideoCapture(str(path))
    if not cap.isOpened():
        return []
    try:
        cap.set(cv2.CAP_PROP_ORIENTATION_AUTO, 0)
    except Exception:
        pass
    out: list[tuple[int, np.ndarray]] = []
    rot = int(meta.get("rotation_deg") or 0)
    n = meta.get("n_frames") or 0
    try:
        sequential = not targets or n <= 4 * len(targets) or n < 300
        if sequential:
            want = set(targets) if targets else None
            idx = 0
            last = max(targets) if targets else 10 ** 9
            while idx <= last:
                ok = cap.grab()
                if not ok:
                    break
                if want is None or idx in want:
                    ok, fr = cap.retrieve()
                    if ok and fr is not None:
                        out.append((idx, fr))
                idx += 1
        else:
            for t in targets:
                cap.set(cv2.CAP_PROP_POS_FRAMES, t)
                ok, fr = cap.read()
                if ok and fr is not None:
                    out.append((t, fr))
    finally:
        cap.release()
    res = []
    for idx, fr in out:
        if fr.ndim == 2:
            fr = cv2.cvtColor(fr, cv2.COLOR_GRAY2BGR)
        rgb = cv2.cvtColor(fr, cv2.COLOR_BGR2RGB)
        res.append((idx, _downscale(_rotate(rgb, rot), max_side)))
    return res


def _decode_ffmpeg(path: str, meta: dict, targets: list[int], max_side: Optional[int]) -> list[tuple[int, np.ndarray]]:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return []
    fps = meta.get("fps") or 30.0
    w, h = meta.get("display_width"), meta.get("display_height")
    if not (w and h):
        return []
    if max_side and max(w, h) > max_side:
        k = max_side / max(w, h)
        w, h = int(round(w * k)) // 2 * 2, int(round(h * k)) // 2 * 2
    if not targets:
        targets = [0]
    res = []
    for t in targets:
        ts = t / fps
        cmd = [ffmpeg, "-v", "error", "-ss", f"{ts:.4f}", "-i", str(path), "-frames:v", "1",
               "-vf", f"scale={w}:{h}:flags=area", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
        try:
            r = subprocess.run(cmd, capture_output=True, timeout=60)
        except (subprocess.TimeoutExpired, OSError):
            continue
        if r.returncode == 0 and len(r.stdout) == w * h * 3:
            res.append((t, np.frombuffer(r.stdout, np.uint8).reshape(h, w, 3).copy()))
    return res


def load_video_frames(path: str, max_frames: int = 30, strategy: str = "uniform", max_side: Optional[int] = 1920,
                      video_id: str = "vid0") -> tuple[list[ImageInput], dict]:
    """Decode a sample of frames from a video.

    Returns ``(frames, meta)`` where frames are :class:`ImageInput` (kind ``"video_frame"``, ids
    ``f"{video_id}_f{index:05d}"``) and ``meta`` holds fps, duration_s, n_frames, codec, rotation_deg,
    display size, decode backend, sampled indices/timestamps.
    """
    p = Path(path)
    if not p.exists() or not p.is_file():
        raise InputError(f"File not found: {p.name}", "not_found", {"path": str(p)})
    if p.stat().st_size == 0:
        raise InputError(f"{p.name} is empty", "no_image_data", {"path": str(p)})
    if strategy not in ("uniform", "all"):
        raise ValueError(f"unknown sampling strategy {strategy!r}")
    meta = probe_video(str(p))
    if not meta.get("width") and not meta.get("n_frames"):
        raise InputError(f"{p.name}: no decodable video stream", "unsupported_format", {"path": str(p)})
    targets = _targets(meta, max_frames, strategy)
    frames = _decode_opencv(str(p), meta, targets, max_side)
    decoder = "opencv"
    if not frames:
        frames = _decode_ffmpeg(str(p), meta, targets, max_side)
        decoder = "ffmpeg_cli"
    if not frames:
        raise InputError(f"{p.name}: could not decode any frame", "video_decode_failed", {"path": str(p)})
    fps = meta.get("fps") or None
    out = []
    for idx, rgb in frames:
        ts = (idx / fps) if fps else None
        exif = {"has_exif": False, "video": True, "codec": meta.get("codec"), "fps": fps,
                "rotation_deg": meta.get("rotation_deg"), "orientation": 1, "focal_mm": None, "focal_35mm": None,
                "make": None, "model": None, "lens_model": None, "software": None, "digital_zoom": None,
                "datetime": None, "decode_scale": (rgb.shape[1] / meta["display_width"]) if meta.get("display_width") else None}
        out.append(ImageInput(input_id=f"{video_id}_f{idx:05d}", kind="video_frame", source_path=str(p),
                              rgb=np.ascontiguousarray(rgb), exif=exif, frame_index=int(idx), timestamp_s=ts))
    meta = dict(meta)
    meta["decoder"] = decoder
    meta["sampled_indices"] = [f.frame_index for f in out]
    meta["sampled_timestamps_s"] = [f.timestamp_s for f in out]
    meta["strategy"] = strategy
    return out, meta
