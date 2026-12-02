"""Head pose / view and camera-distance issues (from CameraPose when given, else from the MediaPipe transform).

The geometry module owns pose estimation; this detector only turns the pose it receives into per-region
reliability effects. Without a CameraPose the rotation of the MediaPipe facial transformation matrix is used
(detection "reliable_detection", no uncertainty), and camera-distance effects are not assessed.
"""
from __future__ import annotations
import numpy as np

from .common import Context
from .report import DetectorResult, TAG_H, TAG_V, TAG_ANGLE, TAG_CONTOUR, TAG_PROFILE, TAG_TEXTURE

FRONTAL_REGIONS = ("eyes", "brows", "nose", "lips", "mouth", "cheekbones", "midface", "jaw", "chin", "temples",
                   "forehead", "lower_face", "upper_face", "philtrum", "periorbital", "overall", "smile")


def mp_euler(T: np.ndarray) -> tuple[float, float, float]:
    """(yaw, pitch, roll) degrees from the MediaPipe 4x4 facial transformation (rotation part, YXZ order).
    Sign conventions follow the canonical face frame (x subject-left, y up, z towards viewer)."""
    R = np.asarray(T, float)[:3, :3]
    R = R / np.cbrt(max(np.linalg.det(R), 1e-12))
    yaw = np.degrees(np.arctan2(R[0, 2], R[2, 2]))
    pitch = np.degrees(np.arcsin(-np.clip(R[1, 2], -1, 1)))
    roll = np.degrees(np.arctan2(R[1, 0], R[1, 1]))
    return float(yaw), float(pitch), float(roll)


def view_class(yaw: float, cfg: dict) -> str:
    a = abs(yaw)
    if a <= cfg["frontal_deg"]:
        return "frontal"
    if a <= cfg["near_frontal_deg"]:
        return "near_frontal"
    if a <= cfg["oblique_deg"]:
        return "oblique"
    return "profile"


def assess_view(ctx: Context) -> DetectorResult:
    cfg = ctx.cfg["view"]
    res = DetectorResult("view", "measured")
    if ctx.face is None:
        res.detection = "not_assessable"
        return res
    if ctx.pose is not None:
        yaw, pitch, roll = float(ctx.pose.yaw), float(ctx.pose.pitch), float(ctx.pose.roll)
        src = "camera_pose"
        vc = ctx.pose.view_class or view_class(yaw, cfg)
    elif ctx.face.mp_transform is not None:
        yaw, pitch, roll = mp_euler(ctx.face.mp_transform)
        src = "mediapipe_transform"
        vc = view_class(yaw, cfg)
        res.detection = "reliable_detection"
    else:
        res.detection = "not_assessable"
        return res
    vals = {"yaw_deg": yaw, "pitch_deg": pitch, "roll_deg": roll, "source": src, "view_class": vc}
    res.values = vals
    ay, ap, ar = abs(yaw), abs(pitch), abs(roll)
    # profile outline is only observable at large yaw
    if vc in ("frontal", "near_frontal"):
        res.add_issue(id="view.no_profile", type="view.profile_not_visible", detection=res.detection,
                      penalty_by_region={"profile": 0.9}, evidence={"yaw_deg": yaw},
                      affected_measurements=[TAG_PROFILE],
                      impact="Frontal view: profile measurements (nasal projection, chin projection, facial convexity) "
                             "need a side photo.", severity="info")
    if ay > cfg["frontal_deg"]:
        t = float(np.clip((ay - cfg["frontal_deg"]) / (cfg["oblique_deg"] - cfg["frontal_deg"]), 0, 1))
        pen = {r: 0.15 + 0.75 * t for r in ("cheekbones", "jaw", "temples", "midface", "eyes", "brows", "overall")}
        pen.update({r: 0.1 + 0.6 * t for r in ("nose", "lips", "mouth", "chin", "lower_face", "philtrum", "forehead",
                                               "upper_face", "smile", "periorbital")})
        if vc == "profile":
            pen = {r: 0.9 for r in FRONTAL_REGIONS}
            pen["profile"] = 0.0
        else:
            pen["profile"] = 0.6 * (1 - t)
        res.add_issue(id="pose.yaw", type="pose.yaw", detection=res.detection,
                      penalty_by_region={k: v for k, v in pen.items() if v > 0},
                      evidence={"yaw_deg": yaw, "view_class": vc},
                      affected_measurements=[TAG_H, TAG_ANGLE, TAG_CONTOUR] + ([TAG_V] if t > 0.5 else []),
                      correction={"performed": False, "method": "pose normalisation in geometry.normalize_face "
                                  "(used only if validated)", "validated": False,
                                  "residual_note": "left/right widths are foreshortened by ~cos(yaw) and the far "
                                                   "side is partly hidden"},
                      impact=f"Head turned {ay:.0f} deg ({vc}): horizontal proportions and left/right comparisons are "
                             "foreshortened; the far cheek/jawline is partly hidden.")
    if ap > cfg["pitch_minor_deg"]:
        t = float(np.clip((ap - cfg["pitch_minor_deg"]) / (cfg["pitch_major_deg"] - cfg["pitch_minor_deg"]), 0, 1))
        pen = {r: 0.15 + 0.6 * t for r in ("forehead", "nose", "chin", "lower_face", "upper_face", "midface", "philtrum",
                                           "jaw", "overall", "lips", "eyes", "brows")}
        res.add_issue(id="pose.pitch", type="pose.pitch", detection=res.detection, penalty_by_region=pen,
                      evidence={"pitch_deg": pitch}, affected_measurements=[TAG_V, TAG_ANGLE, TAG_PROFILE],
                      correction={"performed": False, "method": "pose normalisation (if validated)", "validated": False,
                                  "residual_note": "vertical thirds/fifths change with head tilt"},
                      impact=f"Head tilted {'up' if pitch > 0 else 'down'} by {ap:.0f} deg: vertical proportions "
                             "(facial thirds, nose length, chin height) and canthal tilt are distorted.")
    if ar > cfg["roll_info_deg"]:
        res.add_issue(id="pose.roll", type="pose.roll", detection=res.detection,
                      penalty_by_region={"brows": 0.03, "eyes": 0.03}, evidence={"roll_deg": roll},
                      affected_measurements=[TAG_ANGLE],
                      correction={"performed": True, "method": "in-plane rotation is removed by measuring in the "
                                  "face's own axes", "validated": False, "residual_note": ""},
                      impact=f"Head tilted sideways by {ar:.0f} deg; this is corrected by measuring in face-aligned "
                             "axes (negligible effect).", severity="info")
    # camera distance / perspective (only when the geometry module supplies it)
    if ctx.pose is not None and isinstance(ctx.pose.distance_m, dict) and ctx.pose.distance_m.get("est"):
        d = float(ctx.pose.distance_m["est"])
        vals["distance_m"] = ctx.pose.distance_m
        ps = ctx.pose.perspective_strength or {}
        vals["perspective_strength"] = ps
        if d < cfg["close_distance_m"]:
            t = float(np.clip((cfg["close_distance_m"] - d) / (cfg["close_distance_m"] - 0.25), 0, 1))
            pen = {"nose": 0.25 + 0.5 * t, "midface": 0.15 + 0.4 * t, "jaw": 0.1 + 0.3 * t, "ears": 0.2 + 0.5 * t,
                   "cheekbones": 0.1 + 0.3 * t, "overall": 0.1 + 0.2 * t, "forehead": 0.1 * t, "chin": 0.1 * t}
            res.add_issue(id="camera.close_distance", type="camera.close_distance", detection="measured",
                          penalty_by_region=pen, evidence={"distance_m": ctx.pose.distance_m,
                                                           "nose_magnification_pct": ps.get("nose_magnification_pct")},
                          affected_measurements=[TAG_H, TAG_V, TAG_PROFILE],
                          correction={"performed": False, "method": "perspective normalisation (geometry.normalize_face)",
                                      "validated": False,
                                      "residual_note": "close camera enlarges central features (nose) relative to the "
                                                       "face outline and hides the ears"},
                          impact=f"Camera ~{d:.2f} m from the face: perspective enlarges the nose and central face "
                                 "relative to face width (cf. Ward et al. 2018: ~30% nasal-width increase at 30 cm).")
    return res
