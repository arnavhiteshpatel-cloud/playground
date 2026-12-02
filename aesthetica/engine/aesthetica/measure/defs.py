"""Measurement formulas (pure functions over aligned landmark frames, vectorised over K samples).

Every public function here is referenced by name from ``registry/measurements.yaml`` (field ``compute``)
and has the signature ``fn(F: FaceFrame, **compute_params) -> np.ndarray`` of shape (K,).

Point arguments are anatomical landmark ids from ``registry/landmark_map.yaml`` (e.g. ``"en_r"``) or a
list of ids (their mean, e.g. ``["en_r", "ex_r"]`` = eye-fissure centre). Bilateral helpers take the
right-side id and derive the left-side id by replacing the ``_r`` suffix with ``_l``.

Axis conventions (aligned face frame, see landmarks.py): x = subject right->left, y = down, z = depth
(smaller = closer to camera). "Higher" on the face = smaller y.

Functions raise:
  * ``ScaleUnavailable`` when an absolute (mm) value is requested but the frame has no scale,
  * ``landmarks.LandmarkUnavailable`` when a landmark has no MediaPipe construction,
  * ``NotAvailable`` for registry placeholders / missing external inputs.
These are turned into ``not_measurable`` results by the compute layer (never imputed).
"""
from __future__ import annotations

from typing import Iterable, Sequence, Union

import numpy as np

from . import topology as topo
from .landmarks import FaceFrame

Pt = Union[str, Sequence[str]]


class ScaleUnavailable(Exception):
    pass


class NotAvailable(Exception):
    pass


# ------------------------------------------------------------------------------------------- helpers
def _pt(F: FaceFrame, p: Pt) -> np.ndarray:
    if isinstance(p, str):
        return F(p)
    return np.mean(np.stack([F(q) for q in p]), axis=0)


def _left(p: Pt) -> Pt:
    if isinstance(p, str):
        return p[:-2] + "_l" if p.endswith("_r") else p
    return [_left(q) for q in p]


_AX = {"x": [0], "y": [1], "z": [2], "xy": [0, 1], "yz": [1, 2], "xz": [0, 2], "xyz": [0, 1, 2]}


def _len(F: FaceFrame, a: Pt, b: Pt, axis: str = "xy") -> np.ndarray:
    d = _pt(F, a)[:, _AX[axis]] - _pt(F, b)[:, _AX[axis]]
    return np.sqrt(np.sum(d * d, axis=1))


def _length(F: FaceFrame, spec) -> np.ndarray:
    """spec: [a, b] | {pts: [a, b], axis: 'xy', bilateral: bool}. Bilateral -> mean of right & mirrored left."""
    if isinstance(spec, dict):
        a, b = spec["pts"]
        axis = spec.get("axis", "xy")
        if spec.get("bilateral"):
            return 0.5 * (_len(F, a, b, axis) + _len(F, _left(a), _left(b), axis))
        return _len(F, a, b, axis)
    a, b = spec
    return _len(F, a, b, "xy")


def _mm(F: FaceFrame, v: np.ndarray) -> np.ndarray:
    if F.mm_per_unit is None:
        raise ScaleUnavailable("absolute scale unavailable (no metric normalisation and no usable iris scale)")
    return v * F.mm_per_unit


def _angle(u: np.ndarray, v: np.ndarray) -> np.ndarray:
    nu = np.linalg.norm(u, axis=1)
    nv = np.linalg.norm(v, axis=1)
    c = np.sum(u * v, axis=1) / (nu * nv)
    return np.degrees(np.arccos(np.clip(c, -1.0, 1.0)))


def _biocular(F: FaceFrame) -> np.ndarray:
    return _len(F, "ex_r", "ex_l", "xy")


# ------------------------------------------------------------------------------- generic distance forms
def distance_mm(F: FaceFrame, a: Pt, b: Pt, axis: str = "xy", bilateral: bool = False) -> np.ndarray:
    """Absolute distance between two landmarks (mm; bilateral -> mean of both sides)."""
    v = _length(F, {"pts": [a, b], "axis": axis, "bilateral": bilateral})
    return _mm(F, v)


def ratio(F: FaceFrame, num, den, factor: float = 1.0) -> np.ndarray:
    """Ratio of two lengths (each a length spec, see _length) times `factor` (100 for Farkas indices)."""
    return factor * _length(F, num) / _length(F, den)


def proportion_of(F: FaceFrame, part, whole) -> np.ndarray:
    """part / whole for collinear vertical segments (alias of ratio, kept for readability in the registry)."""
    return _length(F, part) / _length(F, whole)


def angle_at(F: FaceFrame, a: Pt, vertex: Pt, b: Pt, plane: str = "xy", bilateral: bool = False) -> np.ndarray:
    """Angle a-vertex-b in degrees, measured in the projection onto `plane` ('xy' frontal, 'yz' sagittal)."""
    def one(a_, v_, b_):
        V = _pt(F, v_)[:, _AX[plane]]
        return _angle(_pt(F, a_)[:, _AX[plane]] - V, _pt(F, b_)[:, _AX[plane]] - V)
    if bilateral:
        return 0.5 * (one(a, vertex, b) + one(_left(a), _left(vertex), _left(b)))
    return one(a, vertex, b)


# ---------------------------------------------------------------------------------------- eyes / brows
def _side_tilt(F: FaceFrame, medial: Pt, lateral: Pt, side: str) -> np.ndarray:
    """Inclination (deg) of medial->lateral segment vs the transverse axis; + = lateral end higher."""
    m, l = _pt(F, medial), _pt(F, lateral)
    dx = (l[:, 0] - m[:, 0]) * (-1.0 if side == "r" else 1.0)   # lateral direction positive
    dy = -(l[:, 1] - m[:, 1])                                   # up positive
    return np.degrees(np.arctan2(dy, dx))


def bilateral_tilt_deg(F: FaceFrame, medial: str, lateral: str) -> np.ndarray:
    """Mean of right/left inclinations of the medial->lateral segment relative to the facial transverse
    axis (degrees; positive = lateral point higher). Used for canthal tilt (en->ex), brow slope,
    oral commissure tilt (sto->ch)."""
    r = _side_tilt(F, medial, lateral, "r")
    l = _side_tilt(F, _left(medial), _left(lateral), "l")
    return 0.5 * (r + l)


def eye_aspect_ratio(F: FaceFrame) -> np.ndarray:
    """Palpebral fissure height (ps-pi, vertical) / length (en-ex), mean of both eyes."""
    r = _len(F, "ps_r", "pi_r", "y") / _len(F, "en_r", "ex_r", "xy")
    l = _len(F, "ps_l", "pi_l", "y") / _len(F, "en_l", "ex_l", "xy")
    return 0.5 * (r + l)


def _hvid(F: FaceFrame) -> np.ndarray:
    """Horizontal visible iris diameter (frame units), mean of both eyes."""
    return 0.5 * (_len(F, "iris_lat_r", "iris_med_r", "xy") + _len(F, "iris_lat_l", "iris_med_l", "xy"))


def inferior_scleral_show(F: FaceFrame) -> np.ndarray:
    """(y(pi) - y(inferior iris edge)) / HVID, mean of both eyes. >0 = sclera visible below the iris."""
    r = F("pi_r")[:, 1] - F("iris_inf_r")[:, 1]
    l = F("pi_l")[:, 1] - F("iris_inf_l")[:, 1]
    return 0.5 * (r + l) / _hvid(F)


def vertical_gap_ratio(F: FaceFrame, lower: Pt, upper: Pt, normalizer=("ex_r", "ex_l"), bilateral: bool = True) -> np.ndarray:
    """(y(lower) - y(upper)) / length(normalizer); bilateral mean. Positive when `upper` is above `lower`."""
    def one(lo, up):
        return _pt(F, lo)[:, 1] - _pt(F, up)[:, 1]
    g = 0.5 * (one(lower, upper) + one(_left(lower), _left(upper))) if bilateral else one(lower, upper)
    return g / _length(F, list(normalizer) if not isinstance(normalizer, dict) else normalizer)


def brow_apex_position(F: FaceFrame) -> np.ndarray:
    """Horizontal position of the brow apex (sci) between endocanthion (0) and exocanthion (1); mean sides."""
    def one(s):
        en, ex, sci = F(f"en_{s}")[:, 0], F(f"ex_{s}")[:, 0], F(f"sci_{s}")[:, 0]
        return (sci - en) / (ex - en)
    return 0.5 * (one("r") + one("l"))


def brow_thickness_ratio(F: FaceFrame) -> np.ndarray:
    """Vertical brow thickness above the pupil (upper minus lower brow margin) / biocular width; mean sides."""
    r = F("brow_low_at_pupil_r")[:, 1] - F("brow_up_at_pupil_r")[:, 1]
    l = F("brow_low_at_pupil_l")[:, 1] - F("brow_up_at_pupil_l")[:, 1]
    return 0.5 * (r + l) / _biocular(F)


# ---------------------------------------------------------------------------------------- lips / mouth
def cupid_bow_depth_ratio(F: FaceFrame) -> np.ndarray:
    """Depth of the Cupid's-bow notch: (y(ls) - mean y(cph_r, cph_l)) / upper vermilion height (ls-sto)."""
    depth = F("ls")[:, 1] - 0.5 * (F("cph_r")[:, 1] + F("cph_l")[:, 1])
    return depth / _len(F, "ls", "sto", "y")


# ------------------------------------------------------------------------------------------ face width
def face_width_level(F: FaceFrame) -> np.ndarray:
    """Vertical level of maximal face-oval width between temple and gonion, expressed as
    (y_widest - y(en mean)) / (y(ch mean) - y(en mean)). 0 = at canthal level, 1 = at mouth-corner level."""
    right = [21, 162, 127, 234, 93, 132, 58, 172]
    left = list(topo.SYMMETRY_PERM[right])
    L = F.L
    yr, yl = L[:, right, 1], L[:, left, 1]
    # pair widths at each oval level (right and mirrored left vertices are at similar heights)
    w = L[:, left, 0] - L[:, right, 0]
    j = np.argmax(w, axis=1)
    k = np.arange(F.K)
    yw = 0.5 * (yr[k, j] + yl[k, j])
    yen = 0.5 * (F("en_r")[:, 1] + F("en_l")[:, 1])
    ych = 0.5 * (F("ch_r")[:, 1] + F("ch_l")[:, 1])
    return (yw - yen) / (ych - yen)


# --------------------------------------------------------------------------------------------- profile
def _line_signed_distance_yz(P, A, B):
    """Signed distance of P from line A->B in the sagittal (y,z) plane; + = anterior (smaller z) side."""
    a, b, p = A[:, 1:3], B[:, 1:3], P[:, 1:3]
    d = b - a
    n = np.stack([d[:, 1], -d[:, 0]], axis=1)  # normal
    n = n / np.linalg.norm(n, axis=1, keepdims=True)
    # orient normal toward anterior (negative z)
    n = n * np.where(n[:, 1:2] > 0, -1.0, 1.0)
    return np.sum((p - a) * n, axis=1)


def e_line_distance_mm(F: FaceFrame, point: str) -> np.ndarray:
    """Ricketts E-line: signed distance (mm) of `point` (ls or li) from the prn-pg line in the sagittal
    plane; negative = behind (posterior to) the line."""
    return _mm(F, _line_signed_distance_yz(F(point), F("prn"), F("pg")))


def nasal_tip_projection_ratio(F: FaceFrame) -> np.ndarray:
    """Goode-type ratio: anteroposterior tip projection (depth from alar-crease points ac to prn) divided
    by nasal length n-prn, both in the sagittal plane."""
    ac = 0.5 * (F("ac_r") + F("ac_l"))
    proj = np.abs(ac[:, 2] - F("prn")[:, 2])
    return proj / _len(F, "n", "prn", "yz")


# -------------------------------------------------------------------------------------------- symmetry
REGION_SUBSETS = {
    # subject-right indices; mirrors are added automatically
    "eyes": [33, 7, 163, 144, 145, 153, 154, 155, 133, 246, 161, 160, 159, 158, 157, 173],
    "brows": [70, 63, 105, 66, 107, 46, 53, 52, 65, 55],
    "nose": [129, 102, 49, 48, 64, 98, 240, 75, 79, 218, 219, 115, 131, 134, 51, 45, 44, 125, 141],
    "mouth": [61, 185, 40, 39, 37, 146, 91, 181, 84, 78, 95, 88, 178, 87, 191, 80, 81, 82],
    "jaw": [93, 132, 58, 172, 136, 150, 149, 176, 148],
    "cheeks": [116, 123, 147, 187, 207, 205, 50, 101, 36, 203, 206, 216],
}


def _procrustes_mirror_residual(X: np.ndarray, perm: np.ndarray) -> np.ndarray:
    """X (K,n,d) aligned-frame coords. Mirror (x->-x), relabel by perm, rigidly fit to X (Kabsch, no scale).
    Returns residual vectors (K,n,d) X - fit(M); asymmetric component = residual/2."""
    K, n, d = X.shape
    M = X.copy()
    M[..., 0] *= -1
    M = M[:, perm, :]
    Xc = X - X.mean(axis=1, keepdims=True)
    Mc = M - M.mean(axis=1, keepdims=True)
    out = np.empty_like(X)
    for k in range(K):
        H = Mc[k].T @ Xc[k]
        U, _, Vt = np.linalg.svd(H)
        D = np.eye(d)
        D[-1, -1] = np.sign(np.linalg.det(Vt.T @ U.T))
        R = Vt.T @ D @ U.T
        out[k] = Xc[k] - Mc[k] @ R.T
    return out


def procrustes_asymmetry(F: FaceFrame, subset: str = "all", dims: int = 2) -> np.ndarray:
    """Shape asymmetry index (% of biocular width): RMS length of the asymmetric component
    (X - mirrored/relabelled X fitted by rigid Procrustes)/2 over the landmarks in `subset`.
    The rigid fit always uses all 468 mesh points (global symmetry plane); RMS is taken over the subset.
    Exactly 0 for a perfectly mirror-symmetric configuration. Unsigned -> biased upward by landmark noise."""
    idx = np.arange(468)
    X = F.L[:, idx, :dims]
    res = _procrustes_mirror_residual(X, topo.SYMMETRY_PERM[:468])
    if subset == "all":
        sel = np.array(topo.BILATERAL_RIGHT_ALL + list(topo.SYMMETRY_PERM[topo.BILATERAL_RIGHT_ALL]))
    else:
        r = np.array(REGION_SUBSETS[subset])
        sel = np.concatenate([r, topo.SYMMETRY_PERM[r]])
    rms = np.sqrt(np.mean(np.sum(res[:, sel, :] ** 2, axis=2), axis=1))
    return 100.0 * 0.5 * rms / _biocular(F)


def _midline_x(F: FaceFrame) -> np.ndarray:
    """x of the facial midline in the aligned frame: mean of bilateral-pair midpoints (all mesh pairs)."""
    r = np.array(topo.BILATERAL_RIGHT_ALL)
    l = topo.SYMMETRY_PERM[r]
    return np.mean(0.5 * (F.L[:, r, 0] + F.L[:, l, 0]), axis=1)


def pair_height_difference(F: FaceFrame, point_r: Pt) -> np.ndarray:
    """Signed vertical difference between the left and right homologues, relative to the transverse axis,
    in % of biocular width: 100*(y_r - y_l)/ex-ex  (positive = LEFT side higher)."""
    return 100.0 * (_pt(F, point_r)[:, 1] - _pt(F, _left(point_r))[:, 1]) / _biocular(F)


def brow_height_difference(F: FaceFrame) -> np.ndarray:
    """Signed difference of brow-apex height above the eye-fissure centre, left minus right, % of ex-ex
    (positive = left brow sits higher relative to its eye)."""
    def h(s):
        eye = 0.5 * (F(f"en_{s}")[:, 1] + F(f"ex_{s}")[:, 1])
        return eye - F(f"sci_{s}")[:, 1]
    return 100.0 * (h("l") - h("r")) / _biocular(F)


def midline_offset(F: FaceFrame, point: Pt) -> np.ndarray:
    """Signed lateral offset of a midline landmark from the facial midline, % of biocular width
    (positive = toward the subject's left)."""
    return 100.0 * (_pt(F, point)[:, 0] - _midline_x(F)) / _biocular(F)


def axis_deviation_deg(F: FaceFrame, top: Pt, bottom: Pt) -> np.ndarray:
    """Signed angle (deg) between the top->bottom segment and the facial vertical (perpendicular to the
    transverse axis) in the frontal plane; positive = bottom point deviates toward the subject's left."""
    t, b = _pt(F, top), _pt(F, bottom)
    return np.degrees(np.arctan2(b[:, 0] - t[:, 0], b[:, 1] - t[:, 1]))


def hemiface_width_asymmetry(F: FaceFrame, point_r: str = "zy_r") -> np.ndarray:
    """(w_left - w_right)/(w_left + w_right) * 100, where w = lateral distance of the homologous points
    from the facial midline. Positive = left half wider."""
    m = _midline_x(F)
    wr = m - F(point_r)[:, 0]
    wl = F(_left(point_r))[:, 0] - m
    return 100.0 * (wl - wr) / (wl + wr)


# ----------------------------------------------------------------------------------- global shape
STABLE_SHAPE_SUBSET = sorted(set(
    [33, 133, 159, 145, 70, 105, 107, 55, 46, 52, 129, 64, 98, 61, 37, 0, 17, 13, 14, 168, 6, 4, 2, 9, 152,
     199, 18, 172, 150, 176, 148, 58, 132, 93, 234, 127, 21, 54, 10, 151, 116, 123, 50, 205]
    + list(topo.SYMMETRY_PERM[[33, 133, 159, 145, 70, 105, 107, 55, 46, 52, 129, 64, 98, 61, 37, 172, 150,
                                176, 148, 58, 132, 93, 234, 127, 21, 54, 116, 123, 50, 205]])))


def shape_distance_from_reference(F: FaceFrame, reference: str | None = None, dims: int = 2) -> np.ndarray:
    """Full Procrustes distance (x100) between the subject's configuration (stable subset) and a reference
    mean shape. Requires a population reference (registry compute_params.reference -> F.external_ref);
    without one the measurement is not available (no fallback to a generic template)."""
    ref = F.external.get("__reference_shape__") if reference else None
    if ref is None:
        raise NotAvailable("no population reference mean shape configured (needs a validated, population- and "
                           "sex-specific mean landmark configuration)")
    ref = np.asarray(ref, dtype=np.float64)[STABLE_SHAPE_SUBSET, :dims]
    X = F.L[:, STABLE_SHAPE_SUBSET, :dims]
    R0 = ref - ref.mean(0)
    R0 = R0 / np.linalg.norm(R0)
    out = np.empty(F.K)
    for k in range(F.K):
        Xk = X[k] - X[k].mean(0)
        Xk = Xk / np.linalg.norm(Xk)
        H = Xk.T @ R0
        U, s, Vt = np.linalg.svd(H)
        D = np.eye(dims)
        D[-1, -1] = np.sign(np.linalg.det(U @ Vt))
        cos_rho = np.sum(s * np.diag(D))
        out[k] = np.sqrt(max(0.0, 1.0 - cos_rho ** 2))
    return 100.0 * out


# ---------------------------------------------------------------------------------- external / placeholder
def from_quality_metric(F: FaceFrame, key: str) -> np.ndarray:
    """Value supplied by the quality/segmentation stage (QualityReport.metrics[key]); not landmark based."""
    m = F.external.get("__metrics__", {}) or {}
    v = m.get(key) if isinstance(m, dict) else None
    if v is None and isinstance(m, dict) and "." in key:
        # nested QualityReport.metrics layout: {detector: {"values": {name: value}, ...}}
        det, name = key.split(".", 1)
        node = m.get(det)
        if isinstance(node, dict):
            vals = node.get("values") if isinstance(node.get("values"), dict) else node
            v = vals.get(name)
    if v is None:
        raise NotAvailable(f"upstream metric '{key}' not provided by quality/segmentation")
    if isinstance(v, dict):
        v = v.get("value")
    if v is None:
        raise NotAvailable(f"upstream metric '{key}' has no value")
    return np.full(F.K, float(v))


def not_available(F: FaceFrame, reason: str = "not measurable with the current landmark model") -> np.ndarray:
    raise NotAvailable(reason)




# ------------------------------------------------------------------------------------------ added helpers
def line_angle_deg(F: FaceFrame, a1: Pt, b1: Pt, a2: Pt, b2: Pt, plane: str = "yz") -> np.ndarray:
    """Angle (deg) between the directed lines a1->b1 and a2->b2 projected onto `plane` (e.g. the nasofacial
    angle between the facial plane g->pg and the nasal dorsum n->prn in the sagittal plane)."""
    u = _pt(F, b1)[:, _AX[plane]] - _pt(F, a1)[:, _AX[plane]]
    v = _pt(F, b2)[:, _AX[plane]] - _pt(F, a2)[:, _AX[plane]]
    return _angle(u, v)


def vertical_offset_ratio(F: FaceFrame, a: Pt, b: Pt, normalizer=("sn", "me")) -> np.ndarray:
    """Signed vertical offset (y(a) - y(b)) / length(normalizer); positive = a lies BELOW b."""
    return (_pt(F, a)[:, 1] - _pt(F, b)[:, 1]) / _length(F, {"pts": list(normalizer), "axis": "y"})


def profile_silhouette_only(F: FaceFrame, producer: str = "aesthetica.profile.analyze_profile", reason: str = "") -> np.ndarray:
    """Lateral-view (silhouette) measurement: produced by the profile module from a true profile photo, never from
    frontal face landmarks. compute_all reports it not_measurable; measure.merge_profile_measurements inserts the
    profile module's MeasurementResult."""
    raise NotAvailable(reason or f"measured from a true lateral photo by {producer} (silhouette landmarks); "
                                 "not computable from frontal landmarks")


PUBLIC = [n for n, f in list(globals().items())
          if callable(f) and not n.startswith("_") and getattr(f, "__module__", None) == __name__
          and n not in ("ScaleUnavailable", "NotAvailable")]
