"""Cheap per-frame screening of a video: face tracking, pose, sharpness, motion, exposure, expression and
temporarily-occluded regions. Runs on reduced-resolution frames (``decode.iter_screen_frames``).

* Face landmarks: MediaPipe FaceLandmarker in VIDEO mode (tracking between frames: detection only when the track
  is lost), up to 2 faces; the subject is the face continuing the track (bbox IoU), initially the largest.
  Landmarks are mapped to full-resolution display pixels.
* Pose: weighted PnP (geometry.pose.fit_pose, canonical model, rigid landmarks) at one fixed focal length for the
  clip (median of the geometry module's device focal prior for the display size), warm-started from the previous
  frame - ~1 ms/frame. Final poses of the selected frames are re-estimated by the full per-input analysis.
* Sharpness: variance of the Laplacian (VoL) and Tenengrad on the inner-face crop resampled to an outer-canthal
  distance of ``SHARP_IOD`` px (scale-normalised); ``rel_sharpness`` = VoL / best VoL among frames within +-15 deg
  yaw (content changes with pose), so it ranks frames of similar views.
* Motion: mean displacement of the rigid landmarks between consecutive screened frames per native frame, as a
  fraction of the outer-canthal distance (the ROBUSTNESS_SPEC stability gate is 0.5 % IOD per frame).
* Exposure: luma of the face crop (median, clipped fractions).
* Expression from blendshapes: smile, jaw_open, blink, squint, brow_up, brow_down, pucker -> state.
* Temporarily occluded regions: per region (forehead, eyes, nose, mouth, chin, cheeks) a patch around the region's
  landmarks gives (L - face L, a, b, edge energy); each frame is compared with the robust median/MAD of frames at a
  similar yaw (+-20 deg); a region is flagged when a robust z > ``OCC_Z`` and it is not self-occluded. A hand,
  phone or hair passing in front of the face changes colour/texture locally while MediaPipe keeps hallucinating
  plausible landmarks, so this appearance test is needed (validated on the synthetic head-turn clip, README).
"""
from __future__ import annotations

import math
import time
from dataclasses import asdict, dataclass, field
from typing import Optional

import cv2
import numpy as np

SHARP_IOD = 48.0
OCC_Z = 4.5
REGIONS = {
    "forehead": (151, 9, 108, 337),
    "eye_r": (159, 145, 33, 133),
    "eye_l": (386, 374, 263, 362),
    "nose": (4, 5, 195, 1),
    "mouth": (13, 14, 0, 17, 61, 291),
    "chin": (152, 175, 199, 200),
    "cheek_r": (205, 50, 187),
    "cheek_l": (425, 280, 411),
}
KEY_REGIONS = ("eye_r", "eye_l", "nose", "mouth")


@dataclass
class FrameRecord:
    index: int
    t: Optional[float]
    face: bool = False
    n_faces: int = 0
    second_face_rel_area: float = 0.0
    bbox: Optional[list] = None
    iod_px: float = 0.0                    # outer-canthal distance, full-resolution px
    yaw: Optional[float] = None
    pitch: Optional[float] = None
    roll: Optional[float] = None
    vol: Optional[float] = None
    tenengrad: Optional[float] = None
    rel_sharpness: Optional[float] = None
    motion: Optional[float] = None         # fraction of IOD per native frame
    luma_median: Optional[float] = None
    clipped_hi: Optional[float] = None
    clipped_lo: Optional[float] = None
    expr: dict = field(default_factory=dict)
    expr_state: str = "unknown"
    occluded: list = field(default_factory=list)
    occlusion_z: dict = field(default_factory=dict)
    self_occluded: list = field(default_factory=list)
    landmarks: Optional[np.ndarray] = None  # (478,3) full-res px (kept in memory only)
    region_feat: Optional[dict] = None
    quality: float = 0.0
    quality_terms: dict = field(default_factory=dict)
    bin: Optional[str] = None
    cluster: Optional[int] = None
    selected: bool = False
    reason: Optional[str] = None
    rejected: Optional[str] = None
    refined_from: Optional[int] = None
    segment: Optional[int] = None          # tracker segment (a new one after a face gap or a jump of the face box)
    other_person: bool = False             # same-subject check: frame shows a different person than the main one
    identity_uncertain: bool = False       # appearance differs from the rest of the clip (single deviating sample)

    def to_json(self) -> dict:
        d = asdict(self)
        for k in ("landmarks", "region_feat"):
            d.pop(k, None)
        for k, v in list(d.items()):
            if isinstance(v, float):
                d[k] = round(v, 4) if math.isfinite(v) else None
        d["expr"] = {k: round(float(v), 3) for k, v in (self.expr or {}).items()}
        d["occlusion_z"] = {k: round(float(v), 2) for k, v in (self.occlusion_z or {}).items()}
        return d


# ------------------------------------------------------------------------------------------------ landmarker
class VideoLandmarker:
    """MediaPipe FaceLandmarker in VIDEO running mode (own instance: tracking state is per clip)."""

    def __init__(self, num_faces: int = 2):
        import mediapipe as mp  # noqa: F401
        from mediapipe.tasks.python import BaseOptions, vision
        from ..detect.landmarker import _resolve_model
        opts = vision.FaceLandmarkerOptions(
            base_options=BaseOptions(model_asset_path=_resolve_model()), running_mode=vision.RunningMode.VIDEO,
            num_faces=num_faces, output_face_blendshapes=True, output_facial_transformation_matrixes=True,
            min_face_detection_confidence=0.5, min_face_presence_confidence=0.5, min_tracking_confidence=0.5)
        self._lm = vision.FaceLandmarker.create_from_options(opts)
        self._last_ts = -1

    def detect(self, rgb: np.ndarray, ts_ms: int):
        import mediapipe as mp
        ts_ms = max(int(ts_ms), self._last_ts + 1)
        self._last_ts = ts_ms
        H, W = rgb.shape[:2]
        res = self._lm.detect_for_video(mp.Image(image_format=mp.ImageFormat.SRGB, data=np.ascontiguousarray(rgb)), ts_ms)
        out = []
        for i, L in enumerate(res.face_landmarks or []):
            a = np.array([[p.x * W, p.y * H, p.z * W] for p in L], dtype=np.float64)
            bs = {c.category_name: float(c.score) for c in res.face_blendshapes[i]} if res.face_blendshapes else {}
            out.append((a, bs))
        return out

    def close(self):
        try:
            self._lm.close()
        except Exception:
            pass


# ------------------------------------------------------------------------------------------------ metrics
def _bbox(L: np.ndarray) -> list:
    return [float(L[:, 0].min()), float(L[:, 1].min()), float(L[:, 0].max()), float(L[:, 1].max())]


def _iou(a, b) -> float:
    x0, y0 = max(a[0], b[0]), max(a[1], b[1])
    x1, y1 = min(a[2], b[2]), min(a[3], b[3])
    inter = max(0.0, x1 - x0) * max(0.0, y1 - y0)
    ua = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / ua if ua > 0 else 0.0


def expression_from_blendshapes(bs: dict) -> tuple[dict, str]:
    g = lambda *k: max([float(bs.get(x, 0.0) or 0.0) for x in k] + [0.0])
    e = {"smile": g("mouthSmileLeft", "mouthSmileRight"), "jaw_open": g("jawOpen"),
         "blink": g("eyeBlinkLeft", "eyeBlinkRight"), "squint": g("eyeSquintLeft", "eyeSquintRight"),
         "brow_up": g("browInnerUp", "browOuterUpLeft", "browOuterUpRight"), "brow_down": g("browDownLeft", "browDownRight"),
         "pucker": g("mouthPucker", "mouthFunnel")}
    # ROBUSTNESS_SPEC capture gates: smile <= 0.2, jawOpen <= 0.1, blink <= 0.3, squint <= 0.3, brow <= 0.25
    states = []
    if e["smile"] > 0.3:
        states.append("smile")
    if e["jaw_open"] > 0.15:
        states.append("open_mouth")
    if e["blink"] > 0.5:
        states.append("eyes_closed")
    if e["brow_up"] > 0.4:
        states.append("brow_raise")
    if e["pucker"] > 0.4:
        states.append("lips_pursed")
    return e, ("+".join(states) if states else "neutral")


def sharpness(gray: np.ndarray, L: np.ndarray, scale_to_small: float) -> tuple[float, float]:
    """VoL and Tenengrad of the inner face resampled to IOD = SHARP_IOD px. ``L`` in full-res px."""
    Ls = L[:, :2] * scale_to_small
    iod = float(np.linalg.norm(Ls[33] - Ls[263]))
    if iod < 8:
        return float("nan"), float("nan")
    x0, y0 = np.floor(Ls[:468].min(0)).astype(int)
    x1, y1 = np.ceil(Ls[:468].max(0)).astype(int)
    H, W = gray.shape
    x0, y0, x1, y1 = max(0, x0), max(0, y0), min(W, x1), min(H, y1)
    if x1 - x0 < 8 or y1 - y0 < 8:
        return float("nan"), float("nan")
    crop = gray[y0:y1, x0:x1]
    k = min(1.0, SHARP_IOD / iod)
    if k < 1.0:
        crop = cv2.resize(crop, (max(8, int(round(crop.shape[1] * k))), max(8, int(round(crop.shape[0] * k)))),
                          interpolation=cv2.INTER_AREA)
    hull = cv2.convexHull(((Ls[:468] - [x0, y0]) * k).astype(np.float32)).astype(np.int32)
    mask = np.zeros(crop.shape, np.uint8)
    cv2.fillConvexPoly(mask, hull, 1)
    mask = cv2.erode(mask, np.ones((3, 3), np.uint8))
    c = crop.astype(np.float32)
    lap = cv2.Laplacian(c, cv2.CV_32F, ksize=3)
    gx = cv2.Sobel(c, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(c, cv2.CV_32F, 0, 1, ksize=3)
    m = mask > 0
    if m.sum() < 30:
        return float("nan"), float("nan")
    return float(lap[m].var()), float(np.mean(gx[m] ** 2 + gy[m] ** 2))


def region_features(lab: np.ndarray, gray: np.ndarray, L: np.ndarray, scale_to_small: float, face_L: float) -> dict:
    Ls = L[:, :2] * scale_to_small
    iod = float(np.linalg.norm(Ls[33] - Ls[263]))
    r = max(2, int(round(0.12 * iod)))
    H, W = gray.shape
    gm = cv2.morphologyEx(gray, cv2.MORPH_GRADIENT, np.ones((3, 3), np.uint8)).astype(np.float32)
    out = {}
    for name, ids in REGIONS.items():
        c = Ls[list(ids)].mean(0)
        x, y = int(round(c[0])), int(round(c[1]))
        x0, x1, y0, y1 = max(0, x - r), min(W, x + r + 1), max(0, y - r), min(H, y + r + 1)
        if x1 - x0 < 3 or y1 - y0 < 3:
            continue
        p = lab[y0:y1, x0:x1].reshape(-1, 3).astype(np.float32)
        out[name] = np.array([np.median(p[:, 0]) - face_L, np.median(p[:, 1]), np.median(p[:, 2]),
                              float(gm[y0:y1, x0:x1].mean())])
    return out


def _focal_px_for(meta: dict) -> float:
    """Median of the geometry module's focal prior for the clip's display size (videos carry no focal EXIF)."""
    from ..geometry.intrinsics import focal_prior
    W = int(meta.get("display_width") or 1080)
    H = int(meta.get("display_height") or 1920)
    pr = focal_prior({"video": True}, W, H)
    return float(pr.summary()["median"] * math.hypot(W, H) / 43.2666)


# ------------------------------------------------------------------------------------------------ screening
MAX_ID_SAMPLES = 12


def screen(path: str, meta: dict, plan: dict, screen_side: int = 640, progress=None, cancel=None,
           keep_samples: bool = True) -> tuple[list[FrameRecord], dict, list]:
    """Returns (records, timing, samples). ``samples`` = [(frame_index, small RGB, landmarks in small px)] kept IN
    MEMORY ONLY for the same-subject check (segment starts + evenly spaced face frames, <= ~2 x MAX_ID_SAMPLES)."""
    from .decode import iter_screen_frames
    from ..geometry.pose import RIGID_IDS, euler_from_R, fit_pose
    from ..geometry.shape import canonical_shape
    from ..detect import estimate_visibility
    t0 = time.perf_counter()
    fps = float(plan.get("fps") or meta.get("fps") or 30.0)
    Wd = float(meta.get("display_width") or 0)
    Hd = float(meta.get("display_height") or 0)
    f_px = _focal_px_for(meta)
    C = canonical_shape()
    X = C[RIGID_IDS]
    w_rigid = np.ones(len(RIGID_IDS))
    lmk = VideoLandmarker(num_faces=2)
    recs: list[FrameRecord] = []
    prev_bbox = None
    prev_L = None
    prev_idx = None
    prev_fit = None
    t_decode = t_lmk = t_metrics = 0.0
    targets = plan["targets"]
    n_t = max(1, len(targets))
    samples: list = []
    seg = -1
    n_face = 0
    sample_every = max(1, n_t // MAX_ID_SAMPLES)
    it = iter_screen_frames(path, meta, targets, screen_side=screen_side, mode=plan.get("mode", "auto"), cancel=cancel)
    try:
        while True:
            ta = time.perf_counter()
            try:
                idx, small = next(it)
            except StopIteration:
                break
            t_decode += time.perf_counter() - ta
            if cancel is not None and cancel():
                break
            hs, ws = small.shape[:2]
            if not Wd:
                Wd, Hd = float(ws), float(hs)
            sc = Wd / ws                                   # small -> full-res scale
            rec = FrameRecord(index=int(idx), t=idx / fps if fps else None)
            tb = time.perf_counter()
            faces = lmk.detect(small, int(round(1000.0 * idx / fps)))
            t_lmk += time.perf_counter() - tb
            tc = time.perf_counter()
            if faces:
                cand = [(a * np.array([sc, sc, sc]), bs) for a, bs in faces]
                boxes = [_bbox(a) for a, _ in cand]
                areas = [(b[2] - b[0]) * (b[3] - b[1]) for b in boxes]
                if prev_bbox is not None:
                    j = int(np.argmax([_iou(b, prev_bbox) + 1e-6 * ar for b, ar in zip(boxes, areas)]))
                else:
                    j = int(np.argmax(areas))
                L, bs = cand[j]
                new_seg = prev_bbox is None or _iou(boxes[j], prev_bbox) < 0.2
                if new_seg:
                    seg += 1
                rec.segment = seg
                if keep_samples and (new_seg or n_face % sample_every == 0) and len(samples) < 2 * MAX_ID_SAMPLES:
                    samples.append((int(idx), small.copy(), L / sc))
                n_face += 1
                rec.face = True
                rec.n_faces = len(cand)
                others = [ar for k, ar in enumerate(areas) if k != j]
                rec.second_face_rel_area = float(max(others) / areas[j]) if others else 0.0
                rec.bbox = boxes[j]
                prev_bbox = boxes[j]
                rec.iod_px = float(np.linalg.norm(L[33, :2] - L[263, :2]))
                rec.landmarks = L
                # pose (fixed focal, warm start)
                try:
                    init = (prev_fit["rvec"], prev_fit["t"]) if prev_fit is not None else None
                    fit = fit_pose(L[RIGID_IDS, :2], X, w_rigid, f_px, Wd / 2.0, Hd / 2.0, init=init, iters=15)
                    if fit["rmse_px"] > 0.08 * rec.iod_px and init is not None:
                        fit = fit_pose(L[RIGID_IDS, :2], X, w_rigid, f_px, Wd / 2.0, Hd / 2.0, iters=20)
                    rec.yaw, rec.pitch, rec.roll = euler_from_R(fit["R"])
                    prev_fit = fit
                except Exception:
                    prev_fit = None
                rec.expr, rec.expr_state = expression_from_blendshapes(bs)
                gray = cv2.cvtColor(small, cv2.COLOR_RGB2GRAY)
                rec.vol, rec.tenengrad = sharpness(gray, L, 1.0 / sc)
                if prev_L is not None and prev_idx is not None and idx > prev_idx:
                    d = np.linalg.norm(L[RIGID_IDS, :2] - prev_L[RIGID_IDS, :2], axis=1).mean()
                    rec.motion = float(d / max(rec.iod_px, 1e-6) / (idx - prev_idx))
                prev_L, prev_idx = L, idx
                Ls = (L[:, :2] / sc).astype(np.int32)
                hull = cv2.convexHull(Ls[:468].astype(np.float32)).astype(np.int32)
                m = np.zeros(gray.shape, np.uint8)
                cv2.fillConvexPoly(m, hull, 1)
                px = gray[m > 0]
                if px.size:
                    rec.luma_median = float(np.median(px))
                    rec.clipped_hi = float(np.mean(px >= 250))
                    rec.clipped_lo = float(np.mean(px <= 5))
                lab = cv2.cvtColor(small, cv2.COLOR_RGB2LAB)
                rec.region_feat = region_features(lab, gray, L, 1.0 / sc, float(np.median(lab[..., 0][m > 0])) if px.size else 0.0)
                vis = estimate_visibility(L)
                rec.self_occluded = [r for r, ids in REGIONS.items() if float(np.min(vis[list(ids)])) < 0.5]
            else:
                prev_bbox = None
                prev_fit = None
                prev_L = None
            t_metrics += time.perf_counter() - tc
            recs.append(rec)
            if progress is not None and len(recs) % 5 == 0:
                progress(len(recs) / n_t, f"screened {len(recs)}/{n_t} frames")
    finally:
        lmk.close()
    _relative_sharpness(recs)
    _occlusion(recs)
    timing = {"decode_s": round(t_decode, 3), "landmarks_s": round(t_lmk, 3), "metrics_s": round(t_metrics, 3),
              "total_s": round(time.perf_counter() - t0, 3), "n_screened": len(recs), "focal_px_assumed": f_px}
    return recs, timing, samples


def _relative_sharpness(recs: list[FrameRecord], yaw_win: float = 15.0):
    ok = [r for r in recs if r.face and r.vol is not None and np.isfinite(r.vol)]
    for r in ok:
        peers = [q.vol for q in ok if r.yaw is None or q.yaw is None or abs(q.yaw - r.yaw) <= yaw_win]
        best = max(peers) if peers else r.vol
        r.rel_sharpness = float(r.vol / best) if best > 0 else None


def _occlusion(recs: list[FrameRecord], yaw_win: float = 20.0, z_thr: float = OCC_Z):
    ok = [r for r in recs if r.face and r.region_feat]
    floors = np.array([3.0, 2.0, 2.0, 2.5])         # L*, a, b, edge (8-bit Lab units / gradient units)
    for r in ok:
        peers = [q for q in ok if q is not r and (r.yaw is None or q.yaw is None or abs(q.yaw - r.yaw) <= yaw_win)]
        if len(peers) < 4:
            continue
        flagged, zs = [], {}
        for name, f in r.region_feat.items():
            P = np.array([q.region_feat[name] for q in peers if name in q.region_feat])
            if len(P) < 4:
                continue
            med = np.median(P, 0)
            mad = 1.4826 * np.median(np.abs(P - med), 0)
            z = np.abs(f - med) / np.maximum(mad, floors)
            zs[name] = float(z.max())
            if z.max() > z_thr and name not in r.self_occluded:
                flagged.append(name)
        r.occlusion_z = zs
        r.occluded = flagged
