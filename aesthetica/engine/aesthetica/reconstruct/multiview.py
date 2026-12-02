"""Multi-view refinement of the 478 face landmarks in 3D: joint bundle adjustment over per-view head pose, shared
focal length per camera and the 3D shape, regularised by a statistical shape prior.

Model
-----
Unknowns: shape X (478 x 3, engine head frame, mm), per view v a rotation (Rodrigues vector) and translation
(head -> OpenCV camera), per camera group g a log focal length (video frames from one clip share a group; each
photo is its own group). Pinhole projection with principal point at the image centre (as geometry.pose).

Energy (weighted least squares, Levenberg-Marquardt, Huber-IRLS on the image residuals):
  * reprojection  sum_v,i  a_vi |pi_v(X_i) - u_vi|^2 / s_vi^2,
        s_vi^2 = TTA variance of landmark i in view v + (SIGMA_MODEL * IOD_v)^2 (detector error floor, as in
        geometry.pose.fit_weights); a_vi = clip((visibility_vi - 0.3) / 0.4, 0, 1) so self-occluded (hallucinated)
        points carry no weight; face-oval (silhouette) points x ``CONTOUR_WEIGHT`` because the surface point they
        label moves with the viewpoint;
  * shape prior   |X_i - s0 C_i|^2 / SIGMA_SHAPE^2   (C = MediaPipe canonical face, s0 = scale);
  * smoothness    |Lap(X - s0 C)_i|^2 / SIGMA_LAP^2  (graph Laplacian of the tessellation: deformations from the
                  average face are smooth - this is what fills in unobserved regions);
  * focal prior   (log f_g - log f0_g)^2 / sd_g^2    (from EXIF or the geometry module's focal posterior);
  * scale gauge   (IPD(X) - IPD_target)^2 / (0.05 mm)^2: monocular views fix shape only up to scale; the scale is
                  set from the iris (when the geometry module's iris gate passed) or an average eye spacing
                  (63.0 mm between palpebral-fissure centres, the canonical model).
The rotation gauge is held by the shape prior; the result is re-expressed in a frontal frame by a rigid
alignment to the canonical face on the rigid landmark set.

Outputs: X, per-vertex 3x3 posterior covariance (Gauss-Newton approximation, inflated by the residual variance
factor when > 1; a lower bound - it ignores model error), refined poses/focals, per-vertex observation counts and
maximal angular baseline (for observed vs inferred flags), diagnostics.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Optional

import cv2
import numpy as np
import scipy.linalg
import scipy.sparse as sp
import scipy.sparse.linalg as spla

from ..geometry.pose import euler_from_R
from ..geometry.shape import _EYES, _LIPS, RIGID_IDS, canonical_shape, ipd_proxy, umeyama
from .mesh import FACE_OVAL, edges_468, vertex_flags

N = 478
N_MESH = 468
SIGMA_MODEL = 0.015          # detector error floor, fraction of outer-canthal distance (geometry.pose.MODEL_SIGMA_IOD)
SIGMA_SHAPE = 8.0            # mm, prior SD of the deviation from the (scaled) canonical face per coordinate
SIGMA_SHAPE_IRIS = 4.0
SIGMA_LAP = 1.5              # mm, prior SD of the Laplacian of the deviation (smoothness)
CONTOUR_WEIGHT = 0.25
HUBER_K = 3.0                # in units of s_vi
CANONICAL_IPD_MM = 63.0
EPS_SCALE_MM = 0.05
OBLIQUE_DEG = 15.0
SLIDING_WEIGHT = 1.0         # weight of lip / eyelid landmarks in oblique views (their semantics slide with view)
SLIDING_IDS = tuple(sorted(set(_LIPS) | set(_EYES)))


@dataclass
class ViewObs:
    input_id: str
    uv: np.ndarray                   # (478,2) px
    sd: Optional[np.ndarray]         # (478,2) px TTA SD (NaN/None allowed)
    vis: np.ndarray                  # (478,) 0..1
    f_px: float
    f_log_sd: float
    cx: float
    cy: float
    R: np.ndarray                    # head -> camera (canonical-size model)
    t: np.ndarray                    # mm at canonical scale
    group: str
    width: int = 0
    height: int = 0
    scale_k: Optional[float] = None  # iris-derived face scale vs canonical (None if the iris gate failed)
    scale_log_sd: Optional[float] = None
    meta: dict = field(default_factory=dict)

    @property
    def iod_px(self) -> float:
        return float(np.linalg.norm(self.uv[33] - self.uv[263]))


def view_from_analysis(input_id: str, img, face, pose, group: Optional[str] = None) -> ViewObs:
    """Build a ViewObs from the per-input analysis (ImageInput, FaceObservation, CameraPose)."""
    foc = (pose.meta or {}).get("focal", {}).get("posterior", {})
    f_log_sd = float(foc.get("log_sd") or (pose.f_px_sd / pose.f_px if pose.f_px else 0.3) or 0.3)
    dist = pose.distance_m or {}
    k = dist.get("scale_factor_vs_canonical")
    method = str(dist.get("method") or "")
    scale_k = float(k) if (k and method.startswith("iris")) else None
    scale_sd = None
    if scale_k is not None:
        iris = dist.get("iris_scale") or {}
        scale_sd = float(iris.get("rel_sd") or 0.08)
    return ViewObs(input_id=input_id, uv=np.asarray(face.landmarks, float)[:, :2].copy(),
                   sd=None if face.landmark_sd is None else np.asarray(face.landmark_sd, float),
                   vis=np.asarray(face.visibility, float), f_px=float(pose.f_px), f_log_sd=max(f_log_sd, 0.02),
                   cx=float(pose.cx), cy=float(pose.cy), R=np.asarray(pose.R, float), t=np.asarray(pose.t, float),
                   group=group or input_id, width=int(getattr(img, "width", 0) or 0),
                   height=int(getattr(img, "height", 0) or 0), scale_k=scale_k, scale_log_sd=scale_sd,
                   meta={"yaw": pose.yaw, "pitch": pose.pitch, "roll": pose.roll, "f35": pose.f35,
                         "f35_source": pose.f35_source})


def _laplacian() -> sp.csr_matrix:
    e = edges_468()
    A = sp.coo_matrix((np.ones(2 * len(e)), (np.r_[e[:, 0], e[:, 1]], np.r_[e[:, 1], e[:, 0]])), shape=(N_MESH, N_MESH)).tocsr()
    deg = np.asarray(A.sum(1)).ravel()
    return (sp.identity(N_MESH, format="csr") - sp.diags(1.0 / np.maximum(deg, 1)) @ A).tocsr()


_LAP = None


def _lap3() -> sp.csr_matrix:
    """Laplacian acting on the flattened (478*3) shape vector (iris rows excluded)."""
    global _LAP
    if _LAP is None:
        L = _laplacian()
        K = sp.kron(L, sp.identity(3, format="csr"), format="csr")            # (1404, 1404)
        _LAP = sp.hstack([K, sp.csr_matrix((3 * N_MESH, 3 * (N - N_MESH)))], format="csr")
    return _LAP


def _obs_weights(v: ViewObs, contour_weight: float, sliding_weight: float = 1.0) -> tuple[np.ndarray, np.ndarray]:
    """(sqrt-weight / sigma) per landmark and the visibility weight a_vi."""
    a = np.clip((np.nan_to_num(v.vis, nan=0.0) - 0.3) / 0.4, 0.0, 1.0)
    a[list(FACE_OVAL)] *= contour_weight
    yaw = v.meta.get("yaw")
    if sliding_weight != 1.0 and yaw is not None and abs(yaw) > OBLIQUE_DEG:
        a[list(SLIDING_IDS)] *= sliding_weight
    iod = max(v.iod_px, 1e-6)
    var = np.full(N, (SIGMA_MODEL * iod) ** 2)
    if v.sd is not None:
        s = np.asarray(v.sd, float)
        tv = np.nan_to_num((s ** 2).sum(1) / 2.0, nan=0.0)
        var = var + tv
    ok = np.isfinite(v.uv).all(1)
    a[~ok] = 0.0
    return np.sqrt(a / var), a


def refine(views: list[ViewObs], *, ipd_target_mm: Optional[float] = None, refine_focal: bool = True,
           sigma_shape: float = SIGMA_SHAPE, sigma_lap: float = SIGMA_LAP, contour_weight: float = CONTOUR_WEIGHT,
           sliding_weight: float = SLIDING_WEIGHT,
           max_iter: int = 60, huber_k: float = HUBER_K, cancel=None) -> dict:
    """Joint refinement of shape, poses and focal lengths from >= 1 views. See module docstring."""
    t_start = time.perf_counter()
    if not views:
        raise ValueError("no views")
    V = len(views)
    groups = sorted({v.group for v in views})
    gidx = {g: k for k, g in enumerate(groups)}
    G = len(groups)
    # ---- scale
    ks = [(v.scale_k, v.scale_log_sd) for v in views if v.scale_k]
    if ipd_target_mm is not None:
        ipd_t, scale_source = float(ipd_target_mm), "given"
    elif ks:
        w = np.array([1.0 / max(s, 0.02) ** 2 for _, s in ks])
        lk = float(np.sum(w * np.log([k for k, _ in ks])) / w.sum())
        ipd_t = CANONICAL_IPD_MM * float(np.exp(lk))
        scale_source = f"iris diameter (HVID prior 11.7 mm; {len(ks)} view(s))"
    else:
        ipd_t = CANONICAL_IPD_MM
        scale_source = "assumed average eye spacing (63.0 mm between palpebral-fissure centres)"
    C = canonical_shape()
    s0 = ipd_t / ipd_proxy(C)
    C0 = s0 * C
    nX = 3 * N
    n = nX + 6 * V + G
    # ---- initial parameters
    x0 = np.zeros(n)
    x0[:nX] = C0.ravel()
    f0 = np.zeros(G)
    fsd = np.zeros(G)
    for g in groups:
        fs = [v.f_px for v in views if v.group == g]
        sds = [v.f_log_sd for v in views if v.group == g]
        f0[gidx[g]] = float(np.exp(np.mean(np.log(fs))))
        fsd[gidx[g]] = float(np.min(sds))
    for j, v in enumerate(views):
        rv, _ = cv2.Rodrigues(np.asarray(v.R, float))
        # the per-view fit used the canonical (scale 1) model at that view's focal; rescale t to s0 and to f0
        fv = f0[gidx[v.group]]
        x0[nX + 6 * j: nX + 6 * j + 3] = rv.ravel()
        x0[nX + 6 * j + 3: nX + 6 * j + 6] = np.asarray(v.t, float) * s0 * (fv / v.f_px)
    x0[nX + 6 * V:] = np.log(f0)
    # ---- observation tables
    sw0, avis = [], []
    for v in views:
        s, a = _obs_weights(v, contour_weight, sliding_weight)
        sw0.append(s)
        avis.append(a)
    sw0 = np.stack(sw0)                     # (V,478)
    obs = [np.where(sw0[j] > 0)[0] for j in range(V)]
    m_rep = int(sum(2 * len(o) for o in obs))
    prior_sd = np.full(nX, sigma_shape)
    prior_sd[3 * N_MESH:] = SIGMA_SHAPE_IRIS
    Lap = _lap3() / sigma_lap
    m = m_rep + nX + Lap.shape[0] + G + 1
    rep_off = np.cumsum([0] + [2 * len(o) for o in obs])
    huber_w = [np.ones(len(o)) for o in obs]
    ipd_rows = (33, 133, 362, 263)

    def unpack(x):
        X = x[:nX].reshape(N, 3)
        return X, x[nX:nX + 6 * V].reshape(V, 6), x[nX + 6 * V:]

    def residuals(x, with_jac: bool):
        X, P, lf = unpack(x)
        r = np.empty(m)
        rows, cols, vals = [], [], []
        for j, v in enumerate(views):
            I = obs[j]
            if len(I) == 0:
                continue
            R, dR = cv2.Rodrigues(P[j, :3])
            t = P[j, 3:]
            g = gidx[v.group]
            f = float(np.exp(lf[g]))
            pc = X[I] @ R.T + t
            z = np.maximum(pc[:, 2], 1e-6)
            px = f * pc[:, 0] / z + v.cx
            py = f * pc[:, 1] / z + v.cy
            w = sw0[j, I] * np.sqrt(huber_w[j])
            res = np.stack([px - v.uv[I, 0], py - v.uv[I, 1]], 1) * w[:, None]
            r[rep_off[j]:rep_off[j + 1]] = res.ravel()
            if not with_jac:
                continue
            k = len(I)
            Jp = np.zeros((k, 2, 3))
            Jp[:, 0, 0] = f / z
            Jp[:, 0, 2] = -f * pc[:, 0] / z ** 2
            Jp[:, 1, 1] = f / z
            Jp[:, 1, 2] = -f * pc[:, 1] / z ** 2
            Jp *= w[:, None, None]
            rr = rep_off[j] + 2 * np.arange(k)
            rowidx = np.stack([rr, rr + 1], 1)                       # (k,2)
            # d/dX
            dX = Jp @ R                                              # (k,2,3)
            cX = 3 * I[:, None] + np.arange(3)[None, :]              # (k,3)
            rows.append(np.repeat(rowidx[:, :, None], 3, 2).ravel())
            cols.append(np.repeat(cX[:, None, :], 2, 1).ravel())
            vals.append(dX.ravel())
            # d/drvec
            dRk = dR.reshape(3, 3, 3)                                # dR/drv_k (row-major 3x3)
            drv = np.stack([Jp @ (X[I] @ dRk[q].T)[:, :, None] for q in range(3)], 2)[..., 0]  # (k,2,3)
            crv = nX + 6 * j + np.arange(3)
            rows.append(np.repeat(rowidx[:, :, None], 3, 2).ravel())
            cols.append(np.tile(crv, 2 * k))
            vals.append(drv.ravel())
            # d/dt
            ct = nX + 6 * j + 3 + np.arange(3)
            rows.append(np.repeat(rowidx[:, :, None], 3, 2).ravel())
            cols.append(np.tile(ct, 2 * k))
            vals.append(Jp.ravel())
            # d/dlogf
            if refine_focal:
                dlf = np.stack([f * pc[:, 0] / z, f * pc[:, 1] / z], 1) * w[:, None]
                rows.append(rowidx.ravel())
                cols.append(np.full(2 * k, nX + 6 * V + g))
                vals.append(dlf.ravel())
        o = m_rep
        d = (X - C0).ravel()
        r[o:o + nX] = d / prior_sd
        if with_jac:
            rows.append(o + np.arange(nX))
            cols.append(np.arange(nX))
            vals.append(1.0 / prior_sd)
        o += nX
        r[o:o + Lap.shape[0]] = Lap @ d
        if with_jac:
            Lc = Lap.tocoo()
            rows.append(o + Lc.row)
            cols.append(Lc.col)
            vals.append(Lc.data)
        o += Lap.shape[0]
        r[o:o + G] = (lf - np.log(f0)) / fsd
        if with_jac:
            rows.append(o + np.arange(G))
            cols.append(nX + 6 * V + np.arange(G))
            vals.append(1.0 / fsd)
        o += G
        a_ = (X[33] + X[133]) / 2.0
        b_ = (X[362] + X[263]) / 2.0
        dd = b_ - a_
        ipd = float(np.linalg.norm(dd))
        r[o] = (ipd - ipd_t) / EPS_SCALE_MM
        if with_jac:
            u = dd / max(ipd, 1e-9) / EPS_SCALE_MM
            for idx, sgn in zip(ipd_rows, (-0.5, -0.5, 0.5, 0.5)):
                rows.append(np.full(3, o))
                cols.append(3 * idx + np.arange(3))
                vals.append(sgn * u)
        if not with_jac:
            return r, None
        J = sp.coo_matrix((np.concatenate(vals), (np.concatenate(rows), np.concatenate(cols))), shape=(m, n)).tocsr()
        return r, J

    def update_huber(x):
        X, P, lf = unpack(x)
        for j, v in enumerate(views):
            I = obs[j]
            if len(I) == 0:
                continue
            R, _ = cv2.Rodrigues(P[j, :3])
            pc = X[I] @ R.T + P[j, 3:]
            f = float(np.exp(lf[gidx[v.group]]))
            e = np.hypot(f * pc[:, 0] / pc[:, 2] + v.cx - v.uv[I, 0], f * pc[:, 1] / pc[:, 2] + v.cy - v.uv[I, 1])
            e = e * sw0[j, I]
            huber_w[j] = np.where(e <= huber_k, 1.0, huber_k / np.maximum(e, 1e-12))

    fixed = np.zeros(n, bool)
    if not refine_focal:
        fixed[nX + 6 * V:] = True
    keep = np.where(~fixed)[0]
    S_idx = keep[keep < nX]
    P_idx = keep[keep >= nX]

    def blocks(J, r):
        """Normal equations split into the sparse shape block and the small dense pose/focal block."""
        Js, Jp = J[:, S_idx], J[:, P_idx]
        Ass = (Js.T @ Js).tocsc()
        Asp = (Js.T @ Jp).toarray()
        App = (Jp.T @ Jp).toarray()
        return Ass, Asp, App, Js.T @ r, Jp.T @ r

    def schur_step(Ass, Asp, App, gs, gp, lam):
        dS = Ass.diagonal()
        lu = spla.splu((Ass + sp.diags(lam * (dS + 1e-9))).tocsc(), permc_spec="MMD_ATA")
        Appd = App + np.diag(lam * (np.diag(App) + 1e-9))
        Y = lu.solve(Asp) if Asp.shape[1] else np.zeros((len(gs), 0))
        Sm = Appd - Asp.T @ Y
        rhs = -gp + Asp.T @ lu.solve(gs)
        dp = np.linalg.solve(Sm, rhs) if len(gp) else np.zeros(0)
        ds = lu.solve(-gs - Asp @ dp)
        return ds, dp, lu, Y, Sm

    x = x0.copy()
    update_huber(x)
    r, J = residuals(x, True)
    cost0 = cost = float(r @ r)
    lam = 1e-3
    it_done = 0
    status = "max_iter"
    rel = 1.0
    for it in range(max_iter):
        if cancel is not None and cancel():
            status = "cancelled"
            break
        Ass, Asp, App, gs, gp = blocks(J, r)
        accepted = False
        while lam < 1e10:
            try:
                ds, dp, *_ = schur_step(Ass, Asp, App, gs, gp, lam)
            except (RuntimeError, ValueError, np.linalg.LinAlgError):
                lam *= 10
                continue
            dx = np.zeros(n)
            dx[S_idx] = ds
            dx[P_idx] = dp
            xn = x + dx
            rn, _ = residuals(xn, False)
            cn = float(rn @ rn)
            if np.isfinite(cn) and cn < cost:
                rel = (cost - cn) / max(cost, 1e-12)
                x, cost = xn, cn
                lam = max(lam / 3.0, 1e-9)
                accepted = True
                break
            lam *= 5.0
        it_done = it + 1
        if not accepted:
            status = "converged (no improving step)"
            break
        update_huber(x)
        r, J = residuals(x, True)
        cost = float(r @ r)
        if rel < 1e-5 or np.max(np.abs(dx)) < 1e-4:
            status = "converged"
            break
    # ---- posterior covariance (Gauss-Newton). Shape marginal = (Ass - Asp App^-1 Aps)^-1; only its 3x3 diagonal
    # blocks are needed: diag-blocks of Ass^-1 (sparse solves) + Woodbury correction  Y Sm^-1 Y^T.
    dof = max(m - n, 1)
    s2 = max(1.0, cost / dof)
    covX = np.full((nX, nX), np.nan)
    f_var = np.full(G, np.nan)
    try:
        Ass, Asp, App, gs, gp = blocks(J, r)
        _, _, lu, Y, Sm = schur_step(Ass, Asp, App, gs, gp, 1e-9)
        # dense inverse of the shape block once (SuperLU solves with ~1400 right-hand sides are far slower)
        Ainv = scipy.linalg.inv(Ass.toarray(), check_finite=False)
        Sinv = np.linalg.inv(Sm) if Sm.size else np.zeros((0, 0))
        full = Ainv + Y @ Sinv @ Y.T
        covX[np.ix_(S_idx, S_idx)] = 0.5 * (full + full.T) * s2
        if refine_focal and Sm.size:
            fpos = [list(P_idx).index(nX + 6 * V + k) for k in range(G)]
            f_var = np.array([Sinv[q, q] for q in fpos]) * s2
    except (RuntimeError, ValueError, np.linalg.LinAlgError):
        pass
    cov = None
    X, P, lf = unpack(x)
    # ---- re-express in a frontal frame: rigid alignment of X to C0 on the rigid set
    _, Ra, ta = umeyama(X[RIGID_IDS], C0[RIGID_IDS], with_scale=False)
    Xf = X @ Ra.T + ta
    cov_v = np.stack([Ra @ covX[3 * i:3 * i + 3, 3 * i:3 * i + 3] @ Ra.T for i in range(N)])
    # ---- per-view diagnostics, observation counts and angular baselines
    per_view = []
    seen_raw = np.stack([(np.clip((np.nan_to_num(v.vis, nan=0) - 0.3) / 0.4, 0, 1) >= 0.5) & np.isfinite(v.uv).all(1)
                         for v in views])                            # (V,478) visible in view v
    rays = np.zeros((V, N, 3))
    for j, v in enumerate(views):
        R, _ = cv2.Rodrigues(P[j, :3])
        t = P[j, 3:]
        Rh = R @ Ra.T                     # aligned head -> camera
        th = t - Rh @ ta
        f = float(np.exp(lf[gidx[v.group]]))
        pc = Xf @ Rh.T + th
        proj = np.stack([f * pc[:, 0] / pc[:, 2] + v.cx, f * pc[:, 1] / pc[:, 2] + v.cy], 1)
        vis = seen_raw[j]
        err = np.linalg.norm(proj - v.uv, axis=1)
        cam_c = -Rh.T @ th               # camera centre in the aligned head frame
        d = cam_c[None, :] - Xf
        rays[j] = d / np.linalg.norm(d, axis=1, keepdims=True)
        yaw, pitch, roll = euler_from_R(Rh)
        per_view.append({"input_id": v.input_id, "group": v.group, "yaw": yaw, "pitch": pitch, "roll": roll,
                         "f_px": f, "init_yaw": v.meta.get("yaw"), "init_pitch": v.meta.get("pitch"),
                         "reproj_rmse_px": float(np.sqrt(np.mean(err[vis] ** 2))) if vis.any() else None,
                         "reproj_rmse_pct_iod": (float(100 * np.sqrt(np.mean(err[vis] ** 2)) / max(v.iod_px, 1e-9))
                                                 if vis.any() else None),
                         "n_visible": int(vis.sum()), "R": Rh, "t": th})
    n_obs = seen_raw.sum(0)
    max_base = np.zeros(N)
    for i in range(N):
        js = np.where(seen_raw[:, i])[0]
        if len(js) >= 2:
            D = np.clip(rays[js, i] @ rays[js, i].T, -1, 1)
            max_base[i] = float(np.degrees(np.arccos(D.min())))
    flags = vertex_flags(n_obs, max_base)
    focal = []
    for g in groups:
        k = gidx[g]
        vv = [v for v in views if v.group == g][0]
        diag = float(np.hypot(vv.width, vv.height)) if vv.width else None
        fpx = float(np.exp(lf[k]))
        sdl = float(np.sqrt(max(f_var[k], 0.0))) if (refine_focal and np.isfinite(f_var[k])) else 0.0
        focal.append({"group": g, "f_px": fpx, "f_px_init": float(f0[k]), "log_sd_prior": float(fsd[k]),
                      "log_sd_post": sdl, "f35": (fpx * 43.2666 / diag) if diag else None})
    return {
        "X": Xf, "cov": cov_v, "vertex_sd_mm": np.sqrt(np.clip(np.trace(cov_v, axis1=1, axis2=2), 0, None)),
        "depth_sd_mm": np.sqrt(np.clip(cov_v[:, 2, 2], 0, None)), "flags": flags, "n_obs": n_obs,
        "max_baseline_deg": max_base, "views": per_view, "focal": focal, "scale_source": scale_source,
        "ipd_target_mm": ipd_t, "cov_full_X": None,
        "diagnostics": {"iterations": it_done, "status": status, "cost_initial": cost0, "cost_final": cost,
                        "residual_variance_factor": s2, "n_params": n, "n_residuals": m, "seconds":
                        round(time.perf_counter() - t_start, 3), "n_views": V, "n_camera_groups": G,
                        "refine_focal": refine_focal, "sigma_shape_mm": sigma_shape, "sigma_lap_mm": sigma_lap},
        "_covX": covX, "_Ra": Ra,
    }


def sample_shapes(res: dict, k: int = 32, seed: int = 0) -> np.ndarray:
    """Monte Carlo shapes (k,478,3) from the posterior covariance (aligned frame)."""
    covX = res["_covX"]
    Ra = res["_Ra"]
    nX = 3 * N
    # rotate the full covariance into the aligned frame: block-diag(Ra)
    B = sp.kron(sp.identity(N), sp.csr_matrix(Ra)).toarray()
    Cr = B @ covX @ B.T
    Cr = 0.5 * (Cr + Cr.T) + 1e-9 * np.eye(nX)
    try:
        Lc = np.linalg.cholesky(Cr)
    except np.linalg.LinAlgError:
        w, U = np.linalg.eigh(Cr)
        Lc = U * np.sqrt(np.clip(w, 0, None))
    z = np.random.default_rng(seed).standard_normal((k, nX))
    return res["X"][None] + (z @ Lc.T).reshape(k, N, 3)
