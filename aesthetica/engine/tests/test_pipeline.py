"""Tests for aesthetica.pipeline (orchestration, graceful degradation, status logic, adversarial inputs)."""
from __future__ import annotations

import io as pyio
import json
import shutil
import subprocess
import sys
import threading

import numpy as np
import pytest
from PIL import Image

from aesthetica.detect._selftest_image import jpeg_bytes
from aesthetica.errors import CancelledError
from aesthetica.pipeline import analyze, photo_lab, quick_check


def _model_ok():
    try:
        import os
        from aesthetica.detect.landmarker import _resolve_model
        return os.path.exists(_resolve_model())
    except Exception:
        return False


pytestmark = pytest.mark.skipif(not _model_ok(), reason="face_landmarker.task not installed")

TOP_KEYS = {"schema_version", "engine_version", "methodology_version", "created_at", "analysis_id", "options", "status",
            "inputs", "measurements", "regions", "assessment", "guidance", "recommendations", "reconstruction",
            "artifacts", "limitations", "provenance"}


def _face() -> Image.Image:
    return Image.open(pyio.BytesIO(jpeg_bytes())).convert("RGB")


@pytest.fixture
def face_jpg(tmp_path):
    p = tmp_path / "face.jpg"
    _face().save(p, "JPEG", quality=92)
    return p


def _strict_json(path):
    def bad(x):
        raise ValueError(f"non-strict JSON constant {x}")
    return json.loads(path.read_text(), parse_constant=bad)


def test_single_face_end_to_end(tmp_path, face_jpg):
    out = tmp_path / "out"
    prog = []
    res = analyze([str(face_jpg)], {"output_dir": str(out), "tta": 4}, lambda s, f, m: prog.append(f))
    assert TOP_KEYS <= set(res)
    assert res["status"] in ("complete", "partial", "qualitative_only")
    disk = _strict_json(out / "result.json")
    assert disk["analysis_id"] == res["analysis_id"]
    e = disk["inputs"][0]
    assert e["face_detected"] and e["n_faces"] == 1 and len(e["landmarks"]) == 478
    assert len(e["landmark_sd"]) == 478 and len(e["visibility"]) == 478
    assert e["pose"]["view_class"] in ("frontal", "near_frontal", "oblique", "profile")
    assert set(e["camera"]["distance_m"]) >= {"est", "lo", "hi", "method"}
    assert e["selected"] is True
    assert (out / disk["artifacts"]["annotated"][0]["path"]).exists()
    assert (out / disk["artifacts"]["normalized"][0]["path"]).exists()
    assert prog == sorted(prog) and prog[-1] == 1.0
    if disk["assessment"]["overall"].get("withheld_reason"):
        assert disk["assessment"]["overall"]["score"] is None
    assert disk["options"]["sex_presentation"] == "unspecified"


def test_no_face_is_insufficient_and_never_scored(tmp_path):
    p = tmp_path / "noise.png"
    Image.fromarray(np.random.default_rng(0).integers(0, 255, (400, 500, 3), dtype=np.uint8)).save(p)
    res = analyze([str(p)], {"reconstruct": False, "output_dir": str(tmp_path / "o")})
    assert res["status"] == "insufficient"
    ov = res["assessment"]["overall"]
    assert ov["score"] is None and "no face detected" in ov["withheld_reason"]
    assert res["inputs"][0]["face_detected"] is False
    assert any("no face detected" in x for x in res["limitations"])


def test_corrupted_and_non_image_inputs(tmp_path, face_jpg):
    trunc = tmp_path / "trunc.jpg"
    data = face_jpg.read_bytes()
    trunc.write_bytes(data[: len(data) // 3])
    txt = tmp_path / "notes.png"
    txt.write_text("hello")
    one = tmp_path / "one.png"
    Image.new("RGB", (1, 1)).save(one)
    res = analyze([str(trunc), str(txt), str(one)], {"reconstruct": False, "output_dir": str(tmp_path / "o")})
    assert res["status"] == "insufficient" and res["assessment"]["overall"]["score"] is None
    codes = [e["error"]["code"] for e in res["inputs"]]
    assert codes == ["corrupted", "unsupported_format", "too_small"]
    # mixed: one good input -> analysis continues, failed input reported
    res2 = analyze([str(face_jpg), str(trunc)], {"reconstruct": False, "output_dir": str(tmp_path / "o2"), "tta": 2})
    assert res2["status"] != "insufficient" and res2["inputs"][0]["face_detected"]
    assert any("img1" in x and "corrupted" in x for x in res2["limitations"])


def test_two_faces_reported(tmp_path):
    f = np.asarray(_face())
    canvas = np.concatenate([f, f], axis=1)       # horizontally concatenated: two equal faces
    p = tmp_path / "two.jpg"
    Image.fromarray(canvas).save(p, quality=92)
    res = analyze([str(p)], {"reconstruct": False, "output_dir": str(tmp_path / "o"), "tta": 2})
    e = res["inputs"][0]
    assert e["n_faces"] == 2 and len(e["detection"]["other_faces"]) == 1
    assert any("faces of similar size" in x for x in res["limitations"])


def test_tiny_face_insufficient(tmp_path):
    small = _face().resize((34, 34), Image.LANCZOS)
    canvas = Image.new("RGB", (480, 360), (128, 128, 128))
    canvas.paste(small, (200, 150))
    p = tmp_path / "tiny.png"
    canvas.save(p)
    res = analyze([str(p)], {"reconstruct": False, "output_dir": str(tmp_path / "o"), "tta": 2})
    assert res["status"] == "insufficient" and res["assessment"]["overall"]["score"] is None
    r = " ".join(res["inputs"][0]["reasons"])
    assert ("too small" in r) or ("no face detected" in r)


@pytest.mark.parametrize("variant", ["exif_rotated", "grayscale", "alpha_png", "huge"])
def test_adversarial_but_valid_inputs(tmp_path, variant):
    f = _face()
    if variant == "exif_rotated":
        ex = Image.Exif()
        ex[0x0112] = 6                       # stored rotated: display needs 90 deg CW
        p = tmp_path / "rot.jpg"
        f.transpose(Image.Transpose.ROTATE_90).save(p, "JPEG", exif=ex.tobytes(), quality=92)
    elif variant == "grayscale":
        p = tmp_path / "g.png"
        f.convert("L").save(p)
    elif variant == "alpha_png":
        p = tmp_path / "a.png"
        rgba = f.convert("RGBA")
        a = np.asarray(rgba).copy()
        a[:20, :, 3] = 0
        Image.fromarray(a, "RGBA").save(p)
    else:
        canvas = Image.new("RGB", (6000, 4500), (110, 120, 130))
        canvas.paste(f.resize((900, 900), Image.LANCZOS), (2500, 1500))
        p = tmp_path / "huge.jpg"
        canvas.save(p, "JPEG", quality=85)
    res = analyze([str(p)], {"reconstruct": False, "output_dir": str(tmp_path / "o"), "tta": 2})
    e = res["inputs"][0]
    assert e["face_detected"], (variant, res["limitations"])
    assert abs(e["pose"]["roll"]) < 15, variant  # upright after orientation handling


def test_cancellation(tmp_path, face_jpg):
    ev = threading.Event()
    ev.set()
    with pytest.raises(CancelledError):
        analyze([str(face_jpg)], {"reconstruct": False, "output_dir": str(tmp_path / "o")}, None, ev)
    ev2 = threading.Event()

    def prog(stage, frac, msg):
        if stage == "detect":
            ev2.set()
    with pytest.raises(CancelledError):
        analyze([str(face_jpg)], {"reconstruct": False, "output_dir": str(tmp_path / "o2")}, prog, ev2)
    assert not (tmp_path / "o2" / "result.json").exists()


def test_stage_failure_degrades_gracefully(tmp_path, face_jpg, monkeypatch):
    import aesthetica.segment as seg

    def boom(*a, **k):
        raise RuntimeError("synthetic failure")
    monkeypatch.setattr(seg, "segment", boom, raising=False)
    res = analyze([str(face_jpg)], {"reconstruct": False, "output_dir": str(tmp_path / "o"), "tta": 2})
    assert res["inputs"][0]["face_detected"]
    assert any("segment failed for img0" in x and "synthetic failure" in x for x in res["limitations"])
    assert res["status"] in ("partial", "qualitative_only")


def test_withheld_score_is_stripped(tmp_path, face_jpg, monkeypatch):
    import aesthetica.aesthetics as aes

    def fake_assess(measurements, inputs_summary, options):
        return {"overall": {"score": 7.0, "interval": [6, 8], "withheld_reason": "test: insufficient evidence"},
                "regions": [{"id": "nose"}]}
    monkeypatch.setattr(aes, "assess", fake_assess, raising=False)
    res = analyze([str(face_jpg)], {"reconstruct": False, "output_dir": str(tmp_path / "o"), "tta": 2})
    assert res["assessment"]["overall"]["score"] is None and res["assessment"]["overall"]["interval"] is None
    assert res["status"] == "qualitative_only" and res["regions"] == [{"id": "nose"}]


def test_invalid_sex_option_coerced(tmp_path, face_jpg):
    res = analyze([str(face_jpg)], {"reconstruct": False, "output_dir": str(tmp_path / "o"), "tta": 1, "sex_presentation": "robot"})
    assert res["options"]["sex_presentation"] == "unspecified"


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg missing")
def test_video_input(tmp_path, face_jpg):
    v = tmp_path / "face.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-loop", "1", "-i", str(face_jpg), "-t", "2", "-r", "10",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", str(v)], check=True)
    res = analyze([str(v)], {"reconstruct": False, "output_dir": str(tmp_path / "o"), "tta": 1, "max_video_frames": 3})
    assert len(res["inputs"]) == 3 and all(e["kind"] == "video_frame" for e in res["inputs"])
    assert all(e["face_detected"] for e in res["inputs"])
    assert res["inputs"][0]["input_id"].startswith("vid0_f")


def test_quick_check_and_photo_lab(tmp_path, face_jpg):
    q = quick_check(str(face_jpg))
    assert q["face_detected"] and q["pose"]["view_class"]
    pl = photo_lab([str(face_jpg)])
    assert pl["inputs"][0]["face_detected"] and "landmarks" not in pl["inputs"][0]


def test_cli_analyze(tmp_path, face_jpg):
    out = tmp_path / "cli"
    r = subprocess.run([sys.executable, "-m", "aesthetica", "analyze", str(face_jpg), "--out", str(out), "--tta", "2",
                        "--sex", "female"], capture_output=True, text=True, timeout=300)
    assert r.returncode == 0, r.stderr[-2000:]
    summary = json.loads(r.stdout.strip().splitlines()[-1])
    assert summary["faces_detected"] == 1
    disk = _strict_json(out / "result.json")
    assert disk["options"]["sex_presentation"] == "female"


# ------------------------------------------------------------------------------------------------ VAL-v1 fixes
def test_distance_numeric_only_with_trusted_exif(tmp_path, face_jpg):
    res = analyze([str(face_jpg)], {"reconstruct": False, "output_dir": str(tmp_path / "o"), "tta": 2})
    cam = res["inputs"][0]["camera"]
    assert cam["distance_m"]["est"] is None and cam["distance_m"]["numeric"] is False and cam["exif_trusted"] is False
    assert cam["distance_m"]["lo"] < cam["distance_m"]["hi"] and "class" in cam["distance_m"]
    ex = Image.Exif()
    ex.get_ifd(0x8769)[0xA405] = 30
    p = tmp_path / "exif.jpg"
    _face().save(p, "JPEG", exif=ex.tobytes(), quality=92)
    res2 = analyze([str(p)], {"reconstruct": False, "output_dir": str(tmp_path / "o2"), "tta": 2})
    cam2 = res2["inputs"][0]["camera"]
    assert cam2["exif_trusted"] is True and cam2["distance_m"]["numeric"] and cam2["distance_m"]["est"] > 0


def test_stale_exif_flagged(tmp_path):
    ex = Image.Exif()
    ex[0x0131] = "Snapseed 2.0"
    ex.get_ifd(0x8769)[0xA405] = 26
    p = tmp_path / "edited.jpg"
    _face().save(p, "JPEG", exif=ex.tobytes(), quality=92)
    res = analyze([str(p)], {"reconstruct": False, "output_dir": str(tmp_path / "o"), "tta": 2})
    e = res["inputs"][0]
    assert e["camera"]["exif_trusted"] is False and e["camera"]["distance_m"]["est"] is None
    ids = [i.get("id") if isinstance(i, dict) else getattr(i, "id", None) for i in e["quality"]["issues"]]
    assert "camera.exif_focal_untrusted" in ids
    assert any("EXIF focal length untrusted" in x for x in res["limitations"])


def test_iris_scale_disabled_by_quality_glasses(tmp_path, face_jpg, monkeypatch):
    import aesthetica.quality as q

    def fake_assess(img, face, pose, masks):
        return {"issues": [{"id": "occlusion.glasses", "type": "occlusion.glasses", "severity": "minor",
                            "detection": "reliable_detection"}], "metrics": {}, "region_reliability": {},
                "overall_label": "usable"}
    monkeypatch.setattr(q, "assess", fake_assess, raising=False)
    res = analyze([str(face_jpg)], {"reconstruct": False, "output_dir": str(tmp_path / "o"), "tta": 2})
    cam = res["inputs"][0]["camera"]
    assert cam["iris_scale"]["used"] is False and any("glasses" in b for b in cam["iris_scale"]["blocked_by"])
    assert any("iris scale not used" in x for x in res["limitations"])


def test_profile_routing(tmp_path, monkeypatch):
    import aesthetica.profile as prof
    from aesthetica.types import MeasurementResult
    calls = []

    class _Res:
        status = "analyzed"
        measurements = [MeasurementResult(id="nasolabial_angle_deg", name="Nasolabial angle", region="nose",
                                          value=101.0, unit="deg", sd=3.0, ci95=(95.0, 107.0), status="measured",
                                          reliability="moderate")]

        def to_dict(self):
            return {"status": self.status}

    def fake(img, face=None, pose=None, options=None):
        calls.append((face is None, pose is None, options))
        return _Res()
    monkeypatch.setattr(prof, "analyze_profile", fake, raising=False)
    p = tmp_path / "blank.png"
    Image.fromarray(np.full((480, 640, 3), 120, np.uint8)).save(p)   # no frontal face -> lateral module is asked
    res = analyze([str(p)], {"reconstruct": False, "output_dir": str(tmp_path / "o"), "tta": 2})
    assert calls == [(True, True, {"tta": 3})]
    assert res["status"] == "qualitative_only" and res["assessment"]["overall"]["score"] is None
    assert res["inputs"][0]["profile"]["status"] == "analyzed"
    assert [m["id"] for m in res["measurements"]] == ["nasolabial_angle_deg"]


def test_profile_results_gated_by_view_class(tmp_path, face_jpg, monkeypatch):
    """For a frontal face the profile module is skipped by default (D-016) and never used; with
    options.profile_always it runs but its results are still not used."""
    import aesthetica.profile as prof

    class _Res:
        status = "analyzed"
        measurements = []
        quality_issues = []
        reasons = []

        def to_dict(self):
            return {"status": self.status}
    monkeypatch.setattr(prof, "analyze_profile", lambda img, face=None, pose=None, options=None: _Res(), raising=False)
    res = analyze([str(face_jpg)], {"reconstruct": False, "output_dir": str(tmp_path / "o"), "tta": 2})
    e = res["inputs"][0]
    assert e["profile"]["used"] is False and "frontal" in e["profile"]["note"]
    assert e["pose"]["view_class"] != "profile"


def test_simulated_image_refused(tmp_path, face_jpg):
    from PIL import PngImagePlugin
    from aesthetica.errors import InputError
    from aesthetica.io import load_image
    info = PngImagePlugin.PngInfo()
    info.add_text("Aesthetica-Simulation", "true")
    p = tmp_path / "sim.png"
    _face().save(p, pnginfo=info)
    with pytest.raises(InputError) as ei:
        load_image(str(p))
    assert ei.value.code == "simulated_image"
    sim_dir = tmp_path / "analysis" / "simulations"
    sim_dir.mkdir(parents=True)
    q = sim_dir / "x.jpg"
    _face().save(q)
    res = analyze([str(q)], {"reconstruct": False, "output_dir": str(tmp_path / "o")})
    assert res["status"] == "insufficient" and res["inputs"][0]["error"]["code"] == "simulated_image"
