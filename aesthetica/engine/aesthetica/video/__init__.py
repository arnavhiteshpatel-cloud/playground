"""Video analysis: efficient screening, tracking, per-frame quality, redundancy handling and informative frame
selection (see video/README.md).

Entry points (docs/ARCHITECTURE.md §8):
    select_frames(frames, faces, poses, qualities) -> Selection
    analyze_video(path, max_frames=8, video_id="vid0", ...) -> VideoAnalysis   # screening + selection + full-res decode

Long videos are never decoded at full resolution frame by frame: screening runs on reduced-resolution frames
(<= 6 fps, <= 240 frames), and only short windows around the chosen frames are decoded at full resolution (local
sharpness refinement), which become the per-input analysis inputs.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np

from ..errors import InputError
from ..types import ImageInput
from .decode import decode_windows, probe_video, screening_plan
from .select import Selection, select_frames, ess, BINS, BIN_LABEL  # noqa: F401
from .track import FrameRecord, screen  # noqa: F401

FINE_IOD = 128.0
VIDEO_MAX_POSE_DIFF = 15.0      # same-subject check compares only like-for-like poses within a clip


@dataclass
class VideoAnalysis:
    video_id: str
    path: str
    meta: dict
    plan: dict
    selection: Selection
    frames: list                       # ImageInput (full resolution) for the selected frames, temporal order
    timing: dict = field(default_factory=dict)
    identity: dict = field(default_factory=dict)   # same-subject check across the clip (no embeddings)

    def to_json(self, include_frames: bool = True) -> dict:
        m = {k: self.meta.get(k) for k in ("fps", "duration_s", "n_frames", "codec", "rotation_deg", "display_width",
                                           "display_height", "container")}
        return {"video_id": self.video_id, "source_name": Path(self.path).name, "meta": m,
                "screening": {k: v for k, v in self.plan.items() if k != "targets"},
                "selection": self.selection.to_json(include_frames=include_frames), "timing": self.timing,
                "identity": self.identity,
                "selected_input_ids": [f.input_id for f in self.frames]}


def _fine_sharpness(rgb: np.ndarray, L: np.ndarray) -> float:
    """Variance of the Laplacian of the inner face at full resolution, resampled to IOD <= FINE_IOD px."""
    g = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    iod = float(np.linalg.norm(L[33, :2] - L[263, :2]))
    x0, y0 = np.floor(L[:468, :2].min(0)).astype(int)
    x1, y1 = np.ceil(L[:468, :2].max(0)).astype(int)
    H, W = g.shape
    x0, y0, x1, y1 = max(0, x0), max(0, y0), min(W, x1), min(H, y1)
    if x1 - x0 < 16 or y1 - y0 < 16 or iod < 8:
        return float("nan")
    crop = g[y0:y1, x0:x1]
    k = min(1.0, FINE_IOD / iod)
    if k < 1:
        crop = cv2.resize(crop, (max(16, int(crop.shape[1] * k)), max(16, int(crop.shape[0] * k))), interpolation=cv2.INTER_AREA)
    hull = cv2.convexHull(((L[:468, :2] - [x0, y0]) * k).astype(np.float32)).astype(np.int32)
    m = np.zeros(crop.shape, np.uint8)
    cv2.fillConvexPoly(m, hull, 1)
    m = cv2.erode(m, np.ones((5, 5), np.uint8)) > 0
    lap = cv2.Laplacian(crop.astype(np.float32), cv2.CV_32F, ksize=3)
    return float(lap[m].var()) if m.sum() > 50 else float("nan")


def video_identity(recs: list, samples: list, embed=None, progress=None) -> dict:
    """Same-subject check across a clip (audit B-01: a video cutting from one person to another must not be merged).

    Sample frames (segment starts after tracker breaks + evenly spaced face frames) are embedded IN MEMORY with the
    methodology module's appearance model and grouped with ``fusion.identity`` (same thresholds as for photos).
    Every face frame inherits the group of the nearest sample of its own tracker segment. The person visible in the
    most frames is the subject; frames of other groups with >= 2 samples (or starting after a tracker break) are
    marked ``other_person``; a single deviating sample (e.g. occlusion, blur) only marks its frames
    ``identity_uncertain``. Returns a JSON-safe summary (no embeddings)."""
    from ..fusion import identity as I
    face = [r for r in recs if r.face]
    n_seg = len({r.segment for r in face})
    out = {"status": "not_checked", "n_samples": len(samples), "n_tracker_segments": n_seg, "notes": []}
    if len(samples) < 2:
        out["status"] = "single_sample"
        return out
    if embed is None:
        try:
            from ..aesthetics import appearance as A
            if not A.available():
                raise RuntimeError("appearance model not installed")
            embed = I.embed_rgb                               # same embedding pipeline as aesthetics.input_features
        except Exception as e:  # noqa: BLE001
            if n_seg > 1:
                out["notes"].append(f"The face track was interrupted {n_seg - 1} time(s) and the same-subject check "
                                    f"is unavailable ({e}); make sure the video shows only one person.")
            return out
    by_idx = {r.index: r for r in recs}
    items = []
    for k, (idx, rgb, L) in enumerate(samples):
        r = by_idx.get(idx)
        if progress is not None:      # UI granularity: ~0.3 s per sample, ~16 samples per clip (docs/PERFORMANCE.md)
            try:
                progress(k / max(1, len(samples)), f"same-person check {k + 1}/{len(samples)}")
            except Exception:  # noqa: BLE001
                pass
        try:
            e = embed(rgb, L)
        except Exception:  # noqa: BLE001
            e = None
        if e is None or r is None:
            continue
        items.append({"input_id": str(idx), "yaw": r.yaw, "pitch": r.pitch, "embedding": e,
                      "quality_key": (r.yaw is not None and abs(r.yaw) > 20, -(r.iod_px or 0.0))})
    if len(items) < 2:
        out["status"] = "single_sample"
        return out
    rep = I.same_subject_check(items, max_pose_diff=VIDEO_MAX_POSE_DIFF)
    verdict = {}
    for pr in rep["pairs"]:
        verdict[(int(pr["a"]), int(pr["b"]))] = verdict[(int(pr["b"]), int(pr["a"]))] = pr["verdict"]
    seg_of = {r.index: r.segment for r in face}
    order = sorted(int(it["input_id"]) for it in items)
    # sequential assignment (temporal continuity is the default; a change needs positive evidence): a sample joins
    # the earlier identity group it matches best (same/unconfirmed at a comparable pose); it opens a new group only if
    # every comparable earlier sample says "different" (with nothing comparable it joins the current/largest group).
    groups: list[list[int]] = []
    gid: dict[int, int] = {}
    for k, i in enumerate(order):
        earlier = order[:k]
        votes = {}
        diff_any = same_any = False
        for j in earlier:
            v = verdict.get((i, j), "unchecked")
            if v in ("same", "unconfirmed"):
                votes[gid[j]] = votes.get(gid[j], 0) + (2 if v == "same" else 1)
                same_any = True
            elif v == "different":
                diff_any = True
        if same_any:
            g = max(votes, key=lambda q: (votes[q], q))
        elif diff_any:
            g = None
        elif k > 0 and seg_of.get(i) == seg_of.get(order[k - 1]):
            g = gid[order[k - 1]]                       # same continuous track, nothing comparable: continuity
        elif groups:
            g = max(range(len(groups)), key=lambda q: (len(groups[q]), -q))   # nothing comparable: benefit of the doubt
        else:
            g = None
        if g is None:
            groups.append([i])
            gid[i] = len(groups) - 1
        else:
            groups[g].append(i)
            gid[i] = g
    # merge groups that agree when compared (more same/unconfirmed than different among comparable pairs)
    parent = list(range(len(groups)))

    def find(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a
    for a in range(len(groups)):
        for b in range(a + 1, len(groups)):
            vs = [verdict.get((i, j), "unchecked") for i in groups[a] for j in groups[b]]
            nd = sum(v == "different" for v in vs)
            ns = sum(v in ("same", "unconfirmed") for v in vs)
            if ns > nd:
                parent[find(b)] = find(a)
    merged: dict[int, list[int]] = {}
    for k, g in enumerate(groups):
        merged.setdefault(find(k), []).extend(g)
    groups = [sorted(g) for g in merged.values()]
    gid = {i: k for k, g in enumerate(groups) for i in g}
    sample_idx = sorted(gid)

    def group_of(r):
        same_seg = [i for i in sample_idx if seg_of.get(i) == r.segment]
        pool = same_seg or sample_idx
        return gid[min(pool, key=lambda i: (abs(i - r.index), i))]
    counts = {}
    assign = {}
    for r in face:
        g = group_of(r)
        assign[r.index] = g
        counts[g] = counts.get(g, 0) + 1
    main = max(counts, key=lambda g: (counts[g], -min(groups[g])))
    seg_starts = {min(r.index for r in face if r.segment == s) for s in {r.segment for r in face}}
    other, uncertain = set(), set()
    for k, g in enumerate(groups):
        if k == main:
            continue
        if len(g) >= 2 or any(i in seg_starts for i in g):
            other.add(k)
        else:
            uncertain.add(k)
    fps_t = {r.index: r.t for r in recs}
    switch_t = []
    prev = None
    for r in face:
        r.other_person = assign[r.index] in other
        r.identity_uncertain = assign[r.index] in uncertain
        cur = assign[r.index] == main
        if prev is not None and cur != prev and r.t is not None:
            switch_t.append(round(float(r.t), 1))
        prev = cur
    share = counts[main] / max(1, len(face))
    out.update({"status": "one_person" if not other else "several_people", "n_groups": len(groups),
                "main_share_of_face_frames": round(share, 3), "switch_times_s": switch_t[:20],
                "pairs_checked": len(rep["pairs"])})
    if other:
        ts = [fps_t[r.index] for r in face if r.other_person and fps_t.get(r.index) is not None]
        out["notes"].append(f"The video appears to show more than one person (appearance changes at about "
                            f"{', '.join(f'{t:.1f}' for t in switch_t[:6])} s); only frames of the person visible "
                            f"longest ({100 * share:.0f} % of face frames) were used; frames between "
                            f"{min(ts):.1f} and {max(ts):.1f} s were excluded.")
        if share < 0.6:
            out["notes"].append("No person dominates the video clearly; check that the right person was analysed.")
    if uncertain:
        out["notes"].append(f"{sum(1 for r in face if r.identity_uncertain)} screened frame(s) looked unlike the rest "
                            "of the clip (occlusion, blur or another person) and were not used.")
    out["notes"].append(I.PRIVACY_NOTE)
    return out


def _exif_for(meta: dict, rgb: np.ndarray) -> dict:
    fps = meta.get("fps") or None
    return {"has_exif": False, "video": True, "codec": meta.get("codec"), "fps": fps,
            "rotation_deg": meta.get("rotation_deg"), "orientation": 1, "focal_mm": None, "focal_35mm": None,
            "make": None, "model": None, "lens_model": None, "software": None, "digital_zoom": None, "datetime": None,
            "decode_scale": (rgb.shape[1] / meta["display_width"]) if meta.get("display_width") else None}


def analyze_video(path: str, max_frames: int = 8, video_id: str = "vid0", screen_side: int = 640,
                  max_screen: int = 240, screen_fps: float = 6.0, refine_radius: int = 2, max_side: int = 1920,
                  progress=None, cancel=None) -> VideoAnalysis:
    """Screen a video cheaply, select informative frames and decode them at full resolution.

    ``progress(fraction, message)`` is called with fractions in [0, 1]; ``cancel()`` -> True aborts (returns early;
    the caller raises its own CancelledError).
    """
    t0 = time.perf_counter()
    p = Path(path)
    if not p.exists() or not p.is_file():
        raise InputError(f"File not found: {p.name}", "not_found", {"path": str(p)})
    if p.stat().st_size == 0:
        raise InputError(f"{p.name} is empty", "no_image_data", {"path": str(p)})
    meta = probe_video(str(p))
    if not meta.get("width") and not meta.get("n_frames"):
        raise InputError(f"{p.name}: no decodable video stream", "unsupported_format", {"path": str(p)})
    plan = screening_plan(meta, max_screen=max_screen, screen_fps=screen_fps)
    if not plan["targets"]:
        raise InputError(f"{p.name}: no frames to decode", "video_decode_failed", {"path": str(p)})
    sub = (lambda f, m: progress(0.8 * f, m)) if progress else None
    recs, tim, samples = screen(str(p), meta, plan, screen_side=screen_side, progress=sub, cancel=cancel)
    if cancel is not None and cancel():
        return VideoAnalysis(video_id, str(p), meta, plan, Selection([], recs), [], {"cancelled": True})
    if not recs:
        raise InputError(f"{p.name}: could not decode any frame", "video_decode_failed", {"path": str(p)})
    t_id = time.perf_counter()
    idp = (lambda f, m: progress(0.8 + 0.04 * f, m)) if progress else None
    identity = video_identity(recs, samples, progress=idp)
    del samples                                   # sample frames (and their embeddings) are never kept
    tim["identity_s"] = round(time.perf_counter() - t_id, 3)
    t1 = time.perf_counter()
    sel = select_frames(recs, max_frames=max_frames)
    sel.notes = list(identity.get("notes") or []) + sel.notes
    t_sel = time.perf_counter() - t1
    if progress:
        progress(0.85, f"selected {len(sel.selected)} frame(s)")
    # ---- full-resolution decode of windows around the chosen frames; keep the sharpest frame of each window
    t2 = time.perf_counter()
    centres = [r.index for r in sel.selected]
    win = decode_windows(str(p), meta, centres, radius=refine_radius, max_side=max_side, cancel=cancel) if centres else {}
    fps = float(meta.get("fps") or plan.get("fps") or 30.0)
    out_frames: list[ImageInput] = []
    used = set()
    for r in sel.selected:
        best_idx = None
        if r.landmarks is not None:
            vals = {}
            for d in range(-refine_radius, refine_radius + 1):
                j = r.index + d
                if j in win and j not in used:
                    vals[j] = _fine_sharpness(win[j], r.landmarks)
            fin = {j: v for j, v in vals.items() if np.isfinite(v)}
            if fin:
                best_idx = max(fin, key=lambda j: (fin[j], -abs(j - r.index)))
                if r.index in fin and fin[best_idx] < 1.02 * fin[r.index]:
                    best_idx = r.index          # keep the screened frame unless clearly sharper (> 2 %)
        if best_idx is None:
            best_idx = r.index if r.index in win else None
        if best_idx is None:
            continue
        if best_idx != r.index:
            r.refined_from = r.index
            r.reason = (r.reason or "") + (f" Locally refined: frame {best_idx} ({best_idx - r.index:+d}) is sharper at "
                                           "full resolution than the screened frame.")
        used.add(best_idx)
        rgb = win[best_idx]
        out_frames.append(ImageInput(input_id=f"{video_id}_f{best_idx:05d}", kind="video_frame", source_path=str(p),
                                     rgb=np.ascontiguousarray(rgb), exif=_exif_for(meta, rgb), frame_index=int(best_idx),
                                     timestamp_s=best_idx / fps if fps else None))
        r.index_final = best_idx  # type: ignore[attr-defined]
    t_dec = time.perf_counter() - t2
    timing = dict(tim)
    timing.update({"selection_s": round(t_sel, 3), "full_res_decode_s": round(t_dec, 3),
                   "n_full_res_decoded": len(win), "total_s": round(time.perf_counter() - t0, 3)})
    if progress:
        progress(1.0, f"{len(out_frames)} frame(s) decoded at full resolution")
    return VideoAnalysis(video_id=video_id, path=str(p), meta=meta, plan=plan, selection=sel, frames=out_frames,
                         timing=timing, identity=identity)
