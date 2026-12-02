"""Compression, recompression, screenshot and upscaling indicators.

* JPEG quality from the file's quantisation tables (computed by aesthetica.io into exif['jpeg_quality_estimate'];
  IJG-scale approximation) -> "measured" (it is read from the file, though non-IJG encoders make the number
  approximate).
* 8x8 blockiness from pixels: ratio of the mean absolute neighbour difference across the strongest 8-px phase vs
  the other phases (a variant of the block-edge-impairment idea of Wu & Yuen 1997 / Wang, Bovik & Evans 2000),
  computed separately for x and y. Valid only at native decode scale (io's decode_scale == 1).
  -> "measured" blockiness; the pixel-derived quality estimate is calibrated against libjpeg quality on lossless
  renders (see README) and is approximate.
* Recompression / screenshot / upscaling are indicators only ("suspected").
"""
from __future__ import annotations
import numpy as np

from .common import Context, luma
from .report import DetectorResult, TAG_TEXTURE, TAG_COLOUR, TAG_CONTOUR

# Common screenshot resolutions (portrait phone screens and desktop displays), px. Heuristic list.
SCREEN_DIMS = {
    (1170, 2532), (1179, 2556), (1284, 2778), (1290, 2796), (1125, 2436), (1242, 2688), (828, 1792), (750, 1334),
    (1080, 1920), (1080, 2340), (1080, 2400), (1440, 3200), (1440, 3088), (1080, 2408), (1206, 2622), (1320, 2868),
    (1366, 768), (1440, 900), (1536, 864), (1920, 1080), (2560, 1440), (2560, 1600), (2880, 1800), (3024, 1964),
    (3456, 2234), (1280, 800), (1680, 1050), (3840, 2160), (1600, 900),
}


def blockiness(gray255: np.ndarray, period: int = 8) -> dict:
    """Per-axis blockiness ratio and phase. gray255 float image at native resolution."""
    g = gray255.astype(np.float32)
    out = {}
    for axis, name in ((1, "x"), (0, "y")):
        d = np.abs(np.diff(g, axis=axis))
        d = np.minimum(d, 24.0)          # limit influence of real edges
        prof = d.mean(axis=1 - axis) if axis == 1 else d.mean(axis=1)
        n = len(prof) // period * period
        if n < period * 4:
            out[name] = {"ratio": float("nan"), "phase": -1}
            continue
        ph = prof[:n].reshape(-1, period).mean(axis=0)
        k = int(np.argmax(ph))
        others = np.delete(ph, k)
        out[name] = {"ratio": float(ph[k] / max(np.mean(others), 1e-6)), "phase": k}
    rx, ry = out["x"]["ratio"], out["y"]["ratio"]
    out["ratio"] = float(np.sqrt(rx * ry)) if np.isfinite(rx) and np.isfinite(ry) else float("nan")
    return out


def _interp_quality(ratio: float, table: list) -> float:
    """Map blockiness ratio -> approximate JPEG quality using a calibrated monotone table [[q, ratio], ...]."""
    if not np.isfinite(ratio) or not table:
        return float("nan")
    q = np.array([t[0] for t in table], float)
    r = np.array([t[1] for t in table], float)
    o = np.argsort(r)
    r, q = r[o], q[o]
    if ratio <= r[0]:
        return float(q[0])
    if ratio >= r[-1]:
        return float(q[-1])
    return float(np.interp(ratio, r, q))


def spectral_bandwidth(gray: np.ndarray) -> dict:
    """Radially averaged power-spectrum descriptors on a Hann-windowed centre crop (<= 1024 px)."""
    H, W = gray.shape
    s = min(H, W, 1024)
    y0, x0 = (H - s) // 2, (W - s) // 2
    p = gray[y0:y0 + s, x0:x0 + s].astype(np.float64)
    p = p - p.mean()
    win = np.outer(np.hanning(s), np.hanning(s))
    F = np.abs(np.fft.fftshift(np.fft.fft2(p * win))) ** 2
    f = np.fft.fftshift(np.fft.fftfreq(s))
    fr = np.hypot(f[:, None], f[None, :])
    bands = {"lo": (0.02, 0.1), "mid": (0.1, 0.2), "hi": (0.3, 0.45)}
    e = {k: float(F[(fr >= a) & (fr < b)].mean()) for k, (a, b) in bands.items()}
    return {"hi_mid_ratio": e["hi"] / max(e["mid"], 1e-12), "mid_lo_ratio": e["mid"] / max(e["lo"], 1e-12)}


def interpolation_periodicity(gray255: np.ndarray) -> dict:
    """Peak in the spectrum of the column/row mean |second difference| (resampling trace, cf. Gallagher 2005)."""
    out = {}
    best = (0.0, float("nan"))
    for axis in (1, 0):
        d2 = np.abs(np.diff(gray255.astype(np.float64), n=2, axis=axis))
        sig = d2.mean(axis=0) if axis == 1 else d2.mean(axis=1)
        if len(sig) < 64:
            continue
        sig = sig - np.convolve(sig, np.ones(15) / 15, mode="same")
        spec = np.abs(np.fft.rfft(sig * np.hanning(len(sig))))
        freqs = np.fft.rfftfreq(len(sig))
        valid = (freqs > 0.06) & (freqs < 0.49)
        for jf in (0.125, 0.25, 0.375):                  # exclude JPEG-grid harmonics
            valid &= np.abs(freqs - jf) > 0.006
        if valid.sum() < 10:
            continue
        sv = spec[valid]
        k = int(np.argmax(sv))
        z = float(sv[k] / (np.median(sv) + 1e-12))
        if z > best[0]:
            best = (z, float(freqs[valid][k]))
    out["peak_z"] = best[0]
    out["peak_freq"] = best[1]
    return out


def assess_compression(ctx: Context) -> DetectorResult:
    cfg = ctx.cfg["compression"]
    res = DetectorResult("compression", "measured")
    ex = ctx.img.exif if isinstance(ctx.img.exif, dict) else {}
    fmt = (ex.get("file_format") or "").lower() or None
    q_file = ex.get("jpeg_quality_estimate")
    dscale = float(ex.get("decode_scale", 1.0) or 1.0)
    orientation = int(ex.get("orientation", 1) or 1)
    g = luma(ctx.rgb) * 255.0
    native = abs(dscale - 1.0) < 1e-6
    # blockiness on the face box (native px) and on the whole image
    if ctx.face is not None:
        x0, y0, x1, y1 = ctx.box
        # keep the grid phase: crop starting at a multiple of 8
        x0, y0 = x0 - x0 % 8, y0 - y0 % 8
        gb = g[y0:y1, x0:x1]
    else:
        gb = g
    blk = blockiness(gb) if native else {"ratio": float("nan")}
    blk_img = blockiness(g) if native else {"ratio": float("nan")}
    q_px = _interp_quality(blk.get("ratio", float("nan")), cfg.get("blockiness_quality_table", []))
    spec = spectral_bandwidth(g / 255.0)
    per = interpolation_periodicity(g)
    res.values = {"file_format": fmt, "jpeg_quality_file": q_file, "jpeg_subsampling": ex.get("jpeg_subsampling"),
                  "decode_scale": dscale, "blockiness_face": blk, "blockiness_image": blk_img,
                  "jpeg_quality_from_pixels": q_px, "spectrum": spec, "interpolation": per}
    if not native:
        res.notes = "image was downscaled at decode; pixel-grid indicators (blockiness) not applicable"

    # ---- JPEG compression strength ----
    q_eff = q_file if q_file is not None else (q_px if np.isfinite(q_px) and blk["ratio"] >= cfg["grid_ratio_detect"] else None)
    det_q = "measured" if q_file is not None else "reliable_detection"
    if q_eff is not None and q_eff < cfg["quality_minor"]:
        t = float(np.clip((cfg["quality_minor"] - q_eff) / (cfg["quality_minor"] - cfg["quality_severe"]), 0, 1))
        pen = {"skin": 0.7 * t + 0.1, "hair": 0.3 * t, "facial_hair": 0.3 * t}
        if t > 0.6:
            pen.update({r: 0.15 * (t - 0.6) / 0.4 for r in ("eyes", "brows", "lips", "overall", "jaw", "chin", "nose")})
        res.add_issue(id="integrity.jpeg_compression", type="integrity.compression", detection=det_q,
                      penalty_by_region=pen,
                      evidence={"jpeg_quality_file": q_file, "jpeg_quality_from_pixels": q_px,
                                "blockiness_ratio": blk.get("ratio")},
                      affected_measurements=[TAG_TEXTURE, TAG_COLOUR] + ([TAG_CONTOUR] if t > 0.6 else []),
                      impact=f"Strong JPEG compression (quality ~{q_eff:.0f}): blocking and smoothing destroy fine "
                             "skin texture and shift colours in flat areas; geometry is affected only at very low quality.")

    # ---- recompression / re-save indicators (suspected) ----
    grid_seen = native and np.isfinite(blk_img.get("ratio", np.nan)) and blk_img["ratio"] >= cfg["grid_ratio_detect"]
    ind = []
    if grid_seen and fmt in ("png", "webp", "tiff", "bmp", "heic", "heif"):
        ind.append(f"8x8 JPEG block grid present in a {fmt.upper()} file (previously JPEG-compressed, re-saved)")
    if grid_seen and orientation == 1:
        px, py = blk_img["x"]["phase"], blk_img["y"]["phase"]
        if (px, py) != (7, 7):
            ind.append(f"JPEG grid phase offset ({px},{py}) != (7,7): cropped or shifted after an earlier compression")
    if q_file is not None and np.isfinite(q_px) and grid_seen and q_file - q_px >= cfg["double_jpeg_gap"]:
        ind.append(f"file quality {q_file:.0f} but pixel blocking typical of quality ~{q_px:.0f}: re-saved after stronger compression")
    if ind:
        res.add_issue(id="integrity.recompression", type="integrity.recompression", detection="suspected",
                      penalty_by_region={"skin": 0.1},
                      evidence={"indicators": ind, "blockiness_image": blk_img, "jpeg_quality_file": q_file},
                      affected_measurements=[TAG_TEXTURE, TAG_COLOUR],
                      impact="The image appears to have been compressed more than once (e.g. shared via messaging, "
                             "screenshot or re-export). Fine texture/colour may be degraded; geometry unaffected.")

    # ---- screenshot indicators (suspected) ----
    sc = []
    if not ex.get("make") and not ex.get("model"):
        sc.append("no camera make/model in metadata")
    if (ctx.W, ctx.H) in SCREEN_DIMS or (ctx.H, ctx.W) in SCREEN_DIMS:
        sc.append(f"dimensions {ctx.W}x{ctx.H} match a common screen resolution")
    if fmt == "png":
        sc.append("PNG container (typical of screenshots)")
    bands = _uniform_bands(ctx.rgb)
    if bands:
        sc.append(f"uniform UI-like bands at {', '.join(bands)}")
    strong = [s for s in sc if not s.startswith("no camera")]
    if len(sc) >= cfg["screenshot_min_indicators"] and strong:
        res.add_issue(id="integrity.screenshot", type="integrity.screenshot", detection="suspected",
                      penalty_by_region={"skin": 0.1},
                      evidence={"indicators": sc}, affected_measurements=[TAG_TEXTURE, TAG_COLOUR],
                      impact="Indicators suggest a screenshot or re-capture rather than an original photo: camera "
                             "metadata (focal length) is unavailable and the image may have been rescaled.")

    # ---- upscaling indicators (suspected) ----
    # rule calibrated on the upscale sweep (in-sample: 15 sources x {1.5,2,3,4}x cubic/linear/+JPEG vs originals,
    # blurred and JPEG negatives): strong interpolation periodicity, or a weaker one plus missing high frequencies.
    up = []
    z, hm = per["peak_z"], spec["hi_mid_ratio"]
    if z >= cfg["upscale_periodicity_z_strong"]:
        up.append(f"strong periodic interpolation trace at {per['peak_freq']:.3f} cycles/px (z={z:.1f})")
    elif hm < cfg["upscale_hi_mid_ratio"] and z >= cfg["upscale_periodicity_z_weak"]:
        up.append(f"periodic interpolation trace (z={z:.1f}) and almost no energy above 0.3 cycles/px "
                  f"(hi/mid {hm:.4f})")
    if up:
        res.add_issue(id="integrity.upscaled", type="integrity.upscaling", detection="suspected",
                      penalty_by_region={"skin": 0.3, "hair": 0.1},
                      evidence={"indicators": up, "spectrum": spec, "interpolation": per},
                      affected_measurements=[TAG_TEXTURE],
                      impact="The image may have been enlarged from a smaller original: its pixel count overstates "
                             "the real detail, so texture-level analysis is unreliable (geometry is judged from the "
                             "measured blur/resolution instead).")
    return res


def _uniform_bands(rgb: np.ndarray, frac: float = 0.025) -> list:
    H = rgb.shape[0]
    n = max(4, int(frac * H))
    out = []
    for name, sl in (("top", slice(0, n)), ("bottom", slice(H - n, H))):
        band = rgb[sl].astype(np.float32)
        row_sd = band.std(axis=1).mean(axis=1)
        if np.all(row_sd < 1.5):
            # a perfectly uniform band that differs from the adjacent content
            adj = rgb[n:2 * n] if name == "top" else rgb[H - 2 * n:H - n]
            if abs(float(band.mean()) - float(adj.astype(np.float32).mean())) > 8:
                out.append(name)
    return out
