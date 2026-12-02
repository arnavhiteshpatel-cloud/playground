"""Skin surface statistics (colour homogeneity and texture) on mesh-defined skin patches.

Used by the methodology team to test the literature prior "skin colour homogeneity / texture homogeneity ->
attractiveness" (Matts 2007; Fink 2001; Jones 2004 - see research/science/REPORT.md section 7).  Skin TONE
(mean lightness / hue) is deliberately NOT returned as a scoring input: the mean L*a*b* values are reported
only under ``audit_*`` keys for confound/fairness audits and must never feed a score.

All statistics are computed on an image rescaled so that the outer-canthal distance (landmarks 33-263) is
``IOD_NORM`` px, which makes the spatial bands comparable across resolutions.  Illumination gradients are
removed with a normalised (mask-aware) Gaussian high-pass before any statistic is taken.

The function needs the decoded image, so at runtime it can only be used where the image is available
(quality stage). ``aesthetics.assess`` reads the results only through measurements / quality metrics.
"""
from __future__ import annotations

import numpy as np

IOD_NORM = 200.0          # px between outer canthi after rescaling
SIGMA_FINE = 1.0          # px @ IOD_NORM: pore / fine texture band upper edge
SIGMA_MID = 4.0           # px @ IOD_NORM: blemish / spot band
SIGMA_COARSE = 16.0       # px @ IOD_NORM: blotch band
SIGMA_SHADING = 30.0      # px @ IOD_NORM: illumination removal

PATCHES = ("cheek_r", "cheek_l", "forehead", "chin")


def _masked_blur(x: np.ndarray, m: np.ndarray, sigma: float) -> np.ndarray:
    import cv2
    num = cv2.GaussianBlur(x * m, (0, 0), sigma)
    den = cv2.GaussianBlur(m, (0, 0), sigma)
    return num / np.maximum(den, 1e-6)


def skin_stats(rgb: np.ndarray, landmarks: np.ndarray, face_skin_mask: np.ndarray | None = None) -> dict:
    """Return skin surface statistics.

    rgb: HxWx3 uint8 sRGB; landmarks: (478, 2|3) image px; face_skin_mask: optional HxW float in [0,1]
    (segmentation 'face_skin'), used to exclude hair / glasses / beard from the patches.
    """
    import cv2
    from ..segment.regions import REGION_POLYGONS

    L2 = np.asarray(landmarks, dtype=np.float64)[:, :2]
    iod = float(np.linalg.norm(L2[33] - L2[263]))
    if not np.isfinite(iod) or iod < 20:
        return {"ok": False, "reason": "face too small"}
    s = IOD_NORM / iod
    # crop around the face first (speed), then rescale
    x0, y0 = np.floor(L2.min(0) - 0.1 * iod).astype(int)
    x1, y1 = np.ceil(L2.max(0) + 0.1 * iod).astype(int)
    H, W = rgb.shape[:2]
    x0, y0, x1, y1 = max(0, x0), max(0, y0), min(W, x1), min(H, y1)
    crop = rgb[y0:y1, x0:x1]
    new = (max(8, int(round(crop.shape[1] * s))), max(8, int(round(crop.shape[0] * s))))
    interp = cv2.INTER_AREA if s < 1 else cv2.INTER_CUBIC
    crop = cv2.resize(crop, new, interpolation=interp)
    lab = cv2.cvtColor(crop.astype(np.float32) / 255.0, cv2.COLOR_RGB2LAB)   # L 0..100, a/b ~ -128..127
    P = (L2 - [x0, y0]) * s
    m_all = np.zeros(crop.shape[:2], np.float32)
    per = {}
    for name in PATCHES:
        mm = np.zeros(crop.shape[:2], np.uint8)
        cv2.fillPoly(mm, [np.round(P[REGION_POLYGONS[name]]).astype(np.int32)], 1)
        per[name] = mm.astype(np.float32)
    # exclude eyes/brows/nostrils/lips margins by eroding a little
    k = np.ones((5, 5), np.uint8)
    for name in PATCHES:
        per[name] = cv2.erode(per[name], k).astype(np.float32)
    if face_skin_mask is not None:
        fs = np.asarray(face_skin_mask, dtype=np.float32)[y0:y1, x0:x1]
        fs = cv2.resize(fs, new, interpolation=cv2.INTER_LINEAR)
        for name in PATCHES:
            per[name] = per[name] * (fs > 0.5)
    for name in PATCHES:
        m_all = np.maximum(m_all, per[name])
    n_px = int(m_all.sum())
    if n_px < 400:
        return {"ok": False, "reason": f"too few skin pixels ({n_px})"}
    # exclude specular highlights and deep shadows (top/bottom 2 % of L within mask)
    Lc = lab[..., 0]
    q = np.quantile(Lc[m_all > 0], [0.02, 0.98])
    m = m_all * ((Lc > q[0]) & (Lc < q[1]))
    out = {"ok": True, "n_px": int(m.sum()), "scale_px_per_src_px": s}
    for ci, cname in enumerate(("L", "a", "b")):
        c = lab[..., ci].astype(np.float32)
        shade = _masked_blur(c, m, SIGMA_SHADING)
        hp = c - shade
        f1 = _masked_blur(hp, m, SIGMA_FINE)
        f2 = _masked_blur(hp, m, SIGMA_MID)
        f3 = _masked_blur(hp, m, SIGMA_COARSE)
        fine = hp - f1                 # < ~1 px: pores, noise, compression
        mid = f1 - f2                  # ~1-4 px: spots, blemishes, fine wrinkles
        coarse = f2 - f3               # ~4-16 px: blotches, uneven pigmentation/redness
        w = m > 0
        out[f"{cname}_fine_sd"] = float(np.std(fine[w]))
        out[f"{cname}_mid_sd"] = float(np.std(mid[w]))
        out[f"{cname}_coarse_sd"] = float(np.std(coarse[w]))
        out[f"{cname}_hp_sd"] = float(np.std((hp - f3)[w]))
        # audit-only: mean colour (skin tone) - never a scoring input
        out[f"audit_mean_{cname}"] = float(np.mean(c[w]))
    # per-patch L mid-band SD (robustness check)
    for name in PATCHES:
        w = (per[name] * m) > 0
        if w.sum() > 100:
            c = lab[..., 0]
            hp = c - _masked_blur(c, m, SIGMA_SHADING)
            mid = _masked_blur(hp, m, SIGMA_FINE) - _masked_blur(hp, m, SIGMA_MID)
            out[f"L_mid_sd_{name}"] = float(np.std(mid[w]))
    return out
