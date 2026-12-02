"""aesthetica.aesthetics.assess(measurements, inputs_summary, options) -> dict   (docs/ARCHITECTURE.md §4, §8)

Specification: docs/METHODOLOGY.md.  Policy: registry/aesthetic_model.yaml.  Fitted parameters:
registry/aesthetic_model_params.json (research/methodology/fit_final.py).

Estimand: the position of the face's AVERAGE rating by a named reference rater panel among that panel's reference
faces of the user-selected sex presentation (within-panel z), displayed as score10 = 5 + z (convention).
Two model modes:
  * appearance - holistic SigLIP-B/16 image embedding + ridge (needs ``inputs_summary[i]["aesthetic_features"]``,
                 produced by ``aesthetics.input_features(img, face, masks)``); the interpretable families are computed
                 alongside as EXPLANATORY components (not part of the score; a stacked hybrid gave no held-out gain
                 and was less pose-stable);
  * geometry   - interpretable landmark components only (no image access), with its own, larger, held-out
                 uncertainty and its own validity gate per sex.
Uncertainty components are kept separate: model (held-out residual), measurement (Monte Carlo over landmark
SDs + embedding jitter), photo conditions (inflation table), missing components (prior variance), and - never
added to the panel-average interval - individual-rater disagreement.
"""
from __future__ import annotations

import json
import math
from functools import lru_cache
from pathlib import Path
from typing import Any, Optional

import numpy as np

from . import quality_term as QT
from . import shape as S
from . import tiers as T

Z80 = 1.2815515655446004
VERSION = "aesthetica-methodology-0.1.0"


# ---------------------------------------------------------------------------------------------- loading
def _registry_dir() -> Path:
    try:
        from ..paths import registry_dir
        return Path(registry_dir())
    except Exception:  # noqa: BLE001
        return Path(__file__).resolve().parents[3] / "registry"


@lru_cache(maxsize=4)
def _load_cached(reg: str):
    import yaml
    cfg = yaml.load((Path(reg) / "aesthetic_model.yaml").read_text(), Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader))
    pfile = Path(reg) / cfg.get("params_file", "aesthetic_model_params.json")
    params = json.loads(pfile.read_text()) if pfile.exists() else None
    if params is not None:
        sh = params["shape"]
        params["_shape"] = {"idx": np.asarray(sh["landmark_index"], dtype=int)}
        for mode, m in sh["models"].items():
            params["_shape"][mode] = {k: (None if m.get(k) is None else np.asarray(m[k], dtype=float))
                                      for k in ("mean_all", "mean_female", "mean_male", "dimorph_axis", "ref3d")}
        app = params.get("appearance_model")
        if app:
            params["_app"] = {k: np.asarray(app[k], dtype=float) for k in ("coef", "emb_mean", "emb_sd")}
    return cfg, params


def load_model(registry: Optional[str] = None):
    return _load_cached(str(registry or _registry_dir()))


# ---------------------------------------------------------------------------------------------- helpers
def _get(o, k, d=None):
    if o is None:
        return d
    if isinstance(o, dict):
        return o.get(k, d)
    return getattr(o, k, d)


def _meas_dict(measurements) -> dict:
    out = {}
    for m in measurements or []:
        mid = _get(m, "id")
        if mid:
            out[mid] = m if isinstance(m, dict) else {k: _get(m, k) for k in
                                                      ("id", "name", "region", "value", "unit", "sd", "status",
                                                       "reliability", "reasons", "role")}
    return out


def _usable_value(m) -> Optional[float]:
    if not m or m.get("status") in (None, "not_measurable") or m.get("value") is None:
        return None
    try:
        v = float(m["value"])
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def _pose(inp) -> dict:
    p = inp.get("pose") or {}
    yaw, pitch = p.get("yaw"), p.get("pitch")
    off = p.get("off_axis_deg")
    if off is None and yaw is not None and pitch is not None:
        off = math.degrees(math.acos(max(-1.0, min(1.0, math.cos(math.radians(yaw)) * math.cos(math.radians(pitch))))))
    return {"yaw": yaw, "pitch": pitch, "off_axis": off, "view_class": p.get("view_class")}


def _issues(inp) -> list[dict]:
    q = inp.get("quality") or {}
    return [i if isinstance(i, dict) else (i.to_dict() if hasattr(i, "to_dict") else {}) for i in (q.get("issues") or [])]


def _fmt(x, nd=1):
    return None if x is None else round(float(x), nd)


# ---------------------------------------------------------------------------------------------- components
def shape_components(landmarks: np.ndarray, sex: str, P: dict, mode: str = "2d") -> dict:
    sh = P["_shape"][mode]
    L = np.asarray(landmarks, dtype=float)
    if mode == "3d" and sh.get("ref3d") is not None and L.shape[1] >= 3:
        xy, _ = S.procrustes_align(L[P["_shape"]["idx"], :3], sh["ref3d"])
        xy = xy[:, :2]
    else:
        xy = L[P["_shape"]["idx"], :2]
    ref = sh["mean_female"] if sex == "female" else sh["mean_male"]
    typ = S.typicality(xy, ref)
    v = S.shape_vector(xy, sh["mean_all"])
    out = {"typ": typ, "dimorph": float(v @ sh["dimorph_axis"])}
    for k, val in S.adiposity_proxies(L).items():
        out[f"adi:{k}"] = float(val)
    return out


def raw_components(landmarks, meas: dict, feats: Optional[dict], sex: str, P: dict, mode: str = "2d") -> dict:
    raw = shape_components(landmarks, sex, P, mode) if landmarks is not None else {}
    for fam, cols in P["families"].items():
        for c in cols:
            if c.startswith("m:"):
                v = _usable_value(meas.get(c[2:]))
                if v is not None:
                    raw[c] = v
            elif c.startswith("skin:") and feats and isinstance(feats.get("skin"), dict) and feats["skin"].get("ok"):
                v = feats["skin"].get(c[5:])
                if v is not None and math.isfinite(float(v)):
                    raw[c] = float(v)
    return raw


def standardise(raw: dict, sex: str, block: dict, cols: list[str]) -> dict:
    """z-score components with the model block's reference statistics for the selected sex; interaction columns
    'ix:a*b' are products of the standardised a and b (present only if both are); 'c^2' = z_c^2 - 1."""
    st = block["component_stats"][sex]
    out = {}
    for c in cols:
        if c in raw and raw[c] is not None and math.isfinite(raw[c]) and c in st:
            mu, sd = st[c]
            out[c] = (raw[c] - mu) / (sd if sd else 1.0)
    for c in cols:
        if c.startswith("ix:"):
            a, b = c[3:].split("*")
            if a in out and b in out:
                out[c] = out[a] * out[b]
        elif c.endswith("^2") and c[:-2] in out:
            out[c] = out[c[:-2]] ** 2 - 1.0          # centred squared deviation (inverted-U / U terms)
    return out


def linear_predict(x: dict, model: dict) -> tuple[float, dict, float]:
    """Ridge prediction; missing columns contribute 0 (= reference mean; never unfavourable) and their prior
    variance coef^2 (standardised feature has unit variance in the reference)."""
    pred = model["intercept"]
    contrib, miss_var = {}, 0.0
    for c, b in model["coef"].items():
        if c in x:
            contrib[c] = b * x[c]
            pred += contrib[c]
        else:
            contrib[c] = None
            miss_var += b * b
    return float(pred), contrib, float(miss_var)


def appearance_predict(emb, sex: str, P: dict) -> Optional[float]:
    if emb is None:
        return None
    e = np.asarray(emb, dtype=float).ravel()
    a = P["_app"]
    if e.shape != a["emb_mean"].shape or not np.all(np.isfinite(e)):
        return None
    xs = (e - a["emb_mean"]) / a["emb_sd"]
    am = P["appearance_model"]
    return float(am["intercept"] + xs @ a["coef"] + (am["male_indicator_coef"] if sex == "male" else 0.0))


# ---------------------------------------------------------------------------------------------- per input
def predict_input(inp: dict, meas: dict, sex: str, cfg: dict, P: dict, rng: np.random.Generator,
                  n_mc: int = 48) -> dict:
    lm = inp.get("landmarks")
    lm = np.asarray(lm, dtype=float) if lm is not None else None
    feats = inp.get("aesthetic_features") or {}
    emb = feats.get("embedding")
    want = (P.get("appearance_model") or {}).get("model_id")
    want_pre = (P.get("appearance_model") or {}).get("preproc", "plain")
    if emb is not None and want and feats.get("appearance_model") not in (None, want):
        emb = None          # embedding from a different image model: coefficients do not apply
    if emb is not None and feats.get("preproc", "plain") != want_pre:
        emb = None          # different crop pre-processing (e.g. exposure normalisation): coefficients do not apply
    p_app = appearance_predict(emb, sex, P) if P.get("appearance_model") else None
    # appearance mode: the score is the appearance model; the interpretable (explanatory) model only explains.
    # geometry mode: no image features -> the interpretable geometry model IS the score.
    mode = "appearance" if p_app is not None else "geometry"
    block = P["explanatory_model"] if mode == "appearance" else P["geometry_model"]
    smode = block.get("shape_mode", "2d")
    raw = raw_components(lm, meas, feats, sex, P, smode)
    model = block["by_sex"][sex]
    cols = block["columns"]
    w_i = 1.0
    x = standardise(raw, sex, block, cols)
    p_int, contrib, miss_var = linear_predict(x, model)
    z = p_app if mode == "appearance" else p_int
    # ---- measurement uncertainty: Monte Carlo over landmark SDs (shape/adiposity) and measurement SDs
    sims, fam_sims = [], []
    if lm is not None:
        sd = inp.get("landmark_sd")
        sd = np.asarray(sd, dtype=float) if sd is not None else None
        iod = float(np.linalg.norm(lm[33, :2] - lm[263, :2])) or 1.0
        if sd is None or sd.shape != (lm.shape[0], 2) or not np.isfinite(sd).any():
            sd = np.full((lm.shape[0], 2), 0.005 * iod)
        sd = np.where(np.isfinite(sd), sd, np.nanmedian(sd) if np.isfinite(sd).any() else 0.005 * iod)
        # TTA scatter under-states true landmark error (engine README: ~1.5 % IOD vs 0.5-0.9 % TTA SD); floor at 1 % IOD
        sd = np.maximum(sd, 0.01 * iod)
        for _ in range(n_mc):
            L2 = lm.copy()
            L2[:, :2] += rng.normal(size=(lm.shape[0], 2)) * sd
            r2 = dict(raw)
            r2.update(shape_components(L2, sex, P, smode))
            for c in cols:
                if c.startswith("m:") and c in raw:
                    m = meas.get(c[2:]) or {}
                    msd = m.get("sd")
                    if msd is not None and math.isfinite(float(msd)):
                        r2[c] = raw[c] + rng.normal() * float(msd)
            x2 = standardise(r2, sex, block, cols)
            pz, c2, _ = linear_predict(x2, model)
            sims.append(pz)
            fam_sims.append({f: sum(v for c in fc if (v := c2.get(c)) is not None) for f, fc in P["families"].items()})
    sd_geom = float(np.std(sims)) if sims else 0.0
    fam_sd = {f: float(np.std([d[f] for d in fam_sims])) for f in P["families"]} if fam_sims else {}
    # input-quality term: predicted same-person shift from the quality module's measured degradation metrics
    q = QT.quality_sd(((inp.get("quality") or {}).get("metrics") or {}), P.get("quality_model"), mode)
    if mode == "appearance":
        if q["sd"] is not None:
            floor = math.sqrt(max(q["sd"] ** 2 - q["sd_degradation"] ** 2, 0.0))
            deg = q["sd_degradation"]
        else:    # no calibrated quality model: measured photo-processing jitter (photo_jitter.py)
            j = P.get("jitter") or {}
            floor, deg = float(j.get("appearance_pred_rmse_vs_original") or j.get("appearance_pred_sd") or 0.3), 0.0
        sd_meas, sd_missing = floor, 0.0
    else:
        floor_q = math.sqrt(max((q["sd"] or 0.0) ** 2 - (q["sd_degradation"] or 0.0) ** 2, 0.0))
        sd_meas, sd_missing, deg = math.hypot(sd_geom, floor_q), math.sqrt(miss_var), (q["sd_degradation"] or 0.0)
    return {"input_id": inp.get("input_id"), "mode": mode, "z": float(z), "p_app": p_app, "p_int": p_int,
            "explanatory_only": mode == "appearance", "contrib": contrib, "x": x, "raw": raw,
            "sd_meas": sd_meas, "sd_quality": deg, "quality": q, "sd_missing": sd_missing, "sd_explanatory_meas": sd_geom,
            "fam_sd": fam_sd, "expression": ((inp.get("expression") or {}).get("state") or "unknown"),
            "missing": [c for c, v in contrib.items() if v is None]}


# ---------------------------------------------------------------------------------------------- eligibility
def eligibility(inp: dict, cfg: dict) -> tuple[bool, list[str], dict]:
    W = cfg["withholding"]
    reasons, cond = [], {}
    if not inp.get("face_detected") or inp.get("landmarks") is None:
        return False, ["no face landmarks"], cond
    p = _pose(inp)
    if p["off_axis"] is None:
        reasons.append("head pose unknown")
    elif p["off_axis"] > W["max_off_axis_deg"]:
        reasons.append(f"head turned {p['off_axis']:.0f}° from the camera axis (limit {W['max_off_axis_deg']}°): "
                       "the score is only defined for frontal-equivalent photos")
    if p["pitch"] is not None and abs(p["pitch"]) > W["max_abs_pitch_deg"]:
        reasons.append(f"head tilted {abs(p['pitch']):.0f}° up/down (limit {W['max_abs_pitch_deg']}°)")
    if p["off_axis"] is not None and p["off_axis"] > 10:
        cond["near_frontal"] = p["off_axis"]
    expr = ((inp.get("expression") or {}).get("state") or "unknown")
    if expr not in W["expressions_scored"]:
        reasons.append(f"expression '{expr}' (eye and lid features are not valid in this state)")
    elif expr in W.get("smiling_states", ["smile", "broad_smile", "open_mouth"]):
        cond["smiling"] = True
    elif expr not in ("neutral", "unknown"):
        cond["other_expression"] = expr
    ql = (inp.get("quality") or {}).get("overall_label")
    if ql in W["quality_labels_withheld"]:
        reasons.append(f"photo quality '{ql}'")
    # Adversarial audit A-06: a black bar or (drawn) sunglasses over the eyes made the quality module mark the eyes
    # 'unusable' (occlusion.sunglasses critical), yet a "complete" score was emitted - the reference/held-out photos
    # never have hidden eyes, so such a score is unsupported. Regions listed here must not be 'unusable'.
    rr = inp.get("region_reliability") or {}
    for reg in W.get("required_usable_regions", ["eyes"]):
        if isinstance(rr.get(reg), dict) and rr[reg].get("label") == "unusable":
            why_r = ", ".join(dict.fromkeys(str(x).split(" (")[0].split(":")[0].strip()
                                            for x in (rr[reg].get("reasons") or [])[:2]))
            reasons.append(f"{reg} region not usable in this photo{' (' + why_r + ')' if why_r else ''}: the score "
                           "is only defined for photos where the eyes are visible")
    # A-07: several faces of similar size -> the pipeline itself reports "subject ambiguous"; a score for "the
    # largest face" could describe somebody else.
    amb = float(W.get("ambiguous_subject_rel_area", 0.70))
    others = ((inp.get("detection") or {}).get("other_faces") or [])
    if any(isinstance(o, dict) and float(o.get("relative_area") or 0.0) >= amb for o in others):
        reasons.append(f"{len(others) + 1} faces of similar size in this photo: it is not clear who the subject is")
    for i in _issues(inp):
        iid, sev = str(i.get("id") or ""), i.get("severity")
        if iid.startswith("integrity") and sev in W.get("integrity_withhold_severity", []):
            reasons.append(f"image integrity: {iid} ({sev})")
        if iid.startswith("integrity") and sev in ("moderate", "major"):
            cond["integrity"] = iid
        if iid.startswith("camera.close_distance") and sev in ("major", "critical"):
            cond["camera_close"] = iid
        if iid.startswith("occlusion") and sev in ("moderate", "major", "critical"):
            cond["occlusion"] = iid
        if iid.startswith("resolution") and sev in ("moderate", "major", "critical"):
            cond["low_resolution"] = iid
    return (len(reasons) == 0), reasons, cond


def condition_sd(conds: dict, cfg: dict, P: dict, mode: str = "geometry") -> tuple[float, list[str]]:
    infl = cfg["uncertainty"]["inflation"]
    terms, notes = [], []
    if conds.get("smiling"):
        s = ((P.get("conditions") or {}).get("smiling_sd") or {}).get(mode) or infl.get("smiling", 0.35)
        terms.append(float(s))
        notes.append("smiling photo (model shift between neutral and smiling photos of the same people)")
    if conds.get("other_expression"):
        terms.append(infl.get("other_expression", 0.15))
        notes.append(f"non-neutral expression ({conds['other_expression']})")
    if conds.get("near_frontal"):
        terms.append(infl["near_frontal_15_20deg"])
        notes.append(f"head turned {conds['near_frontal']:.0f}° (reference photos were frontal)")
    if conds.get("camera_close"):
        terms.append(infl["camera_close_major"])
        notes.append("close camera distance (perspective changes face proportions)")
    if conds.get("integrity"):
        terms.append(infl["integrity_suspected_editing"])
        notes.append("possible editing / beauty filter")
    if conds.get("occlusion"):
        terms.append(infl["occlusion_moderate"])
        notes.append("part of the face occluded")
    if conds.get("low_resolution"):
        terms.append(infl["low_resolution"])
        notes.append("low resolution")
    return float(math.sqrt(sum(t * t for t in terms))), notes


# ---------------------------------------------------------------------------------------------- texts
FAMILY_NAMES = {
    "holistic_appearance": "Holistic appearance (image model)",
    "typicality": "Shape typicality (closeness to the reference average shape)",
    "sex_typicality": "Shape sex-typicality (female faces)",
    "skin_evenness": "Skin evenness (colour and texture)",
}
# Scored families only (D-015: adiposity, symmetry, canthal tilt and feature-proportion proxies are descriptive).
FAMILY_TEXT = {
    "typicality": ("Face shape close to the reference average", "Face shape more distinctive than most reference faces",
                   "In these panels, faces whose landmark shape was closer to the same-sex average were rated somewhat "
                   "higher (measured r = -0.33 for female and -0.24 for male reference faces). Distinctive is not a defect, "
                   "and the average is not the most attractive shape."),
    "sex_typicality": ("Shape on the feminine side of the reference faces", "Shape on the less feminine side of the reference faces",
                       "For female faces, more sex-typical (feminine) landmark shape was rated higher in these panels "
                       "(r = -0.42 on the male-typical axis), with diminishing returns. Not used for male faces, where no "
                       "consistent effect exists (r = -0.02 here)."),
    "skin_evenness": ("Even skin colour and texture in this photo", "Less even skin colour/texture than most reference photos",
                      "Skin colour and texture evenness related to ratings of female reference faces (r = -0.38 to -0.45 for "
                      "unevenness) but only weakly for male faces. Lighting, makeup, filters and compression change this "
                      "measurement; skin tone itself is never scored."),
    "holistic_appearance": ("Overall appearance rated favourably by the image model", "Overall appearance rated less favourably by the image model",
                            "Holistic image model (SigLIP-B/16 embedding + ridge) trained on the reference panels; it is not decomposable "
                            "into named features and also reflects hair, grooming, expression and facial fullness in the photo."),
}
PHOTO_ISSUE_TEXT = {
    "camera.close_distance": ("Camera too close", "Close camera distance enlarges the nose and central face relative to face width "
                              "and was rated lower in experiments (Bryan et al. 2012; Ward et al. 2018). Use the rear camera from ≥1.2 m and crop."),
    "light": ("Uneven lighting", "Directional or coloured light changes skin and contour measurements; use soft, even, frontal light."),
    "pose": ("Head not facing the camera", "Turning or tilting the head shifts proportions; face the camera with a level head."),
    "view": ("Head not facing the camera", "Turning or tilting the head shifts proportions; face the camera with a level head."),
    "occlusion": ("Face partly covered", "Hair, glasses or hands over the face hide features that the analysis needs."),
    "integrity": ("Possible editing or filter", "Beauty filters or edits change skin and shape; use an unedited photo."),
    "resolution": ("Low resolution", "Fine detail (skin texture, eyelids) is not resolved; use a sharper, higher-resolution photo."),
    "integrity.blur": ("Blurry photo", "Blur hides skin texture and shifts landmarks."),
    "sharpness": ("Blurry photo", "Blur hides skin texture and shifts landmarks."),
    "exposure": ("Exposure problem", "Over/under-exposure hides skin detail and contours."),
    "noise": ("Noisy photo", "Sensor noise mimics skin texture."),
    "compression": ("Heavy compression", "JPEG artefacts mimic skin texture."),
}


def _photo_points(inp: dict) -> list[dict]:
    out, seen = [], set()
    for i in _issues(inp):
        iid = str(i.get("id") or "")
        sev = i.get("severity")
        if sev not in ("moderate", "major", "critical"):
            continue
        key = next((k for k in sorted(PHOTO_ISSUE_TEXT, key=len, reverse=True) if iid.startswith(k)), None)
        if key is None or PHOTO_ISSUE_TEXT[key][0] in seen:
            continue
        seen.add(PHOTO_ISSUE_TEXT[key][0])
        det = i.get("detection")
        out.append({"title": PHOTO_ISSUE_TEXT[key][0],
                    "explanation": PHOTO_ISSUE_TEXT[key][1] + (f" ({i.get('impact')})" if i.get("impact") else ""),
                    "category": "photography", "basis": [iid], "evidence_class": 1,
                    "confidence": "high" if det == "measured" else ("moderate" if det == "reliable_detection" else "low"),
                    "issue_ids": [iid]})
    return out


# ---------------------------------------------------------------------------------------------- main
def _withheld(reason: str, cfg: dict, extra_limits: list[str], strengths=None, weaker=None, components=None,
              trace=None, sensitivity=None, regions=None) -> dict:
    return {"status": "qualitative_only", "methodology_version": VERSION,
            "overall": {"score": None, "interval": None, "scale_id": cfg["score"]["scale_id"] if cfg else None,
                        "confidence_label": None, "basis": None, "withheld_reason": reason},
            "components": components or [], "frameworks": [], "strengths": strengths or [],
            "weaker_points": weaker or [], "interactions": [], "explanation_trace": trace or [],
            "sensitivity": sensitivity or {}, "limitations": [reason] + extra_limits, "regions": regions or []}


def _base_limitations(cfg, P, sex) -> list[str]:
    lim = [
        "The score estimates how one young, mostly UK/European online rater panel (London set) and a Central European "
        "panel (3DSK set) rated studio photos of ~100 young adults per sex; it is not a property of the person and "
        "other people or cultures may disagree.",
        "Individual raters agree with the panel average only modestly (single-rater vs panel r ≈ 0.52–0.61); the "
        "individual-rater range is shown separately and does not shrink with better photos.",
        "Reference faces are 18–54 years old (only 17 of 200 aged 35+) and mostly white; estimates for faces outside "
        "this range are extrapolations.",
        "The 1–10 scale, the 5 = median / 1 point = 1 SD anchor, tier names and tier boundaries are display "
        "conventions, not scientific facts.",
        "Studio reference photos differ from phone photos; camera distance, lighting, expression, hair and makeup "
        "change both the measurements and how people rate a face. The image model scored unfamiliar photo styles "
        "and degraded copies lower (by about 0.2-1.0 points in our tests); this is included in the interval but "
        "not corrected.",
    ]
    return lim


def assess(measurements, inputs_summary, options) -> dict:  # noqa: C901
    options = dict(options or {})
    cfg, P = load_model(options.get("_registry_dir"))
    sex = options.get("sex_presentation") or "unspecified"
    inputs = [i for i in (inputs_summary or []) if isinstance(i, dict)]
    meas = _meas_dict(measurements)
    trace: list[dict] = []
    if P is None:
        return _withheld("methodology parameters not installed (registry/aesthetic_model_params.json missing)", cfg, [])
    rng = np.random.default_rng(int(options.get("_seed", 20261202)))
    lim = _base_limitations(cfg, P, sex)
    # ---------------- choose inputs
    cands = [i for i in inputs if i.get("face_detected") and i.get("landmarks") is not None]
    sel = [i for i in cands if i.get("selected")] or cands
    trace.append({"step": "inputs", "n_inputs": len(inputs), "n_with_landmarks": len(cands),
                  "considered": [i.get("input_id") for i in sel]})
    photo_points = []
    for i in sel:
        for p in _photo_points(i):
            if p["title"] not in {q["title"] for q in photo_points}:
                photo_points.append(p)
    if not sel:
        return _withheld("no face with landmarks available", cfg, lim, weaker=photo_points, trace=trace)
    elig, excluded, conds = [], {}, {}
    for i in sel:
        ok, why, c = eligibility(i, cfg)
        if ok:
            elig.append(i)
            for k, v in c.items():
                conds.setdefault(k, v)
        else:
            excluded[i.get("input_id")] = why
    trace.append({"step": "eligibility", "eligible": [i.get("input_id") for i in elig], "excluded": excluded,
                  "conditions": conds})
    regions = describe_regions(meas, sex, P) if sex in ("female", "male") else []
    if sex not in ("female", "male"):
        reason = ("No reference selected: the score is only defined within a reference panel of the same sex "
                  "presentation, and sex presentation is never inferred from the photo. Choose 'female' or 'male' "
                  "reference in settings to see the estimate (you may view both).")
        return _withheld(reason, cfg, lim, weaker=photo_points, trace=trace, regions=regions)
    if not elig:
        why = "; ".join(sorted({w for v in excluded.values() for w in v}))
        return _withheld(f"no frontal-equivalent photo suitable for scoring ({why})", cfg, lim, weaker=photo_points,
                         trace=trace, regions=regions)
    # ---------------- predict per input and combine
    preds = [predict_input(i, meas, sex, cfg, P, rng) for i in elig]
    modes = {p["mode"] for p in preds}
    mode = "appearance" if "appearance" in modes else "geometry"
    preds = [p for p in preds if p["mode"] == mode]
    n = len(preds)
    z = float(np.mean([p["z"] for p in preds]))
    between = float(np.var([p["z"] for p in preds], ddof=1)) if n > 1 else 0.0
    sd_meas = math.sqrt(np.mean([p["sd_meas"] ** 2 for p in preds]) / n + between)
    sd_missing = float(np.mean([p["sd_missing"] for p in preds]))
    sd_quality = math.sqrt(float(np.mean([p["sd_quality"] ** 2 for p in preds])))   # photo-specific; not reduced by n
    q_contrib: dict = {}
    for p in preds:
        for k, v in (p["quality"].get("contributions") or {}).items():
            q_contrib[k] = max(q_contrib.get(k, 0.0), v)
    q_missing = sorted({k for p in preds for k in (p["quality"].get("missing") or [])})
    mp = P["appearance_model"] if mode == "appearance" else P["geometry_model"]
    sd_model = float(mp["resid_sd"][sex])
    sd_cond, cond_notes = condition_sd(conds, cfg, P, mode)
    # every user photo is outside the studio reference domain: measured cross-panel level shift (fit_final.py)
    sd_domain = float(((P.get("conditions") or {}).get("photo_domain_sd") or {}).get(mode) or 0.0)
    sd_total = math.sqrt(sd_model ** 2 + sd_meas ** 2 + sd_cond ** 2 + sd_missing ** 2 + sd_domain ** 2 + sd_quality ** 2)
    var_parts = {"model": sd_model ** 2, "photo_domain": sd_domain ** 2, "measurement": sd_meas ** 2,
                 "input_quality": sd_quality ** 2, "photo_conditions": sd_cond ** 2, "missing_components": sd_missing ** 2}
    tot_var = sum(var_parts.values())
    shares = {k: v / tot_var for k, v in var_parts.items()}
    input_share = shares["measurement"] + shares["input_quality"] + shares["photo_conditions"] + shares["missing_components"]
    trace.append({"step": "prediction", "mode": mode, "n_inputs_used": n, "z_estimate": round(z, 3),
                  "per_input": [{"input_id": p["input_id"], "z": round(p["z"], 3),
                                 "appearance_model_z": None if p["p_app"] is None else round(p["p_app"], 3),
                                 "interpretable_model_z": round(p["p_int"], 3),
                                 "interpretable_role": "explanatory only" if p["explanatory_only"] else "score",
                                 "missing": p["missing"]} for p in preds],
                  "input_quality": {"sd": round(sd_quality, 3), "variance_by_metric": {k: round(v, 4) for k, v in q_contrib.items()},
                                    "metrics_missing": q_missing},
                  "sd": {"model": round(sd_model, 3), "photo_domain": round(sd_domain, 3), "measurement": round(sd_meas, 3),
                         "input_quality": round(sd_quality, 3),
                         "photo_conditions": round(sd_cond, 3),
                         "missing_components": round(sd_missing, 3), "total": round(sd_total, 3)}})
    # ---------------- validity / withholding
    W = cfg["withholding"]
    ho = mp["heldout"][sex]
    comps = build_components(preds, mode, sex, P, sd_meas)
    skin_ok, skin_why = skin_comparable(elig)
    strengths, weaker = strengths_weaker(comps, sex, P, photo_points, conds, skin_ok, skin_why)
    sens = sensitivity(comps, var_parts, shares, cond_notes)
    qmax = float(W.get("max_input_degradation_sd", 0.5))
    if sd_quality >= qmax:
        top = [k for k, _ in sorted(q_contrib.items(), key=lambda kv: -kv[1]) if q_contrib[k] > 0][:3]
        tips = "; ".join(QT.RETAKE.get(k, k) for k in top) or "retake a sharper, evenly lit, uncompressed photo"
        reason = (f"Photo quality too low for a numeric estimate: the measured degradation ({', '.join(top) or 'several metrics'}) "
                  f"could move the estimate by about ±{Z80 * sd_quality:.2f} points on its own (limit ±{Z80 * qmax:.2f}). "
                  f"Retake: {tips}.")
        weaker = weaker + [{"title": "Photo quality limits the estimate", "category": "photography", "basis": [f"quality:{k}" for k in top],
                            "evidence_class": 1, "confidence": "moderate", "explanation": reason}]
        return _withheld(reason, cfg, lim, strengths, weaker, comps, trace, sens, regions)
    if ho["r_ci"][0] < W["min_heldout_r_lower95"]:
        reason = (f"The {'geometry-only' if mode == 'geometry' else 'appearance'} model has no demonstrated held-out validity for "
                  f"{sex} faces (cross-validated r = {ho['r']:.2f}, 95% CI {ho['r_ci'][0]:.2f} to {ho['r_ci'][1]:.2f}); "
                  "a numeric estimate would be essentially noise." +
                  (" The image-based model (needs the appearance model installed) is required for a score." if mode == "geometry" else ""))
        return _withheld(reason, cfg, lim, strengths, weaker, comps, trace, sens, regions)
    width = 2 * Z80 * sd_total
    if width > W["max_interval80_width"]:
        reason = (f"uncertainty too large for a meaningful estimate (80% interval would span {width:.1f} points; "
                  f"limit {W['max_interval80_width']}); main sources: " +
                  ", ".join(k.replace('_', ' ') for k, v in sorted(shares.items(), key=lambda kv: -kv[1])[:2]))
        return _withheld(reason, cfg, lim, strengths, weaker, comps, trace, sens, regions)
    # ---------------- score, interval, tiers, percentiles
    s = T.z_to_score10(z)
    lo, hi = s - Z80 * sd_total, s + Z80 * sd_total
    ds, dlo, dhi = T.display_score(s), T.display_score(lo), T.display_score(hi)
    tiers = cfg["tiers"]["bands"]
    probs = T.tier_probabilities(s, sd_total, tiers)
    disp = T.tier_display(probs, (lo, hi), tiers, cfg["tiers"]["rules"])
    retake = input_share > cfg["tiers"]["rules"].get("retake_photos_if_input_share_over", 0.5)
    unc_text = ("Most of the uncertainty comes from the photo/measurements: better photos (frontal, neutral, even light, "
                "≥1.2 m) would narrow it." if retake else
                "Most of the uncertainty is the model's limit (how well photos predict panel ratings) and the difference "
                "between your photo and the studio reference photos, not a fixable photo problem: the estimate cannot "
                f"be narrower than about ±{Z80 * math.hypot(sd_model, sd_domain):.1f} points even with good photos.")
    exprs = sorted({p["expression"] for p in preds})
    smiling = bool(conds.get("smiling"))
    expr_note = (", ".join(exprs) + (" — the reference photos were neutral; smiling photos shift estimates (same-person "
                 f"RMS {((P.get('conditions') or {}).get('smiling_sd') or {}).get(mode, 0):.2f} points), added to the interval"
                 if smiling else (" (as in the reference photos)" if exprs == ["neutral"] else " — added to the interval")))
    pct = {d: T.reference_percentile(z, np.asarray(P["reference_z"][sex][d])) for d in ("london", "3dsk")}
    band = P["rater_band"][sex]
    rq10 = band["q10"]["intercept"] + band["q10"]["slope"] * z
    rq90 = band["q90"]["intercept"] + band["q90"]["slope"] * z
    conf = "low" if sd_total > 0.75 else ("moderate" if sd_total > 0.45 else "high")
    beyond_ref = abs(z) > 2.0
    panel_txt = ("panel-average rating position among the reference faces (London: 2,324 online raters, mostly UK, "
                 f"{P['n_faces'][sex]['london']} {sex} faces; 3DSK: 200 Central European raters, {P['n_faces'][sex]['3dsk']} {sex} faces)")
    basis = (f"{'Holistic image (SigLIP) model' if mode == 'appearance' else 'Geometry-only (landmark) model'}; {n} frontal-equivalent photo(s); "
             f"estimated {panel_txt}. Held-out accuracy for {sex} faces: r = {ho['r']:.2f} "
             f"(95% CI {ho['r_ci'][0]:.2f}–{ho['r_ci'][1]:.2f}), mean absolute error {ho['mae']:.2f} points. "
             f"Expression: {expr_note}.")
    overall = {
        "score": ds["value"], "interval": [dlo["value"], dhi["value"]], "scale_id": cfg["score"]["scale_id"],
        "confidence_label": conf, "basis": basis, "withheld_reason": None,
        "display_text": (f"≈ {round(ds['value'] * 2) / 2:.1f}" if ds["beyond"] is None else ds["text"]) +
                        f" (80% range {dlo['value']:.1f}–{dhi['value']:.1f})",
        "estimate_z": round(z, 3), "beyond_reference_range": beyond_ref,
        "interval_level": 0.8, "interval_beyond": [dlo["beyond"], dhi["beyond"]],
        "uncertainty": {"sd_total": round(sd_total, 3), "components_sd": {k: round(math.sqrt(v), 3) for k, v in var_parts.items()},
                        "variance_shares": {k: round(v, 3) for k, v in shares.items()},
                        "dominant": max(shares, key=shares.get), "retake_photos_would_help": retake, "explanation": unc_text},
        "reference_percentiles": {d: (None if v is None else {**v, "text": (
            f"In the {'London' if d == 'london' else '3DSK'} panel ({v['n']} {sex} reference faces), about "
            f"{v['value']}% of faces received a lower panel-average rating than this estimate" if v["beyond"] is None else
            f"Above the {'London' if d == 'london' else '3DSK'} panel's measurable range (top ~2%)" if v["beyond"] == "above"
            else f"Below the {'London' if d == 'london' else '3DSK'} panel's measurable range (bottom ~2%)")})
            for d, v in pct.items()},
        "individual_rater_range": {"q10": _fmt(max(T.DISPLAY_MIN, rq10)), "q90": _fmt(min(T.DISPLAY_MAX, rq90)),
                                   "text": f"Individual raters from these panels would typically place this face between "
                                           f"{max(T.DISPLAY_MIN, rq10):.1f} and {min(T.DISPLAY_MAX, rq90):.1f} on the same scale "
                                           "(10th–90th percentile of individual raters' rankings). This disagreement between "
                                           "people is separate from the estimate's uncertainty.",
                                   "source": "research/methodology/rater_model.py"},
        "model_mode": mode, "photo_condition_notes": cond_notes,
        "expression": {"states": exprs, "smiling": smiling, "note": expr_note},
    }
    fw = {"framework_id": cfg["tiers"]["framework_id"], "name": cfg["tiers"]["name"], "score": ds["value"],
          "interval": [dlo["value"], dhi["value"]], "tier": disp["text"], "tier_id": disp["tier_ids"][0],
          "display_kind": disp["kind"], "most_likely_tier": disp["most_likely"],
          "most_likely_probability": disp["most_likely_probability"],
          "plausible_range": disp["plausible_range"], "plausible_range_labels": disp["plausible_range_labels"],
          "tier_probabilities": {k: round(v, 3) for k, v in probs.items()},
          "tier_labels": {t["id"]: {"neutral": t["neutral_label"], "community": t.get("community_label")} for t in tiers},
          "community_label": next((t.get("community_label") for t in tiers if t["id"] == disp["most_likely"]), None),
          "notes": [cfg["tiers"]["convention_statement"], unc_text]}
    trace.append({"step": "score", "score10_unclipped": round(s, 3), "interval80_unclipped": [round(lo, 3), round(hi, 3)],
                  "tier_display": disp, "percentiles": pct})
    interactions = supported_interactions(P, sex)
    if beyond_ref:
        lim.append("The estimate lies beyond ±2 SD of the reference panel, where ~100 reference faces cannot resolve positions.")
    if mode == "geometry":
        lim.append("Image-based appearance model unavailable for this analysis: geometry-only estimate with wider, "
                   "separately validated uncertainty (skin, hair, grooming and expression are not part of it). It "
                   "over-estimated faces aged 35+ in the reference data (landmark shape carries no age information).")
    for iid, why in excluded.items():
        lim.append(f"{iid} not used for the score: " + "; ".join(why))
    return {"status": "complete", "methodology_version": VERSION, "overall": overall, "components": comps,
            "frameworks": [fw], "strengths": strengths, "weaker_points": weaker, "interactions": interactions,
            "explanation_trace": trace, "sensitivity": sens, "limitations": lim, "regions": regions}


# ---------------------------------------------------------------------------------------------- outputs
def build_components(preds: list[dict], mode: str, sex: str, P: dict, sd_meas: float) -> list[dict]:
    """Component list.  appearance mode: the holistic component carries the whole score (weight 1); the
    interpretable families are EXPLANATORY (weight 0 in the score; their 'score' is the contribution they would
    have in the separately fitted explanatory model).  geometry mode: the families are the score."""
    fams = P["families"]
    comps = []
    support = (P.get("family_support") or {}).get(sex, {})
    block = P["explanatory_model"] if mode == "appearance" else P["geometry_model"]
    if mode == "appearance":
        a = float(np.mean([p["p_app"] for p in preds]))
        comps.append({"id": "holistic_appearance", "name": FAMILY_NAMES["holistic_appearance"], "score": round(a, 2),
                      "weight": 1.0, "role": "score", "interval": None, "contributing_measurements": ["aesthetic_features.embedding"],
                      "evidence_class": 2, "unit": "score10 points vs reference-median face",
                      "measurable": True, "support_in_reference_data": "held-out validated (see overall.basis)"})
    for fam, cols in fams.items():
        cs = [c for c in cols if c in preds[0]["contrib"]]
        if not cs:
            continue
        vals = [sum(v for c in cs if (v := p["contrib"].get(c)) is not None) for p in preds]
        measured = [c for c in cs if preds[0]["contrib"].get(c) is not None]
        pos = None
        base = [c for c in cs if not c.endswith("^2")]
        if len(base) == 1 and base[0] in preds[0]["x"]:
            zc = preds[0]["x"][base[0]]
            pos = round(100 * 0.5 * (1 + math.erf(zc / math.sqrt(2))))
        fsd = float(np.mean([p.get("fam_sd", {}).get(fam, 0.0) for p in preds]))
        cv_ = float(np.mean(vals))
        coef = block["by_sex"][sex]["coef"]
        comps.append({"id": fam, "name": FAMILY_NAMES.get(fam, fam), "score": round(cv_, 2) if measured else None,
                      "weight": 0.0 if mode == "appearance" else round(math.sqrt(sum(coef.get(c, 0) ** 2 for c in cs)), 3),
                      "role": "explanatory (not part of the score)" if mode == "appearance" else "score",
                      "explanatory_coefficient_norm": round(math.sqrt(sum(coef.get(c, 0) ** 2 for c in cs)), 3),
                      "interval": [round(cv_ - Z80 * fsd, 2), round(cv_ + Z80 * fsd, 2)] if measured else None,
                      "interval_note": "80% measurement interval of the contribution (landmark / measurement noise only)",
                      "contributing_measurements": sorted({_basis_id(c) for c in measured}),
                      "missing_measurements": sorted({_basis_id(c) for c in cs if c not in measured}),
                      "measurable": bool(measured), "evidence_class": 2,
                      "position_percentile_within_sex": pos,
                      "position_note": "position of the raw feature among the reference faces of the selected sex "
                                       "(for typicality: higher = more distinctive)",
                      "unit": "score10 points vs reference-average face (contribution)",
                      "support_in_reference_data": support.get(fam, "not tested")})
    return comps


def _basis_id(c: str) -> str:
    if c.startswith("m:"):
        return c[2:]
    if c.startswith("skin:"):
        return "aesthetic_features.skin." + c[5:]
    if c.startswith("ix:"):
        return "interaction:" + c[3:]
    return {"typ": "landmarks:shape_typicality", "dimorph": "landmarks:shape_sex_typicality"}.get(
        c, "landmarks:" + c.replace("adi:", "adiposity_"))


SKIN_SENSITIVE_ISSUES = ("integrity", "light", "exposure", "noise", "compression", "sharpness", "resolution")


def skin_comparable(inputs: list[dict]) -> tuple[bool, list[str]]:
    """Skin statistics are only interpreted as a property of the person when the photo conditions are comparable
    with the studio reference photos: skin region reliability 'high' and no moderate+ lighting / exposure / noise /
    compression / sharpness / resolution / editing issue.  Otherwise they are reported as photographic."""
    why = []
    for inp in inputs:
        rr = ((inp.get("region_reliability") or {}).get("skin") or {})
        if rr and rr.get("label") not in ("high",):
            why.append(f"skin region reliability {rr.get('label')}")
        for i in _issues(inp):
            iid = str(i.get("id") or "")
            if iid.startswith(SKIN_SENSITIVE_ISSUES) and i.get("severity") in ("moderate", "major", "critical"):
                why.append(iid)
    return (len(why) == 0), sorted(set(why))


def _position_phrase(score: float, thr: float) -> str:
    if score >= thr:
        return "above the reference median"
    if score > -thr:
        return "near the reference median"
    return "below the reference median, but the least so among your measured components"


def strengths_weaker(comps, sex, P, photo_points, conds, skin_ok: bool = True, skin_why=()) -> tuple[list, list]:
    """Strengths are ALWAYS reported as the person's relatively strongest components (ranked by their estimated
    contribution, i.e. relative to their own profile and to the reference distribution), each honestly framed by
    where it lies (above / near / below the reference median) - never invented praise.  A component appears in at
    most one list.  Weaker points: remaining components with contribution <= -thr, expression and photography
    points.  Skin evenness is treated as photographic (not a property of the person) unless the photo conditions
    are comparable with the studio reference photos."""
    support = (P.get("family_support") or {}).get(sex, {})
    thr = 0.12
    cands, weaker = [], []
    for c in comps:
        fam = c["id"]
        if c.get("score") is None or fam not in FAMILY_TEXT:
            continue
        sup = "validated" if fam == "holistic_appearance" else support.get(fam, "not tested")
        if sup in ("none", "not tested") or (fam == "sex_typicality" and sex == "male"):
            continue
        cands.append((c, sup))
    skin_photo = None
    eligible = []
    for c, sup in cands:
        if c["id"] == "skin_evenness" and not skin_ok:
            if c["score"] <= -thr:
                skin_photo = {"title": "Skin evenness not comparable with the studio reference photos", "category": "photography",
                              "basis": c["contributing_measurements"] + list(skin_why), "confidence": "low", "evidence_class": 1,
                              "component": "skin_evenness",
                              "explanation": "The measured colour/texture unevenness is not interpreted as a property of your skin "
                                             "because the photo conditions differ from the studio reference photos ("
                                             + ", ".join(skin_why) + "); lighting, sharpness, compression, processing or "
                                             "synthetic images change this measurement. Use even, diffuse light and an unedited, sharp photo."}
            continue                     # never a strength or a personal weakness under non-comparable conditions
        eligible.append((c, sup))
    eligible.sort(key=lambda cs: -cs[0]["score"])

    def item(c, sup, relative):
        fam = c["id"]
        good, bad, expl = FAMILY_TEXT[fam]
        conf = "moderate" if sup in ("supported", "validated") and abs(c["score"]) >= 2 * thr else "low"
        role = ("" if c.get("role") == "score" else
                " Shown to explain the estimate; the score itself comes from the holistic image model.")
        pos = _position_phrase(c["score"], thr)
        title = good if c["score"] >= thr else f"Relatively strongest: {FAMILY_NAMES.get(fam, fam).split(' (')[0].lower()} ({pos})"
        return {"title": title, "explanation": expl + f" Estimated contribution {c['score']:+.2f} points ({pos})." + role,
                "basis": c["contributing_measurements"] or [fam], "confidence": conf, "evidence_class": 2,
                "component": fam, "relative_strength": relative, "position": pos, "contribution_points": c["score"],
                "rank": None}

    strengths = []
    for k, (c, sup) in enumerate(eligible[:3]):
        if k > 0 and c["score"] <= -thr:
            break                        # only the single least-unfavourable component is shown if all are below median
        it = item(c, sup, relative=c["score"] < thr)
        it["rank"] = k + 1
        strengths.append(it)
    used = {s["component"] for s in strengths}
    for c, sup in eligible:
        if c["id"] in used or c["score"] > -thr or c["id"] == "holistic_appearance":
            continue
        good, bad, expl = FAMILY_TEXT[c["id"]]
        cat = "grooming" if c["id"] == "skin_evenness" else "anatomy"
        weaker.append({"title": bad, "category": cat,
                       "explanation": expl + f" Estimated contribution {c['score']:+.2f} points." + (
                           "" if c.get("role") == "score" else " Shown to explain the estimate; the score itself comes from the holistic image model."),
                       "basis": c["contributing_measurements"] or [c["id"]], "evidence_class": 2, "component": c["id"],
                       "confidence": "moderate" if sup in ("supported", "validated") and abs(c["score"]) >= 2 * thr else "low",
                       "contribution_points": c["score"]})
    weaker.sort(key=lambda d: d["contribution_points"])
    if conds.get("smiling"):
        weaker.append({"title": "Smiling photo", "category": "expression", "basis": ["expression"], "confidence": "moderate",
                       "evidence_class": 2,
                       "explanation": "The reference photos were neutral; smiling changes both the measurements and "
                                      "ratings (smiling usually raises them). Use a neutral photo for comparability."})
    if skin_photo:
        weaker.append(skin_photo)
    weaker += photo_points
    if not strengths:
        strengths.append({"title": "No component could be ranked", "explanation": "None of the evidence-supported components "
                          "could be measured in this photo, so no relative strengths can be named honestly.",
                          "basis": [], "confidence": "low", "evidence_class": 1, "component": None,
                          "relative_strength": True, "position": None, "rank": None})
    return strengths, weaker


def sensitivity(comps, var_parts, shares, cond_notes) -> dict:
    contrib = {c["id"]: c["score"] for c in comps if c.get("score") is not None}
    dom = max(contrib, key=lambda k: abs(contrib[k])) if contrib else None
    return {"component_contributions_points": contrib,
            "how_to_read": "Each value is how far that component moves the estimate (score10 points) compared with a "
                           "reference-average face; setting a component to the reference average removes its contribution.",
            "dominant_component": dom,
            "uncertainty_sd_points": {k: round(math.sqrt(v), 3) for k, v in var_parts.items()},
            "uncertainty_variance_shares": {k: round(v, 3) for k, v in shares.items()},
            "photo_condition_terms": cond_notes,
            "missing_component_policy": "missing component -> reference average (never unfavourable) + its prior variance"}


def supported_interactions(P: dict, sex: str) -> list[dict]:
    out = []
    for it in (P.get("interactions") or {}).get("retained", []):
        if sex in it.get("sexes", [sex]):
            out.append({"title": it["title"], "explanation": it["explanation"], "regions": it.get("regions", ["overall"]),
                        "basis": it.get("basis", [])})
    return out


REGION_NAMES = {"overall": "Overall", "eyes": "Eyes", "brows": "Brows", "nose": "Nose", "lips": "Lips", "mouth": "Mouth",
                "chin": "Chin", "jaw": "Jaw", "midface": "Midface", "cheekbones": "Cheekbones", "philtrum": "Philtrum",
                "lower_face": "Lower face", "forehead": "Forehead", "periorbital": "Periorbital", "temples": "Temples"}


def describe_regions(meas: dict, sex: str, P: dict) -> list[dict]:
    """Descriptive, evidence-class-1 observations: where each relative (unit-free) measurement lies among the
    reference faces of the selected sex (never compared with 'ideals'; mm values are not used - D-013)."""
    norms = (P.get("norms") or {}).get(sex, {})
    regs: dict[str, dict] = {}
    for mid, m in meas.items():
        v = _usable_value(m)
        nm = norms.get(mid)
        if v is None or nm is None or "mm" in str(m.get("unit") or ""):
            continue
        att = m.get("attenuation") if isinstance(m.get("attenuation"), dict) else {}
        policy = att.get("policy") if m.get("attenuated") else None
        if policy == "not_graded":
            # validation v2/v3: MediaPipe captures only a small fraction of real individual differences for this
            # measurement, so a reference-percentile position would be misleading (validation v3 LIMIT finding).
            continue
        q = nm["q"]
        if v < q[0]:
            where = "below the 5th percentile"
        elif v > q[4]:
            where = "above the 95th percentile"
        elif v < q[1]:
            where = "between the 5th and 25th percentile"
        elif v > q[3]:
            where = "between the 75th and 95th percentile"
        else:
            where = "within the middle half"
        rid = m.get("region") or "overall"
        r = regs.setdefault(rid, {"id": rid, "name": REGION_NAMES.get(rid, rid.replace("_", " ").title()),
                                  "reliability": None, "observations": [], "summary": None})
        rel = m.get("reliability") or "low"
        note = ""
        if policy == "widen":
            rel = "low" if rel != "unavailable" else rel    # attenuated: position is approximate at best
            note = (" Approximate: the landmark model under-represents individual differences for this feature "
                    f"(measured gain {att.get('gain', float('nan')):.2f}).")
        r["observations"].append({"text": f"{m.get('name') or mid}: {v:.3g} — {where} of the {nm['n']} {sex} reference faces "
                                          "(descriptive position, not a judgement)." + note,
                                  "basis_measurements": [mid], "evidence_class": 1,
                                  "certainty": {"high": "high", "moderate": "moderate"}.get(rel, "low")})
        order = ["unavailable", "low", "moderate", "high"]
        r["reliability"] = rel if r["reliability"] is None else min(r["reliability"], rel, key=lambda x: order.index(x) if x in order else 0)
    for r in regs.values():
        r["summary"] = f"{len(r['observations'])} measurement(s) described relative to the {sex} reference faces."
    return list(regs.values())


# ---------------------------------------------------------------------------------------------- proposed hook
def input_features(img, face, masks=None) -> dict:
    """Per-input appearance features needed by the appearance model (proposed pipeline hook: call in
    pipeline._analyze_input and expose as inputs_summary[i]['aesthetic_features']).  Never raises."""
    out: dict[str, Any] = {"embedding": None, "skin": None, "appearance_model": None, "errors": []}
    rgb = _get(img, "rgb")
    lm = _get(face, "landmarks")
    if rgb is None or lm is None:
        out["errors"].append("image or landmarks missing")
        return out
    try:
        from . import appearance as A
        _, P = load_model()
        pre = ((P or {}).get("appearance_model") or {}).get("preproc", "plain")
        mid = ((P or {}).get("appearance_model") or {}).get("model_id", A.MODEL_ID)
        if A.available(mid):
            out["embedding"] = [float(x) for x in A.embed_face(rgb, np.asarray(lm), model_id=mid, preproc=pre)]
            out["appearance_model"] = mid                  # must match params appearance_model.model_id
            out["preproc"] = pre
            if pre == "expnorm_v1":
                _, gain = A.exposure_normalise(A.aligned_crop(rgb, np.asarray(lm)), np.asarray(lm))
                out["exposure_gain"] = round(float(gain), 3)
        else:
            out["errors"].append("appearance model not installed")
    except Exception as e:  # noqa: BLE001
        out["errors"].append(f"appearance: {type(e).__name__}: {e}")
    try:
        from .skin import skin_stats
        fs = None
        if masks is not None:
            try:
                fs = masks["face_skin"] if "face_skin" in masks else None
            except Exception:  # noqa: BLE001
                fs = None
        sk = skin_stats(rgb, np.asarray(lm), fs)
        out["skin"] = {k: v for k, v in sk.items() if not k.startswith("audit_")}   # skin TONE never leaves this function
    except Exception as e:  # noqa: BLE001
        out["errors"].append(f"skin: {type(e).__name__}: {e}")
    return out
