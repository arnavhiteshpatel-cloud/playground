"""Landmark-fit plausibility from segmentation: does the landmark mesh actually sit on the visible face?

Measured: the fraction of the visible face-skin blob (multiclass 'face_skin' > 0.5, connected component that the mesh
lies on, together with hair) that is covered by the mesh face oval. On the London studio set the mesh covers
0.74-0.99 of the face skin in front views and 0.65-0.83 in 3/4 views (n=50), but only 0.05-0.48 when the landmarker
fires on an ear or fits a profile beyond its scope (n=25 profile-image detections) -> threshold 0.5 (in-sample).
Requires segmentation masks; otherwise not assessable.
"""
from __future__ import annotations
import numpy as np

from .common import Context
from .report import DetectorResult
from aesthetica.types import REGIONS


def assess_plausibility(ctx: Context) -> DetectorResult:
    import cv2
    res = DetectorResult("plausibility", "measured")
    if ctx.face is None or not ctx.has_seg():
        res.detection = "not_assessable"
        return res
    v = ctx.canon
    fs = v.seg("face_skin")
    hair = v.seg("hair")
    head = ((fs + (hair if hair is not None else 0)) > 0.5).astype(np.uint8)
    oval = v.region("face_oval") > 0.5
    n, lab = cv2.connectedComponents(head)
    ids = lab[oval & (head > 0)]
    if ids.size == 0:
        cover, area_ratio = 0.0, 0.0
    else:
        comp = lab == np.bincount(ids).argmax()
        skin = (fs > 0.5) & comp
        cover = float((oval & skin).sum() / max(skin.sum(), 1))
        area_ratio = float(oval.sum() / max(comp.sum(), 1))
    res.values = {"mesh_face_skin_coverage": cover, "mesh_head_area_ratio": area_ratio}
    if cover < ctx.cfg["plausibility"]["min_face_skin_coverage"]:
        res.add_issue(id="face.implausible_landmarks", type="face.implausible_landmarks", detection="reliable_detection",
                      penalty_by_region={r: 0.95 for r in REGIONS}, evidence=res.values,
                      affected_measurements=["all"], severity="critical",
                      impact=f"The landmark mesh covers only {100 * cover:.0f}% of the visible face skin: the detector "
                             "probably locked onto something else (e.g. an ear in a profile photo) or the head is turned "
                             "beyond the model's range. No facial measurement from this photo should be trusted.")
    return res
