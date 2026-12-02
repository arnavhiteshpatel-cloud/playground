"""Tests for aesthetica.detect (topology, crop maths, MediaPipe wrapper, TTA, multi-face, visibility)."""
from __future__ import annotations

import io as pyio

import numpy as np
import pytest
from PIL import Image

from aesthetica.detect.topology import (CANONICAL_CM, N_LANDMARKS, SYMMETRY_PERM, TRIANGLES, canonical_head_frame_mm,
                                        mirror_landmarks, symmetry_diagnostics)
from aesthetica.detect.faces import _similarity, map_back, warp_crop, estimate_visibility
from aesthetica.detect._selftest_image import jpeg_bytes
from aesthetica.types import ImageInput


def _model_ok() -> bool:
    try:
        from aesthetica.detect.landmarker import _resolve_model
        import os
        return os.path.exists(_resolve_model())
    except Exception:
        return False


needs_model = pytest.mark.skipif(not _model_ok(), reason="face_landmarker.task not installed")


def _face_rgb() -> np.ndarray:
    return np.asarray(Image.open(pyio.BytesIO(jpeg_bytes())).convert("RGB"))


def _img(rgb, iid="t") -> ImageInput:
    return ImageInput(input_id=iid, kind="image", source_path="mem", rgb=np.ascontiguousarray(rgb), exif={})


# ------------------------------------------------------------------------------------------------ topology
def test_symmetry_permutation_properties():
    P = SYMMETRY_PERM
    assert P.shape == (N_LANDMARKS,)
    assert (P[P] == np.arange(N_LANDMARKS)).all()           # involution
    d = symmetry_diagnostics(P)
    assert d["max_residual_cm"] == 0.0 and d["triangles_mirrored"] == d["n_triangles"] == 898
    assert d["n_fixed"] == 28                                 # midline vertices
    # spatial consistency: mirrored partner has opposite x, same y/z
    V = CANONICAL_CM
    assert np.allclose(V[P[:468], 0], -V[:, 0]) and np.allclose(V[P[:468], 1:], V[:, 1:])
    # known anatomical pairs
    for a, b in ((33, 263), (133, 362), (61, 291), (234, 454), (468, 473), (469, 476), (470, 475), (472, 477)):
        assert P[a] == b and P[b] == a
    for m in (1, 4, 10, 152, 168):
        assert P[m] == m


def test_canonical_head_frame_orientation():
    C = canonical_head_frame_mm()
    assert C[263, 0] > 0 > C[33, 0]          # subject's left eye at +X (image right)
    assert C[152, 1] > C[10, 1]              # chin below forehead (Y down)
    assert C[4, 2] < C[234, 2]               # nose tip closer to camera than face sides (Z into head)
    ipd = np.linalg.norm((C[33] + C[133]) / 2 - (C[263] + C[362]) / 2)
    assert 60 < ipd < 66                     # canonical model is ~metric (mm)


# ------------------------------------------------------------------------------------------------ crop maths
@pytest.mark.parametrize("flip", [False, True])
@pytest.mark.parametrize("angle,side,size", [(0.0, 300.0, 512), (7.5, 180.0, 448), (-8.0, 900.0, 512)])
def test_map_back_is_exact_inverse(flip, angle, side, size):
    rng = np.random.default_rng(0)
    T = _similarity((321.3, 205.7), side, angle, size, flip)
    P = np.column_stack([rng.uniform(0, 640, N_LANDMARKS), rng.uniform(0, 480, N_LANDMARKS), rng.normal(0, 30, N_LANDMARKS)])
    Q = np.empty_like(P)
    Q[:, :2] = (T[:2, :2] @ P[:, :2].T).T + T[:2, 2]
    Q[:, 2] = P[:, 2] * size / side
    if flip:
        Q = Q[SYMMETRY_PERM]          # the detector reports anatomical indices of the mirrored face
    back = map_back(Q, T, flip)
    assert np.allclose(back, P, atol=1e-9)


@pytest.mark.parametrize("flip", [False, True])
@pytest.mark.parametrize("side", [200.0, 1600.0])   # upsampling and the area-pre-shrink path
def test_warp_crop_places_pixels_where_T_says(flip, side):
    H, W = 2000, 2400
    rgb = np.zeros((H, W, 3), np.uint8)
    p = np.array([1234.5, 987.5])                     # centre of pixel (1234, 987) in continuous coords
    rgb[987 - 3:987 + 4, 1234 - 3:1234 + 4] = 255     # 7x7 white block centred on that pixel
    T = _similarity((1200.0, 1000.0), side, 6.0, 512, flip)
    crop = warp_crop(rgb, T, 512).astype(float)[..., 0]
    q = (T @ np.array([p[0], p[1], 1.0]))[:2]
    ys, xs = np.mgrid[0:512, 0:512]
    w = crop / crop.sum()
    c = np.array([(w * (xs + 0.5)).sum(), (w * (ys + 0.5)).sum()])   # intensity centroid (continuous coords)
    assert np.linalg.norm(c - q) < 0.6


def test_mirror_landmarks_roundtrip():
    rng = np.random.default_rng(1)
    L = np.column_stack([rng.uniform(0, 500, 478), rng.uniform(0, 400, 478), rng.normal(size=478)])
    Lf = L.copy()
    Lf[:, 0] = 500 - L[:, 0]
    Lf = Lf[SYMMETRY_PERM]
    assert np.allclose(mirror_landmarks(Lf, 500), L)


# ------------------------------------------------------------------------------------------------ visibility
def test_visibility_self_occlusion_synthetic():
    C = canonical_head_frame_mm()
    def proj(yaw_deg):
        a = np.radians(yaw_deg)
        R = np.array([[np.cos(a), 0, -np.sin(a)], [0, 1, 0], [np.sin(a), 0, np.cos(a)]])
        P = C @ R.T
        L = np.zeros((478, 3))
        L[:468] = P * 4.0 + [500, 500, 0]
        L[468:] = L[33]
        return L
    v0 = estimate_visibility(proj(0))
    assert np.median(v0[:468]) > 0.9 and v0[4] > 0.95
    v60 = estimate_visibility(proj(60))
    # one side of the face turns away: one cheek-oval point hidden, the other visible
    lo, hi = sorted([v60[234], v60[454]])
    assert lo < 0.3 and hi > 0.9
    assert (v60 < 0.5).sum() > (v0 < 0.5).sum() + 40


# ------------------------------------------------------------------------------------------------ detection
@needs_model
def test_detect_bundled_face_with_tta():
    from aesthetica.detect import detect_faces
    rgb = _face_rgb()
    faces = detect_faces(_img(rgb), tta=6)
    assert len(faces) == 1
    f = faces[0]
    assert f.n_faces_in_image == 1 and f.face_index == 0
    assert f.landmarks.shape == (478, 3) and f.landmark_sd.shape == (478, 2)
    assert f.landmark_samples.ndim == 3 and f.landmark_samples.shape[1:] == (478, 3)
    assert 4 <= len(f.landmark_samples) <= 6
    assert np.isfinite(f.landmark_sd).all() and 0 < np.median(f.landmark_sd) < 2.0
    assert np.allclose(f.landmarks, f.landmark_samples.mean(0))
    assert f.visibility.shape == (478,) and np.median(f.visibility) > 0.8
    assert len(f.blendshapes) == 52 and f.mp_transform.shape == (4, 4)
    x0, y0, x1, y1 = f.bbox
    assert 0 <= x0 < x1 <= 320 and 0 <= y0 < y1 <= 320
    assert f.meta["tta"]["refined"] is True
    flips = [p["flip"] for p in f.meta["tta"]["passes"]]
    assert any(flips) and not all(flips)


@needs_model
def test_tta_disabled_and_deterministic():
    from aesthetica.detect import detect_faces
    rgb = _face_rgb()
    f1 = detect_faces(_img(rgb), tta=1)[0]
    assert np.isnan(f1.landmark_sd).all() and f1.landmark_samples.shape == (1, 478, 3)
    a = detect_faces(_img(rgb), tta=4)[0]
    b = detect_faces(_img(rgb), tta=4)[0]
    assert np.allclose(a.landmarks, b.landmarks)


@needs_model
def test_flip_consistency_on_real_detector():
    """Detect on the image and its mirror; mirroring back with the permutation must agree to ~1-3 % IOD,
    while the identity mapping is off by tens of percent (verifies the permutation incl. iris)."""
    from aesthetica.detect.landmarker import run_landmarker
    rgb = _face_rgb()
    A = run_landmarker(rgb)[0].landmarks
    B = run_landmarker(np.ascontiguousarray(rgb[:, ::-1]))[0].landmarks
    iod = np.linalg.norm(A[33, :2] - A[263, :2])
    Bm = mirror_landmarks(B, rgb.shape[1])
    err_perm = np.linalg.norm(A[:, :2] - Bm[:, :2], axis=1) / iod
    Bid = B.copy()
    Bid[:, 0] = rgb.shape[1] - B[:, 0]
    err_id = np.linalg.norm(A[:, :2] - Bid[:, :2], axis=1) / iod
    assert err_perm.mean() < 0.03 and err_id.mean() > 0.2
    assert err_perm[468:].max() < 0.05


@needs_model
def test_no_face_returns_empty():
    from aesthetica.detect import detect_faces
    rng = np.random.default_rng(3)
    noise = rng.integers(0, 255, (480, 640, 3), dtype=np.uint8)
    assert detect_faces(_img(noise), tta=2) == []
    gray = np.full((300, 300, 3), 128, np.uint8)
    assert detect_faces(_img(gray), tta=2) == []


@needs_model
def test_two_faces_sorted_by_size():
    from aesthetica.detect import detect_faces
    big = _face_rgb()
    small = np.asarray(Image.fromarray(big).resize((200, 200)))
    canvas = np.full((320, 560, 3), 150, np.uint8)
    canvas[:, :320] = big
    canvas[60:260, 340:540] = small
    faces = detect_faces(_img(canvas), tta=2)
    assert len(faces) == 2
    assert all(f.n_faces_in_image == 2 for f in faces)
    assert faces[0].bbox[0] < 320 <= faces[1].bbox[0]           # the larger (left) face first
    assert faces[1].meta["relative_area"] < 0.6
    assert np.isnan(faces[1].landmark_sd).all()                 # secondary faces: refinement only by default


@needs_model
def test_small_face_in_large_image():
    from aesthetica.detect import detect_faces
    face = np.asarray(Image.fromarray(_face_rgb()).resize((150, 150), Image.LANCZOS))
    canvas = np.full((2400, 3200, 3), 120, np.uint8)
    canvas[1700:1850, 2600:2750] = face
    faces = detect_faces(_img(canvas), tta=2)
    assert len(faces) == 1
    x0, y0, x1, y1 = faces[0].bbox
    assert 2590 < (x0 + x1) / 2 < 2760 and 1690 < (y0 + y1) / 2 < 1860


@needs_model
def test_grayscale_face():
    from aesthetica.detect import detect_faces
    g = np.asarray(Image.fromarray(_face_rgb()).convert("L").convert("RGB"))
    assert len(detect_faces(_img(g), tta=1)) == 1


@needs_model
def test_overlay_draws(tmp_path):
    from aesthetica.detect import detect_faces
    from aesthetica.detect.overlay import draw_overlay
    rgb = _face_rgb()
    faces = detect_faces(_img(rgb), tta=1)
    ov = draw_overlay(rgb, faces)
    assert ov.shape == rgb.shape and np.abs(ov.astype(int) - rgb.astype(int)).mean() > 1.0


# ------------------------------------------------------------------------------------------------ VAL-v1 fixes
@needs_model
def test_landmark_sd_inflation_applied_once():
    from aesthetica.detect import detect_faces
    from aesthetica.detect.faces import landmark_regions, landmark_sd_factors
    f = detect_faces(_img(_face_rgb()), tta=6)[0]
    infl = f.meta["landmark_sd_inflation"]
    assert infl["applied_to_samples"] is True and set(infl["factors"]) >= {"iris", "lips", "nose", "face_oval"}
    kf, table = landmark_sd_factors()
    assert np.allclose(f.landmark_sd, f.meta["landmark_sd_tta"] * kf[:, None])
    # sample spread scaled by the same factors around the (unchanged) mean
    raw_sd = f.meta["landmark_samples_tta"][:, :, :2].std(0, ddof=1)
    assert np.allclose(f.landmark_samples[:, :, :2].std(0, ddof=1), raw_sd * kf[:, None])
    assert np.allclose(f.landmarks, f.landmark_samples.mean(0))
    reg = landmark_regions()
    assert reg[468] == "iris" and reg[13] == "lips" and reg[234] == "face_oval"
    assert 2.9 < table["brows"] < 3.0 and 4.7 < table["other_mesh"] < 4.9   # VAL-v1 k95 x 4.50/3.61
    g = detect_faces(_img(_face_rgb()), tta=6, inflate_sd=False)[0]
    assert g.meta["landmark_sd_inflation"]["applied_to_samples"] is False


def test_lateral_decision_rules():
    from aesthetica.detect.lateral import decide
    good = {"tta_success": 1.0, "tta_max_dev_iod": 0.01, "symmetry": 0.8, "nose_silhouette": 0.2}
    assert not decide(good, 5.0)["profile"]
    assert decide({**good, "tta_success": 0.5}, 5.0)["misfit_suspected"]          # unstable re-detection
    assert decide({**good, "tta_max_dev_iod": 0.2}, 10.0)["misfit_suspected"]     # passes disagree
    assert not decide({**good, "tta_max_dev_iod": 0.08}, 48.0)["misfit_suspected"]  # large yaw: deviation expected
    d = decide({**good, "symmetry": 0.05}, 3.0)
    assert d["misfit_suspected"] and d["asymmetric"] and d["profile"]           # "frontal" mesh on an ear
    assert not decide({**good, "symmetry": 0.05}, 30.0)["asymmetric"]           # symmetry only tested near-frontal
    s = decide(good, 56.0)
    assert s["profile"] and s["steep_yaw"] and not s["misfit_suspected"]       # genuine half-face fit


@needs_model
def test_mirror_symmetry_separates_face_from_misfit():
    from aesthetica.detect import detect_faces
    from aesthetica.detect.lateral import mirror_symmetry
    from aesthetica.geometry import estimate_camera_pose
    rgb = _face_rgb()
    f = detect_faces(_img(rgb), tta=4)[0]
    sym, n = mirror_symmetry(rgb, f.landmarks)
    assert sym > 0.5 and n > 100
    # doctor the image: subject's left half replaced by unrelated texture (mesh no longer on a symmetric face)
    bad = rgb.copy()
    xm = int(round(f.landmarks[168, 0]))
    rng = np.random.default_rng(0)
    bad[:, xm:] = (rng.normal(150, 40, bad[:, xm:].shape)).clip(0, 255).astype(np.uint8)
    sym_bad, _ = mirror_symmetry(bad, f.landmarks)
    assert sym_bad < 0.2
    f.meta.pop("lateral_features", None)
    img = _img(bad)
    pose = estimate_camera_pose(img, f)
    assert pose.view_class == "profile" and pose.meta["lateral"]["misfit_suspected"]
    assert not pose.meta["frontal_measurements_allowed"]
