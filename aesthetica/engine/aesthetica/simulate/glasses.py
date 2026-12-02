"""Glasses / sunglasses try-on: parametric 3D frames, pose-aware perspective rendering, face occlusion, shadow,
fit guidance.

Geometry (head frame, mm; X subject-left, Y down, Z into the head - see simulate.context.Camera)
-----------------------------------------------------------------------------------------------
* Anchors are the person's own landmarks back-projected at the canonical model depth (``ctx.head_points()``), so
  they re-project exactly onto the photo; the frame is posed with the analysis' PnP head pose and focal length
  (true perspective: arms foreshorten, the near side is larger at selfie distances).
* Lens plane: 13 mm in front of the cornea (vertex distance ~12 mm) but never inside the nose bridge; boxing
  centres at eye-fissure height (+ ``vertical_offset_mm``), centred on the nasal midline; frame front wrapped
  (face-form angle ``wrap_deg``) and tilted (``pantoscopic_deg``).
* Lens shapes are parametric contours (superellipse family + style deformations: cat-eye lift, aviator teardrop,
  wayfarer trapezoid, nasal cut-out); the rim is an offset band of ``rim_mm`` (browline: thick top, thin lower
  rim; rimless: none). Bridges, aviator top bar, end-pieces/hinges and temple arms are generated as 3D ribbons.
* Visibility: frame and lens samples are depth-tested against the person's face mesh (MediaPipe triangulation of
  the back-projected landmarks), so the nose hides part of the far lens/rim at oblique views; temple arms are
  additionally ray-tested against a head ellipsoid fitted to the temple width (the far arm disappears behind the
  head), fade where they pass behind the ear, and are hidden under segmented hair.
* Shading: albedo (solid colour or procedural tortoiseshell) x scene illumination (face-skin luminance, left/right
  balance) x rim bevel term + specular band; lenses transmit (tint) and reflect (sky-gradient streak). A soft
  contact/cast shadow of the frame is applied to face skin. Rendered at 3x supersampling and composited at 1x
  (pixels the glasses do not touch stay bit-identical).
Fit guidance (``fit`` in the result, optional ``fit_overlay`` image): frame width vs face width at the temples,
pupil position relative to the lens centres, frame top vs brow line. Millimetres assume an average eye spacing
(63 mm between eye-fissure centres) unless the analysis established a metric (iris) scale.
"""
from __future__ import annotations

import numpy as np

from .colour import linear_to_srgb, luminance, srgb_to_linear, to_u8
from .params import Param, parse_hex
from .raster import Raster, strip_triangles

STYLES: dict[str, dict] = {
    #               n: superellipse exponent, h: lens height / width, rim: default rim width (mm), mat: material
    "round": dict(n=2.0, h=0.92, rim=2.0, mat="acetate", bridge="keyhole", a_rng=(42, 50), dbl=21),
    "oval": dict(n=2.3, h=0.70, rim=2.6, mat="acetate", bridge="saddle"),
    "rectangular": dict(n=5.0, h=0.62, rim=4.0, mat="acetate", bridge="saddle"),
    "square": dict(n=6.0, h=0.84, rim=4.8, mat="acetate", bridge="saddle"),
    "browline": dict(n=3.2, h=0.74, rim=1.1, rim_top=5.5, mat="combo", bridge="metal"),
    "aviator": dict(n=3.0, h=0.92, rim=1.1, mat="metal", bridge="double", a_rng=(52, 60), dbl=15),
    "cat_eye": dict(n=3.0, h=0.62, rim=4.6, mat="acetate", bridge="saddle"),
    "rimless": dict(n=3.6, h=0.64, rim=0.0, mat="metal", bridge="metal"),
    "wayfarer": dict(n=4.5, h=0.78, rim=5.2, mat="acetate", bridge="saddle"),
}
SIZES = {"small": (48.0, 17.0), "medium": (52.0, 18.0), "large": (56.0, 19.0)}
FRAME_COLOURS = {
    "black": "#141414", "tortoise": "TORTOISE", "dark_brown": "#3B2618", "havana": "#6A4022", "navy": "#1C2A4A",
    "burgundy": "#5B1726", "olive": "#4A4A2C", "grey": "#5E6166", "crystal": "#C9CED2", "red": "#9C1C22",
    "gold": "#C9A45C", "silver": "#B9BCC0", "gunmetal": "#4D5056", "rose_gold": "#C99381",
}
METALS = {"gold", "silver", "gunmetal", "rose_gold"}
# lens transmission (linear RGB) at full tint strength
TINTS = {
    "clear": (0.97, 0.97, 0.97), "grey": (0.09, 0.09, 0.09), "brown": (0.16, 0.10, 0.055),
    "green": (0.07, 0.11, 0.065), "blue": (0.07, 0.10, 0.18), "yellow": (0.85, 0.75, 0.25),
    "gradient_grey": (0.09, 0.09, 0.09), "gradient_brown": (0.16, 0.10, 0.055),
}

SPECS = (
    Param("style", "enum", "rectangular", choices=tuple(STYLES), aliases=("frame", "shape"),
          choice_aliases={"cateye": "cat_eye", "rectangle": "rectangular", "pilot": "aviator", "clubmaster": "browline"}),
    Param("size", "enum", "auto", choices=("auto", "small", "medium", "large"),
          help="auto: frame width matched to the face width at the temples."),
    Param("lens_width_mm", "float", None, 38.0, 64.0, nullable=True, help="Overrides size (eye size, e.g. 52)."),
    Param("bridge_mm", "float", None, 12.0, 26.0, nullable=True, help="Distance between lenses (e.g. 18)."),
    Param("lens_height_mm", "float", None, 22.0, 60.0, nullable=True),
    Param("rim_mm", "float", None, 0.0, 8.0, nullable=True, help="Rim width (style default if omitted)."),
    Param("frame_color", "enum", None, choices=tuple(FRAME_COLOURS), aliases=("frame_colour", "color", "colour"),
          nullable=True),
    Param("frame_color_hex", "color", None, aliases=("frame_colour_hex",), nullable=True),
    Param("finish", "enum", "glossy", choices=("glossy", "matte")),
    Param("lens_tint", "enum", "clear", choices=tuple(TINTS), aliases=("tint",),
          choice_aliases={"gray": "grey", "sun": "grey", "gradient_gray": "gradient_grey"}),
    Param("tint_strength", "float", None, 0.0, 1.0, nullable=True,
          help="0 = clear, 1 = full sunglass tint (default 1 for tinted lenses, ~10 % transmission)."),
    Param("vertical_offset_mm", "float", 0.0, -8.0, 8.0, help="+ moves the frame down the nose."),
    Param("wrap_deg", "float", 6.0, 0.0, 20.0, help="Face-form (wrap) angle."),
    Param("pantoscopic_deg", "float", 8.0, 0.0, 15.0, help="Pantoscopic tilt."),
    Param("shadow", "float", 0.45, 0.0, 1.0, aliases=("shadow_strength",), help="Cast-shadow strength."),
    Param("fit_overlay", "bool", False, help="Also write an image with fit-guidance annotations (fit_path)."),
)


# ------------------------------------------------------------------------------------------------ shapes
def lens_contour(style: str, A: float, B: float, n_pts: int = 144) -> np.ndarray:
    """Closed lens contour (n,2) in mm: u = temporal (+, towards the ear), v = down (+); boxing centre = origin;
    counter-clockwise in (u, v) as seen from the front of the right lens."""
    st = STYLES[style]
    n = st["n"]
    a, b = A / 2.0, B / 2.0
    th = np.linspace(0, 2 * np.pi, n_pts, endpoint=False)
    c, s = np.cos(th), np.sin(th)
    u = a * np.sign(c) * np.abs(c) ** (2.0 / n)
    v = b * np.sign(s) * np.abs(s) ** (2.0 / n)
    un = u / a
    top = v < 0
    if style == "cat_eye":
        up = np.clip(un, 0, None)
        topw = np.clip((1 - v / b) / 2, 0, 1)             # 1 on the top edge, 0 on the bottom edge
        v = v - B * (0.16 * up ** 2 + 0.34 * up ** 4 * topw ** 2)
        v = np.where(top & (un < 0), v * (1 - 0.12 * (-un)), v)
    elif style == "aviator":
        v = np.where(top, -b * np.abs(s) ** (2.0 / 5.0) * (1 - 0.06 * np.clip(-un, 0, None)), v)
        drop = 1.0 + 0.16 * (1 - un) / 2 - 0.06
        v = np.where(~top, v * drop, v)
        u = np.where(~top & (un < 0), u * (1 - 0.12 * np.clip(v / b, 0, 1)), u)
    elif style == "wayfarer":
        u = u * (1 - 0.10 * np.clip(v / b, -1, 1))          # wider at the top
        v = np.where(top, v - 0.06 * B * np.clip(un, 0, None) ** 2, v)
    elif style in ("rectangular", "square", "browline", "rimless", "oval"):
        v = np.where(~top & (un < 0), v * (1 - 0.13 * un ** 2), v)     # nasal cut-out
    pts = np.column_stack([u, v])
    # re-centre the boxing rectangle
    lo, hi = pts.min(0), pts.max(0)
    pts -= (lo + hi) / 2
    sc = np.array([A / max(hi[0] - lo[0], 1e-6), B / max(hi[1] - lo[1], 1e-6)])
    return pts * sc


def _normals(P: np.ndarray) -> np.ndarray:
    d = np.roll(P, -1, 0) - np.roll(P, 1, 0)
    nrm = np.column_stack([d[:, 1], -d[:, 0]])
    nrm /= np.linalg.norm(nrm, axis=1, keepdims=True) + 1e-12
    c = P.mean(0)
    if np.sum((P - c) * nrm) < 0:
        nrm = -nrm
    return nrm


# ------------------------------------------------------------------------------------------------ build
class FrameModel:
    """All frame geometry in head-frame mm plus per-vertex attributes for shading."""

    def __init__(self, ctx, p: dict, metric: float):
        H = ctx.head_points()
        st = STYLES[p["style"]]
        self.style, self.st = p["style"], st
        unit = 1.0 / metric                                    # physical mm -> head-frame mm
        E_r = (H[33] + H[133]) / 2
        E_l = (H[362] + H[263]) / 2
        self.E_r, self.E_l = E_r, E_l
        xf = E_l - E_r
        xf[2] = 0.0
        xf /= np.linalg.norm(xf)
        yf = np.array([0.0, 1.0, 0.0]) - xf[1] * xf
        yf /= np.linalg.norm(yf)
        zf = np.cross(xf, yf)
        self.R_f = np.stack([xf, yf, zf], 1)                  # local -> head
        mid_nose = (H[168] + H[6]) / 2
        y_eye = float(((E_r + E_l) / 2)[1])
        # local origin: nasal midline at eye height
        O = np.array([mid_nose[0], y_eye, 0.0])
        cornea = float(np.mean([H[159][2], H[386][2], H[145][2], H[374][2]])) - 2.5
        z_lens = cornea - 13.0
        # nose surface depth at bridge height (between landmarks 168 and 6)
        yb = y_eye - 2.0
        t = np.clip((yb - H[168][1]) / max(H[6][1] - H[168][1], 1e-6), 0, 1)
        z_nose = float(H[168][2] * (1 - t) + H[6][2] * t)
        z_front = min(z_lens, z_nose - 1.5)
        self.O = O + np.array([0, 0, z_front])
        # sizes (physical mm)
        face_w = float(np.linalg.norm((H[127] - H[356])[:2])) * metric
        self.face_w_phys = face_w
        rim = st["rim"] if p["rim_mm"] is None else p["rim_mm"]
        endp = 4.5 if st["mat"] == "acetate" else 3.0
        if p["lens_width_mm"] is not None or p["size"] != "auto":
            A, DBL = SIZES.get(p["size"], SIZES["medium"]) if p["size"] != "auto" else SIZES["medium"]
            if p["lens_width_mm"] is not None:
                A = p["lens_width_mm"]
        else:
            DBL = float(st.get("dbl", 18.0))
            target = 0.9 * face_w
            lo, hi = st.get("a_rng", (46.0, 58.0))
            A = float(np.clip((target - DBL - 2 * (rim + endp)) / 2.0, lo, hi))
        if p["bridge_mm"] is not None:
            DBL = p["bridge_mm"]
        B = p["lens_height_mm"] if p["lens_height_mm"] is not None else A * st["h"]
        self.A, self.B, self.DBL, self.rim, self.endp = A, B, DBL, rim, endp
        self.frame_w_phys = 2 * A + DBL + 2 * (rim + endp)
        # geometry in head-frame units
        self.u = unit
        # vertical placement: boxing centre ~1.5 mm below the eye-fissure centre (pupils slightly above the lens
        # centre, as fitted by opticians), raised/lowered so the frame top sits about 2 mm below the lower brow
        # edge when possible (never more than 2 mm above / 5 mm below the eye centre)
        brow_low = float(np.mean([H[i][1] for i in (52, 53, 65, 282, 283, 295)]))
        top_half = B / 2 * unit + st.get("rim_top", rim) * unit
        want = brow_low + 2.0 * unit + top_half - y_eye
        auto = float(np.clip(want, -2.0 * unit, 2.0 * unit))
        auto = min(auto, 1.5 * unit) if want < 1.5 * unit else auto
        self.vert_off = auto + p["vertical_offset_mm"] * unit
        self.k_wrap = np.tan(np.radians(p["wrap_deg"])) / max(1e-6, (A + DBL / 2) * unit)
        self.tilt = np.tan(np.radians(p["pantoscopic_deg"]))
        self.lens_cx = (A + DBL) / 2 * unit                   # lens centre |x| in local frame
        self.tris: list[dict] = []
        self._build(p)

    # local (x, y) -> head frame 3D with wrap + tilt
    def to_head(self, x: np.ndarray, y: np.ndarray, dz: float | np.ndarray = 0.0) -> np.ndarray:
        x = np.asarray(x, np.float64)
        y = np.asarray(y, np.float64) + self.vert_off
        z = self.k_wrap * x ** 2 / 2.0 + self.tilt * y + dz
        L = np.stack([x, y, z], -1)
        return self.O + L @ self.R_f.T

    def lens_points(self, side: int, uv: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """side -1 = subject's right (X negative), +1 = left. uv in physical mm. Returns local x, y."""
        x = side * (self.lens_cx + uv[:, 0] * self.u)
        y = uv[:, 1] * self.u
        return x, y

    def _add(self, P3: np.ndarray, tri: np.ndarray, attr: np.ndarray, part: str):
        self.tris.append({"P": P3, "tri": tri, "attr": attr.astype(np.float32), "part": part})

    def _build(self, p: dict):
        st = self.st
        A, B, rim = self.A, self.B, self.rim
        C = lens_contour(self.style, A, B)
        N = _normals(C)
        self.contour = C
        top_t = st.get("rim_top", rim)
        if p["rim_mm"] is not None and "rim_top" in st:
            top_t = max(rim, p["rim_mm"] * 4.5)
        vnorm = C[:, 1] / (B / 2)
        if self.style == "browline":   # thick upper rim over the top ~45 %, thin metal rim below
            w_top = np.clip((-vnorm - 0.05) / 0.35, 0, 1)
            thick = rim + (top_t - rim) * w_top
        else:
            thick = np.full(len(C), rim)
        outer = C + N * thick[:, None]
        self.outer = outer
        for side in (-1, 1):
            xi, yi = self.lens_points(side, C)
            xo, yo = self.lens_points(side, outer)
            # lens surface (fan triangulation from the centre)
            cx, cy = self.lens_points(side, np.zeros((1, 2)))
            Pl = self.to_head(np.r_[cx, xi], np.r_[cy, yi], 0.0)
            n = len(C)
            tri = np.array([(0, 1 + i, 1 + (i + 1) % n) for i in range(n)])
            attr = np.zeros((n + 1, 4))
            attr[1:, 0] = C[:, 0] / (A / 2)
            attr[1:, 1] = C[:, 1] / (B / 2)
            self._add(Pl, tri, attr, f"lens{side}")
            if rim > 0.05 or top_t > 0.05:
                Pin = self.to_head(xi, yi, -0.4)
                Pout = self.to_head(xo, yo, -0.4)
                tri = strip_triangles(Pin, Pout, closed=True)
                attr = np.zeros((2 * n, 6))
                attr[:n, 0], attr[n:, 0] = 0.0, 1.0                     # across-rim coordinate
                attr[:, 1] = np.r_[N[:, 1], N[:, 1]]                     # vertical normal component
                attr[:, 2] = np.r_[xi, xo] / (self.lens_cx * 2)          # horizontal position
                attr[:, 3] = 1.0 if self.style != "browline" else np.r_[thick > rim + 0.5, thick > rim + 0.5]
                attr[:, 4], attr[:, 5] = np.r_[xi, xo], np.r_[yi, yo]   # texture coords (head mm)
                self._add(np.vstack([Pin, Pout]), tri, attr, "rim")
            elif self.style == "rimless":
                # polished lens edge: a thin bright bevel just inside the contour
                Pin = self.to_head(*self.lens_points(side, C - N * 0.6), -0.2)
                Pout = self.to_head(xi, yi, -0.2)
                tri = strip_triangles(Pin, Pout, closed=True)
                attr = np.zeros((2 * n, 6))
                attr[n:, 0] = 1.0
                attr[:, 1] = np.r_[N[:, 1], N[:, 1]]
                self._add(np.vstack([Pin, Pout]), tri, attr, "edge")
            # end-piece + hinge block on the temporal side, upper third
            k_out = int(np.argmax(C[:, 0] - np.abs(C[:, 1] + 0.25 * B)))
            uo, vo = outer[k_out] if rim > 0.05 else C[k_out]
            hgt = (3.6 if st["mat"] == "acetate" else 2.2)
            ys = np.array([vo - hgt / 2, vo + hgt / 2])
            us = np.array([uo - 1.0, uo + self.endp])
            quad_uv = np.array([[us[0], ys[0]], [us[1], ys[0]], [us[1], ys[1]], [us[0], ys[1]]])
            xq, yq = self.lens_points(side, quad_uv)
            Pq = self.to_head(xq, yq, np.array([-0.6, 1.5, 1.5, -0.6]))
            attr = np.zeros((4, 6))
            attr[:, 0] = [0.2, 0.8, 0.8, 0.2]
            attr[:, 1] = [-1, -1, 1, 1]
            attr[:, 2] = side
            attr[:, 3] = 0.0 if self.style == "browline" else 1.0
            attr[:, 4], attr[:, 5] = xq, yq
            self._add(Pq, np.array([[0, 1, 2], [0, 2, 3]]), attr, "endpiece")
            self._arm(side, us[1], vo, hgt)
        self._bridge()

    def _arm(self, side: int, u_hinge: float, v_hinge: float, hgt: float):
        """Temple arm: ribbon from the hinge back to above the ear (ctx anchor 127/356), then fading behind it."""
        x_h, y_h = self.lens_points(side, np.array([[u_hinge, v_hinge]]))
        P_h = self.to_head(x_h, y_h, 1.5)[0]
        self.hinges = getattr(self, "hinges", []) + [P_h]
        ear = self.ear_r if side < 0 else self.ear_l
        n = 28
        t = np.linspace(0, 1, n)
        # slight outward bow so the arm clears the temple
        path = P_h[None] * (1 - t[:, None]) + ear[None] * t[:, None]
        path[:, 0] += side * 3.0 * self.u * np.sin(np.pi * t) * 0.6
        thick = (4.0 if self.st["mat"] == "acetate" else 1.6) * self.u
        top = path - np.array([0, thick / 2, 0])
        bot = path + np.array([0, thick / 2, 0]) * (1 - 0.25 * t[:, None])
        tri = strip_triangles(top, bot)
        attr = np.zeros((2 * n, 6))
        attr[:n, 0], attr[n:, 0] = 0.0, 1.0
        attr[:, 1] = np.r_[-np.ones(n), np.ones(n)] * 0.5
        attr[:, 2] = side
        attr[:, 3] = 1.0 if self.st["mat"] != "metal" else 0.0
        attr[:, 4], attr[:, 5] = np.r_[t, t], 0.0               # arm parameter (for fade behind ear)
        self._add(np.vstack([top, bot]), tri, attr, f"arm{side}")

    def _bridge(self):
        st, A, B = self.st, self.A, self.B
        b = B / 2
        kind = st["bridge"] if not getattr(self, "metal_colour", False) or st["bridge"] == "double" else "metal"
        x_in = self.lens_cx - (A / 2) * self.u                 # local |x| of the lens nasal boxing edge
        if kind in ("saddle", "keyhole"):
            ov = (0.6 * self.rim + 0.06 * A) * self.u
            xs = np.linspace(-(x_in + ov), x_in + ov, 24)
            # top edge: flush with the lens tops near the rims, dipping slightly over the nose
            q = np.clip(np.abs(xs) / (x_in + 1e-6), 0, 1)
            O = self.outer
            near = O[:, 0] <= O[:, 0].min() + 0.2 * A
            v_top = float(O[near, 1].min())                   # highest rim point on the nasal side
            top = (v_top + 0.6 + (0.16 * b) * (1 - q ** 2)) * self.u
            h_c = (4.5 if kind == "saddle" else 3.0) * self.u   # bridge height over the nose
            bot = top + h_c + (0.55 * b * self.u - h_c) * q ** 2.5
        else:  # thin metal bridge (also browline / rimless / aviator lower bridge)
            xs = np.linspace(-(x_in + 1.5 * self.u), x_in + 1.5 * self.u, 24)
            mid = (-0.28 * b - 0.18 * b * np.cos(np.clip(xs / (x_in + 1e-6), -1, 1) * np.pi / 2)) * self.u
            top, bot = mid - 0.9 * self.u, mid + 0.9 * self.u
        Pt = self.to_head(xs, top, -0.5)
        Pb = self.to_head(xs, bot, -0.5)
        n = len(xs)
        attr = np.zeros((2 * n, 6))
        attr[:n, 0], attr[n:, 0] = 0.75, 0.25                    # flat front: mid-rim shading
        attr[:n, 1], attr[n:, 1] = -0.7, 0.4
        attr[:, 2] = np.r_[xs, xs] / (self.lens_cx * 2)
        attr[:, 3] = 1.0 if kind in ("saddle", "keyhole") else 0.0
        attr[:, 4], attr[:, 5] = np.r_[xs, xs], np.r_[top, bot]
        self._add(np.vstack([Pt, Pb]), strip_triangles(Pt, Pb), attr, "bridge")
        if kind == "double":   # aviator top bar
            C = self.contour
            k = int(np.argmin(C[:, 1] + 0.3 * C[:, 0]))      # upper, slightly nasal point of the lens
            ut, vt = C[k]
            xr, yr = self.lens_points(-1, np.array([[ut, vt - self.rim]]))
            xs = np.linspace(xr[0], -xr[0], 30)
            yy = np.full_like(xs, yr[0]) - 0.04 * b * self.u * np.cos(xs / abs(xr[0]) * np.pi / 2)
            Pt = self.to_head(xs, yy - 0.8 * self.u, -0.7)
            Pb = self.to_head(xs, yy + 0.8 * self.u, -0.7)
            n = len(xs)
            attr = np.zeros((2 * n, 6))
            attr[n:, 0] = 1.0
            attr[:n, 1], attr[n:, 1] = -1.0, 0.3
            attr[:, 2] = np.r_[xs, xs] / (self.lens_cx * 2)
            self._add(np.vstack([Pt, Pb]), strip_triangles(Pt, Pb), attr, "bridge")


def _ellipsoid_occluded(P: np.ndarray, cam, centre: np.ndarray, axes: np.ndarray) -> np.ndarray:
    """True where the segment from the camera to P (head frame) passes through the ellipsoid before P."""
    if cam.kind == "weak":
        d = -cam.R.T @ np.array([0.0, 0.0, 1.0])
        origins = P
        dirs = np.repeat(d[None], len(P), 0)
        tmax = np.full(len(P), np.inf)
    else:
        C = -cam.R.T @ cam.t                                 # camera centre in head frame
        origins = P
        dirs = C[None] - P
        tmax = np.ones(len(P))
    o = (origins - centre) / axes
    dv = dirs / axes
    a = (dv * dv).sum(1)
    b = 2 * (o * dv).sum(1)
    c = (o * o).sum(1) - 1.0
    disc = b * b - 4 * a * c
    hit = disc > 0
    sq = np.sqrt(np.maximum(disc, 0))
    t1 = (-b - sq) / (2 * a + 1e-12)
    t2 = (-b + sq) / (2 * a + 1e-12)
    eps = 1e-3
    return hit & (((t1 > eps) & (t1 < tmax)) | ((t2 > eps) & (t2 < tmax)))


def _tortoise(rng, shape=(240, 480)) -> np.ndarray:
    """Procedural tortoiseshell albedo (linear RGB) on a 0.5 mm grid covering x in [-120,120], y in [-60, 60]."""
    import cv2
    n1 = cv2.GaussianBlur(rng.standard_normal(shape).astype(np.float32), (0, 0), 3.0)
    n2 = cv2.GaussianBlur(rng.standard_normal(shape).astype(np.float32), (0, 0), 9.0)
    n = n1 / (n1.std() + 1e-6) + 0.7 * n2 / (n2.std() + 1e-6)
    t = np.clip((n - 0.3) / 1.4, 0, 1)[..., None]
    dark = srgb_to_linear(np.array([34, 20, 12], np.uint8)).reshape(1, 1, 3)
    amber = srgb_to_linear(np.array([150, 88, 34], np.uint8)).reshape(1, 1, 3)
    return dark * (1 - t) + amber * t


def run(ctx, p: dict) -> dict:
    import cv2
    from ..detect.topology import TRIANGLES
    warnings, notes = [], []
    issues = ctx.quality_issue_ids()
    if any(i in ("occlusion.glasses", "occlusion.sunglasses") for i in issues):
        warnings.append("Glasses were detected in the photo; the try-on is drawn over them. Use a photo without "
                        "glasses for a clean preview.")
    yaw = abs(float(((ctx.entry or {}).get("pose") or {}).get("yaw") or 0.0))
    if yaw > 35:
        warnings.append(f"Strongly turned head (yaw ~{yaw:.0f} deg): occlusion by the head is approximate.")
    # Absolute scale: the iris-based metric scale is not validated (decision D-013), so frame sizes are always
    # relative to an average face (63 mm between eye-fissure centres; population SD of face size ~6 %).
    metric = 1.0
    notes.append("Frame size is shown relative to an average face (eye spacing 63 mm assumed); on your face real "
                 "frame sizes may look about +/-6 % different. Fit guidance is optician convention, not a rule.")
    H = ctx.head_points()
    model = FrameModel.__new__(FrameModel)
    # ear anchors (above the ear root), needed while building arms
    for side, idx in ((-1, 127), (1, 356)):
        e = H[idx].copy()
        e[0] += side * 1.5
        e[1] = (H[33][1] + H[263][1]) / 2 - 1.0
        e[2] += 14.0
        setattr(model, "ear_r" if side < 0 else "ear_l", e)
    model.metal_colour = (p["frame_color"] in METALS) if p["frame_color_hex"] is None else False
    FrameModel.__init__(model, ctx, p, metric)
    cam = ctx.camera

    # ---- frame colour / lens tint
    if p["frame_color_hex"] is not None:
        col_name, col = p["frame_color_hex"], parse_hex(p["frame_color_hex"])
    else:
        col_name = p["frame_color"] or ("gold" if STYLES[p["style"]]["mat"] == "metal" else "black")
        if p["style"] == "rimless" and p["frame_color"] is None:
            col_name = "silver"
        col = None if FRAME_COLOURS[col_name] == "TORTOISE" else parse_hex(FRAME_COLOURS[col_name])
    metal = (col_name in METALS) or STYLES[p["style"]]["mat"] == "metal"
    tint = p["lens_tint"]
    ts = p["tint_strength"] if p["tint_strength"] is not None else (0.0 if tint == "clear" else 1.0)

    # ---- projection and raster box
    allP = np.vstack([t["P"] for t in model.tris])
    uv_all, _ = cam.project(allP)
    fb = ctx.face_box()
    pad = 0.05 * fb[4]
    x0 = int(max(0, np.floor(min(uv_all[:, 0].min(), fb[0]) - pad)))
    y0 = int(max(0, np.floor(min(uv_all[:, 1].min(), fb[1]) - pad)))
    x1 = int(min(ctx.W, np.ceil(max(uv_all[:, 0].max(), fb[2]) + pad)))
    y1 = int(min(ctx.H, np.ceil(uv_all[:, 1].max() + pad)))
    box = (x0, y0, x1, y1)
    area = (x1 - x0) * (y1 - y0)                         # keep the supersampled rasters below ~6-8 M samples
    ss = 3 if area * 9 <= 6_000_000 else (2 if area * 4 <= 8_000_000 else 1)
    # face depth buffer (person mesh)
    uvF, zF = cam.project(H[:468])
    face = Raster(box, ss)
    face.draw(uvF[TRIANGLES], zF[TRIANGLES])
    mm_depth = 1.0 if cam.kind == "perspective" else cam.s
    margin = 2.0 * mm_depth

    # head ellipsoid (for arms): lateral semi-axis just inside the temple silhouette
    half_w = abs(H[127][0] - H[356][0]) / 2
    centre = np.array([(H[127][0] + H[356][0]) / 2, (H[33][1] + H[263][1]) / 2 + 15.0, (H[127][2] + H[356][2]) / 2 + 5])
    axes = np.array([half_w - 2.5, 115.0, 100.0])

    frame = Raster(box, ss, n_attr=7)        # attrs: across, ny, xpos, acetate flag, tx, ty, visibility
    lens = Raster(box, ss, n_attr=3)         # attrs: lens u, lens v, side
    tid = 0
    for t in model.tris:
        P3, tri, attr = t["P"], t["tri"], t["attr"]
        uv, z = cam.project(P3)
        if t["part"].startswith("lens"):
            side = -1.0 if t["part"] == "lens-1" else 1.0
            at = np.column_stack([attr[:, 0], attr[:, 1], np.full(len(attr), side)])
            lens.draw(uv[tri], z[tri], at[tri], np.full(len(tri), tid), ztest=face.z, z_margin=margin)
        else:
            vis = np.ones(len(P3))
            if t["part"].startswith("arm"):
                occ = _ellipsoid_occluded(P3, cam, centre, axes)
                tpar = attr[:, 4]
                vis = (~occ).astype(np.float64) * np.clip((0.97 - tpar) / 0.2, 0, 1)
            a7 = np.column_stack([attr, vis])
            frame.draw(uv[tri], z[tri], a7[tri], np.full(len(tri), tid), ztest=face.z, z_margin=margin)
        tid += 1

    # ---- shading
    fx0, fy0 = box[0], box[1]
    rgb_box = np.asarray(ctx.rgb[y0:y1, x0:x1])
    lin_box = srgb_to_linear(rgb_box)
    skin = ctx.mask("face_skin", box)
    P2 = ctx.P - np.array([fx0, fy0])
    from ..segment.regions import REGION_POLYGONS
    lum = luminance(lin_box)

    def poly_mean(name):
        m = np.zeros(lum.shape, np.uint8)
        cv2.fillPoly(m, [np.round(P2[REGION_POLYGONS[name]]).astype(np.int32)], 1)
        m = (m > 0) & (skin > 0.5)
        return float(np.median(lum[m])) if m.sum() > 20 else float(np.median(lum))
    l_r, l_l = poly_mean("cheek_r"), poly_mean("cheek_l")
    y_face = (l_r + l_l) / 2
    illum = float(np.clip((y_face / 0.30) ** 0.7, 0.3, 1.35))
    side_bal = float(np.clip((l_l - l_r) / max(l_l + l_r, 1e-6), -0.5, 0.5))
    # shading is evaluated only on covered raster samples (keeps memory ~linear in the frame area)
    cov_f = frame.coverage()
    fi = np.flatnonzero(cov_f)
    att = frame.attr.reshape(-1, frame.attr.shape[-1])[fi]
    frame.attr = None                                      # release the attribute raster early
    across, ny, xpos, acet, tx, ty, vis = [att[:, i] for i in range(7)]
    bevel = np.clip(np.sin(np.pi * np.clip(across, 0, 1)), 0, 1) ** 0.6
    upward = np.clip(-ny, 0, 1)
    shade = 0.84 + 0.04 * bevel + 0.14 * upward
    xs_img = ((fi % frame.w) + 0.5) / ss + fx0
    cxf = (fb[0] + fb[2]) / 2
    grad = 1.0 + 0.8 * side_bal * np.clip((xs_img - cxf) / (fb[2] - fb[0] + 1e-6) * 2, -1, 1)
    if col is None:
        tex = _tortoise(ctx.rng("tortoise", p.get("seed", 0))).astype(np.float32)
        n = len(fi)
        cols = 1024
        rows = max(1, -(-n // cols))
        mapx = np.zeros(rows * cols, np.float32)
        mapy = np.zeros(rows * cols, np.float32)
        mapx[:n] = (tx + 120.0) / 0.5
        mapy[:n] = (ty + 60.0) / 0.5
        alb = cv2.remap(tex, mapx.reshape(rows, cols), mapy.reshape(rows, cols), cv2.INTER_LINEAR,
                        borderMode=cv2.BORDER_REFLECT).reshape(-1, 3)[:n]
    else:
        alb = np.broadcast_to(srgb_to_linear(np.array(col, np.uint8)).reshape(1, 3), (len(fi), 3))
    is_metal_px = metal | (acet < 0.5)
    if p["style"] == "browline" and col is not None:
        # browline: lower rim / bridge in metal (silver) unless a metal colour was chosen
        metal_col = srgb_to_linear(np.array(parse_hex(FRAME_COLOURS["silver"] if col_name not in METALS
                                                        else FRAME_COLOURS[col_name]), np.uint8)).reshape(1, 3)
        alb = np.where((acet < 0.5)[:, None], metal_col, alb)
    gloss = 0.0 if p["finish"] == "matte" else 1.0
    spec_band = np.exp(-((across - 0.8) / 0.12) ** 2) * (0.25 + 0.75 * upward)
    colr = alb * (shade * illum * grad)[:, None]
    mspec = np.where(is_metal_px, 0.45 + 0.35 * gloss, 0.04 + 0.10 * gloss)
    # metals: environment stripes (bright top, dark middle) modulate the albedo strongly
    env = 0.35 + 0.95 * np.clip(0.5 - 0.6 * ny + 0.4 * np.cos(across * np.pi), 0, 1.4)
    colr = np.where(is_metal_px[:, None], alb * (env * illum * grad)[:, None], colr)
    colr = colr + (mspec * spec_band * illum)[:, None] * np.where(is_metal_px[:, None], alb ** 0.3, 1.0)
    fa_v = np.clip(vis, 0, 1).astype(np.float32)
    # arms beyond the face are hidden under hair
    arm_ids = [i for i, t in enumerate(model.tris) if t["part"].startswith("arm")]
    is_arm = np.isin(frame.id.reshape(-1)[fi], arm_ids)
    if is_arm.any():
        hair_box = ctx.mask("hair", box)
        hy = np.minimum((fi[is_arm] // frame.w) // ss, hair_box.shape[0] - 1)
        hx = np.minimum((fi[is_arm] % frame.w) // ss, hair_box.shape[1] - 1)
        fa_v[is_arm] *= 1.0 - 0.9 * np.clip((hair_box[hy, hx] - 0.35) / 0.4, 0, 1)
    if col_name == "crystal":
        fa_v = fa_v * 0.55
    fa = np.zeros(frame.h * frame.w, np.float32)
    fa[fi] = fa_v
    fa = fa.reshape(frame.h, frame.w)
    colr_full = np.zeros((frame.h * frame.w, 3), np.float32)
    colr_full[fi] = colr * fa_v[:, None]
    colr_full = colr_full.reshape(frame.h, frame.w, 3)
    del att, alb, colr

    # ---- lenses (also evaluated on covered samples only)
    cov_lb = lens.coverage()
    cov_l = cov_lb.astype(np.float32)
    li = np.flatnonzero(cov_lb)
    la = lens.attr.reshape(-1, lens.attr.shape[-1])[li]
    lens.attr = None
    lu, lv = la[:, 0], la[:, 1]
    T_full = np.array(TINTS[tint], np.float32)
    Tm = 1.0 - ts * (1.0 - T_full)
    Tv = np.broadcast_to(Tm.reshape(1, 3), (len(li), 3)).copy()
    if tint.startswith("gradient"):
        g = np.clip((lv + 1) / 2, 0, 1)[:, None]            # 0 top .. 1 bottom
        Tv = Tv * (1 - g * 0.85) + np.ones(3, np.float32) * (g * 0.85) * (1 - 0.1 * ts)
    # reflection: sky gradient + soft diagonal streak, stronger for tinted (mirror-ish) lenses
    refl_amt = 0.02 + 0.03 * ts
    streak = np.exp(-((lu * 0.7 + lv * 0.7 - 0.25) / 0.22) ** 2) * 0.5
    sky = np.clip(0.6 - 0.5 * lv, 0.1, 1.0)
    Rv = (refl_amt * (sky + streak) * illum)[:, None] * np.array([0.92, 0.96, 1.0], np.float32)
    T = np.zeros((lens.h * lens.w, 3), np.float32)
    T[li] = Tv
    T = T.reshape(lens.h, lens.w, 3)
    Rf = np.zeros((lens.h * lens.w, 3), np.float32)
    Rf[li] = Rv
    Rf = Rf.reshape(lens.h, lens.w, 3)

    # ---- shadow (frame + arms near the face) on face skin, shifted down-and-away from the light
    px_mm = cam.px_per_mm_at(model.O)
    shadow_src = frame.downsample(fa)
    lens_sh = lens.downsample(cov_l) * (0.35 * ts)
    sh = np.clip(shadow_src + lens_sh, 0, 1)
    dy = 3.5 * px_mm
    dx = -side_bal * 4.0 * px_mm
    M = np.float32([[1, 0, dx], [0, 1, dy]])
    sh = cv2.warpAffine(sh, M, (sh.shape[1], sh.shape[0]), borderValue=0)
    sh = cv2.GaussianBlur(sh, (0, 0), max(0.8, 1.6 * px_mm))
    sh = sh * np.clip(skin * 1.2, 0, 1) * p["shadow"] * 0.45

    # ---- composite at 1x
    fcov = frame.downsample(fa)
    fcol = frame.downsample(colr_full)
    lcov = lens.downsample(cov_l)
    Tavg = lens.downsample(T)                              # T, Rf are zero outside the lens coverage
    Ravg = lens.downsample(Rf)
    out = lin_box * (1.0 - sh[..., None])
    with np.errstate(invalid="ignore", divide="ignore"):
        Tn = np.where(lcov[..., None] > 1e-4, Tavg / np.maximum(lcov[..., None], 1e-4), 1.0)
    out = out * (1 - lcov[..., None]) + lcov[..., None] * (out * Tn) + Ravg
    out = out * (1 - fcov[..., None]) + fcol
    res = to_u8(linear_to_srgb(np.clip(out, 0, 1)))
    edit = np.maximum(np.maximum(fcov, lcov), (sh > 0.002).astype(np.float32))
    res[edit <= 0] = rgb_box[edit <= 0]
    img = np.array(ctx.rgb)
    img[y0:y1, x0:x1] = res
    mask = np.zeros((ctx.H, ctx.W), np.float32)
    mask[y0:y1, x0:x1] = edit

    fit = _fit(ctx, model, metric)
    result = {"image": img, "edit_mask": mask, "notes": notes, "warnings": warnings, "fit": fit,
              "diagnostics": {"lens_width_mm": round(model.A, 1), "bridge_mm": round(model.DBL, 1),
                              "lens_height_mm": round(model.B, 1), "rim_mm": model.rim, "frame_colour": col_name,
                              "tint": tint, "tint_strength": ts, "supersampling": ss,
                              "pose_source": ctx.pose_source}}
    if p["fit_overlay"]:
        result["extra_images"] = {"fit": _fit_image(img, ctx, model, fit)}
    notes.append(f"Frame: {p['style'].replace('_', ' ')}, {model.A:.0f}-{model.DBL:.0f} "
                 f"(lens width-bridge, mm), total width ~{model.frame_w_phys:.0f} mm. {fit['width_verdict_text']}")
    return result


# ------------------------------------------------------------------------------------------------ fit guidance
def _fit(ctx, model: FrameModel, metric: float) -> dict:
    H = ctx.head_points()
    face_w = model.face_w_phys
    ref = 0.9 * face_w
    ratio = model.frame_w_phys / ref
    verdict = "about_right" if 0.95 <= ratio <= 1.05 else ("narrower_than_face" if ratio < 0.95 else "wider_than_face")
    text = {"about_right": "Frame width is about right for the face width at the temples.",
            "narrower_than_face": "Frame looks narrower than the face at the temples (opticians usually suggest "
                                  "frames about as wide as the face).",
            "wider_than_face": "Frame looks wider than the face at the temples."}[verdict]
    out = {"frame_width_mm": round(model.frame_w_phys, 1), "face_width_at_temples_mm": round(ref, 1),
           "temple_silhouette_width_mm": round(face_w, 1), "width_ratio": round(ratio, 3),
           "width_verdict": verdict, "width_verdict_text": text,
           "lens_width_mm": round(model.A, 1), "bridge_mm": round(model.DBL, 1), "lens_height_mm": round(model.B, 1),
           "scale": "assumed average eye spacing (63 mm); absolute sizes approximate (+/-6 %)",
           "evidence_class": 4, "basis": "optician convention: frame width ~ face width at the temples; pupils near "
                                         "the lens centres; frame top following the brow line"}
    # pupils vs lens centres (horizontal, physical mm; + = pupil temporal of the lens centre)
    for side, iris, name in ((-1, 468, "right"), (1, 473, "left")):
        pupil = H[iris]
        lc = model.to_head(np.array([side * model.lens_cx]), np.array([0.0]))[0]
        d = (pupil - lc) @ model.R_f[:, 0] * side * metric
        out[f"pupil_offset_{name}_mm"] = round(float(d), 1)
        dv = (pupil - lc) @ model.R_f[:, 1] * metric
        out[f"pupil_height_{name}_mm"] = round(float(dv), 1)
    # frame top vs lower brow edge (positive: frame top below the brow edge)
    brow_low = np.mean([H[i][1] for i in (52, 53, 65, 282, 283, 295)])
    top_y = float(model.O[1] + model.vert_off + model.outer[:, 1].min() * model.u)
    gap = (top_y - brow_low) * metric
    out["frame_top_below_brow_mm"] = round(float(gap), 1)
    out["brow_line"] = ("frame top hides the brows" if gap < -2 else
                        "frame top follows the brow line" if gap <= 6 else "noticeable gap between frame top and brows")
    return out


def _fit_image(img: np.ndarray, ctx, model: FrameModel, fit: dict) -> np.ndarray:
    import cv2
    from PIL import Image, ImageDraw
    from .label import _font
    cam = ctx.camera
    H = ctx.head_points()
    out = img.copy()
    S = ctx.face_size
    lw = max(2, int(S / 250))
    y_eye = (H[33][1] + H[263][1]) / 2
    # face width line at the temples (90 % of silhouette width, centred)
    c = (H[127] + H[356]) / 2
    half = 0.45 * abs(H[127][0] - H[356][0])
    zline = model.O[2] + 5
    a, _ = cam.project(np.array([[c[0] - half, y_eye - 22, zline], [c[0] + half, y_eye - 22, zline]]))
    hl = model.frame_w_phys / 2 * model.u
    bpts, _ = cam.project(model.to_head(np.array([-hl, hl]), np.array([model.B / 2 * model.u + 6, model.B / 2 * model.u + 6])))
    for (p0, p1), colr in (((a[0], a[1]), (0, 200, 255)), ((bpts[0], bpts[1]), (255, 150, 0))):
        p0, p1 = tuple(int(round(v)) for v in p0), tuple(int(round(v)) for v in p1)
        cv2.line(out, p0, p1, colr, lw, cv2.LINE_AA)
        for q in (p0, p1):
            cv2.line(out, (q[0], q[1] - 3 * lw), (q[0], q[1] + 3 * lw), colr, lw, cv2.LINE_AA)
    # pupils and lens centres
    for side, iris in ((-1, 468), (1, 473)):
        lc = model.to_head(np.array([side * model.lens_cx]), np.array([0.0]))
        q, _ = cam.project(lc)
        q = tuple(int(round(v)) for v in q[0])
        cv2.drawMarker(out, q, (255, 150, 0), cv2.MARKER_CROSS, 6 * lw, lw, cv2.LINE_AA)
        pp = tuple(int(round(v)) for v in ctx.P[iris])
        cv2.circle(out, pp, 2 * lw, (0, 200, 255), lw, cv2.LINE_AA)
    im = Image.fromarray(out)
    d = ImageDraw.Draw(im)
    Wimg, Himg = out.shape[1], out.shape[0]
    fs = max(11, int(min(Wimg, Himg) / 48))
    f = _font(fs)
    txt = [f"blue: face width at the temples ~{fit['face_width_at_temples_mm']:.0f} mm",
           f"orange: frame width ~{fit['frame_width_mm']:.0f} mm ({fit['width_ratio'] * 100:.0f} %)",
           fit["width_verdict_text"].split(" (")[0], f"brows: {fit['brow_line']}",
           "sizes assume an average face (+/-6 %)"]
    lh = int(fs * 1.35)
    x, y = int(0.02 * Wimg), int(0.02 * Himg)
    d.rectangle([x - 4, y - 4, x + int(0.62 * Wimg), y + lh * len(txt) + 4], fill=(0, 0, 0))
    for t in txt:
        d.text((x, y), t, font=f, fill=(255, 255, 255))
        y += lh
    return np.asarray(im)


def availability() -> dict:
    return {"available": True, "styles": list(STYLES), "frame_colours": list(FRAME_COLOURS),
            "lens_tints": list(TINTS)}
