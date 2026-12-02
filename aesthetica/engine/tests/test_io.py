"""Tests for aesthetica.io (image + video decoding, EXIF, typed errors)."""
from __future__ import annotations

import io as pyio
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from aesthetica.errors import InputError
from aesthetica.io import load_image, load_video_frames, probe_video, sniff_format
from aesthetica.io.exif import jpeg_quality_estimate, match_software, BEAUTY_APPS
from aesthetica.detect._selftest_image import jpeg_bytes


def _face_img() -> Image.Image:
    return Image.open(pyio.BytesIO(jpeg_bytes())).convert("RGB")


def _pattern(w=200, h=120) -> Image.Image:
    a = np.zeros((h, w, 3), np.uint8)
    a[: h // 3, : w // 3] = (255, 0, 0)     # red block top-left
    a[-h // 3:, -w // 4:] = (0, 0, 255)     # blue block bottom-right
    a[h // 3: 2 * h // 3] = (0, 255, 0)
    return Image.fromarray(a)


def _expect_code(path, code):
    with pytest.raises(InputError) as ei:
        load_image(str(path))
    assert ei.value.code == code, ei.value
    return ei.value


# ------------------------------------------------------------------------------------------------ formats
@pytest.mark.parametrize("fmt,ext", [("JPEG", ".jpg"), ("PNG", ".png"), ("WEBP", ".webp"), ("TIFF", ".tif"),
                                     ("BMP", ".bmp"), ("GIF", ".gif")])
def test_formats_decode(tmp_path, fmt, ext):
    im = _face_img()
    p = tmp_path / f"face{ext}"
    im.save(p, fmt)
    out = load_image(str(p), "x")
    assert out.rgb.shape == (320, 320, 3) and out.rgb.dtype == np.uint8
    assert out.input_id == "x" and out.kind == "image"
    assert out.exif["file_format"] in ("jpeg", "png", "webp", "tiff", "bmp", "gif")
    assert len(out.exif["file_sha256"]) == 64


def test_heic_decode(tmp_path):
    pillow_heif = pytest.importorskip("pillow_heif")
    p = tmp_path / "face.heic"
    try:
        _face_img().save(p, format="HEIF", quality=90)
    except Exception as e:  # encoder may be missing in some wheels
        pytest.skip(f"HEIF encoder unavailable: {e}")
    out = load_image(str(p))
    assert out.exif["file_format"] == "heif"
    assert out.rgb.shape == (320, 320, 3)
    assert pillow_heif is not None


def test_sniff_format():
    assert sniff_format(b"\xff\xd8\xff\xe0" + b"\0" * 20) == "jpeg"
    assert sniff_format(b"\x89PNG\r\n\x1a\n" + b"\0" * 8) == "png"
    assert sniff_format(b"\0\0\0\x18ftypheic" + b"\0" * 8) == "heif"
    assert sniff_format(b"\0\0\0\x18ftypisom" + b"\0" * 8) == "video"
    assert sniff_format(b"hello world, plain text") is None
    assert sniff_format(b"ab") is None


# ------------------------------------------------------------------------------------------------ EXIF
def test_exif_orientation_applied(tmp_path):
    im = _pattern(200, 120)
    ex = Image.Exif()
    ex[0x0112] = 6  # rotate 90 CW to display
    p = tmp_path / "rot.jpg"
    im.save(p, "JPEG", exif=ex.tobytes(), quality=95)
    out = load_image(str(p))
    assert out.exif["orientation"] == 6
    assert out.rgb.shape[:2] == (200, 120)  # portrait after transpose
    # red block (top-left in stored image) must now be top-right
    tr = out.rgb[:40, -30:].reshape(-1, 3).mean(0)
    assert tr[0] > 200 and tr[1] < 60 and tr[2] < 60


def test_exif_normalised_fields(tmp_path):
    ex = Image.Exif()
    ex[0x010F] = "Apple"
    ex[0x0110] = "iPhone 15 Pro"
    ex[0x0131] = "Facetune 2"
    ex[0x0132] = "2025:01:02 03:04:05"
    sub = ex.get_ifd(0x8769)
    sub[0x920A] = 6.86            # FocalLength
    sub[0xA405] = 24              # FocalLengthIn35mmFilm
    sub[0xA404] = 1.5             # DigitalZoomRatio
    sub[0x8827] = 125             # ISO
    sub[0x829A] = 0.01            # ExposureTime
    sub[0xA434] = "iPhone 15 Pro back triple camera 6.86mm f/1.78"
    sub[0xA420] = "ABC123"
    p = tmp_path / "exif.jpg"
    _face_img().save(p, "JPEG", exif=ex.tobytes(), quality=90)
    e = load_image(str(p)).exif
    assert e["has_exif"] is True
    assert e["make"] == "Apple" and e["model"] == "iPhone 15 Pro"
    assert e["focal_35mm"] == 24 and abs(e["focal_mm"] - 6.86) < 1e-3
    assert abs(e["digital_zoom"] - 1.5) < 1e-6
    assert e["iso"] == 125 and abs(e["exposure_time_s"] - 0.01) < 1e-6
    assert e["beauty_app"] == "facetune"
    assert e["datetime"] == "2025:01:02 03:04:05"
    assert e["image_unique_id"] == "ABC123"
    assert "back" in e["lens_model"]
    assert e["has_gps"] is False
    assert 80 <= e["jpeg_quality_estimate"] <= 95
    import json
    json.dumps(e)  # JSON-serialisable


def test_software_matching():
    assert match_software("Adobe Photoshop Lightroom Classic 13.0", ("lightroom",)) == "lightroom"
    assert match_software("17.1.2", BEAUTY_APPS) is None
    assert match_software("snowflake", ("snow",)) is None  # word-boundary match


def test_jpeg_quality_estimate_monotonic(tmp_path):
    qs = []
    for q in (30, 60, 90):
        b = pyio.BytesIO()
        _face_img().save(b, "JPEG", quality=q)
        qs.append(jpeg_quality_estimate(Image.open(pyio.BytesIO(b.getvalue())).quantization))
    assert qs[0] < qs[1] < qs[2]
    assert abs(qs[1] - 60) <= 3 and abs(qs[2] - 90) <= 3


# ------------------------------------------------------------------------------------------------ pixel modes
def test_png_alpha_composited(tmp_path):
    a = np.zeros((100, 100, 4), np.uint8)
    a[..., 0] = 255
    a[:, 50:, 3] = 255  # left half transparent
    p = tmp_path / "alpha.png"
    Image.fromarray(a, "RGBA").save(p)
    out = load_image(str(p))
    assert out.exif["had_alpha"] is True
    assert abs(out.exif["alpha_fraction_transparent"] - 0.5) < 0.01
    assert tuple(out.rgb[50, 10]) == (128, 128, 128)
    assert tuple(out.rgb[50, 90]) == (255, 0, 0)


def test_grayscale_and_16bit(tmp_path):
    g = _face_img().convert("L")
    p = tmp_path / "gray.png"
    g.save(p)
    out = load_image(str(p))
    assert out.rgb.shape == (320, 320, 3) and out.exif["grayscale"] is True
    a16 = (np.asarray(g).astype(np.uint16) * 257)
    p16 = tmp_path / "g16.png"
    Image.fromarray(a16).save(p16)  # uint16 -> mode I;16
    out16 = load_image(str(p16))
    assert out16.exif["bit_depth"] == 16
    assert np.abs(out16.rgb[..., 0].astype(int) - np.asarray(g).astype(int)).max() <= 1


def test_huge_image_downscaled(tmp_path):
    big = Image.new("RGB", (4000, 3000), (120, 100, 90))
    p = tmp_path / "big.jpg"
    big.save(p, "JPEG", quality=80)
    out = load_image(str(p), max_analysis_pixels=2_000_000)
    assert out.width * out.height <= 2_000_000 * 1.05
    assert out.exif["original_width"] == 4000
    assert abs(out.exif["decode_scale"] - out.width / 4000) < 1e-9
    pp = tmp_path / "big.png"
    Image.new("RGB", (3000, 2000), (1, 2, 3)).save(pp)
    outp = load_image(str(pp), max_analysis_pixels=1_000_000)
    assert outp.width * outp.height <= 1_000_000 * 1.05


def test_pixel_budget_refusal(tmp_path, monkeypatch):
    import aesthetica.io.image as im
    p = tmp_path / "x.png"
    Image.new("RGB", (400, 300)).save(p)
    monkeypatch.setattr(im, "MAX_PIXELS", 100_000)
    _expect_code(p, "too_large")


# ------------------------------------------------------------------------------------------------ errors
def test_not_found(tmp_path):
    _expect_code(tmp_path / "nope.jpg", "not_found")


def test_empty_file(tmp_path):
    p = tmp_path / "empty.jpg"
    p.write_bytes(b"")
    _expect_code(p, "no_image_data")


def test_non_image_file(tmp_path):
    p = tmp_path / "notes.jpg"
    p.write_text("this is not an image at all, just text\n" * 10)
    e = _expect_code(p, "unsupported_format")
    assert e.details["detected"] == "unknown"


def test_pdf_rejected(tmp_path):
    p = tmp_path / "doc.png"
    p.write_bytes(b"%PDF-1.4\n" + b"0" * 200)
    _expect_code(p, "unsupported_format")


def test_truncated_jpeg(tmp_path):
    b = pyio.BytesIO()
    _face_img().save(b, "JPEG", quality=90)
    data = b.getvalue()
    p = tmp_path / "trunc.jpg"
    p.write_bytes(data[: len(data) // 2])
    _expect_code(p, "corrupted")


def test_garbage_after_header(tmp_path):
    p = tmp_path / "bad.png"
    p.write_bytes(b"\x89PNG\r\n\x1a\n" + bytes(range(256)) * 4)
    _expect_code(p, "corrupted")


def test_one_pixel_image(tmp_path):
    p = tmp_path / "px.png"
    Image.new("RGB", (1, 1)).save(p)
    e = _expect_code(p, "too_small")
    assert e.details["width"] == 1


def test_video_passed_to_load_image(tmp_path):
    if not shutil.which("ffmpeg"):
        pytest.skip("ffmpeg missing")
    p = _make_video(tmp_path, rotate=None)
    _expect_code(p, "unsupported_format")


# ------------------------------------------------------------------------------------------------ video
def _make_video(tmp_path: Path, rotate=None, seconds=3, fps=10, name="v.mp4") -> Path:
    frames = tmp_path / "frames"
    frames.mkdir(exist_ok=True)
    base = np.asarray(_pattern(160, 96))
    for i in range(seconds * fps):
        a = base.copy()
        a[-8:, : 4 + i * 4] = 255  # progress bar encodes the frame index
        Image.fromarray(a).save(frames / f"f{i:04d}.png")
    raw = tmp_path / "raw.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-framerate", str(fps), "-i", str(frames / "f%04d.png"),
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "12", str(raw)], check=True)
    if rotate is None:
        return raw
    out = tmp_path / name
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-display_rotation", str(rotate), "-i", str(raw), "-c", "copy",
                    str(out)], check=True)
    return out


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg missing")
def test_video_metadata_and_sampling(tmp_path):
    p = _make_video(tmp_path)
    meta = probe_video(str(p))
    assert meta["codec"] == "h264" and abs(meta["fps"] - 10) < 0.01 and meta["n_frames"] == 30
    frames, m = load_video_frames(str(p), max_frames=5)
    assert len(frames) == 5 and m["decoder"] == "opencv"
    assert [f.frame_index for f in frames] == [3, 9, 15, 21, 27]
    assert all(f.kind == "video_frame" and f.rgb.shape == (96, 160, 3) for f in frames)
    assert abs(frames[1].timestamp_s - 0.9) < 1e-6
    # progress bar length encodes the index -> check the right frames were decoded
    bars = [int((f.rgb[-4, :, :].mean(1) > 200).sum()) for f in frames]
    assert bars == sorted(bars) and abs(bars[0] - (4 + 3 * 4)) <= 3


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg missing")
@pytest.mark.parametrize("rot", [90, -90, 180])
def test_video_rotation_matches_ffmpeg_autorotate(tmp_path, rot):
    p = _make_video(tmp_path, rotate=rot, name=f"r{rot}.mp4")
    frames, meta = load_video_frames(str(p), max_frames=1, strategy="all")
    ref = tmp_path / "ref.png"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(p), "-frames:v", "1", str(ref)], check=True)
    want = np.asarray(Image.open(ref).convert("RGB")).astype(int)
    got = frames[0].rgb.astype(int)
    assert got.shape == want.shape, (got.shape, want.shape, meta["rotation_deg"])
    assert np.abs(got - want).mean() < 6.0


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg missing")
def test_video_ffmpeg_fallback_and_long_seek(tmp_path):
    from aesthetica.io.video import _decode_ffmpeg, _decode_opencv
    p = _make_video(tmp_path, seconds=40, fps=10)  # 400 frames -> seek path
    meta = probe_video(str(p))
    tg = [50, 200, 350]
    a = _decode_opencv(str(p), meta, tg, None)
    b = _decode_ffmpeg(str(p), meta, tg, None)
    assert [i for i, _ in a] == tg and [i for i, _ in b] == tg
    for (_, x), (_, y) in zip(a, b):
        assert np.abs(x.astype(int) - y.astype(int)).mean() < 6.0


def test_video_errors(tmp_path):
    with pytest.raises(InputError) as ei:
        load_video_frames(str(tmp_path / "missing.mp4"))
    assert ei.value.code == "not_found"
    p = tmp_path / "junk.mp4"
    p.write_bytes(b"\0\0\0\x18ftypisom" + b"\x13" * 500)
    with pytest.raises(InputError) as ei:
        load_video_frames(str(p))
    assert ei.value.code in ("unsupported_format", "video_decode_failed")
