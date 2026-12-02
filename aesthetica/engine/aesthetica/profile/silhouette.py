"""Head/neck silhouette for lateral views: person segmentation (MediaPipe selfie multiclass) + edge refinement.

Coordinates returned to callers are image pixels in the engine's CORNER convention (pixel (c, r) spans
[c, c+1) x [r, r+1); centre at +0.5), after EXIF orientation. Internally OpenCV index coordinates (pixel centre at
integer positions) are used; ``_to_corner`` converts.

Pipeline
--------
1. Global pass: the image is padded to a square by edge replication (MediaPipe's segmenter showed spurious
   detections on non-square renders) and segmented; person = 1 - P(background).
2. Head ROI: largest face-skin component (+ hair) -> square crop (2.4 x face-skin height) around it.
3. Refined pass on the crop (multiclass + hair segmenter). Optional test-time augmentation: the crop is jittered
   in scale/position and the pass repeated (``tta`` > 1).
4. Facing direction from (a) face-skin vs hair/body-skin along the left/right head boundary and (b) the side with
   the strongest sharp protrusion (nose).
5. Outer contour of the person mask -> anterior profile (vertex -> face -> neck, stopping at clothing / image
   border) -> sub-pixel edge refinement along the contour normals (max gradient of the image projected on the local
   foreground-background colour difference; parabolic peak; falls back to the mask boundary at low contrast).
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Optional

import cv2
import numpy as np

from . import curve as C

SEG_MAX_SIDE = 1024        # working resolution of the crop grid
HEAD_CROP_FACTOR = 2.4     # crop side / face-skin height


@dataclass
class Silhouette:
    facing: int                       # +1 = face points to image right, -1 = image left
    facing_confidence: float          # 0..1
    facing_evidence: dict
    anterior_px: np.ndarray           # (N,2) anterior profile, image px (corner convention), ordered vertex -> neck
    anterior_canon: np.ndarray        # (N,2) same, mirrored so the face points to +x (x' = W - x for facing -1)
    labels: np.ndarray                # (N,) str class at the inside of each contour point: face/hair/body/clothes/other
    hair_prob: np.ndarray             # (N,) hair probability just inside the contour (max of multiclass + hair model)
    contrast: np.ndarray              # (N,) |F-B| colour contrast (0..255) at each point
    refined: np.ndarray               # (N,) bool, edge refinement applied
    offset_px: np.ndarray             # (N,) refinement offset along the outward normal (px)
    head_box: tuple                   # (x0,y0,x1,y1) image px
    crop_box: tuple
    px_per_mm_guess: float            # coarse scale from the head size (refined later from landmarks)
    stop_reason: str                  # why the anterior profile ends at the bottom
    masks: dict = field(default_factory=dict)   # crop-grid probability maps (person, hair, face, body, clothes, other)
    crop_scale: float = 1.0           # crop-grid px per image px
    hair_multiclass: Optional[np.ndarray] = None   # (N,) multiclass hair prob inside the contour (scalp hair; not brows)
    hair_model: Optional[np.ndarray] = None        # (N,) hair-segmenter prob inside (also fires on beards and brows)
    meta: dict = field(default_factory=dict)


class SilhouetteError(RuntimeError):
    def __init__(self, code: str, msg: str):
        super().__init__(msg)
        self.code = code


# ----------------------------------------------------------------------------------------------- segmentation

def _seg(rgb: np.ndarray) -> np.ndarray:
    from aesthetica.segment import models
    return models.run(models.MULTICLASS_MODEL, rgb)


def _hair(rgb: np.ndarray) -> np.ndarray:
    from aesthetica.segment import models
    out = models.run(models.HAIR_MODEL, rgb)
    return out[..., -1]


def _square_pad(rgb: np.ndarray):
    H, W = rgb.shape[:2]
    S = max(H, W)
    top = (S - H) // 2; left = (S - W) // 2
    pad = cv2.copyMakeBorder(rgb, top, S - H - top, left, S - W - left, cv2.BORDER_REPLICATE)
    return pad, left, top


def global_pass(rgb: np.ndarray, max_side: int = 512) -> dict:
    """Multiclass probabilities on a downscaled full image. Returns maps (h,w,6) and the image->map scale."""
    pad, left, top = _square_pad(rgb)
    S = pad.shape[0]
    sc = min(1.0, max_side / S)
    small = cv2.resize(pad, (max(1, round(S * sc)),) * 2, interpolation=cv2.INTER_AREA) if sc < 1 else pad
    P = _seg(small)
    H, W = rgb.shape[:2]
    x0 = int(round(left * sc)); y0 = int(round(top * sc))
    P = P[y0:y0 + max(1, round(H * sc)), x0:x0 + max(1, round(W * sc))]
    return {"P": P, "scale": P.shape[1] / W}


def _crop_pass(rgb: np.ndarray, box, work_scale: float, with_hair: bool = True) -> dict:
    x0, y0, x1, y1 = box
    crop = rgb[y0:y1, x0:x1]
    h, w = crop.shape[:2]
    pad, left, top = _square_pad(crop)
    P = _seg(pad)[top:top + h, left:left + w]
    out = {"P": P}
    if with_hair:
        out["hair_model"] = _hair(pad)[top:top + h, left:left + w]
    gw, gh = max(1, round(w * work_scale)), max(1, round(h * work_scale))
    out = {k: cv2.resize(v, (gw, gh), interpolation=cv2.INTER_LINEAR) for k, v in out.items()}
    return out


def locate_head(rgb: np.ndarray, face=None) -> dict:
    """Head ROI from the global segmentation; a MediaPipe face box is only a fallback (MediaPipe fits on profile
    photos are often spurious)."""
    try:
        return _locate_head_seg(rgb)
    except SilhouetteError:
        if face is not None and getattr(face, "bbox", None) is not None:
            x0, y0, x1, y1 = [float(v) for v in face.bbox]
            fh = max(y1 - y0, x1 - x0)
            return {"cx": (x0 + x1) / 2, "cy": (y0 + y1) / 2, "face_h": fh * 1.15, "source": "face_observation",
                    "global": None}
        raise


def _locate_head_seg(rgb: np.ndarray) -> dict:
    g = global_pass(rgb)
    P = g["P"]; sc = g["scale"]
    face = P[..., 3]
    person = 1.0 - P[..., 0]
    fm = (face > 0.5).astype(np.uint8)
    n, lab, stats, cents = cv2.connectedComponentsWithStats(fm, 8)
    if n <= 1:
        raise SilhouetteError("no_person", "no face-skin region found by the person segmentation")
    # score face-skin components: area x compactness x (1 - fraction of the bbox perimeter on the image border)^2.
    # (MediaPipe's multiclass model hallucinates 'face skin' on flat grey studio backgrounds, typically as tall
    # blobs glued to the image border.)
    gh, gw = fm.shape
    best, best_sc = None, -1.0
    for k in range(1, n):
        bx, by, bw, bh, area = stats[k]
        if area < 30:
            continue
        compact = area / float(bw * bh)
        border = ((bx == 0) * bh + (bx + bw >= gw) * bh + (by == 0) * bw + (by + bh >= gh) * bw) / float(2 * (bw + bh))
        aspect = max(bw, bh) / max(1.0, min(bw, bh))
        sc_k = area * compact * (1.0 - border) ** 2 / (1.0 + max(0.0, aspect - 2.0))
        if sc_k > best_sc:
            best, best_sc = k, sc_k
    if best is None:
        raise SilhouetteError("face_too_small", "face region too small for lateral analysis")
    bx, by, bw, bh = stats[best, :4]
    fh = max(bh, 0.8 * bw) / sc
    cx = (bx + bw / 2) / sc; cy = (by + bh / 2) / sc
    return {"cx": cx, "cy": cy, "face_h": float(fh), "source": "segmentation", "global": g,
            "person_frac": float((person > 0.5).mean())}


# ----------------------------------------------------------------------------------------------- contour utils

def _to_corner(P):
    return np.asarray(P, float) + 0.5


def _outer_contour(mask: np.ndarray) -> np.ndarray:
    m = (mask > 0.5).astype(np.uint8)
    n, lab, stats, _ = cv2.connectedComponentsWithStats(m, 8)
    if n <= 1:
        return np.zeros((0, 2))
    k = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
    m = (lab == k).astype(np.uint8)
    # fill holes (mouth, eye sockets in odd segmentations)
    cs, _ = cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    cnt = max(cs, key=cv2.contourArea)[:, 0, :].astype(float)
    return cnt


def _subpixel_iso(prob: np.ndarray, cnt: np.ndarray, level: float = 0.5) -> np.ndarray:
    """Move integer boundary pixels to the sub-pixel iso-line of `prob` along the local gradient."""
    gy, gx = np.gradient(prob.astype(np.float32))
    xi = np.clip(cnt[:, 0].astype(int), 0, prob.shape[1] - 1)
    yi = np.clip(cnt[:, 1].astype(int), 0, prob.shape[0] - 1)
    g = np.c_[gx[yi, xi], gy[yi, xi]]
    gn = np.linalg.norm(g, axis=1)
    v = prob[yi, xi]
    step = np.where(gn > 1e-4, (level - v) / np.maximum(gn, 1e-4), 0.0)
    step = np.clip(step, -1.0, 1.0)
    return cnt + (g / np.maximum(gn, 1e-4)[:, None]) * step[:, None]


def _bilinear(img: np.ndarray, X: np.ndarray, Y: np.ndarray) -> np.ndarray:
    mx = X.astype(np.float32); my = Y.astype(np.float32)
    return cv2.remap(img, mx, my, interpolation=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)


def refine_edges(img_f: np.ndarray, P: np.ndarray, normals: np.ndarray, radius: float, step: float = 0.25,
                 min_contrast: float = 10.0) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Edge refinement along outward normals.

    img_f: float32 HxWx3 image (OpenCV index coords). P: (N,2) points (index coords). normals: (N,2) unit outward.
    For each point the colour profile along the normal over [-radius, +radius] is projected on the direction
    F - B (F = median of the inner third, B = median of the outer third); the refined boundary is the parabolic
    peak of the derivative of that projection nearest to the strongest response (prior: |t| small).
    Returns (refined points, offsets, contrast, ok-mask)."""
    ts = np.arange(-radius, radius + 1e-9, step)
    X = P[:, 0:1] + normals[:, 0:1] * ts[None]
    Y = P[:, 1:2] + normals[:, 1:2] * ts[None]
    S = _bilinear(img_f, X, Y)                     # (N, T, 3)
    nT = len(ts)
    k3 = max(2, nT // 3)
    F = np.median(S[:, :k3], axis=1)
    B = np.median(S[:, -k3:], axis=1)
    D = F - B
    con = np.linalg.norm(D, axis=1)
    proj = np.einsum("ntc,nc->nt", S - B[:, None], D) / np.maximum(con ** 2, 1e-6)[:, None]   # ~alpha 1..0
    g = -np.gradient(proj, axis=1)                 # positive at the fg->bg transition
    prior = np.exp(-0.5 * (ts / (0.6 * radius)) ** 2)
    score = g * prior[None]
    j = np.argmax(score, axis=1)
    jj = np.clip(j, 1, nT - 2)
    a = g[np.arange(len(P)), jj - 1]; b = g[np.arange(len(P)), jj]; c = g[np.arange(len(P)), jj + 1]
    den = a - 2 * b + c
    frac = np.divide(0.5 * (a - c), den, out=np.zeros_like(den), where=np.abs(den) > 1e-9)
    frac = np.clip(frac, -0.5, 0.5)
    t = ts[jj] + frac * step
    ok = (con >= min_contrast) & (g[np.arange(len(P)), jj] > 0.15 / step * step) & (j > 0) & (j < nT - 1)
    t = np.where(ok, t, 0.0)
    return P + normals * t[:, None], t, con, ok


def _normals(P: np.ndarray, outward_sign: float) -> np.ndarray:
    d = np.gradient(P, axis=0)
    d /= np.linalg.norm(d, axis=1, keepdims=True) + 1e-12
    return outward_sign * np.c_[d[:, 1], -d[:, 0]]


# ----------------------------------------------------------------------------------------------- main

def extract(rgb: np.ndarray, face=None, tta_jitter: Optional[dict] = None, refine: str = "edge+grabcut",
            head: Optional[dict] = None, with_hair: bool = True) -> Silhouette:
    """Extract the lateral silhouette. `tta_jitter` = {"scale": s, "dx": fx, "dy": fy} perturbs the crop
    (fractions of the crop side); `refine` in {"none", "edge"}."""
    H, W = rgb.shape[:2]
    head = head or locate_head(rgb, face)
    side = HEAD_CROP_FACTOR * head["face_h"]
    cx, cy = head["cx"], head["cy"] + 0.05 * side
    if tta_jitter:
        side *= tta_jitter.get("scale", 1.0)
        cx += tta_jitter.get("dx", 0.0) * side
        cy += tta_jitter.get("dy", 0.0) * side
    x0 = int(max(0, np.floor(cx - side / 2))); x1 = int(min(W, np.ceil(cx + side / 2)))
    y0 = int(max(0, np.floor(cy - side / 2))); y1 = int(min(H, np.ceil(cy + side / 2)))
    if x1 - x0 < 32 or y1 - y0 < 32:
        raise SilhouetteError("roi_too_small", "head region too small")
    long_side = max(x1 - x0, y1 - y0)
    ws = min(1.0, SEG_MAX_SIDE / long_side)
    cp = _crop_pass(rgb, (x0, y0, x1, y1), ws, with_hair=with_hair)
    P = cp["P"]
    g = head.get("global")
    if g is not None:
        # fuse with the global pass: per pixel keep the pass that is more confident it sees a person. The crop pass
        # alone occasionally drops thin protrusions (a whole nasal tip at 0.2-0.5 P(person) on a down-scaled render
        # where the crop was clipped by the image border); spurious background blobs of the global pass are removed
        # by the connected-component selection below.
        gh_, gw_ = P.shape[:2]
        uu, vv = np.meshgrid(np.arange(gw_, dtype=np.float32), np.arange(gh_, dtype=np.float32))
        sc_g = g["scale"]
        mx = ((x0 + (uu + 0.5) / ws) * sc_g - 0.5).astype(np.float32)
        my = ((y0 + (vv + 0.5) / ws) * sc_g - 0.5).astype(np.float32)
        Pg = np.stack([cv2.remap(np.ascontiguousarray(g["P"][..., c]), mx, my, cv2.INTER_LINEAR,
                                 borderMode=cv2.BORDER_REPLICATE) for c in range(P.shape[2])], axis=-1)
        use_g = (1.0 - Pg[..., 0]) > (1.0 - P[..., 0]) + 0.15
        P = np.where(use_g[..., None], Pg, P)
    person = 1.0 - P[..., 0]
    hair = np.maximum(P[..., 1], cp.get("hair_model", P[..., 1]))
    face_p = P[..., 3]; body = P[..., 2]; clothes = P[..., 4]; other = P[..., 5]
    masks = {"person": person, "hair": hair, "face_skin": face_p, "body_skin": body, "clothes": clothes,
             "other": other, "hair_multiclass": P[..., 1], "hair_model": cp.get("hair_model")}

    # keep only the person component that contains the face (drops spurious background blobs)
    pm = (person > 0.5).astype(np.uint8)
    ncc, lab, stats, _ = cv2.connectedComponentsWithStats(pm, 8)
    if ncc > 2:
        cy_g = (head["cy"] - y0 + 0.5) * ws - 0.5
        cx_g = (head["cx"] - x0 + 0.5) * ws - 0.5
        yy, xx = np.nonzero(face_p > 0.5)
        kbest = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
        if len(yy):
            dist = np.hypot(yy - cy_g, xx - cx_g)
            near = dist <= np.percentile(dist, 30)
            keep = np.bincount(lab[yy[near], xx[near]], minlength=ncc)
            keep[0] = 0
            if keep.max() > 0:
                kbest = int(np.argmax(keep))
        sel = (lab == kbest)
        person = np.where(sel, person, np.minimum(person, 0.49)).astype(np.float32)
        face_p = np.where(sel, face_p, 0.0).astype(np.float32)
    cnt = _outer_contour(person)
    if len(cnt) < 50:
        raise SilhouetteError("no_silhouette", "person silhouette not found in the head region")
    cnt = _subpixel_iso(person, cnt)
    # to image index coords
    toimg = lambda Q: np.c_[(Q[:, 0] + 0.5) / ws - 0.5 + x0, (Q[:, 1] + 0.5) / ws - 0.5 + y0]
    cnt_img = toimg(cnt)
    gh, gw = person.shape

    # ------------------------------------------------ facing direction
    fm = (person > 0.5)
    rows = np.where(fm.any(1))[0]
    top_row = rows.min()
    face_rows = np.where((face_p > 0.5).any(1))[0]
    if len(face_rows) == 0:
        raise SilhouetteError("no_face_skin", "no face skin in the head crop")
    r0, r1 = top_row, face_rows.max()
    sides = {"L": [], "R": []}
    inset = max(2, int(round(0.01 * gw)))
    for r in range(r0, r1 + 1, max(1, (r1 - r0) // 120 or 1)):
        cols = np.where(fm[r])[0]
        if len(cols) < 2 * inset + 2:
            continue
        sides["L"].append(face_p[r, min(gw - 1, cols.min() + inset)])
        sides["R"].append(face_p[r, max(0, cols.max() - inset)])
    fL = float(np.mean(sides["L"])) if sides["L"] else 0.0
    fR = float(np.mean(sides["R"])) if sides["R"] else 0.0
    # protrusion cue: horizontal extent profile; the nose makes a sharp local extremum on the face side
    prot = {}
    for sgn, key in ((-1, "L"), (1, "R")):
        ext = []
        for r in range(r0, r1 + 1):
            cols = np.where(fm[r])[0]
            ext.append(np.nan if len(cols) == 0 else (cols.max() if sgn > 0 else -cols.min()))
        e = np.asarray(ext, float)
        e = e[~np.isnan(e)]
        if len(e) > 10:
            win = max(3, len(e) // 12)
            k = np.ones(win) / win
            base = np.convolve(np.r_[np.full(win, e[0]), e, np.full(win, e[-1])], k, "same")[win:-win]
            prot[key] = float(np.max(e - base) / (len(e) + 1e-9))
        else:
            prot[key] = 0.0
    skin_cue = fR - fL
    prot_cue = prot["R"] - prot["L"]
    # face skin on one side of the head outline is the primary cue (hair buns/ponytails produce large protrusions
    # on the back of the head, so the protrusion cue only breaks ties when the skin cue is weak, e.g. bald heads
    # with skin-coloured scalp labelled as face skin)
    score = 2.0 * skin_cue + (20.0 * prot_cue if abs(skin_cue) < 0.2 else 0.0)
    facing = 1 if score >= 0 else -1
    conf = float(np.tanh(abs(score) * 2.0))
    ev = {"face_skin_boundary_L": fL, "face_skin_boundary_R": fR, "protrusion_L": prot["L"], "protrusion_R": prot["R"],
          "score": float(score), "skin_vs_protrusion_agree": bool(np.sign(skin_cue) == np.sign(prot_cue))}

    # ------------------------------------------------ anterior profile in canonical frame (face -> +x)
    canon = cnt_img.copy()
    if facing < 0:
        canon[:, 0] = (W - 1) - canon[:, 0]
    n = len(canon)
    # contour orientation: OpenCV external contours are ordered counter-clockwise in image coords (y down) ->
    # determine traversal direction that goes from the top point towards +x
    itop = int(np.argmin(canon[:, 1] + 1e-6 * -canon[:, 0]))
    look = max(5, n // 100)
    dirn = 1 if canon[(itop + look) % n, 0] > canon[(itop - look) % n, 0] else -1
    order = np.array([(itop + dirn * k) % n for k in range(n)])
    A = canon[order]
    # grid coordinates of the same points (for labels)
    G = cnt[order]
    # stop at clothing, the crop bottom, or when the contour turns upwards on the back/shoulder side
    lab_names = np.array(["background", "hair", "body", "face", "clothes", "other"])
    # inside label: sample probability maps a few grid px inside the contour
    nrm = _normals(G, 1.0)
    # make normals point outward: test with the person map
    probe = G + 3 * nrm
    # orientation test only where the contour and the probe are away from the crop/image border (contours running
    # along a clipped border would otherwise vote with the wrong sign)
    valid = (probe[:, 0] >= 2) & (probe[:, 0] < gw - 3) & (probe[:, 1] >= 2) & (probe[:, 1] < gh - 3) & \
            (G[:, 0] >= 4) & (G[:, 0] < gw - 5) & (G[:, 1] >= 4) & (G[:, 1] < gh - 5)
    if valid.sum() < 10:
        valid = np.ones(len(G), bool)
    xi = np.clip(probe[:, 0].astype(int), 0, gw - 1); yi = np.clip(probe[:, 1].astype(int), 0, gh - 1)
    if person[yi, xi][valid].mean() > 0.5:
        nrm = -nrm
    inside = G - 3 * nrm
    xi = np.clip(np.round(inside[:, 0]).astype(int), 0, gw - 1); yi = np.clip(np.round(inside[:, 1]).astype(int), 0, gh - 1)
    cls = P[yi, xi].argmax(-1)
    labels = lab_names[cls]
    hairp = hair[yi, xi]
    hair_mc_c = P[..., 1][yi, xi]
    hair_hm_c = masks["hair_model"][yi, xi] if masks.get("hair_model") is not None else hair_mc_c
    stop = len(A)
    stop_reason = "end_of_contour"
    face_bottom_img = (face_rows.max() + 0.5) / ws - 0.5 + y0
    y_img = cnt_img[order][:, 1]
    yb = (y1 - 1) - 2.0
    for k in range(len(A)):
        if k > 10 and labels[k] == "clothes" and y_img[k] > face_bottom_img:
            run = labels[k:k + 6]
            if np.mean(run == "clothes") > 0.65:
                stop, stop_reason = k, "clothing"
                break
        if y_img[k] >= yb and k > 10:
            stop, stop_reason = k, "crop_or_image_border"
            break
        if k > 10 and A[k, 1] < A[k - 1, 1] - 0.5 and y_img[k] > face_bottom_img + 0.6 * head["face_h"]:
            stop, stop_reason = k, "contour_turns_up"
            break
    order = order[:stop]
    A = A[:stop]; G = G[:stop]; labels = labels[:stop]; hairp = hairp[:stop]; nrm_g = nrm[:stop]
    hair_mc_c = hair_mc_c[:stop]; hair_hm_c = hair_hm_c[:stop]
    if len(A) < 40:
        raise SilhouetteError("short_profile", "anterior profile contour too short")
    # resample in image px (1 px), carry labels by nearest
    A_img = cnt_img[order]
    s = C.arclength(A_img)
    step = 0.5
    t = np.arange(0, s[-1], step)
    Ai = np.c_[np.interp(t, s, A_img[:, 0]), np.interp(t, s, A_img[:, 1])]
    idx = np.clip(np.searchsorted(s, t), 0, len(s) - 1)
    labels = labels[idx]; hairp = hairp[idx]; hair_mc_c = hair_mc_c[idx]; hair_hm_c = hair_hm_c[idx]
    Ai = C.smooth(Ai, 1.0 / step)

    # ------------------------------------------------ edge refinement in the original image
    img_f = rgb.astype(np.float32)
    nr = _normals(Ai, 1.0)
    # outward = away from the person: check with the person map
    pr = (Ai + 2 * nr + 0.5 - [x0, y0]) * ws - 0.5
    xi = np.clip(pr[:, 0].astype(int), 0, gw - 1); yi = np.clip(pr[:, 1].astype(int), 0, gh - 1)
    if person[yi, xi].mean() > 0.5:
        nr = -nr
    radius = max(3.0, 1.6 / ws * (long_side * ws / 256.0))
    offs = np.zeros(len(Ai)); con = np.zeros(len(Ai)); ok = np.zeros(len(Ai), bool)
    Ar = Ai
    gc_meta = {}
    if refine in ("edge", "edge+grabcut"):
        Ar, offs, con, ok = refine_edges(img_f, Ai, nr, radius)
        # robustify: median filter of offsets along the contour, reject isolated jumps
        k = 7
        o = offs.copy()
        pad = np.r_[o[k:0:-1], o, o[-2:-k - 2:-1]]
        med = np.median(np.lib.stride_tricks.sliding_window_view(pad, 2 * k + 1), axis=1)[:len(o)]
        bad = np.abs(o - med) > max(1.0, 0.25 * radius)
        o = np.where(bad, med, o)
        o = np.where(ok, o, np.where(np.abs(med) > 0, med * ok.mean(), 0.0))
        Ar = Ai + nr * o[:, None]
        offs = o
    Ar = C.smooth(Ar, 0.6 / step)
    if refine == "edge+grabcut":
        # stage 2: GrabCut in a band around the stage-1 contour (recovers narrow notches such as the stomion and
        # resists background clutter), then a short-radius edge refinement without median suppression
        try:
            t_gc = time.time()
            seg, sc_gc = grabcut_band(rgb, _to_corner(Ar), facing, band=max(4.0, 1.2 * radius))
            A2 = C.smooth(C.resample(seg - 0.5, step), 1.0 / step)
            n2 = _normals(A2, 1.0)
            # outward: the side away from the posterior (head interior) direction
            if np.mean(n2[:, 0]) * facing < 0:
                n2 = -n2
            r2 = max(2.0, 1.5 / sc_gc)
            A2r, off2, con2, ok2 = refine_edges(img_f, A2, n2, r2)
            A2r = C.smooth(A2r, 0.6 / step)
            # carry labels by nearest stage-1 sample
            from scipy.spatial import cKDTree
            _, nn = cKDTree(Ar).query(A2r)
            labels = labels[nn]; hairp = hairp[nn]; hair_mc_c = hair_mc_c[nn]; hair_hm_c = hair_hm_c[nn]
            Ar, offs, con, ok = A2r, off2, con2, ok2
            gc_meta = {"grabcut_scale": float(sc_gc), "grabcut_s": round(time.time() - t_gc, 3), "radius2_px": r2}
        except Exception as e:  # GrabCut failure -> keep stage 1
            gc_meta = {"grabcut_error": f"{type(e).__name__}: {e}"}
    img_pts = _to_corner(Ar)
    canon_pts = img_pts.copy()
    if facing < 0:
        canon_pts[:, 0] = W - canon_pts[:, 0]
    head_box = (x0 + 0.0, y0 + 0.0, x1 + 0.0, y1 + 0.0)
    px_per_mm = head["face_h"] / 175.0
    return Silhouette(facing=facing, facing_confidence=conf, facing_evidence=ev, anterior_px=img_pts,
                      anterior_canon=canon_pts, labels=labels, hair_prob=hairp, contrast=con, refined=ok,
                      offset_px=offs, head_box=head_box, crop_box=(x0, y0, x1, y1), px_per_mm_guess=px_per_mm,
                      stop_reason=stop_reason, masks=masks, crop_scale=ws,
                      hair_multiclass=hair_mc_c, hair_model=hair_hm_c,
                      meta={"radius_px": float(radius), "seg_px_per_model_px": float(long_side / 256.0),
                            "image_w": int(W), "image_h": int(H),
                            "head_source": head["source"], "refine": refine, **gc_meta})


def grabcut_band(rgb: np.ndarray, A: np.ndarray, facing: int, band: float = 6.0, max_side: int = 800,
                 iters: int = 2):
    """GrabCut (Rother et al. 2004) restricted to a band of +-`band` px around the anterior contour A (corner px).
    The region behind the contour (towards the back of the head) seeds the foreground. Works on a crop downscaled
    to <= max_side px. Returns (new anterior contour in corner px, working scale)."""
    H, W = rgb.shape[:2]
    lo = np.maximum(np.floor(A.min(0) - 3 * band).astype(int), 0)
    hi = np.minimum(np.ceil(A.max(0) + 3 * band).astype(int), [W, H])
    crop = rgb[lo[1]:hi[1], lo[0]:hi[0]]
    sc = min(1.0, max_side / max(crop.shape[:2]))
    cs = cv2.resize(crop, None, fx=sc, fy=sc, interpolation=cv2.INTER_AREA) if sc < 1 else crop.copy()
    h, w = cs.shape[:2]
    P = (A - lo) * sc - 0.5
    xb = 0 if facing > 0 else w - 1
    poly = np.r_[P, [[xb, P[-1, 1]], [xb, P[0, 1]]]]
    m = np.zeros((h, w), np.uint8)
    cv2.fillPoly(m, [np.round(poly * 16).astype(np.int32)], 1, cv2.LINE_8, 4)
    b = max(2, int(round(band * sc)))
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * b + 1, 2 * b + 1))
    fg = cv2.erode(m, k)
    bgm = 1 - cv2.dilate(m, k)
    gm = np.where(fg > 0, cv2.GC_FGD, np.where(bgm > 0, cv2.GC_BGD,
                                                 np.where(m > 0, cv2.GC_PR_FGD, cv2.GC_PR_BGD))).astype(np.uint8)
    bgd = np.zeros((1, 65), np.float64); fgd = np.zeros((1, 65), np.float64)
    cv2.grabCut(np.ascontiguousarray(cs[..., ::-1]), gm, None, bgd, fgd, iters, cv2.GC_INIT_WITH_MASK)
    out = ((gm == cv2.GC_FGD) | (gm == cv2.GC_PR_FGD)).astype(np.uint8)
    cnts, _ = cv2.findContours(out, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    c = max(cnts, key=cv2.contourArea)[:, 0, :].astype(float)
    c = (c + 0.5) / sc + lo
    i0 = C.nearest_index(c, A[0]); i1 = C.nearest_index(c, A[-1])
    n = len(c)
    f = [(i0 + q) % n for q in range((i1 - i0) % n + 1)]
    bk = [(i0 - q) % n for q in range((i0 - i1) % n + 1)]
    mid = A[len(A) // 2]
    segf, segb = c[f], c[bk]
    seg = segf if np.min(np.linalg.norm(segf - mid, axis=1)) < np.min(np.linalg.norm(segb - mid, axis=1)) else segb
    # drop the artificial closing edge at the crop border
    keep = (seg[:, 0] > lo[0] + 1.5 / sc) & (seg[:, 0] < hi[0] - 1.5 / sc) if True else slice(None)
    seg = seg[keep] if keep.sum() > 10 else seg
    return seg, sc
