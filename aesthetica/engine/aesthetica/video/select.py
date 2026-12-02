"""Informative frame selection with redundancy handling and human-readable reasons.

Quality of a screened frame (0..1, product of documented soft terms; see ``frame_quality``):
  sharpness relative to the best frame at a similar yaw, motion (landmark speed vs the 0.5 % IOD/frame stability
  gate of ROBUSTNESS_SPEC f.2), expression (spec gates smile <= 0.2, jawOpen <= 0.1, blink <= 0.3, brow <= 0.25 with
  soft ramps), temporarily occluded regions, face size (outer-canthal distance), exposure clipping and pitch.
Hard rejections: no face, two faces of similar size (subject ambiguous), outer-canthal distance < 25 px.

Pose bins (yaw > 0 = subject turned to their own left, camera sees their right cheek):
  frontal |yaw| <= 10;  oblique (15..30) left/right;  three-quarter (35..55) left/right;  profile-ish (>= 65).
Frames in the gaps can fill an empty neighbouring bin (tolerance 5 deg) and say so.

Redundancy: near-identical frames are not independent evidence. Pairwise correlation
  rho_ij = k_pose * k_expr * [rho_sys + (1 - rho_sys) exp(-|dt| / tau)]     (same kernel as fusion.correlation_matrix)
gives the effective sample size ESS = (sum w)^2 / (w^T rho w) of any frame set, and agglomerative clustering
(average linkage on 1 - rho, cut at rho >= 0.6) groups near-duplicates for display.

Greedy selection (deterministic; ties -> earlier frame): repeatedly add the frame maximising
  gain = bin_value[bin][k] * quality * (1 - max_rho(frame, already selected))
with bin values (diminishing returns per extra frame in a bin): frontal 1.0, 0.45, 0.3; three-quarter 0.8;
profile 0.7; oblique 0.6 (then 0.25), until ``max_frames`` or gain < ``MIN_GAIN``.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Optional

import numpy as np

from .track import KEY_REGIONS, FrameRecord

BINS = (("frontal", -10.0, 10.0), ("oblique_left", 15.0, 30.0), ("oblique_right", -30.0, -15.0),
        ("three_quarter_left", 35.0, 55.0), ("three_quarter_right", -55.0, -35.0),
        ("profile_left", 65.0, 120.0), ("profile_right", -120.0, -65.0))
BIN_LABEL = {"frontal": "frontal", "oblique_left": "slightly turned to the subject's left (15-30 deg)",
             "oblique_right": "slightly turned to the subject's right (15-30 deg)",
             "three_quarter_left": "three-quarter view, turned to the subject's left (~45 deg)",
             "three_quarter_right": "three-quarter view, turned to the subject's right (~45 deg)",
             "profile_left": "near-profile, turned to the subject's left", "profile_right": "near-profile, turned to the subject's right"}
BIN_VALUES = {"frontal": (1.0, 0.45, 0.3), "three_quarter_left": (0.8, 0.25), "three_quarter_right": (0.8, 0.25),
              "profile_left": (0.7,), "profile_right": (0.7,), "oblique_left": (0.6, 0.25), "oblique_right": (0.6, 0.25)}
BIN_TOL = 5.0
MIN_GAIN = 0.04
MIN_IOD_PX = 25.0
RHO_SYS = 0.5
TAU_T = 0.5
SIG_YAW, SIG_PITCH, SIG_EXPR = 15.0, 10.0, 0.25
EXPR_KEYS = ("smile", "jaw_open", "blink", "brow_up", "squint")


@dataclass
class Selection:
    selected: list                      # FrameRecord (chosen, in temporal order)
    frames: list                        # all screened FrameRecords (with quality, bin, cluster, reasons)
    clusters: list = field(default_factory=list)
    ess_all: float = 0.0
    ess_selected: float = 0.0
    coverage: dict = field(default_factory=dict)
    notes: list = field(default_factory=list)

    def to_json(self, include_frames: bool = True) -> dict:
        d = {"selected": [{"frame_index": r.index, "timestamp_s": r.t, "bin": r.bin, "reason": r.reason,
                           "quality": round(r.quality, 3), "yaw": r.yaw, "pitch": r.pitch, "cluster": r.cluster,
                           "refined_from": r.refined_from} for r in self.selected],
             "n_screened": len(self.frames), "n_with_face": sum(1 for r in self.frames if r.face),
             "effective_sample_size_all": round(self.ess_all, 2),
             "effective_sample_size_selected": round(self.ess_selected, 2),
             "n_clusters": len(self.clusters), "clusters": self.clusters, "coverage": self.coverage,
             "notes": self.notes}
        if include_frames:
            d["frames"] = [r.to_json() for r in self.frames]
        return d


def bin_of(yaw: Optional[float], tol: float = 0.0) -> Optional[str]:
    if yaw is None:
        return None
    for name, lo, hi in BINS:
        if lo - tol <= yaw <= hi + tol:
            return name
    return None


def _ramp(v: float, lo: float, hi: float, floor: float) -> float:
    """1 below lo, linearly down to ``floor`` at hi and beyond."""
    if v <= lo:
        return 1.0
    if v >= hi:
        return floor
    return 1.0 - (1.0 - floor) * (v - lo) / (hi - lo)


def frame_quality(r: FrameRecord, ctx: dict) -> tuple[float, dict, Optional[str]]:
    """(quality 0..1, terms, hard-rejection reason or None)."""
    if not r.face:
        return 0.0, {}, "no face found"
    if r.second_face_rel_area >= 0.7:
        return 0.0, {}, f"{r.n_faces} faces of similar size (subject ambiguous)"
    if r.iod_px < MIN_IOD_PX:
        return 0.0, {}, f"face too small ({r.iod_px:.0f} px between the outer eye corners)"
    if getattr(r, "other_person", False):
        return 0.0, {}, "appears to show a different person than the main subject of the video"
    if getattr(r, "identity_uncertain", False):
        return 0.0, {}, "appearance differs from the rest of the clip (occlusion, blur or another person)"
    t = {}
    t["sharpness"] = float(np.clip(r.rel_sharpness if r.rel_sharpness is not None else 0.5, 0.05, 1.0))
    mo = r.motion if r.motion is not None else 0.0
    t["motion"] = 1.0 / (1.0 + (mo / 0.01) ** 2)
    e = r.expr or {}
    blink_lo = 0.3 if not ctx.get("eyes_closed_throughout") else 2.0
    t["expression"] = (_ramp(e.get("smile", 0), 0.2, 0.5, 0.15) * _ramp(e.get("jaw_open", 0), 0.1, 0.3, 0.15)
                       * _ramp(e.get("blink", 0), blink_lo, blink_lo + 0.4, 0.2) * _ramp(e.get("brow_up", 0), 0.25, 0.6, 0.4)
                       * _ramp(e.get("pucker", 0), 0.3, 0.6, 0.4))
    occ = [x for x in r.occluded]
    t["occlusion"] = 0.15 if any(x in KEY_REGIONS for x in occ) else (0.5 if occ else 1.0)
    t["size"] = float(np.clip(r.iod_px / 80.0, 0.3, 1.0))
    ch = (r.clipped_hi or 0.0) + (r.clipped_lo or 0.0)
    t["exposure"] = _ramp(ch, 0.02, 0.2, 0.3)
    t["pitch"] = math.exp(-0.5 * ((r.pitch or 0.0) / 15.0) ** 2)
    q = float(np.prod(list(t.values())))
    return q, t, None


def correlation(a: FrameRecord, b: FrameRecord, rho_sys: float = RHO_SYS, tau: float = TAU_T) -> float:
    if a is b:
        return 1.0
    d2 = 0.0
    if a.yaw is not None and b.yaw is not None:
        d2 += ((a.yaw - b.yaw) / SIG_YAW) ** 2
    if a.pitch is not None and b.pitch is not None:
        d2 += ((a.pitch - b.pitch) / SIG_PITCH) ** 2
    de = math.sqrt(sum(((a.expr or {}).get(k, 0.0) - (b.expr or {}).get(k, 0.0)) ** 2 for k in EXPR_KEYS))
    kt = math.exp(-abs((a.t or 0.0) - (b.t or 0.0)) / tau)
    return math.exp(-0.5 * d2) * math.exp(-0.5 * (de / SIG_EXPR) ** 2) * (rho_sys + (1 - rho_sys) * kt)


def ess(frames: list[FrameRecord], weights=None) -> float:
    if not frames:
        return 0.0
    w = np.ones(len(frames)) if weights is None else np.asarray(weights, float)
    R = np.array([[correlation(a, b) for b in frames] for a in frames])
    den = float(w @ R @ w)
    return float(w.sum() ** 2 / den) if den > 0 else 0.0


def _clusters(frames: list[FrameRecord], cut_rho: float = 0.6) -> list[list[int]]:
    if not frames:
        return []
    if len(frames) == 1:
        return [[0]]
    from scipy.cluster.hierarchy import fcluster, linkage
    from scipy.spatial.distance import squareform
    R = np.array([[correlation(a, b) for b in frames] for a in frames])
    D = np.clip(1.0 - R, 0.0, None)
    np.fill_diagonal(D, 0.0)
    Z = linkage(squareform(D, checks=False), method="average")
    lab = fcluster(Z, t=1.0 - cut_rho, criterion="distance")
    groups: dict[int, list[int]] = {}
    for i, l in enumerate(lab):
        groups.setdefault(int(l), []).append(i)
    return sorted(groups.values(), key=lambda g: g[0])


def _fmt_reason(r: FrameRecord, b: str, k: int, sel: list[FrameRecord], ctx: dict, n_cluster: int, rho_max: float,
                fallback: bool) -> str:
    parts = []
    neutral = r.expr_state == "neutral" or (ctx.get("eyes_closed_throughout") and r.expr_state == "eyes_closed")
    if b == "frontal" and k == 0:
        parts.append("Best frontal neutral frame" if neutral else
                     "Best available frontal frame (no frame with a neutral expression was found)")
    elif b == "frontal":
        prev = min(sel, key=lambda s: abs((s.t or 0) - (r.t or 0))) if sel else None
        gap = f"{abs((r.t or 0) - (prev.t or 0)):.1f} s from the frame at {prev.t:.1f} s" if prev is not None and prev.t is not None else ""
        parts.append(f"Additional frontal frame for averaging ({gap}; correlation with already chosen frames ~{rho_max:.2f})")
    else:
        parts.append(f"Complementary view: {BIN_LABEL.get(b, b)}" + (" (nearest available pose)" if fallback else ""))
    parts.append(f"yaw {r.yaw:+.0f} deg, pitch {r.pitch:+.0f} deg" if r.yaw is not None else "pose unknown")
    if r.rel_sharpness is not None:
        parts.append(f"sharpness {100 * r.rel_sharpness:.0f} % of the sharpest frame at a similar angle")
    if r.motion is not None:
        parts.append("steady" if r.motion < 0.005 else f"some motion ({100 * r.motion:.1f} % of eye spacing per frame)")
    st = r.expr_state
    if ctx.get("eyes_closed_throughout") and st == "eyes_closed":
        st = "neutral (eyes appear closed throughout the clip)"
    parts.append(f"expression {st}")
    if r.occluded:
        parts.append("partly occluded: " + ", ".join(r.occluded))
    else:
        parts.append("no occlusion detected")
    if n_cluster > 1:
        parts.append(f"chosen over {n_cluster - 1} near-identical frame(s) that add little independent information")
    return "; ".join(parts) + "."


def select_frames(frames, faces=None, poses=None, qualities=None, max_frames: int = 8, rho_sys: float = RHO_SYS) -> Selection:
    """Select informative frames. ``frames``: FrameRecords from ``track.screen`` (preferred) - or ImageInputs with
    parallel ``faces`` (FaceObservation|None), ``poses`` (CameraPose|None) and ``qualities`` (dicts with optional
    keys rel_sharpness, motion, occluded) per ARCHITECTURE §8."""
    recs = _coerce(frames, faces, poses, qualities)
    with_face = [r for r in recs if r.face]
    ctx = {"eyes_closed_throughout": bool(with_face) and
           float(np.median([(r.expr or {}).get("blink", 0.0) for r in with_face])) > 0.5}
    cand = []
    for r in recs:
        q, terms, rej = frame_quality(r, ctx)
        r.quality, r.quality_terms, r.rejected = q, terms, rej
        r.bin = bin_of(r.yaw)
        r.selected = False
        r.reason = None
        if rej is None:
            cand.append(r)
    # clusters of near-identical frames (for display + redundancy explanations)
    groups = _clusters(cand)
    clusters = []
    for ci, g in enumerate(groups):
        mem = [cand[i] for i in g]
        for m in mem:
            m.cluster = ci
        rep = max(mem, key=lambda m: (m.quality, -m.index))
        clusters.append({"id": ci, "n": len(mem), "frames": [m.index for m in mem], "representative": rep.index,
                         "yaw_range": [round(min(m.yaw for m in mem if m.yaw is not None), 1) if any(m.yaw is not None for m in mem) else None,
                                       round(max(m.yaw for m in mem if m.yaw is not None), 1) if any(m.yaw is not None for m in mem) else None],
                         "t_range": [mem[0].t, mem[-1].t]})
    # greedy selection (gains use quality relative to the best candidate, so clips where every frame is imperfect,
    # e.g. smiling throughout, still yield the best available frames; absolute quality is reported)
    q_max = max((r.quality for r in cand), default=1.0) or 1.0
    sel: list[FrameRecord] = []
    count: dict[str, int] = {}
    while len(sel) < max_frames:
        best = None
        for r in cand:
            if r in sel:
                continue
            b = r.bin
            fallback = False
            if b is None:
                b = bin_of(r.yaw, BIN_TOL)
                fallback = b is not None
            if b is None:
                continue
            vals = BIN_VALUES[b]
            k = count.get(b, 0)
            if k >= len(vals):
                continue
            if fallback and any(s.bin == b for s in sel):
                continue
            rho_max = max((correlation(r, s, rho_sys) for s in sel), default=0.0)
            gain = vals[k] * (r.quality / q_max) * (1.0 - rho_max) * (0.9 if fallback else 1.0)
            key = (gain, -r.index)
            if best is None or key > best[0]:
                best = (key, r, b, k, rho_max, fallback)
        if best is None or best[0][0] < MIN_GAIN:
            break
        _, r, b, k, rho_max, fallback = best
        n_cl = sum(1 for c in cand if c.cluster == r.cluster)
        r.reason = _fmt_reason(r, b, k, sel, ctx, n_cl, rho_max, fallback)
        r.selected = True
        r.bin = b
        sel.append(r)
        count[b] = k + 1
    # rejection reasons for the rest
    for r in recs:
        if r.selected or r.rejected:
            continue
        if r.bin is None and bin_of(r.yaw, BIN_TOL) is None:
            r.rejected = "pose between the target view bins"
            continue
        same = [s for s in sel if s.cluster == r.cluster]
        if same:
            r.rejected = f"near-duplicate of selected frame {same[0].index} (same pose/expression, close in time)"
            continue
        t = r.quality_terms or {}
        weak = min(t, key=t.get) if t else None
        if weak and t[weak] < 0.6:
            r.rejected = {"sharpness": "less sharp than other frames at this angle", "motion": "motion blur risk (head moving)",
                          "expression": f"expression not neutral ({r.expr_state})", "occlusion": "region(s) occluded: " + ", ".join(r.occluded),
                          "size": "face small", "exposure": "exposure clipping", "pitch": "head tilted up/down"}.get(weak, weak)
        else:
            r.rejected = "lower information gain than the chosen frames (view bin already covered)"
    sel.sort(key=lambda r: r.index)
    cov = {}
    for name, _, _ in BINS:
        n_c = sum(1 for r in cand if r.bin == name)
        cov[name] = {"n_candidates": n_c, "n_selected": sum(1 for r in sel if r.bin == name)}
    notes = []
    if ctx["eyes_closed_throughout"]:
        notes.append("Eyes appear closed (or are detected as closed) throughout the clip; eye measurements will be unavailable.")
    missing = [BIN_LABEL[b] for b in ("frontal", "three_quarter_left", "three_quarter_right") if cov[b]["n_candidates"] == 0]
    if missing:
        notes.append("No usable frames for: " + "; ".join(missing) + ".")
    occl = sorted({x for r in recs for x in r.occluded})
    if occl:
        ts = [r.t for r in recs if r.occluded and r.t is not None]
        notes.append(f"Temporary occlusion detected ({', '.join(occl)}) between {min(ts):.1f} s and {max(ts):.1f} s; "
                     "those frames were avoided.")
    return Selection(selected=sel, frames=recs, clusters=clusters, ess_all=ess(cand), ess_selected=ess(sel),
                     coverage=cov, notes=notes)


def _coerce(frames, faces, poses, qualities) -> list[FrameRecord]:
    if frames and isinstance(frames[0], FrameRecord):
        return list(frames)
    from .track import expression_from_blendshapes
    out = []
    for k, fr in enumerate(frames or []):
        face = faces[k] if faces else None
        pose = poses[k] if poses else None
        q = (qualities[k] if qualities else None) or {}
        r = FrameRecord(index=int(getattr(fr, "frame_index", None) or k), t=getattr(fr, "timestamp_s", None))
        if face is not None:
            r.face = True
            r.n_faces = int(getattr(face, "n_faces_in_image", 1) or 1)
            r.iod_px = float((getattr(face, "meta", {}) or {}).get("iod_px") or np.linalg.norm(face.landmarks[33, :2] - face.landmarks[263, :2]))
            r.expr, r.expr_state = expression_from_blendshapes(face.blendshapes or {})
            r.landmarks = face.landmarks
        if pose is not None:
            r.yaw, r.pitch, r.roll = float(pose.yaw), float(pose.pitch), float(pose.roll)
        r.rel_sharpness = q.get("rel_sharpness")
        r.motion = q.get("motion")
        r.occluded = list(q.get("occluded") or [])
        out.append(r)
    return out
