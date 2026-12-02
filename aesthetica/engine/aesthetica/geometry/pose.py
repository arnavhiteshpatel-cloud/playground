"""Head pose (PnP) with focal-length search, pose uncertainty, distance and perspective strength.

Frames & sign conventions
-------------------------
* Camera frame (OpenCV): x right, y down, z forward (into the scene). Image coords: continuous px, principal
  point (W/2, H/2).
* Head frame (see geometry.shape): X = subject's left, Y = down, Z = into the head. R maps head -> camera
  (X_cam = R X_head + t). A frontal, upright face has R = I.
* Euler angles (degrees), matching the validation render harness (three.js, intrinsic Y-X-Z order; the head is
  rotated, the camera fixed). With C = diag(1,-1,-1), R3 = C R C = Ry(yaw) Rx(pitch) Rz(roll):
    yaw   > 0: subject turned towards *their* left (camera sees more of the subject's RIGHT cheek; nose points
                to image right);
    pitch > 0: head tilted down (chin down, nose points to image bottom);
    roll  > 0: head tilted towards the subject's right shoulder = counter-clockwise rotation in the image.
  These are camera-axis angles. ``meta['view_yaw'/'view_pitch']`` give the angles relative to the ray to the
  face (what the camera actually "sees"); they differ when the face is far from the image centre.
* view_class from the off-axis angle a = arccos(cos(view_yaw) cos(view_pitch)): frontal <= 10 deg,
  near_frontal <= 20, oblique <= 60, profile > 60 (thresholds not yet validated).

Focal search
------------
For each focal length on a log grid the pose is fitted by weighted Levenberg-Marquardt (init: SQPnP) on the
rigid landmark subset (geometry.shape.RIGID_IDS). The profile log-likelihood uses the concentrated-variance
form  l(f) = -(n_eff/2) log SSE(f)  with an *effective* number of independent residuals ``N_EFF`` (residuals
are dominated by the person-vs-model shape mismatch and are strongly correlated; n_eff deflates the evidence).
Posterior(f) ~ prior(f) * exp(l(f)). Pose uncertainty: Monte Carlo over TTA landmark samples x focal
posterior quantiles, plus a floor (``POSE_SD_FLOOR``) for systematic model error, then multiplied by the view-band
inflation of ``calibration.POSE_SD_BANDS`` (VAL-v1 + DEV calibrated). |view yaw| >= 35 deg: yaw is a lower bound and
frontal measurements are excluded; lateral / mis-fit views (detect.lateral) get view_class "profile".

Distance policy (VAL-v1): ``distance_m['est']`` is numeric only with a trusted EXIF focal length; otherwise ``est`` is
None and only 95 % bounds + a qualitative class are reported (internal value in ``meta['distance_internal']``).
"""
from __future__ import annotations

from typing import Optional

import cv2
import numpy as np

from ..errors import GeometryError
from ..types import CameraPose
from . import iris as iris_mod
from .intrinsics import FocalPrior, focal_prior, fpx_to_f35, summarize
from .calibration import (CANONICAL_SCALE_PRIOR, DISTANCE_CLASS_MIN_PROB, DISTANCE_CLASSES, FACE_SIZE_LOG_SD,
                          OBLIQUE_EXCLUSION_YAW, POSE_SD_BANDS)
from .shape import RIGID_IDS, canonical_shape, ipd_proxy, person_shape

N_EFF = 8.0                       # effective independent residuals for the focal profile likelihood
MODEL_SIGMA_IOD = 0.015           # landmark/model error floor (fraction of outer-canthal distance)
POSE_SD_FLOOR = (2.0, 2.0, 1.0)   # deg; systematic floor (yaw, pitch, roll), then x view-band inflation
_C = np.diag([1.0, -1.0, -1.0])
NOSE_TIP, ALAR_R, ALAR_L, OVAL_R, OVAL_L = 4, 129, 358, 234, 454


# ------------------------------------------------------------------------------------------------ basics
def euler_from_R(R: np.ndarray) -> tuple[float, float, float]:
    R3 = _C @ R @ _C
    pitch = np.degrees(np.arcsin(np.clip(-R3[1, 2], -1.0, 1.0)))
    yaw = np.degrees(np.arctan2(R3[0, 2], R3[2, 2]))
    roll = np.degrees(np.arctan2(R3[1, 0], R3[1, 1]))
    return float(yaw), float(pitch), float(roll)


def R_from_euler(yaw: float, pitch: float, roll: float) -> np.ndarray:
    a, b, c = np.radians([yaw, pitch, roll])
    Ry = np.array([[np.cos(a), 0, np.sin(a)], [0, 1, 0], [-np.sin(a), 0, np.cos(a)]])
    Rx = np.array([[1, 0, 0], [0, np.cos(b), -np.sin(b)], [0, np.sin(b), np.cos(b)]])
    Rz = np.array([[np.cos(c), -np.sin(c), 0], [np.sin(c), np.cos(c), 0], [0, 0, 1]])
    return _C @ (Ry @ Rx @ Rz) @ _C


def project(X: np.ndarray, R: np.ndarray, t: np.ndarray, f: float, cx: float, cy: float) -> np.ndarray:
    Xc = X @ R.T + t
    return np.column_stack([f * Xc[:, 0] / Xc[:, 2] + cx, f * Xc[:, 1] / Xc[:, 2] + cy])


def _K(f, cx, cy):
    return np.array([[f, 0, cx], [0, f, cy], [0, 0, 1.0]])


def fit_pose(uv: np.ndarray, X: np.ndarray, w: np.ndarray, f: float, cx: float, cy: float,
             init: Optional[tuple] = None, iters: int = 30) -> dict:
    """Weighted LM PnP. uv (N,2) continuous px, X (N,3) model mm, w (N,) weights. Returns R, t, rvec, sse."""
    uv = np.ascontiguousarray(uv, np.float64)
    X = np.ascontiguousarray(X, np.float64)
    K = _K(f, cx, cy)
    if init is None:
        ok, rvec, tvec = cv2.solvePnP(X, uv, K, None, flags=cv2.SOLVEPNP_SQPNP)
        if not ok:
            ok, rvec, tvec = cv2.solvePnP(X, uv, K, None, flags=cv2.SOLVEPNP_EPNP)
        if not ok:
            raise GeometryError("PnP failed", "pnp_failed")
        rvec, tvec = rvec.ravel(), tvec.ravel()
    else:
        rvec, tvec = np.asarray(init[0], float).ravel().copy(), np.asarray(init[1], float).ravel().copy()
    sw = np.sqrt(w)
    sw2 = np.repeat(sw, 2)

    def cost_jac(rv, tv, need_j=True):
        proj, J = cv2.projectPoints(X, rv, tv, K, None)
        r = (proj.reshape(-1, 2) - uv).ravel() * sw2
        return r, (J[:, :6] * sw2[:, None] if need_j else None)

    r, J = cost_jac(rvec, tvec)
    cost = float(r @ r)
    lam = 1e-3
    for _ in range(iters):
        g = J.T @ r
        H = J.T @ J
        try:
            delta = np.linalg.solve(H + lam * np.diag(np.diag(H) + 1e-9), -g)
        except np.linalg.LinAlgError:
            break
        rv2, tv2 = rvec + delta[:3], tvec + delta[3:]
        if tv2[2] <= 0:
            lam *= 10
            continue
        r2, J2 = cost_jac(rv2, tv2)
        c2 = float(r2 @ r2)
        if c2 < cost:
            rel = (cost - c2) / max(cost, 1e-12)
            rvec, tvec, r, J, cost = rv2, tv2, r2, J2, c2
            lam = max(lam / 3, 1e-7)
            if rel < 1e-9:
                break
        else:
            lam *= 4
            if lam > 1e6:
                break
    R, _ = cv2.Rodrigues(rvec)
    if tvec[2] <= 0:
        raise GeometryError("PnP solution behind camera", "pnp_degenerate")
    res = (project(X, R, tvec, f, cx, cy) - uv)
    return {"R": R, "t": tvec, "rvec": rvec, "sse": cost,
            "rmse_px": float(np.sqrt(np.sum(w[:, None] * res ** 2) / (2 * w.sum()))), "jac": J}


def view_angles(R: np.ndarray, t: np.ndarray, X_ref: np.ndarray) -> tuple[float, float, float]:
    """Euler angles relative to a virtual camera rotated to look straight at the face reference point."""
    p = R @ X_ref + t
    z = p / np.linalg.norm(p)
    x = np.cross([0.0, 1.0, 0.0], z)
    x /= np.linalg.norm(x)
    y = np.cross(z, x)
    Rv = np.vstack([x, y, z])  # camera -> virtual camera
    return euler_from_R(Rv @ R)


def view_class(off_axis_deg: float) -> str:
    a = abs(off_axis_deg)
    if a <= 10:
        return "frontal"
    if a <= 20:
        return "near_frontal"
    if a <= 60:
        return "oblique"
    return "profile"


# ------------------------------------------------------------------------------------------------ setup
def fit_weights(face, ids: np.ndarray = RIGID_IDS) -> np.ndarray:
    iod = float(np.linalg.norm(face.landmarks[33, :2] - face.landmarks[263, :2])) + 1e-9
    sig_m2 = (MODEL_SIGMA_IOD * iod) ** 2
    sd = (face.meta or {}).get("landmark_sd_tta")
    if sd is None:
        sd = face.landmark_sd
    if sd is None or not np.isfinite(sd).all():
        var = np.full(len(ids), sig_m2)
    else:
        var = (sd[ids] ** 2).sum(1) / 2.0 + sig_m2
    vis = face.visibility[ids] if face.visibility is not None else np.ones(len(ids))
    w = np.clip(vis, 0.0, 1.0) / var
    return w / w.mean()


def shape_points(face, shape: str) -> np.ndarray:
    if shape == "canonical":
        return canonical_shape()
    if shape == "person":
        return person_shape(face.landmarks)
    raise ValueError(f"unknown shape model {shape!r}")


def focal_profile(uv, X, w, cx, cy, fpx_grid: np.ndarray) -> dict:
    """Fit pose at every focal length on the grid (warm-started, ascending f). Returns sse array & fits."""
    order = np.argsort(fpx_grid)
    sse = np.full(len(fpx_grid), np.nan)
    fits: list = [None] * len(fpx_grid)
    prev = None
    prev_f = None
    for j in order:
        f = float(fpx_grid[j])
        init = None
        if prev is not None:
            init = (prev["rvec"], prev["t"] * (f / prev_f))
        try:
            r = fit_pose(uv, X, w, f, cx, cy, init=init)
            if prev is not None:  # guard against warm-start local minima: compare with a cold start sometimes
                if r["sse"] > 1.5 * prev["sse"]:
                    r2 = fit_pose(uv, X, w, f, cx, cy)
                    if r2["sse"] < r["sse"]:
                        r = r2
        except GeometryError:
            continue
        sse[j] = r["sse"]
        fits[j] = r
        prev, prev_f = r, f
    return {"sse": sse, "fits": fits}


def focal_posterior(prior: FocalPrior, sse_on_grid: np.ndarray, n_eff: float = N_EFF) -> np.ndarray:
    ok = np.isfinite(sse_on_grid)
    if not ok.any():
        return prior.pmf.copy()
    ll = np.full(len(sse_on_grid), -np.inf)
    ll[ok] = -(n_eff / 2.0) * np.log(sse_on_grid[ok] / np.nanmin(sse_on_grid))
    post = prior.pmf * np.exp(ll)
    s = post.sum()
    return post / s if s > 0 else prior.pmf.copy()


# ------------------------------------------------------------------------------------------------ main
def _band_inflation(abs_view_yaw: float) -> tuple[tuple, str]:
    for band in POSE_SD_BANDS:
        if abs_view_yaw < band["max_abs_yaw"]:
            return band["inflate"], band["label"]
    return POSE_SD_BANDS[-1]["inflate"], POSE_SD_BANDS[-1]["label"]


def distance_class(d_est: float, log_sd: float) -> tuple[Optional[str], float, dict]:
    """Most probable qualitative distance class under a log-normal distance posterior."""
    from scipy.stats import norm
    probs = {}
    for lo, hi, label in DISTANCE_CLASSES:
        p = norm.cdf((np.log(hi) - np.log(d_est)) / max(log_sd, 1e-6)) - \
            norm.cdf((np.log(max(lo, 1e-6)) - np.log(d_est)) / max(log_sd, 1e-6))
        probs[label] = float(p)
    best = max(probs, key=probs.get)
    if probs[best] >= DISTANCE_CLASS_MIN_PROB:
        return best, probs[best], probs
    return None, probs[best], probs


def estimate_camera_pose(img, face, shape: str = "canonical", prior: Optional[FocalPrior] = None,
                         n_eff: float = N_EFF, coarse_step: int = 8, iris_allowed: bool = True,
                         iris_block_reasons: Optional[list] = None) -> CameraPose:
    """Estimate intrinsics posterior, head pose (+SD), distance and perspective strength for one face.

    ``iris_allowed=False`` (with ``iris_block_reasons``) disables the iris scale, e.g. when the quality module reports
    glasses or poor lighting. A numeric ``distance_m['est']`` is reported only with a trusted EXIF focal length."""
    W, H = img.width, img.height
    cx, cy = W / 2.0, H / 2.0
    prior = prior or focal_prior(img)
    Xall = shape_points(face, shape)
    ids = RIGID_IDS
    X = Xall[ids]
    uv = face.landmarks[ids, :2]
    w = fit_weights(face, ids)
    grid_f35 = prior.grid_f35
    fpx_grid = prior.grid_fpx
    # coarse profile over the grid points carrying prior mass, then interpolate log SSE to the full grid
    mass = prior.pmf > 1e-6 * prior.pmf.max()
    cidx = np.where(mass)[0]
    cidx = np.unique(np.concatenate([cidx[::coarse_step], cidx[-1:]]))
    prof = focal_profile(uv, X, w, cx, cy, fpx_grid[cidx])
    sse_c = prof["sse"]
    okc = np.isfinite(sse_c)
    if not okc.any():
        raise GeometryError("pose fit failed at all focal lengths", "pnp_failed")
    lsse = np.interp(np.log(grid_f35), np.log(grid_f35[cidx][okc]), np.log(sse_c[okc]))
    sse_full = np.where(mass, np.exp(lsse), np.nan)
    post = focal_posterior(prior, sse_full, n_eff)
    psum = summarize(grid_f35, post)
    prior_sum = prior.summary()
    f35_med = psum["median"]
    f_px = f35_med * prior.diag_px / 43.2666
    f_px_sd = f_px * psum["log_sd"]
    jbest = cidx[okc][np.argmin(np.abs(np.log(grid_f35[cidx][okc]) - np.log(f35_med)))]
    init = prof["fits"][list(cidx).index(jbest)]
    fit = fit_pose(uv, X, w, f_px, cx, cy, init=(init["rvec"], init["t"] * f_px / fpx_grid[jbest]))
    R, t = fit["R"], fit["t"]
    yaw, pitch, roll = euler_from_R(R)
    eye_mid = (Xall[33] + Xall[133] + Xall[362] + Xall[263]) / 4.0
    vyaw, vpitch, vroll = view_angles(R, t, eye_mid)
    off_axis = float(np.degrees(np.arccos(np.clip(np.cos(np.radians(vyaw)) * np.cos(np.radians(vpitch)), -1, 1))))

    # ---- Monte Carlo pose uncertainty on the raw TTA samples (pose SD is calibrated separately, by view band)
    S = (face.meta or {}).get("landmark_samples_tta")
    if S is None:
        S = face.landmark_samples if face.landmark_samples is not None else face.landmarks[None]
    K = len(S)
    cdf = np.cumsum(post) - 0.5 * post
    qs = (np.arange(max(K, 5)) + 0.5) / max(K, 5)
    f_draws = np.interp(qs, cdf, grid_f35) * prior.diag_px / 43.2666
    angles, mc_fits = [], []
    for k in range(len(f_draws)):
        Lk = S[k % K]
        fk = float(f_draws[k])
        try:
            r = fit_pose(Lk[ids, :2], X, w, fk, cx, cy, init=(fit["rvec"], t * fk / f_px))
        except GeometryError:
            continue
        angles.append(euler_from_R(r["R"]))
        mc_fits.append((fk, r["R"], r["t"]))
    A = np.asarray(angles) if angles else np.zeros((1, 3))
    mc_sd = A.std(axis=0, ddof=1) if len(A) > 1 else np.zeros(3)
    infl, band = _band_inflation(abs(vyaw))
    pose_sd = tuple(float(np.hypot(m, fl) * k) for m, fl, k in zip(mc_sd, POSE_SD_FLOOR, infl))

    # ---- lateral view / mis-fit check (detect.lateral) and view class
    from ..detect import lateral as lateral_mod
    feat = (face.meta or {}).get("lateral_features")
    if not isinstance(feat, dict) or "symmetry" not in feat:
        rgb = getattr(img, "rgb", None)
        feat = lateral_mod.features(rgb, face) if rgb is not None else {}
    lat = lateral_mod.decide(feat, abs(vyaw)) if feat else {"profile": abs(vyaw) >= lateral_mod.PROFILE_MIN_YAW,
                                                           "misfit_suspected": False, "reasons": []}
    vclass = "profile" if lat["profile"] else view_class(off_axis)
    excl = []
    if lat["profile"]:
        excl.append("lateral/profile view" + (": " + "; ".join(lat["reasons"]) if lat["reasons"] else ""))
    elif abs(vyaw) >= OBLIQUE_EXCLUSION_YAW:
        excl.append(f"oblique view (estimated |yaw| {abs(vyaw):.0f} >= {OBLIQUE_EXCLUSION_YAW:.0f} deg; yaw is "
                    "under-estimated here, true view likely more oblique)")
    frontal_allowed = not excl

    # ---- distance: face-size prior (canonical x 0.948) combined with the iris scale (both proportional to f)
    rgb = getattr(img, "rgb", None)
    iris_obs = iris_mod.iris_observation(face, yaw, rgb)
    blocked = list(iris_block_reasons or [])
    if not iris_allowed and not blocked:
        blocked = ["iris scale disabled by caller"]
    if lat["profile"]:
        blocked.append("lateral view")
    Xc = Xall @ R.T + t                                  # camera-frame mm at canonical size
    z_iris_fit = float((Xc[468, 2] + Xc[473, 2]) / 2.0)
    log_k0 = float(np.log(CANONICAL_SCALE_PRIOR))
    log_k, var_log_k = log_k0, FACE_SIZE_LOG_SD ** 2
    iris_used = False
    iris_info = None
    if iris_obs.get("valid") and not blocked:
        dep = iris_mod.iris_depth_mm(iris_obs, f_px, vyaw)
        if dep:
            lk_i = np.log(dep["z_mm"] / z_iris_fit)
            v_i = dep["rel_sd"] ** 2
            log_k = (lk_i / v_i + log_k0 / var_log_k) / (1 / v_i + 1 / var_log_k)
            var_log_k = 1.0 / (1 / v_i + 1 / var_log_k)
            iris_used = True
            iris_info = {"depth_mm_iris": dep["z_mm"], "rel_sd": dep["rel_sd"],
                         "rel_sd_components": dep["rel_sd_components"],
                         "scale_vs_canonical": float(np.exp(lk_i))}
    k_scale = float(np.exp(log_k))
    nose = Xc[NOSE_TIP] * k_scale
    d_nose = float(np.linalg.norm(nose)) / 1000.0
    eyes_c = ((Xc[33] + Xc[133] + Xc[362] + Xc[263]) / 4.0) * k_scale
    log_sd_d = float(np.sqrt(var_log_k + psum["log_sd"] ** 2))
    lo, hi = d_nose * float(np.exp(-1.96 * log_sd_d)), d_nose * float(np.exp(1.96 * log_sd_d))
    scale_basis = "iris" if iris_used else "face_size"
    if prior.trusted:
        distance = {"est": d_nose, "lo": lo, "hi": hi, "method": f"{scale_basis}+exif", "numeric": True,
                    "log_sd": log_sd_d, "eyes_est": float(np.linalg.norm(eyes_c)) / 1000.0}
    else:
        cls, cls_p, cls_probs = distance_class(d_nose, log_sd_d)
        distance = {"est": None, "lo": lo, "hi": hi, "method": f"{scale_basis}+focal_prior", "numeric": False,
                    "class": cls or "undetermined", "class_probability": cls_p, "class_probabilities": cls_probs,
                    "interval_ratio_hi_lo": hi / lo,
                    "note": "no trustworthy EXIF focal length: distance is not measurable as a number; only the "
                            "95 % bounds and a qualitative class are reported (VAL-v1: without EXIF median error "
                            "-38.5 %)"}
    distance.update({"reference_point": "pronasale (landmark 4)", "iris": iris_obs, "iris_scale": iris_info,
                     "iris_used": iris_used, "iris_blocked_by": blocked,
                     "scale_factor_vs_canonical": k_scale, "face_size_prior": CANONICAL_SCALE_PRIOR})

    # ---- perspective strength (from fitted geometry scaled to the internal distance estimate)
    persp = perspective_strength(Xc * k_scale, log_sd_d)
    persp["trusted"] = bool(prior.trusted)
    persp["basis"] = "exif focal" if prior.trusted else "focal prior (point values indicative only; use lo/hi)"

    # ---- focal source label
    if prior.trusted:
        f35_source = "exif"
    else:
        informative = psum["log_sd"] < 0.7 * prior_sum["log_sd"]
        f35_source = "fit" if informative else "prior"
    rmse = float(fit["rmse_px"])
    lat_feat_json = {k: v for k, v in (feat or {}).items() if not isinstance(v, np.ndarray)}
    meta = {
        "shape_model": shape, "n_fit_landmarks": int(len(ids)), "n_eff": n_eff,
        "exif_trusted": bool(prior.trusted), "camera_flags": list(prior.flags),
        "focal": {"prior": prior_sum, "posterior": psum, "prior_source": prior.source, "prior_notes": prior.notes,
                  "prior_components": prior.components, "pp_uncertain": prior.pp_uncertain,
                  "exif_f35": prior.exif_f35, "exif_trusted": bool(prior.trusted),
                  "profile_f35": [float(x) for x in grid_f35[cidx][okc]],
                  "profile_rel_sse": [float(x) for x in (sse_c[okc] / np.nanmin(sse_c[okc]))]},
        "view_yaw": vyaw, "view_pitch": vpitch, "view_roll": vroll, "off_axis_deg": off_axis,
        "pose_mc_sd": [float(x) for x in mc_sd], "pose_sd_floor": list(POSE_SD_FLOOR), "n_mc": len(angles),
        "pose_sd_band": band, "pose_sd_inflation": list(infl),
        "yaw_is_lower_bound": bool(abs(vyaw) >= OBLIQUE_EXCLUSION_YAW),
        "frontal_measurements_allowed": frontal_allowed, "frontal_exclusion_reasons": excl,
        "lateral": {**lat, "features": lat_feat_json},
        "iris_scale": {"used": iris_used, "validated": False, "correction_factor": iris_obs.get("correction_factor"),
                       "blocked_by": blocked, "gate_reasons": iris_obs.get("reasons", [])},
        "distance_internal": {"est": d_nose, "lo": lo, "hi": hi, "log_sd": log_sd_d},
        "ipd_proxy_px": ipd_proxy(face.landmarks), "mc_fits": mc_fits,
        "conventions": "yaw+ subject turns to own left; pitch+ chin down; roll+ CCW in image (towards subject's "
                       "right shoulder); R maps head(X subj-left, Y down, Z into head) -> OpenCV camera",
    }
    return CameraPose(f_px=float(f_px), f_px_sd=float(f_px_sd), f35=float(f35_med), f35_source=f35_source,
                      cx=cx, cy=cy, yaw=yaw, pitch=pitch, roll=roll, pose_sd=pose_sd, distance_m=distance,
                      perspective_strength=persp, view_class=vclass, reprojection_rmse_px=rmse,
                      R=R, t=t, meta=meta)


def perspective_strength(Xc_mm: np.ndarray, log_sd_d: float) -> dict:
    """Depth-to-distance ratio and predicted nose-vs-face-plane magnification.

    depth_to_distance = (Z_face_plane - Z_nose_tip) / Z_nose_tip, face plane = mean depth of the widest face-oval
    points (234/454, ~bizygomatic). nose_magnification_pct = 100 * (Z_face_plane / Z_alar - 1): how much larger
    nasal width (alar 129/358) appears relative to bizygomatic width compared with an orthographic view.
    lo/hi: 95 % range propagated from the distance uncertainty (face depth held fixed).
    """
    z_nose = float(Xc_mm[NOSE_TIP, 2])
    z_alar = float((Xc_mm[ALAR_R, 2] + Xc_mm[ALAR_L, 2]) / 2.0)
    z_face = float((Xc_mm[OVAL_R, 2] + Xc_mm[OVAL_L, 2]) / 2.0)
    depth = z_face - z_nose
    lo_s, hi_s = float(np.exp(-1.96 * log_sd_d)), float(np.exp(1.96 * log_sd_d))
    r = depth / z_nose
    mag = 100.0 * (z_face / z_alar - 1.0)
    mag_at = lambda s: 100.0 * ((z_alar * s + (z_face - z_alar)) / (z_alar * s) - 1.0)
    return {"depth_to_distance": r, "lo": depth / (z_nose * hi_s), "hi": depth / (z_nose * lo_s),
            "nose_magnification_pct": mag, "nose_magnification_lo": mag_at(hi_s), "nose_magnification_hi": mag_at(lo_s),
            "face_depth_mm": depth}
