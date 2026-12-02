"""Per-eye open/closed evidence from three independent cues (exposed for the core team's iris gating).

1. blendshape  eyeBlink{Left,Right} (Face Landmarker blendshape model)
2. geometry    eye aspect ratio = |upper-lower lid midpoints| / |eye corners| from the landmark mesh
3. appearance  pixels inside the landmark eye opening: an open eye shows a dark iris disc against brighter sclera
               (relative contrast, so it survives tint/low light/shadow multiplicatively) and differs in colour from
               the surrounding lid/cheek skin; a closed eye shows uniform lid skin. This cue does not depend on the
               landmarker's own eyelid estimate being right, which is the failure mode seen under tinted glasses,
               side light and low light (the mesh can draw an open fissure over a closed eye).

Blendshape and geometry are combined into one "model" vote (same network); appearance is the second, independent
vote, fused asymmetrically (see eye_state). Eye-state sweep (harness closed eyes x {plain, tinted lens overlay, low
light}, open eyes from 23 dev faces + 40 London + 20 3DSK images x same variants, both eyes): closed eyes reported
"open" plain 0/74, low light 1/74, tinted 7/74 (25/74 "uncertain"; model cues alone: 27/74 "open" under tint); open
eyes reported "closed" 1/186 and "uncertain" 2-4/186 per variant. Thresholds set on the same data (in-sample); only
one closed-eye identity (the harness head).
Thresholds: config ``eyes`` (provenance in thresholds.yaml).
"""
from __future__ import annotations
import numpy as np

from .common import Context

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
    below = P[e["lower"]] + np.array([0, 0.35 * eye_w])          # lower lid / upper cheek skin patch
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
    """Per-eye state. Blendshapes and mesh geometry come from the same network (correlated, and fooled together
    by tinted glasses / shadow), so they form ONE 'model' vote; pixel appearance is the independent second vote.
    state: open | closed | uncertain (cues conflict or abstain); detection: reliable_detection when both votes agree,
    suspected when only one is available."""
    cfg = ctx.cfg["eyes"]
    b = ctx.face.blendshapes or {}
    P = ctx.L[:, :2]
    out = {}
    for side, e in EYES.items():
        ear = float(np.linalg.norm(P[e["upper"]] - P[e["lower"]]) / max(np.linalg.norm(P[e["c1"]] - P[e["c2"]]), 1e-6))
        blink = b.get(e["bs"])
        app = appearance_features(ctx, side)
        if (blink is not None and blink >= cfg["blink_closed"]) or ear <= cfg["ear_closed"]:
            model = "closed"
        elif (blink is None or blink <= cfg["blink_open"]) and ear >= cfg["ear_open"]:
            model = "open"
        else:
            model = None
        con = app.get("iris_sclera_contrast")
        appearance = None
        if con is not None:
            appearance = "closed" if con <= cfg["app_contrast_closed"] else ("open" if con >= cfg["app_contrast_open"] else None)
        # asymmetric fusion: the model practically never calls an open eye closed (0/186 in the sweep), but it does
        # call closed eyes open under tint/shadow; the appearance cue is fooled by dark lash lines on closed lids.
        if model == "closed":
            state, det = "closed", ("reliable_detection" if appearance == "closed" else "suspected")
        elif model == "open":
            if appearance == "closed":
                state, det = "uncertain", "suspected"
            else:
                state, det = "open", ("reliable_detection" if appearance == "open" else "suspected")
        else:
            state, det = (appearance or "uncertain"), "suspected"
        out[side] = {"state": state, "detection": det, "conflict": bool(model and appearance and model != appearance),
                     "votes": {"model": model, "appearance": appearance}, "blink": blink, "eye_aspect": ear, **app}
    return out


def sclera_luminance(ctx: Context, min_px: int = 30) -> float | None:
    """Median linear luminance of the brighter sclera pixels of open eyes (eye opening minus iris disc), or None.
    Sclera reflectance varies far less between people than skin, so it is a skin-tone-independent probe of the
    light falling on the face (used for backlight detection)."""
    import cv2
    v = ctx.canon
    P = v.landmarks[:, :2]
    vals = []
    for side, e in EYES.items():
        ear = np.linalg.norm(P[e["upper"]] - P[e["lower"]]) / max(np.linalg.norm(P[e["c1"]] - P[e["c2"]]), 1e-6)
        if ear < 0.18:
            continue
        m = v.region(e["open"]) > 0.5
        c, ring = e["iris"]
        r = float(np.mean(np.linalg.norm(P[list(ring)] - P[c], axis=1)))
        iris = np.zeros(v.shape, np.uint8)
        cv2.circle(iris, tuple(np.round(P[c]).astype(int)), int(np.ceil(r * 1.15)), 1, -1)
        m &= iris == 0
        if m.sum() >= min_px // 2:
            Y = v.Y[m]
            vals.append(Y[Y >= np.percentile(Y, 60)])
    if not vals:
        return None
    # brighter eye: in turned or side-lit faces the far eye's sclera is shadowed/foreshortened (London 3/4 views gave
    # spurious 'backlit' with pooled medians)
    meds = [float(np.median(v)) for v in vals if v.size >= 5]
    return max(meds) if meds else None


def eye_state_for(img, face) -> dict:
    """Convenience wrapper for other modules (e.g. core iris gating): eye_state from an ImageInput (or RGB array)
    and a FaceObservation. Returns {"r": {...}, "l": {...}} with state open|closed|uncertain, detection, votes,
    blink, eye_aspect and the appearance features."""
    from aesthetica.types import ImageInput
    from .common import config
    if not isinstance(img, ImageInput):
        img = ImageInput("eyes", "image", "", np.asarray(img))
    return eye_state(Context(img, face, None, None, config()))
