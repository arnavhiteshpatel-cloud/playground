"""Machine-readable capture plan for the app's live capture assistant (spec part f.1 / f.2).

All gate values are the photography team's initial defaults (ROBUSTNESS_SPEC_DRAFT part f.2, marked [TBC] there);
the plan only *personalises* which views are still needed, in which order, and which gates deserve emphasis for
this user (from what was measured in the photos already provided). The assistant must treat every value as a
default that the validation team may change.
"""
from __future__ import annotations

PLAN_VERSION = "capture_plan_v1"

GATES = {
    "single_face": {"required": True, "basis": "[S:ofiq]"},
    "ipd_px": {"preferred_min": 180, "hard_min": 90, "basis": "spec I17 [S:merkle_2022]; [DERIVED]"},
    "profile_face_height_px": {"min": 400, "basis": "spec f.2 [TBC]"},
    "distance_m": {"target": 1.5, "ok_min": 1.2, "ok_max": 2.5, "warn_below": 1.2, "block_below": 0.7,
                   "basis": "spec f.2 / I01 [DERIVED; TBC]: nose:face bias ~6.5-8% at 1.2 m, ~4-5% at 2 m"},
    "field_angle_deg": {"max": 10, "basis": "spec I03 [DERIVED; TBC]"},
    "roll_deg": {"max": 3, "basis": "spec f.2 [S:mediapipe_facemesh_v2_card]"},
    "expression_median_5_frames": {"smile_max": 0.2, "jaw_open_max": 0.1, "blink_max": 0.3, "squint_max": 0.3,
                                   "brow_max": 0.25, "basis": "spec f.2 [S:mediapipe_blendshape_v2_card] MAD~0.2 -> medians"},
    "gaze": {"eye_look_max": 0.3, "frontal_only": True, "basis": "spec f.2 [TBC]"},
    "stability": {"landmark_speed_max_pct_ipd_per_frame": 0.5, "hold_s": 0.5, "basis": "spec f.2 [TBC]"},
    "sharpness": {"vol_vs_max_last_2s": 0.8, "absolute_floor": "TBC", "basis": "spec f.2 [S:pech_pacheco_2000]; [TBC]"},
    "exposure": {"clipped_skin_max_frac": 0.01, "skin_median": "mid-range", "basis": "spec f.2 [TBC]"},
    "lighting_balance": {"lr_cheek_ratio_range": [0.67, 1.5], "frontal_only": True, "basis": "spec f.2 / I23 [TBC]"},
    "occlusion": {"unoccluded": ["brows", "eyes", "nose", "mouth", "jaw_outline", "ears_in_profile"],
                  "glasses": "off", "basis": "spec f.2 [TBC]"},
}

# yaw_tol_deg = auto-capture gate (spec f.2: frontal ±2°, oblique/profile target ±3°);
# accept_tol_deg = acceptance window for an imported photo (spec f.1: frontal ≤3°; 3/4 views at 30° (D-023: frontal measurements are excluded from 35°, and multi-view 3D benefits up to ~40°); profile 85-95°)
VIEWS = [
    {"id": "frontal", "target_yaw_deg": 0, "yaw_tol_deg": 2, "accept_tol_deg": 3, "pitch_tol_deg": 2, "burst": 5, "required": True,
     "primary_measurements": "M1-M6, M9-M11 (frontal ratios, angles, eye shape, symmetry, skin)"},
    {"id": "three_quarter_left", "target_yaw_deg": 30, "yaw_tol_deg": 3, "accept_tol_deg": 5, "pitch_tol_deg": 3, "burst": 3,
     "required": False, "primary_measurements": "cheek/jaw contour, nasal dorsum, multi-view 3D fit"},
    {"id": "three_quarter_right", "target_yaw_deg": -30, "yaw_tol_deg": 3, "accept_tol_deg": 5, "pitch_tol_deg": 3, "burst": 3,
     "required": False, "primary_measurements": "cheek/jaw contour, nasal dorsum, multi-view 3D fit"},
    {"id": "profile_left", "target_yaw_deg": 90, "yaw_tol_deg": 3, "accept_tol_deg": 5, "pitch_tol_deg": 3, "burst": 3, "required": False,
     "primary_measurements": "profile angles (nasolabial, nasofrontal, mentolabial), chin projection, E-line"},
    {"id": "profile_right", "target_yaw_deg": -90, "yaw_tol_deg": 3, "accept_tol_deg": 5, "pitch_tol_deg": 3, "burst": 3,
     "required": False, "primary_measurements": "profile angles, symmetry of profile"},
    {"id": "frontal_smile", "target_yaw_deg": 0, "yaw_tol_deg": 2, "accept_tol_deg": 3, "pitch_tol_deg": 2, "burst": 3, "required": False,
     "expression": "natural smile", "primary_measurements": "smile measurements only"},
]

FACTOR_GATE = {"distance": "distance_m", "lens": "distance_m", "yaw": "views.yaw_tol_deg", "pitch": "views.pitch_tol_deg",
               "roll": "roll_deg", "resolution": "ipd_px", "blur": "sharpness", "light_harsh": "lighting_balance",
               "light_overhead": "lighting_balance", "backlit": "exposure", "exposure": "exposure",
               "smile": "expression_median_5_frames", "open_mouth": "expression_median_5_frames",
               "eyes_closed": "expression_median_5_frames", "squint": "expression_median_5_frames",
               "brow": "expression_median_5_frames", "gaze": "gaze", "hair": "occlusion", "glasses": "occlusion",
               "object": "occlusion", "cropped": "single_face", "off_centre": "field_angle_deg"}

CHECKLIST = {
    "glasses": "Glasses off (an optional extra frontal shot with glasses can follow).",
    "hair": "Hair tied back: hairline, brows, ears and jawline visible.",
    "filter": "Beauty mode, filters and portrait effects off; standard Photo mode.",
    "edited": "Use the camera directly (no editing apps).",
    "compression": "Keep the original files (no screenshots or messaging-app copies).",
    "intrinsics": "Keep the original files so lens data are preserved.",
    "light_harsh": "Soft light from the front or two lamps at ±45° slightly above eye level.",
    "light_overhead": "No ceiling light directly overhead; light in front at eye height.",
    "backlit": "No bright window behind you.",
    "colour_cast": "Daylight only (warm room lights off) or a grey card in one shot.",
    "object": "Hands and objects away from the face.",
    "distance": "Phone on a shelf/tripod 1.5-2 m away at eye level, rear camera 2x-3x, 3-s timer or voice shutter.",
}


def build(findings_ranked: list, view_status: dict, fusion_available: bool, measured_summary: dict) -> dict:
    """findings_ranked: [(factor, ev, data)] in priority order; view_status: {view_id: {"status", "reason", "ev"}}."""
    views = []
    for v in VIEWS:
        st = view_status.get(v["id"], {"status": "needed" if v["required"] else "optional", "reason": None, "ev": 0.0})
        views.append({**v, **st})
    order = {"retake": 0, "needed": 1, "recommended": 2, "optional": 3, "have": 4}
    views.sort(key=lambda v: (order.get(v["status"], 5), -(v.get("ev") or 0.0)))
    emphasis = []
    seen = set()
    for factor, ev, data in findings_ranked:
        gate = FACTOR_GATE.get(factor)
        if gate and gate not in seen and ev > 0:
            seen.add(gate)
            emphasis.append({"gate": gate, "factor": factor, "measured": measured_summary.get(factor),
                             "expected_value": round(float(ev), 3)})
    checklist = [CHECKLIST[f] for f, _, _ in findings_ranked if f in CHECKLIST]
    if CHECKLIST["distance"] not in checklist:
        checklist.append(CHECKLIST["distance"])
    return {
        "version": PLAN_VERSION,
        "basis": "research/photography/ROBUSTNESS_SPEC_DRAFT.md part (f); every threshold is an initial default [TBC]",
        "state_machine": ["SETUP", "ALIGN", "HOLD", "CAPTURE", "VERIFY"],
        "setup": {"distance_m": GATES["distance_m"], "camera": "rear camera 2x-5x preferred; 1x + crop acceptable if ipd_px >= 180",
                  "lens_height": "eye level", "orientation": "portrait",
                  "light": "window in front (no direct sun) or two similar lamps at ±45° slightly above eye level; no overhead-only light; no backlight",
                  "background": "plain wall >= 0.3 m behind the head",
                  "camera_app": "standard Photo mode; beauty/retouch/filters/portrait off; tap to focus on the eyes; 3-s timer or burst",
                  "subject": "hair back, glasses off, no hat; neutral expression (lips closed, relaxed brow); look into the lens; head level"},
        "gates": GATES,
        "views": views,
        "rotate_whole_body": True,
        "pitch_calibration": {"required": True, "procedure": "look at a point at lens height with relaxed posture; store the session's neutral pitch",
                              "basis": "spec f.2 [S:lundstrom_1995][S:wozniak_2012]"},
        "personalised_emphasis": emphasis,
        "pre_capture_checklist": list(dict.fromkeys(checklist)),
        "video_option": {"recommended": bool(view_status.get("_video", {}).get("recommended")),
                         "protocol": "camera fixed at eye level 1.5 m; start at left profile, turn slowly to right profile over 12-18 s "
                                     "(10-15°/s) with a neutral face, then a slow ±15° nod",
                         "max_turn_rate_deg_s": 15, "basis": "spec f.1 [DERIVED formulas.md §10]",
                         "note": None if fusion_available else "multi-frame fusion is not available in this engine build; "
                                                               "frames are analysed individually and the best one is used"},
        "voice_prompts": True,
        "ux": "one instruction at a time; large arrows and colour border; tone when HOLD starts; shutter sound on capture",
    }
