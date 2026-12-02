"""Tests for aesthetica.quality: monotonicity on synthetic degradations, detection of synthetic defects,
region-reliability logic, and robustness on odd inputs (no face, grayscale, tiny face, cropped face)."""
from __future__ import annotations

import io as pyio
import json

import cv2
import numpy as np
import pytest
from PIL import Image

from aesthetica.types import ImageInput, QualityIssue
from aesthetica.quality import assess
from aesthetica.quality.common import Context, config
from aesthetica.quality import sharpness as SH, noise as NZ, compression as CP, exposure as EX, expression as EP
from aesthetica.quality import lighting as LG
from aesthetica.quality.report import DetectorResult, combine_region_reliability


def _lm_ok() -> bool:
    try:
        from aesthetica.detect.landmarker import _resolve_model
        import os
        return os.path.exists(_resolve_model())
    except Exception:
        return False


def _seg_ok() -> bool:
    try:
        from aesthetica.segment.models import find_model
        find_model("selfie_multiclass_256x256.tflite")
        find_model("hair_segmenter.tflite")
        return True
    except Exception:
        return False


needs_lm = pytest.mark.skipif(not _lm_ok(), reason="face_landmarker.task not installed")
needs_seg = pytest.mark.skipif(not (_lm_ok() and _seg_ok()), reason="segmentation models not installed")


def _img(rgb, exif=None):
    return ImageInput("t", "image", "mem", np.ascontiguousarray(rgb), exif or {})


@pytest.fixture(scope="module")
def face_img():
    """Bundled synthetic StyleGAN2 face (core self-test image), upsampled to 640 px (IPD ~ 140 px)."""
    from aesthetica.detect._selftest_image import jpeg_bytes
    from aesthetica.detect import detect_faces
    rgb = np.asarray(Image.open(pyio.BytesIO(jpeg_bytes())).convert("RGB"))
    rgb = np.ascontiguousarray(np.asarray(Image.fromarray(rgb).resize((640, 640), Image.BICUBIC)))
    faces = detect_faces(_img(rgb), tta=0)
    assert faces
    return rgb, faces[0]


def _ctx(rgb, face, masks=None, exif=None):
    return Context(_img(rgb, exif), face, None, masks, config())


# ----------------------------------------------------------------------------------- pure logic
def test_region_reliability_logic_is_region_specific():
    cfg = config()
    light = DetectorResult("lighting", "measured")
    light.add_issue(id="light.harsh_side", type="light.harsh_side", detection="measured",
                    penalty_by_region={"skin": 0.6, "cheekbones": 0.4, "eyes": 0.02}, evidence={},
                    affected_measurements=["skin_texture"], impact="x")
    hair = DetectorResult("occlusion", "reliable_detection")
    hair.add_issue(id="occlusion.hair.forehead", type="occlusion.hair", detection="reliable_detection",
                   penalty_by_region={"forehead": 0.95, "hairline": 0.95}, evidence={},
                   affected_measurements=["vertical_ratio"], impact="y")
    rr = combine_region_reliability([light, hair], cfg, True)
    assert rr["eyes"]["label"] == "high" and rr["eyes"]["score"] > 0.95     # lighting barely touches eye geometry
    assert rr["skin"]["label"] in ("low", "unusable")                       # but kills skin evaluation
    assert rr["forehead"]["label"] == "unusable" and rr["hairline"]["label"] == "unusable"
    assert rr["nose"]["score"] == 1.0 and rr["nose"]["reasons"] == []
    assert any("occlusion.hair.forehead" in r for r in rr["forehead"]["reasons"])
    # severity uses region importance: losing the neck is less severe than losing the eyes
    d = DetectorResult("x", "measured")
    a = d.add_issue(id="a", type="a", detection="measured", penalty_by_region={"neck": 0.9}, evidence={},
                    affected_measurements=[], impact="")
    b = d.add_issue(id="b", type="b", detection="measured", penalty_by_region={"eyes": 0.9}, evidence={},
                    affected_measurements=[], impact="")
    order = ["info", "minor", "moderate", "major", "critical"]
    assert order.index(a.severity) < order.index(b.severity)


def test_expression_classifier_states():
    cfg = config()["expression"]
    geo = {"eye_aspect_r": 0.3, "eye_aspect_l": 0.3, "lip_gap_rel": 0.0, "mouth_width_rel": 1.5,
           "mouth_corner_lift_rel": 0.0, "brow_eye_rel": 0.3, "brow_gap_rel": 0.6}
    neutral = EP.classify({"mouthSmileLeft": 0.02, "mouthSmileRight": 0.03, "jawOpen": 0.01}, geo, cfg)
    assert neutral["state"] == "neutral" and not neutral["states"]
    smile = EP.classify({"mouthSmileLeft": 0.8, "mouthSmileRight": 0.8}, dict(geo, mouth_corner_lift_rel=0.05), cfg)
    assert "broad_smile" in smile["states"] and smile["states"]["broad_smile"]["detection"] == "reliable_detection"
    closed = EP.classify({"eyeBlinkLeft": 0.9, "eyeBlinkRight": 0.92}, dict(geo, eye_aspect_r=0.03, eye_aspect_l=0.04), cfg)
    assert closed["states"]["eyes_closed"]["both"] and closed["states"]["eyes_closed"]["detection"] == "reliable_detection"
    wink = EP.classify({"eyeBlinkLeft": 0.9, "eyeBlinkRight": 0.05}, dict(geo, eye_aspect_l=0.03), cfg)
    assert wink["states"]["eyes_closed"]["sides"] == ["l"] and "asymmetric" in wink["states"]
    opened = EP.classify({"jawOpen": 0.6}, dict(geo, lip_gap_rel=0.15), cfg)
    assert "open_mouth" in opened["states"]
    # COMPROMISES lists which regions/measurements each state affects
    regions, tags, _ = EP.COMPROMISES["smile"]
    assert regions["lips"] > regions["eyes"] and "vertical_ratio" in tags


def test_light_fit_recovers_synthetic_lambertian_direction():
    rng = np.random.default_rng(0)
    n = rng.normal(size=(5000, 3))
    n[:, 2] = np.abs(n[:, 2]) + 0.3                    # camera-facing hemisphere, like a face
    n /= np.linalg.norm(n, axis=1, keepdims=True)
    for az, el in ((-50, 20), (0, 45), (35, -10)):
        a, e = np.radians(az), np.radians(el)
        l = np.array([np.cos(e) * np.sin(a), np.sin(e), np.cos(e) * np.cos(a)])
        y = 0.1 + 0.6 * np.maximum(0, n @ l) + rng.normal(0, 0.01, len(n))
        fit = LG.fit_light(n, y, np.ones(len(n)))
        err = np.degrees(np.arccos(np.clip(fit["dir"] @ l, -1, 1)))
        assert err < 3.0, (az, el, err)
        assert abs(fit["ambient"] - 0.1) < 0.03


# ----------------------------------------------------------------------------------- monotonicity
@needs_lm
def test_blur_monotonic(face_img):
    rgb, face = face_img
    iod = _ctx(rgb, face).iod
    sig, score = [], []
    for s in (0, 1.0, 2.0, 3.0, 5.0):
        b = rgb if s == 0 else cv2.GaussianBlur(rgb, (0, 0), s * iod / 100)
        v = SH.assess_sharpness(_ctx(b, face)).values
        sig.append(v["sigma_canon_px"])
        score.append(v["sharpness_score"])
    assert all(b > a for a, b in zip(sig, sig[1:])), sig
    assert all(b <= a for a, b in zip(score, score[1:])), score
    r = SH.assess_sharpness(_ctx(cv2.GaussianBlur(rgb, (0, 0), 5 * iod / 100), face))
    assert any(i.type in ("integrity.blur", "integrity.motion_blur") for i in r.issues)


@needs_lm
def test_motion_blur_direction(face_img):
    rgb, face = face_img
    iod = _ctx(rgb, face).iod
    L = int(round(10 * iod / 100)) | 1
    K = np.zeros((L, L), np.float32)
    K[L // 2, :] = 1.0 / L                              # horizontal motion
    v = SH.assess_sharpness(_ctx(cv2.filter2D(rgb, -1, K), face)).values
    assert v["anisotropy"] > config()["sharpness"]["motion_anisotropy"]
    assert min(v["motion_direction_deg"], 180 - v["motion_direction_deg"]) < 15


@needs_lm
def test_noise_monotonic(face_img):
    rgb, face = face_img
    est = []
    for sd in (0, 3, 6, 12):
        n = rgb if sd == 0 else np.clip(rgb + np.random.default_rng(sd).normal(0, sd, rgb.shape), 0, 255).astype(np.uint8)
        est.append(NZ.assess_noise(_ctx(n, face)).values["noise_sd_luma"])
    assert all(b > a for a, b in zip(est, est[1:])), est


def test_jpeg_blockiness_monotonic_and_detected():
    rng = np.random.default_rng(1)
    base = cv2.GaussianBlur((rng.random((384, 384)) * 255).astype(np.uint8), (0, 0), 3)
    base = cv2.cvtColor(cv2.normalize(base, None, 0, 255, cv2.NORM_MINMAX), cv2.COLOR_GRAY2RGB)
    ratios = []
    for q in (95, 60, 30, 10):
        enc = cv2.imencode(".jpg", base, [cv2.IMWRITE_JPEG_QUALITY, q])[1]
        dec = cv2.imdecode(enc, 1)
        ratios.append(CP.blockiness(dec[..., 1].astype(np.float32))["ratio"])
    assert all(b > a for a, b in zip(ratios, ratios[1:])), ratios
    assert CP.blockiness(base[..., 1].astype(np.float32))["ratio"] < config()["compression"]["grid_ratio_detect"]
    assert ratios[-1] > config()["compression"]["grid_ratio_detect"]
    # a PNG that carries a JPEG grid is reported as (suspected) recompression
    dec = cv2.cvtColor(cv2.imdecode(cv2.imencode(".jpg", base, [cv2.IMWRITE_JPEG_QUALITY, 15])[1], 1), cv2.COLOR_BGR2RGB)
    rep = assess(_img(dec, {"file_format": "png"}), None, None, None)
    rec = rep.issue("integrity.recompression")
    assert rec is not None and rec.detection == "suspected"


@needs_lm
def test_exposure_detection(face_img):
    rgb, face = face_img
    lin = (rgb / 255.0) ** 2.2
    bright = (np.clip(lin * 2 ** 2.5, 0, 1) ** (1 / 2.2) * 255).astype(np.uint8)
    dark = (np.clip(lin * 2 ** -4, 0, 1) ** (1 / 2.2) * 255).astype(np.uint8)
    rb = EX.assess_exposure(_ctx(bright, face))
    rd = EX.assess_exposure(_ctx(dark, face))
    r0 = EX.assess_exposure(_ctx(rgb, face))
    assert any(i.type == "exposure.over" for i in rb.issues)
    assert any(i.type == "exposure.under" for i in rd.issues)
    assert not any(i.type.startswith("exposure.") for i in r0.issues)
    assert rb.values["skin_clip_high_frac"] > r0.values["skin_clip_high_frac"]


# ----------------------------------------------------------------------------------- robustness / odd inputs
def test_no_face_still_reports_image_metrics():
    rng = np.random.default_rng(2)
    rgb = (cv2.GaussianBlur(rng.random((300, 400, 3)).astype(np.float32), (0, 0), 4) * 255).astype(np.uint8)
    rep = assess(_img(rgb), None, None, None)
    assert rep.face_detected is False and rep.overall_label == "insufficient"
    assert rep.issue("face.not_detected").severity == "critical"
    assert all(v["label"] == "unusable" for v in rep.region_reliability.values())
    for det in ("sharpness", "noise", "exposure", "compression", "resolution"):
        assert det in rep.metrics and rep.metrics[det]["detection"] != "error", det
    assert "image_mean_Y" in rep.metrics["exposure"]["values"]
    json.dumps(rep.to_dict())


@needs_seg
def test_full_assess_contract_and_json(face_img):
    from aesthetica.segment import segment
    rgb, face = face_img
    masks = segment(_img(rgb), face)
    rep = assess(_img(rgb), face, None, masks)
    d = rep.to_dict()
    json.dumps(d)
    assert rep.face_detected and rep.overall_label in ("good", "usable_with_limitations", "limited", "insufficient")
    errors = {k: v for k, v in rep.metrics.items() if isinstance(v, dict) and v.get("detection") == "error"}
    assert not errors, errors
    from aesthetica.types import REGIONS
    assert set(rep.region_reliability) == set(REGIONS)
    for i in rep.issues:
        assert isinstance(i, QualityIssue)
        assert i.detection in ("measured", "reliable_detection", "suspected")
        assert i.severity in ("info", "minor", "moderate", "major", "critical")
        assert i.impact
    for det, m in rep.metrics.items():
        if not det.startswith("_"):
            assert m["detection"] in ("measured", "reliable_detection", "suspected", "not_assessable"), det
    # also works with masks=None (landmark regions only) and with a plain dict of full-size masks
    rep2 = assess(_img(rgb), face, None, None)
    assert not [k for k, v in rep2.metrics.items() if isinstance(v, dict) and v.get("detection") == "error"]
    plain = {k: masks[k] for k in ("face_skin", "hair", "background", "body_skin", "clothes", "other")}
    rep3 = assess(_img(rgb), face, None, plain)
    assert not [k for k, v in rep3.metrics.items() if isinstance(v, dict) and v.get("detection") == "error"]


@needs_seg
def test_grayscale_input(face_img):
    from aesthetica.segment import segment
    rgb, face = face_img
    g = np.repeat(rgb.mean(axis=2, keepdims=True), 3, axis=2).astype(np.uint8)
    rep = assess(_img(g), face, None, segment(_img(g), face))
    assert rep.issue("colour.grayscale") is not None
    assert rep.region_reliability["skin"]["score"] < rep.region_reliability["nose"]["score"]
    assert not [k for k, v in rep.metrics.items() if isinstance(v, dict) and v.get("detection") == "error"]


@needs_lm
def test_tiny_face_lowers_geometry_reliability(face_img):
    from aesthetica.detect import detect_faces
    rgb, face = face_img
    small = cv2.resize(rgb, (130, 130), interpolation=cv2.INTER_AREA)   # IPD ~ 28 px
    fs = detect_faces(_img(small), tta=0)
    if not fs:
        pytest.skip("landmarker did not detect the tiny face")
    rep_s = assess(_img(small), fs[0], None, None)
    rep_b = assess(_img(rgb), face, None, None)
    assert rep_s.issue("landmarks.reduced_precision") is not None      # geometry: expected landmark scatter
    assert rep_s.issue("resolution.low_texture") is not None           # texture: pixels per mm
    assert rep_s.region_reliability["eyes"]["score"] < rep_b.region_reliability["eyes"]["score"]
    assert rep_s.region_reliability["skin"]["label"] in ("low", "unusable")


@needs_lm
def test_cropped_face_reports_affected_regions(face_img):
    from aesthetica.detect import detect_faces
    rgb, face = face_img
    P = face.landmarks
    cut = int((P[13, 1] + P[152, 1]) / 2)               # crop through the chin
    crop = np.ascontiguousarray(rgb[:cut])
    fs = detect_faces(_img(crop), tta=0)
    if not fs:
        pytest.skip("landmarker did not detect the cropped face")
    rep = assess(_img(crop), fs[0], None, None)
    ids = [i.id for i in rep.issues]
    assert "occlusion.cropped.chin" in ids
    chin = rep.issue("occlusion.cropped.chin")
    assert chin.detection == "measured" and "chin" in chin.affected_regions
    assert rep.region_reliability["chin"]["score"] < rep.region_reliability["eyes"]["score"]


@needs_lm
def test_view_issues_from_camera_pose(face_img):
    from aesthetica.types import CameraPose
    from aesthetica.quality.view import assess_view
    rgb, face = face_img

    def pose(yaw, pitch=0.0, dist=1.2):
        return CameraPose(f_px=1000, f_px_sd=50, f35=None, f35_source="prior", cx=320, cy=320, yaw=yaw, pitch=pitch,
                          roll=0.0, pose_sd=(1, 1, 1), distance_m={"est": dist, "lo": dist * 0.9, "hi": dist * 1.1,
                                                                     "method": "prior"},
                          perspective_strength={}, view_class="", reprojection_rmse_px=1.0)
    ctx = lambda p: Context(_img(rgb), face, p, None, config())
    r0 = assess_view(ctx(pose(2)))
    assert r0.values["view_class"] == "frontal" and [i.id for i in r0.issues] == ["view.no_profile"]
    r1 = assess_view(ctx(pose(35)))
    yaw = next(i for i in r1.issues if i.id == "pose.yaw")
    assert r1.region_penalties["pose.yaw"]["cheekbones"] > r1.region_penalties["pose.yaw"].get("lips", 0)
    assert "frontal_horizontal_ratio" in yaw.affected_measurements
    r2 = assess_view(ctx(pose(0, pitch=25)))
    assert any(i.id == "pose.pitch" for i in r2.issues)
    r3 = assess_view(ctx(pose(0, dist=0.3)))
    close = next(i for i in r3.issues if i.id == "camera.close_distance")
    assert r3.region_penalties[close.id]["nose"] > r3.region_penalties[close.id].get("eyes", 0)


@needs_lm
def test_eye_state_cues_and_conflict(face_img):
    """Open eyes: model + appearance agree. Painting skin over the eye openings (a closed-looking eye the landmark
    model still draws as open) must not be reported as a confidently open eye."""
    from aesthetica.quality.eyes import eye_state
    from aesthetica.segment import regions as R
    rgb, face = face_img
    es = eye_state(_ctx(rgb, face))
    for side in ("r", "l"):
        assert es[side]["state"] == "open", es[side]
        assert es[side]["votes"]["model"] == "open"
    # cover both eye openings with surrounding skin colour
    polys = R.region_polygons(face.landmarks)
    painted = rgb.copy()
    for name in ("eye_r", "eye_l"):
        m = np.zeros(rgb.shape[:2], np.uint8)
        cv2.fillPoly(m, [np.round(polys[name][0]).astype(np.int32)], 1)
        m = cv2.dilate(m, np.ones((5, 5), np.uint8))
        ys, xs = np.nonzero(m)
        skin = rgb[int(ys.max()) + 6: int(ys.max()) + 14, int(xs.min()): int(xs.max())].reshape(-1, 3).mean(0)
        painted[m > 0] = skin.astype(np.uint8)
    es2 = eye_state(_ctx(painted, face))          # same landmarks: the 'model' still says open
    for side in ("r", "l"):
        assert es2[side]["votes"]["appearance"] == "closed", es2[side]
        assert es2[side]["state"] in ("uncertain", "closed")
