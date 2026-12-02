"""Geometry utilities shared by the validation harness (Team 16).

Conventions
-----------
* Mesh-local coordinates: GLB vertex positions in *model units* (1 unit = 0.05 m, approximate, see README).
* World frame (metres): three.js world. At camYaw=camPitch=0 the camera looks down -z; +x = image right =
  the subject's LEFT side, +y = up, +z = from the face towards the camera.
* Head frame (metres): the pivot group's local frame (origin = head pivot, axes = world axes when yaw=pitch=roll=0).
  GT 3D landmarks are stored in this frame. P_head = S * P_mesh + head_offset.
* Camera frame: OpenCV convention (x right, y down, z forward).
* Pixel coordinates: "corner" convention -- (0,0) is the top-left corner of the top-left pixel and the centre of
  pixel (col,row) is (col+0.5, row+0.5). This matches MediaPipe normalised coords * (W,H). For OpenCV's centre
  convention subtract 0.5.
* Pose angles (deg): yaw + = subject turns to THEIR left (camera sees more of their right cheek; nose moves to
  image right); pitch + = chin down / looking down; roll + = head tilts so that the subject's left side (image
  right) goes up, i.e. counter-clockwise in the image. Euler order YXZ (three.js), R = Ry(yaw) Rx(pitch) Rz(roll)
  in the three.js (y-up) world frame.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np

HARNESS_DIR = Path(__file__).resolve().parent
VALIDATION_ROOT = HARNESS_DIR.parent
ASSETS = HARNESS_DIR / "assets"
GLB_PATH = ASSETS / "LeePerrySmith.glb"
OUT_DIR = VALIDATION_ROOT / "out"
IDENTITY_DIR = OUT_DIR / "identities"
GT_DIR = HARNESS_DIR / "gt"          # small GT definition files (kept in git)

S_MODEL = 0.05
PIVOT_UNITS = np.array([0.0, 1.5, 0.7])
HEAD_OFFSET_M = -PIVOT_UNITS * S_MODEL
DIAG_35MM = 43.2666

FLIP = np.diag([1.0, -1.0, -1.0])     # three.js camera axes -> OpenCV camera axes


def m4(col_major) -> np.ndarray:
    return np.asarray(col_major, dtype=np.float64).reshape(4, 4).T


# ----------------------------------------------------------------------------------------------- mesh

_MESH_CACHE: dict = {}


def load_base_mesh():
    """Return (vertices (N,3) float64 model units, faces (M,3) int64, uv (N,2)) exactly as stored in the GLB."""
    if "base" not in _MESH_CACHE:
        import trimesh
        sc = trimesh.load(str(GLB_PATH), process=False)
        g = list(sc.geometry.values())[0]
        v = np.asarray(g.vertices, dtype=np.float64)
        f = np.asarray(g.faces, dtype=np.int64)
        uv = np.asarray(g.visual.uv, dtype=np.float64) if getattr(g.visual, "uv", None) is not None else None
        _MESH_CACHE["base"] = (v, f, uv)
    return _MESH_CACHE["base"]


def vertex_normals(v: np.ndarray, f: np.ndarray) -> np.ndarray:
    fn = np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]])  # area-weighted
    n = np.zeros_like(v)
    for k in range(3):
        np.add.at(n, f[:, k], fn)
    n /= np.linalg.norm(n, axis=1, keepdims=True) + 1e-20
    return n


def load_identity_vertices(identity: str = "base") -> np.ndarray:
    v, f, _ = load_base_mesh()
    if identity in (None, "", "base"):
        return v
    key = "id:" + identity
    if key not in _MESH_CACHE:
        buf = np.fromfile(IDENTITY_DIR / f"{identity}.bin", dtype=np.float32)
        n = v.size
        _MESH_CACHE[key] = buf[:n].reshape(-1, 3).astype(np.float64)
    return _MESH_CACHE[key]


def mesh_to_head(p_mesh: np.ndarray) -> np.ndarray:
    return p_mesh * S_MODEL + HEAD_OFFSET_M


def head_to_mesh(p_head: np.ndarray) -> np.ndarray:
    return (p_head - HEAD_OFFSET_M) / S_MODEL


# ----------------------------------------------------------------------------------------------- camera

@dataclass
class ViewGeometry:
    """Exact camera + head transform of one render (built from the three.js matrices in the sidecar)."""
    W: int
    H: int
    P: np.ndarray          # three.js projection matrix (4x4)
    V: np.ndarray          # world -> three camera (4x4)
    M_head: np.ndarray     # mesh-local (model units) -> world (4x4)
    M_pivot: np.ndarray    # head frame (m) -> world (4x4)

    @classmethod
    def from_meta(cls, meta: dict) -> "ViewGeometry":
        t = meta.get("three", meta)
        return cls(int(meta["W"]), int(meta["H"]), m4(t["projectionMatrix"]), m4(t["matrixWorldInverse"]),
                   m4(t["headMatrixWorld"]), m4(t["pivotMatrixWorld"]))

    @classmethod
    def from_sidecar(cls, path) -> "ViewGeometry":
        return cls.from_meta(json.loads(Path(path).read_text()))

    # --- derived
    @property
    def K(self) -> np.ndarray:
        P, W, H = self.P, self.W, self.H
        return np.array([[W / 2 * P[0, 0], 0.0, W / 2 * (1 - P[0, 2])],
                         [0.0, H / 2 * P[1, 1], H / 2 * (1 + P[1, 2])],
                         [0.0, 0.0, 1.0]])

    @property
    def R_cv(self) -> np.ndarray:      # world -> OpenCV camera rotation
        return FLIP @ self.V[:3, :3]

    @property
    def t_cv(self) -> np.ndarray:
        return FLIP @ self.V[:3, 3]

    @property
    def cam_center(self) -> np.ndarray:
        return -self.V[:3, :3].T @ self.V[:3, 3]

    @property
    def R_head_cam(self) -> np.ndarray:
        """Rotation of the head frame expressed in the OpenCV camera frame (head -> cam)."""
        return self.R_cv @ self.M_pivot[:3, :3]

    def head_to_world(self, p_head):
        p = np.asarray(p_head, float)
        return p @ self.M_pivot[:3, :3].T + self.M_pivot[:3, 3]

    def mesh_to_world(self, p_mesh):
        p = np.asarray(p_mesh, float)
        return p @ self.M_head[:3, :3].T + self.M_head[:3, 3]

    def world_to_cam(self, p_world):
        return np.asarray(p_world, float) @ self.R_cv.T + self.t_cv

    def project_world(self, p_world) -> tuple[np.ndarray, np.ndarray]:
        """Project world points via the *raw three.js matrices* (clip -> NDC -> corner-convention pixels).
        Returns (uv (N,2), depth_cv (N,))."""
        p = np.asarray(p_world, float)
        ph = np.c_[p, np.ones(len(p))]
        cam = ph @ self.V.T
        clip = cam @ self.P.T
        ndc = clip[:, :3] / clip[:, 3:4]
        u = (ndc[:, 0] + 1) * 0.5 * self.W
        v = (1 - ndc[:, 1]) * 0.5 * self.H
        return np.c_[u, v], -cam[:, 2]

    def project_world_K(self, p_world):
        """Same projection through K,R,t (OpenCV pinhole) -- must agree with project_world to ~1e-9 px."""
        pc = self.world_to_cam(p_world)
        uvw = pc @ self.K.T
        return uvw[:, :2] / uvw[:, 2:3], pc[:, 2]

    def project_head(self, p_head):
        return self.project_world(self.head_to_world(p_head))

    def project_mesh(self, p_mesh):
        return self.project_world(self.mesh_to_world(p_mesh))

    def pixel_rays_world(self, uv: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """Rays (origin, unit dir) in world for corner-convention pixel coords uv (N,2)."""
        uv = np.asarray(uv, float)
        Kinv = np.linalg.inv(self.K)
        d_cam = np.c_[uv, np.ones(len(uv))] @ Kinv.T
        d_world = d_cam @ self.R_cv        # R_cv^T applied to row vectors
        d_world /= np.linalg.norm(d_world, axis=1, keepdims=True)
        o = np.repeat(self.cam_center[None], len(uv), 0)
        return o, d_world


def euler_yxz_from_R(R_threeframe: np.ndarray) -> tuple[float, float, float]:
    """Decompose R = Ry(yaw) Rx(pitch) Rz(roll) (three.js 'YXZ' intrinsic) -> degrees."""
    m = R_threeframe
    pitch = np.arcsin(-np.clip(m[1, 2], -1, 1))
    if abs(m[1, 2]) < 0.9999999:
        yaw = np.arctan2(m[0, 2], m[2, 2])
        roll = np.arctan2(m[1, 0], m[1, 1])
    else:
        yaw = np.arctan2(-m[2, 0], m[0, 0])
        roll = 0.0
    return float(np.degrees(yaw)), float(np.degrees(pitch)), float(np.degrees(roll))


def relative_pose_deg(vg: ViewGeometry) -> dict:
    """Head pose relative to the camera in the harness convention (see module doc).
    Computed in the camera's three.js axes (x right, y up, z towards viewer), so yaw/pitch/roll are what a
    pose estimator should report for this image."""
    R_rel = vg.V[:3, :3] @ vg.M_pivot[:3, :3]
    yaw, pitch, roll = euler_yxz_from_R(R_rel)
    return {"yaw": yaw, "pitch": pitch, "roll": roll, "R_head_in_cam_three": R_rel.tolist()}


# ----------------------------------------------------------------------------------------------- ray casting

def ray_triangle_hits(o: np.ndarray, d: np.ndarray, tri: np.ndarray, pairs_r: np.ndarray, pairs_t: np.ndarray,
                      eps: float = 1e-12):
    """Moller-Trumbore for candidate (ray, triangle) pairs. Returns t, u, v, hit mask (no culling)."""
    v0 = tri[pairs_t, 0]; e1 = tri[pairs_t, 1] - v0; e2 = tri[pairs_t, 2] - v0
    dr = d[pairs_r]; orr = o[pairs_r]
    pv = np.cross(dr, e2)
    det = np.einsum("ij,ij->i", e1, pv)
    ok = np.abs(det) > eps
    inv = np.where(ok, 1.0 / np.where(ok, det, 1.0), 0.0)
    tv = orr - v0
    u = np.einsum("ij,ij->i", tv, pv) * inv
    qv = np.cross(tv, e1)
    v = np.einsum("ij,ij->i", dr, qv) * inv
    t = np.einsum("ij,ij->i", e2, qv) * inv
    tol = 1e-9
    hit = ok & (u >= -tol) & (v >= -tol) & (u + v <= 1 + tol) & (t > 0)
    return t, u, v, hit


class MeshRaycaster:
    """Exact ray casting against a triangle mesh for rays that all start at one camera centre.
    Acceleration: triangles are binned by their 2D bounding box in the image of a given ViewGeometry."""

    def __init__(self, verts_world: np.ndarray, faces: np.ndarray, vg: ViewGeometry, cell: float = 8.0):
        self.vw = verts_world
        self.f = faces
        self.tri = verts_world[faces]                      # (M,3,3)
        uv, depth = vg.project_world(verts_world)
        self.uv = uv
        tuv = uv[faces]                                    # (M,3,2)
        self.lo = tuv.min(1)
        self.hi = tuv.max(1)
        self.vg = vg
        self.cell = cell
        # bin triangles into a grid
        gx0 = np.floor(self.lo[:, 0] / cell).astype(int); gx1 = np.floor(self.hi[:, 0] / cell).astype(int)
        gy0 = np.floor(self.lo[:, 1] / cell).astype(int); gy1 = np.floor(self.hi[:, 1] / cell).astype(int)
        self.bins: dict = {}
        valid = depth[faces].min(1) > 0
        for ti in np.nonzero(valid)[0]:
            for gx in range(gx0[ti], gx1[ti] + 1):
                for gy in range(gy0[ti], gy1[ti] + 1):
                    self.bins.setdefault((gx, gy), []).append(ti)

    def cast_pixels(self, uv: np.ndarray):
        """Cast rays through corner-convention pixel coordinates. Returns dict with per-ray nearest hit:
        t (inf if none), tri index (-1), barycentric (u,v), point world, and all-hits list for occlusion tests."""
        o, d = self.vg.pixel_rays_world(uv)
        return self.cast(o, d, uv)

    def cast(self, o, d, uv_hint):
        n = len(o)
        pr, pt = [], []
        for i, (x, y) in enumerate(uv_hint):
            key = (int(np.floor(x / self.cell)), int(np.floor(y / self.cell)))
            c = self.bins.get(key)
            if c:
                pr.extend([i] * len(c)); pt.extend(c)
        best_t = np.full(n, np.inf); best_tri = np.full(n, -1); best_u = np.zeros(n); best_v = np.zeros(n)
        if pr:
            pr = np.asarray(pr); pt = np.asarray(pt)
            t, u, v, hit = ray_triangle_hits(o, d, self.tri, pr, pt)
            pr, pt, t, u, v = pr[hit], pt[hit], t[hit], u[hit], v[hit]
            order = np.lexsort((t, pr))
            pr, pt, t, u, v = pr[order], pt[order], t[order], u[order], v[order]
            first = np.r_[True, pr[1:] != pr[:-1]]
            best_t[pr[first]] = t[first]; best_tri[pr[first]] = pt[first]
            best_u[pr[first]] = u[first]; best_v[pr[first]] = v[first]
        pts = o + d * np.where(np.isfinite(best_t), best_t, 0)[:, None]
        return {"t": best_t, "tri": best_tri, "bu": best_u, "bv": best_v, "point_world": pts, "o": o, "d": d}

    def visibility(self, p_world: np.ndarray, normals_world: np.ndarray | None = None, rel_tol: float = 2e-4,
                   abs_tol_m: float = 5e-4):
        """GT visibility of surface points: visible iff (a) in front of the camera and inside the image,
        (b) the first mesh hit along the camera ray is not closer than the point by more than tol,
        (c) [if normals given] the surface faces the camera (cos > 0). Returns dict of arrays."""
        uv, depth = self.vg.project_world(p_world)
        o = np.repeat(self.vg.cam_center[None], len(p_world), 0)
        dvec = p_world - o
        dist = np.linalg.norm(dvec, axis=1)
        d = dvec / dist[:, None]
        res = self.cast(o, d, uv)
        tol = np.maximum(abs_tol_m, rel_tol * dist)
        unoccluded = ~(res["t"] < dist - tol)
        inside = (uv[:, 0] >= 0) & (uv[:, 0] < self.vg.W) & (uv[:, 1] >= 0) & (uv[:, 1] < self.vg.H) & (depth > 0)
        facing = np.ones(len(p_world))
        if normals_world is not None:
            facing = -np.einsum("ij,ij->i", normals_world, d)
        vis = unoccluded & inside & (facing > 0)
        return {"visible": vis, "unoccluded": unoccluded, "in_frame": inside, "facing_cos": facing,
                "occluder_gap_m": np.where(np.isfinite(res["t"]), dist - res["t"], np.nan), "uv": uv, "depth": depth}


def surface_points_from_bary(verts: np.ndarray, faces: np.ndarray, tri_idx: np.ndarray, bary_uv: np.ndarray):
    """Barycentric interpolation: p = (1-u-v) v0 + u v1 + v v2 (Moller-Trumbore u,v)."""
    t = verts[faces[tri_idx]]
    u = bary_uv[:, 0:1]; v = bary_uv[:, 1:2]
    return (1 - u - v) * t[:, 0] + u * t[:, 1] + v * t[:, 2]


def face_normals(verts: np.ndarray, faces: np.ndarray) -> np.ndarray:
    n = np.cross(verts[faces[:, 1]] - verts[faces[:, 0]], verts[faces[:, 2]] - verts[faces[:, 0]])
    return n / (np.linalg.norm(n, axis=1, keepdims=True) + 1e-20)


def interp_normals(verts, faces, tri_idx, bary_uv):
    vn = vertex_normals(verts, faces)
    n = surface_points_from_bary(vn, faces, tri_idx, bary_uv)
    return n / (np.linalg.norm(n, axis=1, keepdims=True) + 1e-20)
