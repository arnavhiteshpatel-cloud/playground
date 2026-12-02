"""Facial hair: procedural stubble / beard / moustache growth in landmark templates, and a clean-shaven preview.

Synthesis (styles light_stubble, heavy_stubble, short_beard, full_beard, moustache, goatee, sideburns)
-----------------------------------------------------------------------------------------------------
* Templates from the 478 landmarks (subject's right side defined, left side via the mesh symmetry permutation):
  cheek line interpolated between a low (jaw-hugging), natural and high (under the cheekbone) polyline by
  ``cheek_line``; moustache between the nostril base and the upper vermilion; chin/goatee below the lower lip;
  sideburns inside the face contour in front of the ear; neckline = jaw contour pushed down the neck by
  ``neckline`` (deepest under the chin). Lips, mouth, nose and eyes are hard-excluded; roots grow only on skin.
* Roots: jittered grid at the regional density (hairs/cm^2 in mm via the eye-spacing scale), thinned by soft
  template edges (cheek line / neckline fades) and seeded low-frequency patchiness.
* Strands: quadratic curves from each root along a landmark-anchored growth-direction field (moustache down-and-
  out, cheeks down-and-forward, jaw/chin down), length = ``length_mm`` x random factor, small random bend; drawn
  anti-aliased at 3x supersampling in groups with different brightness/opacity and composited 'over' the skin.
* Colour: from the subject's own eyebrow hair (darkest brow pixels), optional ``color_hex`` / ``grey_fraction``;
  shading follows the skin's low-frequency illumination so lighting direction and skin tone are respected; short
  styles add the sub-surface 'shadow' tint of hair under the skin.
* Longer styles extend slightly past the jaw silhouette (strands start inside the template and grow out of it).
Clean-shaven (``style="clean_shaven"``): see ``shave()`` - stubble-level hair is removed by a local
skin-reconstruction filter (works offline everywhere); long beards need the optional LaMa inpainting model and
otherwise return a clear "not available" error.
"""
from __future__ import annotations

import numpy as np

from .colour import linear_to_srgb, luminance, smoothstep, srgb_to_linear, to_u8
from .errors import FeatureUnavailableError, SimulationParamError
from .params import Param, parse_hex

STYLES = {
    #                length mm, density (hairs/cm^2 visual), parts
    "light_stubble": dict(length=0.6, density=60, parts=("cheeks", "moustache", "chin", "neck"), shadow=0.30,
                          opacity=(0.30, 0.6)),
    "heavy_stubble": dict(length=2.2, density=80, parts=("cheeks", "moustache", "chin", "neck"), shadow=0.24),
    "short_beard": dict(length=6.0, density=150, parts=("cheeks", "moustache", "chin", "neck"), shadow=0.15),
    "full_beard": dict(length=12.0, density=170, parts=("cheeks", "moustache", "chin", "neck"), shadow=0.12),
    "moustache": dict(length=6.0, density=160, parts=("moustache",), shadow=0.12),
    "goatee": dict(length=5.0, density=150, parts=("moustache", "chin", "connect"), shadow=0.14),
    "sideburns": dict(length=5.0, density=140, parts=("sideburns",), shadow=0.12),
}

SPECS = (
    Param("style", "enum", "heavy_stubble", choices=tuple(STYLES) + ("clean_shaven",),
          choice_aliases={"stubble": "heavy_stubble", "beard": "short_beard", "shaved": "clean_shaven",
                          "clean": "clean_shaven", "mustache": "moustache", "circle_beard": "goatee"}),
    Param("length_mm", "float", None, 0.2, 20.0, nullable=True, help="Hair length (style default if omitted)."),
    Param("density", "float", 1.0, 0.2, 1.6, help="Multiplier of the style's hair density."),
    Param("patchiness", "float", 0.25, 0.0, 1.0, help="Low-frequency unevenness of growth."),
    Param("cheek_line", "float", 0.5, 0.0, 1.0, help="0 low (jaw-hugging) - 0.5 natural - 1 high."),
    Param("neckline", "float", 0.5, 0.0, 1.0, help="0 at the jaw line - 1 deep (about 2 finger-widths lower)."),
    Param("include_sideburns", "bool", True, help="Connect the beard to the sideburns."),
    Param("color_hex", "color", None, aliases=("colour_hex", "color", "colour"), nullable=True,
          help="Hair colour; default: estimated from the eyebrows."),
    Param("grey_fraction", "float", 0.0, 0.0, 1.0, help="Fraction of grey/white hairs."),
    Param("experimental_lama", "bool", False,
          help="clean_shaven only: allow the optional LaMa inpainting for full beards (fails the quality benchmark; "
               "off by default)."),
)

# --- landmark polylines (subject's right side; mirrored with SYMMETRY_PERM)
CHEEK_LOW = [234, 93, 132, 58, 172, 136, 214, 212, 57]
CHEEK_NAT = [234, 93, 137, 177, 187, 207, 216, 186, 92]
CHEEK_HIGH = [234, 227, 137, 123, 147, 187, 205, 206, 165]
MOUSTACHE_TOP = [92, 165, 167, 164]                 # right half, to the midline
UPPER_VERMILION = [57, 61, 185, 40, 39, 37, 0]
LOWER_VERMILION = [57, 61, 146, 91, 181, 84, 17]
JAW = [234, 93, 132, 58, 172, 136, 150, 149, 176, 148, 152]
CHIN_SIDE = [57, 43, 106, 182, 194, 32, 140, 176, 148, 152]


MAX_LENGTH_MM = 8.0


def _sym(idx):
    from ..detect.topology import SYMMETRY_PERM
    return [int(SYMMETRY_PERM[i]) for i in idx]


def _resample(P: np.ndarray, n: int) -> np.ndarray:
    d = np.r_[0, np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))]
    t = np.linspace(0, d[-1], n)
    return np.column_stack([np.interp(t, d, P[:, 0]), np.interp(t, d, P[:, 1])])


def cheek_line(P: np.ndarray, t: float, right: bool = True, n: int = 32) -> np.ndarray:
    lines = [CHEEK_LOW, CHEEK_NAT, CHEEK_HIGH]
    if not right:
        lines = [_sym(l) for l in lines]
    L = [_resample(P[l], n) for l in lines]
    if t <= 0.5:
        w = t / 0.5
        return L[0] * (1 - w) + L[1] * w
    w = (t - 0.5) / 0.5
    return L[1] * (1 - w) + L[2] * w


def _fill(shape, polys, ss: float = 1.0) -> np.ndarray:
    import cv2
    m = np.zeros(shape, np.uint8)
    for p in polys:
        cv2.fillPoly(m, [np.round(np.asarray(p) * 4 * ss).astype(np.int32)], 255, lineType=cv2.LINE_AA, shift=2)
    return m.astype(np.float32) / 255.0


class Templates:
    """Template masks (soft, box coordinates) and helper geometry for one face."""

    def __init__(self, ctx, box, p: dict, parts: tuple):
        import cv2
        x0, y0, x1, y1 = box
        self.shape = (y1 - y0, x1 - x0)
        P = ctx.P - np.array([x0, y0])
        self.P = P
        self.mm = ctx.iod / 63.0                                    # px per mm (eye-spacing scale)
        up = ctx.up_vector()
        self.down = -up
        self.right = np.array([up[1], -up[0]]) * -1.0               # image-right perpendicular to down
        if np.dot(self.right, P[454] - P[234]) < 0:
            self.right = -self.right
        face_h = float(np.linalg.norm(P[10] - P[152]))
        self.face_h = face_h
        mid_x = (P[1] + P[152]) / 2
        self.mid = mid_x
        m = np.zeros(self.shape, np.float32)
        hard = np.zeros(self.shape, np.float32)
        # ---- moustache
        if "moustache" in parts or "cheeks" in parts:
            top = np.vstack([P[MOUSTACHE_TOP], P[_sym(MOUSTACHE_TOP)][::-1][1:]])
            bot = np.vstack([P[UPPER_VERMILION], P[_sym(UPPER_VERMILION)][::-1][1:]])
            must = np.vstack([top, bot[::-1]])
            mm_ = _fill(self.shape, [must])
            m = np.maximum(m, mm_)
            self.moustache = mm_
        else:
            self.moustache = np.zeros(self.shape, np.float32)
        # ---- chin / goatee
        if "chin" in parts or "connect" in parts:
            lv = np.vstack([P[LOWER_VERMILION], P[_sym(LOWER_VERMILION)][::-1][1:]])
            side_r = P[CHIN_SIDE]
            side_l = P[_sym(CHIN_SIDE)]
            chin = np.vstack([lv, side_l[1:], side_r[::-1][1:-1]])
            m = np.maximum(m, _fill(self.shape, [chin]))
        if "connect" in parts:   # connectors around the mouth corners (circle beard)
            for idx in ([92, 186, 57, 43, 106, 182, 212, 216], _sym([92, 186, 57, 43, 106, 182, 212, 216])):
                m = np.maximum(m, _fill(self.shape, [cv2.convexHull(P[idx].astype(np.float32))[:, 0]]))
        # ---- cheeks + jaw + neck
        if "cheeks" in parts:
            cr = cheek_line(P, p["cheek_line"], True)
            cl = cheek_line(P, p["cheek_line"], False)
            jaw_r, jaw_l = P[JAW], P[_sym(JAW)]
            # neckline: jaw contour pushed down the neck, deepest under the chin
            depth = (0.03 + 0.17 * p["neckline"]) * face_h
            jr = _resample(jaw_r, 24)
            jl = _resample(jaw_l, 24)
            w = np.sin(np.linspace(0, np.pi / 2, 24)) ** 1.5
            nr = jr + self.down[None] * (depth * w)[:, None]
            nl = jl + self.down[None] * (depth * w)[:, None]
            region = np.vstack([cr, cl[::-1], nl, nr[::-1]])
            beard = _fill(self.shape, [region])
            # soft edges (~4 mm transition) along the cheek line and the neckline
            beard = cv2.GaussianBlur(beard, (0, 0), 2.2 * self.mm)
            yaw = ctx.yaw_deg()
            if abs(yaw) > 12:
                # far side turned away: its upper cheek / sideburn junction is hidden behind the cheek, but the 2D
                # landmark polygon would put it next to the eye -> drop the far side above the nose-tip level
                yy, xx = np.mgrid[0:self.shape[0], 0:self.shape[1]].astype(np.float32)
                rel = np.stack([xx - P[1][0], yy - P[1][1]], -1)
                lat = rel @ self.right
                hgt = rel @ (-self.down)
                far = (lat > 0) if yaw > 0 else (lat < 0)
                img_right_is_subject_left = np.dot(self.right, P[454] - P[234]) > 0
                if not img_right_is_subject_left:
                    far = ~far
                cut = far & (hgt > -0.02 * face_h)
                beard = beard * (1 - cv2.GaussianBlur(cut.astype(np.float32), (0, 0), 2.0 * self.mm))
            m = np.maximum(m, beard)
            self.neck_soft = _fill(self.shape, [np.vstack([jr, jl[::-1]])])
        if "sideburns" in parts or ("cheeks" in parts and p["include_sideburns"]):
            yaw = ctx.yaw_deg()
            sides = [[127, 234, 93], [356, 454, 323]]
            if yaw > 12:          # subject's left side turned away: its sideburn is hidden behind the cheek
                sides = sides[:1]
            elif yaw < -12:
                sides = sides[1:]
            for idx in sides:
                outer = P[idx]
                c = P[1]
                dirc = (c - outer) / np.linalg.norm(c - outer, axis=1, keepdims=True)
                wid = np.array([4.0, 8.0, 9.0])[:, None] * self.mm      # tapering towards the temple
                inner = outer + dirc * wid
                top = 0.5 * (outer[0] + outer[1])
                poly = np.vstack([top, outer[1:], inner[1:][::-1]])
                sb = cv2.GaussianBlur(_fill(self.shape, [poly]), (0, 0), 2.0 * self.mm)
                m = np.maximum(m, sb * 0.9)
        # ---- exclusions: lips + mouth, nose, nostrils, eyes (dilated ~1 mm)
        from ..segment.regions import REGION_POLYGONS, NOSTRIL_ZONE
        ex = [P[REGION_POLYGONS[k]] for k in ("lips", "mouth_aperture", "nose", "eye_r", "eye_l")]
        ex.append(cv2.convexHull(P[NOSTRIL_ZONE].astype(np.float32))[:, 0])
        hard = _fill(self.shape, ex)
        k = int(2 * round(1.0 * self.mm) + 1)
        hard = cv2.dilate(hard, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)))
        self.exclude = hard
        self.mask = np.clip(m, 0, 1) * (1 - hard)

    def direction(self, pts: np.ndarray) -> np.ndarray:
        """Unit growth direction at root points (image coords, box space)."""
        P = self.P
        d, r = self.down, self.right
        side = np.sign((pts - self.mid) @ r)
        def rot(ang_deg, s):
            a = np.radians(ang_deg) * s
            return np.cos(a)[:, None] * d[None] + np.sin(a)[:, None] * r[None]
        anchors = [  # (landmark, angle outward(+)/inward(-) in degrees, sigma (face_h fraction))
            (P[164], 38, 0.06), (P[92], 30, 0.06), (P[_sym([92])[0]], 30, 0.06),
            (P[187], -14, 0.12), (P[_sym([187])[0]], -14, 0.12),
            (P[136], 8, 0.1), (P[_sym([136])[0]], 8, 0.1),
            (P[234], -5, 0.1), (P[454], -5, 0.1),
            (P[18], 0, 0.08), (P[152], 0, 0.1),
        ]
        acc = np.zeros((len(pts), 2))
        wsum = np.zeros(len(pts))
        for c, ang, sg in anchors:
            dist2 = ((pts - c) ** 2).sum(1)
            w = np.exp(-dist2 / (2 * (sg * self.face_h) ** 2)) + 1e-6
            acc += w[:, None] * rot(np.full(len(pts), ang), side)
            wsum += w
        v = acc / wsum[:, None]
        return v / (np.linalg.norm(v, axis=1, keepdims=True) + 1e-9)


def _brow_hair_colour(ctx) -> np.ndarray:
    """Linear RGB of the subject's hair estimated from the darkest eyebrow pixels."""
    import cv2
    from ..segment.regions import REGION_POLYGONS
    lin = srgb_to_linear(np.asarray(ctx.rgb))
    m = np.zeros((ctx.H, ctx.W), np.uint8)
    for k in ("brow_r", "brow_l"):
        cv2.fillPoly(m, [np.round(ctx.P[REGION_POLYGONS[k]]).astype(np.int32)], 1)
    v = lin[m > 0]
    if len(v) < 30:
        return srgb_to_linear(np.array([45, 33, 25], np.uint8))
    y = luminance(v)
    sel = v[y <= np.quantile(y, 0.2)]
    col = np.median(sel, 0)
    # brow pixels mix hair with skin: the darkest fifth is close to the hair colour; darken slightly, keep chroma
    col = np.clip(col * 0.85, 0.002, 1.0).astype(np.float32)
    # brow pixels are mixed with skin, which makes light hair look too saturated/orange: reduce chroma
    from .colour import linear_to_oklab, oklab_to_linear
    lab = linear_to_oklab(col[None, None])[0, 0]
    k = 0.75 if lab[0] < 0.35 else 0.5
    lab[1:] *= k
    return np.clip(oklab_to_linear(lab[None, None])[0, 0], 0.002, 1.0).astype(np.float32)


def run(ctx, p: dict) -> dict:
    if p["style"] == "clean_shaven":
        return shave(ctx, p)
    import cv2
    st = STYLES[p["style"]]
    warnings, notes = [], []
    issues = ctx.quality_issue_ids()
    if any(i in ("occlusion.beard", "occlusion.moustache") for i in issues):
        warnings.append("Existing facial hair was detected; new hair is drawn on top of it. Try 'clean_shaven' to "
                        "preview the face without it.")
    length = p["length_mm"] if p["length_mm"] is not None else st["length"]
    if p["style"] == "full_beard" or length > MAX_LENGTH_MM:
        raise FeatureUnavailableError(
            f"Long/full beard simulation is not available: beyond ~{MAX_LENGTH_MM:.0f} mm the procedural strands "
            "cannot reproduce beard volume and silhouette realistically (benchmark: research/simulation/"
            "BENCHMARK.md). Use short_beard (up to 8 mm).", code="feature_not_realistic")
    fx0, fy0, fx1, fy1, S = ctx.face_box()
    pad = (0.06 * S + 1.6 * length * ctx.iod / 63.0)
    box = (int(max(0, fx0 - pad)), int(max(0, fy0 + 0.25 * S)), int(min(ctx.W, fx1 + pad)),
           int(min(ctx.H, fy1 + 0.25 * S + pad)))
    x0, y0, x1, y1 = box
    T = Templates(ctx, box, p, st["parts"])
    mm = T.mm
    rng = ctx.rng("facial_hair:" + p["style"], p.get("seed", 0))
    # skin support (roots only on skin / existing facial hair)
    skin = np.maximum(ctx.mask("face_skin", box), ctx.mask("body_skin", box))
    try:
        skin = np.maximum(skin, ctx.mask("hair_segmenter", box) * T.mask)
    except KeyError:
        pass
    support = T.mask * smoothstep(0.3, 0.7, skin)
    # patchiness: low-frequency noise
    h, w = support.shape
    nz = cv2.GaussianBlur(rng.standard_normal((h, w)).astype(np.float32), (0, 0), 6 * mm)
    nz /= nz.std() + 1e-6
    patch = np.clip(1.0 + 0.55 * p["patchiness"] * nz, 0.15, 1.4)
    dens = support * patch
    # moustache / chin denser, sparser towards the cheek line
    dens *= 1.0 + 0.25 * T.moustache
    # ---- roots: jittered grid
    per_mm2 = st["density"] * p["density"] / 100.0                # hairs per mm^2
    spacing = 1.0 / np.sqrt(per_mm2) * mm                          # px
    gx = np.arange(0, w, spacing)
    gy = np.arange(0, h, spacing)
    X, Y = np.meshgrid(gx, gy)
    pts = np.column_stack([X.ravel(), Y.ravel()]) + rng.uniform(-0.5, 0.5, (X.size, 2)) * spacing
    pts = pts[(pts[:, 0] >= 0) & (pts[:, 0] < w - 1) & (pts[:, 1] >= 0) & (pts[:, 1] < h - 1)]
    dv = dens[pts[:, 1].astype(int), pts[:, 0].astype(int)]
    keep = rng.uniform(0, 1, len(pts)) < np.clip(dv, 0, 1)
    pts = pts[keep]
    n = len(pts)
    if n < 20:
        raise SimulationParamError("facial_hair: the beard template does not cover visible skin in this photo "
                                   "(face too turned or lower face hidden)", kind="facial_hair", param="style")
    # ---- strands
    dirs = T.direction(pts)
    # shorter hair high on the cheeks / sideburns, longest at the chin
    hgt = ((pts - T.P[152]) @ (-T.down)) / T.face_h
    L = length * mm * rng.uniform(0.55, 1.25, n) * np.clip(1.15 - 0.9 * np.clip(hgt - 0.1, 0, 0.6), 0.55, 1.15)
    if length < 1.2:
        L = np.maximum(L, 0.9 * mm * rng.uniform(0.5, 1.0, n))     # stubble: visible dots/dashes ~0.5-1 mm
    # jitter of direction
    ang = rng.normal(0, 0.28 if length > 3 else 0.45, n)
    c, s = np.cos(ang), np.sin(ang)
    dirs = np.column_stack([dirs[:, 0] * c - dirs[:, 1] * s, dirs[:, 0] * s + dirs[:, 1] * c])
    perp = np.column_stack([-dirs[:, 1], dirs[:, 0]])
    bend = rng.normal(0, 0.12, n) * L
    ss = 3
    p0 = pts
    p1 = pts + dirs * (L / 2)[:, None] + perp * (bend * 0.6)[:, None]
    p2 = pts + dirs * L[:, None] + perp * bend[:, None]
    # ---- colours
    hair = parse_hex(p["color_hex"]) if p["color_hex"] else None
    hair_lin = srgb_to_linear(np.array(hair, np.uint8)) if hair else _brow_hair_colour(ctx)
    lin = srgb_to_linear(np.asarray(ctx.rgb[y0:y1, x0:x1]))
    Ylum = luminance(lin)
    sk = support > 0.2
    y_ref = float(np.median(Ylum[sk])) if sk.sum() > 50 else float(np.median(Ylum))
    illum = np.clip((cv2.GaussianBlur(Ylum, (0, 0), 4 * mm) / max(y_ref, 1e-4)) ** 0.85, 0.35, 1.6)
    # ---- draw groups
    G = 6
    grp = rng.integers(0, G, n)
    width_px = max(1, int(round((0.09 if length < 3 else 0.13) * mm * ss)))
    out = lin.copy()
    # sub-surface shadow of hair under the skin (strongest for short styles)
    shadow_tint = np.clip(hair_lin / max(float(luminance(hair_lin[None, None])[0, 0]), 1e-4) * 0.2, 0, 1)
    sh_amt = st["shadow"] * min(1.0, p["density"]) * cv2.GaussianBlur(support, (0, 0), 1.0 * mm)
    tint = 0.55 * np.ones(3) + 0.45 * np.array([0.85, 0.9, 1.05]) * shadow_tint / max(shadow_tint.mean(), 1e-4) * 0.5
    out = out * (1 - sh_amt[..., None] * (1 - tint[None, None]))
    # unresolved 'mass' of many fine hairs for longer styles: hair-coloured layer modulated by illumination
    mass_amt = float(np.clip((length - 2.0) / 8.0, 0.0, 0.38)) * min(1.0, p["density"])
    clump = cv2.GaussianBlur(rng.standard_normal((h, w)).astype(np.float32), (0, 0), 3.0 * mm)
    clump = 0.45 * clump / (clump.std() + 1e-6)
    if mass_amt > 0:
        mass = mass_amt * cv2.GaussianBlur(support * patch, (0, 0), 1.2 * mm) * np.clip(1 + 0.35 * clump, 0.4, 1.5)
        mass = np.clip(mass, 0, 0.6)
        mass_col = hair_lin[None, None] * (illum * (1.1 + 0.2 * clump))[..., None]
        out = out * (1 - mass[..., None]) + mass_col * mass[..., None]
    else:
        mass = np.zeros_like(support)
    grey_frac = p["grey_fraction"]
    is_grey = rng.uniform(0, 1, n) < grey_frac
    total_cov = np.zeros((h, w), np.float32)
    for g in range(G):
        for greyflag in (False, True):
            sel = (grp == g) & (is_grey == greyflag)
            if not sel.any():
                continue
            canvas = np.zeros((h * ss, w * ss), np.uint8)
            curves = []
            for a, b, cc in zip(p0[sel], p1[sel], p2[sel]):
                t = np.array([0.0, 0.5, 1.0])[:, None]
                q = (1 - t) ** 2 * a + 2 * (1 - t) * t * b + t ** 2 * cc
                curves.append(np.round((q * ss + ss / 2 - 0.5) * 16).astype(np.int32))
            import cv2 as _cv
            _cv.polylines(canvas, curves, False, 255, width_px, _cv.LINE_AA, shift=4)
            cov = cv2.resize(canvas.astype(np.float32) / 255.0, (w, h), interpolation=cv2.INTER_AREA)
            o_lo, o_hi = st.get("opacity", (0.55, 0.95))
            opa = o_lo + (o_hi - o_lo) * (g / (G - 1))
            bright = 0.6 + 0.9 * ((g * 7) % G) / (G - 1)
            base = np.array([0.30, 0.30, 0.29]) if greyflag else hair_lin
            bb = min(bright, 1.1) if greyflag else bright
            col = base[None, None] * (illum ** 1.3 * bb * np.clip(1 + 0.25 * clump, 0.5, 1.6))[..., None]
            a = np.clip(cov * opa, 0, 1)[..., None]
            out = out * (1 - a) + col * a
            total_cov = 1 - (1 - total_cov) * (1 - a[..., 0])
    # hard exclusions (lips, nose, eyes) and composite
    excl = T.exclude
    final_a = np.clip(np.maximum(np.maximum(total_cov, mass), (sh_amt > 0.003) * 1.0) * (1 - excl), 0, 1)
    lin0 = srgb_to_linear(np.asarray(ctx.rgb[y0:y1, x0:x1]))
    res_lin = lin0 + (out - lin0) * (1 - excl)[..., None]
    res = to_u8(linear_to_srgb(np.clip(res_lin, 0, 1)))
    orig = np.asarray(ctx.rgb[y0:y1, x0:x1])
    edit = (final_a > 0.002)
    res[~edit] = orig[~edit]
    img = np.array(ctx.rgb)
    img[y0:y1, x0:x1] = res
    mask = np.zeros((ctx.H, ctx.W), np.float32)
    mask[y0:y1, x0:x1] = final_a * edit
    notes.append(f"Procedural {p['style'].replace('_', ' ')} (~{length:.1f} mm). Hair colour "
                 f"{'as chosen' if hair else 'estimated from the eyebrows'}; individual growth patterns, "
                 "density and colour differ in reality.")
    return {"image": img, "edit_mask": mask, "notes": notes, "warnings": warnings,
            "diagnostics": {"strands": int(n), "length_mm": length, "px_per_mm": mm,
                            "hair_colour_srgb": [int(v) for v in to_u8(linear_to_srgb(hair_lin))]}}


# ------------------------------------------------------------------------------------------------ clean shaven
def facial_hair_mask(ctx, box) -> tuple[np.ndarray, dict]:
    """Soft mask of existing facial hair (box coords): hair-segmenter response in the beard zone + darkness/
    texture relative to the cheek skin above the beard."""
    import cv2
    from .hair_colour import facial_hair_zone
    x0, y0, x1, y1 = box
    zone = facial_hair_zone(ctx, box)
    try:
        hs = ctx.mask("hair_segmenter", box)
    except KeyError:
        hs = np.zeros(zone.shape, np.float32)
    lin = srgb_to_linear(np.asarray(ctx.rgb[y0:y1, x0:x1]))
    Y = luminance(lin)
    from ..segment.regions import REGION_POLYGONS
    P = ctx.P - np.array([x0, y0])
    ref = _fill(zone.shape, [P[REGION_POLYGONS[k]] for k in ("cheek_r", "cheek_l")])
    ref = ref * (ctx.mask("face_skin", box) > 0.5)
    if ref.sum() < 50:
        ref = (ctx.mask("face_skin", box) > 0.5) * (1 - zone)
    yref = float(np.median(Y[ref > 0.5])) if (ref > 0.5).sum() > 20 else float(np.median(Y))
    mm = ctx.iod / 63.0
    Ylo = cv2.GaussianBlur(Y, (0, 0), 1.5 * mm)
    dark = smoothstep(0.08, 0.35, 1.0 - Ylo / max(yref, 1e-4))
    tex = cv2.GaussianBlur(np.abs(Y - cv2.GaussianBlur(Y, (0, 0), 1.0 * mm)), (0, 0), 2 * mm) / max(yref, 1e-4)
    texm = smoothstep(0.02, 0.06, tex)
    m = zone * np.maximum(hs, 0.6 * dark * texm + 0.4 * dark)
    m = cv2.GaussianBlur(m, (0, 0), 1.0 * mm)
    return np.clip(m, 0, 1), {"hair_segmenter_mean": float((hs * zone).sum() / max(zone.sum(), 1)),
                              "coverage_rel_zone": float(m.sum() / max(zone.sum(), 1))}


def shave(ctx, p: dict) -> dict:
    """Clean-shaven preview. Stubble (short hair) is removed with a local skin-reconstruction filter; anything
    longer needs the optional LaMa inpainting backend (``aesthetica.simulate.inpaint``)."""
    import cv2
    from .inpaint import lama_available, inpaint as lama_inpaint
    fx0, fy0, fx1, fy1, S = ctx.face_box()
    box = (int(max(0, fx0 - 0.1 * S)), int(max(0, fy0 + 0.3 * S)), int(min(ctx.W, fx1 + 0.1 * S)),
           int(min(ctx.H, fy1 + 0.35 * S)))
    x0, y0, x1, y1 = box
    m, diag = facial_hair_mask(ctx, box)
    mm = ctx.iod / 63.0
    warnings, notes = [], []
    # how 'long' is the hair? beards change the silhouette / are segmented by the hair model
    long_hair = diag["hair_segmenter_mean"] > 0.25
    diag["classified_as"] = "beard" if long_hair else "stubble_or_none"
    if diag["coverage_rel_zone"] < 0.03:
        warnings.append("Little or no facial hair was detected; the preview is nearly unchanged.")
    orig = np.asarray(ctx.rgb[y0:y1, x0:x1])
    if long_hair and not p.get("experimental_lama"):
        raise FeatureUnavailableError(
            "Clean-shaven preview for a beard is not available: removing a beard means inventing the chin, jaw and "
            "skin underneath, and the local inpainting tested (LaMa) re-synthesises beard texture instead "
            "(benchmark: research/simulation/BENCHMARK.md). Stubble-length hair can be previewed.",
            code="feature_not_realistic")
    if long_hair:
        if not lama_available():
            raise FeatureUnavailableError(
                "Clean-shaven preview for a full beard is not available: it needs the optional LaMa inpainting "
                "model (~208 MB, Apache-2.0 code; weights trained on Places2, research-use dataset terms), which "
                "is not installed. Stubble-length hair can be previewed without it.",
                details={"model": "lama_fp32.onnx", "install": "optional download, see research/simulation/"})
        hard = (m > 0.25).astype(np.uint8)
        k = int(2 * round(2.5 * mm) + 1)
        hard = cv2.dilate(hard, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)))
        from ..segment.regions import REGION_POLYGONS
        P = ctx.P - np.array([x0, y0])
        lips = _fill(hard.shape, [P[REGION_POLYGONS["lips"]]]) > 0.5
        hard[lips] = 0
        res, info = lama_inpaint(orig, hard.astype(bool), ctx.rng("lama", 0), grain_ref=(m < 0.1))
        alpha = cv2.GaussianBlur(hard.astype(np.float32), (0, 0), 1.0 * mm)
        notes.append("Beard removed by LaMa inpainting (optional model): the skin and jawline underneath are "
                     "invented by the model, not known - treat the result as a rough impression.")
        diag.update(info)
    else:
        from ..segment.regions import REGION_POLYGONS, NOSTRIL_ZONE
        P = ctx.P - np.array([x0, y0])
        ex = _fill(m.shape, [P[REGION_POLYGONS[k]] for k in ("lips", "mouth_aperture", "nose")]
                   + [cv2.convexHull(P[NOSTRIL_ZONE].astype(np.float32))[:, 0]])
        k = int(2 * round(1.2 * mm) + 1)
        ex = cv2.dilate(ex, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)))
        skin = ctx.mask("face_skin", box) > 0.5
        clean = skin & (m < 0.08) & (ex < 0.5)
        res, alpha = _destubble(orig, m * (1 - ex), mm, clean)
        skin_all = np.maximum(ctx.mask("face_skin", box), ctx.mask("body_skin", box))
        alpha = alpha * (1 - ex) * smoothstep(0.3, 0.7, skin_all)
        notes.append("Stubble removed with a local skin-reconstruction filter (dark hair dots suppressed, shaving "
                     "shadow matched to the surrounding skin).")
    out = orig.astype(np.float32) + (res.astype(np.float32) - orig) * alpha[..., None]
    out = np.clip(np.rint(out), 0, 255).astype(np.uint8)
    out[alpha <= 0.002] = orig[alpha <= 0.002]
    img = np.array(ctx.rgb)
    img[y0:y1, x0:x1] = out
    mask = np.zeros((ctx.H, ctx.W), np.float32)
    mask[y0:y1, x0:x1] = alpha * (alpha > 0.002)
    return {"image": img, "edit_mask": mask, "notes": notes, "warnings": warnings, "diagnostics": diag}


def _destubble(rgb: np.ndarray, m: np.ndarray, mm: float, clean: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Remove stubble with frequency separation.

    1. fine scale: grey-level closing (radius ~0.8 mm) removes dark hair dots/dashes;
    2. coarse scale (> ~8 mm): the shaving shadow is replaced by the surrounding clean skin level, extrapolated
       into the zone by normalised convolution (so face shading at 2-8 mm, e.g. jaw/chin shadows, is kept);
    3. fine skin grain re-synthesised with the clean skin's high-pass statistics.
    ``clean`` = mask of clean skin used as reference."""
    import cv2
    lin = srgb_to_linear(rgb)
    r = max(1, int(round(0.8 * mm)))
    ker = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1, 2 * r + 1))
    closed = np.stack([cv2.morphologyEx(lin[..., c], cv2.MORPH_CLOSE, ker) for c in range(3)], -1)
    closed = cv2.GaussianBlur(closed, (0, 0), 0.35 * mm)
    sig = 8.0 * mm
    w = clean.astype(np.float32)
    num = cv2.GaussianBlur(lin * w[..., None], (0, 0), sig)
    den = cv2.GaussianBlur(w, (0, 0), sig)[..., None]
    num2 = cv2.GaussianBlur(lin * w[..., None], (0, 0), 3 * sig)
    den2 = cv2.GaussianBlur(w, (0, 0), 3 * sig)[..., None]
    target = np.where(den > 0.03, num / np.maximum(den, 1e-6), num2 / np.maximum(den2, 1e-6))
    cur = cv2.GaussianBlur(closed, (0, 0), sig)
    ratio = np.clip(target / np.maximum(cur, 1e-4), 0.75, 1.5)
    fixed = closed * ratio
    # grain matched to the clean skin
    hp = lin - cv2.GaussianBlur(lin, (0, 0), 0.6 * mm)
    sd = hp[clean > 0].std(0) if (clean > 0).sum() > 100 else np.full(3, 0.004)
    g = np.random.default_rng(1234).standard_normal(lin.shape[:2]).astype(np.float32)
    g = cv2.GaussianBlur(g, (0, 0), 0.5)
    g /= g.std() + 1e-6
    fixed = fixed + g[..., None] * sd[None, None] * 0.6
    res = to_u8(linear_to_srgb(np.clip(fixed, 0, 1)))
    alpha = np.clip(cv2.GaussianBlur(np.clip(m * 1.5, 0, 1), (0, 0), 2.0 * mm), 0, 1)
    return res, alpha


def availability() -> dict:
    from .inpaint import availability as lama
    return {"styles_available": [s for s in STYLES if s != "full_beard"] + ["clean_shaven (stubble only)"],
            "not_available": {"full_beard": "fails the realism benchmark (beard volume/silhouette)",
                              "clean_shaven for beards": "fails the realism benchmark (LaMa re-synthesises beard)"},
            "max_length_mm": MAX_LENGTH_MM, **lama()}
