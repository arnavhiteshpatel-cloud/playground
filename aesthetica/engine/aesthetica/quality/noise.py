"""Sensor/compression noise level estimation.

Primary: weak-texture-patch PCA estimator (Liu, Tanaka & Okutomi 2013, "Single-image noise level estimation for
blind denoising", IEEE TIP 22(12):5226). Patches whose gradient-covariance trace is below a threshold derived from
the current noise estimate are selected iteratively; the noise variance is the smallest eigenvalue of their
covariance. Implemented here in a simplified form (fixed 3 iterations, chi-square-free threshold from the gamma
approximation replaced by an empirical quantile; see calibration for accuracy).

Secondary (per region): robust high-pass residual SD in flat pixels (MAD of the 3x3 Immerkaer operator,
Immerkaer 1996, CVIU 64:300), used to compare skin vs background noise (retouch indicator) and for exposure.
All values are on 8-bit-scaled luma (0..255) at NATIVE resolution (downscaled images have lower apparent noise;
``decode_scale`` from io is reported alongside).
"""
from __future__ import annotations
import numpy as np

from .common import Context, luma
from .report import DetectorResult, TAG_TEXTURE, TAG_COLOUR, TAG_CONTOUR

_IMM = np.array([[1, -2, 1], [-2, 4, -2], [1, -2, 1]], np.float32)


def pca_noise(gray255: np.ndarray, patch: int = 7, max_patches: int = 60000, iters: int = 3,
              rng: np.random.Generator | None = None, mask: np.ndarray | None = None) -> float:
    """Noise SD (same units as input) by weak-texture-patch PCA. gray255: float image (0..255)."""
    import cv2
    g = gray255.astype(np.float32)
    H, W = g.shape
    if H < patch * 3 or W < patch * 3:
        return float("nan")
    rng = rng or np.random.default_rng(0)
    gx = cv2.Sobel(g, cv2.CV_32F, 1, 0, ksize=1)
    gy = cv2.Sobel(g, cv2.CV_32F, 0, 1, ksize=1)
    ys = rng.integers(0, H - patch, size=max_patches * 2)
    xs = rng.integers(0, W - patch, size=max_patches * 2)
    if mask is not None:
        keep = mask[ys + patch // 2, xs + patch // 2] > 0.5
        ys, xs = ys[keep], xs[keep]
    ys, xs = ys[:max_patches], xs[:max_patches]
    if len(ys) < 200:
        return float("nan")
    off = np.arange(patch)
    idx_y = ys[:, None, None] + off[None, :, None]
    idx_x = xs[:, None, None] + off[None, None, :]
    P = g[idx_y, idx_x].reshape(len(ys), -1)
    tr = (gx[idx_y, idx_x] ** 2 + gy[idx_y, idx_x] ** 2).reshape(len(ys), -1).sum(1)
    # patches touching the 8-bit limits have clipped (reduced) noise and would bias the estimate low
    ok = (P.min(1) > 2) & (P.max(1) < 253)
    if ok.sum() >= 200:
        P, tr = P[ok], tr[ok]
    sel = np.ones(len(P), bool)
    sigma = None
    for _ in range(iters):
        X = P[sel]
        if len(X) < 50:
            break
        C = np.cov(X, rowvar=False)
        ev = np.linalg.eigvalsh(C)
        sigma = float(np.sqrt(max(ev[0], 0.0)))
        # weak-texture threshold: patches whose gradient energy is within what noise alone would produce.
        # For the central difference [-1,0,1], var(gx) = var(gy) = 2 sigma^2 -> E[trace] = 4 n_px sigma^2; a margin
        # of 1.6x keeps ~all pure-noise patches (a threshold below the mean selects low-noise realisations and
        # biased the first version ~30% low in the noise sweep).
        thr = 4 * patch * patch * max(sigma, 0.3) ** 2 * 1.6
        new = tr < thr
        if new.sum() < 50:
            new = tr <= np.quantile(tr, 0.05)
        sel = new
    return float(sigma) if sigma is not None else float("nan")


def residual_sd(gray255: np.ndarray, mask: np.ndarray, flat_quantile: float = 0.5,
                clip_guard: bool = True) -> tuple[float, int]:
    """Immerkaer high-pass residual SD over the flattest `flat_quantile` of masked pixels (gradient-ranked)."""
    import cv2
    g = gray255.astype(np.float32)
    r = cv2.filter2D(g, -1, _IMM, borderType=cv2.BORDER_REFLECT)
    gx = cv2.Sobel(g, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(g, cv2.CV_32F, 0, 1, ksize=3)
    gm = np.hypot(gx, gy)
    m = (mask > 0.5) & ((g > 2) & (g < 253) if clip_guard else True)
    if m.sum() < 200:
        return float("nan"), int(m.sum())
    t = np.quantile(gm[m], flat_quantile)
    sel = m & (gm <= t)
    # for white noise of SD s, the operator output has SD 6 s (sum of squared taps = 36)
    v = r[sel]
    mad = np.median(np.abs(v - np.median(v))) * 1.4826
    return float(mad / 6.0), int(sel.sum())


def assess_noise(ctx: Context) -> DetectorResult:
    cfg = ctx.cfg["noise"]
    res = DetectorResult("noise", "measured")
    dscale = float(ctx.img.exif.get("decode_scale", 1.0) or 1.0) if isinstance(ctx.img.exif, dict) else 1.0
    if ctx.face is not None:
        v = ctx.fine
        g = v.gray * 255.0
        whole = pca_noise(g)
        skin_w = v.skin_weight
        skin_sd, n_skin = residual_sd(g, skin_w)
        bg = v.seg("background")
        bg_sd, n_bg = residual_sd(g, bg) if bg is not None else (float("nan"), 0)
        # chroma noise on skin (Lab a/b residual)
        lab = v.lab
        a_sd, _ = residual_sd(lab[..., 1] * 2.55, skin_w, clip_guard=False)
        b_sd, _ = residual_sd(lab[..., 2] * 2.55, skin_w, clip_guard=False)
        # the PCA estimate on the face box, expressed at native scale (downsampling by s reduces white-noise SD by ~s)
        res.values = {"noise_sd_luma": whole, "grid_scale": v.s, "decode_scale": dscale,
                      "noise_sd_native_equiv": whole / max(v.s, 1e-6) if np.isfinite(whole) else float("nan"),
                      "skin_residual_sd": skin_sd, "skin_px": n_skin, "background_residual_sd": bg_sd,
                      "background_px": n_bg, "skin_chroma_residual_sd": float(np.nanmean([a_sd, b_sd])) if np.isfinite([a_sd, b_sd]).any() else float("nan")}
    else:
        import cv2
        s = min(1.0, 1600 / max(ctx.H, ctx.W))
        g = luma(cv2.resize(ctx.rgb, (int(ctx.W * s), int(ctx.H * s)), interpolation=cv2.INTER_AREA) if s < 1 else ctx.rgb) * 255
        whole = pca_noise(g)
        res.values = {"noise_sd_luma": whole, "grid_scale": s, "decode_scale": dscale}
    n = res.values["noise_sd_luma"]
    if not np.isfinite(n):
        res.detection = "not_assessable"
        return res
    pen_tex = float(np.clip((n - cfg["texture_noise_sd"]) / (cfg["heavy_noise_sd"] - cfg["texture_noise_sd"]), 0, 1))
    if pen_tex > 0 and ctx.face is not None:
        geo = 0.3 * float(np.clip((n - cfg["heavy_noise_sd"]) / cfg["heavy_noise_sd"], 0, 1))
        pen = {"skin": 0.8 * pen_tex, "hair": 0.3 * pen_tex, "facial_hair": 0.3 * pen_tex}
        if geo > 0:
            pen.update({r: geo for r in ("eyes", "brows", "lips", "nose", "overall", "jaw", "chin")})
        res.add_issue(id="integrity.noise", type="integrity.noise", detection="measured", penalty_by_region=pen,
                      evidence={"noise_sd_luma": n, "grid_scale": res.values.get("grid_scale")},
                      affected_measurements=[TAG_TEXTURE, TAG_COLOUR] + ([TAG_CONTOUR] if geo > 0 else []),
                      impact=f"Image noise (SD {n:.1f}/255 on the face crop) masks fine skin texture"
                             + ("; very heavy noise also blurs feature edges." if geo > 0 else "; geometry unaffected."))
    return res
