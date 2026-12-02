"""Tests for aesthetica.geometry (intrinsics, PnP + focal search, iris distance, perspective, normalisation)."""
from __future__ import annotations

import io as pyio

import numpy as np
import pytest
from PIL import Image

from aesthetica.detect.faces import estimate_visibility
from aesthetica.geometry import (R_from_euler, estimate_camera_pose, euler_from_R, f35_to_fpx, focal_prior,
                                 normalize_face, normalize_roll_2d, view_class)
from aesthetica.geometry.intrinsics import FILM_DIAG_MM
from aesthetica.geometry.iris import HVID_MM, iris_observation
from aesthetica.geometry.pose import fit_pose, project
from aesthetica.geometry.shape import RIGID_IDS, canonical_shape, ipd_proxy
from aesthetica.types import FaceObservation, ImageInput


# ------------------------------------------------------------------------------------------------ helpers
class _Img:
    def __init__(self, W, H, exif=None):
        self.width, self.height, self.exif = W, H, exif or {}


def synth_face(yaw=0.0, pitch=0.0, roll=0.0, dist_mm=500.0, f=1500.0, W=1500, H=2000, noise=0.0, K=6,
               scale=1.0, blink=0.05, seed=0):
    """Project the canonical shape (scaled by ``scale``) with a known pose. Distance = camera to the head-frame
    origin along z. Returns (FaceObservation, R, t)."""
    X = canonical_shape() * scale
    R = R_from_euler(yaw, pitch, roll)
    t = np.array([0.0, 0.0, dist_mm])
    uv = project(X, R, t, f, W / 2, H / 2)
    Zc = (X @ R.T + t)[:, 2]
    zref = Zc[RIGID_IDS].mean()
    L = np.column_stack([uv, (Zc - zref) * f / zref])
    rng = np.random.default_rng(seed)
    S = L[None] + np.concatenate([rng.normal(0, noise, (K, 478, 2)), np.zeros((K, 478, 1))], axis=2) if noise else \
        np.repeat(L[None], K, axis=0)
    Lm = S.mean(0)
    sd = S[:, :, :2].std(0, ddof=1) if (noise and K > 1) else np.full((478, 2), np.nan)
    bb = (Lm[:468, 0].min(), Lm[:468, 1].min(), Lm[:468, 0].max(), Lm[:468, 1].max())
    face = FaceObservation(input_id="s", face_index=0, n_faces_in_image=1, bbox=bb, landmarks=Lm, landmark_sd=sd,
                           landmark_samples=S, visibility=estimate_visibility(Lm),
                           blendshapes={"eyeBlinkLeft": blink, "eyeBlinkRight": blink}, meta={})
    return face, R, t


# ------------------------------------------------------------------------------------------------ conventions
@pytest.mark.parametrize("ang", [(30, 0, 0), (0, 20, 0), (0, 0, 15), (25, -10, 7), (-40, 12, -5)])
def test_euler_roundtrip(ang):
    assert np.allclose(euler_from_R(R_from_euler(*ang)), ang, atol=1e-9)


def test_sign_conventions():
    nose = np.array([0.0, 0.0, -1.0])        # head-frame direction out of the face (towards a frontal camera)
    assert (R_from_euler(30, 0, 0) @ nose)[0] > 0     # yaw+: nose points to image right
    assert (R_from_euler(0, 20, 0) @ nose)[1] > 0     # pitch+: nose points down (chin down)
    up = np.array([0.0, -1.0, 0.0])
    assert (R_from_euler(0, 0, 15) @ up)[0] < 0       # roll+: head top towards image left (CCW on screen)


def test_view_class_thresholds():
    assert [view_class(a) for a in (5, 15, 45, 75)] == ["frontal", "near_frontal", "oblique", "profile"]


# ------------------------------------------------------------------------------------------------ intrinsics
def test_exif_focal_basic():
    pr = focal_prior({"focal_35mm": 26.0}, 3024, 4032)
    s = pr.summary()
    assert pr.source == "exif" and abs(s["median"] - 26.0) < 0.3
    assert abs(f35_to_fpx(26.0, 3024, 4032) - 26.0 * 5040 / FILM_DIAG_MM) < 1e-6
    assert abs(pr.grid_fpx[np.argmax(pr.pmf)] / f35_to_fpx(26, 3024, 4032) - 1) < 0.03


def test_exif_resize_keeps_angle():
    # EXIF dims 4032x3024 (landscape storage, orientation 6) -> displayed 3024x4032 resized to 756x1008
    pr = focal_prior({"focal_35mm": 26.0, "exif_pixel_width": 4032, "exif_pixel_height": 3024, "orientation": 6},
                     756, 1008)
    assert not pr.pp_uncertain and abs(pr.summary()["median"] - 26.0) < 0.3


def test_exif_crop_detected():
    pr = focal_prior({"focal_35mm": 26.0, "exif_pixel_width": 4032, "exif_pixel_height": 3024}, 3024, 3024)
    assert pr.pp_uncertain
    # f_px must refer to the original 4032x3024 frame
    fpx = pr.summary()["median"] * pr.diag_px / FILM_DIAG_MM
    assert abs(fpx / f35_to_fpx(26.0, 4032, 3024) - 1) < 0.02


def test_digital_zoom_mixture_bimodal():
    pr = focal_prior({"focal_35mm": 26.0, "digital_zoom": 2.0}, 3000, 4000)
    g, p = pr.grid_f35, pr.pmf
    m1, m2 = p[np.argmin(abs(g - 26))], p[np.argmin(abs(g - 52))]
    mid = p[np.argmin(abs(g - 37))]
    assert pr.source == "exif_mixture" and m1 > 10 * mid and m2 > 10 * mid


def test_focal_from_mm_and_focal_plane():
    # 50 mm lens on a full-frame sensor (36x24 mm, 6000x4000 px -> 6000/36 px per mm = 4233.3 px/inch)
    ex = {"focal_mm": 50.0, "focal_plane_x_res": 6000 / 36 * 25.4, "focal_plane_res_unit": 2,
          "exif_pixel_width": 6000, "exif_pixel_height": 4000}
    pr = focal_prior(ex, 6000, 4000)
    assert pr.source == "exif" and abs(pr.summary()["median"] - 50.0) < 1.0


def test_prior_without_exif_is_broad_and_hinted():
    pr = focal_prior({}, 1000, 1000)
    s = pr.summary()
    assert pr.source == "prior" and s["lo95"] < 20 and s["hi95"] > 100
    front = focal_prior({"make": "Apple", "model": "iPhone 14", "lens_model": "iPhone 14 front camera 2.71mm f/1.9"},
                        1000, 1000).summary()
    assert 20 < front["median"] < 30 and front["hi95"] < 40


def test_phone_square_crop_mixture():
    pr = focal_prior({"focal_35mm": 26.0, "make": "Apple", "model": "iPhone 13"}, 1080, 1080)
    assert pr.source == "exif_mixture" and pr.pp_uncertain and len(pr.components) == 2


# ------------------------------------------------------------------------------------------------ PnP
@pytest.mark.parametrize("ang", [(0, 0, 0), (25, -10, 5), (-35, 8, -6)])
def test_fit_pose_exact(ang):
    X = canonical_shape()[RIGID_IDS]
    R = R_from_euler(*ang)
    t = np.array([15.0, -20.0, 400.0])
    uv = project(X, R, t, 1200.0, 640, 480)
    r = fit_pose(uv, X, np.ones(len(X)), 1200.0, 640, 480)
    assert np.allclose(euler_from_R(r["R"]), ang, atol=1e-4) and np.allclose(r["t"], t, atol=1e-2)
    assert r["rmse_px"] < 1e-4


def test_estimate_pose_synthetic_with_exif():
    W, H, f = 1500, 2000, 1500.0
    face, R, t = synth_face(yaw=20, pitch=-8, roll=4, dist_mm=450, f=f, W=W, H=H, noise=0.3)
    img = _Img(W, H, {"focal_35mm": f * FILM_DIAG_MM / np.hypot(W, H)})
    pose = estimate_camera_pose(img, face)
    assert abs(pose.yaw - 20) < 0.7 and abs(pose.pitch + 8) < 0.7 and abs(pose.roll - 4) < 0.3
    assert pose.f35_source == "exif" and abs(pose.f_px / f - 1) < 0.02
    assert pose.view_class == "oblique"
    assert all(0 < s < 5 for s in pose.pose_sd)
    # distance: canonical-size face, iris visible -> close to the true camera-nose distance
    nose_true = np.linalg.norm(R @ canonical_shape()[4] + t) / 1000.0
    assert abs(pose.distance_m["est"] / nose_true - 1) < 0.05
    assert pose.distance_m["method"] == "iris+exif"
    assert pose.distance_m["lo"] < nose_true < pose.distance_m["hi"]


def test_focal_identifiable_for_exact_shape_close_range():
    """With the *true* 3D shape and strong perspective (0.3 m) the profile likelihood pins the focal length."""
    W, H, f = 1500, 2000, 1400.0
    face, _, _ = synth_face(dist_mm=330, f=f, W=W, H=H, noise=0.2, yaw=15)
    pose = estimate_camera_pose(_Img(W, H), face)
    prof = pose.meta["focal"]
    fbest = prof["profile_f35"][int(np.argmin(prof["profile_rel_sse"]))] * np.hypot(W, H) / FILM_DIAG_MM
    assert abs(fbest / f - 1) < 0.15
    assert pose.f35_source in ("fit", "prior")


def test_perspective_strength_scales_with_distance():
    W, H, f = 1500, 2000, 1500.0
    vals = {}
    for d in (300.0, 3000.0):
        face, _, _ = synth_face(dist_mm=d, f=f, W=W, H=H)
        pose = estimate_camera_pose(_Img(W, H, {"focal_35mm": f * FILM_DIAG_MM / np.hypot(W, H)}), face)
        vals[d] = pose.perspective_strength
    assert 15 < vals[300.0]["nose_magnification_pct"] < 45       # Ward 2018: ~30 % at 12 in
    assert vals[3000.0]["nose_magnification_pct"] < 4
    assert vals[300.0]["lo"] <= vals[300.0]["depth_to_distance"] <= vals[300.0]["hi"]


# ------------------------------------------------------------------------------------------------ iris
def test_iris_gates_and_distance():
    W, H, f = 1500, 2000, 1500.0
    face, R, t = synth_face(dist_mm=400, f=f, W=W, H=H, noise=0.2)
    obs = iris_observation(face, 0.0)
    assert obs["valid"] and obs["n_eyes"] == 2
    z_iris_true = (R @ canonical_shape()[468] + t)[2]
    assert abs(f * HVID_MM / obs["diameter_px"] / z_iris_true - 1) < 0.02
    closed, _, _ = synth_face(dist_mm=400, f=f, W=W, H=H, blink=0.9)
    o2 = iris_observation(closed, 0.0)
    assert not o2["valid"] and any("closed" in r for r in o2["reasons"])
    far, _, _ = synth_face(dist_mm=3000, f=f, W=W, H=H)
    o3 = iris_observation(far, 0.0)
    assert not o3["valid"] and any("px <" in r for r in o3["reasons"])


def test_distance_without_iris_falls_back_to_model_size():
    W, H, f = 1500, 2000, 1500.0
    face, _, _ = synth_face(dist_mm=600, f=f, W=W, H=H, blink=0.95, scale=1.06)
    pose = estimate_camera_pose(_Img(W, H, {"focal_35mm": f * FILM_DIAG_MM / np.hypot(W, H)}), face)
    assert pose.distance_m["method"] == "fit"
    # a 6 % larger head looks 6 % closer under the average-size assumption; interval covers the truth
    assert pose.distance_m["lo"] < 0.6 * 1.0 < pose.distance_m["hi"] * 1.2


# ------------------------------------------------------------------------------------------------ normalisation
@pytest.mark.parametrize("yaw,d", [(0, 300.0), (30, 350.0), (-25, 1500.0)])
def test_normalize_recovers_frontal_shape(yaw, d):
    """Exact projections of the canonical shape must normalise back to the canonical frontal shape."""
    W, H, f = 1500, 2000, 1500.0
    face, _, _ = synth_face(yaw=yaw, pitch=6, roll=-3, dist_mm=d, f=f, W=W, H=H)
    pose = estimate_camera_pose(_Img(W, H, {"focal_35mm": f * FILM_DIAG_MM / np.hypot(W, H)}), face)
    nf = normalize_face(None, face, pose)
    C = canonical_shape()
    r, l = (C[33] + C[133]) / 2, (C[263] + C[362]) / 2
    ref = C - (r + l) / 2
    if nf.units == "mm":
        ref = ref * pose.distance_m["scale_factor_vs_canonical"]
    else:
        ref = ref / ipd_proxy(C)
    err = np.abs(nf.landmarks_frontal[:468, :2] - ref[:468, :2]).max()
    tol = 0.02 if nf.units == "mm" else 3e-3
    assert err < tol * (ipd_proxy(ref)), err
    assert nf.samples.shape[1:] == (478, 3) and nf.validated is False


def test_normalize_roll_2d():
    face, _, _ = synth_face(roll=20, dist_mm=2000)
    nf = normalize_roll_2d(face)
    L = nf.landmarks_frontal
    r, l = (L[33] + L[133]) / 2, (L[263] + L[362]) / 2
    assert abs(r[1] - l[1]) < 1e-9 and abs(np.linalg.norm(r[:2] - l[:2]) - 1) < 1e-9
    assert nf.method == "roll2d_v1" and nf.units == "ipd"


# ------------------------------------------------------------------------------------------------ real detector
def _model_ok():
    try:
        import os
        from aesthetica.detect.landmarker import _resolve_model
        return os.path.exists(_resolve_model())
    except Exception:
        return False


@pytest.mark.skipif(not _model_ok(), reason="model missing")
def test_geometry_on_detected_face():
    from aesthetica.detect import detect_faces
    from aesthetica.detect._selftest_image import jpeg_bytes
    rgb = np.asarray(Image.open(pyio.BytesIO(jpeg_bytes())).convert("RGB"))
    img = ImageInput("t", "image", "mem", rgb, {})
    face = detect_faces(img, tta=4)[0]
    pose = estimate_camera_pose(img, face)
    assert abs(pose.yaw) < 20 and abs(pose.roll) < 10 and pose.f35_source in ("prior", "fit")
    assert pose.distance_m["lo"] < pose.distance_m["est"] < pose.distance_m["hi"]
    nf = normalize_face(img, face, pose)
    assert nf.landmarks_frontal.shape == (478, 3) and np.isfinite(nf.landmarks_frontal).all()
    assert len(nf.samples) >= 4
