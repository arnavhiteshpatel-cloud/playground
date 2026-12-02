"""Sharpness / blur on the face ROI.

Primary measure: directional edge-width blur estimate by re-blur gradient ratios (Zhuo & Sim 2011, "Defocus map
estimation from a single image", Pattern Recognition 44:1852) evaluated on the face resampled to a canonical
inter-pupillary distance of 100 px (so the measure is scale-normalised: 1 canonical px ~ 0.63 mm on the face).
For a step edge blurred by a Gaussian of SD s, the gradient magnitude ratio between the image and a copy re-blurred
by s_r is R = sqrt(s^2 + s_r^2) / s  =>  s = s_r / sqrt(R^2 - 1). We evaluate it separately for 4 gradient
directions (0/45/90/135 deg) using 1-D re-blurring along each direction; this gives an orientation profile
s(theta) whose quadrature mean is the defocus-like blur and whose anisotropy indicates motion blur.

Secondary (reported, not thresholded): scale-normalised Laplacian variance, Tenengrad, and the high-to-mid
spatial-frequency energy ratio on the same canonical crop. All three are monotone in Gaussian blur (see
calibration) but depend on face content/contrast more than the edge-width estimate does.

A fine-scale (native resolution, IOD capped at 400 px) blur estimate is also produced for texture-level analyses
(skin texture, retouch indicators).
"""
from __future__ import annotations
import numpy as np

from .common import Context, CANON_IOD
from .report import DetectorResult, TAG_H, TAG_V, TAG_ANGLE, TAG_CONTOUR, TAG_TEXTURE, TAG_PROFILE

DIRS_DEG = (0.0, 45.0, 90.0, 135.0)
SIGMA_R = 1.0     # re-blur SD (px of the analysed grid)
SIGMA_PRE = 0.5   # noise pre-smoothing SD; removed in quadrature from the estimate


def _line_kernel(theta_deg: float, sigma: float) -> np.ndarray:
    """1-D Gaussian of SD sigma along direction theta, splatted bilinearly into a 2-D kernel."""
    k = int(np.ceil(3.5 * sigma)) + 1
    K = np.zeros((2 * k + 1, 2 * k + 1), np.float64)
    th = np.radians(theta_deg)
    for t in np.arange(-3.5 * sigma, 3.5 * sigma + 1e-9, 0.25):
        w = np.exp(-0.5 * (t / sigma) ** 2)
        x, y = k + t * np.cos(th), k + t * np.sin(th)
        x0, y0 = int(np.floor(x)), int(np.floor(y))
        fx, fy = x - x0, y - y0
        for dx, dy, ww in ((0, 0, (1 - fx) * (1 - fy)), (1, 0, fx * (1 - fy)), (0, 1, (1 - fx) * fy), (1, 1, fx * fy)):
            K[y0 + dy, x0 + dx] += w * ww
    return (K / K.sum()).astype(np.float32)


def _grad(g: np.ndarray):
    import cv2
    gx = cv2.Sobel(g, cv2.CV_32F, 1, 0, ksize=3) / 8.0
    gy = cv2.Sobel(g, cv2.CV_32F, 0, 1, ksize=3) / 8.0
    return gx, gy


def _nms(mag: np.ndarray, ang: np.ndarray) -> np.ndarray:
    """Non-maximum suppression along the gradient direction (4 sectors)."""
    H, W = mag.shape
    out = np.zeros_like(mag, bool)
    a = (np.degrees(ang) + 180.0) % 180.0
    m = np.pad(mag, 1, mode="edge")
    c = m[1:-1, 1:-1]
    sect = ((a + 22.5) // 45).astype(int) % 4
    nb = {0: ((0, 1), (0, -1)), 1: ((1, 1), (-1, -1)), 2: ((1, 0), (-1, 0)), 3: ((1, -1), (-1, 1))}
    for s, ((dy1, dx1), (dy2, dx2)) in nb.items():
        n1 = m[1 + dy1:H + 1 + dy1, 1 + dx1:W + 1 + dx1]
        n2 = m[1 + dy2:H + 1 + dy2, 1 + dx2:W + 1 + dx2]
        out |= (sect == s) & (c >= n1) & (c >= n2)
    return out


def edge_blur_profile(gray: np.ndarray, weight: np.ndarray, sigma_r: float = SIGMA_R,
                      min_edges: int = 25, noise_sd: float = 0.0) -> dict:
    """Directional re-blur blur estimates on a grey image (float 0..1) within weight>0.5.

    Returns dict with sigma per direction (px of this grid, pre-smoothing removed), counts, isotropic sigma,
    anisotropy and the dominant blur (motion) direction in degrees (image coords, 0 = horizontal).
    """
    import cv2
    g = cv2.GaussianBlur(gray.astype(np.float32), (0, 0), SIGMA_PRE)
    gx, gy = _grad(g)
    mag = np.hypot(gx, gy)
    ang = np.arctan2(gy, gx)
    sel_mask = weight > 0.5
    nms = _nms(mag, ang) & sel_mask
    cand = mag[nms]
    if cand.size < min_edges:
        return {"n_edges": int(cand.size), "sigma_dir": {}, "sigma_iso": float("nan"), "anisotropy": float("nan"),
                "motion_dir_deg": float("nan")}
    # strong edges: above the 70th percentile of NMS maxima and well above the noise floor
    thr = max(np.percentile(cand, 70), 0.012, 6.0 * noise_sd / 2.0)
    strong = nms & (mag >= thr)
    adeg = (np.degrees(ang) + 180.0) % 180.0
    out = {}
    counts = {}
    for th in DIRS_DEG:
        d = np.abs(((adeg - th) + 90.0) % 180.0 - 90.0)
        s = strong & (d < 22.5)
        n = int(s.sum())
        counts[th] = n
        if n < min_edges // 2:
            continue
        K = _line_kernel(th, sigma_r)
        gr = cv2.filter2D(g, -1, K, borderType=cv2.BORDER_REFLECT)
        rx, ry = _grad(gr)
        c, sn = np.cos(np.radians(th)), np.sin(np.radians(th))
        d0 = np.abs(gx * c + gy * sn)[s]
        d1 = np.abs(rx * c + ry * sn)[s]
        R = d0 / np.maximum(d1, 1e-6)
        R = R[R > 1.0005]
        if R.size < min_edges // 2:
            out[th] = float("inf")
            continue
        sig = sigma_r / np.sqrt(R ** 2 - 1.0)
        est = float(np.median(np.clip(sig, 0, 50)))
        out[th] = float(np.sqrt(max(est ** 2 - SIGMA_PRE ** 2, 0.0)))
    finite = {k: v for k, v in out.items() if np.isfinite(v)}
    if len(finite) < 2:
        return {"n_edges": int(strong.sum()), "sigma_dir": out, "counts": counts, "sigma_iso": float("nan"),
                "anisotropy": float("nan"), "motion_dir_deg": float("nan")}
    s2 = {k: v ** 2 for k, v in finite.items()}
    iso = float(np.sqrt(np.mean(list(s2.values()))))
    if len(s2) == 4:
        a = np.mean(list(s2.values()))
        b = (s2[0.0] - s2[90.0]) / 2
        cc = (s2[45.0] - s2[135.0]) / 2
        aniso = float(np.hypot(b, cc) / max(a, 1e-9))
        mdir = float((np.degrees(0.5 * np.arctan2(cc, b))) % 180.0)
    else:
        aniso, mdir = float("nan"), float("nan")
    return {"n_edges": int(strong.sum()), "sigma_dir": out, "counts": counts, "sigma_iso": iso,
            "anisotropy": aniso, "motion_dir_deg": mdir}


def secondary_measures(gray: np.ndarray, weight: np.ndarray) -> dict:
    import cv2
    m = weight > 0.5
    if m.sum() < 50:
        return {}
    g = gray.astype(np.float32)
    lap = cv2.Laplacian(g, cv2.CV_32F, ksize=3)
    contrast = float(np.var(g[m])) + 1e-6
    gx, gy = _grad(g)
    ten = float(np.mean((gx ** 2 + gy ** 2)[m]))
    # spectral ratio on the bounding box of the mask (Hann-windowed)
    ys, xs = np.nonzero(m)
    y0, y1, x0, x1 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
    p = g[y0:y1, x0:x1] - g[y0:y1, x0:x1].mean()
    win = np.outer(np.hanning(p.shape[0]), np.hanning(p.shape[1]))
    F = np.abs(np.fft.fftshift(np.fft.fft2(p * win))) ** 2
    fy = np.fft.fftshift(np.fft.fftfreq(p.shape[0]))[:, None]
    fx = np.fft.fftshift(np.fft.fftfreq(p.shape[1]))[None, :]
    fr = np.hypot(fx, fy)
    hi = F[(fr >= 0.25) & (fr <= 0.5)].sum()
    mid = F[(fr >= 0.05) & (fr < 0.25)].sum() + 1e-12
    return {"laplacian_var_norm": float(np.var(lap[m]) / contrast), "tenengrad_norm": ten / contrast,
            "hf_mid_energy_ratio": float(hi / mid)}


def sigma_floor(iod_px: float, cfg: dict) -> float:
    """Edge-width SD expected for a SHARP face at this inter-pupillary distance (canonical px). Faces with a small
    IPD are upsampled to the canonical grid, so their edges are wider without any optical blur; this floor (measured
    in the resolution sweep) is removed so that 'blur' means blur beyond what the resolution explains."""
    t_i = cfg.get("sigma_floor_iod_px") or []
    t_s = cfg.get("sigma_floor_canon") or []
    base = cfg["intrinsic_sigma_canon"]
    if not t_i or not np.isfinite(iod_px):
        return base
    return float(max(base, np.interp(np.log(iod_px), np.log(t_i), t_s)))


def assess_sharpness(ctx: Context, noise_sd_canon: float = 0.0) -> DetectorResult:
    cfg = ctx.cfg["sharpness"]
    res = DetectorResult("sharpness", "measured")
    if ctx.face is None:
        # image-level fallback: secondary measures over the whole image at <= 1024 px
        import cv2
        s = min(1.0, 1024 / max(ctx.H, ctx.W))
        g = cv2.resize(ctx.rgb, (int(ctx.W * s), int(ctx.H * s)), interpolation=cv2.INTER_AREA) if s < 1 else ctx.rgb
        from .common import luma
        gg = luma(g)
        prof = edge_blur_profile(gg, np.ones_like(gg))
        res.values = {"scope": "whole_image", "image_scale": s, "sigma_px_at_scale": prof["sigma_iso"],
                      "anisotropy": prof["anisotropy"], **secondary_measures(gg, np.ones_like(gg))}
        res.notes = "no face: whole-image edge-width estimate (not scale-normalised to a face)"
        return res
    v = ctx.canon
    w = v.region("face_oval")
    # include the jawline band only where segmentation says background/neck is not hair (contour edges)
    prof = edge_blur_profile(v.gray, w, noise_sd=noise_sd_canon)
    sec = secondary_measures(v.gray, w)
    sig = prof["sigma_iso"]
    # fine scale (native, IOD capped) for texture-level blur
    fv = ctx.fine
    fprof = edge_blur_profile(fv.gray, fv.region("face_oval")) if fv.s > ctx.canon.s * 1.2 else None
    sig_native = sig * ctx.iod / CANON_IOD if np.isfinite(sig) else float("nan")
    floor = sigma_floor(ctx.iod, cfg)
    excess = float(np.sqrt(max(sig ** 2 - floor ** 2, 0.0))) if np.isfinite(sig) else float("nan")
    score = float(np.exp(-0.5 * (excess / cfg["score_sigma_scale"]) ** 2)) if np.isfinite(excess) else float("nan")
    res.values = {
        "sigma_canon_px": sig, "sigma_excess_canon_px": excess, "sigma_native_px": sig_native,
        "sigma_floor_canon_px": floor,
        "sigma_mm_approx": sig * 63.0 / CANON_IOD if np.isfinite(sig) else float("nan"),
        "sigma_by_direction_canon": {str(int(k)): v for k, v in prof["sigma_dir"].items()},
        "anisotropy": prof["anisotropy"], "motion_direction_deg": prof["motion_dir_deg"],
        "n_edges": prof["n_edges"], "sharpness_score": score,
        "fine_sigma_px": (fprof or {}).get("sigma_iso", float("nan")), "fine_grid_scale": fv.s,
        **sec,
    }
    if prof["n_edges"] < cfg["min_edges"] or not np.isfinite(sig):
        res.detection = "not_assessable"
        res.notes = "too few facial edges for an edge-width blur estimate"
        return res

    motion = np.isfinite(prof["anisotropy"]) and prof["anisotropy"] >= cfg["motion_anisotropy"] and \
        excess >= cfg["motion_min_excess"]
    # Skin texture needs sub-mm detail; geometry effects of blur are handled by the resolution detector's
    # landmark-precision table (calibrated up to 3 canonical px of blur) - here only extrapolate beyond it.
    t = float(np.clip((excess - cfg["texture_soft_excess"]) / (cfg["texture_full_excess"] - cfg["texture_soft_excess"]), 0, 1))
    g = float(np.clip((excess - cfg["geometry_extrapolate_excess"]) / (cfg["unusable_excess"] - cfg["geometry_extrapolate_excess"]), 0, 1))
    if t > 0 or motion:
        pen = {"skin": 0.15 + 0.7 * t, "hair": 0.4 * t, "facial_hair": 0.4 * t}
        if g > 0:
            pen.update({r: 0.8 * g for r in ("eyes", "brows", "lips", "nose", "periorbital", "philtrum", "chin", "jaw",
                                             "midface", "upper_face", "lower_face", "mouth", "smile", "overall",
                                             "forehead", "cheekbones", "temples", "profile", "hairline", "ears")})
        if motion:
            # motion blur smears along one direction: features elongated across it are displaced
            pen.update({r: max(pen.get(r, 0), 0.15) for r in ("eyes", "brows", "lips")})
        kind = "integrity.motion_blur" if motion else "integrity.blur"
        txt = (f"Face is {'motion-' if motion else ''}blurred beyond what its resolution explains (edge-width SD "
               f"{sig:.2f} px at 100 px IPD, floor {floor:.2f}; ~{excess * 0.63:.1f} mm extra blur on the face"
               + (f", smear direction {prof['motion_dir_deg']:.0f} deg" if motion else "") + "). ")
        txt += ("Skin texture cannot be judged" if t > 0.6 else "Fine skin detail is softened")
        txt += ("; landmark geometry is also strongly affected." if g > 0 else
                "; geometric effects are accounted for in the landmark-precision estimate.")
        res.add_issue(id=kind, type=kind, detection="measured", penalty_by_region=pen,
                      evidence={"sigma_canon_px": sig, "sigma_floor_canon_px": floor, "excess": excess,
                                "anisotropy": prof["anisotropy"], "motion_direction_deg": prof["motion_dir_deg"],
                                "n_edges": prof["n_edges"]},
                      affected_measurements=[TAG_TEXTURE] + ([TAG_H, TAG_V, TAG_ANGLE, TAG_CONTOUR, TAG_PROFILE] if g > 0 else []),
                      impact=txt)
    return res
