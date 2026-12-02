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
from aesthetica.geometry.calibration import CANONICAL_SCALE_PRIOR, MP_IRIS_OVER_ANATOMICAL
from aesthetica.geometry.iris import HVID_MM, iris_observation
from aesthetica.geometry.pose import fit_pose, project
from aesthetica.geometry.shape import RIGID_IDS, canonical_shape, ipd_proxy
from aesthetica.types import FaceObservation, ImageInput


# ------------------------------------------------------------------------------------------------ helpers
class _Img:
    def __init__(self, W, H, exif=None, rgb=None):
        self.width, self.height, self.exif = W, H, exif or {}
        self.rgb = rgb


def eye_image(face, W, H, closed=False):
    """Synthetic RGB: skin background, white sclera inside the eye polygons, dark iris disks (or skin if closed)."""
    import cv2
    from aesthetica.geometry.iris import _LEFT_EYE_POLY, _RIGHT_EYE_POLY
    rgb = np.full((H, W, 3), (190, 150, 130), np.uint8)
    L = face.landmarks
    for poly, c in ((_RIGHT_EYE_POLY, 468), (_LEFT_EYE_POLY, 473)):
        pts = np.round(L[list(poly), :2]).astype(np.int32)
        cv2.fillPoly(rgb, [pts], (190, 150, 130) if closed else (235, 235, 235))
        if not closed:
            r = np.linalg.norm(L[c + 1, :2] - L[c + 3, :2]) / 2
            cv2.circle(rgb, (int(round(L[c, 0])), int(round(L[c, 1]))), int(round(r)), (60, 45, 40), -1)
    return rgb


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


def test_exif_dims_match_is_trusted():
    pr = focal_prior({"focal_35mm": 26.0, "exif_pixel_width": 4032, "exif_pixel_height": 3024, "orientation": 6},
                     3024, 4032)
    assert pr.trusted and not pr.flags and pr.source == "exif"


def test_exif_smaller_than_exif_dims_untrusted():
    # resize or crop cannot be told apart -> untrusted, effective f35 bounded in [26, 26 x 4]
    pr = focal_prior({"focal_35mm": 26.0, "exif_pixel_width": 4032, "exif_pixel_height": 3024, "orientation": 6},
                     756, 1008)
    assert not pr.trusted and pr.flags[0]["id"] == "camera.exif_focal_untrusted"
    lo, hi = pr.flags[0]["evidence"]["effective_f35_bounds"]
    assert abs(lo - 26.0) < 1e-6 and abs(hi - 104.0) < 1e-6
    s = pr.summary()
    assert 25.0 < s["lo95"] and s["hi95"] < 110.0


def test_exif_crop_detected():
    pr = focal_prior({"focal_35mm": 26.0, "exif_pixel_width": 4032, "exif_pixel_height": 3024}, 3024, 3024)
    assert pr.pp_uncertain and not pr.trusted
    fpx = pr.summary()["median"] * pr.diag_px / FILM_DIAG_MM
    assert abs(fpx / f35_to_fpx(26.0, 4032, 3024) - 1) < 0.02   # pixel scale preserved by a pure crop


@pytest.mark.parametrize("exif,W,H,needle", [
    ({"focal_35mm": 26.0, "software": "Adobe Photoshop Lightroom Classic 13.1"}, 3000, 4000, "edited"),
    ({"focal_35mm": 26.0, "beauty_app": "facetune"}, 3000, 4000, "edited"),
    ({"focal_35mm": 26.0, "xmp_has_edit_history": True}, 3000, 4000, "XMP"),
    ({"focal_35mm": 26.0}, 1170, 2532, "screen"),
    ({"focal_35mm": 26.0}, 1080, 1350, "not a camera-native"),
])
def test_stale_exif_flags(exif, W, H, needle):
    pr = focal_prior(exif, W, H)
    assert not pr.trusted and pr.source == "exif_untrusted"
    assert any(needle in r for r in pr.flags[0]["evidence"]["reasons"])
    # cropping can only lengthen the focal: no mass well below the EXIF value
    assert pr.summary()["lo95"] > 26.0 * 0.95


def test_digital_zoom_mixture_bimodal():
    pr = focal_prior({"focal_35mm": 26.0, "digital_zoom": 2.0}, 3000, 4000)
    g, p = pr.grid_f35, pr.pmf
    m1, m2 = p[np.argmin(abs(g - 26))], p[np.argmin(abs(g - 52))]
    mid = p[np.argmin(abs(g - 37))]
    assert pr.source == "exif_untrusted" and not pr.trusted and m1 > 10 * mid and m2 > 10 * mid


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


def test_phone_square_is_native_mode():
    pr = focal_prior({"focal_35mm": 26.0, "make": "Apple", "model": "iPhone 13"}, 1080, 1080)
    assert pr.trusted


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
    img = _Img(W, H, {"focal_35mm": f * FILM_DIAG_MM / np.hypot(W, H)}, rgb=eye_image(face, W, H))
    pose = estimate_camera_pose(img, face)
    assert abs(pose.yaw - 20) < 0.7 and abs(pose.pitch + 8) < 0.7 and abs(pose.roll - 4) < 0.3
    assert pose.f35_source == "exif" and pose.meta["exif_trusted"] and abs(pose.f_px / f - 1) < 0.02
    assert pose.view_class == "oblique" and pose.meta["frontal_measurements_allowed"]
    assert all(0 < s < 5 for s in pose.pose_sd)
    # synthetic irises are drawn 11.7 mm wide (canonical) but MediaPipe-calibrated by /1.06, and the face-size prior
    # is 0.948 x canonical: the combined estimate must still bracket the truth
    nose_true = np.linalg.norm(R @ canonical_shape()[4] + t) / 1000.0
    assert pose.distance_m["numeric"] and pose.distance_m["method"] == "iris+exif"
    assert pose.distance_m["lo"] < nose_true < pose.distance_m["hi"]
    assert abs(pose.distance_m["est"] / nose_true - 1) < 0.10
    assert pose.meta["iris_scale"]["validated"] is False


def test_distance_withheld_without_trusted_exif():
    W, H, f = 1500, 2000, 1500.0
    face, _, _ = synth_face(dist_mm=600, f=f, W=W, H=H)
    pose = estimate_camera_pose(_Img(W, H), face)
    d = pose.distance_m
    assert d["est"] is None and d["numeric"] is False and d["lo"] < d["hi"]
    assert "class" in d and "interval_ratio_hi_lo" in d and d["method"].endswith("focal_prior")
    assert pose.meta["exif_trusted"] is False and pose.meta["distance_internal"]["est"] > 0
    # stale EXIF -> same policy + camera flag
    pose2 = estimate_camera_pose(_Img(W, H, {"focal_35mm": 26.0, "software": "Snapseed 2.0"}), face)
    assert pose2.distance_m["est"] is None and pose2.meta["camera_flags"][0]["id"] == "camera.exif_focal_untrusted"
    assert pose2.f35_source != "exif"


def test_pose_sd_inflation_and_frontal_exclusion_by_band():
    W, H, f = 1500, 2000, 1500.0
    ex = {"focal_35mm": f * FILM_DIAG_MM / np.hypot(W, H)}
    p10 = estimate_camera_pose(_Img(W, H, ex), synth_face(yaw=10, dist_mm=600, f=f, W=W, H=H)[0])
    p42 = estimate_camera_pose(_Img(W, H, ex), synth_face(yaw=42, dist_mm=600, f=f, W=W, H=H)[0])
    assert p10.meta["pose_sd_band"] == "|yaw|<20" and p10.meta["frontal_measurements_allowed"]
    assert p42.meta["pose_sd_band"].startswith("35<=") and p42.meta["yaw_is_lower_bound"]
    assert not p42.meta["frontal_measurements_allowed"] and p42.view_class in ("oblique", "profile")
    assert p42.pose_sd[0] >= 2.5 * 2.0 and p42.pose_sd[2] >= 2.4 * 1.0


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
    obs = iris_observation(face, 0.0, eye_image(face, W, H))
    assert obs["valid"] and obs["n_eyes"] == 2 and obs["correction_factor"] == MP_IRIS_OVER_ANATOMICAL
    e = obs["eyes"]["right"]
    assert abs(e["diameter_mp_px"] / e["diameter_px"] - 1.06) < 1e-9 and e["contrast_L"] > 30
    z_iris_true = (R @ canonical_shape()[468] + t)[2]
    # the synthetic iris is 11.7 mm in "MediaPipe units" -> after /1.06 it reads as 6 % further away
    assert abs(f * HVID_MM / obs["diameter_px"] / (z_iris_true * 1.06) - 1) < 0.02
    o_noimg = iris_observation(face, 0.0, None)
    assert not o_noimg["valid"] and any("contrast" in r for r in o_noimg["reasons"])
    o_closed_px = iris_observation(face, 0.0, eye_image(face, W, H, closed=True))   # lids/tinted lens: no contrast
    assert not o_closed_px["valid"] and any("contrast" in r for r in o_closed_px["reasons"])
    closed, _, _ = synth_face(dist_mm=400, f=f, W=W, H=H, blink=0.9)
    o2 = iris_observation(closed, 0.0, eye_image(closed, W, H))
    assert not o2["valid"] and any("closed" in r for r in o2["reasons"])
    far, _, _ = synth_face(dist_mm=3000, f=f, W=W, H=H)
    o3 = iris_observation(far, 0.0, eye_image(far, W, H))
    assert not o3["valid"] and any("px <" in r for r in o3["reasons"])
    # one eye failing -> no iris scale at all (both eyes must pass)
    img = eye_image(face, W, H)
    import cv2
    from aesthetica.geometry.iris import _LEFT_EYE_POLY
    cv2.fillPoly(img, [np.round(face.landmarks[list(_LEFT_EYE_POLY), :2]).astype(np.int32)], (40, 40, 40))
    o4 = iris_observation(face, 0.0, img)
    assert not o4["valid"] and o4["eyes"]["right"]["valid"] and not o4["eyes"]["left"]["valid"]


def test_iris_blocked_by_caller_and_face_size_prior():
    W, H, f = 1500, 2000, 1500.0
    face, R, t = synth_face(dist_mm=600, f=f, W=W, H=H)
    ex = {"focal_35mm": f * FILM_DIAG_MM / np.hypot(W, H)}
    pose = estimate_camera_pose(_Img(W, H, ex, rgb=eye_image(face, W, H)), face, iris_allowed=False,
                                iris_block_reasons=["quality: occlusion.glasses"])
    d = pose.distance_m
    assert d["method"] == "face_size+exif" and not d["iris_used"] and d["iris_blocked_by"]
    # canonical-size synthetic head, face-size prior 0.948 -> estimate ~5 % short, truth inside the interval
    nose_true = np.linalg.norm(R @ canonical_shape()[4] + t) / 1000.0
    assert abs(d["est"] / nose_true - CANONICAL_SCALE_PRIOR) < 0.04 and d["lo"] < nose_true < d["hi"]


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
    tol = 0.02 if nf.units == "mm" else 6e-3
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
    assert pose.distance_m["est"] is None and pose.distance_m["lo"] < pose.distance_m["hi"]
    assert pose.view_class != "profile" and not pose.meta["lateral"]["misfit_suspected"]
    assert pose.distance_m["iris"]["valid"]          # open eyes, visible sclera
    nf = normalize_face(img, face, pose)
    assert nf.landmarks_frontal.shape == (478, 3) and np.isfinite(nf.landmarks_frontal).all()
    assert len(nf.samples) >= 4 and nf.meta["samples_inflated"] is True
    env = nf.meta["validated_envelope"]
    assert env["inside"] is False and env["exif_trusted"] is False and not env["width_measures_ok"]
    img.exif = {"focal_35mm": 30.0}
    pose_ex = estimate_camera_pose(img, face)
    env2 = normalize_face(img, face, pose_ex).meta["validated_envelope"]
    assert env2["exif_trusted"] and env2["inside"] is True and pose_ex.distance_m["numeric"]


def test_validated_envelope_yaw_limit():
    W, H, f = 1500, 2000, 1500.0
    ex = {"focal_35mm": f * FILM_DIAG_MM / np.hypot(W, H)}
    face, _, _ = synth_face(yaw=40, dist_mm=800, f=f, W=W, H=H)
    pose = estimate_camera_pose(_Img(W, H, ex), face)
    env = normalize_face(None, face, pose).meta["validated_envelope"]
    assert env["inside"] is False and any("yaw" in r for r in env["reasons"])
