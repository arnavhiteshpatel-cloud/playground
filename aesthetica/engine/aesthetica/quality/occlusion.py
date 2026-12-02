"""Occlusion: hair over upper-face regions, facial hair, glasses/sunglasses, hands/objects, image-border cropping,
ear visibility and self-occlusion by head pose.

Evidence sources
* segmentation: multiclass selfie model (hair / body_skin / clothes / other / background) and hair segmenter
  (labels beards as hair; the multiclass model labels beards as face skin) - see segment/core.py.
* mesh regions (landmark polygons) give the WHERE; coverage = mask-weighted mean probability inside a region.
* glasses: 'other' (accessory) class in the periorbital/bridge zone + edge evidence (horizontal edge across the
  nasal bridge between the eyes, long rim edges crossing the under-eye zone).
* self-occlusion: vertex normals of the landmark mesh in the camera frame (n_z < cos 75 deg = grazing/hidden).
Detection classes: "measured" for border cropping and normal-based foreshortening, "reliable_detection" when two
independent cues agree (e.g. both hair models, or 'other' class + edges), "suspected" for single weak cues.
"""
from __future__ import annotations
import numpy as np

from .common import Context, weighted_quantile
from .report import DetectorResult, TAG_H, TAG_V, TAG_ANGLE, TAG_CONTOUR, TAG_PROFILE, TAG_TEXTURE, TAG_COLOUR
from aesthetica.segment import regions as R, mesh

# mesh region -> canonical regions it represents (for penalties)
_CANON = {
    "forehead": ["forehead", "upper_face"], "hairline_band": ["hairline"], "brow_r": ["brows"], "brow_l": ["brows"],
    "eye_r": ["eyes", "periorbital"], "eye_l": ["eyes", "periorbital"], "under_eye_r": ["periorbital"],
    "under_eye_l": ["periorbital"], "temple_r": ["temples"], "temple_l": ["temples"], "cheek_r": ["cheekbones", "midface"],
    "cheek_l": ["cheekbones", "midface"], "nose": ["nose", "midface"], "upper_lip": ["philtrum"], "lips": ["lips", "mouth"],
    "chin": ["chin", "lower_face"], "jaw_zone": ["jaw", "lower_face"], "jawline_band": ["jaw", "profile"],
    "neck": ["neck"],
}
_TAGS_BY_CANON = {
    "forehead": [TAG_V, TAG_TEXTURE], "hairline": [TAG_V, TAG_CONTOUR], "brows": [TAG_V, TAG_ANGLE, TAG_H],
    "eyes": [TAG_H, TAG_V, TAG_ANGLE], "periorbital": [TAG_TEXTURE, TAG_COLOUR], "temples": [TAG_H, TAG_CONTOUR],
    "cheekbones": [TAG_H, TAG_CONTOUR, TAG_TEXTURE], "nose": [TAG_H, TAG_V, TAG_PROFILE], "philtrum": [TAG_V],
    "lips": [TAG_H, TAG_V], "chin": [TAG_V, TAG_CONTOUR, TAG_PROFILE], "jaw": [TAG_H, TAG_ANGLE, TAG_CONTOUR],
    "profile": [TAG_PROFILE], "neck": [TAG_CONTOUR], "upper_face": [TAG_V], "midface": [TAG_H, TAG_V],
    "mouth": [TAG_H, TAG_V], "lower_face": [TAG_V],
}


def _cov(prob: np.ndarray | None, region: np.ndarray) -> float:
    if prob is None or region.sum() < 3:
        return float("nan")
    return float((prob * region).sum() / region.sum())


def _tags(canon: list) -> list:
    out = []
    for c in canon:
        for t in _TAGS_BY_CANON.get(c, []):
            if t not in out:
                out.append(t)
    return out


def assess_occlusion(ctx: Context) -> DetectorResult:
    cfg = ctx.cfg["occlusion"]
    res = DetectorResult("occlusion", "reliable_detection")
    if ctx.face is None:
        res.detection = "not_assessable"
        return res
    v = ctx.canon
    vals: dict = {"segmentation_available": ctx.has_seg()}
    names = list(_CANON.keys())
    reg = {n: v.region(n) for n in names}
    hair_mc = v.seg("hair")
    hair_hs = v.seg("hair_segmenter")
    vals["hair_cov_multiclass"] = {n: _cov(hair_mc, reg[n]) for n in names}
    # regions turned away from the camera project onto hair/background beyond the silhouette; coverage there is not
    # occlusion (London 3/4 views: far-side brow 'hair-covered' in 91 % before this gate) -> report self-occlusion only
    so = _self_occlusion(ctx)
    hidden = {n for n, f in so["hidden_frac"].items() if f >= cfg["self_occ_gate"]}
    # far side of a turned head: if its cheek or under-eye is turning away, gate all of that side's regions (London
    # 3/4 views: far-eye 'hair' came from the hair segmenter at the silhouette, eye itself only 0.12 hidden)
    for sd in ("r", "l"):
        if max(so["hidden_frac"].get(f"cheek_{sd}", 0), so["hidden_frac"].get(f"under_eye_{sd}", 0)) >= cfg["self_occ_gate"]:
            hidden |= {f"{n}_{sd}" for n in ("eye", "brow", "temple", "cheek", "under_eye")}
    vals["regions_gated_by_self_occlusion"] = sorted(hidden)
    vals["hair_cov_hairseg"] = {n: _cov(hair_hs, reg[n]) for n in names}

    # ---------------- scalp hair over upper face ----------------
    upper = ["hairline_band", "forehead", "temple_r", "temple_l", "brow_r", "brow_l", "eye_r", "eye_l", "cheek_r", "cheek_l"]
    for n in upper:
        if n in hidden:
            continue
        a = vals["hair_cov_multiclass"][n]
        b = vals["hair_cov_hairseg"][n]
        if not (np.isfinite(a) or np.isfinite(b)):
            continue
        a = a if np.isfinite(a) else 0.0
        b = b if np.isfinite(b) else 0.0
        cov = max(a, b)
        thr = cfg["hair_cov_minor"] if n != "hairline_band" else cfg["hairline_cov_minor"]
        if cov < thr:
            continue
        agree = min(a, b) >= 0.5 * thr
        det = "reliable_detection" if agree else "suspected"
        canon = _CANON[n]
        t = float(np.clip((cov - thr) / (cfg["hair_cov_full"] - thr), 0, 1))
        p = (0.25 + 0.75 * t) * (1.0 if agree else 0.6)
        pen = {c: p for c in canon}
        if n.startswith("eye"):
            pen["periorbital"] = 0.6 * p
        if n == "forehead":
            pen["hairline"] = max(pen.get("hairline", 0), p)
        res.add_issue(id=f"occlusion.hair.{n}", type="occlusion.hair", detection=det, penalty_by_region=pen,
                      evidence={"region": n, "coverage_multiclass": a, "coverage_hair_segmenter": b},
                      affected_measurements=_tags(canon),
                      impact=f"Hair covers ~{100 * cov:.0f}% of the {n.replace('_', ' ')} region: "
                             + {"hairline_band": "the hairline position (forehead height, upper facial third) cannot be located.",
                                "forehead": "forehead height/shape and the upper facial third are not measurable.",
                                "brow_r": "right brow shape/height are uncertain.", "brow_l": "left brow shape/height are uncertain.",
                                "eye_r": "the right eye contour is partly hidden.", "eye_l": "the left eye contour is partly hidden.",
                                }.get(n, "this area cannot be evaluated."))

    # ---------------- facial hair ----------------
    fh = {}
    for n in ("jaw_zone", "chin", "upper_lip", "jawline_band"):
        a = vals["hair_cov_multiclass"][n]
        b = vals["hair_cov_hairseg"][n]
        fh[n] = max(a if np.isfinite(a) else 0, b if np.isfinite(b) else 0)
    vals["facial_hair_coverage"] = fh
    if fh["jaw_zone"] >= cfg["beard_cov"] or fh["chin"] >= cfg["beard_cov"] or fh["jawline_band"] >= cfg["beard_cov"]:
        cov = max(fh["jaw_zone"], fh["chin"], fh["jawline_band"])
        t = float(np.clip((cov - cfg["beard_cov"]) / (0.8 - cfg["beard_cov"]), 0, 1))
        pen = {"jaw": 0.3 + 0.6 * t, "chin": 0.25 + 0.6 * t, "lower_face": 0.2 + 0.4 * t, "profile": 0.15 + 0.4 * t,
               "skin": 0.1 + 0.2 * t}
        res.add_issue(id="occlusion.beard", type="occlusion.facial_hair", detection="reliable_detection" if ctx.has_seg() else "suspected",
                      penalty_by_region=pen, evidence={"coverage": fh},
                      affected_measurements=[TAG_CONTOUR, TAG_ANGLE, TAG_PROFILE, TAG_V, TAG_TEXTURE],
                      impact=f"Facial hair covers ~{100 * cov:.0f}% of the jaw/chin zone: the bony jawline and chin "
                             "contour are hidden (jaw angle, chin shape and lower-face width describe the beard, not "
                             "the underlying structure); landmark positions there are model guesses.")
    if fh["upper_lip"] >= cfg["moustache_cov"]:
        cov = fh["upper_lip"]
        pen = {"philtrum": 0.3 + 0.5 * min(1, cov), "lips": 0.15 + 0.3 * min(1, cov), "mouth": 0.1}
        res.add_issue(id="occlusion.moustache", type="occlusion.facial_hair", detection="reliable_detection" if ctx.has_seg() else "suspected",
                      penalty_by_region=pen, evidence={"coverage": cov},
                      affected_measurements=[TAG_V, TAG_H],
                      impact="A moustache covers the upper lip: philtrum length and upper-lip vermilion height are uncertain.")

    # ---------------- glasses ----------------
    g = _glasses(ctx, v, reg)
    vals["glasses"] = g
    if g["state"] != "none":
        sun = g["state"] == "sunglasses"
        p_e = 0.85 if sun else 0.35
        pen = {"eyes": p_e, "periorbital": 0.7 if sun else 0.35, "brows": 0.2 if sun else 0.15, "nose": 0.1,
               "temples": 0.15, "skin": 0.05}
        if g["detection"] == "suspected":
            pen = {k: 0.6 * val for k, val in pen.items()}
        res.add_issue(id="occlusion.sunglasses" if sun else "occlusion.glasses", type="occlusion.glasses",
                      detection=g["detection"], penalty_by_region=pen, evidence=g,
                      affected_measurements=[TAG_H, TAG_V, TAG_ANGLE, TAG_TEXTURE],
                      impact=("Sunglasses hide the eyes: eye shape, aperture, canthal tilt and pupil positions are not "
                              "measurable (pupil-based scale uses model guesses)." if sun else
                              "Glasses: prescription lenses magnify or shrink the eyes (eye size/spacing appear altered), "
                              "frames can hide the lid margins and brows, and the bridge rests on the nasal bridge."))

    # ---------------- hands / objects / unexplained occluders ----------------
    occ = _foreign_occlusion(ctx, v, reg, g)
    vals["foreign_occlusion"] = occ
    for n, info in occ["regions"].items():
        if info["coverage"] < cfg["object_cov_minor"] or n in hidden:
            continue
        canon = _CANON.get(n, [])
        t = float(np.clip((info["coverage"] - cfg["object_cov_minor"]) / (cfg["object_cov_full"] - cfg["object_cov_minor"]), 0, 1))
        p = (0.3 + 0.7 * t) * (1.0 if info["detection"] == "reliable_detection" else 0.6)
        res.add_issue(id=f"occlusion.object.{n}", type="occlusion.object", detection=info["detection"],
                      penalty_by_region={c: p for c in canon} | {"skin": 0.3 * p},
                      evidence={"region": n, **info}, affected_measurements=_tags(canon) + [TAG_TEXTURE],
                      impact=f"Something other than skin/hair ({info['kind']}) covers ~{100 * info['coverage']:.0f}% "
                             f"of the {n.replace('_', ' ')} region; measurements there are not observable.")

    # ---------------- image border cropping ----------------
    crop = _cropping(ctx)
    vals["cropping"] = crop
    for n, frac in crop["outside_frac"].items():
        if frac < cfg["crop_frac_minor"]:
            continue
        canon = _CANON.get(n, ["overall"] if n == "face_oval" else [])
        p = float(np.clip(0.3 + frac, 0, 1))
        res.add_issue(id=f"occlusion.cropped.{n}", type="occlusion.cropped", detection="measured",
                      penalty_by_region={c: p for c in canon}, evidence={"region": n, "outside_fraction": frac},
                      affected_measurements=_tags(canon),
                      impact=f"{100 * frac:.0f}% of the {n.replace('_', ' ')} region lies outside the image; its landmarks "
                             "are extrapolated by the model.")
    if crop["min_margin_rel"] < cfg["tight_margin_rel"] and not any(i.type == "occlusion.cropped" for i in res.issues):
        res.add_issue(id="framing.tight", type="framing.tight", detection="measured",
                      penalty_by_region={"hair": 0.15, "hairline": 0.1, "neck": 0.1, "ears": 0.1},
                      evidence={"min_margin_rel": crop["min_margin_rel"]}, affected_measurements=[TAG_CONTOUR],
                      impact="The face nearly touches the image border: hair, ears and neck context may be cut off.")

    # ---------------- self-occlusion (pose) ----------------
    vals["self_occlusion"] = so
    for n, frac in so["hidden_frac"].items():
        if frac < cfg["self_occ_minor"]:
            continue
        canon = _CANON.get(n, [])
        p = float(np.clip(0.1 + 0.8 * frac, 0, 1))
        res.add_issue(id=f"occlusion.self.{n}", type="occlusion.self", detection="reliable_detection",
                      penalty_by_region={c: p for c in canon}, evidence={"region": n, "hidden_fraction": frac},
                      affected_measurements=_tags(canon),
                      impact=f"Head rotation turns {100 * frac:.0f}% of the {n.replace('_', ' ')} away from the camera "
                             "(foreshortened or hidden): landmarks there are inferred, not observed.")
    # ---------------- ears ----------------
    ears = _ears(ctx, v, so)
    vals["ears"] = ears
    if ears["visible_sides"] < 2:
        p = 0.4 if ears["visible_sides"] == 1 else 0.8
        res.add_issue(id="occlusion.ears", type="occlusion.ears", detection="suspected", penalty_by_region={"ears": p},
                      evidence=ears, affected_measurements=[TAG_H, TAG_PROFILE],
                      impact="Ears are not (fully) visible (hair, crop or head turn): ear position/size and ear-based "
                             "width cues are unavailable.")
    res.values = vals
    return res


def _glasses(ctx: Context, v, reg) -> dict:
    import cv2
    cfg = ctx.cfg["occlusion"]
    P = v.landmarks[:, :2]
    zone = np.clip(reg["eye_r"] + reg["eye_l"] + reg["under_eye_r"] + reg["under_eye_l"], 0, 1)
    k = max(3, int(round(0.12 * v.s * ctx.iod)))   # 12% of the IPD
    zone = cv2.dilate(zone, np.ones((k, k), np.uint8))
    other = v.seg("other")
    other_cov = _cov(other, zone)
    # bridge patch: between the inner canthi, around nasion (168) - horizontal edges there indicate a frame bridge
    g = v.gray
    gy = np.abs(cv2.Sobel(g, cv2.CV_32F, 0, 1, ksize=3)) / 4
    gx = np.abs(cv2.Sobel(g, cv2.CV_32F, 1, 0, ksize=3)) / 4
    c = P[168]
    half_w = 0.25 * np.linalg.norm(P[133] - P[362])
    half_h = 0.18 * np.linalg.norm(P[133] - P[362])
    y0, y1 = int(max(0, c[1] - 2 * half_h)), int(min(v.shape[0], c[1] + 2 * half_h))
    x0, x1 = int(max(0, c[0] - half_w)), int(min(v.shape[1], c[0] + half_w))
    if y1 - y0 < 3 or x1 - x0 < 3:
        bridge = float("nan")
    else:
        rows = gy[y0:y1, x0:x1].mean(axis=1)          # horizontal-edge strength per row
        bridge = float(rows.max() / (np.median(gx[y0:y1, x0:x1]) + np.median(rows) + 1e-3))
    # rim edges across the under-eye zone: strong, long, mostly horizontal edge rows
    rim = []
    for n in ("under_eye_r", "under_eye_l"):
        m = reg[n] > 0.5
        if m.sum() < 20:
            continue
        ys, xs = np.nonzero(m)
        sub_gy = gy[ys.min():ys.max() + 1, xs.min():xs.max() + 1] * m[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
        rowe = sub_gy.sum(axis=1) / np.maximum(m[ys.min():ys.max() + 1, xs.min():xs.max() + 1].sum(axis=1), 1)
        rim.append(float(rowe.max() / (np.median(rowe) + 1e-3)))
    rim_score = float(np.mean(rim)) if rim else float("nan")
    # dark lenses: eye openings much darker than skin and low internal contrast
    eyes_open = np.clip(reg["eye_r"] + reg["eye_l"], 0, 1)
    L = v.lab[..., 0]
    eyeL = weighted_quantile(L, eyes_open, 0.5) if eyes_open.sum() > 10 else np.nan
    skinL = weighted_quantile(L, v.skin_weight, 0.5) if v.skin_weight.sum() > 10 else np.nan
    eye_dark = float(skinL - eyeL) if np.isfinite(eyeL) and np.isfinite(skinL) else float("nan")
    seg_hit = np.isfinite(other_cov) and other_cov >= cfg["glasses_other_cov"]
    edge_hit = (np.isfinite(bridge) and bridge >= cfg["glasses_bridge_ratio"]) and \
               (np.isfinite(rim_score) and rim_score >= cfg["glasses_rim_ratio"])
    edge_weak = (np.isfinite(bridge) and bridge >= cfg["glasses_bridge_ratio"]) or \
                (np.isfinite(rim_score) and rim_score >= 1.3 * cfg["glasses_rim_ratio"])
    other_eye = _cov(other, eyes_open)
    # opaque/mirrored lenses: the accessory class covers the eye openings themselves (dev set: sunglasses 0.91,
    # clear glasses 0.03-0.10); darkness is reported but not required (mirrored lenses are bright)
    sun = seg_hit and np.isfinite(other_eye) and other_eye >= cfg["sunglasses_other_in_eyes"]
    if seg_hit and (edge_hit or edge_weak):
        state, det = ("sunglasses" if sun else "glasses"), "reliable_detection"
    elif seg_hit:
        state, det = ("sunglasses" if sun else "glasses"), ("reliable_detection" if other_cov >= 2 * cfg["glasses_other_cov"] else "suspected")
    elif edge_hit:
        state, det = "glasses", "suspected"
    else:
        state, det = "none", "measured"
    return {"state": state, "detection": det, "other_class_coverage": other_cov, "other_in_eye_openings": other_eye,
            "bridge_edge_ratio": bridge, "rim_edge_ratio": rim_score, "eye_vs_skin_darkness_L": eye_dark}


def _foreign_occlusion(ctx: Context, v, reg, glasses) -> dict:
    """Non-face classes inside skin regions (hands = body_skin, scarves/masks = clothes, objects = other)."""
    out = {"regions": {}}
    if not ctx.has_seg():
        return out
    body = v.seg("body_skin")
    clothes = v.seg("clothes")
    other = v.seg("other")
    bg = v.seg("background")
    for n in ("forehead", "cheek_r", "cheek_l", "nose", "upper_lip", "lips", "chin", "jaw_zone", "eye_r", "eye_l",
              "brow_r", "brow_l"):
        r = reg[n]
        if r.sum() < 10:
            continue
        parts = {"hand/body skin": _cov(body, r), "clothing/fabric": _cov(clothes, r), "background": _cov(bg, r)}
        # 'other' near the eyes is glasses; elsewhere it is an object
        if not (glasses["state"] != "none" and n in ("eye_r", "eye_l", "brow_r", "brow_l", "nose")):
            parts["object/accessory"] = _cov(other, r)
        kind, cov = max(parts.items(), key=lambda kv: kv[1] if np.isfinite(kv[1]) else -1)
        tot = float(np.nansum(list(parts.values())))
        out["regions"][n] = {"coverage": tot, "kind": kind, "by_class": parts,
                             "detection": "reliable_detection" if tot >= 0.35 else "suspected"}
    return out


def _cropping(ctx: Context) -> dict:
    import cv2
    polys = R.region_polygons(ctx.L)
    H, W = ctx.H, ctx.W
    out = {}
    for n in ("face_oval", "forehead", "hairline_band", "brow_r", "brow_l", "eye_r", "eye_l", "nose", "cheek_r",
              "cheek_l", "lips", "chin", "jaw_zone", "jawline_band", "neck", "temple_r", "temple_l"):
        p = polys[n][0]
        a_tot = abs(cv2.contourArea(p.astype(np.float32)))
        if a_tot < 1:
            continue
        x0, y0 = p.min(0)
        x1, y1 = p.max(0)
        if x0 >= 0 and y0 >= 0 and x1 <= W and y1 <= H:
            out[n] = 0.0
            continue
        # area inside the image via polygon clipping on a coarse raster
        s = min(1.0, 400.0 / max(x1 - x0, y1 - y0, 1))
        off = np.array([x0, y0])
        shp = (int((y1 - y0) * s) + 2, int((x1 - x0) * s) + 2)
        m = np.zeros(shp, np.uint8)
        cv2.fillPoly(m, [np.round((p - off) * s).astype(np.int32)], 1)
        yy, xx = np.nonzero(m)
        gx = xx / s + x0
        gy = yy / s + y0
        inside = (gx >= 0) & (gx < W) & (gy >= 0) & (gy < H)
        out[n] = float(1 - inside.mean()) if len(inside) else 0.0
    P = ctx.L[R.FACE_OVAL, :2]
    S = ctx.face_size
    margin = min(P[:, 0].min(), P[:, 1].min(), W - P[:, 0].max(), H - P[:, 1].max())
    return {"outside_frac": out, "min_margin_px": float(margin), "min_margin_rel": float(margin / max(S, 1))}


def _frontal_nz() -> np.ndarray | None:
    """Camera-facing normal component of each vertex for a frontal canonical face (core topology), or None."""
    try:
        from aesthetica.detect.topology import CANONICAL_CM, vertex_normals as _vn
        return _vn(CANONICAL_CM)[:, 2]
    except Exception:
        return None


def _self_occlusion(ctx: Context) -> dict:
    """Fraction of each region's frontally-visible vertices that now face away / graze (normal angle beyond
    ``self_occ_angle_deg``). Silhouette vertices that graze even in a frontal view are excluded via the canonical
    frontal mesh, so a frontal photo scores ~0."""
    vn = mesh.vertex_normals(ctx.L)
    nz = vn[:, 2]
    base = _frontal_nz()
    thr = np.cos(np.radians(ctx.cfg["occlusion"]["self_occ_angle_deg"]))
    vis0 = (base >= np.cos(np.radians(60))) if base is not None else np.ones(468, bool)
    out = {}
    for n, idx in list(R.REGION_POLYGONS.items()) + [("jawline_band", R.JAW_CONTOUR)]:
        if n in ("eye_open_r", "eye_open_l", "mouth_aperture"):
            continue
        idx = np.array([i for i in idx if i < 468])
        idx = idx[vis0[idx]] if base is not None and n != "jawline_band" else idx
        if len(idx) == 0:
            continue
        if n == "jawline_band":
            # the jaw contour is a silhouette: count it hidden when it turns > 20 deg further than in a frontal view
            ref = base[idx] if base is not None else np.full(len(idx), 0.25)
            out[n] = float(np.mean(nz[idx] < ref - np.sin(np.radians(20))))
        else:
            out[n] = float(np.mean(nz[idx] < thr))
    res = {"hidden_frac": out, "threshold_deg": ctx.cfg["occlusion"]["self_occ_angle_deg"],
           "frontal_baseline": base is not None}
    vis = ctx.face.visibility if ctx.face is not None and ctx.face.visibility is not None else None
    if vis is not None and np.all(np.isfinite(vis)) and len(vis) >= 468:
        res["detector_visibility_mean"] = float(np.mean(vis[:468]))
    return res


def _ears(ctx: Context, v, so) -> dict:
    """Ear zones lateral to the face oval at tragus level; visible if not hair-covered, not cropped, not turned away."""
    P = v.landmarks[:, :2]
    fw = np.linalg.norm(P[234] - P[454])
    sides = {}
    for side, a, b, c in (("r", 127, 234, 93), ("l", 356, 454, 323)):
        centre = P[b]
        out_dir = P[b] - 0.5 * (P[234] + P[454])
        out_dir = out_dir / (np.linalg.norm(out_dir) + 1e-9)
        box_c = centre + out_dir * 0.08 * fw
        h = 0.5 * np.linalg.norm(P[a] - P[c]) + 0.1 * fw
        x0, x1 = int(box_c[0] - 0.08 * fw), int(box_c[0] + 0.08 * fw)
        y0, y1 = int(box_c[1] - h), int(box_c[1] + h)
        inside_img = 0 <= x0 and x1 < v.shape[1] and 0 <= y0 and y1 < v.shape[0]
        hp = v.hair_prob[max(0, y0):max(0, y1), max(0, x0):max(0, x1)]
        hair = float(hp.mean()) if hp.size else float("nan")
        fs = v.seg("face_skin")
        skin = float(fs[max(0, y0):max(0, y1), max(0, x0):max(0, x1)].mean()) if fs is not None and hp.size else float("nan")
        # far ear is hidden once the far cheek starts to turn away (harness yaw sweep: cheek hidden 0.07 at 15 deg,
        # 0.29 at 30 deg)
        turned = so["hidden_frac"].get("cheek_" + side, 0) > 0.25
        ok = inside_img and (not np.isfinite(hair) or hair < 0.5) and (not np.isfinite(skin) or skin > 0.2) and not turned
        sides[side] = {"in_image": bool(inside_img), "hair_cov": hair, "skin_prob": skin, "turned_away": bool(turned),
                       "visible": bool(ok)}
    return {"sides": sides, "visible_sides": int(sum(s["visible"] for s in sides.values()))}
