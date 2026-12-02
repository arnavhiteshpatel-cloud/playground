"""Landmark index sets of the MediaPipe 478-point topology used by the validation harness."""
from __future__ import annotations

import numpy as np

N_LM = 478


def _conn_idx(name: str) -> list[int]:
    from mediapipe.tasks.python.vision.face_landmarker import FaceLandmarksConnections as C
    s = set()
    for c in getattr(C, name):
        s.add(c.start); s.add(c.end)
    return sorted(s)


def regions() -> dict[str, list[int]]:
    r = {
        "lips": _conn_idx("FACE_LANDMARKS_LIPS"),
        "eyes": sorted(set(_conn_idx("FACE_LANDMARKS_LEFT_EYE")) | set(_conn_idx("FACE_LANDMARKS_RIGHT_EYE"))),
        "brows": sorted(set(_conn_idx("FACE_LANDMARKS_LEFT_EYEBROW")) | set(_conn_idx("FACE_LANDMARKS_RIGHT_EYEBROW"))),
        "iris": list(range(468, 478)),
        "face_oval": _conn_idx("FACE_LANDMARKS_FACE_OVAL"),
        "nose": _conn_idx("FACE_LANDMARKS_NOSE"),
    }
    used = set().union(*[set(v) for v in r.values()])
    r["other_mesh"] = [i for i in range(468) if i not in used]
    r["all_468"] = list(range(468))
    return r


# Named landmarks (MediaPipe topology). Left/right = the SUBJECT's left/right.
NAMED = {
    "forehead_top": 10, "glabella": 9, "nasion": 168, "nose_bridge": 6, "pronasale": 1, "subnasale": 2,
    "labrale_superius": 0, "stomion_upper": 13, "stomion_lower": 14, "labrale_inferius": 17, "menton": 152,
    "exocanthion_r": 33, "exocanthion_l": 263, "endocanthion_r": 133, "endocanthion_l": 362,
    "cheilion_r": 61, "cheilion_l": 291, "zygion_r": 234, "zygion_l": 454,
    "gonion_r": 172, "gonion_l": 397, "alar_r": 64, "alar_l": 294, "alar_crease_r": 129, "alar_crease_l": 358,
    "jaw_lower_r": 136, "jaw_lower_l": 365, "chin_r": 148, "chin_l": 377,
}

# 2D ratio measurements used by the independent baseline (distances between landmarks in the image plane).
# Each: numerator pair(s) / denominator pair(s). Formulas are deliberately simple and documented; they are NOT the
# engine's registry definitions.
RATIOS = {
    "face_width_height": (("zygion_r", "zygion_l"), ("forehead_top", "menton")),
    "nose_width_mouth_width": (("alar_r", "alar_l"), ("cheilion_r", "cheilion_l")),
    "midface_lowerface": (("glabella", "subnasale"), ("subnasale", "menton")),
    "jaw_width_face_width": (("gonion_r", "gonion_l"), ("zygion_r", "zygion_l")),
    "mouth_width_face_width": (("cheilion_r", "cheilion_l"), ("zygion_r", "zygion_l")),
    "intercanthal_biocular": (("endocanthion_r", "endocanthion_l"), ("exocanthion_r", "exocanthion_l")),
    "nose_length_face_height": (("nasion", "subnasale"), ("forehead_top", "menton")),
    "chin_height_lowerface": (("labrale_inferius", "menton"), ("subnasale", "menton")),
    "biocular_face_width": (("exocanthion_r", "exocanthion_l"), ("zygion_r", "zygion_l")),
}


def ratio_values(xy: np.ndarray) -> dict[str, float]:
    """xy: (478,2) (or (478,>=2)) landmark coordinates in any consistent 2D frame."""
    def d(a, b):
        return float(np.linalg.norm(xy[NAMED[a], :2] - xy[NAMED[b], :2]))
    return {k: d(*num) / d(*den) for k, (num, den) in RATIOS.items()}


SCALE_PAIR = ("exocanthion_r", "exocanthion_l")   # normalisation scale that does not need open eyes
MIDLINE = [10, 151, 9, 8, 168, 6, 197, 195, 5, 4, 1, 19, 94, 2, 164, 0, 11, 12, 13, 14, 15, 16, 17, 18, 200, 199, 175, 152]
