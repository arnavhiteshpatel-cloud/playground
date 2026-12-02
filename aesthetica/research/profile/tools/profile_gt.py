"""Ground truth for lateral-view (profile) analysis on the validation head scan (Lee Perry-Smith, CC BY 3.0) and
its DEVELOPMENT-split deformed identities (base, id01, id02, id03). Never used with held-out identities.

* Symmetry plane: fitted to the harness GT landmark pairs (validation.harness.gt_landmarks.symmetry_check).
* Midsagittal section: exact plane/mesh intersection, rasterised at 0.1 mm and traced as the outer boundary (mesh
  holes at the lip seam are bridged by a 0.5 mm closing; the mouth slit is therefore spanned like a silhouette).
* Frankfort horizontal (FH) of the scan: tragion and soft-tissue orbitale picked once by visual inspection on a
  near-orthographic 90 deg render (research/profile/README.md) and stored as (triangle, barycentric) so they are
  transported exactly to the deformed identities. FH is tilted 2.9 deg (anterior end up) relative to the scan's
  native orientation; the picks carry an estimated +-2 deg definitional uncertainty.
* GT landmarks: the ENGINE's operational definitions (aesthetica.profile.landmarks.locate) applied to the exact
  section in the exact FH frame (1 unit = 1 mm). The engine is evaluated on images against these.
* Image GT: 3D landmark points projected with the exact render camera; exact silhouette = union of projected
  triangles rasterised at 8x supersampling.
"""
from __future__ import annotations

import json
import sys
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "engine"))

from validation.harness.geometry import (ViewGeometry, load_base_mesh, load_identity_vertices, mesh_to_head,  # noqa: E402
                                         surface_points_from_bary)
from validation.harness.gt_landmarks import symmetry_check  # noqa: E402
from aesthetica.profile import landmarks as PL  # noqa: E402
from aesthetica.profile import curve as PC  # noqa: E402

DEV_IDENTITIES = ("base", "id01", "id02", "id03")
# picked on validation/out/profile_dev/fh90.png (f35=400 mm, 3 m, yaw 90, 1400x1400) pixels (588.5,756.5) / (1025.5,733.5)
TRAGION_PICK = (12515, (0.31172672, 0.59761289))      # right tragion (camera-side at yaw +90)
ORBITALE_PICK = (15729, (0.03819526, 0.47437442))     # right soft-tissue orbitale (infraorbital rim, lid-cheek junction)
NECK_STOP_Y_M = -0.215                                 # stop the anterior profile above the bust (head frame, y up)
RASTER_MM = 0.1


def _gt_path(identity: str) -> Path:
    return ROOT / "validation" / "harness" / "gt" / f"{identity}_landmarks.npz"


@lru_cache(maxsize=None)
def head_vertices(identity: str) -> np.ndarray:
    return mesh_to_head(load_identity_vertices(identity))


@lru_cache(maxsize=None)
def symmetry_plane(identity: str):
    if identity not in DEV_IDENTITIES:
        raise ValueError("profile GT is restricted to the development identities")
    s = symmetry_check(np.load(_gt_path(identity))["p_head_m"])
    n = np.asarray(s["plane_normal"], float)
    n /= np.linalg.norm(n)
    return n, float(s["plane_offset_m"])


def _pick_point(identity: str, pick) -> np.ndarray:
    _, f, _ = load_base_mesh()
    tri, bary = pick
    return surface_points_from_bary(head_vertices(identity), f, np.array([tri]), np.array([bary]))[0]


def sagittal_basis(identity: str):
    """Origin p0 (on the plane), e_ant (~ +z head), e_down (~ -y head), plane normal n, FH angle phi (rad).
    2D native coords: a = (p-p0).e_ant, d = (p-p0).e_down (m). FH frame = native rotated by -phi."""
    n, off = symmetry_plane(identity)
    p0 = n * off
    z = np.array([0.0, 0.0, 1.0])
    e_ant = z - z.dot(n) * n
    e_ant /= np.linalg.norm(e_ant)
    e_down = np.cross(n, e_ant)
    if e_down[1] > 0:
        e_down = -e_down
    tr = _pick_point(identity, TRAGION_PICK)
    orb = _pick_point(identity, ORBITALE_PICK)
    a_t, d_t = (tr - p0) @ e_ant, (tr - p0) @ e_down
    a_o, d_o = (orb - p0) @ e_ant, (orb - p0) @ e_down
    phi = float(np.arctan2(d_o - d_t, a_o - a_t))     # FH slope in native coords (negative = anterior end up)
    return p0, e_ant, e_down, n, phi, tr, orb


def to_fh2d(identity: str, P3: np.ndarray) -> np.ndarray:
    p0, ea, ed, _, phi, _, _ = sagittal_basis(identity)
    Q = np.c_[(P3 - p0) @ ea, (P3 - p0) @ ed] * 1000.0
    return PC.rotate(Q, -phi)


def from_fh2d(identity: str, Q: np.ndarray) -> np.ndarray:
    p0, ea, ed, _, phi, _, _ = sagittal_basis(identity)
    R = PC.rotate(np.asarray(Q, float), phi) / 1000.0
    return p0 + R[:, :1] * ea + R[:, 1:2] * ed


@lru_cache(maxsize=None)
def section_profile(identity: str):
    """Anterior midsagittal profile, ordered vertex -> neck. Returns (P3 head-frame m (N,3), P2 FH-frame mm (N,2))."""
    V = head_vertices(identity)
    _, f, _ = load_base_mesh()
    n, off = symmetry_plane(identity)
    sv = V @ n - off
    segs = []
    for tri in f:
        s3 = sv[tri]
        if (s3 > 0).all() or (s3 < 0).all():
            continue
        pts = []
        for a, b in ((0, 1), (1, 2), (2, 0)):
            if (s3[a] > 0) != (s3[b] > 0):
                t = s3[a] / (s3[a] - s3[b])
                pts.append(V[tri[a]] + t * (V[tri[b]] - V[tri[a]]))
        if len(pts) == 2:
            segs.append(pts)
    segs = np.asarray(segs)                               # (S,2,3)
    Q = to_fh2d(identity, segs.reshape(-1, 3)).reshape(-1, 2, 2)   # mm, x anterior, y down
    lo = Q.reshape(-1, 2).min(0) - 5
    hi = Q.reshape(-1, 2).max(0) + 5
    W, H = (np.ceil((hi - lo) / RASTER_MM)).astype(int)
    img = np.zeros((H, W), np.uint8)
    pix = ((Q - lo) / RASTER_MM).astype(np.float64)
    for a, b in pix:
        cv2.line(img, tuple(np.round(a * 16).astype(int)), tuple(np.round(b * 16).astype(int)), 255, 1, cv2.LINE_8, 4)
    img = cv2.morphologyEx(img, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5)))
    # background = everything reachable from the border
    ff = img.copy()
    mask = np.zeros((H + 2, W + 2), np.uint8)
    cv2.floodFill(ff, mask, (0, 0), 128)
    region = (ff != 128).astype(np.uint8) * 255
    cs, _ = cv2.findContours(region, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    cnt = max(cs, key=cv2.contourArea)[:, 0, :].astype(float)
    P2all = cnt * RASTER_MM + lo + 0.5 * RASTER_MM
    # head-frame y (up) of each contour point, for the neck stop
    P3all = from_fh2d(identity, P2all)
    top = int(np.argmin(P2all[:, 1]))
    # walk from the vertex towards the face (anterior = +x)
    n_ = len(P2all)
    fwd = P2all[(top + 20) % n_, 0] > P2all[top, 0]
    order = [(top + k) % n_ if fwd else (top - k) % n_ for k in range(n_)]
    out = []
    for i in order:
        if P3all[i, 1] < NECK_STOP_Y_M:
            break
        out.append(i)
    P2 = P2all[out]
    P3 = P3all[out]
    # light de-quantisation of the raster staircase
    P2s = PC.smooth(PC.resample(P2, 0.1), 1.0)
    return from_fh2d(identity, P2s), P2s


@lru_cache(maxsize=None)
def envelope_profile(identity: str):
    """Orthographic lateral silhouette (envelope of the whole head projected onto the sagittal plane, i.e. an ideal
    true-lateral photograph at infinite distance), anterior part vertex -> neck, FH-frame mm (x anterior, y down).
    Differs from the midsagittal section where off-midline tissue protrudes beyond the midline (submental region,
    neck, glabellar/brow region)."""
    V = head_vertices(identity)
    _, f, _ = load_base_mesh()
    Q = to_fh2d(identity, V)
    lo = Q.min(0) - 5
    hi = Q.max(0) + 5
    W, H = (np.ceil((hi - lo) / RASTER_MM)).astype(int)
    img = np.zeros((H, W), np.uint8)
    tri = np.round((Q[f] - lo) / RASTER_MM * 16).astype(np.int32)
    cv2.fillPoly(img, list(tri), 255, cv2.LINE_8, 4)
    cs, _ = cv2.findContours(img, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    cnt = max(cs, key=cv2.contourArea)[:, 0, :].astype(float)
    P2all = cnt * RASTER_MM + lo + 0.5 * RASTER_MM
    P3all = from_fh2d(identity, P2all)
    top = int(np.argmin(P2all[:, 1]))
    n_ = len(P2all)
    fwd = P2all[(top + 20) % n_, 0] > P2all[top, 0]
    order = [(top + k) % n_ if fwd else (top - k) % n_ for k in range(n_)]
    out = []
    for i in order:
        if P3all[i, 1] < NECK_STOP_Y_M:
            break
        out.append(i)
    return PC.smooth(PC.resample(P2all[out], 0.1), 1.0)


@lru_cache(maxsize=None)
def gt_landmarks_envelope(identity: str):
    return PL.locate(envelope_profile(identity), unit=1.0)


@lru_cache(maxsize=None)
def gt_landmarks(identity: str):
    """Engine landmark definitions on the exact section in the FH frame. Returns (ProfileLandmarks, dict name->3D)."""
    P3, P2 = section_profile(identity)
    lm = PL.locate(P2, unit=1.0)
    L3 = {k: from_fh2d(identity, h.xy[None])[0] for k, h in lm.hits.items()}
    return lm, L3


def fh_native_pitch_deg(identity: str) -> float:
    """Angle (deg) of the scan's FH relative to its native horizontal (positive = anterior end DOWN)."""
    return float(np.degrees(sagittal_basis(identity)[4]))


# ------------------------------------------------------------------------------------------------ per render GT

def view_geometry(sidecar: dict | str | Path) -> ViewGeometry:
    if not isinstance(sidecar, dict):
        sidecar = json.loads(Path(sidecar).read_text())
    return ViewGeometry.from_meta(sidecar)


def project_head(vg: ViewGeometry, P3: np.ndarray) -> np.ndarray:
    uv, _ = vg.project_head(np.atleast_2d(P3))
    return uv


def gt_image_landmarks(sidecar, identity: str) -> dict:
    vg = view_geometry(sidecar)
    _, L3 = gt_landmarks(identity)
    return {k: project_head(vg, v[None])[0] for k, v in L3.items()}


def gt_image_fh_angle_deg(sidecar, identity: str) -> float:
    """Image-plane angle (deg) of the projected FH direction (anterior), measured in the canonical facing frame
    (x mirrored if the face points to image left) with y down: positive = anterior end lower = head pitched chin-down
    relative to the camera's horizontal."""
    vg = view_geometry(sidecar)
    p0, ea, ed, _, phi, tr, orb = sagittal_basis(identity)
    e_fh = np.cos(phi) * ea + np.sin(phi) * ed
    mid = 0.5 * (tr + orb)
    mid = mid - (mid - p0) @ symmetry_plane(identity)[0] * symmetry_plane(identity)[0]   # onto the plane
    uv = project_head(vg, np.array([mid, mid + 0.05 * e_fh]))
    d = uv[1] - uv[0]
    if d[0] < 0:          # facing left -> mirror
        d[0] = -d[0]
    return float(np.degrees(np.arctan2(d[1], d[0])))


def exact_silhouette(sidecar, identity: str, ss: int = 8, pad: int = 4):
    """Exact head silhouette (union of projected triangles) as an image-px polygon (outer contour of the largest
    component), with sub-pixel precision 1/ss px. Returns (contour (N,2) corner-convention px, full-res mask)."""
    vg = view_geometry(sidecar)
    V = head_vertices(identity)
    _, f, _ = load_base_mesh()
    uv = project_head(vg, V)
    W, H = vg.W, vg.H
    lo = np.maximum(np.floor(uv.min(0)) - pad, 0).astype(int)
    hi = np.minimum(np.ceil(uv.max(0)) + pad, [W, H]).astype(int)
    w, h = hi - lo
    canvas = np.zeros((h * ss, w * ss), np.uint8)
    tri = ((uv[f] - lo) * ss * 16).round().astype(np.int32)    # 4 fractional bits
    cv2.fillPoly(canvas, list(tri), 255, cv2.LINE_8, 4)
    cs, _ = cv2.findContours(canvas, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    cnt = max(cs, key=cv2.contourArea)[:, 0, :].astype(float)
    cnt = (cnt + 0.5) / ss + lo
    full = np.zeros((H, W), np.uint8)
    small = cv2.resize(canvas, (w, h), interpolation=cv2.INTER_AREA)
    full[lo[1]:hi[1], lo[0]:hi[0]] = small
    return cnt, full


if __name__ == "__main__":
    for ident in DEV_IDENTITIES:
        lm, L3 = gt_landmarks(ident)
        print(ident, "FH vs native (deg):", round(fh_native_pitch_deg(ident), 2), "missing:", lm.missing)
        for k in PL.LANDMARK_ORDER:
            h = lm.hits.get(k)
            if h is not None:
                print(f"  {k:4s} x={h.xy[0]:7.1f} y={h.xy[1]:7.1f} mm  flat±{h.along_halfwidth:.2f} {h.method}")
        print("  extras", {k: (round(v, 2) if isinstance(v, float) else v) for k, v in lm.extras.items()})
