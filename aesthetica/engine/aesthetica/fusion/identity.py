"""Same-subject consistency check for the inputs of ONE analysis (audit B-01: photos / video frames of different
people must never be fused or scored together).

THIS IS NOT IDENTITY RECOGNITION. An appearance embedding of each input (the SigLIP-B/16 image embedding that the
methodology module already computes in memory, ``aesthetics.input_features``) is compared ONLY with the embeddings
of the other inputs of the same analysis. Embeddings are kept in memory for the duration of the analysis, are never
written to result.json, logs or disk, and are never compared with anything outside the analysis (no gallery, no
database, no enrolment). result.json only receives pairwise similarity values among the user's own inputs (rounded)
and the decision.

Primary cue: centred cosine similarity s_ij = cos(e_i - m, e_j - m), m = cohort mean (``_cohort_mean``).
Thresholds per view-pair class (view = frontal-ish if |yaw| <= 20 deg, oblique if 20 < |yaw| <= 60; profile views are
not compared), calibrated on the London face set (102 people; neutral vs smiling front, front vs 3/4, left vs right
3/4; ``_dev_identity_calib.py``):
  * s < T_DIFF[class]  -> "different"   (T_DIFF = 2nd percentile of same-person pairs: FRR ~2 % in sample)
  * s >= T_SAME[class] -> "same"        (T_SAME = 99th percentile of different-person pairs: FAR ~1 % in sample)
  * between            -> "unconfirmed" (kept together, reported)
Secondary cue (reported; decisive only without the embedding model): geometric shape consistency = RMS residual
of the rigid-landmark frontalised shapes after similarity alignment, % of the eye spacing (London AUC only
0.83 frontal / 0.69 cross-pose - weak).

Grouping (deterministic): inputs ordered by quality (frontal-most, then resolution); each joins the first group in
which it is "different" from no member, else opens a new group. Decision:
  * one group                          -> consistent (unconfirmed pairs are reported)
  * largest group > half of the inputs -> majority: other groups excluded ("appears to show a different person")
  * otherwise                          -> no clear majority: inputs analysed separately, no fusion, no overall score.
"""
from __future__ import annotations

import math
from typing import Callable, Optional

import numpy as np

import hashlib
import json
from pathlib import Path

FRONTAL_MAX_YAW = 20.0
OBLIQUE_MAX_YAW = 60.0
CALIBRATION_FILE = Path(__file__).with_name("identity_calibration.json")


def _load_calibration() -> dict:
    """Thresholds + the embedding-pipeline id they were calibrated on (written by _dev_identity_calib.py)."""
    try:
        return json.loads(CALIBRATION_FILE.read_text())
    except (OSError, ValueError):
        return {}


CALIBRATION = _load_calibration()
# centred-cosine thresholds by view-pair class (London calibration, fusion/README.md)
T_DIFF = dict(CALIBRATION.get("t_diff") or {"ff": 0.73, "fo": 0.50, "oo": 0.80})
T_SAME = dict(CALIBRATION.get("t_same") or {"ff": 0.83, "fo": 0.71, "oo": 0.87})


def embedding_pipeline() -> dict:
    """Description of the embedding the pipeline compares: exactly what ``aesthetics.input_features`` produces
    (model id from the methodology params, model file SHA-256, crop geometry, flip averaging, exposure
    pre-processing and its constants). ``id`` = short hash of that description."""
    from ..aesthetics import appearance as A
    try:
        from ..aesthetics import load_model
        _, P = load_model()
        am = (P or {}).get("appearance_model") or {}
    except Exception:  # noqa: BLE001
        am = {}
    mid = am.get("model_id", A.MODEL_ID)
    pre = am.get("preproc", "plain")
    d = {"model_id": mid, "model_sha256": A.MODELS.get(mid, {}).get("sha256"), "crop": "loose",
         "iod_frac": A.LOOSE_IOD_FRAC, "size": A.OUT_SIZE, "flip_mean": True, "preproc": pre}
    if pre == "expnorm_v1":
        d.update({"target_skin_y": getattr(A, "TARGET_SKIN_Y", None), "gain_limits": list(getattr(A, "GAIN_LIMITS", ()))})
    d["id"] = hashlib.sha256(json.dumps(d, sort_keys=True).encode()).hexdigest()[:16]
    return d


def calibration_matches() -> tuple[bool, str]:
    """(True, "") if the thresholds were calibrated on the embedding pipeline in use, else (False, explanation)."""
    want = (CALIBRATION.get("embedding_pipeline") or {}).get("id")
    try:
        cur = embedding_pipeline()
    except Exception as e:  # noqa: BLE001
        return False, f"embedding pipeline unknown ({type(e).__name__})"
    if want and want == cur["id"]:
        return True, ""
    return False, (f"same-subject thresholds were calibrated for embedding pipeline {want} but {cur['id']} "
                   f"({cur.get('preproc')}) is in use: verdicts are less reliable")
# geometric fallback (only used when no embedding is available): same-person London frontal pairs p99.5
GEO_DIFF_PCT_IOD = 4.5
PRIVACY_NOTE = ("Same-subject check: each input's appearance embedding was compared only with the other inputs of "
                "this analysis to detect photos of different people; this is not identity recognition - the "
                "embeddings stay in memory, are never stored or written to the result, and are never compared with "
                "anything else.")

_M = None


def cohort_mean() -> np.ndarray:
    global _M
    if _M is None:
        from ._cohort_mean import COHORT_MEAN
        _M = np.asarray(COHORT_MEAN, float)
    return _M


def centred_cos(a, b) -> float:
    m = cohort_mean()
    x = np.asarray(a, float) - m
    y = np.asarray(b, float) - m
    return float(x @ y / (np.linalg.norm(x) * np.linalg.norm(y) + 1e-12))


def view_of(yaw) -> Optional[str]:
    if yaw is None:
        return "f"
    a = abs(float(yaw))
    if a <= FRONTAL_MAX_YAW:
        return "f"
    if a <= OBLIQUE_MAX_YAW:
        return "o"
    return None


def pair_class(ya, yb) -> Optional[str]:
    va, vb = view_of(ya), view_of(yb)
    if va is None or vb is None:
        return None
    return "".join(sorted((va, vb)))


def geo_distance(La, Lb) -> Optional[float]:
    """RMS 2D residual (% of eye spacing) of two frontalised rigid-landmark shapes after similarity alignment."""
    from ..geometry.shape import RIGID_IDS, ipd_proxy, umeyama
    if La is None or Lb is None:
        return None
    A = np.asarray(La, float)
    B = np.asarray(Lb, float)
    if A.shape[0] < 468 or B.shape[0] < 468 or not (np.isfinite(A[RIGID_IDS]).all() and np.isfinite(B[RIGID_IDS]).all()):
        return None
    A = A / (ipd_proxy(A) + 1e-12)
    B = B / (ipd_proxy(B) + 1e-12)
    s, R, t = umeyama(A[RIGID_IDS], B[RIGID_IDS])
    r = (s * (R @ A[RIGID_IDS].T)).T + t - B[RIGID_IDS]
    return float(100.0 * np.sqrt((r[:, :2] ** 2).sum(1).mean()))


def judge(s: Optional[float], cls: Optional[str], geo: Optional[float]) -> str:
    """'same' | 'unconfirmed' | 'different' | 'unchecked' for one pair."""
    if cls is None:
        return "unchecked"
    if s is not None:
        if s < T_DIFF[cls]:
            return "different"
        if s >= T_SAME[cls]:
            return "same"
        return "unconfirmed"
    if geo is not None and cls == "ff":
        return "different" if geo > GEO_DIFF_PCT_IOD else "unconfirmed"
    return "unchecked"


def same_subject_check(items: list[dict], embed: Optional[Callable] = None,
                       max_pose_diff: Optional[float] = None, require_link: bool = False) -> dict:
    """items: [{input_id, label, yaw, quality_key (sortable, lower = better), embedding|None, shape|None,
    img/face (optional, for computing a missing embedding with ``embed(img, face)``)}].
    ``max_pose_diff`` (deg): pairs whose yaw/pitch differ by more are not compared ("unchecked"; used for video
    frames, where the same person is seen at many poses and only like-for-like views are reliable).
    ``require_link``: an input joins a group only with positive evidence (a "same"/"unconfirmed" pair with a member),
    not merely for lack of a "different" pair (used for video samples, where many pairs are left unchecked).
    Returns a JSON-safe report (no embeddings): status, groups, main, excluded, pairs, notes."""
    n = len(items)
    embs = []
    for it in items:
        e = it.get("embedding")
        if e is None and embed is not None and it.get("img") is not None and it.get("face") is not None:
            try:
                e = embed(it["img"], it["face"])
            except Exception:  # noqa: BLE001
                e = None
        embs.append(None if e is None else np.asarray(e, float))
    have_emb = sum(e is not None for e in embs)
    rel = {}
    pairs = []
    for i in range(n):
        for j in range(i + 1, n):
            cls = pair_class(items[i].get("yaw"), items[j].get("yaw"))
            if max_pose_diff is not None and cls is not None:
                dy = abs((items[i].get("yaw") or 0.0) - (items[j].get("yaw") or 0.0))
                dp = abs((items[i].get("pitch") or 0.0) - (items[j].get("pitch") or 0.0))
                if dy > max_pose_diff or dp > max_pose_diff or (cls == "oo" and
                                                                 (items[i].get("yaw") or 0) * (items[j].get("yaw") or 0) < 0):
                    cls = None
            s = centred_cos(embs[i], embs[j]) if (embs[i] is not None and embs[j] is not None) else None
            g = geo_distance(items[i].get("shape"), items[j].get("shape"))
            v = judge(s, cls, g)
            rel[(i, j)] = rel[(j, i)] = v
            pairs.append({"a": items[i]["input_id"], "b": items[j]["input_id"], "view_pair": cls,
                          "appearance_similarity": None if s is None else round(s, 2),
                          "shape_difference_pct_iod": None if g is None else round(g, 2), "verdict": v})
    order = sorted(range(n), key=lambda k: (items[k].get("quality_key", (0,)), k))
    groups: list[list[int]] = []
    for k in order:
        for g in groups:
            ok = all(rel.get((k, m)) != "different" for m in g)
            if ok and require_link:
                ok = any(rel.get((k, m)) in ("same", "unconfirmed") for m in g)
            if ok:
                g.append(k)
                break
        else:
            groups.append([k])
    groups.sort(key=lambda g: (-len(g), min(order.index(k) for k in g)))
    ids = lambda g: [items[k]["input_id"] for k in g]
    notes = [PRIVACY_NOTE]
    ok_cal, why_cal = calibration_matches()
    if not ok_cal and have_emb:
        notes.append(why_cal)
    if have_emb < n:
        notes.append(f"appearance embedding unavailable for {n - have_emb} input(s): checked by face shape only "
                     "(weak) or not at all")
    unconf = [p for p in pairs if p["verdict"] == "unconfirmed"]
    unchecked = [p for p in pairs if p["verdict"] == "unchecked"]
    excluded = []
    if n <= 1:
        status, main = "single_input", ids(groups[0]) if groups else []
    elif len(groups) == 1:
        status, main = "consistent", ids(groups[0])
    elif (_n_sources(items, groups[0]) * 2 > _n_sources(items, range(n))
          and not _has_unconfirmed(groups[0], rel)):
        # V2-08: votes are counted per SOURCE (a video's frames are one source), otherwise three frames of one
        # clip outvote - and exclude - a photo of the person the user actually meant
        # Adversarial audit v2 (V2-01): once a "different" pair shows that the set mixes people, a majority group
        # held together only by "unconfirmed" pairs is not evidence of one person (three different people:
        # tpdne_5 + tpdne_13 at similarity 0.75 outvoted and excluded tpdne_1, then were fused and scored).
        status, main = "majority", ids(groups[0])
        for g in groups[1:]:
            for k in g:
                sims = [rel_s for rel_s in (_sim(pairs, items[k]["input_id"], m) for m in main) if rel_s is not None]
                excluded.append({"input_id": items[k]["input_id"], "label": items[k].get("label"),
                                 "reason": "appears to show a different person than the other inputs" +
                                           (f" (appearance similarity {max(sims):.2f} at most; same-person pairs "
                                            f"are usually above {T_DIFF['ff']:.2f} for frontal photos)" if sims else "")})
    else:
        status, main = "no_majority", []
        for g in groups:
            for k in g:
                excluded.append({"input_id": items[k]["input_id"], "label": items[k].get("label"),
                                 "reason": "the inputs appear to show different people and no single person is in "
                                           "the majority"})
    if unconf and status in ("consistent", "majority"):
        notes.append("Could not confirm that these inputs show the same person (similarity in the uncertain range: "
                     + "; ".join(f"{p['a']}-{p['b']} {p['appearance_similarity']}" for p in unconf[:6])
                     + "). They were combined; only include photos of the same person - if one shows someone else, "
                       "remove it and run the analysis again.")
    if unchecked:
        notes.append(f"{len(unchecked)} input pair(s) not compared (profile view or no embedding)")
    return {"method": "centred SigLIP appearance-embedding cosine among this analysis' own inputs (primary) + "
                      "frontalised face-shape difference (secondary); thresholds calibrated on the London face set",
            "status": status, "n_inputs": n, "groups": [ids(g) for g in groups], "main": main, "excluded": excluded,
            "pairs": pairs, "thresholds": {"different_below": T_DIFF, "same_at_or_above": T_SAME,
                                           "embedding_pipeline": (CALIBRATION.get("embedding_pipeline") or {}).get("id"),
                                           "calibration_matches_pipeline": ok_cal},
            "embeddings_available": have_emb, "notes": notes}


def _n_sources(items: list, idx) -> int:
    return len({items[k].get("source") or items[k]["input_id"] for k in idx})


def _has_unconfirmed(group: list, rel: dict) -> bool:
    return any(rel.get((a, b)) == "unconfirmed" for i, a in enumerate(group) for b in group[i + 1:])


def _sim(pairs, a, b):
    for p in pairs:
        if {p["a"], p["b"]} == {a, b}:
            return p["appearance_similarity"]
    return None


def embed_rgb(rgb, landmarks):
    """Embedding with exactly the pipeline of ``aesthetics.input_features`` (model + pre-processing from the params)."""
    from ..aesthetics import appearance as A
    pipe = embedding_pipeline()
    if not A.available(pipe["model_id"]):
        return None
    return A.embed_face(rgb, np.asarray(landmarks), model_id=pipe["model_id"], preproc=pipe["preproc"])


def embed_input(img, face):
    """Appearance embedding of one input via the methodology module (None if the model is not installed)."""
    from ..aesthetics import appearance as A
    if not A.available():
        return None
    return embed_rgb(getattr(img, "rgb", img), face.landmarks)

