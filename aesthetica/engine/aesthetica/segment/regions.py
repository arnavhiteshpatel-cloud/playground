"""Mesh-defined facial region polygons on the MediaPipe Face Landmarker 478-point topology.

Conventions
-----------
* Indices refer to the MediaPipe canonical face mesh (468 mesh points + 10 iris points 468..477).
* ``_r`` / ``_l`` are the SUBJECT's right / left (anatomical convention). In an un-mirrored photo the subject's
  right side appears on the IMAGE LEFT. MediaPipe's own "RIGHT_EYE" connection set (33..133) is the subject's
  right eye, consistent with this convention.
* Left-side polygons were generated from the right-side ones with a left/right landmark permutation computed by
  reflecting a frontal detection about its fitted midline and solving a linear assignment (max residual 7.9 px at
  IOD 162 px; all well-known pairs such as 33<->263, 133<->362, 61<->291, 234<->454, 70<->300, 172<->397 verified).
  They are stored as literals so that runtime does not depend on that computation.
* Polygons were verified visually on a frontal render of the validation head scan and on synthetic dev faces
  (overlays written to validation/out/quality_dev/regions_*.png by ``aesthetica.segment.overlay``).

Regions that are not covered by the mesh (hairline band above the mesh top, jawline band straddling the lower
face contour, neck below the jaw) are constructed geometrically from landmarks; see ``derived_polygons``.
"""
from __future__ import annotations
import numpy as np

# Face oval in order (MediaPipe FACE_LANDMARKS_FACE_OVAL), starting at forehead top (10), going towards the
# image right (subject's left) and around.
FACE_OVAL = [10, 338, 297, 332, 284, 251, 389, 356, 454, 323, 361, 288, 397, 365, 379, 378, 400, 377, 152,
             148, 176, 149, 150, 136, 172, 58, 132, 93, 234, 127, 162, 21, 54, 103, 67, 109]

# Upper boundary of the mesh (temple to temple across the forehead top) - used for the hairline band.
MESH_TOP = [234, 127, 162, 21, 54, 103, 67, 109, 10, 338, 297, 332, 284, 251, 389, 356, 454]

# Lower face contour from (subject's right) ear-lobe level via gonion and menton to the left ear-lobe level.
JAW_CONTOUR = [132, 58, 172, 136, 150, 149, 176, 148, 152, 377, 400, 378, 379, 365, 397, 288, 361]

REGION_POLYGONS: dict[str, list[int]] = {
    # forehead: mesh top down to the upper brow margin, glabella included
    "forehead": [21, 54, 103, 67, 109, 10, 338, 297, 332, 284, 251, 301, 300, 293, 334, 296, 336, 9,
                 107, 66, 105, 63, 70, 71],
    "brow_r": [70, 63, 105, 66, 107, 55, 65, 52, 53, 46],
    "brow_l": [300, 293, 334, 296, 336, 285, 295, 282, 283, 276],
    # eye: palpebral fissure plus the lid margins (ring 2 of the eye topology)
    "eye_r": [130, 247, 30, 29, 27, 28, 56, 190, 243, 112, 26, 22, 23, 24, 110, 25],
    "eye_l": [359, 467, 260, 259, 257, 258, 286, 414, 463, 341, 256, 252, 253, 254, 339, 255],
    # palpebral fissure only (eye opening)
    "eye_open_r": [33, 246, 161, 160, 159, 158, 157, 173, 133, 155, 154, 153, 145, 144, 163, 7],
    "eye_open_l": [263, 466, 388, 387, 386, 385, 384, 398, 362, 382, 381, 380, 374, 373, 390, 249],
    # under-eye / infraorbital (lower lid margin to the 4th ring = upper cheek border, tear-trough zone)
    "under_eye_r": [226, 130, 25, 110, 24, 23, 22, 26, 112, 243, 244, 245, 128, 121, 120, 119, 118, 117, 111, 35],
    "under_eye_l": [446, 359, 255, 339, 254, 253, 252, 256, 341, 463, 464, 465, 357, 350, 349, 348, 347, 346, 340, 265],
    # nose: nasion -> sidewalls -> alae -> subnasale
    "nose": [168, 417, 465, 412, 399, 437, 420, 429, 279, 294, 327, 326, 2, 97, 98, 64, 49, 209, 198, 217, 174,
             188, 245, 193],
    # cheek: below the infraorbital ring, lateral to the nose and nasolabial region, above the mouth-corner level
    "cheek_r": [116, 117, 118, 119, 120, 100, 142, 203, 206, 216, 212, 214, 192, 213, 147, 123],
    "cheek_l": [345, 346, 347, 348, 349, 329, 371, 423, 426, 436, 432, 434, 416, 433, 376, 352],
    "temple_r": [54, 21, 162, 127, 139, 71, 68],
    "temple_l": [284, 251, 389, 356, 368, 301, 298],
    # cutaneous upper lip incl. philtrum: subnasale/alar base down to the upper vermilion border
    "upper_lip": [98, 97, 2, 326, 327, 391, 322, 410, 409, 270, 269, 267, 0, 37, 39, 40, 185, 186, 92, 165],
    # vermilion (outer lip contour)
    "lips": [61, 185, 40, 39, 37, 0, 267, 269, 270, 409, 291, 375, 321, 405, 314, 17, 84, 181, 91, 146],
    # mouth aperture (inner lip contour)
    "mouth_aperture": [78, 191, 80, 81, 82, 13, 312, 311, 310, 415, 308, 324, 318, 402, 317, 14, 87, 178, 88, 95],
    # chin: below the labiomental region down to the menton contour
    "chin": [182, 83, 18, 313, 406, 424, 431, 395, 378, 400, 377, 152, 148, 176, 149, 170, 211, 204],
    # jaw / beard zone: lower face below the cheek polygons and lateral to the mouth, down to the jaw contour
    "jaw_zone": [123, 147, 213, 192, 214, 212, 57, 43, 106, 182, 83, 18, 313, 406, 335, 273, 287, 432, 434, 416,
                 433, 376, 352, 361, 288, 397, 365, 379, 378, 400, 377, 152, 148, 176, 149, 150, 136, 172, 58, 132],

}

# Nostril / alar-base zone (convex hull of these points): dark nostrils and alar creases, excluded from skin stats
NOSTRIL_ZONE = [64, 98, 97, 2, 326, 327, 294, 79, 166, 238, 239, 241, 242, 20, 60, 75, 99, 240, 235,
                309, 392, 458, 459, 461, 462, 250, 290, 305, 328, 460, 455]

# Iris landmarks (MediaPipe 468-472 = subject's right iris centre + 4 contour points; 473-477 = left)
IRIS_R = [468, 469, 470, 471, 472]
IRIS_L = [473, 474, 475, 476, 477]

# Unions exposed under combined names
UNIONS: dict[str, list[str]] = {
    "brows": ["brow_r", "brow_l"],
    "eyes": ["eye_r", "eye_l"],
    "under_eyes": ["under_eye_r", "under_eye_l"],
    "cheeks": ["cheek_r", "cheek_l"],
    "temples": ["temple_r", "temple_l"],
}

DERIVED = ("hairline_band", "jawline_band", "neck", "face_oval")

# Mesh/derived region -> canonical region ids (docs/ARCHITECTURE.md §3) it provides evidence for.
REGION_TO_CANONICAL: dict[str, list[str]] = {
    "forehead": ["forehead", "upper_face"],
    "hairline_band": ["hairline", "hair"],
    "temple_r": ["temples"], "temple_l": ["temples"],
    "brow_r": ["brows"], "brow_l": ["brows"],
    "eye_r": ["eyes", "periorbital"], "eye_l": ["eyes", "periorbital"],
    "under_eye_r": ["periorbital"], "under_eye_l": ["periorbital"],
    "nose": ["nose", "midface"],
    "cheek_r": ["cheekbones", "midface", "skin"], "cheek_l": ["cheekbones", "midface", "skin"],
    "upper_lip": ["philtrum", "mouth"],
    "lips": ["lips", "mouth", "smile"],
    "mouth_aperture": ["mouth", "smile"],
    "chin": ["chin", "lower_face"],
    "jaw_zone": ["jaw", "lower_face", "facial_hair"],
    "jawline_band": ["jaw", "profile"],
    "neck": ["neck"],
    "face_oval": ["overall", "skin"],
}

# Skin-only sampling regions (used for exposure/lighting/texture statistics): mesh regions that are mostly skin.
SKIN_REGIONS = ("forehead", "cheek_r", "cheek_l", "nose", "chin", "upper_lip", "temple_r", "temple_l",
                "under_eye_r", "under_eye_l", "jaw_zone")


def _lm2d(landmarks: np.ndarray) -> np.ndarray:
    L = np.asarray(landmarks, dtype=np.float64)
    return L[:, :2]


def face_scale(landmarks: np.ndarray) -> dict:
    """Basic in-plane scale quantities (px)."""
    P = _lm2d(landmarks)
    iod = float(np.linalg.norm(P[468] - P[473])) if len(P) >= 478 else float("nan")   # inter-pupillary (iris centres)
    icd = float(np.linalg.norm(P[133] - P[362]))                                       # inner canthi
    ocd = float(np.linalg.norm(P[33] - P[263]))                                        # outer canthi
    face_h = float(np.linalg.norm(P[10] - P[152]))
    face_w = float(np.linalg.norm(P[234] - P[454]))
    return {"iod_px": iod, "intercanthal_px": icd, "biocular_px": ocd, "face_height_px": face_h,
            "face_width_px": face_w}


def derived_polygons(landmarks: np.ndarray) -> dict[str, np.ndarray]:
    """Geometric regions not covered by the mesh. Returns (N,2) float polygons in image px.

    * hairline_band: band above the mesh top contour, from the contour out to 35% of the brow-to-mesh-top
      distance beyond it (pushed outward from the face centre). Where the scalp hairline is visible it lies in
      this band for most adults (mesh top sits on the upper forehead); hair coverage of the band therefore
      indicates whether a hairline can be assessed.
    * jawline_band: band straddling the jaw contour, half-width 4% of face height on each side.
    * neck: quadrilateral strip below the jaw contour extending 45% of face height downward (in face-up direction).
    * face_oval: the mesh outline.
    """
    P = _lm2d(landmarks)
    centre = P[FACE_OVAL].mean(axis=0)
    up = P[10] - P[152]
    face_h = np.linalg.norm(up) + 1e-9
    up = up / face_h
    out: dict[str, np.ndarray] = {}

    top = P[MESH_TOP]
    brow_mid = 0.5 * (P[105] + P[334])
    d_brow_top = np.linalg.norm(P[10] - brow_mid)
    radial = top - centre
    radial /= np.linalg.norm(radial, axis=1, keepdims=True) + 1e-9
    w = np.linspace(0, np.pi, len(top))
    ext = (0.15 + 0.85 * np.sin(w)) * 0.35 * d_brow_top    # smaller at the temples, full at the midline
    outer = top + radial * ext[:, None]
    out["hairline_band"] = np.vstack([top, outer[::-1]])

    jaw = P[JAW_CONTOUR]
    tang = np.gradient(jaw, axis=0)
    nrm = np.stack([tang[:, 1], -tang[:, 0]], axis=1)
    nrm /= np.linalg.norm(nrm, axis=1, keepdims=True) + 1e-9
    # orient outward (away from the centre)
    sgn = np.sign(np.sum((jaw - centre) * nrm, axis=1, keepdims=True))
    sgn[sgn == 0] = 1
    nrm *= sgn
    hw = 0.04 * face_h
    out["jawline_band"] = np.vstack([jaw + nrm * hw, (jaw - nrm * hw)[::-1]])

    neck_top = P[[172, 136, 150, 149, 176, 148, 152, 377, 400, 378, 379, 365, 397]]
    neck_bot = neck_top - up[None] * 0.45 * face_h
    # narrow the neck strip towards its bottom (necks are narrower than the jaw)
    cx = neck_bot.mean(axis=0)
    neck_bot = cx + (neck_bot - cx) * 0.8
    out["neck"] = np.vstack([neck_top, neck_bot[::-1]])
    out["face_oval"] = P[FACE_OVAL]
    return out


def region_polygons(landmarks: np.ndarray) -> dict[str, list[np.ndarray]]:
    """All region polygons (lists of (N,2) arrays so that unions can hold several parts)."""
    P = _lm2d(landmarks)
    polys: dict[str, list[np.ndarray]] = {k: [P[v]] for k, v in REGION_POLYGONS.items()}
    for k, v in derived_polygons(landmarks).items():
        polys[k] = [v]
    for k, parts in UNIONS.items():
        polys[k] = [polys[p][0] for p in parts]
    return polys


def rasterize(polys: dict[str, list[np.ndarray]], roi: tuple[int, int, int, int], scale: float,
              shape: tuple[int, int]) -> dict[str, np.ndarray]:
    """Rasterise polygons into float32 masks on an ROI grid.

    roi = (x0, y0, x1, y1) in image px; scale = grid px per image px; shape = (h, w) of the grid.
    Anti-aliased edges (cv2.LINE_AA with 4-bit sub-pixel precision).
    """
    import cv2
    x0, y0 = roi[0], roi[1]
    shift = 4
    out = {}
    for name, parts in polys.items():
        m = np.zeros(shape, np.uint8)
        pts = [np.round(((p - [x0, y0]) * scale) * (1 << shift)).astype(np.int32) for p in parts]
        cv2.fillPoly(m, pts, 255, lineType=cv2.LINE_AA, shift=shift)
        out[name] = m.astype(np.float32) / 255.0
    return out
