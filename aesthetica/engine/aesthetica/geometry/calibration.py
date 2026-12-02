"""Calibration constants of the Core Engine geometry, each with its provenance.

Every number here comes from a measurement; nothing is tuned on the validation team's held-out split by the core
team. "VAL-v1" = validation/results/engine_validation_v1.md (+ .json), independent Team 16 report of 2026-12-02
(held-out synthetic renders id04-id08 and the real Face Research Lab London Set). "DEV" = core-team measurements
on the validation DEV split (validation/harness/dataset.py, split "dev"), the London *smiling* subset with subject
ids <= 040 and the synthetic GAN faces in data/dev_faces (see engine/README.md).
"""
from __future__ import annotations

# ------------------------------------------------------------------------------------------------ iris scale
HVID_MM = 11.7            # population horizontal visible iris diameter (Rufer 2005 11.71 +- 0.42; Hashemi 2015 11.80)
HVID_SD_MM = 0.5
MP_IRIS_OVER_ANATOMICAL = 1.06
MP_IRIS_CALIBRATION = {
    "value": MP_IRIS_OVER_ANATOMICAL,
    "rel_sd": 0.02,
    "per_eye_rel_sd": 0.044,
    "source": "VAL-v1 section 7d: MediaPipe horizontal iris diameter (469-471 / 474-476) / manually annotated iris "
              "diameter on 204 eyes of the London neutral-front set: median 1.062, mean 1.058, SD 0.047; engine TTA "
              "landmarks: median 1.057, SD 0.044. Manual irises imply HVID 11.96 mm (IPD route) / 11.68 mm (en-en route, "
              "white subjects), consistent with the 11.7 mm prior.",
    "use": "corrected diameter = MediaPipe diameter / 1.06; rel_sd 0.02 = calibration (median + annotation-definition) "
           "uncertainty; per_eye_rel_sd 0.044 = per-eye scatter of the ratio (includes manual annotation error, so an "
           "upper bound of the per-eye landmark error).",
}

# ------------------------------------------------------------------------------------------------ face-size prior
# The canonical model's palpebral-fissure-centre spacing is 63.0 mm. VAL-v1 7d: on real faces MediaPipe's fissure-centre
# spacing = 0.948 x its iris-centre distance, and MediaPipe's iris-centre distance = 1.004 x the manual pupil distance.
# A population-average adult (IPD 63 mm; Dodgson 2004) therefore has a fissure spacing of ~59.7 mm, i.e. the canonical
# model is 1/0.948 = 5.5 % larger than an average adult face. Face-size prior for distance: k = 0.948 x canonical, SD 6 %
# (IPD population SD ~3.5-4 mm / 63 mm).
CANONICAL_SCALE_PRIOR = 0.948
FACE_SIZE_LOG_SD = 0.06

# ------------------------------------------------------------------------------------------------ pose SD by view band
# Inflation factors on the reported pose SD (yaw, pitch, roll), by band of the ESTIMATED |view yaw| (the estimator
# under-reads |yaw| beyond 40 deg). Each factor = max(VAL-v1, DEV) of z95 / 1.96 where z = |error| / base SD:
#   VAL-v1 section 3 (true-yaw bands; median signed error at true 35/45/55 = -2.4/-4.9/-10.1 deg):
#     true |yaw| <= 15: z95 0.71/1.66/0.46; 25-35: 2.13/2.17/2.40; 45-55: 5.04/0.92/4.81
#   DEV split (952 renders, estimated-yaw bands, exif and noexif pooled worst case):
#     <20: 0.65/1.77/0.68 (n~810); 20-35: 2.06/2.75/1.69 (n~115); 35-45: 4.00/1.08/3.85 (n~13); >=45: 6.53/1.11/4.73 (n~11)
POSE_SD_BANDS = (
    {"max_abs_yaw": 20.0, "inflate": (1.0, 1.0, 1.0), "label": "|yaw|<20"},
    {"max_abs_yaw": 35.0, "inflate": (1.10, 1.40, 1.23), "label": "20<=|yaw|<35"},
    {"max_abs_yaw": 45.0, "inflate": (2.57, 1.00, 2.45), "label": "35<=|yaw|<45 (under-estimated; lower bound)"},
    {"max_abs_yaw": 999.0, "inflate": (3.33, 1.00, 2.45), "label": "|yaw|>=45 (under-estimated; lower bound)"},
)
OBLIQUE_EXCLUSION_YAW = 35.0   # estimated |view yaw| at/above which frontal measurements are excluded

# ------------------------------------------------------------------------------------------------ landmark SD
# Per-region inflation of the TTA landmark SD (and of the sample spread). VAL-v1 section 6: k95 per region on held-out
# renders (multiply SD by k so that +-1.96 k SD covers 95 % of per-axis errors); the larger of core/non-core is used.
# Real faces (London neutral front vs manual templates) need k95 = 4.50 vs 3.61 for ALL_CORE renders, so all factors
# are multiplied by 4.50 / 3.61 = 1.246 (conservative: the real-face value includes manual annotation error).
LANDMARK_SD_K95_RENDER = {"iris": 2.83, "eyes": 3.22, "brows": 2.39, "lips": 2.47, "nose": 2.57,
                          "face_oval": 3.75, "other_mesh": 3.84}
LANDMARK_SD_REAL_FACTOR = 4.50 / 3.61
LANDMARK_SD_SOURCE = "VAL-v1 section 6 (k95 by region, renders) x 4.50/3.61 (London real faces vs renders)"

# ------------------------------------------------------------------------------------------------ normalisation
# Validated operating envelope of normalize_face() (VAL-v1 sections 1 and 5; validated flag stays False globally).
NORMALIZE_ENVELOPE = {
    "requires_trusted_exif": True,       # without EXIF the focal prior over-corrects widths (dolly >=1.3 m 0.57 -> 7.54 %)
    "max_abs_yaw_deg": 35.0,             # pose errors and 3/4-vs-front consistency beyond
    "interior_min_distance_m": 0.4,      # < 0.4 m: tail worse (dolly <0.4 m p90 5.77 -> 6.47 %)
    "lateral_contour_max_distance_m": 0.7,   # face-oval widths: ENABLE only < 0.7 m with EXIF; keep raw 2D beyond
    "source": "validation/results/engine_validation_v1.md sections 1, 5",
}

# ------------------------------------------------------------------------------------------------ distance classes
# Qualitative distance classes reported when the focal length is not trustworthy (no numeric distance then).
DISTANCE_CLASSES = (
    (0.0, 0.5, "close (< 0.5 m; e.g. arm's-length selfie)"),
    (0.5, 1.2, "conversational (0.5-1.2 m)"),
    (1.2, 99.0, "far (> 1.2 m)"),
)
# DEV (952 renders without EXIF): class assigned at posterior probability >= 0.6 was right for 216/357 only (the device
# prior pulls conversational-distance renders to "close"); at >= 0.9 16/16 correct -> 0.9, otherwise "undetermined".
DISTANCE_CLASS_MIN_PROB = 0.9
