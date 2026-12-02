"""Colour-temperature helpers for the validation renderer.

Blackbody (Planck) spectrum integrated against the CIE 1931 2-degree colour matching functions using the
multi-lobe Gaussian fit of Wyman, Sloan & Shirley (2013, JCGT 2(2)), converted XYZ -> linear sRGB (D65 primaries).
White balance convention: the virtual camera's white balance is fixed to a 6504 K blackbody, i.e.
kelvin_to_linear_srgb(6504) == (1, 1, 1). Lights at other temperatures therefore produce a colour cast,
just like a camera with a fixed daylight white balance. Output is normalised to luminance Y = 1.
"""
from __future__ import annotations

import numpy as np

_XYZ_TO_LIN_SRGB = np.array([[3.2406, -1.5372, -0.4986],
                             [-0.9689, 1.8758, 0.0415],
                             [0.0557, -0.2040, 1.0570]])


def _g(lam, mu, s1, s2):
    s = np.where(lam < mu, s1, s2)
    return np.exp(-0.5 * ((lam - mu) / s) ** 2)


def cie_cmf(lam_nm: np.ndarray) -> np.ndarray:
    x = 1.056 * _g(lam_nm, 599.8, 37.9, 31.0) + 0.362 * _g(lam_nm, 442.0, 16.0, 26.7) - 0.065 * _g(lam_nm, 501.1, 20.4, 26.2)
    y = 0.821 * _g(lam_nm, 568.8, 46.9, 40.5) + 0.286 * _g(lam_nm, 530.9, 16.3, 31.1)
    z = 1.217 * _g(lam_nm, 437.0, 11.8, 36.0) + 0.681 * _g(lam_nm, 459.0, 26.0, 13.8)
    return np.stack([x, y, z], axis=-1)


def blackbody_xyz(kelvin: float) -> np.ndarray:
    lam = np.arange(360.0, 831.0, 1.0)
    lam_m = lam * 1e-9
    c2 = 1.438776877e-2
    b = 1.0 / (lam_m ** 5 * (np.exp(c2 / (lam_m * kelvin)) - 1.0))
    xyz = (cie_cmf(lam) * b[:, None]).sum(0)
    return xyz / xyz[1]


def _lin_rgb_raw(kelvin: float) -> np.ndarray:
    return _XYZ_TO_LIN_SRGB @ blackbody_xyz(kelvin)


_REF = _lin_rgb_raw(6504.0)


def kelvin_to_linear_srgb(kelvin: float) -> list[float]:
    """Linear-sRGB colour of a blackbody light as seen by a camera white-balanced to 6504 K, luminance-normalised."""
    rgb = _lin_rgb_raw(float(kelvin)) / _REF
    rgb = np.clip(rgb, 0.0, None)
    y = 0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]
    return [float(v) for v in rgb / y]


if __name__ == "__main__":
    for k in (2000, 2700, 3200, 4000, 5000, 5500, 6504, 8000, 10000):
        print(k, [round(v, 3) for v in kelvin_to_linear_srgb(k)])
