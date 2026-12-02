"""Tests for aesthetica.video: screening plan, decoding modes, selection determinism/bins/redundancy, reasons and
an end-to-end analyze_video on a short generated clip."""
from __future__ import annotations

import io as pyio
import random
import shutil
import subprocess

import numpy as np
import pytest

from aesthetica.video import select_frames
from aesthetica.video.decode import decode_indices, iter_screen_frames, probe_video, screening_plan
from aesthetica.video.select import bin_of, ess
from aesthetica.video.track import FrameRecord, expression_from_blendshapes


def _model_ok():
    try:
        import os
        from aesthetica.detect.landmarker import _resolve_model
        return os.path.exists(_resolve_model())
    except Exception:
        return False


def _rec(i, yaw, t=None, pitch=0.0, sharp=1.0, motion=0.001, expr=None, occluded=(), iod=150.0, face=True):
    e = {"smile": 0.02, "jaw_open": 0.01, "blink": 0.05, "squint": 0.1, "brow_up": 0.05, "brow_down": 0.05, "pucker": 0.0}
    e.update(expr or {})
    r = FrameRecord(index=i, t=(i / 30.0) if t is None else t, face=face, n_faces=1 if face else 0, iod_px=iod, yaw=yaw,
                    pitch=pitch, roll=0.0, rel_sharpness=sharp, motion=motion, expr=e,
                    expr_state=expression_from_blendshapes({"mouthSmileLeft": e["smile"], "jawOpen": e["jaw_open"],
                                                            "eyeBlinkLeft": e["blink"]})[1],
                    occluded=list(occluded))
    return r


def _sweep():
    """Head turn -50..50 deg over 10 s at 6 fps screening."""
    recs = []
    for k in range(60):
        t = k / 6.0
        yaw = 50.0 * np.sin(2 * np.pi * t / 10.0)
        recs.append(_rec(k * 5, float(yaw), t=t, sharp=0.7 + 0.3 * ((k * 7) % 5) / 4.0))
    return recs


def _sel_ids(sel):
    return [(r.index, r.bin) for r in sel.selected]


# ------------------------------------------------------------------------------------------------ plan / decode
def test_screening_plan_bounds():
    p = screening_plan({"n_frames": 3600, "fps": 30.0}, max_screen=240, screen_fps=6.0)
    assert p["stride"] == 15 and len(p["targets"]) == 240 and p["mode"] == "sequential"
    p = screening_plan({"n_frames": 18000, "fps": 30.0}, max_screen=240, screen_fps=6.0)   # 10 min clip
    assert p["stride"] == 75 and len(p["targets"]) == 240 and p["mode"] == "seek"
    p = screening_plan({"n_frames": 300, "fps": 30.0})
    assert p["stride"] == 5 and p["mode"] == "sequential" and p["targets"][0] == 2
    p = screening_plan({"n_frames": 20, "fps": 10.0})
    assert p["stride"] == 2 and len(p["targets"]) == 10


@pytest.fixture(scope="module")
def numbered_clip(tmp_path_factory):
    """60-frame 320x240 clip whose frame k has mean grey level 4k (frame identity readable after decoding)."""
    if not shutil.which("ffmpeg"):
        pytest.skip("ffmpeg missing")
    d = tmp_path_factory.mktemp("clip")
    for k in range(60):
        a = np.full((240, 320, 3), 4 * k, np.uint8)
        from PIL import Image
        Image.fromarray(a).save(d / f"f{k:03d}.png")
    v = d / "num.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-framerate", "30", "-i", str(d / "f%03d.png"), "-c:v", "libx264",
                    "-qp", "0", "-pix_fmt", "yuv444p", "-g", "12", str(v)], check=True)
    return v


@pytest.mark.parametrize("mode", ["sequential", "seek"])
def test_screen_frames_are_the_requested_ones(numbered_clip, mode):
    meta = probe_video(str(numbered_clip))
    targets = [3, 17, 30, 44, 58]
    got = list(iter_screen_frames(str(numbered_clip), meta, targets, screen_side=160, mode=mode))
    assert [i for i, _ in got] == targets
    for i, rgb in got:
        assert rgb.shape[1] == 160
        assert abs(float(rgb.mean()) - 4 * i) < 2.5, (i, rgb.mean())


def test_decode_indices_full_res(numbered_clip):
    meta = probe_video(str(numbered_clip))
    out = decode_indices(str(numbered_clip), meta, [5, 6, 7, 40])
    assert sorted(out) == [5, 6, 7, 40]
    for i, rgb in out.items():
        assert rgb.shape == (240, 320, 3) and abs(float(rgb.mean()) - 4 * i) < 2.5


# ------------------------------------------------------------------------------------------------ selection
def test_selection_is_deterministic_and_order_independent():
    a = select_frames(_sweep(), max_frames=8)
    b = select_frames(_sweep(), max_frames=8)
    recs = _sweep()
    random.Random(4).shuffle(recs)
    c = select_frames(recs, max_frames=8)
    assert _sel_ids(a) == _sel_ids(b) == _sel_ids(c)
    assert [r.reason for r in a.selected] == [r.reason for r in b.selected]


def test_selection_covers_complementary_bins_with_reasons():
    sel = select_frames(_sweep(), max_frames=8)
    bins = {r.bin for r in sel.selected}
    assert {"frontal", "three_quarter_left", "three_quarter_right"} <= bins
    assert {"oblique_left", "oblique_right"} & bins
    for r in sel.selected:
        assert r.reason and len(r.reason) > 40
        assert bin_of(r.yaw, 5.0) == r.bin
    fr = [r for r in sel.selected if r.bin == "frontal"]
    assert fr[0].reason.startswith("Best frontal") or fr[0].reason.startswith("Additional frontal")
    assert any(r.reason.startswith("Best frontal neutral frame") for r in fr)
    assert all(r.rejected for r in sel.frames if not r.selected)
    assert sel.ess_selected <= len(sel.selected) and sel.ess_all > sel.ess_selected * 0.5


def test_best_frontal_is_sharp_neutral_and_unoccluded():
    recs = [_rec(0, 1.0, sharp=1.0, expr={"smile": 0.7}),
            _rec(30, 0.5, sharp=1.0, occluded=["mouth"]),
            _rec(60, -1.0, sharp=0.4),
            _rec(90, 2.0, sharp=0.95, motion=0.03),
            _rec(120, 0.0, sharp=0.9, expr={"blink": 0.9}),
            _rec(150, -0.5, sharp=0.92)]
    sel = select_frames(recs, max_frames=1)
    assert [r.index for r in sel.selected] == [150]
    rej = {r.index: r.rejected for r in sel.frames}
    assert "expression" in rej[0] and "occluded" in rej[30] and "sharp" in rej[60]


def test_redundant_frames_limit_selection_and_ess():
    same = [_rec(k, 0.0, t=k / 30.0) for k in range(10)]          # 1/3 s of a static frontal face
    sel = select_frames(same, max_frames=8)
    assert len(sel.selected) <= 3
    assert ess(same) < 2.0
    spread = [_rec(k * 60, 0.0, t=k * 2.0) for k in range(10)]     # same pose, 2 s apart
    assert ess(spread) > ess(same)
    assert ess(spread) < 2.5                                       # same pose/expression: systematic correlation 0.5


def test_no_face_and_ambiguous_frames_rejected():
    recs = [_rec(0, 0.0, face=False), _rec(5, 0.0, iod=10.0), _rec(10, 0.0)]
    recs[2].second_face_rel_area = 0.9
    recs[2].n_faces = 2
    sel = select_frames(recs, max_frames=4)
    assert sel.selected == []
    assert "no face" in recs[0].rejected and "too small" in recs[1].rejected and "ambiguous" in recs[2].rejected


def test_eyes_closed_throughout_is_relative():
    recs = [_rec(k * 10, float(y), expr={"blink": 0.8}) for k, y in enumerate((-40, -20, 0, 20, 40))]
    sel = select_frames(recs, max_frames=5)
    assert len(sel.selected) >= 3
    assert any("closed" in n for n in sel.notes)


# ------------------------------------------------------------------------------------------------ end to end
@pytest.mark.skipif(not (_model_ok() and shutil.which("ffmpeg")), reason="model or ffmpeg missing")
def test_analyze_video_end_to_end(tmp_path):
    from PIL import Image
    from aesthetica.detect._selftest_image import jpeg_bytes
    from aesthetica.video import analyze_video
    face = np.asarray(Image.open(pyio.BytesIO(jpeg_bytes())).convert("RGB"))
    H, W = face.shape[:2]
    d = tmp_path / "frames"
    d.mkdir()
    import cv2
    for k in range(45):                                     # slow pan + zoom, 1.5 s
        s = 1.0 + 0.1 * k / 44
        M = cv2.getRotationMatrix2D((W / 2, H / 2), 3.0 * np.sin(k / 7.0), s)
        M[0, 2] += 6 * np.sin(k / 9.0)
        cv2.imwrite(str(d / f"f{k:03d}.png"), cv2.cvtColor(cv2.warpAffine(face, M, (W, H), borderMode=cv2.BORDER_REFLECT),
                                                           cv2.COLOR_RGB2BGR))
    v = tmp_path / "pan.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-framerate", "30", "-i", str(d / "f%03d.png"), "-c:v", "libx264",
                    "-pix_fmt", "yuv420p", "-vf", "pad=ceil(iw/2)*2:ceil(ih/2)*2", str(v)], check=True)
    va = analyze_video(str(v), max_frames=3, video_id="vid7")
    assert 1 <= len(va.frames) <= 3
    assert all(f.input_id.startswith("vid7_f") and f.kind == "video_frame" for f in va.frames)
    assert all(r.reason for r in va.selection.selected)
    js = va.to_json()
    assert js["selection"]["n_screened"] == len(va.selection.frames) and "frames" in js["selection"]
    assert {"decode_s", "landmarks_s", "total_s", "full_res_decode_s"} <= set(va.timing)
    assert all(f.rgb.shape[:2] == (H - H % 2, W - W % 2) or f.rgb.shape[:2] == (H, W) for f in va.frames)


def test_video_identity_switch_excludes_other_person_frames():
    from aesthetica.fusion.identity import cohort_mean
    from aesthetica.video import video_identity
    rng = np.random.default_rng(0)
    ua, ub = rng.normal(size=768), rng.normal(size=768)
    recs = []
    samples = []
    for k in range(40):                                     # person A for 0-5 s, a hard cut to person B for 5-8 s
        t = k * 0.2
        r = _rec(k * 6, float(10 * np.sin(k / 3.0)), t=t)
        r.segment = 0                                        # the tracker did not break at the cut
        recs.append(r)
        if k % 3 == 0:
            samples.append((r.index, np.full((8, 8, 3), 0 if t < 5.0 else 255, np.uint8), None))

    def fake_embed(rgb, L):                                  # appearance depends on who is in the frame
        u = ua if rgb.mean() < 128 else ub
        return cohort_mean() + 10 * (u / np.linalg.norm(u) + 0.05 * rng.normal(size=768) / 27.7)
    info = video_identity(recs, samples, embed=fake_embed)
    assert info["status"] == "several_people" and info["switch_times_s"] and 4.6 <= info["switch_times_s"][0] <= 5.4
    assert all(r.other_person == (r.t >= 5.0 - 0.2) for r in recs if abs(r.t - 5.0) > 0.4)
    sel = select_frames(recs, max_frames=8)
    assert all(r.t < 5.0 for r in sel.selected)
    assert any("different person" in (r.rejected or "") for r in recs if r.t > 5.5)
    import json
    assert len(json.dumps(info)) < 3000                     # summary only: no embedding vectors


def test_video_identity_single_person_with_pose_changes():
    from aesthetica.fusion.identity import cohort_mean
    from aesthetica.video import video_identity
    rng = np.random.default_rng(1)
    u = rng.normal(size=768)
    recs, samples = [], []
    for k in range(30):
        r = _rec(k * 6, float(50 * np.sin(k / 5.0)), t=k * 0.2)
        r.segment = k // 10                                  # two tracker breaks (e.g. lost at large yaw)
        recs.append(r)
        if k % 2 == 0:
            samples.append((r.index, np.zeros((8, 8, 3), np.uint8), r.yaw))

    def fake_embed(rgb, yaw):                                # same person; appearance drifts with pose only
        v = u / np.linalg.norm(u) + 0.004 * yaw * np.eye(768)[0]
        return cohort_mean() + 10 * v
    info = video_identity(recs, samples, embed=fake_embed)
    assert info["status"] == "one_person" and not any(r.other_person for r in recs)
