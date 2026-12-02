"""analyze_profile(): lateral-view analysis orchestrator (silhouette -> head frame -> landmarks -> measurements).

See research/profile/README.md for methods, validation and limitations.
"""
from __future__ import annotations

import time
from typing import Optional

import numpy as np

from aesthetica.types import CameraPose, FaceObservation, ImageInput, QualityIssue
from . import curve as C
from . import ear as EAR
from . import flags as F
from . import gates as GATE
from . import landmarks as PL
from . import measures as M
from . import silhouette as S
from .result import ProfileLandmark, ProfileResult

DEFAULTS = {
    "tta": 3,                         # silhouette passes (1 = no TTA); crop jitter in scale/position
    "refine": "edge+grabcut",         # "edge+grabcut" (default) | "edge" | "none"
    "facial_angle_prior_deg": 91.0,   # Holdaway soft-tissue facial angle (FH to n'-pg'), population norm
    "facial_angle_prior_sd": 4.5,     # deg; population SDs 3.4-4.6 reported in later samples (README)
    "pitch_iters": 3,
    "mc_jitter": 6,                   # along-contour jitter draws per pass
    "along_sd_floor_mm": 0.25,
    "face_height_prior_mm": 117.0,    # n'-me' height used only to size search windows (not reported)
    "mm_per_px": None,                # absolute scale if known (e.g. from a calibrated multi-view fusion)
    "scale_source": None,
    "assume_nhp": False,              # True: image vertical is the true vertical (natural head position photo)
    "min_face_height_px": 90.0,       # n'-me' below this -> refuse (too small; renders: n'-me' ~105 px still OK)
    "max_abs_pitch_deg": 30.0,        # |estimated head pitch| above this -> refuse (implausible frame)
    "lateral_min_mp_yaw_deg": 35.0,   # MediaPipe |yaw| below this counts as (weak) evidence against a lateral view
    "min_nasal_protrusion_mm": 9.5,   # prn protrusion from the outline within +-25 mm arc; London 3/4 views 3.6-8.2,
    "strong_nasal_protrusion_mm": 12.0,  # profiles 12.3-22 (24 dev images); renders 60-110 deg yaw: 10.9-16.5
    # ear-based residual-yaw cue: r = (x(n') - x(ear_pt)) / (n'-sn height) ~ a cos(d) - b sin(d), d = yaw - 90.
    # a: reference ratio at a true profile (population median from the London profile photos, dev-tuned; stored in
    # sd_calibration.json "ear_yaw"), b = lateral ear offset / nasal height (~70 / 52 mm).
    "ear_ratio_ref": None, "ear_ratio_ref_sd": None, "ear_b": 1.35,
    "max_abs_yaw_offset_deg": 20.0,   # estimated |yaw - 90| beyond this -> refuse (not lateral enough)
    "detect_ear": True,
    "use_ear_yaw_cue": False,         # experimental: the ear heuristic jumps between concha and cast shadow (README)
    "frontal_skin_both_sides": 0.45,  # face-skin fraction on BOTH head-outline sides above this -> frontal/oblique
    "pitch_override_deg": None,       # known head pitch (chin-down +) relative to the image, e.g. from multi-view fusion
    "pitch_override_sd": 2.0,
    "yaw_offset_override_deg": None,  # known residual yaw (yaw - 90, deg): AP coordinates are de-foreshortened
    "yaw_offset_override_sd": 2.0,
}
TTA_JITTER = [None, {"scale": 0.92, "dx": 0.03, "dy": -0.02}, {"scale": 1.08, "dx": -0.03, "dy": 0.02},
              {"scale": 0.96, "dx": -0.02, "dy": -0.03}, {"scale": 1.05, "dx": 0.025, "dy": 0.03},
              {"scale": 0.9, "dx": 0.0, "dy": 0.04}, {"scale": 1.1, "dx": 0.0, "dy": -0.04},
              {"scale": 1.0, "dx": 0.04, "dy": 0.0}]

# Per-measure SD calibration (multiplier on the TTA+flatness spread) and floors, fitted on development renders
# (research/profile/results/sd_calibration.json; see README). Defaults used if that file is absent.
SD_INFLATION_DEFAULT = {"_default": 1.0}

LANDMARK_FIDELITY = {
    # basis: development renders at 85-95 deg yaw (median / p90 error vs GT, mm; README section 4.2) and the London
    # left-right agreement: good = median <= 0.7 mm and p90 <= 1.2 mm; approximate = median <= 2 mm; poor = worse
    "g": "approximate", "n": "good", "prn": "good", "c": "approximate", "sn": "good", "ls": "good",
    "sto": "good", "li": "good", "sl": "approximate", "pg": "good", "gn": "approximate", "me": "poor",
    "cer": "approximate", "nk": "poor",
}


def _alpha(opts):
    return float(opts["facial_angle_prior_deg"]) - 90.0


def _face_arc(canon: np.ndarray, labels: np.ndarray, unit: float):
    """Arc-length interval of the contour that may hold the nasal tip: the longest run of face-skin labels
    (gaps < 15 mm bridged), extended by 10 mm."""
    if labels is None or len(labels) != len(canon):
        return None
    s = C.arclength(canon)
    f = labels == "face"
    if not f.any():
        return None
    idx = np.nonzero(f)[0]
    runs = []
    a = idx[0]; b = idx[0]
    for i in idx[1:]:
        if s[i] - s[b] > 15 * unit:
            runs.append((a, b)); a = i
        b = i
    runs.append((a, b))
    a, b = max(runs, key=lambda r: s[r[1]] - s[r[0]])
    return (s[a] - 10 * unit, s[b] + 10 * unit)


def _landmarks_with_pitch(canon: np.ndarray, unit: float, opts: dict, fixed_pitch: Optional[float] = None,
                          labels: Optional[np.ndarray] = None):
    """Iteratively estimate the head pitch (facial-line prior) and locate landmarks in the head frame.
    Returns (ProfileLandmarks in head frame, pitch_deg, centre, unit)."""
    ctr = canon.mean(0)
    arc = _face_arc(canon, labels, unit)
    pitch = 0.0 if fixed_pitch is None else float(fixed_pitch)
    lm = None
    guessed = False
    for it in range(int(opts["pitch_iters"]) + 1 if fixed_pitch is None else 1):
        Pf = C.rotate(canon, -np.radians(pitch), ctr)
        lm = PL.locate(Pf, unit, prn_arc=arc)
        if "n" in lm.hits and "me" in lm.hits:
            h = abs(lm.hits["me"].xy[1] - lm.hits["n"].xy[1])
            if h > 10:
                unit = h / float(opts["face_height_prior_mm"])
        if fixed_pitch is not None:
            break
        if "pg" not in lm.hits and "n" in lm.hits and "prn" in lm.hits and not guessed:
            # the lip/chin extrema are frame dependent: with a strongly tilted head (or receding chin) pogonion is
            # not a local maximum of x in the image frame. Initial frame from the line n' -> contour point 80 mm
            # (arc) below the nasal tip (approximately the soft-tissue chin), then iterate as usual.
            guessed = True
            ip = lm.hits["prn"].index
            k = int(np.searchsorted(lm.s, lm.s[ip] + 80.0 * unit))
            if k < len(lm.curve):
                n = lm.hits["n"].xy; q = lm.curve[k]
                beta = np.degrees(np.arctan2(q[0] - n[0], q[1] - n[1]))
                pitch += _alpha(opts) - beta
                continue
        if "n" in lm.hits and "pg" in lm.hits:
            n = lm.hits["n"].xy; pg = lm.hits["pg"].xy
            beta = np.degrees(np.arctan2(pg[0] - n[0], pg[1] - n[1]))
            step = _alpha(opts) - beta
            pitch += step
            if abs(step) < 0.05:
                Pf = C.rotate(canon, -np.radians(pitch), ctr)
                lm = PL.locate(Pf, unit, prn_arc=arc)
                break
        else:
            break
    if fixed_pitch is None and lm is not None:
        Pf = C.rotate(canon, -np.radians(pitch), ctr)
        lm = PL.locate(Pf, unit, prn_arc=arc)
    return lm, pitch, ctr, unit


def _to_image(q: np.ndarray, pitch: float, ctr: np.ndarray, facing: int, W: int) -> np.ndarray:
    p = C.rotate(np.atleast_2d(q), np.radians(pitch), ctr)
    if facing < 0:
        p = p.copy()
        p[:, 0] = W - p[:, 0]
    return p


def _refuse(img, status, reasons, view=None, facing=None, conf=0.0, meta=None):
    return ProfileResult(input_id=getattr(img, "input_id", "img"), status=status, facing=facing,
                         facing_confidence=conf, view=view or {"lateral": False}, head_pitch={},
                         silhouette_px=np.zeros((0, 2)), landmarks={}, measurements=[], quality_issues=[],
                         flags={}, scale={"mm_per_px": None, "known": False, "source": None},
                         reasons=list(reasons), meta=meta or {})


def analyze_profile(img: ImageInput, face: Optional[FaceObservation] = None, pose: Optional[CameraPose] = None,
                    options: Optional[dict] = None) -> ProfileResult:
    """Lateral-view analysis of one image.

    img: ImageInput (rgb after EXIF orientation). face/pose: optional MediaPipe observation and camera pose for the
    same image (MediaPipe usually fails beyond ~70-75 deg yaw; when it succeeds it is used as lateral-view evidence).
    options: see DEFAULTS. Never raises for image content problems. Status "not_a_profile" (no positive evidence
    of an upright lateral head: frontal/oblique/upside-down/back-of-head views, objects) or "failed" (technical:
    segmentation failure, face too small) carry reasons and NO landmarks or measurements.
    """
    t0 = time.time()
    opts = dict(DEFAULTS)
    opts.update(options or {})
    rgb = np.ascontiguousarray(img.rgb[..., :3])
    H, W = rgb.shape[:2]
    input_id = getattr(img, "input_id", "img")
    view = {"lateral": None, "yaw_offset_deg": None, "yaw_sd_deg": None, "evidence": {}}

    # ------------------------------------------------------------------ MediaPipe evidence (weak)
    # On real profile photos (London set, 80 images) MediaPipe still returned a "face" for ~50 %, with yaw either
    # saturated at ~42-57 deg or a spurious fit near 0 deg; on renders it found faces only up to 70 deg yaw. So a
    # detection does not mean "not a profile", and a small MediaPipe yaw is only believed when the silhouette
    # itself does not look like a profile (see the protrusion gate below).
    mp_yaw = None
    if pose is not None and getattr(pose, "yaw", None) is not None and np.isfinite(pose.yaw):
        mp_yaw = float(pose.yaw)
        view["evidence"]["mediapipe_yaw_deg"] = mp_yaw
    if face is not None:
        view["evidence"]["mediapipe_face_detected"] = True

    # ------------------------------------------------------------------ silhouette passes
    try:
        head = S.locate_head(rgb, face)
    except S.SilhouetteError as e:
        return _refuse(img, "not_a_profile", [f"no head silhouette: {e}"], view=view, meta={"error_code": e.code})
    passes = []
    errors = []
    ntta = max(1, int(opts["tta"]))
    for k in range(ntta):
        jit = TTA_JITTER[k % len(TTA_JITTER)]
        try:
            sil = S.extract(rgb, face, tta_jitter=jit, refine=opts["refine"], head=head, with_hair=(k == 0))
        except S.SilhouetteError as e:
            errors.append(f"pass {k}: {e}")
            if k == 0:
                return _refuse(img, "not_a_profile", [f"no head silhouette: {e}"], view=view, meta={"error_code": e.code})
            continue
        if k > 0 and sil.facing != passes[0]["sil"].facing:
            errors.append(f"pass {k}: facing disagreement")
            continue
        unit = sil.px_per_mm_guess
        fixed = 0.0 if opts["assume_nhp"] else opts["pitch_override_deg"]
        if fixed is not None:
            # first pass at pitch 0 only to obtain the scale, then the fixed frame
            _, _, _, unit = _landmarks_with_pitch(sil.anterior_canon, unit, opts, fixed_pitch=0.0, labels=sil.labels)
        lm, pitch, ctr, unit = _landmarks_with_pitch(sil.anterior_canon, unit, opts, fixed_pitch=fixed,
                                                     labels=sil.labels)
        if fixed is not None:
            pitch = float(fixed)
        passes.append({"sil": sil, "lm": lm, "pitch": pitch, "ctr": ctr, "unit": unit, "jitter": jit})
    p0 = passes[0]
    sil0, lm0 = p0["sil"], p0["lm"]
    facing = "right" if sil0.facing > 0 else "left"
    ev = sil0.facing_evidence
    if min(ev.get("face_skin_boundary_L", 0.0), ev.get("face_skin_boundary_R", 0.0)) > opts["frontal_skin_both_sides"]:
        return _refuse(img, "not_a_profile",
                       ["face skin forms both the left and the right head outline: frontal or oblique view, not a "
                        "profile"], view=dict(view, lateral=False, evidence=dict(view["evidence"], silhouette=ev)))
    if pose is not None and getattr(pose, "yaw", None) is not None and np.isfinite(pose.yaw):
        mp_facing = "right" if pose.yaw > 0 else "left"
        view["evidence"]["mediapipe_facing_agrees"] = bool(mp_facing == facing)
    if "prn" not in lm0.hits:
        return _refuse(img, "not_a_profile", ["nasal tip not found on the silhouette: not a recognisable lateral profile"]
                       + [f"{k}: {v}" for k, v in lm0.missing.items()], view=view, facing=facing,
                       conf=sil0.facing_confidence)
    unit0 = p0["unit"]
    prot_mm = float(lm0.extras.get("prn_protrusion_mm", 0.0))
    view["evidence"]["prn_protrusion_mm"] = prot_mm
    mp_not_lateral = mp_yaw is not None and abs(mp_yaw) < opts["lateral_min_mp_yaw_deg"]
    if prot_mm < opts["min_nasal_protrusion_mm"] or (mp_not_lateral and prot_mm < opts["strong_nasal_protrusion_mm"]):
        why = (f"nasal tip protrudes only {prot_mm:.1f} mm from the neighbouring outline (profiles: >= "
               f"{opts['min_nasal_protrusion_mm']:.0f} mm on development data): frontal or oblique view")
        if mp_not_lateral:
            why += f"; MediaPipe yaw {mp_yaw:.0f} deg agrees"
        return _refuse(img, "not_a_profile", [why], view=dict(view, lateral=False), facing=facing,
                       conf=sil0.facing_confidence)
    face_h = None
    size_px = None
    if "n" in lm0.hits and "me" in lm0.hits:
        face_h = abs(lm0.hits["me"].xy[1] - lm0.hits["n"].xy[1])
        size_px = face_h
    elif "n" in lm0.hits and "sn" in lm0.hits:
        size_px = abs(lm0.hits["sn"].xy[1] - lm0.hits["n"].xy[1]) / 0.45     # n'-sn ~ 0.45 of n'-me'
    if size_px is not None and size_px < opts["min_face_height_px"]:
        return _refuse(img, "failed", [f"face too small in the image for profile analysis (n'-me' ~{size_px:.0f} px "
                                       f"< {opts['min_face_height_px']:.0f} px)"], view=view, facing=facing,
                       conf=sil0.facing_confidence)
    if abs(p0["pitch"]) > opts["max_abs_pitch_deg"]:
        return _refuse(img, "not_a_profile", [f"implausible head-pitch estimate ({p0['pitch']:.0f} deg): landmark chain not "
                                       "reliable (often a mis-assigned lip/chin extremum)"]
                       + [f"{k}: {v}" for k, v in lm0.missing.items()], view=view, facing=facing,
                       conf=sil0.facing_confidence)

    # ------------------------------------------------------------------ landmarks: aggregate passes
    names = list(PL.LANDMARK_ORDER) + list(PL.PSEUDO)
    per = {k: [] for k in names}
    for p in passes:
        for k, h in p["lm"].hits.items():
            per.setdefault(k, []).append(_to_image(h.xy, p["pitch"], p["ctr"], p["sil"].facing, W)[0])
    floor_px = opts["along_sd_floor_mm"] * unit0
    landmarks = {}
    lm_img = {}
    sil_idx = {}
    A0 = sil0.anterior_px
    pitch_vals = np.array([p["pitch"] for p in passes])
    for k in PL.LANDMARK_ORDER:
        h = lm0.hits.get(k)
        if h is None or not per.get(k):
            landmarks[k] = ProfileLandmark(id=k, name=PL.LANDMARK_NAMES[k], xy=None, sd_px=None, sd_along_px=0.0,
                                           fidelity="not_available", method="", on_silhouette=True,
                                           reason=lm0.missing.get(k, "not located"))
            continue
        pts = np.asarray(per[k])
        xy = np.median(pts, axis=0)
        tta_sd = pts.std(0, ddof=1) if len(pts) > 2 else np.zeros(2)
        along = max(h.along_halfwidth / np.sqrt(3.0), floor_px)
        # along-contour direction in image coords
        Q = lm0.curve
        i = h.index
        tdir = Q[min(len(Q) - 1, i + 2)] - Q[max(0, i - 2)]
        tdir = tdir / (np.linalg.norm(tdir) + 1e-9)
        timg = C.rotate(tdir[None], np.radians(p0["pitch"]))[0]
        if sil0.facing < 0:
            timg[0] = -timg[0]
        sd = np.sqrt(tta_sd ** 2 + (along * np.abs(timg)) ** 2)
        lm_img[k] = xy
        sil_idx[k] = C.nearest_index(A0, xy)
        landmarks[k] = ProfileLandmark(id=k, name=PL.LANDMARK_NAMES[k], xy=xy, sd_px=sd, sd_along_px=float(along),
                                       fidelity=LANDMARK_FIDELITY.get(k, "approximate"), method=h.method,
                                       on_silhouette=True, reason=h.note)

    # ------------------------------------------------------------------ ear: visibility + residual-yaw cue
    ear = None
    if opts["detect_ear"]:
        try:
            ear = EAR.detect(rgb, sil0, lm0, p0["pitch"], p0["ctr"], unit0)
        except Exception as e:  # indicator only; never fatal
            ear = {"detected": False, "reason": f"ear detection error: {type(e).__name__}"}
    ear_flag = {"value": None}
    if ear is not None:
        ear_flag = {"value": bool(ear.get("detected")), "hair_fraction": ear.get("hair_fraction"),
                    "contrast": ear.get("contrast"), "reason": ear.get("reason", "")}
        if ear.get("detected"):
            cal = _sd_calibration().get("ear_yaw", {})
            a = opts["ear_ratio_ref"] if opts["ear_ratio_ref"] is not None else cal.get("ratio_ref")
            a_sd = opts["ear_ratio_ref_sd"] if opts["ear_ratio_ref_sd"] is not None else cal.get("ratio_ref_sd")
            b = float(opts["ear_b"])
            r = ear["ear_depth_ratio"]
            view["evidence"]["ear_depth_ratio"] = r
            if opts["use_ear_yaw_cue"] and a is not None and a_sd is not None:
                # solve r = a cos d - b sin d  ->  d = atan2(a, b) - asin(r / hypot(a, b))  (|d| small branch)
                rr = float(np.clip(r / np.hypot(a, b), -1, 1))
                d = float(np.degrees(np.arctan2(a, b) - np.arcsin(rr)))
                d_sd = float(np.degrees(a_sd / max(b, 1e-3)))
                view["yaw_offset_deg"] = d
                view["yaw_sd_deg"] = d_sd
                view["evidence"]["ear_yaw_model"] = {"a": a, "a_sd": a_sd, "b": b}
            xy = ear["ear_pt_img"]
            landmarks["ear"] = ProfileLandmark(
                id="ear", name="Ear point (anterior concha border; tragion proxy)", xy=np.asarray(xy),
                sd_px=np.array([6.0, 6.0]) * unit0, sd_along_px=0.0, fidelity="poor", method="ear_heuristic",
                on_silhouette=False, reason="indicator-level heuristic; ~7-8 mm from the tragion on renders")
        else:
            landmarks["ear"] = ProfileLandmark(id="ear", name="Ear point (tragion proxy)", xy=None, sd_px=None,
                                               sd_along_px=0.0, fidelity="not_available", method="ear_heuristic",
                                               on_silhouette=False,
                                               occluded_by="hair" if (ear.get("hair_fraction") or 0) > 0.3 else None,
                                               reason=ear.get("reason") or "no ear-like structure found")
    yo = view.get("yaw_offset_deg")
    if yo is not None and abs(yo) > opts["max_abs_yaw_offset_deg"] + 1.0 * (view.get("yaw_sd_deg") or 0.0):
        r = _refuse(img, "not_a_profile",
                    [f"estimated view {90 + yo:.0f} deg from frontal (ear-position cue, SD {view['yaw_sd_deg']:.0f} deg): "
                     f"too far from a true profile (needs ~{90 - opts['max_abs_yaw_offset_deg']:.0f}-"
                     f"{90 + opts['max_abs_yaw_offset_deg']:.0f} deg)"], view=dict(view, lateral=False),
                    facing=facing, conf=sil0.facing_confidence)
        return r

    # ------------------------------------------------------------------ positive evidence: upright lateral head
    gate_ok, gate_checks, gate_reasons = GATE.evaluate(sil0, lm0, p0["pitch"], p0["ctr"], unit0, ear, mp_yaw)
    view["evidence"]["profile_gate"] = gate_checks
    if not gate_ok:
        return _refuse(img, "not_a_profile", gate_reasons, view=dict(view, lateral=False), facing=facing,
                       conf=sil0.facing_confidence, meta={"profile_gate": gate_checks})

    # ------------------------------------------------------------------ mouth gap cue
    mouth_gap = None
    if "ls" in lm0.hits and "li" in lm0.hits and face_h:
        i, j = lm0.hits["ls"].index, lm0.hits["li"].index
        arc = lm0.s[j] - lm0.s[i]
        chord = np.linalg.norm(lm0.curve[j] - lm0.curve[i])
        mouth_gap = float((arc - chord) / face_h)

    # ------------------------------------------------------------------ pitch summary
    pitch_deg = float(np.median(pitch_vals))
    if opts["pitch_override_deg"] is not None and not opts["assume_nhp"]:
        pitch_sd = float(opts["pitch_override_sd"])
        pitch_src = "caller-provided pitch"
    elif opts["assume_nhp"]:
        pitch_sd = 3.0
        pitch_src = "image_vertical (natural head position assumed by caller)"
    else:
        pitch_sd = float(np.hypot(opts["facial_angle_prior_sd"], pitch_vals.std(ddof=1) if len(pitch_vals) > 2 else 0.5))
        pitch_src = "facial_line_prior (Holdaway soft-tissue facial angle)"
    head_pitch = {"deg": pitch_deg, "sd": pitch_sd, "source": pitch_src,
                  "tta_sd": float(pitch_vals.std(ddof=1)) if len(pitch_vals) > 2 else None,
                  "frame_source": "image_vertical" if opts["assume_nhp"] else
                  ("caller" if opts["pitch_override_deg"] is not None else "facial_line_prior")}

    # ------------------------------------------------------------------ flags & quality issues
    flags, issues = F.evaluate(rgb, sil0, sil_idx, lm_img, face_h, head_pitch, mouth_gap)
    flags["ear_visible"] = ear_flag
    flags["contour_end"] = {"value": sil0.stop_reason, "neck_length_below_cer_mm":
                            lm0.extras.get("neck_length_below_cer_mm")}
    flags["facing_confidence"] = {"value": float(sil0.facing_confidence), "evidence": sil0.facing_evidence}
    if sil0.facing_confidence < 0.5 or not sil0.facing_evidence.get("skin_vs_protrusion_agree", True):
        issues.append(QualityIssue(id="profile.facing", type="pose.facing_ambiguous", severity="minor",
                                   detection="suspected", evidence=sil0.facing_evidence, affected_regions=["profile"],
                                   affected_measurements=[], impact="Facing direction cues disagree."))
    if mp_yaw is not None and abs(mp_yaw) < opts["lateral_min_mp_yaw_deg"]:
        issues.append(QualityIssue(
            id="profile.mediapipe_disagrees", type="pose.view_disagreement", severity="minor", detection="suspected",
            evidence={"mediapipe_yaw_deg": mp_yaw, "prn_protrusion_mm": prot_mm}, affected_regions=["profile"],
            affected_measurements=[],
            impact="MediaPipe reported a near-frontal pose but the silhouette shows a profile-like nasal "
                   "protrusion; MediaPipe fits on profile photos are often spurious, the silhouette is trusted."))

    # ------------------------------------------------------------------ measurement gates
    gates = {}
    lowrel = {}
    hf = flags.get("hair_over_forehead", {})
    if hf.get("value"):
        why = "hair forms the forehead/glabella outline"
        if hf.get("at_glabella") or hf.get("at_nasion"):
            for mid in ("facial_convexity_angle_deg", "nasofrontal_angle_deg", "nasofacial_angle_deg",
                        "total_facial_convexity_angle_deg", "thirds_mid_to_lower_ratio", "forehead_inclination_deg"):
                gates[mid] = why
        else:
            gates["forehead_inclination_deg"] = why
    bd = flags.get("beard_over_chin_neck", {})
    if bd.get("value"):
        why = "facial hair forms the chin/neck outline (beard); value would describe the beard, not the face"
        for mid in ("mentolabial_angle_deg", "cervicomental_angle", "lower_face_throat_angle_deg",
                    "lower_vertical_height_depth_ratio", "chin_projection_zero_meridian_ratio",
                    "chin_projection_sn_vertical_ratio"):
            gates[mid] = why
        for mid in ("facial_convexity_angle_deg", "nasomental_angle_deg", "e_line_upper_lip_mm", "e_line_lower_lip_mm",
                    "e_line_upper_lip_ratio", "e_line_lower_lip_ratio", "s_line_upper_lip_ratio",
                    "s_line_lower_lip_ratio", "total_facial_convexity_angle_deg", "nasofacial_angle_deg",
                    "lower_face_proportion", "chin_height_proportion", "lower_third_lip_chin_ratio"):
            lowrel.setdefault(mid, "pogonion/menton taken from a beard outline")
    if flags.get("open_mouth", {}).get("value"):
        for mid in ("lower_third_lip_chin_ratio", "mentolabial_angle_deg", "chin_height_proportion"):
            lowrel.setdefault(mid, "lips apart (open mouth)")
    if sil0.stop_reason == "clothing" and (lm0.extras.get("neck_length_below_cer_mm") or 0) < 30:
        lowrel.setdefault("cervicomental_angle", "collar/clothing close below the cervical point")
    if abs(pitch_deg) > F.PITCH_MAJOR:
        lowrel.setdefault("cervicomental_angle", "head strongly pitched: neck angle depends on posture")

    # ------------------------------------------------------------------ measurement samples (head frame, px)
    rng = np.random.default_rng(7)
    samples = []
    for k, p in enumerate(passes):
        base = {n_: h.xy.copy() for n_, h in p["lm"].hits.items()}
        dmd = p["lm"].extras.get("dorsum_mean_dev")
        if dmd is not None:
            base["_dorsum_mean_dev"] = float(dmd)
        samples.append(base)
        Q = p["lm"].curve
        for _ in range(int(opts["mc_jitter"])):
            Lj = {}
            for n_, h in p["lm"].hits.items():
                along = max(h.along_halfwidth / np.sqrt(3.0), opts["along_sd_floor_mm"] * p["unit"])
                i = h.index
                tdir = Q[min(len(Q) - 1, i + 2)] - Q[max(0, i - 2)]
                tdir = tdir / (np.linalg.norm(tdir) + 1e-9)
                Lj[n_] = h.xy + tdir * rng.normal(0, along)
            if dmd is not None:
                Lj["_dorsum_mean_dev"] = float(dmd)
            samples.append(Lj)
    mm_per_px = opts.get("mm_per_px")
    scale_src = opts.get("scale_source") or ("caller-provided mm_per_px" if mm_per_px else None)
    vertical_ok = bool(opts["assume_nhp"] or opts["pitch_override_deg"] is not None)
    ctx = {"mm_per_unit": mm_per_px, "scale_source": scale_src, "vertical_ok": vertical_ok,
           "vertical_reason": "no independent true vertical: the head pitch is estimated from the facial line itself "
                              "(Holdaway prior), so chin projection against a nasion/subnasale vertical would be "
                              "circular; supply a natural-head-position photo (options['assume_nhp']=True)",
           "pitch_sd_deg": pitch_sd, "pitch_source": pitch_src, "yaw": {"sd_deg": view.get("yaw_sd_deg") or 0.0},
           "sd_inflation": _sd_calibration().get("inflation", SD_INFLATION_DEFAULT),
           "sd_floor": _sd_calibration().get("floor", {}), "input_id": input_id,
           "low_reliability": lowrel, "extra_reasons": {}}
    if True:
        # residual yaw is not corrected (its effect on sagittal angles is second order and the ear cue is too
        # coarse; see README); its uncertainty enters the Monte Carlo spread
        ctx["yaw"] = {"sd_deg": float(view.get("yaw_sd_deg") or 6.0)}
    if opts["yaw_offset_override_deg"] is not None:
        ctx["yaw"] = {"offset_deg": float(opts["yaw_offset_override_deg"]), "sd_deg": float(opts["yaw_offset_override_sd"])}
    measurements = M.compute(samples, ctx, gates)

    status = "analyzed"
    reasons = []
    n_ok = sum(1 for m in measurements if m.value is not None)
    core = ("g", "n", "prn", "sn", "ls", "li", "pg")
    if any(k not in lm0.hits for k in core) or any(m.id in gates for m in measurements):
        status = "partial"
    if n_ok == 0:
        status = "failed"
        reasons.append("no profile measurement could be computed")
    reasons += [f"{k}: {v}" for k, v in lm0.missing.items()]
    reasons += errors
    scale = {"mm_per_px": mm_per_px, "known": bool(mm_per_px), "source": scale_src,
             "px_per_mm_estimate_from_prior": float(unit0), "note": "px_per_mm_estimate_from_prior assumes n'-me' = "
             f"{opts['face_height_prior_mm']} mm and is only used to size search windows"}
    view["lateral"] = True
    return ProfileResult(
        input_id=input_id, status=status, facing=facing, facing_confidence=float(sil0.facing_confidence), view=view,
        head_pitch=head_pitch, silhouette_px=A0, landmarks=landmarks, measurements=measurements,
        quality_issues=issues, flags=flags, scale=scale, reasons=reasons,
        meta={"n_passes": len(passes), "elapsed_s": round(time.time() - t0, 3), "refine": opts["refine"],
              "silhouette": sil0.meta, "stop_reason": sil0.stop_reason, "crop_box": sil0.crop_box,
              "landmarks_head_frame": {k: h.xy.tolist() for k, h in lm0.hits.items()}, "pitch_passes": pitch_vals.tolist(),
              "mouth_gap_ratio": mouth_gap, "extras": lm0.extras,
              "ear": None if ear is None else {k: (v.tolist() if isinstance(v, np.ndarray) else v) for k, v in ear.items()}})


_CAL = None


def _sd_calibration() -> dict:
    global _CAL
    if _CAL is None:
        import json
        from pathlib import Path
        p = Path(__file__).with_name("sd_calibration.json")
        _CAL = json.loads(p.read_text()) if p.exists() else {}
    return _CAL
