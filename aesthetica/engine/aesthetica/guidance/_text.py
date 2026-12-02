"""Wording of guidance items: 'Measured in this photo' -> 'Do this' -> 'Target setup' (spec part e.1).

Every number shown comes from the finding's data; amounts are rounded to 5 deg / 10 cm steps and only given when the
finding's uncertainty supports them (see core.py docstring). Directions are subject-centric.
"""
from __future__ import annotations

import math

from ._common import finite, fmt_m, round_to
from .core import DIST_TARGET, DIST_WARN, IPD_MIN, IPD_PREF, PITCH_OK, YAW_OK, Finding, _human_region, _lr_words

TARGET_FRONTAL = ("Camera at eye level about 1.5-2 m away (phone on a shelf or tripod), rear camera at 2x-3x (or 1x and "
                  "crop later), face centred and filling about a third to half of the frame height, soft light from "
                  "in front, neutral expression, glasses off, hair off the face, 3-second timer.")


def _deg(x: float) -> str:
    return f"{abs(x):.0f}°"


def _amount(x: float) -> int:
    return int(max(5, round_to(abs(x), 5)))


def _side(sign: float) -> str:
    return "left" if sign > 0 else "right"


def render(f: Finding, inp: dict) -> dict:
    """-> {title, measured, instruction, target, rationale, kind, quantified, confidence}"""
    fn = globals().get("_r_" + f.factor, _r_generic)
    out = fn(f, inp)
    out.setdefault("kind", "measured_adjustment")
    out.setdefault("quantified", False)
    out.setdefault("target", None)
    out.setdefault("confidence", "high" if f.p_real >= 0.85 else "moderate" if f.p_real >= 0.6 else "low")
    return out


# ------------------------------------------------------------------------------------------------ blockers
def _r_unreadable(f, inp):
    return {"title": "This file could not be read", "measured": f"Reading failed: {f.data.get('message')}",
            "instruction": "Import the original photo (JPEG/HEIC/PNG) straight from your camera roll.",
            "rationale": "Nothing can be analysed from a file that cannot be decoded.", "kind": "target_setup"}


def _r_no_face(f, inp):
    reasons = "; ".join(f.data.get("reasons") or []) or "no face found"
    return {"title": "No usable face in this photo", "measured": f"Detection result: {reasons}.",
            "instruction": "Make sure your whole face is in the frame, fully visible, facing the camera, in reasonable light.",
            "target": "Head and top of shoulders, centred, face filling about a third of the frame height.",
            "rationale": "Every measurement needs a detected face."}


def _r_multiple_faces(f, inp):
    n = f.data.get("n_faces")
    rel = f.data.get("relative_area") or 0
    return {"title": "Only you should be in the photo",
            "measured": f"{n} faces found; the second is {100 * rel:.0f}% of the size of the largest.",
            "instruction": "Retake with only your face in the frame.", "quantified": True,
            "rationale": "With several similar-sized faces we cannot be sure which one is you; the largest was analysed."}


def _r_resolution(f, inp):
    ipd = f.data.get("ipd_px") or 0
    small = ipd < IPD_MIN
    return {"title": "Your face is small in the image" if small else "Fine detail is limited by face size",
            "measured": f"About {ipd:.0f} px between the pupils (we need at least {IPD_MIN:.0f}; {IPD_PREF:.0f}+ is preferred).",
            "instruction": "Zoom in with the 2x or 3x camera (or crop less) so your face fills more of the frame — "
                           "don't move the camera closer than about 1.5 m.",
            "target": "Face about a third to half of the frame height at 1.5-2 m with a 2x-3x lens.",
            "quantified": True,
            "rationale": "Landmark precision falls quickly below ~55-90 px between the pupils (quality team's "
                         "resolution sweep); moving closer instead of zooming would add perspective distortion."}


def _r_blur(f, inp):
    kind = "motion blur (the camera or your head moved)" if f.data.get("motion") else "out of focus / soft"
    ex = f.data.get("excess")
    meas = f"The photo is {kind}" + (f": about {0.63 * ex:.1f} mm of extra blur at face scale." if ex else ".")
    return {"title": "Get a sharp photo", "measured": meas, "quantified": bool(ex),
            "instruction": "Rest the phone on something stable, use the 3-second timer, add light (faster shutter), "
                           "tap your eyes to focus and keep still; a burst of 3-5 shots helps.",
            "target": "Tripod or shelf, timer, bright even light.",
            "rationale": "Blur moves landmarks (especially eyelids, lips and the face outline) and hides skin texture."}


# ------------------------------------------------------------------------------------------------ camera geometry
def _r_distance(f, inp):
    d = f.data
    quant = d["log_sd"] <= 0.15 and d["hi"] / max(d["lo"], 1e-3) <= 1.8
    lens = d.get("lens_kind")
    lens_txt = {"ultra-wide": f"the ultra-wide camera ({d.get('f35_exif'):.0f} mm-equivalent)" if d.get("f35_exif") else "an ultra-wide camera",
                "front": "the front (selfie) camera", "wide": f"a wide-angle lens ({d.get('f35_exif'):.0f} mm-equivalent)" if d.get("f35_exif") else "a wide-angle lens"}.get(lens)
    if quant:
        meas = (f"The camera was about {fmt_m(d['est'])} from your face (95% range {fmt_m(d['lo'])}-{fmt_m(d['hi'])}).")
        if d.get("nose_pct") is not None and d.get("nose_lo") is not None and d.get("nose_hi") is not None:
            meas += (f" At that distance your nose appears roughly {round_to(d['nose_lo'], 1):.0f}-"
                     f"{round_to(d['nose_hi'], 1):.0f}% wider relative to your face width than in a very distant "
                     f"(orthographic) view (model estimate).")
    elif d["hi"] < 1.2:
        meas = (f"The camera was close to your face — somewhere between about {fmt_m(d['lo'])} and {fmt_m(d['hi'])}. "
                "The photo has no lens information, so we cannot be more precise.")
    else:
        meas = (f"The camera was probably within arm's length (about {100 * d['p_warn']:.0f}% likely closer than "
                f"{DIST_WARN:.1f} m). The photo has no lens information, so we cannot say exactly how close.")
    if lens_txt:
        meas += f" This photo was taken with {lens_txt}."
    zoom = "use the 2x or 3x camera (or 1x and crop afterwards)"
    ipd = d.get("ipd_px")
    if quant and ipd:
        ipd_far = ipd * d["est"] / DIST_TARGET
        if ipd_far >= IPD_PREF:
            zoom = "your current lens is fine — just crop afterwards"
        else:
            zoom = (f"use the 2x or 3x camera: with the same lens at {DIST_TARGET:.1f} m your face would only span "
                    f"about {ipd_far:.0f} px between the pupils")
    instr = (f"Put the phone on a shelf or tripod at eye level about 1.5-2 m away and {zoom}; use the 3-second timer "
             "and look into the lens.")
    if lens in ("front", "ultra-wide"):
        instr += " Switch to the back camera."
    return {"title": "Move the camera further away and zoom instead",
            "measured": meas, "instruction": instr, "quantified": quant,
            "target": "Camera 1.5-2 m from your face at eye level; rear camera 2x-3x (or 1x + crop).",
            "rationale": ("Perspective depends only on camera distance: close up, the nose and the centre of the face "
                          "are enlarged relative to the face outline and the ears disappear. Ward et al. (2018) report "
                          "~30% wider nasal base at 30 cm than in a very distant (orthographic) view - roughly 20% "
                          "wider than in a 1.5 m photo (research/photography/formulas.md §2.3-2.4; model estimates, "
                          "magnitude depends on face depth). Zoom and cropping change only the size, not the shape.")}


def _r_intrinsics(f, inp):
    return {"title": "Import the original photo file", "kind": "target_setup",
            "measured": "This file carries no lens (focal-length) information, so camera distance and perspective can "
                        "only be estimated within wide limits.",
            "instruction": "Import originals straight from the camera roll (not screenshots, edited exports or "
                           "messaging-app copies) so the lens data are kept.",
            "rationale": "With the focal length known, the camera-distance estimate becomes much narrower, so distance "
                         "guidance can state how far away the camera was instead of only a direction."}


def _r_off_centre(f, inp):
    d = f.data
    return {"title": "Centre your face in the frame", "quantified": True,
            "measured": f"Your face is near the {d['edge']} edge of a wide frame ({d['beta_deg']:.0f}° off-axis), where "
                        f"features are stretched by about {d['stretch_pct']:.0f}%.",
            "instruction": "Keep your face in the middle third of the frame.",
            "target": "Face centre within ~10° of the lens axis.",
            "rationale": "Rectilinear lenses stretch the image by 1/cos(angle) away from the centre (spec I03)."}


def _r_yaw(f, inp):
    d = f.data
    yaw, sd = d["yaw"], d["sd_yaw"]
    toward = _side(yaw)                # yaw + = subject turned to own left
    back = "right" if toward == "left" else "left"
    if d.get("mode") == "view":
        tgt, tol = d["target_yaw"], d["tol"]
        name = "three-quarter" if d["target_view"] == "three_quarter" else "profile"
        more = abs(yaw) < tgt
        quant = sd <= 4
        meas = (f"This {name} photo is turned about {_deg(yaw)} (± {sd:.0f}°)" if quant else
                f"This {name} photo is turned {'less' if more else 'more'} than the {tgt:.0f}° target") + "."
        return {"title": f"Adjust the {name} angle", "measured": meas, "quantified": quant,
                "instruction": (f"Turn your whole body/chair {'further' if more else 'back'} by about "
                                f"{_amount(abs(abs(yaw) - tgt))}°" if quant else
                                f"Turn your whole body/chair {'further' if more else 'back'}") +
                               f" so the view is {tgt:.0f}° ± {tol:.0f}° (tape marks on the floor help)." + _lr_words(inp),
                "target": f"{name.capitalize()} view at {tgt:.0f}° (acceptance {tgt - tol:.0f}-{tgt + tol:.0f}°).",
                "rationale": "Standard views make oblique and profile measurements comparable (spec f.1)."}
    quant = sd <= 4.0 and abs(yaw) >= 2 * sd
    if quant:
        meas = f"Your face was turned about {_deg(yaw)} (± {sd:.0f}°) toward your {toward}."
        instr = f"Turn your nose about {_amount(yaw)}° toward your {back} shoulder until both ears look equally visible."
    else:
        meas = f"Your face was turned slightly toward your {toward} (estimate {_deg(yaw)}, uncertainty ± {sd:.0f}°)."
        instr = f"Turn your nose slightly toward your {back} shoulder until both ears look equally visible."
    return {"title": "Face the camera squarely", "measured": meas, "instruction": instr + _lr_words(inp),
            "quantified": quant, "target": "Facing the lens squarely (|yaw| ≤ 2-3°).",
            "rationale": "A turned head foreshortens horizontal widths on one side and shifts the face outline, which "
                         "biases width ratios and every left/right comparison."}


def _r_pitch(f, inp):
    d = f.data
    p, sdt = d["pitch"], d["sd_total"]
    quant = abs(p) >= 2 * sdt
    if p > 0:   # chin down / camera above
        what = "looked down at your face" + (f" by about {_deg(p)} (± {sdt:.0f}°)" if quant else "") + " — or your chin was lowered"
        instr = "Lower the camera to eye level (lens level with your eyes) and keep your chin level, not tucked."
        eff = "shortens the lower face and makes the outer eye corners look higher"
    else:
        what = "looked up at your face" + (f" by about {_deg(p)} (± {sdt:.0f}°)" if quant else "") + " — or your chin was raised"
        instr = "Raise the camera to eye level and lower your chin slightly."
        eff = "lengthens the lower face and jaw and shortens the forehead"
    return {"title": "Camera at eye level, chin level", "measured": f"The camera {what}.", "quantified": quant,
            "instruction": instr + " The top of the ear canal and the lower eye rim should be on one horizontal line.",
            "target": "Lens at eye height, head in its natural level position.",
            "rationale": f"A vertical viewing angle {eff} in the photo (formulas.md §4.3: lower third ∓2% per 5°)."
                         + ("" if quant else " The exact angle is uncertain because head 'level' differs between people by a few degrees.")}


def _r_roll(f, inp):
    r = f.data["roll"]
    side = "right" if r > 0 else "left"     # roll + = towards the subject's right shoulder
    return {"title": "Level your head (optional)", "quantified": True,
            "measured": f"Your head is tilted about {_deg(r)} toward your {side} shoulder; we correct this automatically.",
            "instruction": "Level your head if convenient." + _lr_words(inp), "target": "Eyes level.",
            "rationale": "In-plane tilt is removed exactly by measuring in face-aligned axes (spec C01)."}


# ------------------------------------------------------------------------------------------------ expression
_EXPR = {
    "smile": ("Relax your expression for analysis photos",
              "A smile was detected: mouth, lip, nose-width and cheek measurements in this photo do not show your face at rest.",
              "Relax your lips — closed, teeth lightly together, no smile. (Add a separate smiling photo only if you want smile measurements.)"),
    "open_mouth": ("Close your lips", "Your mouth is open, so lower-face, chin and lip measurements are not valid.",
                   "Close your lips gently, teeth lightly together."),
    "eyes_closed": ("Keep your eyes open", "Your eyes are closed or mid-blink, so eye shape and canthal measurements are not possible.",
                    "Open your eyes naturally and take a burst of 3-5 shots so at least one has open eyes."),
    "squint": ("Relax your eyes", "Your eyes are narrowed (squinting or partly closed), which biases eye-opening and canthal-tilt measurements.",
               "Avoid bright light shining into your eyes and relax your lower lids; a burst helps."),
    "brow": ("Relax your forehead", "Your brows are raised or drawn down, which changes brow height and brow-to-eye distances.",
             "Relax your forehead so the brows rest naturally."),
    "gaze": ("Look into the lens", "You are looking away from the lens (common when watching the screen); lid position and scleral show change with gaze.",
             "Look straight into the lens; use the timer or voice prompts instead of watching the screen."),
    "asymmetric_expression": ("Relax both sides of your face", "The expression differs between the left and right side, so symmetry measurements would reflect expression, not anatomy.",
                              "Relax your face evenly (no smirk or wink)."),
    "lips": ("Relax your lips", "Your lips are pursed, which changes lip width and fullness.", "Let your lips rest closed and relaxed."),
}


def _expr(f, inp):
    title, meas, instr = _EXPR[f.factor]
    if f.detection == "suspected":
        meas = meas.replace(" was detected", " may be present").replace("Your ", "Your ") + " (detected by one cue only)"
    return {"title": title, "measured": meas, "instruction": instr,
            "target": "Neutral expression: lips closed, relaxed brow, eyes open, looking into the lens.",
            "rationale": "Analysis measurements describe the face at rest (spec I08-I13)."}


_r_smile = _r_open_mouth = _r_eyes_closed = _r_squint = _r_brow = _r_gaze = _r_asymmetric_expression = _r_lips = _expr


# ------------------------------------------------------------------------------------------------ occlusion
def _regions_of(f, key="region"):
    regs = []
    for i in f.data.get("issues", []):
        r = (i.get("evidence") or {}).get(key) or (i.get("id", "").split(".")[-1])
        regs.append(_human_region(str(r)))
    return list(dict.fromkeys(regs))


def _r_hair(f, inp):
    regs = _regions_of(f)
    covs = [max((i.get("evidence") or {}).get("coverage_multiclass") or 0, (i.get("evidence") or {}).get("coverage_hair_segmenter") or 0)
            for i in f.data.get("issues", [])]
    meas = f"Hair covers part of your {', '.join(regs)}" + (f" (up to about {100 * max(covs):.0f}% of that area)." if covs and max(covs) > 0 else ".")
    return {"title": "Keep hair off your face", "measured": meas, "quantified": bool(covs and max(covs) > 0),
            "instruction": "Pull your hair back with a clip or band so your hairline, brows and ears are visible.",
            "target": "Hair off the forehead, brows, ears and jawline.",
            "rationale": "Hidden hairline, brows or face outline make forehead, brow and width measurements unavailable or biased."}


def _r_glasses(f, inp):
    sun = any("sunglasses" in (i.get("id") or "") for i in f.data.get("issues", []))
    if sun:
        return {"title": "Remove sunglasses", "measured": "Sunglasses hide your eyes.",
                "instruction": "Take the sunglasses off for analysis photos.", "target": "Eyes fully visible.",
                "rationale": "Eye shape, canthal tilt and iris-based scale need visible eyes."}
    sus = f.detection == "suspected"
    return {"title": "Take your glasses off for the analysis photos",
            "measured": ("Glasses appear to be worn" if sus else "You are wearing glasses") +
                        ": lenses magnify or shrink the eyes and frames can hide the eye corners and brows.",
            "instruction": "Remove glasses for the analysis photos. If you want glasses-related suggestions, add one extra frontal photo with them on.",
            "target": "No glasses (optional extra frontal shot with glasses).",
            "rationale": "Prescription lenses change apparent eye size and spacing; frames occlude canthi and brows (spec I15)."}


def _r_object(f, inp):
    regs = _regions_of(f)
    return {"title": "Keep hands and objects away from your face",
            "measured": f"Something covers part of your {', '.join(regs)}.",
            "instruction": "Keep hands, phone, collar and other objects clear of the face and jawline.",
            "target": "Unobstructed face and jawline.",
            "rationale": "Covered landmarks are guessed by the model, not observed."}


def _r_facial_hair(f, inp):
    regs = [r for r in _regions_of(f, "coverage") if not r.replace('.', '').isdigit()]
    return {"title": "Facial hair limits jawline measurements (no change needed)",
            "measured": "Facial hair covers part of the jaw/chin outline in this photo.",
            "instruction": "No change needed — jawline and chin-outline measurements will simply carry lower confidence.",
            "rationale": "The face-outline landmarks follow the beard, not the jaw underneath.", "kind": "measured_adjustment"}


def _r_ears(f, inp):
    return {"title": "Ears not visible (optional)", "measured": "One or both ears are hidden (hair or pose).",
            "instruction": "If convenient, tuck hair behind your ears.", "rationale": "Ears help judge head rotation and the face outline."}


def _r_cropped(f, inp):
    regs = _regions_of(f)
    return {"title": "Leave space around your head",
            "measured": f"Part of your {', '.join(regs)} is outside the photo.",
            "instruction": "Step back or zoom out a little so your whole head and the top of your shoulders are in the frame.",
            "target": "Head and top of shoulders, with a little space above the hair.",
            "rationale": "Landmarks outside the image are extrapolated, not measured."}


# ------------------------------------------------------------------------------------------------ light
def _r_light_harsh(f, inp):
    lv = f.data.get("lighting") or {}
    lr = finite(lv.get("lr_asymmetry_stops")) or 0.0
    contrast = finite(lv.get("shading_contrast_stops"))
    if abs(lr) >= 0.6:
        bright = "left" if lr > 0 else "right"
        dark = "right" if bright == "left" else "left"
        meas = (f"Light comes mainly from your {bright} side: that cheek is about {2 ** abs(lr):.1f}x as bright as the other.")
        instr = (f"Face a window (no direct sun), or add a second lamp or a white reflector on your {dark} side at about 45°, "
                 "slightly above eye level.") + _lr_words(inp)
        quant = True
    else:
        meas = "The light is hard and directional" + (f" (shadow contrast about {contrast:.1f} stops)." if contrast else ".")
        instr = "Use soft, diffuse light: face a window on an overcast day or bounce a lamp off a white wall; avoid direct sun and bare bulbs."
        quant = contrast is not None
    return {"title": "Use soft, even light", "measured": meas, "instruction": instr, "quantified": quant,
            "target": "Two diffuse sources at ±45°, slightly above eye level (or a window in front of you).",
            "rationale": "Shadows can be read as contours or asymmetry and hide skin texture; landmark geometry of eyes, "
                         "nose and lips is much less affected (quality team lighting sweep)."}


def _r_light_overhead(f, inp):
    return {"title": "Avoid light from directly above",
            "measured": "The main light comes from high above, shadowing the eye sockets and under the nose.",
            "instruction": "Turn off or move away from ceiling lights directly overhead; face a window or place a lamp in front of you at about eye height.",
            "target": "Main light in front of you, at or slightly above eye level.",
            "rationale": "Overhead light exaggerates under-eye darkness and hollows and makes eyelid contours harder to see."}


def _r_light_below(f, inp):
    return {"title": "Avoid light from below", "measured": "The light comes from below (e.g., a screen or desk lamp).",
            "instruction": "Light your face from the front at or slightly above eye level.",
            "target": "Main light in front of you, at or slightly above eye level.",
            "rationale": "Light from below inverts the usual shading of cheekbones and jaw."}


def _r_light_under_eye(f, inp):
    return {"title": "Under-eye area looks dark in this light",
            "measured": "The area under your eyes is much darker than your cheeks in this photo (this may be the light or natural colouring).",
            "instruction": "Use light from in front at eye level so under-eye evaluation is not driven by shadows.",
            "rationale": "Light from above casts shadows under the brows and eyes."}


def _r_backlit(f, inp):
    st = finite(((f.data.get("issues") or [{}])[0].get("evidence") or {}).get("backlight_ratio_stops"))
    return {"title": "Don't stand with a bright light behind you", "quantified": st is not None,
            "measured": "The background is much brighter than your face" + (f" (about {st:.1f} stops)." if st else "."),
            "instruction": "Turn around so the window or light falls on your face, or move away from the bright background.",
            "target": "Light falling on your face from the front; background no brighter than your face.",
            "rationale": "Backlight under-exposes the face and hides contours."}


def _r_exposure(f, inp):
    over = any("over" in (i.get("type") or "") or "highlight" in (i.get("id") or "") for i in f.data.get("issues", []))
    ev = f.data.get("exposure") or {}
    frac = finite(ev.get("skin_clip_high_frac" if over else "skin_clip_low_frac"))
    meas = ("Parts of your face are over-exposed (burnt out)" if over else "Your face is under-exposed (too dark)")
    if frac:
        meas += f": about {100 * frac:.0f}% of the facial skin is clipped."
    return {"title": "Expose for your face", "measured": meas, "quantified": bool(frac),
            "instruction": ("Move out of direct sun / away from a strong lamp, or tap your face and lower the exposure slider." if over
                            else "Add light in front of you, or tap your face to brighten the exposure."),
            "target": "Even, diffuse frontal light; no clipped skin.", "rationale": "Clipped skin hides shape and colour."}


def _r_colour_cast(f, inp):
    ev = (f.data.get("issues") or [{}])[0].get("evidence") or {}
    direction = ev.get("cast_direction") or "coloured"
    return {"title": "Use neutral light", "measured": f"The light gives your skin a {direction} cast" + (" (suspected)." if f.detection == "suspected" else "."),
            "instruction": "Use daylight only (turn off warm room lights), or hold a grey card in one photo.",
            "target": "Single daylight-coloured light source.",
            "rationale": "Skin, lip and hair colour cannot be judged under coloured or mixed light; geometry is unaffected."}


def _r_specular(f, inp):
    return {"title": "Reduce shine", "measured": "Shiny highlights cover part of the facial skin.",
            "instruction": "Use softer light and blot the forehead/nose with a tissue or blotting paper before the photo.",
            "rationale": "Shine hides skin texture and colour where it falls."}


def _r_colour_processing(f, inp):
    return {"title": "Use an unfiltered colour photo", "measured": "Colours look processed (filter, grayscale or extreme saturation).",
            "instruction": "Turn off filters and use the standard Photo mode.", "rationale": "Colour evaluations need unprocessed colours."}


# ------------------------------------------------------------------------------------------------ integrity
def _r_compression(f, inp):
    return {"title": "Share the original file", "measured": "This image looks compressed or re-shared (e.g., sent through a messaging app, screenshot or upscaled).",
            "instruction": "Import the original from your camera roll (AirDrop/Files/'export original'), not a screenshot or chat copy.",
            "target": "Original camera file.", "rationale": "Compression erases skin texture and blurs fine edges."}


def _r_noise(f, inp):
    return {"title": "Add light to reduce noise", "measured": "The image is noisy (low light).",
            "instruction": "Take the photo in brighter light (near a window in daytime).",
            "rationale": "Noise hides skin texture and makes edges less precise."}


def _r_filter(f, inp):
    return {"title": "Turn off beauty mode and filters",
            "measured": "This photo may have skin smoothing or a beauty filter applied.",
            "instruction": "Turn off beauty/retouch/portrait effects and use the standard Photo mode.",
            "target": "Unprocessed photo.", "rationale": "Smoothing and reshaping filters change skin texture and sometimes face shape."}


def _r_edited(f, inp):
    return {"title": "Use an unedited original", "measured": "This photo may have been edited or reshaped.",
            "instruction": "Please use the original photo straight from the camera.",
            "target": "Original camera file.", "rationale": "Reshaping edits change the very proportions being measured."}


def _r_resolution_texture(f, inp):
    return {"title": "More detail for skin texture (optional)",
            "measured": "There is not enough detail in this photo for skin-texture assessment.",
            "instruction": "For skin texture, use the 3x-5x camera at about 1.5 m in good light and hold still.",
            "rationale": "Pore-scale texture needs several pixels per millimetre (spec I27, threshold to be calibrated)."}


def _r_generic(f, inp):
    lbl = f.factor.replace("_", " ")
    return {"title": f"Check {lbl}", "measured": f"{lbl.capitalize()} was flagged in this photo.",
            "instruction": "Retake following the standard setup.", "target": TARGET_FRONTAL,
            "rationale": "Flagged by the quality assessment."}
