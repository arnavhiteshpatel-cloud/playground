"""Face detection + landmarking with a two-pass strategy and test-time augmentation (TTA).

Pipeline per image
------------------
1. **Full-image pass**: MediaPipe FaceLandmarker (num_faces <= 5) on the image (pre-shrunk with INTER_AREA so the
   long side is <= 1920 px; MediaPipe resizes internally anyway, pre-shrinking avoids aliasing and saves time).
2. **Tiled search** (only if pass 1 finds nothing): overlapping square tiles at two scales, so that small/far
   faces become large enough for MediaPipe's short-range BlazeFace detector; duplicate hits are merged by IoU.
3. **Refinement pass** per face: square crop centred on the face, side = ``CROP_FACTOR`` x the landmark bbox
   long side, resampled to ``CROP_SIZE`` px (area-averaged pre-shrink for big faces -> no aliasing; upsampling
   for small faces). Landmarks are mapped back exactly to original pixels through the inverse similarity.
4. **TTA** (primary face; optional for all): K-1 further crops with random scale (+-10 %), in-plane rotation
   (+-8 deg), translation (+-6 % of crop side), crop resolution (448/512/576), gamma (x0.78..1.28), gain
   (0.88..1.12) and horizontal flip on every second pass (indices permuted with the left/right symmetry
   permutation, blendshape Left/Right names swapped). Passes that disagree with the consensus by more than
   ``OUTLIER_IOD`` of the outer-canthal distance are discarded.
   ``landmarks`` = mean of retained passes. ``landmark_sd`` / ``landmark_samples`` are CALIBRATED: the raw TTA SD and
   the spread of the retained passes are multiplied per region by the VAL-v1 k95 factors x 4.50/3.61 (see
   geometry/calibration.py); raw values in ``meta['landmark_sd_tta']`` / ``meta['landmark_samples_tta']`` and
   ``meta['landmark_sd_inflation'] = {'applied_to_samples': True, 'factors': {...}}``. NOTE: TTA scatter measures the detector's *sensitivity* to nuisance changes; it is
   a lower bound on true localisation error (it does not include systematic model bias).
5. **Visibility** from self-occlusion: mesh normals (canonical triangulation) vs viewing direction, and a
   painter's-algorithm z-buffer over the 898 mesh triangles. Segmentation-based occlusion (hair, hands,
   glasses) is the quality/segment modules' job and is not included here.

Coordinate conventions: continuous pixel coordinates (pixel j spans [j, j+1)), x right, y down; z = MediaPipe
relative depth scaled to px of the *original* image (z_px = z_norm * crop_width / crop_scale; smaller = closer).
"""
from __future__ import annotations

import time
import zlib
from typing import Optional

import cv2
import numpy as np

from ..types import FaceObservation, ImageInput
from .landmarker import RawFace, run_landmarker
from .topology import N_LANDMARKS, N_MESH, SYMMETRY_PERM, TRIANGLES, vertex_normals

FULL_PASS_MAX_SIDE = 1920
CROP_FACTOR = 1.7
CROP_SIZE = 512
OUTLIER_IOD = 0.08
DEFAULT_TTA = 8


# ----------------------------------------------------------------------------------------------- crops
def _similarity(center, side: float, angle_deg: float, out_size: int, flip: bool) -> np.ndarray:
    """3x3 matrix mapping original continuous px -> crop continuous px."""
    s = out_size / side
    th = np.deg2rad(angle_deg)
    c, si = np.cos(th), np.sin(th)
    A = s * np.array([[c, si], [-si, c]])  # rotates image content by +angle (counter-clockwise on screen)
    b = np.array([out_size / 2.0, out_size / 2.0]) - A @ np.asarray(center, dtype=np.float64)
    T = np.eye(3)
    T[:2, :2], T[:2, 2] = A, b
    if flip:
        F = np.array([[-1.0, 0.0, out_size], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]])
        T = F @ T
    return T


def warp_crop(rgb: np.ndarray, T: np.ndarray, out_size: int) -> np.ndarray:
    """Render the crop defined by T (orig continuous -> crop continuous). Large downscales are done with an
    area-averaging pre-shrink of the relevant ROI so the final bilinear warp never decimates by > 1.25x."""
    H, W = rgb.shape[:2]
    scale = float(np.sqrt(abs(np.linalg.det(T[:2, :2]))))
    src, Tsrc = rgb, T
    if scale < 0.8:
        Ti = np.linalg.inv(T)
        corners = np.array([[0, 0, 1], [out_size, 0, 1], [0, out_size, 1], [out_size, out_size, 1]], float)
        pc = (Ti @ corners.T).T[:, :2]
        x0 = int(np.clip(np.floor(pc[:, 0].min()) - 2, 0, W))
        x1 = int(np.clip(np.ceil(pc[:, 0].max()) + 2, 0, W))
        y0 = int(np.clip(np.floor(pc[:, 1].min()) - 2, 0, H))
        y1 = int(np.clip(np.ceil(pc[:, 1].max()) + 2, 0, H))
        if x1 - x0 >= 2 and y1 - y0 >= 2:
            pre = scale / 0.8
            nw, nh = max(1, int(round((x1 - x0) * pre))), max(1, int(round((y1 - y0) * pre)))
            src = cv2.resize(rgb[y0:y1, x0:x1], (nw, nh), interpolation=cv2.INTER_AREA)
            sx, sy = nw / (x1 - x0), nh / (y1 - y0)
            P = np.array([[sx, 0, -x0 * sx], [0, sy, -y0 * sy], [0, 0, 1.0]])
            Tsrc = T @ np.linalg.inv(P)
    # continuous -> index convention: q_idx = A p_idx + (A*0.5 + b - 0.5)
    A, b = Tsrc[:2, :2], Tsrc[:2, 2]
    M = np.hstack([A, (A @ np.array([0.5, 0.5]) + b - 0.5)[:, None]])
    return cv2.warpAffine(src, M, (out_size, out_size), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT,
                          borderValue=(0, 0, 0))


def map_back(L_crop: np.ndarray, T: np.ndarray, flip: bool) -> np.ndarray:
    """Map (478,3) crop landmarks (px) back to original px, undoing the flip permutation and z scale."""
    Ti = np.linalg.inv(T)
    xy = (Ti[:2, :2] @ L_crop[:, :2].T).T + Ti[:2, 2]
    scale = float(np.sqrt(abs(np.linalg.det(T[:2, :2]))))
    out = np.empty_like(L_crop, dtype=np.float64)
    out[:, :2] = xy
    out[:, 2] = L_crop[:, 2] / scale
    if flip:
        out = out[SYMMETRY_PERM]
    return out


def _swap_lr(bs: dict) -> dict:
    out = {}
    for k, v in bs.items():
        if k.endswith("Left"):
            out[k[:-4] + "Right"] = v
        elif k.endswith("Right"):
            out[k[:-5] + "Left"] = v
        else:
            out[k] = v
    return out


def _photometric(rgb: np.ndarray, gamma: float, gain: float) -> np.ndarray:
    lut = np.clip(255.0 * gain * (np.arange(256) / 255.0) ** gamma, 0, 255).astype(np.uint8)
    return cv2.LUT(rgb, lut)


def landmark_bbox(L: np.ndarray) -> tuple:
    P = L[:N_MESH, :2]
    return (float(P[:, 0].min()), float(P[:, 1].min()), float(P[:, 0].max()), float(P[:, 1].max()))


def _iou(a, b) -> float:
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    ua = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / ua if ua > 0 else 0.0


def _iod(L: np.ndarray) -> float:
    return float(np.linalg.norm(L[33, :2] - L[263, :2])) + 1e-9


# ----------------------------------------------------------------------------------------------- passes
def _full_pass(rgb: np.ndarray, max_faces: int) -> list[RawFace]:
    H, W = rgb.shape[:2]
    k = 1.0
    work = rgb
    if max(H, W) > FULL_PASS_MAX_SIDE:
        k = FULL_PASS_MAX_SIDE / max(H, W)
        work = cv2.resize(rgb, (int(round(W * k)), int(round(H * k))), interpolation=cv2.INTER_AREA)
    faces = run_landmarker(work, num_faces=max_faces)
    if k != 1.0:
        kx, ky = work.shape[1] / W, work.shape[0] / H
        for f in faces:
            f.landmarks[:, 0] /= kx
            f.landmarks[:, 1] /= ky
            f.landmarks[:, 2] /= kx
    return faces


TILE_FRACTIONS = (0.5, 0.3, 0.18)   # tile side as a fraction of the short image side (coarse -> fine)
TILE_STRIDE = 0.6                   # stride as a fraction of the tile side (40 % overlap)
TILE_MIN_SIDE = 192                 # px; finer tiles add nothing for MediaPipe's 128 px detector input


def _tiled_pass(rgb: np.ndarray, max_faces: int) -> list[RawFace]:
    """Search for faces too small for the full-image pass: square tiles over a coarse-to-fine pyramid; stops at
    the first level that finds a face. Worst case (no face at all, 12 MP image) ~150 tiles."""
    H, W = rgb.shape[:2]
    m = min(H, W)
    found: list[RawFace] = []
    for frac in TILE_FRACTIONS:
        side = max(TILE_MIN_SIDE, frac * m)
        if side >= m * 0.99 and frac != TILE_FRACTIONS[0]:
            continue
        step = TILE_STRIDE * side
        nx = max(1, int(np.ceil(max(W - side, 0) / step)) + 1)
        ny = max(1, int(np.ceil(max(H - side, 0) / step)) + 1)
        xs = np.linspace(side / 2, max(side / 2, W - side / 2), nx)
        ys = np.linspace(side / 2, max(side / 2, H - side / 2), ny)
        size = int(min(512, max(256, side)))
        for cy in ys:
            for cx in xs:
                T = _similarity((cx, cy), side, 0.0, size, False)
                crop = warp_crop(rgb, T, size)
                for f in run_landmarker(crop, num_faces=max_faces):
                    L = map_back(f.landmarks, T, False)
                    bb = landmark_bbox(L)
                    # merge duplicates from overlapping tiles
                    if any(_iou(bb, landmark_bbox(g.landmarks)) > 0.3 for g in found):
                        continue
                    found.append(RawFace(L, f.blendshapes, f.transform))
        if found:
            break
        if side <= TILE_MIN_SIDE:
            break
    return found


def _crop_pass(rgb: np.ndarray, center, side: float, angle: float, size: int, flip: bool,
               gamma: float = 1.0, gain: float = 1.0) -> Optional[tuple[np.ndarray, dict, np.ndarray]]:
    T = _similarity(center, side, angle, size, flip)
    crop = warp_crop(rgb, T, size)
    if gamma != 1.0 or gain != 1.0:
        crop = _photometric(crop, gamma, gain)
    faces = run_landmarker(crop, num_faces=2)
    if not faces:
        return None
    target = (T @ np.array([center[0], center[1], 1.0]))[:2]
    d = [np.linalg.norm(f.landmarks[:N_MESH, :2].mean(0) - target) for f in faces]
    j = int(np.argmin(d))
    if d[j] > 0.3 * size:
        return None
    f = faces[j]
    L = map_back(f.landmarks, T, flip)
    bs = _swap_lr(f.blendshapes) if flip else f.blendshapes
    return L, bs, T


# ----------------------------------------------------------------------------------------------- visibility
_NORMAL_SIGN: Optional[float] = None


def _normal_sign() -> float:
    """Sign that makes OBJ-winding normals point *out of the face* in the image-like frame (x right, y down,
    z away from camera). Determined from the canonical model itself (nose-tip normal must point to -z)."""
    global _NORMAL_SIGN
    if _NORMAL_SIGN is None:
        from .topology import canonical_head_frame_mm
        n = vertex_normals(canonical_head_frame_mm())
        _NORMAL_SIGN = -1.0 if n[4, 2] > 0 else 1.0
    return _NORMAL_SIGN


_RING2: Optional[np.ndarray] = None
_OVAL_IDS = np.array([10, 21, 54, 58, 67, 93, 103, 109, 127, 132, 136, 148, 149, 150, 152, 162, 172, 176, 234, 251,
                      284, 288, 297, 323, 332, 338, 356, 361, 365, 377, 378, 379, 389, 397, 400, 454])


def _ring2() -> np.ndarray:
    """(468, 898) bool: triangles within the 2-ring neighbourhood of each vertex (never count as occluders)."""
    global _RING2
    if _RING2 is None:
        A = np.zeros((N_MESH, len(TRIANGLES)), dtype=np.int32)
        for k in range(3):
            A[TRIANGLES[:, k], np.arange(len(TRIANGLES))] = 1
        N1 = (A @ A.T) > 0
        _RING2 = (N1.astype(np.int32) @ A) > 0
    return _RING2


def estimate_visibility(L: np.ndarray, raster: int = 256) -> np.ndarray:
    """Per-landmark visibility 0..1 from self-occlusion (orthographic approximation in image space).

    facing = soft ramp of cos(angle between outward vertex normal and the direction to the camera) over [0, 0.25]
    (face-oval points lie on the occluding contour where cos ~ 0 by definition: ramp over [-0.10, 0.15]);
    occlusion = painter's-algorithm triangle-id buffer: the landmark is occluded if the triangle covering its pixel is
    outside its 2-ring mesh neighbourhood and lies closer to the camera by more than 3 % of the face width (soft ramp
    over a further 3 %). Iris points inherit the visibility of their eye-fissure landmarks.
    """
    L = np.asarray(L, dtype=np.float64)
    P = L[:N_MESH]
    n = vertex_normals(P) * _normal_sign()
    cos = -n[:, 2]
    facing = np.clip(cos / 0.25, 0.0, 1.0)
    facing[_OVAL_IDS] = np.clip((cos[_OVAL_IDS] + 0.10) / 0.25, 0.0, 1.0)
    x0, y0 = P[:, 0].min(), P[:, 1].min()
    w = max(P[:, 0].max() - x0, P[:, 1].max() - y0, 1e-6)
    s = (raster - 1) / w
    q = (P[:, :2] - [x0, y0]) * s
    tri_z = P[TRIANGLES, 2].mean(axis=1)
    order = np.argsort(-tri_z)  # far -> near (painter's algorithm)
    idbuf = np.full((raster, raster), -1, dtype=np.int32)
    for t in order:
        pts = np.round(q[TRIANGLES[t]]).astype(np.int32)
        cv2.fillConvexPoly(idbuf, pts, int(t))
    qi = np.clip(np.round(q).astype(int), 0, raster - 1)
    tvis = idbuf[qi[:, 1], qi[:, 0]]
    occl = np.ones(N_MESH)
    has = tvis >= 0
    idx = np.where(has)[0]
    foreign = ~_ring2()[idx, tvis[idx]]
    tol = 0.03 * w
    excess = P[idx, 2] - tri_z[tvis[idx]] - tol
    occl[idx] = np.where(foreign, np.clip(1.0 - excess / tol, 0.0, 1.0), 1.0)
    vis = facing * occl
    out = np.ones(N_LANDMARKS)
    out[:N_MESH] = vis
    # iris: use the eye-ring landmarks around each iris
    out[468:473] = np.mean(vis[[33, 133, 159, 145]])
    out[473:478] = np.mean(vis[[263, 362, 386, 374]])
    return out


# ----------------------------------------------------------------------------------------------- main
def _seed_for(rgb: np.ndarray, extra: int) -> int:
    return (zlib.crc32(np.ascontiguousarray(rgb[::17, ::17]).tobytes()) + 7919 * extra) & 0xFFFFFFFF


def _tta_face(rgb: np.ndarray, L0: np.ndarray, bs0: dict, K: int, seed: int) -> dict:
    """Refinement + TTA for one face. Returns dict(samples, blendshape_list, info)."""
    bb = landmark_bbox(L0)
    center = ((bb[0] + bb[2]) / 2.0, (bb[1] + bb[3]) / 2.0)
    side = CROP_FACTOR * max(bb[2] - bb[0], bb[3] - bb[1])
    rng = np.random.default_rng(seed)
    samples, bss, params = [], [], []
    t0 = time.perf_counter()
    r = _crop_pass(rgb, center, side, 0.0, CROP_SIZE, False)
    refined = r is not None
    if r is not None:
        samples.append(r[0]); bss.append(r[1]); params.append({"pass": 0, "flip": False})
    else:
        samples.append(L0.copy()); bss.append(bs0); params.append({"pass": 0, "flip": False, "fallback": "full_image"})
    for k in range(1, max(1, K)):
        sc = float(np.exp(rng.uniform(-0.10, 0.10)))
        ang = float(rng.uniform(-8.0, 8.0))
        dx, dy = rng.uniform(-0.06, 0.06, size=2) * side
        size = int(rng.choice([448, 512, 576]))
        gamma = float(np.exp(rng.uniform(-0.25, 0.25)))
        gain = float(rng.uniform(0.88, 1.12))
        flip = (k % 2 == 1)
        r = _crop_pass(rgb, (center[0] + dx, center[1] + dy), side * sc, ang, size, flip, gamma, gain)
        p = {"pass": k, "flip": flip, "scale": sc, "angle": ang, "shift": [float(dx), float(dy)], "size": size,
             "gamma": gamma, "gain": gain}
        if r is None:
            p["failed"] = True
            params.append(p)
            continue
        samples.append(r[0]); bss.append(r[1]); params.append(p)
    S = np.stack(samples)
    # outlier rejection against the per-coordinate median
    med = np.median(S, axis=0)
    iod = _iod(med)
    dev = np.mean(np.linalg.norm(S[:, :, :2] - med[None, :, :2], axis=2), axis=1) / iod
    keep = dev <= OUTLIER_IOD
    if keep.sum() < max(1, (len(S) + 1) // 2):
        keep = dev <= np.sort(dev)[max(0, (len(S) + 1) // 2 - 1)]
    S_kept = S[keep]
    kept_bs = [b for b, kk in zip(bss, keep) if kk]
    info = {"refined": refined, "n_requested": int(K), "n_succeeded": int(len(S)), "n_kept": int(keep.sum()),
            "pass_deviation_iod": [float(x) for x in dev], "crop_center": [float(center[0]), float(center[1])],
            "crop_side_px": float(side), "seconds": time.perf_counter() - t0, "passes": params}
    return {"samples": S_kept, "bs": kept_bs, "info": info}


def _aggregate_bs(bss: list[dict]) -> tuple[dict, dict]:
    if not bss:
        return {}, {}
    keys = sorted(set().union(*[b.keys() for b in bss]))
    mean = {k: float(np.mean([b.get(k, 0.0) for b in bss])) for k in keys}
    sd = {k: (float(np.std([b.get(k, 0.0) for b in bss], ddof=1)) if len(bss) > 1 else None) for k in keys}
    return mean, sd


_REGION_K: Optional[np.ndarray] = None
_REGION_NAMES: Optional[list] = None


def landmark_regions() -> list:
    """Region label per landmark (precedence iris > eyes > brows > lips > nose > face_oval > other_mesh), matching
    the region sets of the validation report (MediaPipe FaceLandmarksConnections)."""
    global _REGION_NAMES
    if _REGION_NAMES is None:
        from mediapipe.tasks.python.vision import FaceLandmarksConnections as C

        def ids(*names):
            out = set()
            for n in names:
                for c in getattr(C, n):
                    out.add(c.start)
                    out.add(c.end)
            return out
        sets = [("iris", set(range(468, 478))),
                ("eyes", ids("FACE_LANDMARKS_LEFT_EYE", "FACE_LANDMARKS_RIGHT_EYE")),
                ("brows", ids("FACE_LANDMARKS_LEFT_EYEBROW", "FACE_LANDMARKS_RIGHT_EYEBROW")),
                ("lips", ids("FACE_LANDMARKS_LIPS")), ("nose", ids("FACE_LANDMARKS_NOSE")),
                ("face_oval", ids("FACE_LANDMARKS_FACE_OVAL"))]
        lab = []
        for i in range(N_LANDMARKS):
            lab.append(next((n for n, st in sets if i in st), "other_mesh"))
        _REGION_NAMES = lab
    return _REGION_NAMES


def landmark_sd_factors() -> tuple[np.ndarray, dict]:
    """Per-landmark SD inflation factor (calibrated, see geometry/calibration.py) and the per-region table."""
    global _REGION_K
    from ..geometry.calibration import LANDMARK_SD_K95_RENDER, LANDMARK_SD_REAL_FACTOR
    table = {k: float(v * LANDMARK_SD_REAL_FACTOR) for k, v in LANDMARK_SD_K95_RENDER.items()}
    if _REGION_K is None:
        _REGION_K = np.array([table[r] for r in landmark_regions()])
    return _REGION_K, table


def detect_faces(img: ImageInput, tta: int = DEFAULT_TTA, max_faces: int = 5, tta_all_faces: bool = False,
                 seed: Optional[int] = None, inflate_sd: bool = True) -> list[FaceObservation]:
    """Detect faces and landmarks with refinement + TTA. Returns faces sorted by size (largest first).

    ``tta`` = total passes K for the primary face (1 = refinement only, no TTA scatter). Secondary faces get
    K=1 unless ``tta_all_faces``.
    """
    rgb = img.rgb
    H, W = rgb.shape[:2]
    t0 = time.perf_counter()
    raw = _full_pass(rgb, max_faces)
    strategy = "full_image"
    if not raw:
        raw = _tiled_pass(rgb, max_faces)
        strategy = "tiled"
    t_detect = time.perf_counter() - t0
    if not raw:
        return []
    raw.sort(key=lambda f: -((lambda b: (b[2] - b[0]) * (b[3] - b[1]))(landmark_bbox(f.landmarks))))
    raw = raw[:max_faces]
    n = len(raw)
    areas = [(lambda b: (b[2] - b[0]) * (b[3] - b[1]))(landmark_bbox(f.landmarks)) for f in raw]
    out: list[FaceObservation] = []
    for i, f in enumerate(raw):
        K = int(tta) if (i == 0 or tta_all_faces) else 1
        K = max(1, K)
        s = _seed_for(rgb, i) if seed is None else int(seed) + i
        r = _tta_face(rgb, f.landmarks, f.blendshapes, K, s)
        S_tta = r["samples"]
        L = S_tta.mean(axis=0)
        if len(S_tta) > 1:
            sd_tta = S_tta[:, :, :2].std(axis=0, ddof=1)
        else:
            sd_tta = np.full((N_LANDMARKS, 2), np.nan)
        # calibrated uncertainty: per-region inflation of the TTA SD and of the sample spread (VAL-v1 section 6)
        if inflate_sd:
            kf, table = landmark_sd_factors()
            sd = sd_tta * kf[:, None]
            S = L[None] + (S_tta - L[None]) * kf[None, :, None]
            infl = {"applied_to_samples": True, "applied_to_sd": True, "factors": table,
                    "source": "VAL-v1 section 6 k95 by region x 4.50/3.61 real-face factor (geometry/calibration.py)"}
        else:
            sd, S = sd_tta, S_tta
            infl = {"applied_to_samples": False, "applied_to_sd": False, "factors": {}}
        bs, bs_sd = _aggregate_bs(r["bs"])
        bb = landmark_bbox(L)
        vis = estimate_visibility(L)
        meta = {"strategy": strategy, "detect_seconds": t_detect, "tta": r["info"], "blendshapes_sd": bs_sd,
                "relative_area": float(areas[i] / areas[0]) if areas[0] > 0 else None,
                "bbox_area_fraction": float(areas[i] / (W * H)),
                "truncated": bool(bb[0] < 0 or bb[1] < 0 or bb[2] > W or bb[3] > H),
                "iod_px": _iod(L), "face_width_px": float(bb[2] - bb[0]),
                "full_pass_landmarks": f.landmarks, "landmark_sd_inflation": infl,
                "landmark_sd_tta": sd_tta, "landmark_samples_tta": S_tta}
        fo = FaceObservation(input_id=img.input_id, face_index=i, n_faces_in_image=n, bbox=bb, landmarks=L,
                             landmark_sd=sd, landmark_samples=S, visibility=vis, blendshapes=bs,
                             mp_transform=f.transform, meta=meta)
        try:
            from .lateral import features as _lat_features
            fo.meta["lateral_features"] = _lat_features(rgb, fo)
        except Exception as e:  # pragma: no cover - diagnostics only
            fo.meta["lateral_features"] = {"error": f"{type(e).__name__}: {e}"}
        out.append(fo)
    return out
