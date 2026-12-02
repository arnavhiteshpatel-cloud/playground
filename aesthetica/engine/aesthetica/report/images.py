"""Photo lookup, loading and re-encoding for exports.

Privacy rules implemented here:
  * photos are only touched when ``include_photos`` is true (callers check; :func:`load_photo` asserts it);
  * every image that leaves this module is re-encoded from pixels with Pillow without ``exif``/``icc``/XMP, so no
    original metadata (GPS, device, timestamps, thumbnails) can be embedded in an export.

Photo lookup order for an input (the analysis directory layout is app-owned, see ARCHITECTURE §6):
  1. an explicit ``photos={input_id: path}`` mapping passed to ``export``;
  2. ``<analysis_dir>/inputs/<input_id>.<ext>`` or ``<analysis_dir>/inputs/<input_id>_*.<ext>`` (image files only);
  3. ``<analysis_dir>/inputs/<source_name>`` and ``<analysis_dir>/<source_name>``;
  4. the engine's landmark artefact ``artifacts/<input_id>_landmarks.png`` (already annotated - used as-is, no
     further overlays), only when landmarks may be shown.
"""
from __future__ import annotations

import base64
import io
import logging
from pathlib import Path
from typing import Optional

import numpy as np
from PIL import Image

log = logging.getLogger("aesthetica.report")

IMAGE_EXTS = (".jpg", ".jpeg", ".png", ".heic", ".heif", ".webp", ".tif", ".tiff", ".bmp")


class Photo:
    """An oriented RGB photo in the coordinate system of the analysis (original image px)."""

    def __init__(self, img: Image.Image, scale: float, kind: str, input_id: str):
        self.img = img            # PIL RGB, possibly downscaled
        self.scale = scale        # factor analysis px -> self.img px
        self.kind = kind          # "photo" | "artifact"
        self.input_id = input_id

    @property
    def annotated(self) -> bool:
        return self.kind == "artifact"


def _candidates(analysis_dir: Optional[Path], inp: dict, photos: Optional[dict]) -> list[tuple[Path, str]]:
    iid = str(inp.get("input_id") or "")
    out: list[tuple[Path, str]] = []
    if photos and photos.get(iid):
        out.append((Path(photos[iid]), "photo"))
    if analysis_dir is not None:
        idir = analysis_dir / "inputs"
        if idir.is_dir():
            for p in sorted(idir.iterdir()):
                if p.suffix.lower() in IMAGE_EXTS and (p.stem == iid or p.stem.startswith(iid + "_")):
                    out.append((p, "photo"))
        sn = inp.get("source_name")
        if isinstance(sn, str) and sn and "/" not in sn and "\\" not in sn and sn not in (".", ".."):
            out.append((idir / sn, "photo"))
            out.append((analysis_dir / sn, "photo"))
    return out


def _artifact_candidate(analysis_dir: Optional[Path], result: dict, iid: str) -> Optional[Path]:
    if analysis_dir is None:
        return None
    for a in ((result.get("artifacts") or {}).get("annotated") or []):
        if a.get("input_id") == iid and a.get("path"):
            p = (analysis_dir / a["path"]).resolve()
            try:
                p.relative_to(analysis_dir.resolve())
            except ValueError:
                continue  # never follow paths outside the analysis directory
            if p.is_file():
                return p
    return None


def _open_oriented(path: Path) -> Image.Image:
    try:
        from ..io import load_image  # same decoding/orientation as the analysis (landmarks match)
        im = load_image(str(path))
        return Image.fromarray(np.ascontiguousarray(im.rgb))
    except Exception:  # noqa: BLE001 - fall back to Pillow (e.g. io module unavailable)
        from PIL import ImageOps
        with Image.open(path) as im:
            return ImageOps.exif_transpose(im).convert("RGB")


def load_photo(result: dict, inp: dict, analysis_dir: Optional[Path], photos: Optional[dict], privacy,
               max_side: int = 1600) -> Optional[Photo]:
    assert privacy.include_photos, "photos must not be loaded when include_photos is false"
    W, H = inp.get("width"), inp.get("height")
    iid = str(inp.get("input_id") or "")
    for path, kind in _candidates(analysis_dir, inp, photos):
        if not path.is_file():
            continue
        try:
            img = _open_oriented(path)
        except Exception as e:  # noqa: BLE001
            log.warning("report: cannot open photo for %s: %s", iid, e)
            continue
        if W and H:
            # must be the analysed image (same aspect); allow a uniform resize
            if abs(img.width / img.height - W / H) > 0.01:
                log.warning("report: %s does not match the analysed image size, ignored", path.name)
                continue
        return _finish(img, W, max_side, "photo", iid)
    if privacy.include_landmarks:
        p = _artifact_candidate(analysis_dir, result, iid)
        if p is not None:
            try:
                with Image.open(p) as im:
                    img = im.convert("RGB")
                return _finish(img, W, max_side, "artifact", iid)
            except Exception:  # noqa: BLE001
                pass
    return None


def _finish(img: Image.Image, W, max_side: int, kind: str, iid: str) -> Photo:
    scale = (img.width / float(W)) if W else 1.0
    k = min(1.0, max_side / float(max(img.size)))
    if k < 1.0:
        img = img.resize((max(1, round(img.width * k)), max(1, round(img.height * k))), Image.LANCZOS)
        scale *= k
    return Photo(img, scale, kind, iid)


def crop(photo: Photo, box_px: tuple[float, float, float, float], max_side: int = 900) -> tuple[Image.Image, float]:
    """Crop a box given in analysis px. Returns (image, scale analysis px -> crop px)."""
    s = photo.scale
    x0, y0, x1, y1 = box_px
    b = (int(round(x0 * s)), int(round(y0 * s)), int(round(x1 * s)), int(round(y1 * s)))
    c = photo.img.crop(b)  # Pillow pads outside the image with black, which is fine for margins
    k = min(1.0, max_side / float(max(c.size)))
    if k < 1.0:
        c = c.resize((max(1, round(c.width * k)), max(1, round(c.height * k))), Image.LANCZOS)
    return c, s * k


def thumbnail(photo: Photo, max_side: int = 360) -> Image.Image:
    im = photo.img.copy()
    im.thumbnail((max_side, max_side), Image.LANCZOS)
    return im


def encode_jpeg(img: Image.Image, quality: int = 86) -> bytes:
    """Metadata-free baseline JPEG (no EXIF, ICC, XMP, comments)."""
    buf = io.BytesIO()
    clean = Image.new("RGB", img.size)
    clean.paste(img.convert("RGB"))
    clean.save(buf, "JPEG", quality=quality, optimize=True, progressive=False, subsampling=0)
    return buf.getvalue()


def data_uri(img: Image.Image, quality: int = 86) -> str:
    return "data:image/jpeg;base64," + base64.b64encode(encode_jpeg(img, quality)).decode("ascii")
