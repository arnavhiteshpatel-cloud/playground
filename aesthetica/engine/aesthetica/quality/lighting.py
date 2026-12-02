"""Lighting analysis on facial skin.

Dominant light direction: Lambertian clamped-cosine fit of linear skin luminance against per-pixel normals of the
MediaPipe mesh (normals interpolated from vertex normals of the tessellation, camera frame: x = image right,
y = image up, z = towards camera):  Y_i ~ a + k * max(0, n_i . l),  a,k >= 0, |l| = 1.
Solved by exhaustive search over 2562 unit directions (closed-form weighted least squares for a,k per direction)
followed by Nelder-Mead refinement with a Huber loss (cast shadows, residual albedo variation and specular
highlights act as outliers). A first-order spherical-harmonics linear fit (Y ~ c0 + c.n; cf. Basri & Jacobs 2003,
Ramamoorthi & Hanrahan 2001) is also reported; its direction is normalize(c).
Validated against the validation harness (known light directions): see quality/README.md.

Also: left/right and top/bottom illumination asymmetry (stops), shading contrast (harsh vs soft), overhead
lighting (under-eye / under-nose shadow), specular highlight fraction, and colour cast (sclera-based when eyes are
open, otherwise skin-hue based = suspected only).
"""
from __future__ import annotations
import numpy as np

from .common import Context, weighted_quantile, rgb_to_lab
from .report import DetectorResult, TAG_TEXTURE, TAG_COLOUR, TAG_CONTOUR, TAG_PROFILE, TAG_H, TAG_V
from aesthetica.segment import mesh


def _fib_sphere(n: int = 2562) -> np.ndarray:
    i = np.arange(n) + 0.5
    phi = np.arccos(1 - 2 * i / n)
    th = np.pi * (1 + 5 ** 0.5) * i
    return np.stack([np.cos(th) * np.sin(phi), np.cos(phi), np.sin(th) * np.sin(phi)], 1)


_DIRS = _fib_sphere()


def _ls_ak(s: np.ndarray, y: np.ndarray, w: np.ndarray):
    """Weighted LS for y ~ a + k s with a,k >= 0. s: (N,D) -> a,k,sse (D,)"""
    W = w.sum()
    Sw = (w[:, None] * s).sum(0)
    Sww = (w[:, None] * s * s).sum(0)
    yw = (w * y).sum()
    ys = (w[:, None] * s * y[:, None]).sum(0)
    det = W * Sww - Sw ** 2
    det = np.where(np.abs(det) < 1e-12, 1e-12, det)
    k = (W * ys - Sw * yw) / det
    a = (yw - k * Sw) / W
    # constrain
    bad = (a < 0) | (k < 0)
    k = np.where(a < 0, ys / np.maximum(Sww, 1e-12), k)
    a = np.where(a < 0, 0.0, a)
    k = np.where(k < 0, 0.0, k)
    a = np.where(bad & (k == 0), yw / W, a)
    yy = (w * y * y).sum()
    sse = yy + a * a * W + k * k * Sww + 2 * a * k * Sw - 2 * a * yw - 2 * k * ys
    return a, k, sse


def fit_light(normals: np.ndarray, y: np.ndarray, w: np.ndarray, rng=None) -> dict:
    """normals (N,3) unit, y (N,) linear luminance, w (N,) weights."""
    from scipy.optimize import minimize
    rng = rng or np.random.default_rng(0)
    N = len(y)
    if N > 6000:
        idx = rng.choice(N, 6000, replace=False, p=w / w.sum())
        normals, y, w = normals[idx], y[idx], np.ones(6000)
    s = np.maximum(0.0, normals @ _DIRS.T)
    a, k, sse = _ls_ak(s, y, w)
    j = int(np.argmin(sse))
    l0 = _DIRS[j]

    def huber_loss(params):
        az, el = params
        l = np.array([np.cos(el) * np.sin(az), np.sin(el), np.cos(el) * np.cos(az)])
        sh = np.maximum(0.0, normals @ l)
        aa, kk, _ = _ls_ak(sh[:, None], y, w)
        r = y - (aa[0] + kk[0] * sh)
        d = 1.345 * (np.median(np.abs(r)) * 1.4826 + 1e-6)
        h = np.where(np.abs(r) <= d, 0.5 * r ** 2, d * (np.abs(r) - 0.5 * d))
        return float((w * h).sum())

    az0, el0 = np.arctan2(l0[0], l0[2]), np.arcsin(np.clip(l0[1], -1, 1))
    opt = minimize(huber_loss, [az0, el0], method="Nelder-Mead", options={"xatol": 1e-3, "fatol": 1e-9, "maxiter": 200})
    az, el = opt.x
    l = np.array([np.cos(el) * np.sin(az), np.sin(el), np.cos(el) * np.cos(az)])
    sh = np.maximum(0.0, normals @ l)
    aa, kk, sse1 = _ls_ak(sh[:, None], y, w)
    ybar = (w * y).sum() / w.sum()
    sst = (w * (y - ybar) ** 2).sum()
    # first-order SH linear fit
    X = np.hstack([np.ones((len(y), 1)), normals])
    Wd = np.sqrt(w)[:, None]
    c, *_ = np.linalg.lstsq(X * Wd, y * Wd[:, 0], rcond=None)
    sh1 = c[1:] / (np.linalg.norm(c[1:]) + 1e-12)
    pred1 = X @ c
    r2_sh1 = 1 - (w * (y - pred1) ** 2).sum() / max(sst, 1e-12)
    return {"dir": l, "ambient": float(aa[0]), "direct": float(kk[0]), "r2": float(1 - sse1[0] / max(sst, 1e-12)),
            "dir_sh1": sh1, "r2_sh1": float(r2_sh1), "n": int(len(y))}


def angles(l: np.ndarray) -> tuple[float, float]:
    """(azimuth, elevation) in degrees; azimuth + = light from image right; elevation + = from above."""
    return float(np.degrees(np.arctan2(l[0], l[2]))), float(np.degrees(np.arcsin(np.clip(l[1], -1, 1))))


def _yaw(ctx: Context):
    if ctx.pose is not None:
        return float(ctx.pose.yaw)
    if ctx.face is not None and ctx.face.mp_transform is not None:
        from .view import mp_euler
        return mp_euler(ctx.face.mp_transform)[0]
    return None


def _half_masks(v, w):
    """Subject-right (image-left) and subject-left halves of a weight map, split at the facial midline."""
    P = v.landmarks[:, :2]
    a = P[168]
    b = P[152]
    d = b - a
    H, W = v.shape
    yy, xx = np.mgrid[0:H, 0:W]
    side = (xx - a[0]) * d[1] - (yy - a[1]) * d[0]   # >0 on one side
    # determine which sign is the image-left (subject-right) using landmark 234
    s234 = (P[234, 0] - a[0]) * d[1] - (P[234, 1] - a[1]) * d[0]
    right = (np.sign(side) == np.sign(s234))
    return w * right, w * (~right)


def assess_lighting(ctx: Context) -> DetectorResult:
    cfg = ctx.cfg["lighting"]
    res = DetectorResult("lighting", "measured")
    if ctx.face is None:
        res.detection = "not_assessable"
        res.notes = "no face"
        return res
    v = ctx.canon
    # the beard/stubble zone (jaw, chin) has strongly person-dependent albedo -> excluded from the direction fit
    # (excluding it reduced the harness median angular error from 13.5 to 12.1 deg; see README)
    w = v.skin_weight * (1 - np.clip(v.region("jaw_zone") + v.region("chin"), 0, 1))
    rgb = v.rgb
    Y = v.Y
    lab = v.lab
    # exclude clipped pixels and strongly saturated specular highlights from the shading fit
    mx = rgb.max(2)
    w *= (mx < 250) & (rgb.min(2) > 3)
    nrm, tid = mesh.rasterize_normals(ctx.L, v.box, v.s, v.shape)
    w *= (tid >= 0)
    vals: dict = {}
    if w.sum() < 300:
        res.detection = "not_assessable"
        res.notes = "too little visible skin for a lighting fit"
        return res
    sel = w > 0.5
    fit = fit_light(nrm[sel].astype(np.float64), Y[sel].astype(np.float64), w[sel].astype(np.float64))
    az, el = angles(fit["dir"])
    az1, el1 = angles(fit["dir_sh1"])
    vals.update({"light_dir_cam": fit["dir"], "azimuth_deg": az, "elevation_deg": el,
                 "ambient_level": fit["ambient"], "directional_level": fit["direct"],
                 "directional_fraction": fit["direct"] / max(fit["direct"] + fit["ambient"], 1e-9),
                 "fit_r2": fit["r2"], "sh1_dir_cam": fit["dir_sh1"],
                 "direction_confidence": "low" if (fit["direct"] / max(fit["direct"] + fit["ambient"], 1e-9) <
                                                   cfg["direction_min_directional_fraction"] or fit["r2"] < cfg["direction_min_r2"])
                                         else "normal", "sh1_azimuth_deg": az1,
                 "sh1_elevation_deg": el1, "sh1_r2": fit["r2_sh1"], "n_pixels": fit["n"],
                 "frame": "camera: x=image right, y=up, z=towards camera; azimuth + = light from image right "
                          "(= subject's left in an unmirrored photo)"})
    if ctx.pose is not None and getattr(ctx.pose, "R", None) is not None:
        Rm = np.asarray(ctx.pose.R, float)
        vals["light_dir_head_note"] = "R maps head->camera; head-frame light = R^T l (axes per geometry module)"
        vals["light_dir_head"] = (Rm.T @ fit["dir"]).tolist()

    # ---- asymmetry ----
    wr, wl = _half_masks(v, v.skin_weight)
    if wr.sum() > 50 and wl.sum() > 50:
        yr = float(weighted_quantile(Y, wr, 0.5))
        yl = float(weighted_quantile(Y, wl, 0.5))
        vals["lr_asymmetry_stops"] = float(np.log2((yl + 1e-4) / (yr + 1e-4)))   # + = subject's left brighter
    fh = v.region("forehead") * v.skin_weight
    lo = (v.region("chin") + v.region("jaw_zone")).clip(0, 1) * v.skin_weight
    if fh.sum() > 30 and lo.sum() > 30:
        vals["tb_asymmetry_stops"] = float(np.log2((weighted_quantile(Y, fh, 0.5) + 1e-4) /
                                                   (weighted_quantile(Y, lo, 0.5) + 1e-4)))
    q = weighted_quantile(Y, v.skin_weight, [0.05, 0.5, 0.95])
    vals["shading_contrast_stops"] = float(np.log2((q[2] + 1e-4) / (q[0] + 1e-4)))
    # under-eye and under-nose shadow relative to cheeks
    ue = v.region("under_eyes") * v.skin_weight
    ch = v.region("cheeks") * v.skin_weight
    ul = v.region("upper_lip") * v.skin_weight
    if ue.sum() > 20 and ch.sum() > 20:
        ych = weighted_quantile(Y, ch, 0.5)
        vals["under_eye_vs_cheek_stops"] = float(np.log2((weighted_quantile(Y, ue, 0.5) + 1e-4) / (ych + 1e-4)))
        if ul.sum() > 20:
            vals["under_nose_vs_cheek_stops"] = float(np.log2((weighted_quantile(Y, ul, 0.5) + 1e-4) / (ych + 1e-4)))
    # specular highlights: small spots that are much brighter AND less saturated than their neighbourhood
    # (local scale ~6 canonical px = ~4 mm) and brighter than typical skin. Global criteria (brighter than the
    # skin median) were tried first and marked broad lit areas on dark skin (dev check, see README).
    import cv2
    hsv_s = (rgb.max(2).astype(np.float32) - rgb.min(2)) / np.maximum(rgb.max(2).astype(np.float32), 1)
    sw = v.skin_weight
    if sw.sum() > 50:
        Ys = cv2.GaussianBlur(Y, (0, 0), 6.0 * v.s * ctx.iod / 100.0)
        Ss = cv2.GaussianBlur(hsv_s, (0, 0), 6.0 * v.s * ctx.iod / 100.0)
        spec = ((Y / (Ys + 1e-4) > cfg["specular_local_ratio"]) & (hsv_s / (Ss + 1e-4) < cfg["specular_sat_ratio"])
                & (Y > q[1] * cfg["specular_Y_factor"]))
        vals["specular_fraction"] = float((sw * spec).sum() / sw.sum())

    # ---- colour cast ----
    cast = _colour_cast(ctx, v, lab)
    vals.update(cast)
    res.values = vals

    # ---- issues ----
    df = vals["directional_fraction"]
    lr = vals.get("lr_asymmetry_stops", 0.0)
    contrast = vals["shading_contrast_stops"]
    harsh = contrast >= cfg["harsh_contrast_stops"] and df >= cfg["harsh_directional_fraction"]
    # With a turned head the far cheek faces away from a frontal light, so 2-D left/right halves differ without any
    # side light (London 3/4 studio views: 24 % flagged before this rule). Beyond the yaw limit the decision uses the
    # fitted light azimuth instead (mesh normals account for the head turn).
    yaw = _yaw(ctx)
    vals["head_yaw_deg"] = yaw
    turned = yaw is not None and abs(yaw) > cfg["side_asym_max_yaw_deg"]
    if turned:
        side_lit = abs(az) >= cfg["side_azimuth_deg"]
        t_side = float(np.clip((abs(az) - cfg["side_azimuth_deg"]) / 45.0, 0, 1)) if side_lit else 0.0
        side_txt = (f"light from the {'subject' + chr(39) + 's left' if az > 0 else 'subject' + chr(39) + 's right'} side "
                    f"(fitted azimuth {az:.0f} deg, head turned {yaw:.0f} deg); ") if side_lit else ""
    else:
        side_lit = abs(lr) >= cfg["side_asym_stops"]
        t_side = max(abs(lr) - cfg["side_asym_stops"], 0) / 1.5
        side_txt = (f"brighter on the {'subject' + chr(39) + 's left' if lr > 0 else 'subject' + chr(39) + 's right'} by "
                    f"{abs(lr):.1f} stops; ") if side_lit else ""
    if side_lit or harsh:
        t = float(np.clip(t_side + (0.5 if harsh else 0), 0, 1))
        pen = {"skin": 0.2 + 0.5 * t, "cheekbones": 0.15 + 0.35 * t, "jaw": 0.1 + 0.35 * t, "profile": 0.1 + 0.3 * t,
               "nose": 0.05 + 0.1 * t, "periorbital": 0.1 + 0.2 * t, "midface": 0.1 + 0.2 * t,
               "eyes": 0.05 * t, "lips": 0.05 * t}
        kind = "light.harsh_side" if side_lit else "light.harsh"
        res.add_issue(id=kind, type=kind, detection="measured", penalty_by_region=pen,
                      evidence={"lr_asymmetry_stops": lr, "shading_contrast_stops": contrast,
                                "directional_fraction": df, "azimuth_deg": az, "elevation_deg": el,
                                "head_yaw_deg": yaw, "rule": "fitted_azimuth" if turned else "lr_halves"},
                      affected_measurements=[TAG_COLOUR, TAG_TEXTURE, TAG_CONTOUR, TAG_PROFILE],
                      impact=(f"Strong directional light ({side_txt}"
                              f"shading contrast {contrast:.1f} stops): shadows can be mistaken for contours or "
                              "asymmetry, so skin evaluation and shading-based contour cues (cheekbones, jaw) are "
                              "unreliable; landmark-based eye/nose/lip geometry is largely unaffected."))
    ue_s = vals.get("under_eye_vs_cheek_stops")
    # The elevation estimate is compressed towards the horizon (harness sweep: slope 0.64; true 60 deg -> median
    # estimate 47 deg, true -30 deg -> -12 deg), so the thresholds below are on the ESTIMATED elevation.
    # elevation is only meaningful when there is directional shading to fit and the bright side is not clipped
    # (3DSK high-key studio photos: shading contrast median 0.9 stops, 10 % of skin clipped -> spurious 'from below')
    clip_frac = float((v.skin_weight * (rgb.max(2) >= 250)).sum() / max(v.skin_weight.sum(), 1e-6))
    vals["skin_clip_frac_for_fit"] = clip_frac
    el_ok = contrast >= cfg["elevation_min_contrast_stops"] and clip_frac < cfg["elevation_max_clip_frac"]
    vals["elevation_assessable"] = bool(el_ok)
    if not el_ok:
        pass
    elif el >= cfg["overhead_elevation_deg"]:
        pen = {"periorbital": 0.35, "skin": 0.2, "eyes": 0.1, "philtrum": 0.1, "cheekbones": 0.15, "nose": 0.05}
        res.add_issue(id="light.overhead", type="light.overhead", detection="measured", penalty_by_region=pen,
                      evidence={"elevation_deg": el, "under_eye_vs_cheek_stops": ue_s,
                                "tb_asymmetry_stops": vals.get("tb_asymmetry_stops"),
                                "under_nose_vs_cheek_stops": vals.get("under_nose_vs_cheek_stops")},
                      affected_measurements=[TAG_COLOUR, TAG_TEXTURE, TAG_CONTOUR],
                      impact="Light from high above casts shadows under the brows, eyes and nose: under-eye darkness/"
                             "hollows and upper-lip shading would be exaggerated; eye-opening contours are harder to see.")
    elif el <= cfg["below_elevation_deg"]:
        pen = {"skin": 0.2, "cheekbones": 0.25, "jaw": 0.2, "nose": 0.15, "periorbital": 0.15, "profile": 0.15}
        res.add_issue(id="light.from_below", type="light.from_below", detection="measured", penalty_by_region=pen,
                      evidence={"elevation_deg": el, "tb_asymmetry_stops": vals.get("tb_asymmetry_stops")},
                      affected_measurements=[TAG_CONTOUR, TAG_COLOUR],
                      impact="Light comes from below (unnatural shading): cheekbone/jaw contours and under-eye areas "
                             "appear inverted, so shading-based judgements are unreliable.")
    if ue_s is not None and ue_s <= cfg["under_eye_shadow_stops"] and el < cfg["overhead_elevation_deg"]:
        res.add_issue(id="light.under_eye_shadow", type="light.under_eye_shadow", detection="suspected",
                      penalty_by_region={"periorbital": 0.25, "skin": 0.05},
                      evidence={"under_eye_vs_cheek_stops": ue_s, "elevation_deg": el},
                      affected_measurements=[TAG_COLOUR, TAG_TEXTURE],
                      impact="The under-eye area is much darker than the cheeks; this may be lighting or natural "
                             "pigmentation - under-eye evaluation is uncertain in this photo.")
    sf = vals.get("specular_fraction", 0.0)
    if sf >= cfg["specular_fraction"]:
        pen = {"skin": float(np.clip(0.15 + 3 * (sf - cfg["specular_fraction"]), 0, 0.6))}
        res.add_issue(id="light.specular", type="light.specular", detection="measured", penalty_by_region=pen,
                      evidence={"specular_fraction": sf},
                      affected_measurements=[TAG_TEXTURE, TAG_COLOUR],
                      impact=f"Specular shine covers ~{100 * sf:.0f}% of the facial skin: texture and colour there are "
                             "not visible (shine itself is not a skin property in this photo).")
    mag = cast.get("cast_magnitude")
    if mag is not None:
        if cast["cast_method"] == "sclera":
            lo_t, hi_t = cfg["cast_minor"], cfg["cast_major"]
        else:
            lo_t, hi_t = cfg["skin_hue_dev_minor_deg"], cfg["skin_hue_dev_major_deg"]
        if mag >= lo_t:
            t = float(np.clip((mag - lo_t) / (hi_t - lo_t), 0, 1))
            det = "reliable_detection" if (cast["cast_method"] == "sclera" and mag >= hi_t) else "suspected"
            res.add_issue(id="light.colour_cast", type="light.colour_cast", detection=det,
                          penalty_by_region={"skin": 0.2 + 0.6 * t, "hair": 0.1 + 0.3 * t, "lips": 0.1 + 0.2 * t,
                                             "eyes": 0.05 * t},
                          evidence={k: cast[k] for k in cast},
                          affected_measurements=[TAG_COLOUR],
                          impact=f"Colour cast ({cast['cast_direction']}; {mag:.0f} {cast.get('cast_units', '')}, "
                                 f"via {cast['cast_method']}): skin, lip and hair colour evaluations are unreliable; "
                                 "geometry is unaffected.")
    return res


def _colour_cast(ctx: Context, v, lab: np.ndarray) -> dict:
    import cv2
    cfg = ctx.cfg["lighting"]
    out: dict = {}
    if ctx.is_grayscale:
        return {"grayscale": True}
    P = v.landmarks[:, :2]
    # sclera: eye opening minus iris disc, bright pixels
    eyes = (v.region("eye_open_r") + v.region("eye_open_l")).clip(0, 1)
    iris = np.zeros(v.shape, np.uint8)
    for c, ring in ((468, (469, 470, 471, 472)), (473, (474, 475, 476, 477))):
        r = float(np.mean(np.linalg.norm(P[list(ring)] - P[c], axis=1)))
        cv2.circle(iris, tuple(np.round(P[c]).astype(int)), int(np.ceil(r * 1.15)), 1, -1)
    sc = eyes * (1 - iris)
    ear = []
    for up, lo, a, b in ((159, 145, 33, 133), (386, 374, 263, 362)):
        ear.append(np.linalg.norm(P[up] - P[lo]) / max(np.linalg.norm(P[a] - P[b]), 1e-6))
    out["eye_aspect_mean"] = float(np.mean(ear))
    L = lab[..., 0]
    if sc.sum() >= cfg["sclera_min_px"] and out["eye_aspect_mean"] > 0.18:
        thr = weighted_quantile(L, sc, 0.6)
        s2 = sc * (L >= thr)
        a = float(weighted_quantile(lab[..., 1], s2, 0.5))
        b = float(weighted_quantile(lab[..., 2], s2, 0.5))
        out.update({"sclera_a": a, "sclera_b": b, "sclera_L": float(weighted_quantile(L, s2, 0.5))})
        da, db = a - cfg["sclera_neutral_ab"][0], b - cfg["sclera_neutral_ab"][1]
        out.update({"cast_a": da, "cast_b": db, "cast_magnitude": float(np.hypot(da, db)), "cast_method": "sclera",
                    "cast_units": "CIELAB a*b* distance of sclera from near-neutral"})
    sw = v.skin_weight
    if sw.sum() > 50:
        a = float(weighted_quantile(lab[..., 1], sw, 0.5))
        b = float(weighted_quantile(lab[..., 2], sw, 0.5))
        hue = float(np.degrees(np.arctan2(b, a)))
        out.update({"skin_a": a, "skin_b": b, "skin_hue_deg": hue, "skin_chroma": float(np.hypot(a, b))})
        if "cast_method" not in out:
            lo, hi = cfg["skin_hue_range_deg"]
            dev = lo - hue if hue < lo else (hue - hi if hue > hi else 0.0)
            if dev > 0:
                out.update({"cast_magnitude": float(dev), "cast_units": "deg skin hue outside natural range",
                            "cast_method": "skin_hue", "cast_a": None, "cast_b": None})
    if out.get("cast_method"):
        if out["cast_method"] == "sclera":
            da, db = out["cast_a"], out["cast_b"]
        else:
            ang = np.radians(out["skin_hue_deg"])
            mid = np.radians(np.mean(ctx.cfg["lighting"]["skin_hue_range_deg"]))
            da, db = np.cos(ang) - np.cos(mid), np.sin(ang) - np.sin(mid)
        names = []
        if db > 0.3 * abs(da):
            names.append("yellow/warm")
        if db < -0.3 * abs(da):
            names.append("blue/cool")
        if da > 0.3 * abs(db):
            names.append("magenta/red")
        if da < -0.3 * abs(db):
            names.append("green")
        out["cast_direction"] = "+".join(names) or "neutral"
    return out
