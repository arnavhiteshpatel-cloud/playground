"""Filter / retouch / manipulation INDICATORS. Never conclusive: everything here is "suspected" except metadata
facts (an EXIF Software tag naming a beauty app is reported as metadata, still not proof of what was changed).

* skin smoothing: fine-scale skin texture energy compared with (a) the noise/texture level of non-skin areas of the
  same photo (background, clothes) and (b) the image's own sharpness (crisp brows/eyelids). Selective smoothing
  (beauty filters) leaves skin cleaner than the rest of the frame while edges stay sharp. Only assessed when the
  face is large enough to resolve skin texture.
* colour saturation: skin chroma (CIELAB C*ab) far outside the range of natural skin.
* geometric warp: long, smooth background edges near the face that are bent (quadratic sagitta) rather than
  straight, compared with straight lines elsewhere (liquify / face-slimming tools bend nearby straight lines).
"""
from __future__ import annotations
import numpy as np

from .common import Context, weighted_quantile
from .report import DetectorResult, TAG_TEXTURE, TAG_COLOUR, TAG_H, TAG_CONTOUR, TAG_V


def texture_energy(gray: np.ndarray, weight: np.ndarray, sigma_px: float, edge_q: float = 0.8) -> float:
    """Robust SD of the band-pass residual (gray - G_sigma * gray) over weighted pixels, excluding the
    strongest-gradient (1-edge_q) fraction (feature edges)."""
    import cv2
    g = gray.astype(np.float32)
    r = g - cv2.GaussianBlur(g, (0, 0), max(sigma_px, 0.3))
    gx = cv2.Sobel(cv2.GaussianBlur(g, (0, 0), 1.0), cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(cv2.GaussianBlur(g, (0, 0), 1.0), cv2.CV_32F, 0, 1, ksize=3)
    gm = np.hypot(gx, gy)
    m = weight > 0.5
    if m.sum() < 100:
        return float("nan")
    m &= gm <= np.quantile(gm[m], edge_q)
    v = r[m]
    return float(np.median(np.abs(v - np.median(v))) * 1.4826)


def assess_integrity(ctx: Context, sharp_values: dict | None = None, noise_values: dict | None = None) -> DetectorResult:
    cfg = ctx.cfg["integrity"]
    res = DetectorResult("integrity", "suspected")
    ex = ctx.img.exif if isinstance(ctx.img.exif, dict) else {}
    vals: dict = {"editing_software": ex.get("editing_software"), "beauty_app": ex.get("beauty_app"),
                  "software": ex.get("software")}
    if ex.get("beauty_app"):
        res.add_issue(id="integrity.beauty_app_metadata", type="integrity.retouch", detection="reliable_detection",
                      penalty_by_region={"skin": 0.6, "overall": 0.2, "jaw": 0.2, "eyes": 0.15, "nose": 0.15, "lips": 0.15},
                      evidence={"software": ex.get("software"), "beauty_app": ex.get("beauty_app")},
                      affected_measurements=[TAG_TEXTURE, TAG_COLOUR, TAG_H, TAG_CONTOUR],
                      impact=f"Metadata names a face-retouching app ({ex.get('beauty_app')}): skin and possibly face "
                             "shape may have been altered; what was changed cannot be determined.")
    elif ex.get("editing_software"):
        res.add_issue(id="integrity.edited_metadata", type="integrity.edited", detection="reliable_detection",
                      penalty_by_region={"skin": 0.1}, evidence={"software": ex.get("software")},
                      affected_measurements=[TAG_COLOUR, TAG_TEXTURE], severity="info",
                      impact=f"Metadata names editing software ({ex.get('editing_software')}); edits may be global "
                             "(colour/exposure) and are not assumed to be facial retouching.")
    if ctx.face is None:
        res.values = vals
        return res

    # ---------------- skin smoothing ----------------
    v = ctx.fine
    iod_f = ctx.iod * v.s
    vals["texture_grid_iod_px"] = iod_f
    if ctx.iod >= cfg["smoothing_min_iod_px"]:
        sig = cfg["texture_band_mm"] * iod_f / 63.0
        skin = v.skin_weight * np.clip(v.region("cheeks") + v.region("forehead"), 0, 1)
        e_skin = texture_energy(v.gray * 255, skin, sig)
        brows = np.clip(v.region("brows"), 0, 1)
        e_brow = texture_energy(v.gray * 255, brows, sig, edge_q=1.0)
        bgm = v.seg("background")
        clo = v.seg("clothes")
        nonskin = None
        if bgm is not None:
            nonskin = np.maximum(bgm, clo if clo is not None else 0) * (1 - v.region("face_oval"))
        e_bg = texture_energy(v.gray * 255, nonskin, sig) if nonskin is not None else float("nan")
        Ls = weighted_quantile(v.gray * 255, skin, 0.5) if skin.sum() > 10 else float("nan")
        vals.update({"skin_texture_sd": e_skin, "brow_texture_sd": e_brow, "nonskin_texture_sd": e_bg,
                     "skin_texture_rel": e_skin / max(Ls, 1) if np.isfinite(Ls) else float("nan"),
                     "skin_to_nonskin_ratio": e_skin / e_bg if np.isfinite(e_bg) and e_bg > 0 else float("nan"),
                     "skin_to_brow_ratio": e_skin / e_brow if np.isfinite(e_brow) and e_brow > 0 else float("nan"),
                     "texture_band_px": sig})
        sharp_ok = True
        if sharp_values:
            se = sharp_values.get("sigma_excess_canon_px", 0.0)
            sharp_ok = (not np.isfinite(se)) or se <= cfg["smoothing_max_blur_excess"]
        r_ns = vals["skin_to_nonskin_ratio"]
        r_br = vals["skin_to_brow_ratio"]
        cues = []
        if np.isfinite(r_ns) and r_ns <= cfg["smoothing_skin_nonskin_ratio"] and e_bg >= cfg["smoothing_min_nonskin_sd"]:
            cues.append(f"skin texture {e_skin:.2f} is {r_ns:.2f}x the noise/texture of non-skin areas")
        if np.isfinite(r_br) and r_br <= cfg["smoothing_skin_brow_ratio"]:
            cues.append(f"skin texture is {r_br:.2f}x the brow texture (edges crisp, skin flat)")
        if np.isfinite(vals["skin_texture_rel"]) and vals["skin_texture_rel"] <= cfg["smoothing_rel_sd"]:
            cues.append(f"relative skin texture {vals['skin_texture_rel']:.4f} is very low for this resolution")
        vals["smoothing_cues"] = cues
        # primary cue = skin cleaner than non-skin areas of the same photo (retouch sweep: ratio falls from ~1.5-1.9
        # to 0.4-0.7 with skin-only smoothing and stays >= ~1 with global denoising); the others are supporting
        primary = np.isfinite(r_ns) and r_ns <= cfg["smoothing_skin_nonskin_ratio"] and e_bg >= cfg["smoothing_min_nonskin_sd"]
        if sharp_ok and primary and len(cues) >= cfg["smoothing_min_cues"]:
            res.add_issue(id="integrity.skin_smoothing", type="integrity.retouch", detection="suspected",
                          penalty_by_region={"skin": 0.55},
                          evidence={"cues": cues, "skin_texture_sd": e_skin, "nonskin_texture_sd": e_bg,
                                    "brow_texture_sd": e_brow},
                          affected_measurements=[TAG_TEXTURE],
                          impact="Skin looks smoother than the rest of this photo would allow (beauty filter, "
                                 "retouching, heavy noise reduction or makeup): skin-texture evaluation is not "
                                 "trustworthy. This is an indicator, not proof of editing.")
    else:
        vals["smoothing"] = "not_assessable: face too small to resolve skin texture"

    # ---------------- colour saturation ----------------
    cv = ctx.canon
    sw = cv.skin_weight
    if sw.sum() > 50 and not ctx.is_grayscale:
        lab = cv.lab
        C = np.hypot(lab[..., 1], lab[..., 2])
        c_med = float(weighted_quantile(C, sw, 0.5))
        vals["skin_chroma_median"] = c_med
        hsv_s = (cv.rgb.max(2).astype(np.float32) - cv.rgb.min(2)) / np.maximum(cv.rgb.max(2).astype(np.float32), 1)
        vals["image_saturation_p95"] = float(np.percentile(hsv_s, 95))
        if c_med >= cfg["skin_chroma_high"]:
            res.add_issue(id="colour.oversaturated", type="colour.saturation", detection="suspected",
                          penalty_by_region={"skin": 0.4, "lips": 0.2, "hair": 0.15},
                          evidence={"skin_chroma_median": c_med}, affected_measurements=[TAG_COLOUR],
                          impact=f"Skin chroma (C*={c_med:.0f}) is above the range of natural skin under neutral light: "
                                 "a saturation filter, colour grading or strongly coloured light is likely; colour "
                                 "evaluations are unreliable.")
        elif c_med <= cfg["skin_chroma_low"]:
            res.add_issue(id="colour.desaturated", type="colour.saturation", detection="suspected",
                          penalty_by_region={"skin": 0.4, "lips": 0.2, "hair": 0.15},
                          evidence={"skin_chroma_median": c_med}, affected_measurements=[TAG_COLOUR],
                          impact=f"Skin chroma is very low (C*={c_med:.0f}): desaturation filter or mixed lighting; "
                                 "colour evaluations are unreliable.")
    elif ctx.is_grayscale:
        vals["grayscale"] = True
        res.add_issue(id="colour.grayscale", type="colour.grayscale", detection="measured",
                      penalty_by_region={"skin": 0.5, "lips": 0.3, "hair": 0.3, "eyes": 0.05},
                      evidence={"grayscale": True}, affected_measurements=[TAG_COLOUR],
                      impact="Black-and-white image: no colour information (skin tone, lip/hair colour, redness).")

    # ---------------- geometric warp near the face ----------------
    w = warp_lines(ctx)
    vals["warp"] = w
    if w.get("suspected"):
        res.add_issue(id="integrity.warp", type="integrity.warp", detection="suspected",
                      penalty_by_region={"jaw": 0.3, "cheekbones": 0.25, "overall": 0.2, "chin": 0.2, "temples": 0.2,
                                         "nose": 0.1},
                      evidence={k: w[k] for k in ("n_long_lines", "n_bent", "n_straight", "bent_examples")},
                      affected_measurements=[TAG_H, TAG_CONTOUR, TAG_V],
                      impact="Straight background lines close to the face appear bent: local geometric warping "
                             "(face-slimming/liquify) or strong lens distortion is possible; face-outline widths may "
                             "not be authentic. Indicator only.")
    res.values = vals
    return res


def _chains(edges: np.ndarray, min_len: int, gray: np.ndarray | None = None):
    """Edge chains of roughly constant orientation. Edge pixels are grouped into overlapping 30-degree orientation
    bins (step 15) before connected-component labelling, so crossing lines / corners do not merge into one blob;
    duplicates from overlapping bins are kept (see below)."""
    import cv2
    if gray is None:
        bins = [edges]
    else:
        g = cv2.GaussianBlur(gray.astype(np.float32), (0, 0), 1.0)
        gx = cv2.Sobel(g, cv2.CV_32F, 1, 0, ksize=3)
        gy = cv2.Sobel(g, cv2.CV_32F, 0, 1, ksize=3)
        ang = (np.degrees(np.arctan2(gy, gx)) + 180.0) % 180.0
        bins = []
        for c in np.arange(0, 180, 15):
            d = np.abs(((ang - c) + 90.0) % 180.0 - 90.0)
            bins.append(edges & (d <= 15.0))
    cands = []
    for b in bins:
        n, lab = cv2.connectedComponents(b.astype(np.uint8), connectivity=8)
        if n <= 1:
            continue
        ys, xs = np.nonzero(lab)
        ids = lab[ys, xs]
        order = np.argsort(ids)
        ys, xs, ids = ys[order], xs[order], ids[order]
        starts = np.searchsorted(ids, np.arange(1, n))
        ends = np.append(starts[1:], len(ids))
        for s0, e0 in zip(starts, ends):
            if e0 - s0 >= min_len:
                cands.append(np.stack([xs[s0:e0], ys[s0:e0]], 1))
    # near-duplicates across overlapping bins are kept on purpose: a locally bent line is split in one bin but
    # stays connected in a neighbouring one; counts are therefore of chains, not of distinct lines
    return [p.astype(np.float64) for p in cands]


def warp_lines(ctx: Context) -> dict:
    """Bent-line analysis in the background ring around the face (canonical grid)."""
    import cv2
    cfg = ctx.cfg["integrity"]
    v = ctx.canon
    S = ctx.face_size * v.s
    oval = (v.region("face_oval") > 0.5).astype(np.uint8)
    hair = v.hair_prob > 0.4
    dist = cv2.distanceTransform(1 - oval, cv2.DIST_L2, 5)
    ring = (dist > 0.04 * S) & (dist < cfg["warp_ring_rel"] * S) & ~hair
    bg = v.seg("background")
    if bg is not None:
        ring &= bg > 0.6
    if ring.sum() < 500:
        return {"assessable": False, "reason": "too little background near the face"}
    g = cv2.GaussianBlur((v.gray * 255).astype(np.uint8), (0, 0), 1.0)
    edges = cv2.Canny(g, 40, 100) > 0
    edges &= ring
    min_len = int(cfg["warp_min_len_rel"] * S)
    chains = _chains(edges, min_len, v.gray)
    straight, bent, ex = 0, 0, []
    c_face = v.landmarks[:, :2].mean(0)
    for pts in chains:
        mu = pts.mean(0)
        U, Sv, Vt = np.linalg.svd(pts - mu, full_matrices=False)
        t = (pts - mu) @ Vt[0]
        d = (pts - mu) @ Vt[1]
        length = t.max() - t.min()
        if length < min_len or Sv[1] / max(Sv[0], 1e-9) > 0.25:
            continue
        # straight-line residual vs a smooth (moving-average) profile along the chain: a warp produces a smooth,
        # localised bump (not necessarily quadratic), edge noise produces high-frequency residual
        o = np.argsort(t)
        ts, ds = t[o], d[o]
        lin = np.polyval(np.polyfit(ts, ds, 1), ts)
        resid = ds - lin
        k = max(5, int(0.08 * len(ts)) | 1)
        sm = np.convolve(np.pad(resid, k // 2, mode="edge"), np.ones(k) / k, mode="valid")
        r1 = float(np.sqrt(np.mean(resid ** 2)))
        hf = float(np.sqrt(np.mean((resid - sm) ** 2)))
        sag = float(np.max(np.abs(sm)))
        thr = max(cfg["warp_min_sagitta_px"], cfg["warp_min_sagitta_rel"] * length)
        if sag < thr or r1 <= 0.5 * cfg["warp_straight_rms"]:
            straight += 1
        elif hf <= cfg["warp_smooth_rms"]:
            bent += 1
            if len(ex) < 5:
                ex.append({"length_px": float(length), "max_deviation_px": sag,
                           "dist_to_face_rel": float(np.linalg.norm(mu - c_face) / S)})
    n = straight + bent
    out = {"assessable": True, "n_long_lines": n, "n_straight": straight, "n_bent": bent, "bent_examples": ex}
    out["suspected"] = bool(bent >= cfg["warp_min_bent"] and bent >= cfg["warp_bent_fraction"] * max(n, 1))
    return out


def _lsd_segments(gray8: np.ndarray, mask: np.ndarray, min_len: float):
    import cv2
    lsd = cv2.createLineSegmentDetector()
    lines = lsd.detect(gray8)[0]
    if lines is None:
        return np.zeros((0, 4))
    L = lines.reshape(-1, 4)
    ln = np.hypot(L[:, 2] - L[:, 0], L[:, 3] - L[:, 1])
    mid = ((L[:, 0] + L[:, 2]) / 2).astype(int).clip(0, mask.shape[1] - 1), ((L[:, 1] + L[:, 3]) / 2).astype(int).clip(0, mask.shape[0] - 1)
    keep = (ln >= min_len) & mask[mid[1], mid[0]]
    return L[keep]


def warp_lines_lsd(ctx: Context) -> dict:
    """Line-segment (LSD, von Gioi et al. 2010) variant: segments near the face are chained into lines by endpoint
    proximity and direction (< 12 deg); a straight line split into several segments stays collinear, a line bent by a
    local warp does not. Deviation = max distance of segment endpoints from the chain's total-least-squares line."""
    import cv2
    cfg = ctx.cfg["integrity"]
    v = ctx.canon
    S = ctx.face_size * v.s
    oval = (v.region("face_oval") > 0.5).astype(np.uint8)
    dist = cv2.distanceTransform(1 - oval, cv2.DIST_L2, 5)
    ring = (dist > 0.02 * S) & (dist < cfg["warp_ring_rel"] * S) & ~(v.hair_prob > 0.4)
    bg = v.seg("background")
    if bg is not None:
        clo = v.seg("clothes")
        ring &= (bg + (clo if clo is not None else 0)) > 0.6
    if ring.sum() < 500:
        return {"assessable": False, "reason": "too little background near the face"}
    g8 = np.clip(v.gray * 255, 0, 255).astype(np.uint8)
    segs = _lsd_segments(g8, ring, 0.04 * S)
    n = len(segs)
    if n < 2:
        return {"assessable": True, "n_segments": int(n), "n_chains": 0, "n_bent": 0, "n_straight": 0, "suspected": False}
    ang = np.degrees(np.arctan2(segs[:, 3] - segs[:, 1], segs[:, 2] - segs[:, 0])) % 180
    # union-find over segment pairs that continue each other
    parent = list(range(n))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    ends = segs.reshape(n, 2, 2)
    gap = cfg["warp_chain_gap_rel"] * S
    for i in range(n):
        for j in range(i + 1, n):
            da = abs((ang[i] - ang[j] + 90) % 180 - 90)
            if da > cfg["warp_chain_angle_deg"]:
                continue
            dmin = np.min(np.linalg.norm(ends[i][:, None] - ends[j][None], axis=2))
            if dmin <= gap:
                parent[find(i)] = find(j)
    groups = {}
    for i in range(n):
        groups.setdefault(find(i), []).append(i)
    straight, bent, ex = 0, 0, []
    for idx in groups.values():
        if len(idx) < 2:
            continue
        pts = ends[idx].reshape(-1, 2)
        mu = pts.mean(0)
        _, sv, vt = np.linalg.svd(pts - mu, full_matrices=False)
        span = float(np.ptp((pts - mu) @ vt[0]))
        if span < cfg["warp_min_len_rel"] * S:
            continue
        dev = float(np.max(np.abs((pts - mu) @ vt[1])))
        if dev >= max(cfg["warp_min_sagitta_px"], cfg["warp_min_sagitta_rel"] * span):
            bent += 1
            if len(ex) < 5:
                ex.append({"span_px": span, "max_deviation_px": dev, "n_segments": len(idx)})
        else:
            straight += 1
    nl = straight + bent
    return {"assessable": True, "n_segments": int(n), "n_chains": nl, "n_long_lines": nl, "n_straight": straight,
            "n_bent": bent, "bent_examples": ex,
            "suspected": bool(bent >= cfg["warp_min_bent"] and bent >= cfg["warp_bent_fraction"] * max(nl, 1))}
