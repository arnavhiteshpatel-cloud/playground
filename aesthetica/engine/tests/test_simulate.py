"""Tests for aesthetica.simulate (Team 11): dispatcher, parameter validation, labelling, preservation of the
original / unaffected regions, repeatability, every feature, and the JSON-RPC path."""
from __future__ import annotations

import hashlib
import io as pyio
import json
import shutil
import time
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from aesthetica.detect._selftest_image import jpeg_bytes
from aesthetica.simulate import (FeatureUnavailableError, SimulationInputError, SimulationParamError, capabilities,
                                 is_simulation, simulate)
from aesthetica.simulate import label, params as sp
from aesthetica.simulate.warp import apply_warp, displacement_field, jacobian_min


def _model_ok():
    try:
        import os
        from aesthetica.detect.landmarker import _resolve_model
        from aesthetica.segment.models import find_model
        find_model("selfie_multiclass_256x256.tflite")
        return os.path.exists(_resolve_model())
    except Exception:
        return False


needs_models = pytest.mark.skipif(not _model_ok(), reason="MediaPipe models not installed")


def _sha(p: Path) -> str:
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def _tree_hashes(d: Path) -> dict:
    return {str(p.relative_to(d)): _sha(p) for p in sorted(d.rglob("*")) if p.is_file()}


@pytest.fixture(scope="module", autouse=True)
def _isolated_app_support(tmp_path_factory):
    """The simulation hash index lives in the app-support folder: isolate it per test module."""
    import os
    old = os.environ.get("AESTHETICA_APP_SUPPORT")
    os.environ["AESTHETICA_APP_SUPPORT"] = str(tmp_path_factory.mktemp("appsupport"))
    yield
    if old is None:
        os.environ.pop("AESTHETICA_APP_SUPPORT", None)
    else:
        os.environ["AESTHETICA_APP_SUPPORT"] = old


@pytest.fixture(scope="module")
def adir(tmp_path_factory):
    """A real analysis directory (pipeline output) for the bundled synthetic face, upscaled to 640 px."""
    from aesthetica.pipeline import analyze
    d = tmp_path_factory.mktemp("analysis")
    (d / "inputs").mkdir()
    im = Image.open(pyio.BytesIO(jpeg_bytes())).convert("RGB")
    im = im.resize((im.width * 2, im.height * 2), Image.BICUBIC)
    src = d / "inputs" / "face.jpg"
    im.save(src, "JPEG", quality=94)
    analyze([str(src)], {"output_dir": str(d), "tta": 1})
    assert (d / "result.json").exists()
    return d


@pytest.fixture(scope="module")
def protected(adir):
    """Hashes of everything that simulations must never modify."""
    return {k: v for k, v in _tree_hashes(adir).items() if not k.startswith("simulations")}


def _img(path) -> np.ndarray:
    return np.asarray(Image.open(path).convert("RGB"))


def _diff(out: np.ndarray, orig: np.ndarray) -> np.ndarray:
    """Per-pixel max abs difference, with the SIMULATION badge corner (bottom right) blanked out."""
    d = np.abs(out.astype(int) - orig.astype(int)).max(-1)
    H, W = d.shape
    d[int(H * 0.84):, int(W * 0.45):] = 0
    return d


def _orig(adir) -> np.ndarray:
    from aesthetica.io import load_image
    return load_image(str(adir / "inputs" / "face.jpg")).rgb


# ------------------------------------------------------------------------------------------------ pure units
def test_param_validation_units():
    specs = (sp.Param("a", "float", 0.5, 0.0, 1.0), sp.Param("e", "enum", "x", choices=("x", "y"), aliases=("ee",)),
             sp.Param("c", "color", None, nullable=True), sp.Param("b", "bool", False))
    assert sp.validate("k", specs, None) == {"a": 0.5, "e": "x", "c": None, "b": False}
    assert sp.validate("k", specs, {"ee": "Y", "c": "#abc"}) == {"a": 0.5, "e": "y", "c": "#AABBCC", "b": False}
    for bad in ({"a": 2.0}, {"a": "1"}, {"a": float("nan")}, {"e": "z"}, {"c": "#12"}, {"b": 1}, {"zz": 1},
                {"e": "x", "ee": "y"}):
        with pytest.raises(SimulationParamError):
            sp.validate("k", specs, bad)
    with pytest.raises(SimulationParamError):
        sp.validate("k", specs, ["not", "a", "dict"])


def test_param_error_maps_to_jsonrpc_invalid_params():
    e = SimulationParamError("x", kind="k", param="p", valid=[1])
    assert isinstance(e, ValueError)
    assert e.code == -32602 and e.data["param"] == "p"
    from aesthetica.server import RpcError
    assert isinstance(e, RpcError)


def test_badge_and_png_metadata(tmp_path):
    rgb = np.full((200, 300, 3), 128, np.uint8)
    out = label.draw_badge(rgb, "bottom_right", 1.0, "sub line")
    assert out.shape == rgb.shape and not np.array_equal(out, rgb)
    assert np.array_equal(out[:50, :50], rgb[:50, :50])                     # only the chosen corner
    tl = label.draw_badge(rgb, "top_left", 1.0)
    assert not np.array_equal(tl[:40, :120], rgb[:40, :120])
    p = tmp_path / "x.png"
    label.write_png(p, out, label.png_metadata("demo", {"a": 1}))
    md = label.read_metadata(p)
    assert md[label.SIM_KEY] == "true" and json.loads(md["Aesthetica-Parameters"]) == {"a": 1}
    assert "SIMULATED" in md["Description"]
    assert is_simulation(p)
    q = tmp_path / "plain.png"
    Image.fromarray(rgb).save(q)
    assert not is_simulation(q)


def test_warp_utilities():
    rgb = (np.random.default_rng(0).uniform(0, 255, (120, 160, 3))).astype(np.uint8)
    f0 = np.zeros((120, 160, 2), np.float32)
    out, moved = apply_warp(rgb, f0)
    assert np.array_equal(out, rgb) and moved.sum() == 0
    f = displacement_field((120, 160), np.array([[80, 60]]), np.array([[3.0, 0.0]]), 12.0,
                           anchors=np.array([[20, 20]]), anchor_sigma=8.0, w_bg=0.01)
    assert abs(f[60, 80, 0] - 3.0) < 0.6 and abs(f[0, 0]).max() < 0.05
    assert jacobian_min(f) > 0.5
    out, moved = apply_warp(rgb, f)
    assert moved[60, 80] == 1 and moved[0, 0] == 0 and np.array_equal(out[0, 0], rgb[0, 0])


def test_capabilities_without_analysis():
    c = simulate(kind="capabilities")
    assert set(c["kinds"]) >= {"hair_colour", "glasses", "facial_hair", "brows", "makeup", "geometry_warp",
                               "hairstyle", "combo"}
    assert c["kinds"]["geometry_warp"]["educational"] is True
    assert c["kinds"]["hairstyle"]["experimental"] is True
    assert capabilities()["labelling"]["png_text_key"] == label.SIM_KEY
    assert "lama" in c["kinds"]["facial_hair"]["availability"]


def test_unknown_kind_and_missing_args(tmp_path):
    with pytest.raises(SimulationParamError) as ei:
        simulate(str(tmp_path), "img0", "teleport", {})
    assert "Valid kinds" in str(ei.value) and "hair_colour" in ei.value.valid
    with pytest.raises(SimulationParamError):
        simulate(str(tmp_path), "img0", None, {})
    with pytest.raises(SimulationParamError):
        simulate(None, "img0", "hair_colour", {"preset": "auburn"})
    with pytest.raises(SimulationParamError):          # params validated before any file access
        simulate(str(tmp_path / "nope"), "img0", "hair_colour", {"preset": "nope"})
    with pytest.raises(SimulationInputError):
        simulate(str(tmp_path / "nope"), "img0", "hair_colour", {"preset": "auburn"})
    with pytest.raises(SimulationParamError):
        simulate(str(tmp_path), "img0", "hair_colour", {"preset": "auburn"}, bogus=1)
    with pytest.raises(SimulationParamError):
        simulate(str(tmp_path), "img0", "glasses", {"max_side": 99999})


# ------------------------------------------------------------------------------------------------ features
def _check_output(adir, r, kind):
    p = Path(r["path"])
    assert p.exists() and p.parent == adir / "simulations"
    assert r["label"] == "Simulation" and r["simulation"] is True and r["kind"] == kind
    md = label.read_metadata(p)
    assert md[label.SIM_KEY] == "true" and md["Aesthetica-Kind"] == kind
    assert json.loads(md["Aesthetica-Parameters"])  # parameters recorded
    assert md["Aesthetica-Source-SHA256"] == _sha(adir / "inputs" / "face.jpg")
    side = json.loads(p.with_suffix(".json").read_text())
    assert side["simulation"] is True and side["metadata"][label.SIM_KEY] == "true"
    assert r["preservation"]["changed_pixels_outside_mask"] == 0
    assert any("not a prediction" in n.lower() or "educational" in n.lower() for n in r["notes"])
    return _img(p)


@needs_models
def test_hair_colour_preset_custom_and_repeatability(adir, protected):
    r1 = simulate(str(adir), "img0", "hair_colour", {"preset": "auburn"})
    out = _check_output(adir, r1, "hair_colour")
    assert out.shape == _orig(adir).shape
    r2 = simulate(str(adir), "img0", "hair_colour", {"preset": "auburn"})
    assert r2["path"] == r1["path"]
    b1 = Path(r1["path"]).read_bytes()
    r3 = simulate(str(adir), "img0", "hair_colour", {"preset": "auburn"})
    assert Path(r3["path"]).read_bytes() == b1                                # byte-identical repeat
    r4 = simulate(str(adir), "img0", "hair_colour", {"color_hex": "#AA5533", "strength": 0.5, "gradient": "ombre"})
    assert r4["path"] != r1["path"]
    r6 = simulate(str(adir), "img0", "hair_colour", {"preset": "chestnut", "gradient": "roots", "label_corner": "top_left"})
    assert r6["preservation"]["changed_pixels_outside_mask"] == 0
    r5 = simulate(str(adir), "img0", "hair_colour", {"preset": "salt_and_pepper"})
    assert r5["diagnostics"]["grey_fraction"] == pytest.approx(0.3)
    with pytest.raises(SimulationParamError):
        simulate(str(adir), "img0", "hair_colour", {})
    assert {k: v for k, v in _tree_hashes(adir).items() if not k.startswith("simulations")} == protected


@needs_models
@pytest.mark.parametrize("style,extra", [("rectangular", {}), ("aviator", {"lens_tint": "gradient_grey"}),
                                         ("cat_eye", {"frame_color": "tortoise"}), ("rimless", {}),
                                         ("browline", {"size": "large"})])
def test_glasses_styles(adir, style, extra):
    r = simulate(str(adir), "img0", "glasses", {"style": style, **extra})
    out = _check_output(adir, r, "glasses")
    fit = r["fit"]
    assert fit["width_verdict"] in ("about_right", "narrower_than_face", "wider_than_face")
    assert fit["frame_width_mm"] > 100 and fit["evidence_class"] == 4
    orig = _orig(adir)
    diff = _diff(out, orig)
    from aesthetica.simulate.context import load_context
    ctx = load_context(adir, "img0")
    y_mouth = int(ctx.P[13][1])
    assert diff[y_mouth + 5:].max() == 0                            # nothing drawn below the mouth


@needs_models
def test_glasses_fit_overlay_and_sunglasses_alias(adir):
    r = simulate(str(adir), "img0", "glasses", {"style": "round", "fit_overlay": True, "size": "small"})
    assert Path(r["fit_path"]).exists() and is_simulation(r["fit_path"])
    assert r["fit"]["lens_width_mm"] == 48.0
    s = simulate(str(adir), "img0", "sunglasses", {"style": "wayfarer"})
    assert s["params"]["lens_tint"] == "grey"
    with pytest.raises(SimulationParamError):
        simulate(str(adir), "img0", "glasses", {"style": "monocle"})
    with pytest.raises(SimulationParamError):
        simulate(str(adir), "img0", "glasses", {"lens_width_mm": 80})


@needs_models
def test_facial_hair_styles_preserve_eyes_and_lips(adir):
    from aesthetica.simulate.context import load_context
    from aesthetica.segment.regions import REGION_POLYGONS
    import cv2
    ctx = load_context(adir, "img0")
    orig = _orig(adir)
    for style in ("heavy_stubble", "short_beard", "moustache", "goatee"):
        r = simulate(str(adir), "img0", "facial_hair", {"style": style})
        out = _check_output(adir, r, "facial_hair")
        diff = _diff(out, orig)
        m = np.zeros(orig.shape[:2], np.uint8)
        for k in ("lips", "eye_r", "eye_l"):
            cv2.fillPoly(m, [np.round(ctx.P[REGION_POLYGONS[k]]).astype(np.int32)], 1)
        m = cv2.erode(m, np.ones((3, 3), np.uint8))
        assert diff[m > 0].max() == 0, style                      # lips and eyes untouched
        assert diff[: int(ctx.P[168][1])].max() == 0               # nothing above the nose bridge
    with pytest.raises(FeatureUnavailableError):
        simulate(str(adir), "img0", "facial_hair", {"style": "full_beard"})
    with pytest.raises(FeatureUnavailableError):
        simulate(str(adir), "img0", "facial_hair", {"style": "short_beard", "length_mm": 15})


@needs_models
def test_clean_shaven_runs(adir):
    r = simulate(str(adir), "img0", "facial_hair", {"style": "clean_shaven"})
    _check_output(adir, r, "facial_hair")
    assert r["diagnostics"]["classified_as"] in ("stubble_or_none", "beard")


def test_lama_optional_gating(monkeypatch):
    from aesthetica.simulate import inpaint
    monkeypatch.setenv("AESTHETICA_DISABLE_LAMA", "1")
    assert inpaint.lama_available() is False
    a = inpaint.availability()["lama"]
    assert a["optional_download"] is True and "Places2" in a["licence"]


@needs_models
def test_brows(adir):
    from aesthetica.simulate.context import load_context
    import cv2
    from aesthetica.segment.regions import REGION_POLYGONS
    ctx = load_context(adir, "img0")
    orig = _orig(adir)
    r = simulate(str(adir), "img0", "brows", {"thickness_delta": 0.6, "tail_extension_mm": 3, "tint_strength": 0.3})
    out = _check_output(adir, r, "brows")
    diff = _diff(out, orig)
    assert diff.max() > 0
    m = np.zeros(orig.shape[:2], np.uint8)
    for k in ("eye_open_r", "eye_open_l"):
        cv2.fillPoly(m, [np.round(ctx.P[REGION_POLYGONS[k]]).astype(np.int32)], 1)
    assert diff[m > 0].max() == 0                                   # eyes untouched
    assert diff[int(ctx.P[1][1]):].max() == 0                       # nothing below the nose tip
    r2 = simulate(str(adir), "img0", "brows", {"arch_lift_mm": 1.5, "position_mm": -1})
    assert r2["diagnostics"]["warp"] is True
    noop = simulate(str(adir), "img0", "brows", {})
    assert noop["preservation"]["edit_area_fraction"] == 0


@needs_models
@pytest.mark.parametrize("feature,amount", [("jaw_width", 0.08), ("nose_width", -0.1), ("lip_fullness", 0.2),
                                            ("eye_spacing", -0.05), ("face_width", 0.05), ("chin_projection", 0.1)])
def test_geometry_warp(adir, feature, amount):
    r = simulate(str(adir), "img0", "geometry_warp", {"feature": feature, "amount": amount})
    _check_output(adir, r, "geometry_warp")
    assert r["educational"] is True and Path(r["compare_path"]).exists()
    md = label.read_metadata(r["path"])
    assert md["Aesthetica-Educational"] == "true"
    assert r["info"]["achieved_change_2d"] == pytest.approx(amount, abs=0.01)
    assert r["diagnostics"]["jacobian_min"] > 0.05


@needs_models
def test_geometry_warp_bounds_and_measurement_mapping(adir):
    with pytest.raises(SimulationParamError):
        simulate(str(adir), "img0", "geometry_warp", {"feature": "nose_width", "amount": 0.2})
    with pytest.raises(SimulationParamError):
        simulate(str(adir), "img0", "geometry_warp", {"measurement_id": "skin_texture_index", "relative_change": 0.05})
    with pytest.raises(SimulationParamError):
        simulate(str(adir), "img0", "geometry_warp", {"feature": "jaw_width"})
    r = simulate(str(adir), "img0", "geometry_warp", {"measurement_id": "facial_index", "relative_change": 0.04})
    assert r["info"]["feature"] == "face_width" and r["info"]["requested_change"] == pytest.approx(-0.04)


@needs_models
def test_geometry_warp_keeps_other_landmarks(adir):
    """Nose-width warp: re-detected landmarks far from the nose barely move and their pixels are identical."""
    from aesthetica.detect import detect_faces
    from aesthetica.types import ImageInput
    r = simulate(str(adir), "img0", "geometry_warp", {"feature": "nose_width", "amount": 0.1, "compare": False})
    out = _img(r["path"])
    orig = _orig(adir)
    f0 = detect_faces(ImageInput("a", "image", "", orig), tta=1)[0].landmarks
    f1 = detect_faces(ImageInput("b", "image", "", out), tta=1)[0].landmarks
    far = [33, 133, 362, 263, 159, 386, 70, 300, 10, 152]
    shift = np.linalg.norm(f1[far, :2] - f0[far, :2], axis=1)
    # the detector is a holistic regressor: a changed nose nudges distant points slightly even though their
    # pixels are identical (checked below); median < 1 px, max < 3 px at this resolution
    assert np.median(shift) < 1.0 and shift.max() < 3.0
    d = _diff(out, orig)
    for i in (33, 263, 10):
        x, y = np.round(f0[i, :2]).astype(int)
        assert d[y - 3:y + 4, x - 3:x + 4].max() == 0
    # NB: MediaPipe registers only a fraction of a local warp (research/simulation/BENCHMARK.md), so the achieved
    # change is checked on the warped landmark positions (test_geometry_warp), not by re-detection.


@needs_models
def test_makeup(adir):
    r = simulate(str(adir), "img0", "makeup", {"lip_tint": "rose", "under_eye_strength": 0.5})
    _check_output(adir, r, "makeup")
    with pytest.raises(SimulationParamError):
        simulate(str(adir), "img0", "makeup", {})


@needs_models
def test_hairstyle_limited_and_generative_disabled(adir):
    with pytest.raises(FeatureUnavailableError):
        simulate(str(adir), "img0", "hairstyle", {"generative_style": "pixie cut"})
    with pytest.raises(SimulationParamError):
        simulate(str(adir), "img0", "hairstyle", {})


@needs_models
def test_combo_and_restrictions(adir):
    r = simulate(str(adir), "img0", "combo", {"steps": [{"kind": "hair_colour", "params": {"preset": "dark_brown"}},
                                                         {"kind": "glasses", "params": {"style": "oval"}}],
                                               "compare": True})
    _check_output(adir, r, "combo")
    assert [s["kind"] for s in r["params"]["steps"]] == ["hair_colour", "glasses"]
    with pytest.raises(SimulationParamError):
        simulate(str(adir), "img0", "combo", {"steps": [{"kind": "geometry_warp", "params": {}}]})
    with pytest.raises(SimulationParamError):
        simulate(str(adir), "img0", "combo", {"steps": []})


@needs_models
def test_never_feeds_back_and_refuses_simulated_sources(adir, protected):
    r = simulate(str(adir), "img0", "makeup", {"lip_tint": "red"})
    assert {k: v for k, v in _tree_hashes(adir).items() if not k.startswith("simulations")} == protected
    with pytest.raises(SimulationInputError) as ei:
        simulate(str(adir), "img0", "hair_colour", {"preset": "auburn"}, source_path=r["path"])
    assert ei.value.code == "simulation_as_source"
    # a simulation copied elsewhere (renamed) is still recognised by its PNG text chunk
    other = adir.parent / "renamed.png"
    shutil.copy(r["path"], other)
    assert is_simulation(other)
    with pytest.raises(SimulationInputError):
        simulate(str(adir), "img0", "hair_colour", {"preset": "auburn"}, source_path=str(other))
    with pytest.raises(SimulationParamError):
        simulate(str(adir), "img9", "hair_colour", {"preset": "auburn"})


@needs_models
def test_redetection_without_stored_geometry(tmp_path):
    """Minimal analysis dir (copied input + result.json without landmarks): landmarks are re-detected."""
    d = tmp_path / "a"
    (d / "inputs").mkdir(parents=True)
    Image.open(pyio.BytesIO(jpeg_bytes())).convert("RGB").save(d / "inputs" / "me.jpg", "JPEG", quality=95)
    (d / "result.json").write_text(json.dumps({"inputs": [{"input_id": "img0", "source_name": "me.jpg"}]}))
    r = simulate(str(d), "img0", "glasses", {"style": "round"})
    assert Path(r["path"]).exists() and r["pose_source"] in ("re-estimated", "weak_perspective_fallback")
    assert any("re-detected" in n for n in r["notes"])


@needs_models
def test_jsonrpc_simulate(adir):
    from aesthetica.server import Server

    class Sink(pyio.StringIO):
        def messages(self):
            return [json.loads(x) for x in self.getvalue().splitlines() if x.strip()]
    out = Sink()
    srv = Server(rx=pyio.StringIO(""), tx=out)
    req = {"jsonrpc": "2.0", "id": 1, "method": "simulate",
           "params": {"analysis_dir": str(adir), "input_id": "img0", "kind": "makeup", "params": {"lip_tint": "nude"}}}
    srv.handle_line(json.dumps(req))
    req2 = {"jsonrpc": "2.0", "id": 2, "method": "simulate",
            "params": {"analysis_dir": str(adir), "input_id": "img0", "kind": "warp_drive", "params": {}}}
    srv.handle_line(json.dumps(req2))
    req3 = {"jsonrpc": "2.0", "id": 3, "method": "simulate",
            "params": {"analysis_dir": str(adir), "input_id": "img0", "kind": "facial_hair",
                       "params": {"style": "full_beard"}}}
    srv.handle_line(json.dumps(req3))
    t0 = time.time()
    while srv._jobs and time.time() - t0 < 120:
        time.sleep(0.05)
    srv._pool.shutdown(wait=True)
    msgs = {m.get("id"): m for m in out.messages()}
    assert Path(msgs[1]["result"]["path"]).exists() and msgs[1]["result"]["label"] == "Simulation"
    assert msgs[2]["error"]["code"] == -32602 and "Valid kinds" in msgs[2]["error"]["message"]
    assert msgs[3]["error"]["code"] == -32002 and "not available" in msgs[3]["error"]["message"]


@needs_models
def test_profile_view_refused(adir, monkeypatch):
    from aesthetica.simulate import context as sc
    monkeypatch.setattr(sc.FaceContext, "yaw_deg", lambda self: 70.0)
    with pytest.raises(SimulationInputError) as ei:
        simulate(str(adir), "img0", "glasses", {"style": "round"})
    assert ei.value.code == "unsupported_view"



# ------------------------------------------------------------------------------------------------ robust recognition
def _reencode(src, dst, quality=70, scale=1.0, crop=None):
    im = Image.open(src).convert("RGB")
    if crop is not None:
        w, h = im.size
        im = im.crop((int(crop[0] * w), int(crop[1] * h), int(crop[2] * w), int(crop[3] * h)))
    if scale != 1.0:
        im = im.resize((max(1, int(im.width * scale)), max(1, int(im.height * scale))), Image.BICUBIC)
    im.save(dst, "JPEG", quality=quality)
    return dst


def test_badge_detector_units(tmp_path):
    from aesthetica.simulate.fingerprint import detect_badge
    rng = np.random.default_rng(3)
    base = (rng.uniform(60, 200, (1024, 1365, 3))).astype(np.uint8)
    import cv2
    base = cv2.GaussianBlur(base, (0, 0), 6)
    assert not detect_badge(base)["found"]
    for corner in ("top_left", "top_right", "bottom_left", "bottom_right"):
        for sc in (0.6, 1.0, 2.0):
            im = label.draw_badge(base, corner, sc, "Illustration only - not a photo of a real outcome")
            p = _reencode_arr(im, tmp_path / "b.jpg", 70, 0.5)
            b = detect_badge(np.asarray(Image.open(p).convert("RGB")))
            assert b["found"], (corner, sc, b)          # (corner zones overlap; the position is not asserted)


def _reencode_arr(arr, dst, quality, scale):
    im = Image.fromarray(arr)
    im = im.resize((int(im.width * scale), int(im.height * scale)), Image.BICUBIC)
    im.save(dst, "JPEG", quality=quality)
    return dst


@needs_models
def test_reencoded_resized_cropped_simulations_are_recognised(adir, tmp_path):
    from aesthetica.simulate.fingerprint import check
    r = simulate(str(adir), "img0", "glasses", {"style": "aviator", "lens_tint": "grey"})
    sim = r["path"]
    c = check(_reencode(sim, tmp_path / "q70.jpg", 70))
    assert "visible_badge" in c["reasons"] and "registry_match" in c["reasons"] and "png_metadata" not in c["reasons"]
    assert is_simulation(_reencode(sim, tmp_path / "half.jpg", 85, 0.5))
    # badge cropped away: the perceptual-hash registry still recognises it
    c = check(_reencode(sim, tmp_path / "nobadge.jpg", 85, crop=(0.0, 0.0, 1.0, 0.85)))
    assert not c["badge"]["found"] and "registry_match" in c["reasons"]
    c = check(_reencode(sim, tmp_path / "crop5.jpg", 85, crop=(0.05, 0.03, 0.97, 0.95)))
    assert c["is_simulation"]


@needs_models
def test_original_photo_is_never_flagged(adir, tmp_path):
    """Several simulations of the photo are registered; the original (also re-encoded / resized / cropped) is not
    refused - its edited regions match the original's signature, not the simulation's."""
    from aesthetica.simulate.fingerprint import check
    simulate(str(adir), "img0", "hair_colour", {"preset": "platinum_blonde"})
    simulate(str(adir), "img0", "facial_hair", {"style": "short_beard"})
    src = adir / "inputs" / "face.jpg"
    assert not check(src)["is_simulation"]
    for name, kw in (("q70", {"quality": 70}), ("half", {"quality": 85, "scale": 0.5}),
                     ("crop", {"quality": 85, "crop": (0.1, 0.1, 0.9, 0.9)})):
        c = check(_reencode(src, tmp_path / f"o_{name}.jpg", **kw))
        assert not c["is_simulation"], (name, c)
    from aesthetica.io import load_image
    load_image(str(src))   # the core loader accepts the original


@needs_models
def test_load_image_refuses_reencoded_simulation(adir, tmp_path):
    from aesthetica.errors import InputError
    from aesthetica.io import load_image
    r = simulate(str(adir), "img0", "facial_hair", {"style": "short_beard"})
    q = _reencode(r["path"], tmp_path / "shared.jpg", 70)
    with pytest.raises(InputError) as ei:
        load_image(str(q))
    assert ei.value.code == "simulated_image"


@needs_models
def test_registry_holds_hashes_only_and_is_deleted_with_the_analysis(tmp_path):
    import os
    from aesthetica.simulate.fingerprint import INDEX_FILE, app_support_dir, check
    d = tmp_path / "a2"
    (d / "inputs").mkdir(parents=True)
    from PIL import ImageOps     # mirrored: a different photo from the module's analysis (no shared hashes)
    ImageOps.mirror(Image.open(pyio.BytesIO(jpeg_bytes())).convert("RGB").resize((640, 640))).save(
        d / "inputs" / "me.jpg", "JPEG", quality=95)
    (d / "result.json").write_text(json.dumps({"inputs": [{"input_id": "img0", "source_name": "me.jpg"}]}))
    r = simulate(str(d), "img0", "glasses", {"style": "round", "frame_color": "red"})
    reg = json.loads((d / "simulations" / "registry.json").read_text())
    e = reg["entries"][0]
    assert set(e) == {"file", "kind", "size", "windows", "edit_box", "sig_sim", "sig_orig"}
    assert all(isinstance(w[4], str) and len(w[4]) <= 16 for w in e["windows"])     # 64-bit hex hashes
    assert len(e["sig_sim"]["c"]) == 32 and (d / "simulations" / "registry.json").stat().st_size < 20000
    idx = json.loads((app_support_dir() / INDEX_FILE).read_text())
    assert str(d.resolve()) in idx["analysis_dirs"]
    q = _reencode(r["path"], tmp_path / "copy.jpg", 85, crop=(0.0, 0.0, 1.0, 0.85))
    assert "registry_match" in check(q)["reasons"]
    shutil.rmtree(d)                                  # user deletes the analysis -> its hashes are gone
    assert "registry_match" not in check(q)["reasons"]
    assert not os.path.exists(d)
