"""Per-eye open/closed evidence from three independent cues (exposed for the core team's iris gating).

1. blendshape  eyeBlink{Left,Right} (Face Landmarker blendshape model)
2. geometry    eye aspect ratio = |upper-lower lid midpoints| / |eye corners| from the landmark mesh
3. appearance  pixels inside the landmark eye opening: an open eye shows a dark iris disc against brighter sclera
               (relative contrast, so it survives tint/low light/shadow multiplicatively) and differs in colour from
               the surrounding lid/cheek skin; a closed eye shows uniform lid skin. This cue does not depend on the
               landmarker's own eyelid estimate being right, which is the failure mode seen under tinted glasses,
               side light and low light (the mesh can draw an open fissure over a closed eye).

Each cue votes closed / open / abstain; the per-eye state is the majority of non-abstaining cues, with
detection "reliable_detection" when all available cues agree and "suspected" otherwise.
Thresholds: config ``eyes`` (provenance in thresholds.yaml).
"""
from __future__ import annotations
import numpy as np

from .common import Context, weighted_quantile, rgb_to_lab

EYES = {"r": {"open": "eye_open_r", "upper": 159, "lower": 145, "c1": 33, "c2": 133, "iris": (468, (469, 470, 471, 472)),
              "bs": "eyeBlinkRight"},
        "l": {"open": "eye_open_l", "upper": 386, "lower": 374, "c1": 263, "c2": 362, "iris": (473, (474, 475, 476, 477)),
              "bs": "eyeBlinkLeft"}}


def appearance_features(ctx: Context, side: str) -> dict:
    """Iris-vs-sclera contrast and eye-vs-skin colour distance inside the landmark eye opening (canonical grid)."""
    import cv2
    v = ctx.canon
    e = EYES[side]
    P = v.landmarks[:, :2]
    opening = v.region(e["open"]) > 0.5
    # widen the landmark opening vertically a little: if the mesh draws a too-thin fissure we still sample the eye
    eye_w = np.linalg.norm(P[e["c1"]] - P[e["c2"]])
    if opening.sum() < 0.02 * eye_w ** 2:
        poly = np.round(P[[e["c1"], e["upper"], e["c2"], e["lower"]]]).astype(np.int32)
        m = np.zeros(v.shape, np.uint8)
        cx, cy = P[[e["c1"], e["c2"]]].mean(0)
        cv2.ellipse(m, (int(cx), int(cy)), (int(eye_w * 0.45), max(2, int(eye_w * 0.12))),
                    float(np.degrees(np.arctan2(*(P[e["c2"]] - P[e["c1"]])[::-1]))), 0, 360, 1, -1)
        opening = m > 0
    if opening.sum() < 15:
        return {"n_px": int(opening.sum())}
    c, ring = e["iris"]
    r_iris = float(np.mean(np.linalg.norm(P[list(ring)] - P[c], axis=1)))
    yy, xx = np.mgrid[0:v.shape[0], 0:v.shape[1]]
    d = np.hypot(xx - P[c, 0], yy - P[c, 1])
    iris = opening & (d <= 0.8 * r_iris)
    sclera = opening & (d >= 1.25 * r_iris)
    Y = v.Y
    lab = v.lab
    out = {"n_px": int(opening.sum()), "n_iris": int(iris.sum()), "n_sclera": int(sclera.sum())}
    if iris.sum() >= 5 and sclera.sum() >= 5:
        yi = float(np.median(Y[iris]))
        ys = float(np.percentile(Y[sclera], 75))
        out["iris_sclera_contrast"] = (ys - yi) / (ys + yi + 1e-4)          # Michelson contrast, tint-invariant
    # colour distance between the opening and lid/cheek skin just below the eye
    skin = np.zeros(v.shape, bool)
    below = (P[e["lower"]] + (P[e["lower"]] - P[e["upper"]]) * 0.0) + np.array([0, 0.35 * eye_w])
    skin[max(0, int(below[1] - 0.1 * eye_w)):int(below[1] + 0.1 * eye_w),
         max(0, int(below[0] - 0.25 * eye_w)):int(below[0] + 0.25 * eye_w)] = True
    if skin.sum() >= 10:
        a_o, b_o = np.median(lab[..., 1][opening]), np.median(lab[..., 2][opening])
        a_s, b_s = np.median(lab[..., 1][skin]), np.median(lab[..., 2][skin])
        L_o, L_s = np.median(lab[..., 0][opening]), np.median(lab[..., 0][skin])
        out["eye_skin_ab_dist"] = float(np.hypot(a_o - a_s, b_o - b_s))
        out["eye_skin_L_ratio"] = float((L_o + 1) / (L_s + 1))
        # internal structure: luminance spread inside the opening relative to the skin's own spread
        so = float(np.percentile(lab[..., 0][opening], 90) - np.percentile(lab[..., 0][opening], 10))
        ss = float(np.percentile(lab[..., 0][skin], 90) - np.percentile(lab[..., 0][skin], 10))
        out["eye_spread_ratio"] = so / (ss + 1.0)
    return out


def eye_state(ctx: Context) -> dict:
    cfg = ctx.cfg["eyes"]
    b = ctx.face.blendshapes or {}
    P = ctx.L[:, :2]
    out = {}
    for side, e in EYES.items():
        ear = float(np.linalg.norm(P[e["upper"]] - P[e["lower"]]) / max(np.linalg.norm(P[e["c1"]] - P[e["c2"]]), 1e-6))
        blink = b.get(e["bs"])
        app = appearance_features(ctx, side)
        votes = {}
        if blink is not None:
            votes["blendshape"] = "closed" if blink >= cfg["blink_closed"] else ("open" if blink <= cfg["blink_open"] else None)
        votes["geometry"] = "closed" if ear <= cfg["ear_closed"] else ("open" if ear >= cfg["ear_open"] else None)
        a = None
        con = app.get("iris_sclera_contrast")
        spread = app.get("eye_spread_ratio")
        if con is not None and spread is not None:
            if con >= cfg["app_contrast_open"] and spread >= cfg["app_spread_open"]:
                a = "open"
            elif con <= cfg["app_contrast_closed"] and spread <= cfg["app_spread_closed"]:
                a = "closed"
        votes["appearance"] = a
        cast = [x for x in votes.values() if x is not None]
        n_c, n_o = cast.count("closed"), cast.count("open")
        state = "closed" if n_c > n_o else ("open" if n_o > n_c else "uncertain")
        agree = len(cast) >= 2 and (n_c == len(cast) or n_o == len(cast))
        out[side] = {"state": state, "detection": "reliable_detection" if agree else "suspected",
                     "votes": votes, "blink": blink, "eye_aspect": ear, **{k: v for k, v in app.items()}}
    return out
