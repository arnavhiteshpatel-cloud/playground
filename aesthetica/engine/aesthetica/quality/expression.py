"""Facial expression state from MediaPipe blendshapes (52 ARKit-style coefficients) plus landmark geometry.

States: neutral, smile, broad_smile, open_mouth, lips_pursed, squint, eyes_closed (each eye), brow_raise, frown,
asymmetric (smile / eyes / brows). Blendshapes come from the Face Landmarker; the MediaPipe Blendshape V2 model card
reports a mean absolute deviation of ~0.2 against ground truth coefficients, so thresholds sit well above that noise
for single-coefficient states, and landmark geometry (eye aspect, lip gap) is used as a second, independent cue.
Detection class: "reliable_detection" when blendshape and geometry agree, else "suspected".

Each state lists the region measurements it compromises (``COMPROMISES``).
"""
from __future__ import annotations
import numpy as np

from .common import Context
from .report import DetectorResult, TAG_H, TAG_V, TAG_ANGLE, TAG_CONTOUR, TAG_PROFILE, TAG_TEXTURE

# state -> (regions with penalty, measurement tags, explanation)
COMPROMISES = {
    "smile": ({"lips": 0.6, "mouth": 0.7, "smile": 0.0, "cheekbones": 0.35, "midface": 0.25, "lower_face": 0.35,
               "chin": 0.25, "jaw": 0.2, "philtrum": 0.3, "periorbital": 0.15, "eyes": 0.1, "nose": 0.05,
               "overall": 0.15},
              [TAG_V, TAG_H, TAG_ANGLE, TAG_CONTOUR],
              "Smiling widens the mouth, thins/elevates the lips, raises and bulges the cheeks and shortens the "
              "philtrum; lip, mouth-width, lower-third and cheek measurements do not represent the face at rest "
              "(smile itself can be assessed)."),
    "broad_smile": ({"lips": 0.8, "mouth": 0.85, "smile": 0.0, "cheekbones": 0.5, "midface": 0.4, "lower_face": 0.5,
                     "chin": 0.4, "jaw": 0.35, "philtrum": 0.45, "periorbital": 0.35, "eyes": 0.3, "nose": 0.1,
                     "overall": 0.25},
                    [TAG_V, TAG_H, TAG_ANGLE, TAG_CONTOUR, TAG_PROFILE],
                    "A broad smile also narrows the eyes (cheek push-up) and changes nasal and lower-face proportions."),
    "open_mouth": ({"lips": 0.7, "mouth": 0.8, "lower_face": 0.6, "chin": 0.6, "jaw": 0.5, "philtrum": 0.1,
                    "profile": 0.4, "overall": 0.25},
                   [TAG_V, TAG_ANGLE, TAG_CONTOUR, TAG_PROFILE],
                   "An open mouth lengthens the lower face and moves the chin/jaw: vertical ratios, chin and jaw "
                   "angles and lip measurements are invalid."),
    "lips_pursed": ({"lips": 0.6, "mouth": 0.6, "philtrum": 0.3, "lower_face": 0.15},
                    [TAG_H, TAG_V], "Pursed/funnelled lips change lip width, fullness and philtrum shape."),
    "eyes_closed": ({"eyes": 0.75, "periorbital": 0.35, "brows": 0.1},
                    [TAG_H, TAG_V, TAG_ANGLE],
                    "Closed eyes hide the palpebral fissure, iris and canthi positions are less certain; eye "
                    "aperture/shape, canthal tilt and pupil-based distances cannot be measured."),
    "squint": ({"eyes": 0.45, "periorbital": 0.3, "cheekbones": 0.1},
               [TAG_H, TAG_V, TAG_ANGLE],
               "Squinting narrows the eye opening and raises the lower lids: eye aperture and canthal tilt are biased."),
    "brow_raise": ({"brows": 0.6, "forehead": 0.35, "upper_face": 0.3, "eyes": 0.15, "periorbital": 0.2},
                   [TAG_V, TAG_ANGLE],
                   "Raised brows lengthen brow-to-eye distance, shorten the visible forehead and change brow shape."),
    "frown": ({"brows": 0.55, "forehead": 0.2, "upper_face": 0.2, "eyes": 0.15, "periorbital": 0.2},
              [TAG_V, TAG_ANGLE, TAG_H],
              "Frowning lowers and draws the brows together, narrowing brow spacing and brow-eye distance."),
    "gaze_off": ({"eyes": 0.2, "periorbital": 0.1},
                 [TAG_V, TAG_ANGLE],
                 "Gaze is directed away from the camera: upper/lower lid positions and scleral show change with gaze "
                 "direction, and the iris is foreshortened (iris-based scale less precise)."),
    "eye_state_uncertain": ({"eyes": 0.3, "periorbital": 0.15},
                            [TAG_H, TAG_V, TAG_ANGLE],
                            "Eye state is uncertain: the landmark model and the pixels disagree about whether the eye is "
                            "open (typical under tinted glasses, deep shadow or low light); eye-shape and pupil-based "
                            "measurements may be wrong."),
    "asymmetric": ({"lips": 0.35, "mouth": 0.35, "eyes": 0.25, "brows": 0.25, "overall": 0.2},
                   [TAG_H, TAG_ANGLE],
                   "Asymmetric expression: left/right comparisons (facial symmetry) would reflect expression, not "
                   "anatomy."),
}


def _bs(b: dict, *names) -> float:
    return float(np.mean([b.get(n, 0.0) for n in names]))


def geometry_cues(L: np.ndarray) -> dict:
    P = L[:, :2]
    def d(i, j):
        return float(np.linalg.norm(P[i] - P[j]))
    eye_r = d(159, 145) / max(d(33, 133), 1e-6)
    eye_l = d(386, 374) / max(d(263, 362), 1e-6)
    mouth_w = d(61, 291)
    lip_gap = d(13, 14) / max(d(168, 152), 1e-6)          # inner-lip gap relative to nasion-menton
    mouth_w_rel = mouth_w / max(d(133, 362), 1e-6)        # mouth width / intercanthal width
    # mouth-corner elevation relative to the lip midline (positive = corners above the centre, i.e. smile)
    up = P[10] - P[152]
    up = up / (np.linalg.norm(up) + 1e-9)
    centre = 0.5 * (P[13] + P[14])
    corner_lift = float(np.dot(0.5 * (P[61] + P[291]) - centre, up) / max(d(168, 152), 1e-6))
    brow_eye = 0.5 * (d(105, 159) + d(334, 386)) / max(d(33, 263), 1e-6)
    brow_gap = d(55, 285) / max(d(133, 362), 1e-6)
    return {"eye_aspect_r": eye_r, "eye_aspect_l": eye_l, "lip_gap_rel": lip_gap, "mouth_width_rel": mouth_w_rel,
            "mouth_corner_lift_rel": corner_lift, "brow_eye_rel": brow_eye, "brow_gap_rel": brow_gap}


def classify(blendshapes: dict, geo: dict, cfg: dict) -> dict:
    b = blendshapes or {}
    t = cfg
    sc = {
        "smile": _bs(b, "mouthSmileLeft", "mouthSmileRight"),
        "jaw_open": b.get("jawOpen", 0.0),
        "pucker": max(b.get("mouthPucker", 0.0), b.get("mouthFunnel", 0.0)),
        "blink_r": b.get("eyeBlinkRight", 0.0), "blink_l": b.get("eyeBlinkLeft", 0.0),
        "squint": _bs(b, "eyeSquintLeft", "eyeSquintRight"),
        "brow_up": max(b.get("browInnerUp", 0.0), _bs(b, "browOuterUpLeft", "browOuterUpRight")),
        "brow_down": _bs(b, "browDownLeft", "browDownRight"),
        "smile_asym": abs(b.get("mouthSmileLeft", 0.0) - b.get("mouthSmileRight", 0.0)),
        "blink_asym": abs(b.get("eyeBlinkLeft", 0.0) - b.get("eyeBlinkRight", 0.0)),
        "brow_asym": abs(b.get("browOuterUpLeft", 0.0) - b.get("browOuterUpRight", 0.0)),
        "gaze": max([b.get(f"eyeLook{d}{s}", 0.0) for d in ("Up", "Down", "In", "Out") for s in ("Left", "Right")] or [0.0]),
    }
    states = {}

    def put(name, bs_hit, geo_hit, value):
        if bs_hit or geo_hit:
            states[name] = {"value": value, "blendshape": bool(bs_hit), "geometry": bool(geo_hit),
                            "detection": "reliable_detection" if (bs_hit and geo_hit) else "suspected"}

    has_bs = bool(b)
    # mouth
    geo_open = geo["lip_gap_rel"] >= t["open_mouth_lip_gap"]
    geo_smile = geo["mouth_corner_lift_rel"] >= t["smile_corner_lift"]
    smiling = has_bs and sc["smile"] >= t["smile"]
    # parted lips in a smile (teeth showing) are part of the smile; open_mouth needs the jawOpen blendshape then
    bs_open = has_bs and sc["jaw_open"] >= t["open_mouth_jaw"]
    if bs_open or (geo_open and not smiling):
        put("open_mouth", bs_open, geo_open, sc["jaw_open"])
    if has_bs and sc["smile"] >= t["broad_smile"]:
        put("broad_smile", True, geo_smile, sc["smile"])
    elif (has_bs and sc["smile"] >= t["smile"]) or (geo_smile and sc["smile"] >= t["smile"] * 0.5):
        put("smile", has_bs and sc["smile"] >= t["smile"], geo_smile, sc["smile"])
    put("lips_pursed", has_bs and sc["pucker"] >= t["pucker"], False, sc["pucker"])
    # eyes
    closed = []
    for side, blink, ear in (("r", sc["blink_r"], geo["eye_aspect_r"]), ("l", sc["blink_l"], geo["eye_aspect_l"])):
        bs_c = has_bs and blink >= t["eye_closed_blink"]
        geo_c = ear <= t["eye_closed_aspect"]
        if bs_c or geo_c:
            closed.append({"side": side, "blink": blink, "eye_aspect": ear, "blendshape": bs_c, "geometry": geo_c})
    if closed:
        both = len(closed) == 2
        agree = all(c["blendshape"] and c["geometry"] for c in closed)
        states["eyes_closed"] = {"value": max(c["blink"] for c in closed), "sides": [c["side"] for c in closed],
                                 "both": both, "detection": "reliable_detection" if agree else "suspected",
                                 "blendshape": any(c["blendshape"] for c in closed),
                                 "geometry": any(c["geometry"] for c in closed)}
    elif has_bs and sc["squint"] >= t["squint"] and min(geo["eye_aspect_r"], geo["eye_aspect_l"]) <= t["squint_aspect"]:
        put("squint", True, True, sc["squint"])
    elif has_bs and sc["squint"] >= t["squint_bs_only"]:
        put("squint", True, False, sc["squint"])
    elif has_bs and max(sc["blink_r"], sc["blink_l"]) >= t["eye_partial_blink"]:
        # partially lowered lids (spec I10: invalidate eye-shape measures if blink > 0.35)
        put("squint", True, min(geo["eye_aspect_r"], geo["eye_aspect_l"]) <= t["squint_aspect"],
            max(sc["blink_r"], sc["blink_l"]))
    # gaze (meaningless with closed eyes: closed lids read as 'looking down')
    if "eyes_closed" not in states:
        put("gaze_off", has_bs and sc["gaze"] >= t["gaze_off"], False, sc["gaze"])
    # brows
    put("brow_raise", has_bs and sc["brow_up"] >= t["brow_raise"], False, sc["brow_up"])
    put("frown", has_bs and sc["brow_down"] >= t["frown"], False, sc["brow_down"])
    # asymmetry
    asym = {k: sc[k] for k in ("smile_asym", "blink_asym", "brow_asym")}
    if has_bs and (sc["smile_asym"] >= t["asym_smile"] or (sc["blink_asym"] >= t["asym_blink"] and "eyes_closed" in states
                                                            and not states["eyes_closed"]["both"]) or sc["brow_asym"] >= t["asym_brow"]):
        put("asymmetric", True, False, max(asym.values()))
    primary = "neutral"
    for s in ("open_mouth", "broad_smile", "smile", "lips_pursed", "eyes_closed", "squint", "brow_raise", "frown",
              "asymmetric", "gaze_off"):
        if s in states:
            primary = s
            break
    return {"state": primary, "states": states, "scores": sc, "geometry": geo, "has_blendshapes": has_bs}


def assess_expression(ctx: Context) -> tuple[DetectorResult, dict]:
    cfg = ctx.cfg["expression"]
    res = DetectorResult("expression", "reliable_detection")
    if ctx.face is None:
        res.detection = "not_assessable"
        return res, {"state": "unknown", "states": {}, "scores": {}}
    geo = geometry_cues(ctx.L)
    out = classify(ctx.face.blendshapes, geo, cfg)
    # eyes: replace the blendshape/geometry-only decision by the 2-source eye_state (model + pixel appearance)
    from .eyes import eye_state
    try:
        es = eye_state(ctx)
    except Exception:  # pragma: no cover - appearance needs a valid image crop
        es = None
    if es is not None:
        out["eye_state"] = es
        out["states"].pop("eyes_closed", None)
        closed = [s for s, v in es.items() if v["state"] == "closed"]
        unc = [s for s, v in es.items() if v["state"] == "uncertain" and v["conflict"]]
        if closed:
            det = "reliable_detection" if all(es[s]["detection"] == "reliable_detection" for s in closed) else "suspected"
            out["states"]["eyes_closed"] = {"value": max((es[s]["blink"] or 0) for s in closed), "sides": closed,
                                            "both": len(closed) == 2, "detection": det}
            out["states"].pop("squint", None)
        if unc:
            out["states"]["eye_state_uncertain"] = {"value": None, "sides": unc, "detection": "suspected"}
        if out["state"] in ("neutral", "squint") and closed:
            out["state"] = "eyes_closed"
    res.values = out
    if not out["has_blendshapes"]:
        res.detection = "suspected"
        res.notes = "no blendshapes supplied; geometry cues only"
    for name, st in out["states"].items():
        if name == "eyes_closed":
            key = "eyes_closed"
        else:
            key = name
        regions, tags, text = COMPROMISES[key]
        scale = 1.0
        if name == "eyes_closed" and not st.get("both", True):
            scale = 0.6
        if st["detection"] == "suspected":
            scale *= 0.6
        pen = {r: p * scale for r, p in regions.items() if p > 0}
        res.add_issue(id=f"expression.{name}", type=f"expression.{name}", detection=st["detection"],
                      penalty_by_region=pen, evidence={k: v for k, v in st.items()},
                      affected_measurements=tags,
                      impact=text + ("" if st["detection"] == "reliable_detection" else
                                     " (detected by one cue only)"))
    return res, {"state": out["state"], "states": {k: v["detection"] for k, v in out["states"].items()},
                 "scores": out["scores"], "geometry": out["geometry"], "eye_state": out.get("eye_state")}
