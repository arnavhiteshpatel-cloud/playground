"""EXPERIMENTAL, NOT USED IN PRODUCTION: bent-background-line indicators for geometric warps (liquify).

Both variants failed the warp sweep (README §3): edge-chain version 0/36 warped renders flagged; LSD-chain version
(von Gioi et al. 2010 line segment detector) 3/12 at the strongest warp, 0/12 unwarped, but 28/34 false positives on
dev faces with natural backgrounds. aesthetica.quality therefore emits no warp issue. Kept for future work.
"""
from __future__ import annotations
import numpy as np

from aesthetica.quality.common import Context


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
