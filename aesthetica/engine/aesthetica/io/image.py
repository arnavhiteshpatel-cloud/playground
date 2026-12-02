"""Still-image decoding: format sniffing, robust decode, EXIF orientation, colour management, typed errors."""
from __future__ import annotations

import hashlib
import io as _pyio
import os
import warnings
from pathlib import Path
from typing import Optional

import numpy as np
from PIL import Image, ImageCms, ImageOps, UnidentifiedImageError

from ..errors import InputError
from ..types import ImageInput
from .exif import extract_exif, jpeg_quality_estimate, parse_xmp

try:  # HEIC/HEIF (iPhone default) support
    import pillow_heif

    pillow_heif.register_heif_opener()
    _HEIF_OK = True
except Exception:  # pragma: no cover - optional at runtime, required by pyproject
    _HEIF_OK = False

MIN_SIDE_PX = 64                 # smaller images cannot contain an analysable face
MAX_PIXELS = 300_000_000         # hard refusal (decompression-bomb protection)
MAX_ANALYSIS_PIXELS = 50_000_000  # larger images are decoded at reduced scale (no analysis benefit above this)
Image.MAX_IMAGE_PIXELS = MAX_PIXELS

IMAGE_EXTS = {".jpg", ".jpeg", ".jpe", ".png", ".heic", ".heif", ".hif", ".webp", ".tif", ".tiff", ".bmp",
              ".gif", ".avif"}
VIDEO_EXTS = {".mp4", ".mov", ".m4v", ".avi", ".mkv", ".webm", ".3gp", ".mts", ".m2ts"}

_HEIF_BRANDS = {b"heic", b"heix", b"hevc", b"hevx", b"heim", b"heis", b"mif1", b"msf1", b"avif", b"avis", b"mif2"}
_VIDEO_BRANDS = {b"isom", b"iso2", b"iso4", b"iso5", b"iso6", b"mp41", b"mp42", b"qt  ", b"M4V ", b"M4VP", b"3gp4",
                 b"3gp5", b"3gp6", b"3g2a", b"avc1", b"dash", b"mmp4", b"MSNV", b"crx "}


def sniff_format(head: bytes) -> Optional[str]:
    """Identify a file type from its first bytes. Returns a short format name or None."""
    if len(head) < 4:
        return None
    if head[:3] == b"\xff\xd8\xff":
        return "jpeg"
    if head[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if head[:6] in (b"GIF87a", b"GIF89a"):
        return "gif"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "webp"
    if head[:4] == b"RIFF" and head[8:12] == b"AVI ":
        return "video"
    if head[:4] in (b"II*\x00", b"MM\x00*"):
        return "tiff"
    if head[:2] == b"BM":
        return "bmp"
    if head[4:8] == b"ftyp":
        brand = head[8:12]
        if brand in _HEIF_BRANDS:
            return "heif"
        # scan compatible brands too (some HEIC files use 'mif1' major brand + 'heic' compatible)
        compat = head[16:64]
        for b in _HEIF_BRANDS:
            if b in compat and brand not in _VIDEO_BRANDS:
                return "heif"
        return "video"
    if head[:4] == b"\x1aE\xdf\xa3":
        return "video"  # Matroska / WebM
    if head[:4] in (b"%PDF",):
        return "pdf"
    return None


def _to_rgb_uint8(img: Image.Image, traits: dict) -> np.ndarray:
    """Convert any Pillow mode to HxWx3 uint8 RGB. Alpha is composited onto neutral grey (128)."""
    mode = img.mode
    traits["mode_original"] = mode
    traits["had_alpha"] = False
    traits["alpha_fraction_transparent"] = None
    if mode in ("I;16", "I;16B", "I;16L", "I;16N", "I"):
        a = np.asarray(img).astype(np.float64)
        mx = 65535.0 if (mode.startswith("I;16") or a.max() > 255) else 255.0
        traits["bit_depth"] = 16 if mx > 255 else 8
        g = np.clip(np.round(a / mx * 255.0), 0, 255).astype(np.uint8)
        return np.repeat(g[..., None], 3, axis=2)
    if mode == "F":
        a = np.asarray(img).astype(np.float64)
        lo, hi = np.nanpercentile(a, [0.1, 99.9]) if a.size else (0, 1)
        g = np.clip((a - lo) / max(hi - lo, 1e-9) * 255.0, 0, 255).astype(np.uint8)
        traits["bit_depth"] = 32
        return np.repeat(g[..., None], 3, axis=2)
    has_alpha = mode in ("RGBA", "LA", "PA", "RGBa", "La") or (mode == "P" and "transparency" in img.info)
    if has_alpha:
        # A-12: compositing used to run in float32 on the full-resolution image (~16 bytes/px plus temporaries):
        # an 8000x8000 RGBA PNG (64 MP, well under the 300 MP limit) was OOM-killed at > 5 GB. Composite in uint8.
        rgba = img.convert("RGBA")
        traits["had_alpha"] = True
        traits["alpha_fraction_transparent"] = float(np.mean(np.asarray(rgba.getchannel("A")) < 128))
        bg = Image.new("RGBA", rgba.size, (128, 128, 128, 255))
        return np.asarray(Image.alpha_composite(bg, rgba).convert("RGB"), dtype=np.uint8)
    if mode != "RGB":
        img = img.convert("RGB")
    return np.asarray(img, dtype=np.uint8)


def _icc_to_srgb(img: Image.Image, traits: dict) -> Image.Image:
    icc = img.info.get("icc_profile")
    traits["icc_profile"] = None
    traits["color_converted_to_srgb"] = False
    if not icc or img.mode not in ("RGB", "RGBA"):
        return img
    try:
        src = ImageCms.ImageCmsProfile(_pyio.BytesIO(icc))
        desc = (ImageCms.getProfileDescription(src) or "").strip()
        traits["icc_profile"] = desc[:120] or "embedded"
        if "srgb" in desc.lower().replace(" ", "").replace("-", ""):
            return img
        dst = ImageCms.createProfile("sRGB")
        out_mode = img.mode
        conv = ImageCms.profileToProfile(img, src, dst, outputMode=out_mode)
        if conv is not None:
            traits["color_converted_to_srgb"] = True
            return conv
    except Exception as e:  # malformed profile: keep pixels as-is, record it
        traits["icc_error"] = type(e).__name__
    return img


def _is_simulation(path: Path) -> bool:
    """Images written by aesthetica.simulate (PNG text chunk / simulations/ folder) must never be analysed."""
    try:
        from ..simulate import is_simulation
    except Exception:  # simulate module unavailable -> fall back to the documented marker
        try:
            if path.parent.name == "simulations":
                return True
            with Image.open(path) as im:
                return str((getattr(im, "text", {}) or {}).get("Aesthetica-Simulation", "")).lower() == "true"
        except Exception:
            return False
    try:
        return bool(is_simulation(str(path)))
    except Exception:
        return False


def file_sha256(path: str, chunk: int = 1 << 20) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            b = f.read(chunk)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def load_image(path: str, input_id: Optional[str] = None, max_analysis_pixels: int = MAX_ANALYSIS_PIXELS) -> ImageInput:
    """Decode an image file to an :class:`ImageInput` (RGB uint8, EXIF orientation applied).

    Raises :class:`aesthetica.errors.InputError` with codes ``not_found``, ``unreadable``,
    ``no_image_data``, ``unsupported_format``, ``corrupted``, ``too_small`` or ``too_large``.
    """
    p = Path(path)
    if not p.exists() or not p.is_file():
        raise InputError(f"File not found: {p.name}", "not_found", {"path": str(p)})
    try:
        size = p.stat().st_size
        with open(p, "rb") as f:
            head = f.read(64)
    except OSError as e:
        raise InputError(f"Cannot read file {p.name}: {e.strerror}", "unreadable", {"path": str(p)}) from e
    if size == 0 or not head:
        raise InputError(f"{p.name} is empty", "no_image_data", {"path": str(p)})
    if _is_simulation(p):
        raise InputError("This is a simulated image produced by Aesthetica; analysis is only run on original photos",
                         "simulated_image", {"path": str(p)})
    fmt = sniff_format(head)
    if fmt == "video":
        raise InputError(f"{p.name} is a video; use load_video_frames", "unsupported_format",
                         {"path": str(p), "detected": "video"})
    if fmt is None or fmt == "pdf":
        raise InputError(f"{p.name} is not a supported image format", "unsupported_format",
                         {"path": str(p), "detected": fmt or "unknown", "extension": p.suffix.lower()})
    if fmt == "heif" and not _HEIF_OK:  # pragma: no cover
        raise InputError("HEIC/HEIF support (pillow-heif) is not installed", "unsupported_format", {"path": str(p)})

    traits: dict = {"file_format": fmt, "file_size_bytes": int(size)}
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            img = Image.open(p)
            W0, H0 = img.size
            if W0 * H0 > MAX_PIXELS:
                raise InputError(f"Image too large ({W0}x{H0})", "too_large", {"width": W0, "height": H0})
            traits["n_frames"] = int(getattr(img, "n_frames", 1) or 1)
            traits["original_width"], traits["original_height"] = int(W0), int(H0)
            if fmt == "jpeg":
                traits["jpeg_quality_estimate"] = jpeg_quality_estimate(getattr(img, "quantization", None))
                try:
                    from PIL import JpegImagePlugin
                    traits["jpeg_subsampling"] = {0: "4:4:4", 1: "4:2:2", 2: "4:2:0"}.get(JpegImagePlugin.get_sampling(img))
                except Exception:
                    traits["jpeg_subsampling"] = None
                traits["progressive"] = bool(img.info.get("progressive") or img.info.get("progression"))
                # JPEG DCT-domain downscaling for huge images (memory/time); scale is recorded.
                if W0 * H0 > max_analysis_pixels:
                    k = (W0 * H0 / max_analysis_pixels) ** 0.5
                    img.draft("RGB", (int(W0 / k) + 1, int(H0 / k) + 1))
            exif = extract_exif(img)
            exif.update(parse_xmp(img.info.get("xmp") or img.info.get("XML:com.adobe.xmp")))
            img.load()  # forces full decode -> surfaces truncation / corruption
    except InputError:
        raise
    except Image.DecompressionBombError as e:
        raise InputError("Image exceeds pixel budget", "too_large", {"path": str(p)}) from e
    except Image.DecompressionBombWarning as e:
        raise InputError("Image exceeds pixel budget", "too_large", {"path": str(p)}) from e
    except UnidentifiedImageError as e:
        raise InputError(f"{p.name}: format recognised as {fmt} but cannot be decoded", "corrupted",
                         {"path": str(p), "format": fmt}) from e
    except (OSError, SyntaxError, ValueError, EOFError, IndexError, KeyError, TypeError) as e:
        raise InputError(f"{p.name}: corrupted or truncated {fmt} data ({type(e).__name__}: {str(e)[:120]})",
                         "corrupted", {"path": str(p), "format": fmt}) from e

    try:
        img = ImageOps.exif_transpose(img)  # applies EXIF orientation 2..8 (HEIF: pillow-heif already did)
    except Exception as e:
        raise InputError(f"{p.name}: failed to apply orientation ({type(e).__name__})", "corrupted",
                         {"path": str(p)}) from e
    # A-12: shrink huge non-JPEG images by an integer factor BEFORE colour / alpha conversion (JPEGs were already
    # reduced by draft()); the factor keeps >= max_analysis_pixels, the exact INTER_AREA resize below finishes.
    W1, H1 = img.size
    if W1 * H1 > max_analysis_pixels:
        f = int((W1 * H1 / max_analysis_pixels) ** 0.5)
        if f >= 2:
            try:
                img = img.reduce(f)
            except (ValueError, NotImplementedError, OSError):
                pass   # mode without reduce() support (e.g. P, I;16): fall back to the full-size path
    img = _icc_to_srgb(img, traits)
    traits.setdefault("bit_depth", 8)
    try:
        rgb = _to_rgb_uint8(img, traits)
    except Exception as e:
        raise InputError(f"{p.name}: unsupported pixel mode {img.mode}", "unsupported_format",
                         {"path": str(p), "mode": img.mode}) from e
    if rgb.ndim != 3 or rgb.shape[2] != 3 or rgb.size == 0:
        raise InputError(f"{p.name}: no image data", "no_image_data", {"path": str(p)})
    H, W = rgb.shape[:2]
    if min(H, W) < MIN_SIDE_PX:
        raise InputError(f"Image too small ({W}x{H}); minimum side is {MIN_SIDE_PX}px", "too_small",
                         {"width": W, "height": H, "min_side": MIN_SIDE_PX})
    # Downscale non-JPEG huge images (JPEG was already reduced in the DCT domain via draft()).
    if W * H > max_analysis_pixels:
        k = (W * H / max_analysis_pixels) ** 0.5
        import cv2
        rgb = cv2.resize(rgb, (int(round(W / k)), int(round(H / k))), interpolation=cv2.INTER_AREA)
        H, W = rgb.shape[:2]
    ow, oh = traits["original_width"], traits["original_height"]
    if exif.get("orientation", 1) in (5, 6, 7, 8):
        ow, oh = oh, ow
    traits["decode_scale"] = float(W / ow) if ow else 1.0
    traits["grayscale"] = bool(traits.get("mode_original") in ("L", "LA", "1", "I", "I;16", "I;16B", "I;16L", "F")
                               or (rgb[..., 0] == rgb[..., 1]).all() and (rgb[..., 1] == rgb[..., 2]).all())
    try:
        traits["file_sha256"] = file_sha256(str(p))
    except OSError:
        traits["file_sha256"] = None
    exif.update(traits)
    return ImageInput(input_id=input_id or "img0", kind="image", source_path=str(p),
                      rgb=np.ascontiguousarray(rgb), exif=exif)


def is_video_path(path: str) -> bool:
    """True if the file looks like a video (by magic bytes, falling back to extension)."""
    try:
        with open(path, "rb") as f:
            head = f.read(64)
        fmt = sniff_format(head)
        if fmt is not None:
            return fmt == "video"
    except OSError:
        pass
    return os.path.splitext(path)[1].lower() in VIDEO_EXTS
