"""Formula unit tests for aesthetica.measure (Team 3): known answers on synthetic landmark configurations,
symmetry = 0 for mirrored configurations, invariance to scale/translation/roll, vectorisation over samples."""
from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pytest

from aesthetica.measure import FaceFrame, compute_from_landmarks, measurement_specs
from aesthetica.measure import defs
from aesthetica.measure import topology as topo

DATA = Path(__file__).resolve().parents[1] / "aesthetica" / "measure" / "data" / "mediapipe_canonical_face_468.npy"


def canonical_face(scale: float = 20.0) -> np.ndarray:
    """Exactly mirror-symmetric 478x3 configuration in image-like axes (x right = subject's left, y down,
    z away from camera), from MediaPipe's canonical mesh + synthetic irises. Units: px (scale px per cm)."""
    V = np.load(DATA)
    L = np.zeros((478, 3))
    L[:468] = np.stack([V[:, 0], -V[:, 1], -V[:, 2]], axis=1) * scale
    for centre, ring, eye in ((468, (469, 470, 471, 472), (33, 133, 159, 145)), (473, (476, 475, 474, 477), (263, 362, 386, 374))):
        c = L[list(eye)].mean(axis=0)
        r = 0.55 * scale
        med_sign = 1.0 if centre == 468 else -1.0   # medial = toward midline
        L[centre] = c
        L[ring[0]] = c + [med_sign * r, 0, 0]       # medial
        L[ring[1]] = c + [0, -r, 0]                  # top
        L[ring[2]] = c + [-med_sign * r, 0, 0]       # lateral
        L[ring[3]] = c + [0, r, 0]                   # bottom
    L[:, 0] += 500.0
    L[:, 1] += 600.0
    return L


def mirror(L: np.ndarray) -> np.ndarray:
    M = L.copy()
    cx = 500.0
    M[:, 0] = 2 * cx - M[:, 0]
    return M[topo.SYMMETRY_PERM]


def place(L, idx, x, y, z=None):
    """Set landmark idx to (x, y) relative to the centre (500, 600) and its mirror to (-x, y)."""
    L = L.copy()
    L[idx, 0], L[idx, 1] = 500 + x, 600 + y
    j = topo.SYMMETRY_PERM[idx]
    if j != idx:
        L[j, 0], L[j, 1] = 500 - x, 600 + y
    if z is not None:
        L[idx, 2] = z
        L[j, 2] = z
    return L


def rot2d(L, deg, about=(500.0, 600.0)):
    a = math.radians(deg)
    R = np.array([[math.cos(a), -math.sin(a)], [math.sin(a), math.cos(a)]])
    M = L.copy()
    M[:, :2] = (L[:, :2] - about) @ R.T + about
    return M


from aesthetica.measure import load_landmark_map

_LMAP = load_landmark_map()


def _all_available(spec):
    return all(_LMAP[l]["mediapipe_construction"]["type"] != "not_available" for l in spec["anatomical_landmarks"] if l in _LMAP)


GEOMETRIC = [s for s in measurement_specs()
             if s["compute"] not in ("from_quality_metric", "not_available", "shape_distance_from_reference", "profile_silhouette_only")
             and _all_available(s)]


# ----------------------------------------------------------------------------------------------- symmetry
def test_canonical_configuration_is_mirror_symmetric():
    L = canonical_face()
    assert np.allclose(mirror(L), L, atol=1e-9)


@pytest.mark.parametrize("mid", [s["id"] for s in measurement_specs() if s["compute"] == "procrustes_asymmetry"])
def test_procrustes_asymmetry_zero_for_mirrored_landmarks(mid):
    assert compute_from_landmarks(mid, canonical_face(), frame="image") == pytest.approx(0.0, abs=1e-8)
    assert compute_from_landmarks(mid, canonical_face(), frame="frontal") == pytest.approx(0.0, abs=1e-8)


@pytest.mark.parametrize("mid", ["eye_height_difference", "brow_height_difference", "mouth_corner_height_difference",
                                 "nasal_tip_deviation", "chin_deviation", "hemiface_width_asymmetry", "nasal_deviation_deg"])
def test_pairwise_symmetry_measures_zero_for_mirrored_landmarks(mid):
    L = canonical_face()
    assert compute_from_landmarks(mid, L, frame="image") == pytest.approx(0.0, abs=1e-8)
    # still zero after an in-plane rotation (roll) - computed in a pose-normalised frame
    assert compute_from_landmarks(mid, rot2d(L, 17.0), frame="image") == pytest.approx(0.0, abs=1e-6)


def test_asymmetry_detects_displacement_and_is_unsigned():
    L = canonical_face()
    A = L.copy()
    A[[33, 133, 159, 145, 7, 163, 144, 153, 154, 155, 246, 161, 160, 158, 157, 173], 1] -= 6.0   # raise the right eye by 6 px
    v = compute_from_landmarks("eyes_region_asymmetry", A, frame="image")
    assert v > 0.3
    assert compute_from_landmarks("eyes_region_asymmetry", mirror(A), frame="image") == pytest.approx(v, rel=1e-6)
    d = compute_from_landmarks("eye_height_difference", A, frame="image")
    assert d < 0   # right eye higher -> negative (positive = left eye higher)


def test_symmetry_permutation_matches_core_engine_and_validation():
    try:
        from aesthetica.detect.topology import SYMMETRY_PERM as core_perm
    except Exception:  # pragma: no cover - core module optional
        core_perm = None
    if core_perm is not None:
        assert np.array_equal(np.asarray(core_perm), topo.SYMMETRY_PERM)
    vp = Path(__file__).resolve().parents[2] / "validation" / "harness" / "gt" / "mirror_perm.npy"
    if vp.exists():
        assert np.array_equal(np.load(vp), topo.SYMMETRY_PERM)
    assert (topo.SYMMETRY_PERM[topo.SYMMETRY_PERM] == np.arange(478)).all()


# --------------------------------------------------------------------------------------------- known answers
def test_canthal_tilt_known_answer():
    L = canonical_face()
    L = place(L, 133, -16.0, 0.0)     # right endocanthion (image left)
    L = place(L, 33, -46.0, -3.0)     # right exocanthion 3 px higher, 30 px lateral
    assert compute_from_landmarks("canthal_tilt_deg", L, frame="image") == pytest.approx(math.degrees(math.atan2(3, 30)), abs=1e-6)


def test_intercanthal_index_known_answer():
    L = canonical_face()
    L = place(L, 133, -16.0, 0.0)
    L = place(L, 33, -46.0, 0.0)
    assert compute_from_landmarks("intercanthal_index", L, frame="image") == pytest.approx(100 * 32 / 92, rel=1e-9)
    assert compute_from_landmarks("eye_width_to_intercanthal_ratio", L, frame="image") == pytest.approx(30 / 32, rel=1e-9)


def test_facial_index_and_vertical_proportions_known_answer():
    L = canonical_face()
    for i in (127, 93):
        L = place(L, i, -50.0, 10.0)
    L = place(L, 234, -65.0, 10.0)            # zygion proxy = lateral extreme of 127/234/93
    L = place(L, 168, 0.0, -20.0)             # nasion
    L = place(L, 152, 0.0, 100.0)             # menton
    L = place(L, 2, 0.0, 40.0)                # subnasale
    L = place(L, 9, 0.0, -30.0)               # glabella
    assert compute_from_landmarks("facial_index", L, frame="image") == pytest.approx(100 * 120 / 130, rel=1e-9)
    assert compute_from_landmarks("lower_face_proportion", L, frame="image") == pytest.approx(60 / 120, rel=1e-9)
    assert compute_from_landmarks("thirds_mid_to_lower_ratio", L, frame="image") == pytest.approx(70 / 60, rel=1e-9)
    assert compute_from_landmarks("nasal_height_proportion", L, frame="image") == pytest.approx(60 / 120, rel=1e-9)


def test_absolute_distance_scales_with_mm_per_unit_and_requires_scale():
    L = canonical_face()
    L = place(L, 61, -25.0, 60.0)
    v = compute_from_landmarks("mouth_width_mm", L, frame="image", mm_per_unit=0.5)
    assert v == pytest.approx(25.0, rel=1e-9)
    with pytest.raises(defs.ScaleUnavailable):
        compute_from_landmarks("mouth_width_mm", L, frame="image")


def test_frontal_angle_known_answer():
    L = canonical_face()
    L = place(L, 176, -20.0, 80.0)
    L = place(L, 152, 0.0, 100.0)
    assert compute_from_landmarks("chin_contour_angle_deg", L, frame="image") == pytest.approx(2 * math.degrees(math.atan2(20, 20)), abs=1e-6)


def test_profile_angle_known_answer_in_sagittal_plane():
    L = canonical_face()
    # nasofrontal angle g-n-prn: put the three points on the midline with chosen depths
    L = place(L, 9, 0.0, -30.0, z=-10.0)      # glabella
    L = place(L, 168, 0.0, -10.0, z=0.0)      # nasion (deeper)
    L = place(L, 4, 0.0, 30.0, z=-30.0)       # pronasale (anterior)
    v = compute_from_landmarks("nasofrontal_angle_deg", L, frame="image")
    # angle between (g-n) = (dy -20, dz -10) and (prn-n) = (dy 40, dz -30) - invariant to the in-plane rotation of
    # the sagittal plane by the head-frame alignment
    a, b = np.array([-20.0, -10.0]), np.array([40.0, -30.0])
    expect = math.degrees(math.acos(a @ b / np.linalg.norm(a) / np.linalg.norm(b)))
    assert v == pytest.approx(expect, abs=1e-6)


def test_e_line_sign_convention():
    L = canonical_face()
    L = place(L, 4, 0.0, 30.0, z=-40.0)       # pronasale
    L = place(L, 199, 0.0, 110.0, z=-20.0)    # pogonion
    L = place(L, 0, 0.0, 60.0, z=-20.0)       # labrale superius well behind the prn-pg line
    v = compute_from_landmarks("e_line_upper_lip_mm", L, frame="image", mm_per_unit=1.0)
    assert v < 0


def test_ratio_of_bilateral_lengths_uses_mean_of_sides():
    L = canonical_face()
    L = place(L, 133, -16.0, 0.0)
    L = place(L, 33, -46.0, 0.0)
    L[263, 0] = 500 + 50.0                    # make the left eye 34 px wide (right eye 30 px)
    v = compute_from_landmarks("eye_width_to_intercanthal_ratio", L, frame="image")
    assert v == pytest.approx(((30 + 34) / 2) / 32, rel=1e-3)


# ------------------------------------------------------------------------------------------------ invariance
def _perturbed_face(seed=3):
    rng = np.random.default_rng(seed)
    L = canonical_face()
    L[:, :2] += rng.normal(0, 1.5, size=(478, 2))     # generic asymmetric face
    return L


@pytest.mark.parametrize("spec", [s for s in GEOMETRIC if not s["absolute_scale_required"]], ids=lambda s: s["id"])
def test_scale_translation_roll_invariance(spec):
    L = _perturbed_face()
    v0 = compute_from_landmarks(spec["id"], L, frame="image")
    # scale (about an arbitrary point) + translation
    S = L.copy()
    S[:, :3] *= 2.7
    S[:, 0] += 123.0
    S[:, 1] -= 45.0
    assert compute_from_landmarks(spec["id"], S, frame="image") == pytest.approx(v0, rel=1e-6, abs=1e-8)
    # roll: rotation in the image plane
    R = rot2d(L, 23.0)
    if spec["id"] == "face_width_level":
        pytest.skip("discrete argmax over contour levels; continuous invariance not applicable")
    assert compute_from_landmarks(spec["id"], R, frame="image") == pytest.approx(v0, rel=1e-6, abs=1e-6)


@pytest.mark.parametrize("spec", [s for s in GEOMETRIC if s["absolute_scale_required"]], ids=lambda s: s["id"])
def test_absolute_measures_scale_covariant(spec):
    L = _perturbed_face()
    v0 = compute_from_landmarks(spec["id"], L, frame="image", mm_per_unit=0.25)
    S = L.copy() * 2.0
    assert compute_from_landmarks(spec["id"], S, frame="image", mm_per_unit=0.125) == pytest.approx(v0, rel=1e-6, abs=1e-8)
    assert compute_from_landmarks(spec["id"], rot2d(L, -11.0), frame="image", mm_per_unit=0.25) == pytest.approx(v0, rel=1e-6, abs=1e-6)


def test_vectorised_over_samples_matches_single():
    rng = np.random.default_rng(7)
    base = _perturbed_face()
    K = 5
    S = np.stack([base + np.concatenate([rng.normal(0, 0.8, (478, 2)), np.zeros((478, 1))], axis=1) for _ in range(K)])
    for spec in GEOMETRIC[::3]:
        kw = {"mm_per_unit": 0.3} if spec["absolute_scale_required"] else {}
        vec = compute_from_landmarks(spec["id"], S, frame="image", **kw)
        assert vec.shape == (K,)
        single = [compute_from_landmarks(spec["id"], S[k], frame="image", **kw) for k in range(K)]
        assert np.allclose(vec, single, rtol=1e-9, atol=1e-9), spec["id"]


def test_external_hairline_point_enables_upper_third():
    L = canonical_face()
    L = place(L, 9, 0.0, -30.0)
    L = place(L, 152, 0.0, 100.0)
    v = compute_from_landmarks("upper_third_proportion", L, frame="image", extra_points={"tr": (500.0, 600.0 - 90.0)})
    assert v == pytest.approx(60 / 190, rel=1e-9)


def test_unavailable_landmark_raises():
    from aesthetica.measure import LandmarkUnavailable
    with pytest.raises(LandmarkUnavailable):
        compute_from_landmarks("forehead_height_mm", canonical_face(), frame="image", mm_per_unit=1.0)
