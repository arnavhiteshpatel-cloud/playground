"""Camera intrinsics: EXIF-derived focal length (with a trust check) or an explicit prior over focal length.

Model: pinhole, square pixels, principal point at the image centre (cx, cy) = (W/2, H/2) in continuous pixel
coordinates, no lens distortion (phone pipelines correct distortion; residual distortion is not modelled).

35 mm-equivalent focal length ("f35") uses the **diagonal** definition (CIPA DC-008 / ISO 516-style):
    f_px = f35 * sqrt(W^2 + H^2) / 43.2666        (43.2666 mm = diagonal of the 36x24 mm frame)
for the full captured frame W x H.

Everything is a discrete distribution over f35 on a log-spaced grid (``FocalPrior``); ``geometry.pose`` multiplies it
by the profile likelihood of the face fit.

EXIF trust (VAL-v1: a crop with the stale pre-crop focal gave -47..-50 % distance error, 0/5 intervals covering;
nothing flagged it). The EXIF focal is **trusted** only if nothing suggests the pixels no longer correspond to the
frame the focal length describes. It is **untrusted** (``trusted=False`` + a QualityIssue-style flag
``camera.exif_focal_untrusted``) when:
  * the decoded image is smaller/larger than EXIF PixelX/YDimension (resize or crop cannot be told apart);
  * the aspect ratio differs from EXIF PixelX/YDimension (crop);
  * no EXIF dimensions and the aspect ratio is not a camera-native/in-camera mode (4:3, 3:2, 16:9, 1:1);
  * the dimensions are those of a phone/desktop screen (screenshot);
  * editing / retouching software is recorded (EXIF Software/HostComputer, XMP CreatorTool or edit history);
  * DigitalZoomRatio > 1 (not standardised whether f35 includes it).
Cropping can only *lengthen* the effective focal length (narrower field of view), resizing leaves it unchanged, so an
untrusted EXIF focal still bounds f35 from below: the prior becomes log-uniform on [f35 x r_min, f35 x r_max] when
r_max is known from the EXIF dimensions, otherwise the device prior truncated below f35 x r_min.
Without EXIF: subjective device mixture (front 25 mm / main 26 / tele 70 / ultrawide 14 / dedicated 70; weights not
fitted to data), narrowed by lens-model strings.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

import numpy as np

from ..io.exif import BEAUTY_APPS, EDITING_APPS, is_phone, match_software, phone_camera_hint

FILM_DIAG_MM = 43.2666
GRID_MIN_F35, GRID_MAX_F35, GRID_N = 10.0, 400.0, 321   # 1.16 % log steps
EXIF_LOG_SD = 0.03

DEVICE_COMPONENTS = {
    "phone_front": (25.0, 0.12, 0.35),
    "phone_main": (26.0, 0.08, 0.25),
    "phone_tele": (70.0, 0.30, 0.15),
    "phone_ultrawide": (14.0, 0.10, 0.03),
    "dedicated": (70.0, 0.50, 0.22),
}
NATIVE_ASPECTS = (4 / 3, 3 / 2, 16 / 9, 1.0)
ASPECT_TOL = 0.015
# Common screen resolutions (portrait w x h; either orientation matches)
SCREEN_DIMS = {(750, 1334), (828, 1792), (1080, 1920), (1125, 2436), (1170, 2532), (1179, 2556), (1242, 2208),
               (1242, 2688), (1284, 2778), (1290, 2796), (1080, 2340), (1080, 2400), (1440, 3200), (1440, 3040),
               (1440, 2960), (1080, 2280), (1440, 900), (2560, 1600), (2880, 1800), (3024, 1964), (3456, 2234),
               (1366, 768), (1536, 864), (1680, 1050)}


@dataclass
class FocalPrior:
    grid_f35: np.ndarray                 # (N,) mm, log-spaced
    pmf: np.ndarray                      # (N,) probability mass on grid points (sums to 1)
    source: str                          # "exif" | "exif_untrusted" | "prior"
    W: int
    H: int
    diag_px: float                       # pixel diagonal used for the f35 <-> f_px conversion
    notes: list = field(default_factory=list)
    components: list = field(default_factory=list)   # [(name, median_f35, log_sd, weight)]
    pp_uncertain: bool = False
    exif_f35: Optional[float] = None
    trusted: bool = False                # True only for an EXIF focal length that passed every consistency check
    flags: list = field(default_factory=list)        # QualityIssue-style dicts

    @property
    def grid_fpx(self) -> np.ndarray:
        return self.grid_f35 * self.diag_px / FILM_DIAG_MM

    def summary(self) -> dict:
        return summarize(self.grid_f35, self.pmf)


def f35_to_fpx(f35: float, W: float, H: float) -> float:
    return float(f35) * float(np.hypot(W, H)) / FILM_DIAG_MM


def fpx_to_f35(fpx: float, W: float, H: float) -> float:
    return float(fpx) * FILM_DIAG_MM / float(np.hypot(W, H))


def make_grid() -> np.ndarray:
    return np.exp(np.linspace(np.log(GRID_MIN_F35), np.log(GRID_MAX_F35), GRID_N))


def _mixture_pmf(grid: np.ndarray, comps: list) -> np.ndarray:
    lg = np.log(grid)
    p = np.zeros_like(grid)
    for _, med, sd, w in comps:
        p += w * np.exp(-0.5 * ((lg - np.log(med)) / sd) ** 2) / sd
    s = p.sum()
    return p / s if s > 0 else np.full_like(grid, 1.0 / len(grid))


def summarize(grid: np.ndarray, pmf: np.ndarray) -> dict:
    c = np.cumsum(pmf) - 0.5 * pmf  # mid-bin CDF (unbiased quantiles for peaks narrower than a few bins)
    q = lambda a: float(np.interp(a, c, grid))
    lg = np.log(grid)
    m = float(np.sum(pmf * lg))
    sd = float(np.sqrt(max(np.sum(pmf * (lg - m) ** 2), 0.0)))
    return {"median": q(0.5), "lo95": q(0.025), "hi95": q(0.975), "mode": float(grid[int(np.argmax(pmf))]),
            "log_sd": sd, "geo_mean": float(np.exp(m))}


def _is_native(ar: float) -> bool:
    return min(abs(ar - a) / a for a in NATIVE_ASPECTS) <= ASPECT_TOL


def _enclosing_ratio(W: int, H: int) -> float:
    """Smallest diagonal ratio (native frame / image) of a camera-native frame that contains the image as a crop."""
    best = np.inf
    for a in (4 / 3, 3 / 2, 16 / 9):
        for long_, short_ in ((max(W, H), min(W, H)),):
            ar = long_ / short_
            if ar <= a:   # image is "taller": native frame extends the long side
                fl, fs = short_ * a, short_
            else:          # image is wider: native frame extends the short side
                fl, fs = long_, long_ / a
            best = min(best, float(np.hypot(fl, fs) / np.hypot(W, H)))
    return float(best)


def _device_comps(exif: dict) -> list:
    hint = phone_camera_hint(exif)
    if hint == "front":
        return [("phone_front",) + DEVICE_COMPONENTS["phone_front"]]
    if hint == "rear_main":
        return [("phone_main",) + DEVICE_COMPONENTS["phone_main"]]
    if hint == "rear_tele":
        return [("phone_tele",) + DEVICE_COMPONENTS["phone_tele"]]
    if hint == "rear_ultrawide":
        return [("phone_ultrawide",) + DEVICE_COMPONENTS["phone_ultrawide"]]
    if hint == "dedicated":
        return [("dedicated",) + DEVICE_COMPONENTS["dedicated"]]
    if is_phone(exif):
        return [(k,) + v for k, v in DEVICE_COMPONENTS.items() if k.startswith("phone")]
    return [(k,) + v for k, v in DEVICE_COMPONENTS.items()]


def untrusted_flag(evidence: list, f35: Optional[float], bounds: Optional[tuple]) -> dict:
    return {"id": "camera.exif_focal_untrusted", "type": "camera.exif_focal_untrusted", "severity": "moderate",
            "detection": "suspected",
            "evidence": {"reasons": list(evidence), "exif_f35": f35,
                         "effective_f35_bounds": list(bounds) if bounds else None},
            "affected_regions": [], "affected_measurements": ["camera.distance", "camera.perspective_strength",
                                                              "normalized_landmarks", "absolute_scale"],
            "correction": {"performed": True, "method": "EXIF focal treated as a lower bound / range instead of a value",
                           "validated": False,
                           "residual_note": "numeric camera distance withheld; perspective correction not for widths"},
            "impact": "EXIF focal length untrusted: " + "; ".join(evidence)
                      + ". Camera distance is reported only qualitatively.",
            "source": "geometry.intrinsics"}


def focal_prior(img_or_exif, W: Optional[int] = None, H: Optional[int] = None) -> FocalPrior:
    """Build the focal-length prior for an image (``ImageInput``) or an (exif, W, H) triple."""
    if W is None:
        exif, H, W = img_or_exif.exif or {}, img_or_exif.height, img_or_exif.width
    else:
        exif = img_or_exif or {}
    grid = make_grid()
    notes: list = []
    diag = float(np.hypot(W, H))
    pp_uncertain = False
    f35 = exif.get("focal_35mm")
    fmm = exif.get("focal_mm")
    ew, eh = exif.get("exif_pixel_width"), exif.get("exif_pixel_height")
    if ew and eh and exif.get("orientation", 1) in (5, 6, 7, 8):
        ew, eh = eh, ew
    if not f35 and fmm and exif.get("focal_plane_x_res") and ew:
        unit = exif.get("focal_plane_res_unit") or 2
        per_mm = {2: 1 / 25.4, 3: 1 / 10.0, 4: 1.0, 5: 1000.0}.get(int(unit))
        if per_mm:
            res_per_mm = exif["focal_plane_x_res"] * per_mm
            sensor_w = (exif.get("exif_pixel_width") or ew) / res_per_mm
            sensor_h = (exif.get("exif_pixel_height") or eh) / res_per_mm if eh else None
            if sensor_w > 1 and sensor_h:
                f35 = fmm * FILM_DIAG_MM / float(np.hypot(sensor_w, sensor_h))
                notes.append(f"f35 derived from focal_mm={fmm:.2f} and FocalPlaneXResolution (sensor "
                             f"{sensor_w:.1f}x{sensor_h:.1f} mm)")
    if not f35:
        comps = _device_comps(exif)
        notes.append("no usable EXIF focal length: subjective device-mixture prior "
                     f"({', '.join(c[0] for c in comps)})")
        return FocalPrior(grid_f35=grid, pmf=_mixture_pmf(grid, comps), source="prior", W=int(W), H=int(H),
                          diag_px=diag, notes=notes, components=[(c[0], float(c[1]), float(c[2]), float(c[3]))
                                                                  for c in comps], trusted=False)

    # ---------------------------------------------------------------- consistency evidence
    evidence: list = []
    r_min, r_max = 1.0, None          # effective-f35 / EXIF-f35 bounds
    ar = max(W, H) / min(W, H)
    if ew and eh:
        rw, rh = W / ew, H / eh
        if abs(rw - rh) / max(rw, rh) > 0.01:
            s_max = min(ew / W, eh / H)
            r_max = float(np.hypot(ew, eh) / diag)
            r_min = float(np.hypot(ew, eh) / (diag * s_max))
            pp_uncertain = True
            evidence.append(f"aspect ratio {W}x{H} differs from EXIF PixelX/YDimension {ew}x{eh} (cropped)")
        elif rw < 0.99:
            r_min, r_max = 1.0, float(1.0 / rw)
            evidence.append(f"image {W}x{H} smaller than EXIF PixelX/YDimension {ew}x{eh} (cropped or resized)")
        elif rw > 1.01:
            evidence.append(f"image {W}x{H} larger than EXIF PixelX/YDimension {ew}x{eh} (re-encoded/upscaled)")
    elif not _is_native(ar):
        r_min = _enclosing_ratio(W, H)
        pp_uncertain = True
        evidence.append(f"aspect ratio {ar:.3f} is not a camera-native format and no EXIF dimensions (cropped)")
    if (int(W), int(H)) in SCREEN_DIMS or (int(H), int(W)) in SCREEN_DIMS:
        evidence.append(f"dimensions {W}x{H} match a screen resolution (screenshot?)")
    sw = " ".join(x for x in (exif.get("software"), exif.get("host_computer"), exif.get("xmp_creator_tool")) if x)
    edit = exif.get("editing_software") or exif.get("beauty_app") or match_software(sw, EDITING_APPS) \
        or match_software(sw, BEAUTY_APPS)
    if edit:
        evidence.append(f"edited with {edit}")
    elif exif.get("xmp_has_edit_history"):
        evidence.append("XMP edit history present")
    if "screenshot" in sw.lower():
        evidence.append("software tag indicates a screenshot")
    dz = exif.get("digital_zoom")
    comps: list = []
    if evidence:
        # untrusted: EXIF focal is a lower bound (crop) - range when the upper bound is known, else truncated prior
        if r_max is not None and r_max > r_min * 1.001:
            k = 9
            for x in np.linspace(np.log(f35 * r_min), np.log(f35 * r_max), k):
                comps.append(("exif_bounded", float(np.exp(x)), EXIF_LOG_SD, 1.0 / k))
            pmf = _mixture_pmf(grid, comps)
            bounds = (float(f35 * r_min), float(f35 * r_max))
        elif r_max is not None:
            comps = [("exif_bounded", float(f35 * r_min), EXIF_LOG_SD, 1.0)]
            pmf = _mixture_pmf(grid, comps)
            bounds = (float(f35 * r_min), float(f35 * r_min))
        else:
            comps = _device_comps(exif)
            pmf = _mixture_pmf(grid, comps)
            lo = f35 * r_min
            pmf = pmf / (1.0 + np.exp(-(np.log(grid) - np.log(lo * 0.97)) / 0.02))   # soft truncation below lo
            pmf = pmf / pmf.sum()
            bounds = (float(lo), None)
        notes.append("EXIF focal untrusted: " + "; ".join(evidence))
        flags = [untrusted_flag(evidence, float(f35), bounds)]
        return FocalPrior(grid_f35=grid, pmf=pmf, source="exif_untrusted", W=int(W), H=int(H), diag_px=diag,
                          notes=notes, components=[(c[0], float(c[1]), float(c[2]), float(c[3])) for c in comps],
                          pp_uncertain=pp_uncertain, exif_f35=float(f35), trusted=False, flags=flags)
    if dz and dz > 1.01:
        comps = [("exif", float(f35), EXIF_LOG_SD, 0.5), ("exif_x_digital_zoom", float(f35 * dz), EXIF_LOG_SD, 0.5)]
        notes.append(f"digital zoom {dz:.2f}: ambiguous whether f35 includes it -> mixture (untrusted)")
        flags = [untrusted_flag([f"digital zoom {dz:.2f}: f35 ambiguous"], float(f35), (float(f35), float(f35 * dz)))]
        return FocalPrior(grid_f35=grid, pmf=_mixture_pmf(grid, comps), source="exif_untrusted", W=int(W), H=int(H),
                          diag_px=diag, notes=notes, components=comps, exif_f35=float(f35), trusted=False, flags=flags)
    if ew and eh and abs(W / ew - 1) > 0.01:
        notes.append("image resized from EXIF dimensions")
    comps = [("exif", float(f35), EXIF_LOG_SD, 1.0)]
    return FocalPrior(grid_f35=grid, pmf=_mixture_pmf(grid, comps), source="exif", W=int(W), H=int(H), diag_px=diag,
                      notes=notes, components=comps, pp_uncertain=pp_uncertain, exif_f35=float(f35), trusted=True)


def camera_matrix(f_px: float, W: float, H: float) -> np.ndarray:
    """OpenCV camera matrix for continuous pixel coordinates (principal point W/2, H/2)."""
    return np.array([[f_px, 0.0, W / 2.0], [0.0, f_px, H / 2.0], [0.0, 0.0, 1.0]])
