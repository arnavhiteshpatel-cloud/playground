"""2D degradation module (Team 16 validation harness).

apply_chain(rgb, ops, ctx) applies a list of degradation ops to an RGB uint8 image and keeps the ground truth in
sync: ctx["uv"] (478,2 GT landmarks, corner-convention px) is mapped through every geometric op (resize, crop),
occluders add to ctx["occ"] (HxW bool, True = pixel covered by a synthetic occluder), ctx["mask"] (head mask) is
transformed alongside. Use finalize_gt(ctx) to get GT 2D landmarks, in-frame and occluder-occlusion flags.

Ops (dicts with key "op"):
  resize        {scale | face_px (target outer-canthal distance in px) | max_side, interp: area|linear|cubic|nearest,
                 upsample_back: bool (resize back to the original size afterwards = soft low-res image)}
  jpeg          {q, subsampling: 420|444}             -> real JPEG encode/decode (libjpeg via OpenCV)
  webp          {q}
  gaussian_blur {sigma (px)}       motion_blur {length (px), angle (deg)}       defocus {radius (px)}
  noise         {sigma (8-bit units at mid-grey), chroma: 0..1, signal_dependent: bool}
  exposure      {ev}               gamma {g}         contrast {c (1=identity)}
  white_balance {kelvin}           -> image as if the camera were white-balanced for `kelvin` while the light was
                                      6504 K (cast); i.e. multiplies linear RGB by 1/kelvin_to_linear_srgb(kelvin)
  crop          {box: [x0,y0,x1,y1] px | relative: "chin_cut"|"forehead_cut"|"left_half"|"right_half"|"tight"|
                 "center", frac}  (partial face / re-framing; GT shifted, may leave the frame)
  hair_band     {cover (0..1 fraction of forehead height covered from the top), darkness, seed}
  hand          {where: "jaw"|"mouth"|"cheek_l"|"cheek_r"|"chin", size (x outer-canthal distance), seed}
  glasses       {thickness (x IOD), lens_tint (0..1 alpha), color}
  background    {kind: "clutter"|"gradient"|"dark"|"bright", seed}   (uses the head mask)
  screenshot    {display_width, ui_bars: bool}  -> downscale to a display width, add status/nav bars, PNG
  chain         {preset: "social_media"|"messenger_twice"|"screenshot_of_jpeg"}   (recompression chains)
  hflip         {}  mirror image; GT indices permuted with gt/mirror_perm.npy (see op_hflip)
"""
from __future__ import annotations

import math

import cv2
import numpy as np

from .colour import kelvin_to_linear_srgb
from .landmark_sets import NAMED, regions


# ------------------------------------------------------------------------------------------------ helpers

def srgb_to_lin(x):
    x = x.astype(np.float32) / 255.0
    return np.where(x <= 0.04045, x / 12.92, ((x + 0.055) / 1.055) ** 2.4)


def lin_to_srgb(x):
    x = np.clip(x, 0, 1)
    y = np.where(x <= 0.0031308, 12.92 * x, 1.055 * np.power(x, 1 / 2.4) - 0.055)
    return np.clip(y * 255 + 0.5, 0, 255).astype(np.uint8)


def _iod(ctx):
    uv = ctx["uv"]
    return float(np.linalg.norm(uv[NAMED["exocanthion_r"]] - uv[NAMED["exocanthion_l"]]))


def _iod_frontal(ctx):
    """pose-independent scale: frontal-equivalent outer-canthal distance in px (provided by caller) x scale so far"""
    return ctx.get("scale_px", _iod(ctx))


def _apply_affine_uv(ctx, A):
    uv = ctx["uv"]
    ctx["uv"] = uv @ A[:, :2].T + A[:, 2]
    ctx["A"] = A @ np.vstack([ctx["A"], [0, 0, 1]])
    if "scale_px" in ctx:
        ctx["scale_px"] *= math.sqrt(abs(np.linalg.det(A[:, :2])))


def _resize(img, size, interp):
    return cv2.resize(img, size, interpolation=interp)


INTERP = {"area": cv2.INTER_AREA, "linear": cv2.INTER_LINEAR, "cubic": cv2.INTER_CUBIC, "nearest": cv2.INTER_NEAREST}


# ------------------------------------------------------------------------------------------------ ops

def op_resize(img, ctx, p, rng):
    H, W = img.shape[:2]
    if "scale" in p:
        s = float(p["scale"])
    elif "face_px" in p:
        s = float(p["face_px"]) / _iod_frontal(ctx)
    elif "max_side" in p:
        s = float(p["max_side"]) / max(H, W)
    else:
        raise ValueError("resize needs scale|face_px|max_side")
    if p.get("no_upscale", True):
        s = min(s, 1.0) if "face_px" in p or "max_side" in p else s
    nW, nH = max(1, int(round(W * s))), max(1, int(round(H * s)))
    sx, sy = nW / W, nH / H
    interp = INTERP[p.get("interp", "area" if s < 1 else "cubic")]
    out = _resize(img, (nW, nH), interp)
    ctx["mask"] = _resize(ctx["mask"], (nW, nH), cv2.INTER_NEAREST)
    ctx["occ"] = _resize(ctx["occ"].astype(np.uint8), (nW, nH), cv2.INTER_NEAREST).astype(bool)
    _apply_affine_uv(ctx, np.array([[sx, 0, 0], [0, sy, 0]]))
    ctx.setdefault("log", []).append({"op": "resize", "scale": s, "size": [nW, nH]})
    if p.get("upsample_back"):
        out = _resize(out, (W, H), cv2.INTER_CUBIC)
        ctx["mask"] = _resize(ctx["mask"], (W, H), cv2.INTER_NEAREST)
        ctx["occ"] = _resize(ctx["occ"].astype(np.uint8), (W, H), cv2.INTER_NEAREST).astype(bool)
        _apply_affine_uv(ctx, np.array([[W / nW, 0, 0], [0, H / nH, 0]]))
    return out


def op_jpeg(img, ctx, p, rng):
    q = int(p.get("q", 75))
    params = [cv2.IMWRITE_JPEG_QUALITY, q]
    if p.get("subsampling") == 444 and hasattr(cv2, "IMWRITE_JPEG_SAMPLING_FACTOR"):
        params += [cv2.IMWRITE_JPEG_SAMPLING_FACTOR, cv2.IMWRITE_JPEG_SAMPLING_FACTOR_444]
    ok, buf = cv2.imencode(".jpg", cv2.cvtColor(img, cv2.COLOR_RGB2BGR), params)
    ctx["last_encoded"] = ("jpg", buf.tobytes())
    return cv2.cvtColor(cv2.imdecode(buf, cv2.IMREAD_COLOR), cv2.COLOR_BGR2RGB)


def op_webp(img, ctx, p, rng):
    ok, buf = cv2.imencode(".webp", cv2.cvtColor(img, cv2.COLOR_RGB2BGR), [cv2.IMWRITE_WEBP_QUALITY, int(p.get("q", 75))])
    ctx["last_encoded"] = ("webp", buf.tobytes())
    return cv2.cvtColor(cv2.imdecode(buf, cv2.IMREAD_COLOR), cv2.COLOR_BGR2RGB)


def op_gaussian_blur(img, ctx, p, rng):
    s = float(p["sigma"])
    return cv2.GaussianBlur(img, (0, 0), s) if s > 0 else img


def op_motion_blur(img, ctx, p, rng):
    L = max(1, int(round(float(p["length"]))))
    ang = math.radians(float(p.get("angle", 0)))
    k = np.zeros((L * 2 + 1, L * 2 + 1), np.float32)
    c = L
    for t in np.linspace(-L / 2, L / 2, 4 * L + 1):
        x, y = c + t * math.cos(ang), c - t * math.sin(ang)
        x0, y0 = int(math.floor(x)), int(math.floor(y)); fx, fy = x - x0, y - y0
        for dx, dy, w in ((0, 0, (1 - fx) * (1 - fy)), (1, 0, fx * (1 - fy)), (0, 1, (1 - fx) * fy), (1, 1, fx * fy)):
            if 0 <= y0 + dy < k.shape[0] and 0 <= x0 + dx < k.shape[1]:
                k[y0 + dy, x0 + dx] += w
    k /= k.sum()
    lin = srgb_to_lin(img)
    return lin_to_srgb(cv2.filter2D(lin, -1, k, borderType=cv2.BORDER_REFLECT))


def op_defocus(img, ctx, p, rng):
    r = float(p["radius"])
    if r <= 0:
        return img
    R = int(math.ceil(r))
    yy, xx = np.mgrid[-R:R + 1, -R:R + 1]
    k = np.clip(r + 0.5 - np.sqrt(xx ** 2 + yy ** 2), 0, 1).astype(np.float32)
    k /= k.sum()
    return lin_to_srgb(cv2.filter2D(srgb_to_lin(img), -1, k, borderType=cv2.BORDER_REFLECT))


def op_noise(img, ctx, p, rng):
    sigma = float(p.get("sigma", 5.0)) / 255.0
    lin = srgb_to_lin(img)
    if p.get("signal_dependent", True):
        # shot + read noise in linear space, calibrated so that the std at mid-grey (sRGB 128) ~= sigma (sRGB units)
        mid = 0.2158  # linear value of sRGB 128
        slope = 1.0 / (1.055 / 2.4 * mid ** (1 / 2.4 - 1))   # d(lin)/d(srgb) at mid-grey
        s_lin_mid = sigma * slope
        var = (s_lin_mid ** 2) * (0.8 * lin / mid + 0.2)
        n = rng.standard_normal(lin.shape).astype(np.float32) * np.sqrt(var)
    else:
        return np.clip(img.astype(np.float32) + rng.standard_normal(img.shape) * sigma * 255, 0, 255).astype(np.uint8)
    chroma = float(p.get("chroma", 0.5))
    lum = n.mean(axis=2, keepdims=True)
    n = lum + chroma * (n - lum)
    return lin_to_srgb(lin + n)


def op_exposure(img, ctx, p, rng):
    return lin_to_srgb(srgb_to_lin(img) * (2.0 ** float(p["ev"])))


def op_gamma(img, ctx, p, rng):
    g = float(p["g"])
    return np.clip(255.0 * (img.astype(np.float32) / 255.0) ** (1.0 / g) + 0.5, 0, 255).astype(np.uint8)


def op_contrast(img, ctx, p, rng):
    c = float(p["c"])
    x = img.astype(np.float32)
    return np.clip((x - 128) * c + 128 + 0.5, 0, 255).astype(np.uint8)


def op_white_balance(img, ctx, p, rng):
    g = 1.0 / np.asarray(kelvin_to_linear_srgb(float(p["kelvin"])), np.float32)
    g /= (0.2126 * g[0] + 0.7152 * g[1] + 0.0722 * g[2])
    return lin_to_srgb(srgb_to_lin(img) * g[None, None, :])


def _face_box(ctx):
    uv = ctx["uv"]
    oval = regions()["face_oval"]
    x0, y0 = uv[oval].min(0); x1, y1 = uv[oval].max(0)
    return x0, y0, x1, y1


def op_crop(img, ctx, p, rng):
    H, W = img.shape[:2]
    if "box" in p:
        x0, y0, x1, y1 = [int(round(v)) for v in p["box"]]
    else:
        fx0, fy0, fx1, fy1 = _face_box(ctx)
        fw, fh = fx1 - fx0, fy1 - fy0
        rel = p["relative"]; frac = float(p.get("frac", 0.5))
        uv = ctx["uv"]
        if rel == "chin_cut":        # bottom edge between subnasale and menton (frac 0 = at subnasale, 1 = at menton)
            ys, ym = uv[NAMED["subnasale"], 1], uv[NAMED["menton"], 1]
            x0, y0, x1, y1 = 0, 0, W, int(round(ys + frac * (ym - ys)))
        elif rel == "forehead_cut":  # top edge between forehead top (frac 0) and glabella (frac 1)
            yt, yg = uv[NAMED["forehead_top"], 1], uv[NAMED["glabella"], 1]
            x0, y0, x1, y1 = 0, int(round(yt + frac * (yg - yt))), W, H
        elif rel == "left_half":     # keep image-left part up to frac of the face width
            x0, y0, x1, y1 = 0, 0, int(round(fx0 + frac * fw)), H
        elif rel == "right_half":
            x0, y0, x1, y1 = int(round(fx1 - frac * fw)), 0, W, H
        elif rel == "tight":         # tight crop around the face oval with margin frac x size
            m = frac
            x0, y0, x1, y1 = int(fx0 - m * fw), int(fy0 - m * fh), int(fx1 + m * fw), int(fy1 + m * fh)
        elif rel == "center":        # centred crop keeping frac of width/height (crop-equivalence of focal length)
            cw, ch = int(round(W * frac)), int(round(H * frac))
            x0, y0 = (W - cw) // 2, (H - ch) // 2; x1, y1 = x0 + cw, y0 + ch
        else:
            raise ValueError(rel)
    x0, y0 = max(0, x0), max(0, y0); x1, y1 = min(W, x1), min(H, y1)
    ctx["mask"] = ctx["mask"][y0:y1, x0:x1]
    ctx["occ"] = ctx["occ"][y0:y1, x0:x1]
    _apply_affine_uv(ctx, np.array([[1.0, 0, -x0], [0, 1.0, -y0]]))
    ctx.setdefault("log", []).append({"op": "crop", "box": [x0, y0, x1, y1]})
    return np.ascontiguousarray(img[y0:y1, x0:x1])


def _blend(img, cover_alpha, color_img):
    a = cover_alpha[..., None].astype(np.float32)
    return np.clip(img.astype(np.float32) * (1 - a) + color_img.astype(np.float32) * a + 0.5, 0, 255).astype(np.uint8)


def op_hair_band(img, ctx, p, rng):
    """Hair cap with a fringe over the forehead (the scan is bald): covers the scalp (head mask dilated by ~4 % of
    the face width for hair volume) down to a wavy fringe edge at `cover` (0 = forehead-top landmark 10,
    1 = brow level, >1 = over the brows)."""
    H, W = img.shape[:2]
    uv = ctx["uv"]
    cover = float(p.get("cover", 0.6))
    yt = uv[NAMED["forehead_top"], 1]
    yb = float(np.median(uv[regions()["brows"], 1]))
    fx0, fy0, fx1, fy1 = _face_box(ctx)
    fw = fx1 - fx0
    y_edge = yt + cover * (yb - yt)
    xs = np.arange(W, dtype=np.float32)
    ph = rng.uniform(0, 2 * np.pi, 3)
    wav = (0.04 * fw * np.sin(xs / (0.18 * fw) + ph[0]) + 0.02 * fw * np.sin(xs / (0.07 * fw) + ph[1])
           + 0.03 * fw * (xs - (fx0 + fx1) / 2) / fw * np.sin(ph[2]))
    edge = y_edge + wav
    # fringe edge curves upwards towards the temples (hairline shape)
    edge = edge - 0.25 * fw * ((xs - (fx0 + fx1) / 2) / (0.6 * fw)) ** 4
    yy = np.arange(H, dtype=np.float32)[:, None]
    k = max(3, int(0.08 * fw) | 1)
    head = cv2.dilate((ctx["mask"] > 127).astype(np.uint8), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k))) > 0
    cov = (yy <= edge[None, :]) & head & (yy <= uv[NAMED["glabella"], 1] + 0.3 * fw)
    alpha = cv2.GaussianBlur(cov.astype(np.float32), (0, 0), max(0.6, 0.004 * fw))
    dark = float(p.get("darkness", 0.85))
    base = np.array([60, 42, 30], np.float32) * (1.4 - dark)
    tex = rng.standard_normal((H, max(1, W // 2))).astype(np.float32)
    tex = cv2.resize(tex, (W, H), interpolation=cv2.INTER_LINEAR)
    tex = cv2.GaussianBlur(tex, (0, 0), sigmaX=0.6, sigmaY=max(1.0, 0.03 * fw))
    col = np.clip(base[None, None, :] * (1 + 0.35 * tex[..., None]), 0, 255)
    out = _blend(img, alpha, col)
    ctx["occ"] |= alpha > 0.5
    return out


def _skin_colour(img, ctx):
    uv = ctx["uv"]
    pts = uv[[50, 280, 101, 330, 205, 425]]          # cheek landmarks
    H, W = img.shape[:2]
    vals = []
    for x, y in pts:
        xi, yi = int(np.clip(x, 0, W - 1)), int(np.clip(y, 0, H - 1))
        vals.append(img[max(0, yi - 2):yi + 3, max(0, xi - 2):xi + 3].reshape(-1, 3))
    return np.median(np.concatenate(vals), axis=0).astype(np.float32)


def op_hand(img, ctx, p, rng):
    """Hand-like occluder: palm ellipse + 4 rounded finger capsules, skin coloured with simple shading."""
    H, W = img.shape[:2]
    uv = ctx["uv"]
    iod = max(_iod_frontal(ctx), 5.0)
    size = float(p.get("size", 1.0)) * iod
    where = p.get("where", "jaw")
    anchor = {"jaw": 0.5 * (uv[NAMED["gonion_r"]] + uv[NAMED["menton"]]),
              "mouth": 0.5 * (uv[NAMED["cheilion_r"]] + uv[NAMED["cheilion_l"]]),
              "cheek_l": uv[425], "cheek_r": uv[205], "chin": uv[NAMED["menton"]]}[where]
    ang = float(p.get("angle", rng.uniform(-35, 35) + (60 if where in ("jaw", "cheek_r") else -60 if where == "cheek_l" else 0)))
    m = np.zeros((H, W), np.uint8)
    c = (anchor + rng.uniform(-0.05, 0.05, 2) * size)
    palm_c = c + np.array([0, 0.45 * size])
    cv2.ellipse(m, (int(palm_c[0]), int(palm_c[1])), (int(0.42 * size), int(0.5 * size)), ang, 0, 360, 255, -1, cv2.LINE_AA)
    ra = math.radians(ang)
    for k, (off, ln) in enumerate(((-0.27, 0.75), (-0.09, 0.85), (0.09, 0.8), (0.27, 0.65))):
        base = palm_c + np.array([off * size * math.cos(ra), off * size * math.sin(ra)])
        dirv = np.array([math.sin(ra), -math.cos(ra)])
        tip = base + dirv * ln * size
        cv2.line(m, (int(base[0]), int(base[1])), (int(tip[0]), int(tip[1])), 255, max(2, int(0.17 * size)), cv2.LINE_AA)
    alpha = m.astype(np.float32) / 255.0
    skin = _skin_colour(img, ctx) * np.array([1.03, 0.98, 0.95], np.float32)
    dist = cv2.distanceTransform((m > 127).astype(np.uint8), cv2.DIST_L2, 5)
    shade = 0.75 + 0.25 * np.clip(dist / (0.12 * size + 1e-6), 0, 1)
    col = np.clip(skin[None, None, :] * shade[..., None], 0, 255)
    out = _blend(img, alpha, col)
    ctx["occ"] |= alpha > 0.5
    return out


def op_glasses(img, ctx, p, rng):
    """Glasses frame overlay: two rounded-rectangle rims around the eye regions + bridge + temple stubs."""
    H, W = img.shape[:2]
    uv = ctx["uv"]
    iod = max(_iod(ctx), 5.0)
    th = max(1, int(round(float(p.get("thickness", 0.035)) * iod)))
    color = tuple(int(c) for c in p.get("color", (20, 20, 22)))
    m = np.zeros((H, W), np.uint8)
    lens = np.zeros((H, W), np.uint8)
    eye_sets = {"r": [33, 133, 159, 145, 105, 70], "l": [263, 362, 386, 374, 334, 300]}
    centers = []
    for side, idx in eye_sets.items():
        pts = uv[idx]
        cx = (uv[idx[0], 0] + uv[idx[1], 0]) / 2
        cy = (uv[idx[2], 1] + uv[idx[3], 1]) / 2 + 0.02 * iod
        wv = abs(uv[idx[0], 0] - uv[idx[1], 0])
        ax = int(0.62 * wv + 0.1 * iod); ay = int(0.42 * wv + 0.05 * iod)
        dy = uv[idx[1], 1] - uv[idx[0], 1]; dx = uv[idx[1], 0] - uv[idx[0], 0]
        ang = math.degrees(math.atan2(dy, dx)) if side == "l" else math.degrees(math.atan2(-dy, -dx))
        cv2.ellipse(m, (int(cx), int(cy)), (max(ax, 2), max(ay, 2)), ang, 0, 360, 255, th, cv2.LINE_AA)
        cv2.ellipse(lens, (int(cx), int(cy)), (max(ax, 2), max(ay, 2)), ang, 0, 360, 255, -1, cv2.LINE_AA)
        centers.append((cx, cy, ax))
    (cxr, cyr, axr), (cxl, cyl, axl) = centers
    cv2.line(m, (int(cxr + axr * 0.95), int(cyr - 0.05 * iod)), (int(cxl - axl * 0.95), int(cyl - 0.05 * iod)), 255, th, cv2.LINE_AA)
    cv2.line(m, (int(cxr - axr), int(cyr - 0.05 * iod)), (int(cxr - axr - 0.25 * iod), int(cyr - 0.02 * iod)), 255, th, cv2.LINE_AA)
    cv2.line(m, (int(cxl + axl), int(cyl - 0.05 * iod)), (int(cxl + axl + 0.25 * iod), int(cyl - 0.02 * iod)), 255, th, cv2.LINE_AA)
    tint = float(p.get("lens_tint", 0.0))
    out = img
    if tint > 0:
        a = lens.astype(np.float32) / 255.0 * tint
        out = _blend(out, a, np.full_like(img, 25))
        ctx["occ"] |= a > 0.5
    a = m.astype(np.float32) / 255.0
    out = _blend(out, a, np.broadcast_to(np.array(color, np.float32), img.shape))
    ctx["occ"] |= a > 0.5
    return out


def op_background(img, ctx, p, rng):
    H, W = img.shape[:2]
    kind = p.get("kind", "clutter")
    if kind == "clutter":
        bg = np.zeros((H, W, 3), np.float32)
        for _ in range(40):
            c = rng.uniform(30, 230, 3)
            x, y = rng.uniform(0, W), rng.uniform(0, H)
            r = rng.uniform(0.03, 0.25) * max(W, H)
            if rng.random() < 0.5:
                cv2.circle(bg, (int(x), int(y)), int(r), c.tolist(), -1)
            else:
                cv2.rectangle(bg, (int(x - r), int(y - r / 2)), (int(x + r), int(y + r / 2)), c.tolist(), -1)
        bg = cv2.GaussianBlur(bg, (0, 0), 2.0)
    elif kind == "gradient":
        t = np.linspace(0, 1, H, dtype=np.float32)[:, None, None]
        bg = (1 - t) * np.array([200, 210, 225], np.float32) + t * np.array([90, 80, 70], np.float32)
        bg = np.broadcast_to(bg, (H, W, 3)).copy()
    elif kind == "dark":
        bg = np.full((H, W, 3), 20, np.float32)
    elif kind == "bright":
        bg = np.full((H, W, 3), 245, np.float32)
    else:
        raise ValueError(kind)
    a = (ctx["mask"] > 127).astype(np.float32)
    a = cv2.GaussianBlur(a, (0, 0), 0.7)[..., None]
    return np.clip(img * a + bg * (1 - a) + 0.5, 0, 255).astype(np.uint8)


def op_screenshot(img, ctx, p, rng):
    """Screenshot of an image shown full-width on a phone: resize to display width (linear), add opaque status &
    navigation bars (which may cover image content), PNG (lossless)."""
    dw = int(p.get("display_width", 1170))
    H, W = img.shape[:2]
    out = op_resize(img, ctx, {"scale": dw / W, "interp": "linear", "no_upscale": False}, rng)
    if p.get("ui_bars", True):
        h = out.shape[0]
        bar = max(4, int(0.045 * h))
        out = out.copy()
        out[:bar] = 250; out[-bar:] = 15
        ctx["occ"][:bar] = True; ctx["occ"][-bar:] = True
    ctx["last_encoded"] = None
    return out


def op_hflip(img, ctx, p, rng):
    """Horizontal mirror (mirror selfie / mirrored front-camera image). The face in the output is the mirror image,
    so MediaPipe index i now denotes the mirrored anatomical point: GT uv_new[i] = flip(uv_old[perm[i]]) with
    perm = harness/gt/mirror_perm.npy (empirically derived MediaPipe left/right correspondence, an involution)."""
    from .geometry import GT_DIR
    H, W = img.shape[:2]
    perm = np.load(GT_DIR / "mirror_perm.npy")
    uv = ctx["uv"][perm].copy()
    uv[:, 0] = W - uv[:, 0]
    ctx["uv"] = uv
    ctx["index_perm"] = ctx.get("index_perm", np.arange(len(perm)))[perm]
    ctx["mask"] = np.ascontiguousarray(ctx["mask"][:, ::-1]); ctx["occ"] = np.ascontiguousarray(ctx["occ"][:, ::-1])
    ctx["A"] = np.array([[-1.0, 0, W], [0, 1.0, 0]]) @ np.vstack([ctx["A"], [0, 0, 1]])
    ctx["mirrored"] = not ctx.get("mirrored", False)
    return np.ascontiguousarray(img[:, ::-1])


PRESETS = {
    "social_media": [{"op": "resize", "max_side": 1080}, {"op": "jpeg", "q": 72}],
    "messenger_twice": [{"op": "resize", "max_side": 1600}, {"op": "jpeg", "q": 80},
                        {"op": "resize", "max_side": 1280}, {"op": "jpeg", "q": 70}],
    "screenshot_of_jpeg": [{"op": "jpeg", "q": 85}, {"op": "screenshot", "display_width": 828},
                           {"op": "jpeg", "q": 78}],
}


def op_chain(img, ctx, p, rng):
    for o in PRESETS[p["preset"]]:
        img = apply_op(img, ctx, o, rng)
    return img


OPS = {"resize": op_resize, "jpeg": op_jpeg, "webp": op_webp, "gaussian_blur": op_gaussian_blur,
       "motion_blur": op_motion_blur, "defocus": op_defocus, "noise": op_noise, "exposure": op_exposure,
       "gamma": op_gamma, "contrast": op_contrast, "white_balance": op_white_balance, "crop": op_crop,
       "hair_band": op_hair_band, "hand": op_hand, "glasses": op_glasses, "background": op_background,
       "screenshot": op_screenshot, "chain": op_chain, "hflip": op_hflip}


def apply_op(img, ctx, op, rng):
    f = OPS[op["op"]]
    if op["op"] not in ("jpeg", "webp"):
        ctx["last_encoded"] = None
    return f(img, ctx, op, rng)


def make_ctx(img, uv, mask=None, scale_px=None):
    H, W = img.shape[:2]
    ctx = {"uv": np.asarray(uv, float).copy(), "A": np.array([[1.0, 0, 0], [0, 1.0, 0]]),
           "mask": mask if mask is not None else np.full((H, W), 255, np.uint8), "occ": np.zeros((H, W), bool),
           "last_encoded": None, "log": []}
    if scale_px is not None:
        ctx["scale_px"] = float(scale_px)
    return ctx


def apply_chain(img, ops, ctx, seed=0):
    rng = np.random.default_rng(seed)
    for op in ops:
        img = apply_op(img, ctx, op, rng)
    return img, ctx


def finalize_gt(ctx, shape):
    H, W = shape[:2]
    uv = ctx["uv"]
    inside = (uv[:, 0] >= 0) & (uv[:, 0] < W) & (uv[:, 1] >= 0) & (uv[:, 1] < H)
    occ = np.zeros(len(uv), bool)
    ii = np.where(inside)[0]
    occ[ii] = ctx["occ"][uv[ii, 1].astype(int), uv[ii, 0].astype(int)]
    return {"uv": uv, "in_frame": inside, "occluded_2d": occ, "A_orig_to_img": ctx["A"].tolist(),
            "scale_px": ctx.get("scale_px"), "index_perm": ctx.get("index_perm"), "mirrored": ctx.get("mirrored", False)}


def save_image(path, img, ctx):
    """Write the degraded image. If the last op was a JPEG/WebP encode, the encoded bytes are written verbatim
    (so the file is exactly the compressed stream); otherwise PNG."""
    from pathlib import Path
    path = Path(path)
    enc = ctx.get("last_encoded")
    # append the extension (item ids may contain dots, e.g. "hair0.4": never use with_suffix here)
    if enc:
        ext, data = enc
        path = path.with_name(path.name + "." + ext)
        path.write_bytes(data)
    else:
        path = path.with_name(path.name + ".png")
        cv2.imwrite(str(path), cv2.cvtColor(img, cv2.COLOR_RGB2BGR), [cv2.IMWRITE_PNG_COMPRESSION, 3])
    return path
