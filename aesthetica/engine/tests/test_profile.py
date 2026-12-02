"""Tests for aesthetica.profile (lateral-view silhouette analysis)."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from aesthetica.profile import curve as C
from aesthetica.profile import landmarks as PL
from aesthetica.profile import measures as M
from aesthetica.types import ImageInput

ROOT = Path(__file__).resolve().parents[2]
FIX = ROOT / "research" / "profile" / "fixtures"


def _seg_ok() -> bool:
    try:
        from aesthetica.segment.models import find_model
        find_model("selfie_multiclass_256x256.tflite")
        find_model("hair_segmenter.tflite")
        return True
    except Exception:
        return False


needs_seg = pytest.mark.skipif(not (_seg_ok() and (FIX / "render_base_yaw90.jpg").exists()),
                               reason="segmentation models or profile fixture not available")


# ------------------------------------------------------------------------------------------------ geometry helpers

def test_angle_and_signed_distances():
    assert C.angle_at([0, -1], [0, 0], [1, 0]) == pytest.approx(90.0)
    assert C.angle_at([0, -1], [0, 0], [0, 1]) == pytest.approx(180.0)
    # line from (0,0) down to (0,10); a point at x=+2 (anterior) is on the left of a->b in a y-down frame
    d = C.point_line_signed(np.array([[2.0, 5.0]]), np.array([0.0, 0.0]), np.array([0.0, 10.0]))[0]
    assert d == pytest.approx(-2.0)
    L = {"ls": np.array([2.0, 5.0]), "prn": np.array([0.0, 0.0]), "pg": np.array([0.0, 10.0])}
    assert M._signed_ant(L, "ls", "prn", "pg") == pytest.approx(2.0)      # anterior of the E-line = positive


def test_local_extrema_and_tangent_point():
    t = np.linspace(0, 4 * np.pi, 400)
    f = np.sin(t)
    mx = C.local_extrema(f, "max", 0.5)
    assert len(mx) == 2
    th = np.linspace(-1.5, 1.5, 301)
    P = np.c_[np.cos(th), np.sin(th)]                       # arc of the unit circle (+-86 deg)
    # tangents from (2,0) touch the unit circle at +-60 deg; 'max'/'min' = extreme polar angle seen from the origin
    k = C.tangent_point(P, np.array([2.0, 0.0]), np.arange(len(P)), "max")
    assert np.degrees(np.arctan2(P[k, 1], P[k, 0])) == pytest.approx(-60.0, abs=1.5)
    k = C.tangent_point(P, np.array([2.0, 0.0]), np.arange(len(P)), "min")
    assert np.degrees(np.arctan2(P[k, 1], P[k, 0])) == pytest.approx(60.0, abs=1.5)


def _synthetic_profile(unit=1.0):
    """Analytic profile (mm, x anterior, y down): forehead, nasion dip, nose, lips, chin, submental line, neck."""
    y = np.linspace(-80, 100, 3601)
    x = 70 + 0.02 * y \
        + 4.0 * np.exp(-0.5 * ((y + 30) / 9) ** 2) \
        - 3.0 * np.exp(-0.5 * ((y + 12) / 5) ** 2) \
        + 20.0 * np.exp(-0.5 * ((y - 22) / 9) ** 2) \
        + 6.0 * np.exp(-0.5 * ((y - 48) / 3.5) ** 2) \
        + 5.0 * np.exp(-0.5 * ((y - 62) / 3.5) ** 2) \
        + 6.0 * np.exp(-0.5 * ((y - 86) / 6) ** 2) \
        - 6.0 * np.exp(-0.5 * ((y - 75) / 3) ** 2) - 8.0 * np.exp(-0.5 * ((y - 36) / 3) ** 2)
    face = np.c_[x, y]
    # chin turns back into a submental line and a neck going down
    sub_x = np.linspace(face[-1, 0], 15, 200)
    sub = np.c_[sub_x, 100 + 0.25 * (face[-1, 0] - sub_x)]
    neck_y = np.linspace(sub[-1, 1], sub[-1, 1] + 70, 200)
    neck = np.c_[15 - 0.15 * (neck_y - sub[-1, 1]), neck_y]
    P = np.r_[face, sub[1:], neck[1:]]
    # n: deepest point behind the chord g -> prn (frame-invariant definition) lies ~4 mm below the x-minimum
    return P * unit, {"prn": 22.0, "n": -8.5, "ls": 48.0, "li": 62.0, "sl": 75.0, "g": -30.0}


@pytest.mark.parametrize("unit", [1.0, 3.7])
def test_locate_on_synthetic_profile(unit):
    P, expect = _synthetic_profile(unit)
    R = PL.locate(P, unit=unit)
    for k, ey in expect.items():
        assert k in R.hits, (k, R.missing)
        assert R.hits[k].xy[1] / unit == pytest.approx(ey, abs=2.5), k
    for k in ("sn", "c", "sto", "pg", "me", "cer"):
        assert k in R.hits, (k, R.missing)
    ys = [R.hits[k].xy[1] for k in ("n", "prn", "sn", "ls", "sto", "li", "sl", "pg", "me", "cer")]
    assert all(b > a for a, b in zip(ys, ys[1:]))


def test_locate_rotation_invariance_of_intrinsic_angles():
    P, _ = _synthetic_profile()
    v0 = M.point_values({k: h.xy for k, h in PL.locate(P, 1.0).hits.items()})
    ang = np.radians(4.0)
    v1 = M.point_values({k: h.xy for k, h in PL.locate(C.rotate(P, ang), 1.0).hits.items()})
    for mid in ("nasolabial_angle_deg", "nasofrontal_angle_deg", "facial_convexity_angle_deg"):
        assert v1[mid] == pytest.approx(v0[mid], abs=1.5), mid


def test_plausibility_removes_misordered_lips():
    P, _ = _synthetic_profile()
    R = PL.locate(P, 1.0)
    R.hits["li"].xy = R.hits["sn"].xy.copy()          # corrupt: lower lip above the upper lip
    PL.plausibility(R)
    assert "li" not in R.hits and "pg" not in R.hits and "li" in R.missing


def test_measure_formulas_known_geometry():
    L = {"c": np.array([10.0, -10.0]), "sn": np.array([0.0, 0.0]), "ls": np.array([0.0, 10.0]),
         "g": np.array([0.0, -60.0]), "pg": np.array([0.0, 60.0]), "n": np.array([-2.0, -45.0]),
         "prn": np.array([20.0, -5.0])}
    v = M.point_values(L)
    assert v["nasolabial_angle_deg"] == pytest.approx(135.0)
    assert v["facial_convexity_angle_deg"] == pytest.approx(180.0)
    L2 = dict(L, sn=np.array([5.0, 0.0]))     # sn in front of g-pg -> convex (< 180)
    L3 = dict(L, sn=np.array([-5.0, 0.0]))    # behind -> concave (> 180)
    assert M.point_values(L2)["facial_convexity_angle_deg"] < 180 < M.point_values(L3)["facial_convexity_angle_deg"]


def test_measure_ids_match_registry_where_defined():
    import yaml
    from aesthetica import paths
    reg = {m["id"] for m in yaml.safe_load((paths.registry_dir() / "measurements.yaml").read_text())["measurements"]}
    prop = yaml.safe_load((ROOT / "research" / "profile" / "proposed_registry_entries.yaml").read_text())
    proposed = {e["id"] for e in prop["proposed_measurements"]}
    for sp in M.SPECS:
        if sp.registry:
            assert sp.id in reg, sp.id
        else:
            assert sp.id in proposed and sp.id not in reg, sp.id
    for mid in M.NOT_MEASURABLE_FROM_SILHOUETTE:
        assert mid in reg


def test_flags_logic_on_synthetic_silhouette():
    from aesthetica.profile import flags as F
    from aesthetica.profile.silhouette import Silhouette
    N = 400
    A = np.c_[np.full(N, 300.0), np.linspace(100, 500, N)]
    labels = np.array(["face"] * N, dtype=object)
    hair_mc = np.zeros(N); hair_hm = np.zeros(N)
    hair_mc[0:60] = 0.9                       # fringe over the upper forehead
    hair_hm[300:360] = 0.9                    # beard on the chin
    sil = Silhouette(facing=1, facing_confidence=1.0, facing_evidence={}, anterior_px=A, anterior_canon=A,
                     labels=labels, hair_prob=np.maximum(hair_mc, hair_hm), contrast=np.full(N, 80.0),
                     refined=np.ones(N, bool), offset_px=np.zeros(N), head_box=(100, 50, 400, 600),
                     crop_box=(100, 50, 400, 600), px_per_mm_guess=2.0, stop_reason="clothing", masks={},
                     hair_multiclass=hair_mc, hair_model=hair_hm)
    idx = {"g": 70, "n": 100, "prn": 160, "sl": 300, "pg": 330, "me": 350, "cer": 380}
    lm_img = {k: A[i] for k, i in idx.items()}
    rgb = np.full((700, 600, 3), 128, np.uint8)
    flags, issues = F.evaluate(rgb, sil, idx, lm_img, face_h_px=240.0, pitch={"deg": 25.0, "sd": 4.0},
                               mouth_gap_ratio=0.02)
    assert flags["hair_over_forehead"]["value"] is True
    assert flags["beard_over_chin_neck"]["value"] is True
    assert flags["open_mouth"]["value"] is False
    assert flags["head_pitch"]["value"] is True
    types = {q.type for q in issues}
    assert {"occlusion.hair_forehead", "occlusion.beard", "pose.pitch"} <= types


# ------------------------------------------------------------------------------------------------ end-to-end

@pytest.fixture(scope="module")
def fixture_img():
    import cv2
    bgr = cv2.imread(str(FIX / "render_base_yaw90.jpg"))
    meta = json.loads((FIX / "render_base_yaw90.json").read_text())
    img = ImageInput(input_id="fix0", kind="image", source_path=str(FIX / "render_base_yaw90.jpg"),
                     rgb=bgr[..., ::-1].copy())
    return img, meta


@needs_seg
def test_analyze_render_fixture(fixture_img):
    from aesthetica.profile import analyze_profile
    img, meta = fixture_img
    r = analyze_profile(img, options={"tta": 2})
    assert r.status in ("analyzed", "partial"), r.reasons
    assert r.facing == "right"
    pxmm = meta["px_per_mm_midsagittal"]
    gt = meta["gt_landmarks_px"]
    errs = {k: np.linalg.norm(r.landmarks[k].xy - np.asarray(gt[k])) / pxmm
            for k in ("n", "prn", "sn", "ls", "li", "pg") if r.landmarks[k].xy is not None}
    assert len(errs) == 6, r.reasons
    assert np.median(list(errs.values())) < 1.5, errs           # mm
    for mid, tol in (("nasolabial_angle_deg", 4.0), ("nasofrontal_angle_deg", 4.0),
                     ("facial_convexity_angle_deg", 3.0), ("e_line_upper_lip_ratio", 2.0)):
        m = r.measurement(mid)
        assert m is not None and m.value is not None, (mid, m and m.reasons)
        assert m.value == pytest.approx(meta["gt_measurements"][mid], abs=tol), mid
        assert m.sd is not None and m.ci95 is not None
    # absolute mm values need a known scale
    assert r.measurement("e_line_upper_lip_mm").status == "not_measurable"
    assert r.flags["hair_over_forehead"]["value"] is False
    assert r.flags["beard_over_chin_neck"]["value"] is False
    json.dumps(r.to_dict())        # JSON serialisable


@needs_seg
def test_mirrored_fixture_and_known_scale(fixture_img):
    from aesthetica.profile import analyze_profile
    img, meta = fixture_img
    W = img.rgb.shape[1]
    flip = ImageInput(input_id="fix0m", kind="image", source_path="", rgb=img.rgb[:, ::-1].copy())
    r0 = analyze_profile(img, options={"tta": 1, "mm_per_px": 1.0 / meta["px_per_mm_midsagittal"]})
    r1 = analyze_profile(flip, options={"tta": 1})
    assert r1.facing == "left"
    assert np.linalg.norm(r1.landmarks["prn"].xy - np.array([W - r0.landmarks["prn"].xy[0], r0.landmarks["prn"].xy[1]])) < 3
    for mid in ("nasolabial_angle_deg", "facial_convexity_angle_deg"):
        assert r1.measurement(mid).value == pytest.approx(r0.measurement(mid).value, abs=2.0)
    e = r0.measurement("e_line_upper_lip_mm")
    assert e.value is not None and e.value == pytest.approx(meta["gt_measurements"]["e_line_upper_lip_mm"], abs=1.5)


@needs_seg
def test_mediapipe_frontal_pose_is_weak_evidence(fixture_img):
    """A spurious near-frontal MediaPipe pose on a clear profile is reported, not obeyed (MediaPipe returns
    spurious near-0-yaw fits on ~half of real profile photos)."""
    from aesthetica.profile import analyze_profile
    from aesthetica.types import CameraPose
    img, _ = fixture_img
    pose = CameraPose(f_px=1000, f_px_sd=0, f35=None, f35_source="prior", cx=0, cy=0, yaw=8.0, pitch=0, roll=0,
                      pose_sd=(2, 2, 1), distance_m={}, perspective_strength={}, view_class="frontal",
                      reprojection_rmse_px=1.0)
    r = analyze_profile(img, pose=pose, options={"tta": 1})
    assert r.status in ("analyzed", "partial")
    assert any(q.type == "pose.view_disagreement" for q in r.quality_issues)
    # an implausibly strict protrusion requirement turns the same image into a refusal with a reason
    r2 = analyze_profile(img, pose=pose, options={"tta": 1, "strong_nasal_protrusion_mm": 40.0})
    assert r2.status == "not_a_profile" and r2.measurements == [] and r2.reasons


def _img(rgb, name="x"):
    return ImageInput(input_id=name, kind="image", source_path="", rgb=np.ascontiguousarray(rgb))


def _assert_refused(r):
    assert r.status in ("not_a_profile", "failed"), (r.status, r.reasons)
    assert r.reasons
    assert all(m.value is None for m in r.measurements) and r.landmarks == {}


@needs_seg
def test_frontal_photo_not_analysed():
    from aesthetica.detect._selftest_image import jpeg_bytes
    from PIL import Image
    import io as pyio
    from aesthetica.profile import analyze_profile
    rgb = np.asarray(Image.open(pyio.BytesIO(jpeg_bytes())).convert("RGB"))
    for im in (rgb, rgb[::-1, ::-1], np.rot90(rgb), np.rot90(rgb, 3)):      # upright, upside down, rotated
        _assert_refused(analyze_profile(_img(im), options={"tta": 1}))


@needs_seg
def test_upside_down_and_rotated_profile_refused(fixture_img):
    from aesthetica.profile import analyze_profile
    img, _ = fixture_img
    rgb = img.rgb
    for im in (rgb[::-1, ::-1], rgb[::-1], np.rot90(rgb), np.rot90(rgb, 3)):
        r = analyze_profile(_img(im), options={"tta": 1})
        assert r.status == "not_a_profile", (r.status, r.reasons)
        _assert_refused(r)


@needs_seg
@pytest.mark.parametrize("name", ["render_base_yaw180_back.jpg", "render_base_yaw55_3quarter.jpg"])
def test_back_of_head_and_three_quarter_refused(name):
    import cv2
    from aesthetica.profile import analyze_profile
    rgb = cv2.imread(str(FIX / name))[..., ::-1]
    r = analyze_profile(_img(rgb), options={"tta": 1})
    assert r.status == "not_a_profile", (r.status, r.reasons)
    _assert_refused(r)


@needs_seg
def test_non_face_objects_refused():
    import cv2
    from aesthetica.profile import analyze_profile
    rng = np.random.default_rng(0)
    img = np.full((800, 600, 3), 150, np.uint8)
    pts = np.array([[260, 120], [340, 120], [360, 280], [430, 310], [370, 340], [400, 560], [340, 740], [260, 740],
                    [220, 560], [240, 280]], np.int32)                          # skin-coloured vase with a spout
    cv2.fillPoly(img, [pts], (200, 150, 125))
    noise = rng.integers(0, 255, (800, 600, 3), dtype=np.uint8)
    flat = np.full((800, 600, 3), 128, np.uint8)
    for im in (img, noise, flat):
        _assert_refused(analyze_profile(_img(im), options={"tta": 1}))


@needs_seg
def test_true_profile_passes_gate_with_evidence(fixture_img):
    from aesthetica.profile import analyze_profile
    img, _ = fixture_img
    r = analyze_profile(img, options={"tta": 1})
    gate = r.view["evidence"]["profile_gate"]
    assert all(v["ok"] for v in gate.values()), gate
    assert r.status in ("analyzed", "partial")
