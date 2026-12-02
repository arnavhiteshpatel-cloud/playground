"""Positive-evidence gate: is this an UPRIGHT LATERAL HEAD? (status 'not_a_profile' otherwise, no measurements).

The pipeline sends every input without a frontal face to the profile module (upside-down photos, objects, backs of
heads, oblique views). Each check below must pass; failures are returned as human-readable reasons.
Thresholds were set on development data (renders of the CC-BY scan at 75-110 deg yaw and the London profile photos,
which must all pass) and negatives (rotated/upside-down faces, objects, back-of-head and 45-55 deg renders, London
frontal/three-quarter photos): research/profile/results/gate_eval.json.
"""
from __future__ import annotations

import numpy as np

from . import curve as C

MIN_PROT_MM, MAX_PROT_MM = 9.5, 32.0       # nasal protrusion from the outline within +-25 mm arc
DORSUM_ARC_MM = (22.0, 80.0)               # arc n -> prn
COLUMELLA_ARC_MM = (5.0, 45.0)             # arc prn -> sn (smiling photos reached 41 mm)
DORSUM_TO_COLUMELLA_MIN = 0.9              # dorsum vs lower nasal outline (upside-down outlines: 0.56-0.69)
OBLIQUE_PROT_MAX = 11.5                    # weak protrusion ...
OBLIQUE_EAR_RATIO_MIN = 3.3                # ... AND ear far behind (x(n') - x(ear)) / (n'-sn): three-quarter view
FOREHEAD_FACE_HAIR_MIN = 0.55              # labels inside the outline 5-30 mm above g: face skin or hair
FACING_SKIN_MIN = 0.30                     # face-skin fraction inside the facing-side head outline
FACE_SKIN_ASYMMETRY_MIN = 0.25             # facing side minus back side (frontal photos with hair: ~0.0-0.05)
SECOND_PROTRUSION_MAX = 0.9                # any protrusion ABOVE the nose (brow/forehead) must be smaller than it


def _canon_to_head(P, pitch, ctr):
    return C.rotate(np.atleast_2d(P), -np.radians(pitch), ctr)


def _mask_points(sil, name, thr=0.5, max_pts=4000):
    """Canonical image coordinates (face -> +x) of crop-grid pixels where mask > thr."""
    m = sil.masks.get(name)
    if m is None:
        return np.zeros((0, 2))
    yy, xx = np.nonzero(m > thr)
    if len(yy) > max_pts:
        sel = np.linspace(0, len(yy) - 1, max_pts).astype(int)
        yy, xx = yy[sel], xx[sel]
    x0, y0 = sil.crop_box[0], sil.crop_box[1]
    ws = sil.crop_scale
    X = (xx + 0.5) / ws + x0          # corner-convention image px
    Y = (yy + 0.5) / ws + y0
    if sil.facing < 0:
        W = sil.meta.get("image_w")
        X = W - X
    return np.c_[X, Y]


def evaluate(sil, lm, pitch: float, ctr, unit: float, ear: dict | None, mp_yaw: float | None = None) -> tuple[bool, dict, list]:
    """sil: Silhouette (pass 0); lm: ProfileLandmarks in the head frame; pitch/ctr: frame used for lm; unit: px/mm.
    Returns (ok, checks, reasons)."""
    checks, reasons = {}, []
    h = lm.hits
    mm = unit

    def fail(key, why, **ev):
        checks[key] = {"ok": False, **ev}
        reasons.append(why)

    def ok(key, **ev):
        checks[key] = {"ok": True, **ev}

    # 1. required nasal landmarks
    need = [k for k in ("n", "prn", "sn") if k not in h]
    if need:
        fail("nasal_landmarks", f"no profile nose found (missing {', '.join(need)})", missing=need)
        return False, checks, reasons
    ok("nasal_landmarks")
    s = lm.s
    i_n, i_p, i_s = h["n"].index, h["prn"].index, h["sn"].index
    # 2. single convex nasal protrusion of plausible size
    prot = float(lm.extras.get("prn_protrusion_mm", 0.0))
    second = float(lm.extras.get("second_protrusion_mm", 0.0))
    if not (MIN_PROT_MM <= prot <= MAX_PROT_MM):
        fail("nasal_protrusion", f"nasal protrusion {prot:.1f} mm outside the profile range {MIN_PROT_MM}-{MAX_PROT_MM} mm "
             "(frontal/oblique view or not a face)", value=prot)
    elif second > SECOND_PROTRUSION_MAX * prot:
        fail("nasal_protrusion", f"no single dominant nasal protrusion (protrusion above the nose {second:.1f} mm vs "
             f"nose {prot:.1f} mm)", value=prot, second=second)
    else:
        ok("nasal_protrusion", value=prot, second=second)
    # 3. nose geometry along the outline (order + arc lengths + dorsum/columella asymmetry: fails upside down)
    dors = (s[i_p] - s[i_n]) / mm
    colu = (s[i_s] - s[i_p]) / mm
    geo_ok = (DORSUM_ARC_MM[0] <= dors <= DORSUM_ARC_MM[1] and COLUMELLA_ARC_MM[0] <= colu <= COLUMELLA_ARC_MM[1]
              and dors >= DORSUM_TO_COLUMELLA_MIN * colu)
    if geo_ok:
        ok("nose_geometry", dorsum_arc_mm=dors, columella_arc_mm=colu)
    else:
        fail("nose_geometry", f"nose outline implausible for an upright profile (dorsum arc {dors:.0f} mm, "
             f"tip-to-subnasale arc {colu:.0f} mm)", dorsum_arc_mm=dors, columella_arc_mm=colu)
    # 4. upright head: the outline above glabella is forehead (face skin or hair), not neck/shoulder/clothes
    lab = sil.labels
    if "g" in h and lab is not None and len(lab) == len(sil.anterior_canon):
        Pc = C.rotate(lm.curve, np.radians(pitch), ctr)             # back to canonical image coords
        ig = h["g"].index
        a = int(np.searchsorted(s, s[ig] - 30.0 * mm)); b = int(np.searchsorted(s, s[ig] - 5.0 * mm))
        idx = np.arange(max(0, a), max(a + 1, b))
        if len(idx) >= 3:
            nn = np.array([C.nearest_index(sil.anterior_canon, q) for q in Pc[idx[:: max(1, len(idx) // 25)]]])
            frac = float(np.mean(np.isin(lab[nn], ["face", "hair"])))
            if frac >= FOREHEAD_FACE_HAIR_MIN:
                ok("forehead_above_glabella", face_or_hair_fraction=frac)
            else:
                fail("forehead_above_glabella", f"the outline above the glabella is not forehead/hair ({frac:.0%} face or "
                     "hair): head not upright or not a face", face_or_hair_fraction=frac)
    # 5. head above body: clothing and (scalp) hair positions relative to the face, in the head frame
    yn, yp = h["n"].xy[1], h["prn"].xy[1]
    ymax_face = h["me"].xy[1] if "me" in h else (h["pg"].xy[1] if "pg" in h else yp + 60 * mm)
    face_area = float((sil.masks["face_skin"] > 0.5).sum()) if sil.masks.get("face_skin") is not None else 0.0
    for name, rule in (("clothes", "below"), ("hair_multiclass", "above")):
        m = sil.masks.get(name)
        if m is None:
            continue
        area = float((m > 0.5).sum())
        # only substantial regions count (stray 'hair' pixels on stubble/shadows of bald heads are ignored)
        if area < 0.3 * max(face_area, 1.0):
            continue
        P = _mask_points(sil, name)
        Q = _canon_to_head(P, pitch, ctr)
        if rule == "below":
            v = float(np.median(Q[:, 1]))
            good = v > yp
            why = "clothing above the face: image upside down or not a person"
        else:
            v = float(np.percentile(Q[:, 1], 20))      # the upper part of the hair (scalp) must be above the nose
            good = v < yp
            why = "scalp hair below the face: image upside down"
        checks[f"{name}_position"] = {"ok": bool(good), "y_rel_prn_mm": (v - yp) / mm, "area_rel_face": area / max(face_area, 1.0)}
        if not good:
            reasons.append(why)
    # 6. face skin on the facing side of the head outline
    ev = sil.facing_evidence
    fside = ev.get("face_skin_boundary_R" if sil.facing > 0 else "face_skin_boundary_L", 0.0)
    fback = ev.get("face_skin_boundary_L" if sil.facing > 0 else "face_skin_boundary_R", 0.0)
    if fside >= FACING_SKIN_MIN and fside - fback >= FACE_SKIN_ASYMMETRY_MIN:
        ok("face_skin_facing_side", value=fside, back=fback)
    else:
        fail("face_skin_facing_side", f"face skin is not one-sided (facing side {fside:.2f}, back {fback:.2f}): frontal, "
             "back-of-head or not a face", value=fside, back=fback)
    # 7. ear (if found) behind and level with the face; a weak nose together with an ear far behind the face is a
    #    three-quarter view turned towards the camera (renders at 55 deg: ratio 3.9-4.0, protrusion 10.0 mm; London
    #    profiles: ratio <= 3.8, renders at 75-110 deg: <= 2.3)
    if ear and ear.get("detected") and "ear_pt_head" in ear:
        e = np.asarray(ear["ear_pt_head"])
        behind = (h["n"].xy[0] - e[0]) / mm
        level_ok = (yn - 25 * mm) <= e[1] <= (ymax_face + 10 * mm)
        good = behind > 30 and level_ok
        ratio = float(ear.get("ear_depth_ratio", 0.0))
        oblique = prot < OBLIQUE_PROT_MAX and ratio > OBLIQUE_EAR_RATIO_MIN
        checks["ear_position"] = {"ok": bool(good and not oblique), "behind_n_mm": float(behind), "ear_ratio": ratio}
        if not good:
            reasons.append("ear-like structure not behind and level with the face")
        if oblique:
            reasons.append(f"three-quarter view: weak nasal protrusion ({prot:.1f} mm) and ear far behind the face "
                           f"({ratio:.1f} nasal heights)")
    return (len(reasons) == 0), checks, reasons
