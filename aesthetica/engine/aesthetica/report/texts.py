"""Fixed wording used by every export format (one source of truth so PDF and HTML say the same thing)."""
from __future__ import annotations

REGION_NAMES = {
    "overall": "Overall proportions", "upper_face": "Upper face", "forehead": "Forehead", "hairline": "Hairline",
    "temples": "Temples", "brows": "Eyebrows", "eyes": "Eyes", "periorbital": "Eye surroundings",
    "midface": "Midface", "cheekbones": "Cheekbones", "nose": "Nose", "philtrum": "Philtrum", "lips": "Lips",
    "mouth": "Mouth", "chin": "Chin", "jaw": "Jaw", "lower_face": "Lower face", "profile": "Profile",
    "skin": "Skin", "hair": "Hair", "facial_hair": "Facial hair", "ears": "Ears", "neck": "Neck", "smile": "Smile",
}
REGION_ORDER = list(REGION_NAMES)

EVIDENCE_CLASSES = {
    1: ("E1", "Measurable", "directly measurable characteristic"),
    2: ("E2", "Supported", "statistically supported attractiveness association"),
    3: ("E3", "Preference", "subjective / variable preference"),
    4: ("E4", "Convention", "community-specific convention"),
    5: ("E5", "Unsupported", "speculative, unsupported or contradicted"),
}

RELIABILITY_LABELS = {
    "high": "High", "moderate": "Moderate", "low": "Low", "unusable": "Unusable", "unavailable": "Unavailable",
    None: "Unknown",
}

STATUS_TEXT = {
    "measured": "Measured", "corrected": "Corrected", "estimated": "Estimated", "not_measurable": "Not measurable",
}

ANALYSIS_STATUS = {
    "complete": ("Complete", "All analysis stages ran on usable input."),
    "partial": ("Partial", "Some analysis stages were unavailable or some inputs were unusable; the sections "
                           "below say exactly what is missing."),
    "qualitative_only": ("Qualitative only", "No numeric score is given for this analysis; measurements and "
                                             "observations are reported with their reliability."),
    "insufficient": ("Insufficient input", "No analysable face was found, so no measurements or score exist."),
    "failed": ("Failed", "The analysis did not complete."),
}

SEVERITY_ORDER = {"critical": 0, "major": 1, "moderate": 2, "minor": 3, "info": 4}
DETECTION_TEXT = {"measured": "Measured", "reliable_detection": "Reliable detection",
                  "suspected": "Suspected (indicator only)"}

CONVENTION_STATEMENT = (
    "Any 1-10 scale, its percentile anchors, tier names and tier boundaries are conventions chosen for "
    "interpretability, not scientific facts. A score estimates how a defined reference panel would rate this "
    "photo on average; individual people's tastes differ substantially (a single rater typically shares only "
    "about a third of their rating variance with the panel consensus).")
NO_FRAMEWORK_STATEMENT = (
    "No rating framework was selected for this analysis, so no tier is shown. Measurements are descriptive and "
    "are compared, where available, with published population averages - which are context, not ideals.")
REFERENCE_NORMS_NOTE = (
    "Grey bands show the range of published population means (with one SD where published) from direct "
    "anthropometry or photogrammetry of named populations. They are descriptive context, not targets; "
    "photo-based landmark proxies can differ systematically from caliper or 3D measurements.")
PRECISION_CHART_NOTE = (
    "Where no published reference exists, the chart instead spans ±2.5 typical between-face standard deviations "
    "(development estimate), showing how precise the value is relative to how much faces differ.")
PRIVACY_STATEMENT = (
    "This report was generated entirely on this device by the Aesthetica engine. No photo, landmark or result "
    "was sent over a network.")

STANDARD_LIMITATIONS = [
    "A photograph is a 2D projection of a 3D face: camera distance, lens, head angle, expression and light change "
    "measured proportions, sometimes as much as real differences between people do.",
    "Landmarks are placed by a learned model on soft tissue; bony landmarks (e.g. true gonial angle, zygion) can "
    "only be approximated and depth (z) is estimated, not observed.",
    "Uncertainty intervals cover landmark scatter and modelled pose/scale effects; they do not cover every "
    "systematic model error, so treat them as lower bounds.",
    "Published norms are population-, sex- and age-specific; comparisons are context, not judgements.",
    "Attractiveness judgements vary between people and cultures; no measurement or score describes worth, health "
    "or personality.",
]

ISSUE_TITLES = {
    "pose.yaw": "Head turned sideways", "pose.pitch": "Head tilted up/down", "pose.roll": "Head tilted sideways",
    "camera.close_distance": "Camera too close (perspective)", "light.overhead": "Overhead light",
    "light.harsh_side": "Harsh side light", "light.harsh": "Harsh light", "light.from_below": "Light from below",
    "light.backlit": "Back-lit", "light.colour_cast": "Colour cast", "light.specular": "Shine / specular highlights",
    "light.under_eye_shadow": "Under-eye shadow", "occlusion.hair": "Hair covering the face",
    "occlusion.glasses": "Glasses", "occlusion.sunglasses": "Sunglasses", "occlusion.beard": "Beard covers outline",
    "occlusion.facial_hair": "Facial hair", "occlusion.moustache": "Moustache", "occlusion.object": "Object in front of the face",
    "occlusion.cropped": "Face cropped by the frame", "occlusion.self": "Part of the face hidden by pose",
    "occlusion.ears": "Ears hidden", "resolution.low": "Low resolution", "integrity.blur": "Blur",
    "integrity.motion_blur": "Motion blur", "integrity.compression": "Compression artefacts",
    "integrity.jpeg_compression": "JPEG compression", "integrity.noise": "Image noise",
    "integrity.upscaled": "Upscaled image", "integrity.edited": "Signs of editing",
    "integrity.edited_metadata": "Editing software in metadata", "integrity.beauty_app_metadata": "Beauty app in metadata",
    "integrity.skin_smoothing": "Possible skin smoothing", "integrity.warp": "Possible geometric warp",
    "integrity.screenshot": "Screenshot", "integrity.recompression": "Re-compressed image",
    "integrity.landmark_precision": "Low landmark precision", "exposure.under": "Under-exposed",
    "exposure.over": "Over-exposed", "exposure.highlight_clipping": "Clipped highlights",
    "exposure.shadow_clipping": "Clipped shadows", "colour.grayscale": "Black-and-white image",
    "colour.oversaturated": "Over-saturated colour", "colour.desaturated": "Desaturated colour",
    "framing.multiple_faces": "Several faces in the photo", "framing.tight": "Tight framing",
    "view.no_profile": "No profile view", "view.profile_not_visible": "Profile not visible",
}

# General capture advice by issue type prefix (used only when no personalised guidance is available; based on the
# capture protocol in research/photography/ROBUSTNESS_SPEC_DRAFT.md part f and the clinical photography sources).
GENERAL_ADVICE = [
    ("pose.yaw", "Face the camera squarely: nose pointing at the lens, both ears equally visible."),
    ("pose.pitch", "Keep the camera at eye level and the head level (chin neither raised nor tucked)."),
    ("pose.roll", "Keep the head upright: eyes level with the horizon of the frame."),
    ("camera.close_distance", "Use the rear camera from about 1.5-2 m (arm's length is too close); zoom optically "
                              "or crop afterwards instead of moving closer."),
    ("light.overhead", "Face a window or diffuse light at head height; avoid ceiling spotlights directly above."),
    ("light.harsh", "Use soft, even light from in front (e.g. facing a window on an overcast day)."),
    ("light.from_below", "Move the light source to eye level or slightly above, in front of you."),
    ("light.backlit", "Turn so the main light falls on your face rather than behind you."),
    ("light.colour_cast", "Use a single light type (daylight or white light); avoid mixed warm/cool light."),
    ("light.specular", "Reduce shine (blot the skin) and use diffuse light."),
    ("light.under_eye", "Use frontal diffuse light at eye height to avoid shadows under the brows and eyes."),
    ("occlusion.hair", "Pull hair back from the forehead, temples, brows and ears (clip or tie it)."),
    ("occlusion.glasses", "Remove glasses for the analysis photo."),
    ("occlusion.sunglasses", "Remove sunglasses."),
    ("occlusion.beard", "Note: a beard hides the jaw outline; jaw measurements stay uncertain while it is present."),
    ("occlusion.facial_hair", "Facial hair hides underlying contours; related measurements stay uncertain."),
    ("occlusion.moustache", "A moustache hides the upper lip outline; lip measurements stay uncertain."),
    ("occlusion.object", "Keep hands, phone and other objects away from the face."),
    ("occlusion.cropped", "Frame the photo so the whole head, ears and neck are inside it with some margin."),
    ("occlusion.self", "Use a frontal photo for frontal measurements and a true side photo for profile ones."),
    ("resolution", "Use the full-resolution original from the camera (not a screenshot or messaging-app copy)."),
    ("integrity.blur", "Hold the camera still or use a timer/tripod, and make sure the face is in focus."),
    ("integrity.motion_blur", "Hold still and use more light so the camera can use a shorter exposure."),
    ("integrity.compression", "Use the original file rather than a compressed copy."),
    ("integrity.jpeg", "Use the original file rather than a compressed copy."),
    ("integrity.recompression", "Use the original file rather than a re-saved copy."),
    ("integrity.noise", "Use more light so the camera needs less amplification (lower ISO)."),
    ("integrity.upscal", "Use the original-resolution file; enlarging an image does not add detail."),
    ("integrity.screenshot", "Use the original photo file instead of a screenshot."),
    ("integrity.edited", "Use an unedited original photo (no filters, retouching or beauty mode)."),
    ("integrity.beauty", "Turn off beauty/retouch modes and use an unedited original photo."),
    ("integrity.skin_smoothing", "Turn off beauty/retouch modes and use an unedited original photo."),
    ("integrity.warp", "Use an unedited original photo (no reshaping or liquify edits)."),
    ("integrity.landmark_precision", "Use a sharper, larger, evenly lit frontal photo."),
    ("exposure", "Adjust lighting so the face is neither too dark nor washed out (tap to expose on the face)."),
    ("colour.grayscale", "Use a colour photo; skin and colour analyses need colour."),
    ("colour", "Use the camera's standard colour mode without filters."),
    ("framing.multiple_faces", "Make sure only your face is in the photo."),
    ("framing", "Leave some space around the head in the frame."),
    ("expression", "Use a relaxed neutral expression: lips closed, eyes open, looking into the lens."),
    ("view", "Add a true side (profile) photo for profile measurements."),
]


def general_advice(issue_type: str) -> str | None:
    t = issue_type or ""
    best = None
    for prefix, text in GENERAL_ADVICE:
        if t.startswith(prefix) and (best is None or len(prefix) > len(best[0])):
            best = (prefix, text)
    return best[1] if best else None


def issue_title(issue: dict) -> str:
    t = str(issue.get("type") or issue.get("id") or "issue")
    iid = str(issue.get("id") or "")
    base = ISSUE_TITLES.get(t)
    if base is None:
        for k, v in ISSUE_TITLES.items():
            if t.startswith(k):
                base = v
                break
    if base is None:
        base = t.replace(".", " ").replace("_", " ").capitalize()
    # e.g. occlusion.hair.forehead -> "Hair covering the face (forehead)"
    if iid.startswith(t + ".") and len(iid) > len(t) + 1:
        base += f" ({iid[len(t) + 1:].replace('_', ' ')})"
    return base


def evidence_label(c) -> tuple[str, str]:
    """('E2', 'Supported') or ('-', 'Pending review')."""
    try:
        c = int(c)
    except (TypeError, ValueError):
        return ("-", "Pending review")
    if c in EVIDENCE_CLASSES:
        return EVIDENCE_CLASSES[c][0], EVIDENCE_CLASSES[c][1]
    return ("-", "Pending review")
