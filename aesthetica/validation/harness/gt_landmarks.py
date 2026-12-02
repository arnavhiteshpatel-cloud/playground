"""Ground-truth landmark definition by back-projection of MediaPipe landmarks from canonical near-orthographic views.

Procedure (per identity)
------------------------
1. Render K canonical frontal views: camera 30-100 m away with a long focal length (dolly mode), so the depth range
   of the face (~0.12 m) changes magnification by < 0.4 %; neutral, soft frontal lighting. View 0 is the exact
   reference (dist 50 m, outer-canthal distance 300 px, 1024x1024, yaw=pitch=roll=0); views 1..K-1 are tiny
   perturbations (|yaw|,|pitch|,|roll| <= 1 deg, image size, face size 240-360 px IOD-equivalent, sub-pixel and
   +-20 px framing shifts, light direction/intensity jitter).
2. Run MediaPipe Face Landmarker on every view; cast a ray through each of the 478 landmark pixels and intersect it
   with the mesh (exact Moller-Trumbore) -> surface point (triangle id + barycentric coordinates).
3. Per landmark, the GT surface point P_i is the medoid of the K back-projected samples (a real surface point);
   per-landmark 3D scatter (RMS distance to the medoid, lateral x/y and depth z separately) is the definition
   (in)stability.

CAVEAT: this defines each landmark by *MediaPipe's own semantics in ideal frontal conditions*. It tests consistency
and robustness of landmark placement (and of everything derived from it) under pose/perspective/lighting/degradation;
it does NOT establish anatomical truth. The scan's eyes are CLOSED: eyelid/iris landmarks (and any eye-opening or
iris-diameter measurement) are not valid ground truth.
"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import numpy as np

from .geometry import (GT_DIR, OUT_DIR, ViewGeometry, MeshRaycaster, load_base_mesh, load_identity_vertices,
                       surface_points_from_bary, mesh_to_head, interp_normals, S_MODEL)
from .landmark_sets import regions, NAMED, MIDLINE, N_LM

CANON_DIR = OUT_DIR / "gt_canonical"
DEPTH_AMBIG_MM = 5.0      # sample depth range above which a landmark is flagged depth-ambiguous
FRONT_CLUSTER_MM = 3.0    # front-cluster width used for depth-ambiguous landmarks
SILHOUETTE_COS = 0.30     # |cos(normal, view)| below this in the reference view -> occluding-contour landmark

CANON_LIGHT = {"light": {"az": 0.0, "el": 15.0}, "key_I": 1.8, "amb_I": 0.8, "shadow_radius": 3.0}


def canonical_views(identity: str, n: int, seed: int) -> list[dict]:
    rng = np.random.default_rng(seed)
    views = [{"W": 1024, "H": 1024, "dist": 50.0, "dolly": {"target_px": 300}, "identity": identity, **CANON_LIGHT}]
    sizes = [(1024, 1024), (960, 1280), (768, 1024), (1280, 1280), (900, 1200)]
    for k in range(1, n):
        W, H = sizes[rng.integers(len(sizes))]
        dist = float(rng.uniform(30, 100))
        tpx = float(rng.uniform(240, 360))
        fpx = tpx * dist / 0.096
        shift_px = rng.uniform(-20, 20, 2)
        views.append({
            "W": int(W), "H": int(H), "dist": dist, "dolly": {"target_px": tpx}, "identity": identity,
            "yaw": float(rng.uniform(-1, 1)), "pitch": float(rng.uniform(-1, 1)), "roll": float(rng.uniform(-1, 1)),
            "tx": float(shift_px[0] * dist / fpx), "ty": float(shift_px[1] * dist / fpx),
            "light": {"az": float(rng.uniform(-20, 20)), "el": float(rng.uniform(5, 35))},
            "key_I": float(rng.uniform(1.5, 2.1)), "amb_I": float(rng.uniform(0.6, 1.0)), "shadow_radius": 3.0,
        })
    return views


def backproject(lm_uv: np.ndarray, side: dict, identity: str):
    v, f, _ = load_base_mesh()
    verts = load_identity_vertices(identity)
    vg = ViewGeometry.from_meta(side)
    rc = MeshRaycaster(vg.mesh_to_world(verts), f, vg)
    hit = rc.cast_pixels(lm_uv)
    ok = hit["tri"] >= 0
    bary = np.c_[hit["bu"], hit["bv"]]
    p = np.full((len(lm_uv), 3), np.nan)
    p[ok] = surface_points_from_bary(verts, f, hit["tri"][ok], bary[ok])
    return p, hit["tri"], bary, ok


def medoid(samples: np.ndarray) -> int:
    d = np.linalg.norm(samples[:, None] - samples[None], axis=2)
    return int(np.argmin(d.sum(1)))


def define_identity(identity: str, n_views: int = 24, seed: int = 1234, renderer=None, mp=None, verbose=True) -> dict:
    from .render import Renderer
    from .mp_runner import MPLandmarker, read_rgb
    own_r = renderer is None; own_mp = mp is None
    renderer = renderer or Renderer().start()
    mp = mp or MPLandmarker(num_faces=1)
    v, f, _ = load_base_mesh()
    verts = load_identity_vertices(identity)
    views = canonical_views(identity, n_views, seed)
    outdir = CANON_DIR / identity
    outdir.mkdir(parents=True, exist_ok=True)
    P = np.full((n_views, N_LM, 3), np.nan); TRI = np.full((n_views, N_LM), -1); BARY = np.zeros((n_views, N_LM, 2))
    det_ok = np.zeros(n_views, bool); lm2d_all = []; sides = []
    t0 = time.time()
    for k, view in enumerate(views):
        side = renderer.render(view, outdir / f"canon_{k:02d}.png")
        sides.append(side)
        det = mp.detect(read_rgb(outdir / f"canon_{k:02d}.png"))
        if det["n_faces"] == 0:
            lm2d_all.append(None); continue
        lm = det["faces"][0]["lm"][:, :2]
        lm2d_all.append(lm)
        p, tri, bary, ok = backproject(lm, side, identity)
        P[k] = p; TRI[k] = tri; BARY[k] = bary; det_ok[k] = True
    if verbose:
        print(f"[gt] {identity}: {det_ok.sum()}/{n_views} detected, {time.time()-t0:.1f}s")
    good = np.where(det_ok)[0]
    Pm = P[good]                                      # mesh units
    out_tri = np.zeros(N_LM, int); out_bary = np.zeros((N_LM, 2)); out_p = np.zeros((N_LM, 3))
    stats = {"rms_mm": np.zeros(N_LM), "lat_rms_mm": np.zeros(N_LM), "depth_rms_mm": np.zeros(N_LM),
             "max_mm": np.zeros(N_LM), "n_hit": np.zeros(N_LM, int)}
    ambiguous = np.zeros(N_LM, bool); front_frac = np.ones(N_LM)
    for i in range(N_LM):
        s = Pm[:, i]; okk = np.isfinite(s[:, 0])
        s = s[okk]; idx = good[okk]
        stats["n_hit"][i] = len(s)
        if len(s) == 0:
            out_tri[i] = -1; continue
        z_mm = s[:, 2] * S_MODEL * 1000
        cand = np.arange(len(s))
        if z_mm.max() - z_mm.min() > DEPTH_AMBIG_MM:
            # bimodal depth (ray grazes an occluding contour or enters the closed-mouth seam): use the front-most
            # surface cluster (jaw surface rather than neck behind it; lip surface rather than mouth interior)
            ambiguous[i] = True
            cand = np.where(z_mm >= z_mm.max() - FRONT_CLUSTER_MM)[0]
            if len(cand) < 3:
                cand = np.argsort(-z_mm)[:3]
            front_frac[i] = len(cand) / len(s)
        m = cand[medoid(s[cand])]
        out_tri[i] = TRI[idx[m], i]; out_bary[i] = BARY[idx[m], i]; out_p[i] = s[m]
        dd = (s - s[m]) * S_MODEL * 1000
        stats["rms_mm"][i] = np.sqrt((dd ** 2).sum(1).mean())
        stats["lat_rms_mm"][i] = np.sqrt((dd[:, :2] ** 2).sum(1).mean())
        stats["depth_rms_mm"][i] = np.sqrt((dd[:, 2] ** 2).mean())
        stats["max_mm"][i] = np.linalg.norm(dd, axis=1).max()
    p_head = mesh_to_head(out_p)
    normals_mesh = interp_normals(verts, f, np.maximum(out_tri, 0), out_bary)
    # 2D reprojection scatter in the reference view (px), normalised by the reference outer-canthal distance
    vg0 = ViewGeometry.from_meta(sides[0])
    uv_def, _ = vg0.project_mesh(out_p)
    scat2d = []
    for k in good:
        vgk = ViewGeometry.from_meta(sides[k])
        # project sample k's back-projected points into the *reference* view
        uvk, _ = vg0.project_mesh(P[k])
        scat2d.append(np.linalg.norm(uvk - uv_def, axis=1))
    scat2d = np.array(scat2d)
    iod_px = np.linalg.norm(uv_def[NAMED["exocanthion_r"]] - uv_def[NAMED["exocanthion_l"]])
    nw0 = normals_mesh @ vg0.M_head[:3, :3].T; nw0 /= np.linalg.norm(nw0, axis=1, keepdims=True)
    pw0 = vg0.mesh_to_world(out_p); dv = pw0 - vg0.cam_center; dv /= np.linalg.norm(dv, axis=1, keepdims=True)
    ref_cos = -np.einsum("ij,ij->i", nw0, dv)
    silhouette = ref_cos < SILHOUETTE_COS
    res = {
        "identity": identity, "n_views": n_views, "n_detected": int(det_ok.sum()), "seed": seed,
        "tri": out_tri, "bary": out_bary, "p_mesh": out_p, "p_head_m": p_head, "normal_mesh": normals_mesh,
        "samples_mesh": P, "det_ok": det_ok, "stats": stats, "scatter2d_px_ref": scat2d, "ref_iod_px": iod_px,
        "depth_ambiguous": ambiguous, "front_fraction": front_frac, "ref_facing_cos": ref_cos, "silhouette": silhouette,
        "views": views,
    }
    if own_r:
        renderer.close()
    if own_mp:
        mp.close()
    return res


def stable_core_mask(res: dict) -> np.ndarray:
    """Landmarks usable as GT for 2D/3D error statistics: well-defined (3D RMS scatter < 1.5 mm), not
    depth-ambiguous, not on an occluding contour in the frontal view, and not eyelid/iris points (eyes are closed)."""
    reg = regions()
    bad = set(reg["eyes"]) | set(reg["iris"])
    m = (res["stats"]["rms_mm"] < 1.5) & ~res["depth_ambiguous"] & ~res["silhouette"]
    m[list(bad)] = False
    return m


def save_definition(res: dict, out: Path | None = None) -> Path:
    GT_DIR.mkdir(parents=True, exist_ok=True)
    out = out or GT_DIR / f"{res['identity']}_landmarks.npz"
    np.savez_compressed(out, tri=res["tri"], bary=res["bary"], p_mesh=res["p_mesh"], p_head_m=res["p_head_m"],
                        normal_mesh=res["normal_mesh"], rms_mm=res["stats"]["rms_mm"],
                        lat_rms_mm=res["stats"]["lat_rms_mm"], depth_rms_mm=res["stats"]["depth_rms_mm"],
                        max_mm=res["stats"]["max_mm"], n_hit=res["stats"]["n_hit"],
                        samples_mesh=res["samples_mesh"].astype(np.float32), det_ok=res["det_ok"],
                        depth_ambiguous=res["depth_ambiguous"], front_fraction=res["front_fraction"],
                        ref_facing_cos=res["ref_facing_cos"], silhouette=res["silhouette"],
                        stable_core=stable_core_mask(res))
    return out


def load_definition(identity: str = "base", kind: str = "mp") -> dict:
    """kind='mp': per-identity canonical MediaPipe back-projection (primary GT);
    kind='transported': base definition carried by barycentric coordinates onto the deformed mesh."""
    if kind == "transported":
        base = dict(np.load(GT_DIR / "base_landmarks.npz"))
        v, f, _ = load_base_mesh()
        verts = load_identity_vertices(identity)
        p = surface_points_from_bary(verts, f, base["tri"], base["bary"])
        return {"tri": base["tri"], "bary": base["bary"], "p_mesh": p, "p_head_m": mesh_to_head(p),
                "normal_mesh": interp_normals(verts, f, base["tri"], base["bary"])}
    return dict(np.load(GT_DIR / f"{identity}_landmarks.npz"))


def gt_for_view(side: dict, gtdef: dict, identity: str | None = None) -> dict:
    """Exact GT 2D landmarks + visibility for a render described by its sidecar."""
    v, f, _ = load_base_mesh()
    identity = identity or side["head"]["identity"] or "base"
    verts = load_identity_vertices(identity)
    vg = ViewGeometry.from_meta(side)
    p_world = vg.mesh_to_world(gtdef["p_mesh"])
    n_world = gtdef["normal_mesh"] @ vg.M_head[:3, :3].T
    n_world /= np.linalg.norm(n_world, axis=1, keepdims=True)
    rc = MeshRaycaster(vg.mesh_to_world(verts), f, vg)
    vis = rc.visibility(p_world, n_world)
    p_cam = vg.world_to_cam(p_world)
    gap = np.nan_to_num(vis["occluder_gap_m"], nan=0.0)
    fc = vis["facing_cos"]
    # 3-level visibility: 2 = clearly visible, 1 = ambiguous (grazing |cos|<=0.2 or micro-occlusion 0.5-3 mm,
    # e.g. closed-eyelid crevices), 0 = clearly hidden (occluded by > 3 mm, back-facing cos < -0.2, out of frame)
    vc = np.ones(len(fc), np.int8)
    vc[vis["visible"] & (fc > 0.2) & (gap <= np.maximum(5e-4, 2e-4 * np.linalg.norm(p_cam, axis=1)))] = 2
    vc[(gap > 3e-3) | (fc < -0.2) | ~vis["in_frame"]] = 0
    return {"uv": vis["uv"], "depth_m": vis["depth"], "visible": vis["visible"], "unoccluded": vis["unoccluded"],
            "in_frame": vis["in_frame"], "facing_cos": fc, "occluder_gap_m": gap, "vis_class": vc, "p_cam_m": p_cam}


def stability_report(res: dict) -> dict:
    st = res["stats"]; reg = regions()
    rep = {"identity": res["identity"], "n_views": res["n_views"], "n_detected": res["n_detected"],
           "ref_outer_canthal_px": float(res["ref_iod_px"])}
    def summ(idx):
        idx = np.asarray(idx)
        return {"rms_mm_median": float(np.median(st["rms_mm"][idx])), "rms_mm_p90": float(np.percentile(st["rms_mm"][idx], 90)),
                "rms_mm_max": float(st["rms_mm"][idx].max()),
                "lateral_rms_mm_median": float(np.median(st["lat_rms_mm"][idx])),
                "depth_rms_mm_median": float(np.median(st["depth_rms_mm"][idx])),
                "scatter2d_ref_px_median": float(np.nanmedian(res["scatter2d_px_ref"][:, idx])),
                "scatter2d_ref_pct_iod_median": float(100 * np.nanmedian(res["scatter2d_px_ref"][:, idx]) / res["ref_iod_px"])}
    rep["all_478"] = summ(range(N_LM))
    rep["regions"] = {k: summ(v) for k, v in reg.items()}
    worst = np.argsort(-st["rms_mm"])[:15]
    rep["worst_landmarks"] = [{"idx": int(i), "rms_mm": float(st["rms_mm"][i]), "lat_rms_mm": float(st["lat_rms_mm"][i]),
                               "depth_rms_mm": float(st["depth_rms_mm"][i])} for i in worst]
    rep["named"] = {k: {"idx": i, "rms_mm": float(st["rms_mm"][i]), "lat_rms_mm": float(st["lat_rms_mm"][i]),
                        "depth_rms_mm": float(st["depth_rms_mm"][i])} for k, i in NAMED.items()}
    rep["n_missed_any"] = int((st["n_hit"] < res["n_detected"]).sum())
    core = stable_core_mask(res)
    rep["stable_core"] = {"n": int(core.sum()), **summ(np.where(core)[0])}
    rep["depth_ambiguous_idx"] = np.where(res["depth_ambiguous"])[0].tolist()
    rep["silhouette_idx"] = np.where(res["silhouette"])[0].tolist()
    rep["stats_after_front_cluster_note"] = ("rms_mm is measured around the chosen GT point over ALL samples, so "
                                             "depth-ambiguous landmarks keep a large rms (bimodal samples)")
    return rep


def symmetry_check(p_head: np.ndarray) -> dict:
    """Mirror-pair matching of the GT (frontal) landmarks; estimate the symmetry plane orientation of the scan."""
    from scipy.optimize import linear_sum_assignment
    q = p_head[:468].copy(); qm = q * np.array([-1, 1, 1])
    C = np.linalg.norm(q[:, None] - qm[None], axis=2)
    r, c = linear_sum_assignment(C)
    perm = c
    # fit plane: midpoints of pairs lie on plane, pair vectors parallel to its normal
    pairs = [(i, perm[i]) for i in range(468) if perm[i] > i]
    vecs = np.array([q[j] - q[i] for i, j in pairs])
    vecs *= np.sign(vecs[:, 0:1])
    n = vecs.sum(0); n /= np.linalg.norm(n)
    mids = np.array([(q[i] + q[j]) / 2 for i, j in pairs])
    d = float(np.median(mids @ n))
    yaw = float(np.degrees(np.arctan2(n[2], n[0])))      # rotation of plane normal about y
    roll = float(np.degrees(np.arctan2(n[1], n[0])))     # about z
    resid = np.abs(mids @ n - d) * 1000
    known = [(33, 263), (133, 362), (61, 291), (234, 454), (172, 397), (58, 288), (64, 294), (129, 358), (70, 300),
             (105, 334), (107, 336), (136, 365), (148, 377), (149, 378), (150, 379), (176, 400)]
    agree = sum(int(perm[a] == b) for a, b in known)
    return {"plane_normal": n.tolist(), "plane_offset_m": d, "normal_yaw_deg": yaw, "normal_roll_deg": roll,
            "midpoint_residual_mm_median": float(np.median(resid)), "midpoint_residual_mm_p90": float(np.percentile(resid, 90)),
            "known_pairs_recovered": f"{agree}/{len(known)}", "mirror_perm": perm.tolist()}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--identity", default="base")
    ap.add_argument("--n", type=int, default=24)
    ap.add_argument("--seed", type=int, default=1234)
    a = ap.parse_args(argv)
    res = define_identity(a.identity, a.n, a.seed)
    path = save_definition(res)
    rep = stability_report(res)
    rep["symmetry"] = {k: v for k, v in symmetry_check(res["p_head_m"]).items() if k != "mirror_perm"}
    p = res["p_head_m"]
    rep["anthropometry_mm"] = {
        "outer_canthal": float(1000 * np.linalg.norm(p[33] - p[263])),
        "inner_canthal": float(1000 * np.linalg.norm(p[133] - p[362])),
        "bizygomatic_234_454": float(1000 * np.linalg.norm(p[234] - p[454])),
        "mouth_width": float(1000 * np.linalg.norm(p[61] - p[291])),
        "alar_64_294": float(1000 * np.linalg.norm(p[64] - p[294])),
        "face_height_10_152": float(1000 * np.linalg.norm(p[10] - p[152])),
        "nasion168_menton152": float(1000 * np.linalg.norm(p[168] - p[152])),
    }
    out = GT_DIR / f"{a.identity}_stability.json"
    out.write_text(json.dumps(rep, indent=1))
    print(json.dumps({k: rep[k] for k in ("identity", "n_detected", "all_478", "anthropometry_mm")}, indent=1))
    print("symmetry", rep["symmetry"])
    print("saved", path)


if __name__ == "__main__":
    main()
