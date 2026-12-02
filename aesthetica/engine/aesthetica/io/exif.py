"""EXIF / XMP / file-trait extraction into a normalised, JSON-serialisable dict.

Privacy: GPS coordinates, serial numbers, owner/artist names and MakerNotes are never copied; only
``has_gps`` (bool) is reported so exports can warn the user.
"""
from __future__ import annotations

import math
import re
from typing import Any, Optional

# --- EXIF tag ids (CIPA DC-008) -------------------------------------------------------------------
IFD0_TAGS = {
    0x010F: "Make", 0x0110: "Model", 0x0112: "Orientation", 0x0131: "Software", 0x0132: "DateTime",
    0x013C: "HostComputer", 0x0100: "ImageWidth", 0x0101: "ImageLength",
}
EXIF_TAGS = {
    0x829A: "ExposureTime", 0x829D: "FNumber", 0x8822: "ExposureProgram", 0x8827: "ISOSpeedRatings",
    0x9003: "DateTimeOriginal", 0x9004: "DateTimeDigitized", 0x9011: "OffsetTimeOriginal",
    0x9204: "ExposureBiasValue", 0x9206: "SubjectDistance", 0x9207: "MeteringMode", 0x9209: "Flash",
    0x920A: "FocalLength", 0xA001: "ColorSpace", 0xA002: "PixelXDimension", 0xA003: "PixelYDimension",
    0xA20E: "FocalPlaneXResolution", 0xA20F: "FocalPlaneYResolution", 0xA210: "FocalPlaneResolutionUnit",
    0xA401: "CustomRendered", 0xA402: "ExposureMode", 0xA403: "WhiteBalance", 0xA404: "DigitalZoomRatio",
    0xA405: "FocalLengthIn35mmFilm", 0xA406: "SceneCaptureType", 0xA40C: "SubjectDistanceRange",
    0xA420: "ImageUniqueID", 0xA432: "LensSpecification", 0xA433: "LensMake", 0xA434: "LensModel",
}
EXIF_IFD_POINTER = 0x8769
GPS_IFD_POINTER = 0x8825

# Substrings (lower-case) identifying editing / retouching software in EXIF Software or XMP CreatorTool.
EDITING_APPS = (
    "photoshop", "lightroom", "camera raw", "gimp", "snapseed", "pixelmator", "affinity", "capture one",
    "darktable", "rawtherapee", "luminar", "photoscape", "fotor", "polarr", "picsart", "vsco", "afterlight",
    "canva", "picmonkey", "paint.net", "photopea", "instagram", "lensa", "prisma", "photodirector",
)
# Apps whose main purpose is face/skin retouching or face reshaping (strong manipulation indicator).
BEAUTY_APPS = (
    "facetune", "meitu", "beautyplus", "airbrush", "faceapp", "youcam", "perfect365", "b612", "snow",
    "remini", "beautycam", "retrica", "facelab", "peachy", "bodytune", "visage",
)


def _num(v: Any) -> Optional[float]:
    """Convert EXIF rationals / tuples / numbers to float; None if impossible or non-finite."""
    if v is None:
        return None
    try:
        if isinstance(v, tuple) and len(v) == 2 and all(isinstance(x, int) for x in v):
            if v[1] == 0:
                return None
            f = v[0] / v[1]
        elif isinstance(v, (bytes, str)):
            f = float(v)
        else:
            f = float(v)  # IFDRational, Fraction, int, float
    except (TypeError, ValueError, ZeroDivisionError):
        return None
    if not math.isfinite(f):
        return None
    return f


def _str(v: Any) -> Optional[str]:
    if v is None:
        return None
    if isinstance(v, bytes):
        try:
            v = v.decode("utf-8", errors="ignore")
        except Exception:  # pragma: no cover
            return None
    s = str(v).replace("\x00", "").strip()
    return s or None


def _jsonable(v: Any) -> Any:
    if isinstance(v, (str, int, bool)) or v is None:
        return v
    if isinstance(v, float):
        return v if math.isfinite(v) else None
    if isinstance(v, bytes):
        s = _str(v)
        return s if s and s.isprintable() and len(s) < 256 else None
    if isinstance(v, (tuple, list)):
        return [_jsonable(x) for x in v][:16]
    try:
        f = float(v)
        return f if math.isfinite(f) else None
    except Exception:
        s = str(v)
        return s if len(s) < 256 else None


def match_software(s: Optional[str], vocab) -> Optional[str]:
    if not s:
        return None
    low = s.lower()
    for name in vocab:
        if re.search(r"(?<![a-z])" + re.escape(name) + r"(?![a-z])", low):
            return name
    return None


def jpeg_quality_estimate(qtables: Optional[dict]) -> Optional[float]:
    """Estimate the libjpeg/IJG quality factor (1..100) from the luminance quantisation table.

    Uses the ratio of table sums to the IJG standard luminance table (order-independent, so it does not
    matter whether the decoder reports natural or zig-zag order). Approximate for non-IJG encoders
    (e.g. Apple / Samsung custom tables); intended as an indicator for the quality module only.
    """
    if not qtables:
        return None
    std = [16, 11, 10, 16, 24, 40, 51, 61, 12, 12, 14, 19, 26, 58, 60, 55, 14, 13, 16, 24, 40, 57, 69, 56,
           14, 17, 22, 29, 51, 87, 80, 62, 18, 22, 37, 56, 68, 109, 103, 77, 24, 35, 55, 64, 81, 104, 113, 92,
           49, 64, 78, 87, 103, 121, 120, 101, 72, 92, 95, 98, 112, 100, 103, 99]
    try:
        q0 = list(qtables.get(0) if 0 in qtables else next(iter(qtables.values())))
    except Exception:
        return None
    if len(q0) != 64:
        return None
    s = 100.0 * sum(q0) / sum(std)
    if s <= 0:
        return 100.0
    q = (200.0 - s) / 2.0 if s <= 100.0 else 5000.0 / s
    return float(min(100.0, max(1.0, round(q, 1))))


def parse_xmp(xmp: Any) -> dict:
    out = {"xmp_present": False, "xmp_creator_tool": None, "xmp_has_edit_history": False}
    if not xmp:
        return out
    if isinstance(xmp, bytes):
        xmp = xmp.decode("utf-8", errors="ignore")
    if not isinstance(xmp, str):
        return out
    out["xmp_present"] = True
    m = re.search(r"CreatorTool(?:>|=\")([^<\"]{1,200})", xmp)
    if m:
        out["xmp_creator_tool"] = m.group(1).strip()
    # Camera Raw / Lightroom develop settings or a Photoshop history -> edited.
    out["xmp_has_edit_history"] = bool(re.search(r"(crs:|photoshop:History|stEvt:action=\"(saved|derived|converted)\"|xmpMM:History)", xmp))
    return out


def extract_exif(pil_img) -> dict:
    """Return the normalised EXIF dict (keys always present, missing values None)."""
    out: dict[str, Any] = {
        "has_exif": False, "focal_mm": None, "focal_35mm": None, "make": None, "model": None, "lens_make": None,
        "lens_model": None, "lens_spec": None, "software": None, "host_computer": None, "editing_software": None,
        "beauty_app": None, "orientation": 1, "datetime": None, "datetime_digitized": None, "offset_time": None,
        "digital_zoom": None, "exposure_time_s": None, "f_number": None, "iso": None, "exposure_bias_ev": None,
        "exposure_program": None, "exposure_mode": None, "metering_mode": None, "flash_fired": None,
        "white_balance": None, "scene_capture_type": None, "custom_rendered": None, "subject_distance_m": None,
        "subject_distance_range": None, "image_unique_id": None, "exif_pixel_width": None,
        "exif_pixel_height": None, "focal_plane_x_res": None, "focal_plane_y_res": None,
        "focal_plane_res_unit": None, "color_space": None, "has_gps": False, "raw": {},
    }
    try:
        exif = pil_img.getexif()
    except Exception:
        exif = None
    raw: dict[str, Any] = {}
    if exif:
        for tag, name in IFD0_TAGS.items():
            if tag in exif:
                raw[name] = exif.get(tag)
        try:
            sub = exif.get_ifd(EXIF_IFD_POINTER)
        except Exception:
            sub = {}
        for tag, name in EXIF_TAGS.items():
            if tag in sub:
                raw[name] = sub.get(tag)
        try:
            gps = exif.get_ifd(GPS_IFD_POINTER)
            out["has_gps"] = bool(gps)
        except Exception:
            out["has_gps"] = GPS_IFD_POINTER in exif
        out["has_exif"] = len(raw) > 0
    out["make"] = _str(raw.get("Make"))
    out["model"] = _str(raw.get("Model"))
    out["software"] = _str(raw.get("Software"))
    out["host_computer"] = _str(raw.get("HostComputer"))
    orient = _num(raw.get("Orientation"))
    out["orientation"] = int(orient) if orient and 1 <= orient <= 8 else 1
    out["datetime"] = _str(raw.get("DateTimeOriginal")) or _str(raw.get("DateTime"))
    out["datetime_digitized"] = _str(raw.get("DateTimeDigitized"))
    out["offset_time"] = _str(raw.get("OffsetTimeOriginal"))
    fmm = _num(raw.get("FocalLength"))
    out["focal_mm"] = fmm if fmm and fmm > 0 else None
    f35 = _num(raw.get("FocalLengthIn35mmFilm"))
    out["focal_35mm"] = f35 if f35 and f35 > 0 else None  # 0 means "unknown" per spec
    dz = _num(raw.get("DigitalZoomRatio"))
    out["digital_zoom"] = dz if dz and dz > 0 else None  # 0 means "not used"
    et = _num(raw.get("ExposureTime"))
    out["exposure_time_s"] = et if et and et > 0 else None
    fn = _num(raw.get("FNumber"))
    out["f_number"] = fn if fn and fn > 0 else None
    iso = raw.get("ISOSpeedRatings")
    if isinstance(iso, (tuple, list)):
        iso = iso[0] if iso else None
    iso = _num(iso)
    out["iso"] = int(iso) if iso and iso > 0 else None
    out["exposure_bias_ev"] = _num(raw.get("ExposureBiasValue"))
    for key, name in (("exposure_program", "ExposureProgram"), ("exposure_mode", "ExposureMode"),
                      ("metering_mode", "MeteringMode"), ("white_balance", "WhiteBalance"),
                      ("scene_capture_type", "SceneCaptureType"), ("custom_rendered", "CustomRendered"),
                      ("subject_distance_range", "SubjectDistanceRange"), ("color_space", "ColorSpace"),
                      ("focal_plane_res_unit", "FocalPlaneResolutionUnit")):
        v = _num(raw.get(name))
        out[key] = int(v) if v is not None else None
    fl = _num(raw.get("Flash"))
    out["flash_fired"] = (bool(int(fl) & 1) if fl is not None else None)
    sd = _num(raw.get("SubjectDistance"))
    out["subject_distance_m"] = sd if sd and 0 < sd < 1e4 else None
    out["image_unique_id"] = _str(raw.get("ImageUniqueID"))
    for key, name in (("exif_pixel_width", "PixelXDimension"), ("exif_pixel_height", "PixelYDimension")):
        v = _num(raw.get(name))
        out[key] = int(v) if v and v > 0 else None
    out["focal_plane_x_res"] = _num(raw.get("FocalPlaneXResolution"))
    out["focal_plane_y_res"] = _num(raw.get("FocalPlaneYResolution"))
    out["lens_make"] = _str(raw.get("LensMake"))
    out["lens_model"] = _str(raw.get("LensModel"))
    ls = raw.get("LensSpecification")
    if isinstance(ls, (tuple, list)) and len(ls) == 4:
        out["lens_spec"] = [_num(x) for x in ls]
    sw = " ".join(x for x in (out["software"], out["host_computer"]) if x)
    out["editing_software"] = match_software(sw, EDITING_APPS)
    out["beauty_app"] = match_software(sw, BEAUTY_APPS)
    out["raw"] = {k: _jsonable(v) for k, v in raw.items()}
    return out


def phone_camera_hint(exif: dict) -> Optional[str]:
    """Classify the capturing lens from make/model/lens strings: 'front' | 'rear_main' | 'rear_tele' |
    'rear_ultrawide' | 'dedicated' | None (unknown). Purely string based; used for focal priors only."""
    lens = (exif.get("lens_model") or "").lower()
    make = (exif.get("make") or "").lower()
    model = (exif.get("model") or "").lower()
    if "front" in lens or "truedepth" in lens:
        return "front"
    if "telephoto" in lens or "tele" in lens.split():
        return "rear_tele"
    if "ultra wide" in lens or "ultrawide" in lens:
        return "rear_ultrawide"
    if "back" in lens or "rear" in lens or "main" in lens or "wide camera" in lens:
        return "rear_main"
    phone_makes = ("apple", "samsung", "google", "huawei", "xiaomi", "oneplus", "oppo", "vivo", "motorola",
                   "sony mobile", "honor", "realme", "nothing", "fairphone", "lg", "htc", "nokia", "asus")
    if any(m in make for m in phone_makes) or "iphone" in model or "pixel" in model:
        return None  # a phone, lens unknown
    dedicated = ("canon", "nikon", "sony", "fujifilm", "olympus", "om digital", "panasonic", "leica", "pentax",
                 "ricoh", "hasselblad", "sigma")
    if any(m in make for m in dedicated):
        return "dedicated"
    return None


def is_phone(exif: dict) -> Optional[bool]:
    make = (exif.get("make") or "").lower()
    model = (exif.get("model") or "").lower()
    if not make and not model:
        return None
    if "iphone" in model or "ipad" in model or "pixel" in model:
        return True
    phone_makes = ("samsung", "google", "huawei", "xiaomi", "oneplus", "oppo", "vivo", "motorola", "honor",
                   "realme", "nothing", "fairphone", "htc", "nokia")
    if any(m in make for m in phone_makes):
        return True
    if make.startswith("apple"):
        return True
    return False
