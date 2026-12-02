"""End-to-end pipeline tests for the multi-view wiring: two photos -> per-input analysis -> fusion ->
reconstruction; a short video -> frame selection -> fusion; cancellation during video screening."""
from __future__ import annotations

import io as pyio
import json
import shutil
import subprocess
import threading

import numpy as np
import pytest
from PIL import Image

from aesthetica.detect._selftest_image import jpeg_bytes
from aesthetica.errors import CancelledError
from aesthetica.pipeline import analyze


def _model_ok():
    try:
        import os
        from aesthetica.detect.landmarker import _resolve_model
        return os.path.exists(_resolve_model())
    except Exception:
        return False


pytestmark = pytest.mark.skipif(not _model_ok(), reason="face_landmarker.task not installed")


def _face() -> np.ndarray:
    return np.asarray(Image.open(pyio.BytesIO(jpeg_bytes())).convert("RGB"))


def _strict(path):
    def bad(x):
        raise ValueError(x)
    return json.loads(path.read_text(), parse_constant=bad)


@pytest.fixture
def two_photos(tmp_path):
    import cv2
    a = _face()
    H, W = a.shape[:2]
    M = cv2.getRotationMatrix2D((W / 2, H / 2), 4.0, 0.92)
    b = cv2.warpAffine(a, M, (W, H), borderMode=cv2.BORDER_REFLECT)
    pa, pb = tmp_path / "a.jpg", tmp_path / "b.png"
    Image.fromarray(a).save(pa, quality=92)
    Image.fromarray(b).save(pb)
    return pa, pb


def test_two_images_fused_end_to_end(tmp_path, two_photos):
    out = tmp_path / "out"
    prog = []
    res = analyze([str(p) for p in two_photos], {"output_dir": str(out), "tta": 2},
                  lambda s, f, m: prog.append((s, f)))
    disk = _strict(out / "result.json")
    assert disk["status"] in ("complete", "partial", "qualitative_only")
    assert [e["input_id"] for e in disk["inputs"]] == ["img0", "img1"]
    for e in disk["inputs"]:
        assert e["selected"] is True and "used in fusion" in e["selection_reason"].lower()
    fused = [m for m in disk["measurements"] if m["status"] != "not_measurable"
             and sum(1 for p in m["per_input"] if (p.get("weight") or 0) > 0) == 2]
    assert len(fused) >= 3      # the 320 px smiling self-test face leaves only a few measurable quantities
    for m in fused:
        assert abs(sum(p["weight"] for p in m["per_input"]) - 1.0) < 1e-6
        assert m["ci95"][0] <= m["value"] <= m["ci95"][1]
        assert {p["input_id"] for p in m["per_input"]} == {"img0", "img1"}
    fr = disk["fusion"]
    assert fr["n_inputs"] == 2 and fr["summary"] and "correlation_model" in fr
    assert set(fr["most_informative"].values()) <= {"img0", "img1"}
    rc = disk["reconstruction"]
    assert rc["available"] is True and rc["medical_grade"] is False and len(rc["observed_vertex_mask"]) == 478
    mesh = json.loads((out / rc["mesh_path"]).read_text())
    from aesthetica.reconstruct import validate_mesh_record
    assert validate_mesh_record(mesh) == []
    assert (out / rc["obj_path"]).exists()
    f = [p[1] for p in prog]
    assert f == sorted(f) and f[-1] == 1.0
    assert any(s == "reconstruct" for s, _ in prog) and any(s == "fusion" for s, _ in prog)
    assert res["videos"] == []


def test_identical_photo_twice_does_not_shrink_interval(tmp_path, two_photos):
    pa = two_photos[0]
    one = analyze([str(pa)], {"tta": 2, "write_artifacts": False, "reconstruct": False})
    two = analyze([str(pa), str(pa)], {"tta": 2, "write_artifacts": False, "reconstruct": False})
    s1 = {m["id"]: m["sd"] for m in one["measurements"] if m["sd"]}
    s2 = {m["id"]: m["sd"] for m in two["measurements"] if m["sd"]}
    common = [k for k in s1 if k in s2]
    assert common
    ratio = np.median([s2[k] / s1[k] for k in common])
    assert 0.97 < ratio < 1.03   # rho = 1 for identical files: no artificial precision gain (and no loss)


@pytest.fixture
def short_video(tmp_path):
    if not shutil.which("ffmpeg"):
        pytest.skip("ffmpeg missing")
    import cv2
    face = _face()
    H, W = face.shape[:2]
    d = tmp_path / "frames"
    d.mkdir()
    for k in range(40):
        M = cv2.getRotationMatrix2D((W / 2, H / 2), 3.0 * np.sin(k / 6.0), 1.0 + 0.08 * k / 39)
        cv2.imwrite(str(d / f"f{k:03d}.png"),
                    cv2.cvtColor(cv2.warpAffine(face, M, (W, H), borderMode=cv2.BORDER_REFLECT), cv2.COLOR_RGB2BGR))
    v = tmp_path / "clip.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-framerate", "30", "-i", str(d / "f%03d.png"), "-c:v", "libx264",
                    "-pix_fmt", "yuv420p", "-vf", "pad=ceil(iw/2)*2:ceil(ih/2)*2", str(v)], check=True)
    return v


def test_short_video_selected_frames_fused(tmp_path, short_video):
    out = tmp_path / "o"
    prog = []
    res = analyze([str(short_video)], {"output_dir": str(out), "tta": 1, "max_video_frames": 3},
                  lambda s, f, m: prog.append((s, f)))
    assert 1 <= len(res["inputs"]) <= 3
    for e in res["inputs"]:
        assert e["kind"] == "video_frame" and e["input_id"].startswith("vid0_f")
        assert e["video"]["selection"]["reason"] and e["selection_reason"]
    v = res["videos"][0]
    assert v["selection"]["n_screened"] >= 5 and len(v["selection"]["frames"]) == v["selection"]["n_screened"]
    assert v["selected_input_ids"] == [e["input_id"] for e in res["inputs"]]
    assert any(s == "video" for s, _ in prog)
    f = [p[1] for p in prog]
    assert f == sorted(f) and f[-1] == 1.0
    assert _strict(out / "result.json")["videos"][0]["video_id"] == "vid0"
    assert res["reconstruction"]["available"] is True


def test_cancel_during_video_screening(short_video):
    ev = threading.Event()

    def cb(stage, frac, msg):
        if stage == "video" and frac > 0.02:
            ev.set()
    with pytest.raises(CancelledError):
        analyze([str(short_video)], {"tta": 1, "write_artifacts": False}, cb, ev)


# ------------------------------------------------------------------------------------------------ same-subject (audit B-01)
def _no_embedding_lists(obj) -> bool:
    if isinstance(obj, dict):
        return all(_no_embedding_lists(v) for k, v in obj.items() if k not in ("landmarks", "landmark_sd", "visibility"))
    if isinstance(obj, list):
        if len(obj) in (768, 384, 1536) and all(isinstance(x, (int, float)) for x in obj):
            return False
        return all(_no_embedding_lists(v) for v in obj)
    return True


def test_different_people_two_photos_withheld(tmp_path, two_photos, monkeypatch):
    import aesthetica.fusion.identity as I
    monkeypatch.setattr(I, "judge", lambda s, cls, geo: "different")     # simulate two different people
    out = tmp_path / "o"
    res = analyze([str(p) for p in two_photos], {"output_dir": str(out), "tta": 1})
    disk = _strict(out / "result.json")
    assert disk["status"] == "qualitative_only"
    assert disk["assessment"]["overall"]["score"] is None
    assert "different people" in disk["assessment"]["overall"]["withheld_reason"]
    assert disk["measurements"] == [] and len(disk["separate_analyses"]) == 2
    assert all(sa["measurements"] for sa in disk["separate_analyses"])
    assert disk["same_subject_check"]["status"] == "no_majority"
    assert any("not identity recognition" in l for l in disk["limitations"])
    assert all(e["selected"] is False for e in disk["inputs"])
    assert disk["reconstruction"]["available"] is False
    assert _no_embedding_lists(disk)


def test_intruder_photo_excluded_from_fusion(tmp_path, two_photos, monkeypatch):
    import shutil as sh
    import aesthetica.fusion.identity as I
    third = tmp_path / "c.jpg"
    sh.copy(two_photos[0], third)
    real = I.judge
    calls = {"n": 0}

    def fake_judge(s, cls, geo):           # pairs are judged in order (0,1), (0,2), (1,2): img2 is "another person"
        calls["n"] += 1
        return "same" if calls["n"] == 1 else "different"
    monkeypatch.setattr(I, "judge", fake_judge)
    res = analyze([str(two_photos[0]), str(two_photos[1]), str(third)], {"tta": 1, "write_artifacts": False})
    assert res["same_subject_check"]["status"] == "majority"
    e2 = [e for e in res["inputs"] if e["input_id"] == "img2"][0]
    assert e2["selected"] is False and e2["used_for"] == [] and "different person" in e2["selection_reason"]
    assert all(all(p["input_id"] != "img2" for p in m["per_input"]) for m in res["measurements"])
    assert res["status"] in ("partial", "qualitative_only")
    assert any("img2" in l and "excluded" in l for l in res["limitations"])
    assert real is not None


def _dev_faces():
    import pathlib
    root = pathlib.Path(__file__).resolve().parents[2] / "data" / "dev_faces"
    p = [root / "tpdne_1.jpg", root / "tpdne_2.jpg"]
    return p if all(x.exists() for x in p) else None


@pytest.mark.skipif(_dev_faces() is None, reason="development faces (data/dev_faces) not available")
def test_real_embeddings_two_different_people_not_fused(tmp_path):
    from aesthetica.aesthetics import appearance as A
    if not A.available():
        pytest.skip("appearance model not installed")
    a, b = _dev_faces()
    res = analyze([str(a), str(b)], {"tta": 1, "write_artifacts": False})
    assert res["same_subject_check"]["status"] == "no_majority"
    assert res["assessment"]["overall"]["score"] is None and res["measurements"] == []
    # the same person twice (re-encoded copy) is still fused
    import cv2
    c = tmp_path / "copy.jpg"
    cv2.imwrite(str(c), cv2.imread(str(a)), [cv2.IMWRITE_JPEG_QUALITY, 60])
    res2 = analyze([str(a), str(c)], {"tta": 1, "write_artifacts": False})
    assert res2["same_subject_check"]["status"] == "consistent"
    assert _no_embedding_lists(res) and _no_embedding_lists(res2)
