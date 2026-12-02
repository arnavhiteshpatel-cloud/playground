"""Camera intrinsics: EXIF-derived focal length or an explicit prior distribution over focal length.

Model: pinhole, square pixels, principal point at the image centre (cx, cy) = (W/2, H/2) in continuous pixel
coordinates, no lens distortion (phone pipelines correct distortion; residual distortion is not modelled).

35 mm-equivalent focal length ("f35") uses the **diagonal** definition (CIPA DC-008 / ISO 516-style):
    f_px = f35 * sqrt(W^2 + H^2) / 43.2666        (43.2666 mm = diagonal of the 36x24 mm frame)
for the full captured frame W x H.

Everything is represented as a discrete distribution over f35 on a log-spaced grid (``FocalPrior``). EXIF
gives a narrow component (or a small mixture when the EXIF is ambiguous); without EXIF a broad, explicitly
subjective device mixture is used. ``geometry.pose`` multiplies this prior by the profile likelihood of the
face fit to obtain a posterior.

Assumptions / ambiguities handled (all recorded in ``notes``):
  * f35 rounding (integer mm) and diagonal-vs-width definitions differ by up to ~4 % for 4:3 frames
    -> 3 % log-SD on the EXIF component.
  * Resize: if EXIF PixelX/YDimension differ from the decoded size with the same aspect ratio, the image was
    resized; the diagonal formula on the *current* size remains valid (f_px scales with the image).
  * Crop: if the aspect ratio differs from the EXIF pixel dimensions, the picture was cropped without resizing
    (assumed); f_px is computed from the EXIF (original) diagonal, and the principal point is unknown
    (``pp_uncertain``). If EXIF dimensions are missing but a phone photo has a non-native aspect ratio
    (e.g. 1:1), a mixture of "uncropped" and "cropped from 4:3 keeping the short side" is used.
  * Digital zoom (DigitalZoomRatio > 1): it is not standardised whether FocalLengthIn35mmFilm already includes
    it -> equal-weight mixture {f35, f35 * zoom}.
  * Only FocalLength (mm) present: the sensor width is derived from FocalPlaneXResolution when available;
    otherwise the EXIF focal length cannot be converted and the device prior is used.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

import numpy as np

from ..io.exif import is_phone, phone_camera_hint

FILM_DIAG_MM = 43.2666
GRID_MIN_F35, GRID_MAX_F35, GRID_N = 10.0, 400.0, 321   # 1.16 % log steps
EXIF_LOG_SD = 0.03

# Device mixture prior (f35 median mm, log-SD, weight). SUBJECTIVE: chosen to cover typical selfie/portrait
# capture; not fitted to data. Phone front cameras ~23-30 mm-eq, main ~24-28 mm, tele 48-120 mm,
# dedicated cameras with portrait lenses 35-135 mm.
DEVICE_COMPONENTS = {
    "phone_front": (25.0, 0.12, 0.35),
    "phone_main": (26.0, 0.08, 0.25),
    "phone_tele": (70.0, 0.30, 0.15),
    "phone_ultrawide": (14.0, 0.10, 0.03),
    "dedicated": (70.0, 0.50, 0.22),
}


@dataclass
class FocalPrior:
    grid_f35: np.ndarray                 # (N,) mm, log-spaced
    pmf: np.ndarray                      # (N,) probability mass on grid points (sums to 1)
    source: str                          # "exif" | "exif_mixture" | "prior"
    W: int
    H: int
    diag_px: float                       # pixel diagonal used for the f35 <-> f_px conversion
    notes: list = field(default_factory=list)
    components: list = field(default_factory=list)   # [(name, median_f35, log_sd, weight)]
    pp_uncertain: bool = False
    exif_f35: Optional[float] = None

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


_NATIVE_ASPECTS = (4 / 3, 16 / 9, 3 / 2)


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
    comps: list = []
    source = "prior"
    # --- orientation-aware EXIF pixel dimensions (EXIF dims refer to the stored, un-rotated image)
    ew, eh = exif.get("exif_pixel_width"), exif.get("exif_pixel_height")
    if ew and eh and exif.get("orientation", 1) in (5, 6, 7, 8):
        ew, eh = eh, ew
    dz = exif.get("digital_zoom")
    if not f35 and fmm and exif.get("focal_plane_x_res") and ew:
        unit = exif.get("focal_plane_res_unit") or 2
        per_mm = {2: 1 / 25.4, 3: 1 / 10.0, 4: 1.0, 5: 1000.0}.get(int(unit))
        if per_mm:
            res_per_mm = exif["focal_plane_x_res"] * per_mm  # pixels per mm on the sensor
            sensor_w = (exif.get("exif_pixel_width") or ew) / res_per_mm
            sensor_h = (exif.get("exif_pixel_height") or eh) / res_per_mm if eh else None
            if sensor_w > 1 and sensor_h:
                f35 = fmm * FILM_DIAG_MM / float(np.hypot(sensor_w, sensor_h))
                notes.append(f"f35 derived from focal_mm={fmm:.2f} and FocalPlaneXResolution (sensor "
                             f"{sensor_w:.1f}x{sensor_h:.1f} mm)")
    if f35:
        source = "exif"
        base_diag = diag
        if ew and eh:
            rw, rh = W / ew, H / eh
            if abs(rw - rh) / max(rw, rh) > 0.01:
                base_diag = float(np.hypot(ew, eh))
                pp_uncertain = True
                notes.append(f"aspect ratio differs from EXIF pixel dimensions {ew}x{eh}: assumed crop without "
                              "resize; f_px from original diagonal; principal point uncertain")
            elif abs(rw - 1) > 0.01:
                notes.append(f"image resized from EXIF {ew}x{eh} (scale {rw:.3f}); diagonal formula on current size")
        elif is_phone(exif):
            ar = max(W, H) / min(W, H)
            if min(abs(ar - a) / a for a in _NATIVE_ASPECTS) > 0.02:
                source = "exif_mixture"
                short = min(W, H)
                crop_diag = float(np.hypot(short, short * 4 / 3))
                notes.append(f"phone photo with non-native aspect {ar:.3f} and no EXIF dimensions: mixture of "
                             "uncropped and 'cropped from 4:3 keeping the short side'")
                comps.append(("exif_uncropped", f35, EXIF_LOG_SD, 0.5))
                comps.append(("exif_crop_from_4x3", f35 * crop_diag / diag, EXIF_LOG_SD, 0.5))
                pp_uncertain = True
        scale = base_diag / diag
        if not comps:
            comps.append(("exif", f35 * scale, EXIF_LOG_SD, 1.0))
        if dz and dz > 1.01:
            source = "exif_mixture"
            comps = [(n, m, s, w * 0.5) for n, m, s, w in comps] + \
                    [(n + "_x_digital_zoom", m * dz, s, w * 0.5) for n, m, s, w in comps]
            notes.append(f"digital zoom {dz:.2f}: ambiguous whether f35 includes it -> mixture")
    else:
        hint = phone_camera_hint(exif)
        phone = is_phone(exif)
        if hint == "front":
            comps = [("phone_front",) + DEVICE_COMPONENTS["phone_front"]]
        elif hint == "rear_main":
            comps = [("phone_main",) + DEVICE_COMPONENTS["phone_main"]]
        elif hint == "rear_tele":
            comps = [("phone_tele",) + DEVICE_COMPONENTS["phone_tele"]]
        elif hint == "rear_ultrawide":
            comps = [("phone_ultrawide",) + DEVICE_COMPONENTS["phone_ultrawide"]]
        elif hint == "dedicated":
            comps = [("dedicated",) + DEVICE_COMPONENTS["dedicated"]]
        elif phone:
            comps = [(k,) + v for k, v in DEVICE_COMPONENTS.items() if k.startswith("phone")]
        else:
            comps = [(k,) + v for k, v in DEVICE_COMPONENTS.items()]
        notes.append("no usable EXIF focal length: subjective device-mixture prior "
                     f"({', '.join(c[0] for c in comps)})")
    pmf = _mixture_pmf(grid, comps)
    return FocalPrior(grid_f35=grid, pmf=pmf, source=source, W=int(W), H=int(H), diag_px=diag, notes=notes,
                      components=[(c[0], float(c[1]), float(c[2]), float(c[3])) for c in comps],
                      pp_uncertain=pp_uncertain, exif_f35=float(exif.get("focal_35mm")) if exif.get("focal_35mm") else None)


def camera_matrix(f_px: float, W: float, H: float) -> np.ndarray:
    """OpenCV camera matrix for *index* pixel coordinates (pixel centres at integers) given continuous
    principal point W/2, H/2. Callers pass landmarks in continuous coords; we shift by -0.5 consistently."""
    return np.array([[f_px, 0.0, W / 2.0], [0.0, f_px, H / 2.0], [0.0, 0.0, 1.0]])
