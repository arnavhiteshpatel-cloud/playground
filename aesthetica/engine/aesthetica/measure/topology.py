"""MediaPipe Face Landmarker (478-point) topology constants used by the measurement module.

* ``SYMMETRY_PERM[i]`` is the index of the bilateral counterpart of landmark i (midline points map to
  themselves). Derived (Team 3, 2026-12-02) by exact mirror matching (x -> -x, Hungarian assignment, max
  residual 0.0) of MediaPipe's canonical_face_model.obj (Apache-2.0, google-ai-edge/mediapipe
  mediapipe/modules/face_geometry/data/canonical_face_model.obj); iris points 468-477 were mapped from
  detections (468/473 iris centres; 469/476 medial, 471/474 lateral, 470/475 top, 472/477 bottom).
  The core-engine detect module also owns a symmetry permutation; tests assert agreement when present.
* Side convention: "_r" = the subject's RIGHT side (image left in an unmirrored frontal photo).
  MediaPipe 33/133 = right exo-/endocanthion, 263/362 = left.
"""
from __future__ import annotations
import numpy as np

N_LANDMARKS = 478

SYMMETRY_PERM = np.array([
    0, 1, 2, 248, 4, 5, 6, 249, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 250, 251, 252, 253,
    254, 255, 256, 257, 258, 259, 260, 261, 262, 263, 264, 265, 266, 267, 268, 269, 270, 271, 272,
    273, 274, 275, 276, 277, 278, 279, 280, 281, 282, 283, 284, 285, 286, 287, 288, 289, 290, 291,
    292, 293, 294, 295, 296, 297, 298, 299, 300, 301, 302, 303, 304, 305, 306, 307, 308, 309, 310,
    311, 312, 313, 314, 315, 316, 317, 318, 319, 320, 321, 322, 323, 94, 324, 325, 326, 327, 328,
    329, 330, 331, 332, 333, 334, 335, 336, 337, 338, 339, 340, 341, 342, 343, 344, 345, 346, 347,
    348, 349, 350, 351, 352, 353, 354, 355, 356, 357, 358, 359, 360, 361, 362, 363, 364, 365, 366,
    367, 368, 369, 370, 371, 372, 373, 374, 375, 376, 377, 378, 379, 151, 152, 380, 381, 382, 383,
    384, 385, 386, 387, 388, 389, 390, 164, 391, 392, 393, 168, 394, 395, 396, 397, 398, 399, 175,
    400, 401, 402, 403, 404, 405, 406, 407, 408, 409, 410, 411, 412, 413, 414, 415, 416, 417, 418,
    195, 419, 197, 420, 199, 200, 421, 422, 423, 424, 425, 426, 427, 428, 429, 430, 431, 432, 433,
    434, 435, 436, 437, 438, 439, 440, 441, 442, 443, 444, 445, 446, 447, 448, 449, 450, 451, 452,
    453, 454, 455, 456, 457, 458, 459, 460, 461, 462, 463, 464, 465, 466, 467, 3, 7, 20, 21, 22, 23,
    24, 25, 26, 27, 28, 29, 30, 31, 32, 33, 34, 35, 36, 37, 38, 39, 40, 41, 42, 43, 44, 45, 46, 47,
    48, 49, 50, 51, 52, 53, 54, 55, 56, 57, 58, 59, 60, 61, 62, 63, 64, 65, 66, 67, 68, 69, 70, 71,
    72, 73, 74, 75, 76, 77, 78, 79, 80, 81, 82, 83, 84, 85, 86, 87, 88, 89, 90, 91, 92, 93, 95, 96,
    97, 98, 99, 100, 101, 102, 103, 104, 105, 106, 107, 108, 109, 110, 111, 112, 113, 114, 115, 116,
    117, 118, 119, 120, 121, 122, 123, 124, 125, 126, 127, 128, 129, 130, 131, 132, 133, 134, 135,
    136, 137, 138, 139, 140, 141, 142, 143, 144, 145, 146, 147, 148, 149, 150, 153, 154, 155, 156,
    157, 158, 159, 160, 161, 162, 163, 165, 166, 167, 169, 170, 171, 172, 173, 174, 176, 177, 178,
    179, 180, 181, 182, 183, 184, 185, 186, 187, 188, 189, 190, 191, 192, 193, 194, 196, 198, 201,
    202, 203, 204, 205, 206, 207, 208, 209, 210, 211, 212, 213, 214, 215, 216, 217, 218, 219, 220,
    221, 222, 223, 224, 225, 226, 227, 228, 229, 230, 231, 232, 233, 234, 235, 236, 237, 238, 239,
    240, 241, 242, 243, 244, 245, 246, 247, 473, 476, 475, 474, 477, 468, 471, 470, 469, 472
], dtype=np.int64)

MIDLINE = np.flatnonzero(SYMMETRY_PERM == np.arange(N_LANDMARKS))

FACE_OVAL = [10, 338, 297, 332, 284, 251, 389, 356, 454, 323, 361, 288, 397, 365, 379, 378, 400, 377,
             152, 148, 176, 149, 150, 136, 172, 58, 132, 93, 234, 127, 162, 21, 54, 103, 67, 109]

# Subject-right indices of well-localised bilateral structures used to estimate the facial transverse
# (left-right) axis.  Chosen to span eyes, brows, nose, mouth, cheeks and jaw so that no single feature
# (e.g. one high eye) dominates the axis estimate.
ALIGN_PAIRS_RIGHT = [33, 133, 159, 145, 70, 105, 107, 55, 129, 64, 98, 61, 37, 50, 205, 234, 93, 132, 58,
                     172, 136, 150, 149, 176, 148, 127, 162, 21, 54, 103, 67, 109, 116, 123, 147, 187, 207]

# all subject-right indices of bilateral pairs (canonical-model x on the same side as 33), excluding iris
BILATERAL_RIGHT_ALL = [
    3, 7, 20, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31, 32, 33, 34, 35, 36, 37, 38, 39, 40, 41,
    42, 43, 44, 45, 46, 47, 48, 49, 50, 51, 52, 53, 54, 55, 56, 57, 58, 59, 60, 61, 62, 63, 64, 65,
    66, 67, 68, 69, 70, 71, 72, 73, 74, 75, 76, 77, 78, 79, 80, 81, 82, 83, 84, 85, 86, 87, 88, 89,
    90, 91, 92, 93, 95, 96, 97, 98, 99, 100, 101, 102, 103, 104, 105, 106, 107, 108, 109, 110, 111,
    112, 113, 114, 115, 116, 117, 118, 119, 120, 121, 122, 123, 124, 125, 126, 127, 128, 129, 130,
    131, 132, 133, 134, 135, 136, 137, 138, 139, 140, 141, 142, 143, 144, 145, 146, 147, 148, 149,
    150, 153, 154, 155, 156, 157, 158, 159, 160, 161, 162, 163, 165, 166, 167, 169, 170, 171, 172,
    173, 174, 176, 177, 178, 179, 180, 181, 182, 183, 184, 185, 186, 187, 188, 189, 190, 191, 192,
    193, 194, 196, 198, 201, 202, 203, 204, 205, 206, 207, 208, 209, 210, 211, 212, 213, 214, 215,
    216, 217, 218, 219, 220, 221, 222, 223, 224, 225, 226, 227, 228, 229, 230, 231, 232, 233, 234,
    235, 236, 237, 238, 239, 240, 241, 242, 243, 244, 245, 246, 247
]

RIGHT_IRIS = [468, 469, 470, 471, 472]   # centre, medial, top, lateral, bottom (subject's right eye)
LEFT_IRIS = [473, 476, 475, 474, 477]    # centre, medial, top, lateral, bottom (subject's left eye)


def mirror_pairs(right_indices):
    """Return (right, left) index arrays for a list of right-side (or any) indices."""
    r = np.asarray(right_indices, dtype=np.int64)
    return r, SYMMETRY_PERM[r]


# Landmark regions used by the validation team's landmark-SD calibration (validation/harness/landmark_sets.py:
# MediaPipe FaceLandmarksConnections lips / eyes / brows / face_oval / nose; iris = 468-477; everything else
# "other_mesh"). Copied as constants so the measure module does not import mediapipe at runtime.
SD_REGIONS = {
    'lips': [
        0, 13, 14, 17, 37, 39, 40, 61, 78, 80, 81, 82, 84, 87, 88, 91, 95, 146, 178, 181, 185, 191,
        267, 269, 270, 291, 308, 310, 311, 312, 314, 317, 318, 321, 324, 375, 402, 405, 409, 415],
    'eyes': [
        7, 33, 133, 144, 145, 153, 154, 155, 157, 158, 159, 160, 161, 163, 173, 246, 249, 263, 362,
        373, 374, 380, 381, 382, 384, 385, 386, 387, 388, 390, 398, 466],
    'brows': [
        46, 52, 53, 55, 63, 65, 66, 70, 105, 107, 276, 282, 283, 285, 293, 295, 296, 300, 334, 336],
    'face_oval': [
        10, 21, 54, 58, 67, 93, 103, 109, 127, 132, 136, 148, 149, 150, 152, 162, 172, 176, 234,
        251, 284, 288, 297, 323, 332, 338, 356, 361, 365, 377, 378, 379, 389, 397, 400, 454],
    'nose': [
        1, 2, 4, 5, 6, 19, 45, 48, 64, 94, 97, 98, 115, 168, 195, 197, 220, 275, 278, 294, 326, 327,
        344, 440],
}
SD_REGIONS["iris"] = list(range(468, 478))


def region_of_landmark() -> np.ndarray:
    """(478,) array of region names (validation calibration regions); first match in a fixed priority order."""
    out = np.array(["other_mesh"] * N_LANDMARKS, dtype=object)
    for name in ("face_oval", "nose", "brows", "lips", "eyes", "iris"):
        out[SD_REGIONS[name]] = name
    return out
