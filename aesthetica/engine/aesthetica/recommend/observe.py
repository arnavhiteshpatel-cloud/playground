"""Observation keys (registry/observation_vocabulary.yaml) computed per registry/observation_mapping.yaml.

Every observation is a probability distribution over the key's levels plus a certainty and a state:
``confident`` (certainty >= 0.75), ``uncertain`` (>= 0.5) or ``unknown`` (no data, or too ambiguous). Sources:
user answers (options / user_prefs), measurements (only status measured/corrected/estimated, reliability gate,
SD inflated by the unremoved perspective bias at the estimated distance), per-photo quality metrics / issues /
pose / EXIF / landmarks (aggregated over photos by averaging level probabilities).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Optional

from ..guidance._common import as_dict, finite, get
from ..guidance._data import interp, sensitivity_table


def _phi(z: float) -> float:
    return 0.5 * (1.0 + math.erf(z / math.sqrt(2.0)))


@dataclass
class Obs:
    key: str
    probs: dict = field(default_factory=dict)        # level -> probability
    values: Optional[set] = None                     # multi-select user answers
    cap: float = 1.0                                 # certainty cap (detection / measurability / reliability)
    certainty: float = 0.0
    state: str = "unknown"                           # confident | uncertain | ambiguous | unknown (= no data)
    level: Optional[str] = None
    source: str = "none"                             # user | measurement | photo | landmarks
    basis: list = field(default_factory=list)
    n_photos: int = 0
    n_inputs: int = 0
    reason: Optional[str] = None
    phrase: str = ""
    low_reliability: bool = False
    confident_min: Optional[float] = None            # per-key override (anatomical keys: 0.975)

    def finalize(self, cm: dict):
        if self.values is not None:
            self.certainty, self.state = 1.0, "confident"
            self.level = "|".join(sorted(self.values)) if self.values else "none"
            return self
        if not self.probs:
            self.state, self.certainty = "unknown", 0.0
            return self
        tot = sum(self.probs.values()) or 1.0
        self.probs = {k: v / tot for k, v in self.probs.items()}
        self.level = max(self.probs, key=self.probs.get)
        self.certainty = round(self.probs[self.level] * self.cap, 4)
        if self.certainty >= (self.confident_min or cm["confident_min"]):
            self.state = "confident"
        elif self.certainty >= cm["uncertain_min"]:
            self.state = "uncertain"
        else:
            # data exist but no single level is likely: triggers are still evaluated on the probability of their
            # allowed SET (e.g. 'short_beard|full_beard'), which may be confident even if each level is not
            self.state = "ambiguous"
            self.reason = self.reason or f"no single level is likely (most likely '{self.level}', p={self.certainty:.2f})"
        return self

    def p_allowed(self, allowed: list) -> float:
        if self.values is not None:
            return 1.0 if (self.values & set(allowed)) or ("none" in allowed and not self.values) else 0.0
        return sum(self.probs.get(a, 0.0) for a in allowed)

    def summary(self) -> dict:
        return {"key": self.key, "level": self.level, "state": self.state, "certainty": round(self.certainty, 3),
                "probs": {k: round(v, 3) for k, v in self.probs.items()} or None,
                "values": sorted(self.values) if self.values is not None else None, "source": self.source,
                "n_photos": self.n_photos, "n_inputs": self.n_inputs, "reason": self.reason, "basis": self.basis,
                "low_reliability": self.low_reliability}


# ------------------------------------------------------------------------------------------------ helpers
def _levels_probs(x: float, sd: float, cuts: list, levels: list) -> dict:
    sd = max(float(sd), 1e-9)
    cdf = [_phi((c - x) / sd) for c in cuts]
    out, prev = {}, 0.0
    for lv, c in zip(levels, cdf + [1.0]):
        out[lv] = max(0.0, c - prev)
        prev = c
    return out


def _dotted(d: Any, key: str):
    cur = d
    for k in key.split("."):
        if not isinstance(cur, dict):
            return None
        cur = cur.get(k)
    return cur


def _metric(inp: dict, detector: str, key: str):
    vals = get(inp, "quality", "metrics", detector, "values")
    return _dotted(vals, key) if isinstance(vals, dict) else None


def _det_class(inp: dict, detector: str) -> str:
    return get(inp, "quality", "metrics", detector, "detection") or "measured"


def _issues(inp: dict) -> list[dict]:
    return [as_dict(i) for i in (get(inp, "quality", "issues") or [])]


SEV = {"info": 0, "minor": 1, "moderate": 2, "major": 3, "critical": 4}


def _matching(inp: dict, ids: list, min_sev: str = "info") -> list[dict]:
    out = []
    for i in _issues(inp):
        iid, typ = i.get("id", ""), i.get("type", "")
        if any(iid == x or typ == x or iid.startswith(x + ".") for x in ids) and SEV.get(i.get("severity"), 0) >= SEV[min_sev]:
            out.append(i)
    return out


def _aggregate(obs: Obs, per: list[tuple[str, dict, float]]):
    """per: [(input_id, probs, cap)] -> average probabilities, n_photos."""
    per = [p for p in per if p[1]]
    if not per:
        return obs
    levels = sorted({k for _, pr, _ in per for k in pr})
    avg = {lv: sum(pr.get(lv, 0.0) for _, pr, _ in per) / len(per) for lv in levels}
    obs.probs = avg
    obs.cap = min(obs.cap, sum(c for _, _, c in per) / len(per))
    best = max(avg, key=avg.get)
    obs.n_inputs = len(per)
    obs.n_photos = sum(1 for _, pr, _ in per if max(pr, key=pr.get) == best)
    return obs


# ------------------------------------------------------------------------------------------------ main
class Observer:
    def __init__(self, mapping: dict, vocab: dict, measurements: list, inputs: list, options: dict):
        self.map = mapping
        self.cm = mapping.get("certainty_model", {})
        self.vocab = vocab
        self.meas = {m.get("id"): m for m in (as_dict(x) for x in (measurements or []))}
        self.inputs = [as_dict(i) for i in (inputs or [])]
        self.usable = [i for i in self.inputs if i.get("face_detected")]
        self.options = options or {}
        prefs = dict(self.options.get("user_prefs") or {})
        prefs.update(prefs.pop("answers", {}) or {})
        self.prefs = prefs
        self.sens = sensitivity_table()
        self.obs: dict[str, Obs] = {}

    # ---- entry
    def run(self) -> dict:
        keys = self.map.get("keys", {})
        order = sorted(keys, key=lambda k: (keys[k].get("method") == "measurement_levels", k))   # suppressors first
        for k in order:
            spec = keys[k]
            o = Obs(k, phrase=spec.get("phrase") or k.split(".")[-1].replace("_", " "))
            meth = spec.get("method")
            status = spec.get("status")
            fair = self.map.get("fairness", {}).get("person_relative_required", {}).get("keys", [])
            if status in ("unmappable", "display_only") or meth in (None, "none"):
                o.reason = spec.get("needs") or spec.get("note") or status
            elif (k in fair or spec.get("fairness") == "person_relative_required") and not spec.get("person_relative"):
                o.reason = ("fairness gate: this key may only be computed relative to the person's own features or "
                            "with skin-tone-stratified calibration (reviewer F-06); no such method yet")
            else:
                try:
                    getattr(self, "_m_" + meth)(o, spec)
                except Exception as e:  # noqa: BLE001 - one bad key must not break the stage
                    o.probs, o.values = {}, None
                    o.reason = f"internal error: {type(e).__name__}: {e}"
            meas_cap = self.cm.get("measurability_cap", {}).get(self.vocab.get(k, {}).get("measurability"), 1.0)
            if spec.get("measurability"):
                meas_cap = self.cm.get("measurability_cap", {}).get(spec["measurability"], meas_cap)
            if o.source == "photo":
                o.cap = min(o.cap, meas_cap)
                if spec.get("t6_class"):
                    o.cap = min(o.cap, self.cm.get("t6_class_cap", {}).get(spec["t6_class"], 1.0))
            o.finalize(self.cm)
            self.obs[k] = o
        return self.obs

    # ---- user answers
    def _valid(self, key: str) -> list:
        return [str(v) for v in (self.vocab.get(key, {}).get("values") or [])]

    def _m_option(self, o: Obs, spec: dict):
        v = str(self.options.get(spec.get("option", o.key)) or "unspecified")
        o.source = "user"
        if v not in self._valid(o.key):
            v = "unspecified"
        o.probs = {v: 1.0}
        o.basis = [{"answer": v, "from": "options"}]

    def _m_user_pref(self, o: Obs, spec: dict):
        o.source = "user"
        val = None
        for name in [o.key] + list(spec.get("aliases") or []):
            if name in self.prefs and self.prefs[name] not in (None, ""):
                val = self.prefs[name]
                break
        if val is None and "default" in spec:
            val = spec["default"]
            o.basis = [{"answer": val, "from": "default (no answer given)"}]
        if val is None:
            o.reason = "not answered"
            return
        valid = self._valid(o.key)
        if spec.get("multi"):
            vals = {str(v) for v in (val if isinstance(val, (list, tuple, set)) else [val])}
            vals = {v for v in vals if v in valid and v != "none"}
            o.values = vals
            o.basis = o.basis or [{"answer": sorted(vals), "from": "user_prefs"}]
            return
        v = ("yes" if val else "no") if isinstance(val, bool) else str(val).strip().lower()
        if v not in valid:
            o.reason = f"answer '{val}' not in vocabulary {valid}"
            return
        o.probs = {v: 1.0}
        o.basis = o.basis or [{"answer": v, "from": "user_prefs"}]

    # ---- measurements
    def _m_measurement_levels(self, o: Obs, spec: dict):
        o.source = "measurement"
        mid = spec["measurement"]
        m = self.meas.get(mid)
        if m is None:
            o.reason = f"measurement {mid} not available"
            return
        if m.get("status") == "not_measurable" or finite(m.get("value")) is None:
            o.reason = f"{mid} not measurable: " + "; ".join(str(r) for r in (m.get("reasons") or [])[:1])
            o.basis = [{"measurement_id": mid, "status": m.get("status"), "reliability": m.get("reliability")}]
            return
        cuts = spec.get("cutpoints")
        if not cuts:
            o.reason = f"no calibrated cutpoints for {mid}"
            return
        x = float(m["value"])
        if spec.get("abs"):
            x = abs(x)
        sens = self.sens.get(mid, {})
        o.confident_min = self.cm.get("confident_min_measurement", self.cm.get("confident_min"))
        gate = self._anatomy_gate(m, mid)
        if gate:
            o.reason = gate
            o.basis = [{"measurement_id": mid, "status": m.get("status"), "reliability": m.get("reliability"),
                        "value": round(x, 4), "gate": gate}]
            return
        sd = finite(m.get("sd"))
        if sd is None:
            sd = 0.3 * (sens.get("between_sd") or abs(x) * 0.05 or 1.0)
        # unremoved perspective bias at the estimated camera distance (spec c.2: added in quadrature)
        srcs = [p.get("input_id") for p in (m.get("per_input") or []) if (p.get("weight") or 0) > 0]
        bias = 0.0
        for inp in self.usable:
            if inp.get("input_id") in srcs:
                d = finite(get(inp, "camera", "distance_m", "est"))
                if d and d < 3.0 and sens.get("distance"):
                    bias = max(bias, abs(interp(sens["distance"], d) or 0.0))
        sd_tot = math.hypot(sd, bias)
        o.probs = _levels_probs(x, sd_tot, cuts, spec["levels"])
        o.n_photos = o.n_inputs = max(1, len(set(srcs)))
        rel = m.get("reliability") or "unavailable"
        order = self.cm.get("reliability_order", ["unavailable", "low", "moderate", "high"])
        minrel = spec.get("min_reliability") or self.cm.get("min_reliability_default", "moderate")
        if order.index(rel) < order.index(minrel):
            o.cap = min(o.cap, 0.74)
            o.low_reliability = True
            o.reason = f"{mid} reliability '{rel}' (< {minrel}): retake following the guidance to confirm"
        if spec.get("single_photo_cap") and o.n_photos < 2:
            o.cap = min(o.cap, float(spec["single_photo_cap"]))
            o.reason = o.reason or "only one photo: this key is meaningful only across several photos"
        for k2, bad in (spec.get("suppress_if") or {}).items():
            o2 = self.obs.get(k2)
            if o2 is not None and o2.state != "unknown" and o2.p_allowed(bad) >= 0.5:
                o.cap = min(o.cap, 0.6)
                o.reason = f"confounded by {k2} = {o2.level}"
        o.basis = [{"measurement_id": mid, "name": m.get("name"), "value": round(float(m["value"]), 4),
                    "unit": m.get("unit"), "sd": round(sd, 4), "sd_incl_perspective_bias": round(sd_tot, 4),
                    "ci95": m.get("ci95"), "reliability": rel, "status": m.get("status"), "input_ids": srcs,
                    "cutpoints": cuts, "cutpoint_provenance": spec.get("provenance")}]

    def _anatomy_gate(self, m: dict, mid: str) -> Optional[str]:
        """T6 capture gates for anatomical keys (reviewer F-08): None if passed, else the reason."""
        g = self.map.get("anatomy_gate") or {}
        if not g:
            return None
        from ..guidance._data import measurement_specs
        spec = measurement_specs().get(mid, {})
        srcs = {p.get("input_id") for p in (m.get("per_input") or []) if (p.get("weight") or 0) > 0}
        lvl = (spec.get("levels") or {}).get("perspective_distance")
        validated = any(p.get("method") == "normalized" for p in (m.get("per_input") or []) if (p.get("weight") or 0) > 0) \
            and m.get("status") == "corrected"
        for inp in self.usable:
            if inp.get("input_id") not in srcs:
                continue
            pose = inp.get("pose") or {}
            if spec.get("view") == "frontal":
                for f, lim in (("yaw", g.get("max_abs_yaw_deg")), ("pitch", g.get("max_abs_pitch_deg"))):
                    v = finite(pose.get("view_" + f)) if finite(pose.get("view_" + f)) is not None else finite(pose.get(f))
                    if lim is not None and v is not None and abs(v) > lim and not validated:
                        return f"capture gate: |{f}| {abs(v):.0f} deg > {lim} deg in {inp.get('input_id')} (T6 gate)"
            d = get(inp, "camera", "distance_m") or {}
            est = finite(d.get("est"))
            if est and lvl in (g.get("perspective_levels") or []) and not (validated and g.get("bypass_if_validated_correction")):
                lsd = finite(d.get("log_sd")) or 0.5
                p_far = 1.0 - _phi((math.log(g["min_distance_m"]) - math.log(est)) / max(lsd, 1e-3))
                if p_far < g.get("min_p_distance", 0.5):
                    return (f"capture gate: camera probably closer than {g['min_distance_m']} m in {inp.get('input_id')} "
                            f"(P(far enough) = {p_far:.2f}); perspective-sensitive measurement (T6 gate)")
        return None

    # ---- per-photo methods
    def _per_input(self, o: Obs, fn) -> None:
        o.source = "photo"
        per = []
        for inp in self.usable:
            r = fn(inp)
            if r:
                probs, cap, basis = r
                per.append((inp.get("input_id"), probs, cap))
                if basis is not None:
                    o.basis.append({"input_id": inp.get("input_id"), **basis})
        if not per:
            o.reason = o.reason or "no photo provided the required signal"
        _aggregate(o, per)

    def _m_metric_levels(self, o: Obs, spec: dict):
        def fn(inp):
            v = finite(_metric(inp, spec["detector"], spec["key"]))
            if v is None:
                return None
            x = abs(v) if spec.get("abs") else v
            cap = self.cm["detection_cap"].get(_det_class(inp, spec["detector"]), 0.88)
            return (_levels_probs(x, spec.get("sd", 0.1), spec["cutpoints"], spec["levels"]), cap,
                    {"metric": f"{spec['detector']}.{spec['key']}", "value": round(v, 4)})
        self._per_input(o, fn)

    def _m_issue_presence(self, o: Obs, spec: dict):
        def fn(inp):
            req = spec.get("requires_metric")
            if req and _metric(inp, req[0], req[1]) is None:
                return None
            if spec.get("requires_eyes_open") and _matching(inp, ["expression.eyes_closed"]):
                return None
            hits = _matching(inp, spec["issues"], spec.get("min_severity", "info"))
            mm = spec.get("margin_metric")
            if mm and finite(_metric(inp, mm["detector"], mm["key"])) is not None:
                v = float(_metric(inp, mm["detector"], mm["key"]))
                z = (v - mm["threshold"]) / mm["sd"]
                p = _phi(z if mm.get("direction", "above") == "above" else -z)
                if hits:
                    p = max(p, 0.6)
                basis = {"metric": f"{mm['detector']}.{mm['key']}", "value": round(v, 3),
                         "issues": [h.get("id") for h in hits]}
                cap = self.cm["detection_cap"]["measured"]
            elif hits:
                cap = max(self.cm["detection_cap"].get(h.get("detection"), 0.6) for h in hits)
                p = 1.0
                basis = {"issues": [h.get("id") for h in hits], "detection": [h.get("detection") for h in hits]}
            else:
                p = float(spec.get("miss_rate", 0.1))
                cap = 1.0
                basis = {"issues": []}
            return ({str(spec["present"]): p, str(spec["absent"]): 1 - p}, cap, basis)
        self._per_input(o, fn)

    def _m_distance_levels(self, o: Obs, spec: dict):
        def fn(inp):
            d = get(inp, "camera", "distance_m") or {}
            est = finite(d.get("est"))
            if not est:
                return None
            lsd = finite(d.get("log_sd"))
            lo, hi = finite(d.get("lo")), finite(d.get("hi"))
            if lsd is None and lo and hi:
                lsd = (math.log(hi) - math.log(lo)) / 3.92
            lsd = lsd or 0.5
            probs = _levels_probs(math.log(est), lsd, [math.log(c) for c in spec["cutpoints_m"]], spec["levels"])
            # without an EXIF focal length the estimate's location is set by the subjective device prior
            # (engine README) -> never more than 'uncertain'
            cap = 1.0 if (inp.get("camera") or {}).get("f35_source") == "exif" else float(spec.get("prior_only_cap", 0.7))
            return probs, cap, {"distance_m": round(est, 3), "interval95": [lo, hi], "method": d.get("method"),
                                "f35_source": (inp.get("camera") or {}).get("f35_source")}
        self._per_input(o, fn)

    def _m_exif_f35_levels(self, o: Obs, spec: dict):
        def fn(inp):
            cam = inp.get("camera") or {}
            f35 = finite((inp.get("exif") or {}).get("focal_35mm"))
            if not f35 or cam.get("f35_source") not in (None, "exif"):
                return None
            probs = _levels_probs(math.log(f35), 0.03, [math.log(c) for c in spec["cutpoints"]], spec["levels"])
            return probs, 1.0, {"f35_exif": f35}
        self._per_input(o, fn)

    def _m_pose_levels(self, o: Obs, spec: dict):
        idx = {"yaw": 0, "pitch": 1, "roll": 2}[spec["field"]]

        def fn(inp):
            p = inp.get("pose") or {}
            f = spec["field"]
            v = finite(p.get("view_" + f)) if f in ("yaw", "pitch") and finite(p.get("view_" + f)) is not None else finite(p.get(f))
            if v is None:
                return None
            sd = finite((p.get("sd") or [2, 2, 1])[idx]) or 2.0
            sd = math.hypot(sd, spec.get("extra_sd", 0.0))
            x = abs(v) if spec.get("abs") else v
            if spec.get("abs"):
                # folded normal: P(|v| < c) = Phi((c-v)/sd) - Phi((-c-v)/sd)
                cdf = [_phi((c - v) / sd) - _phi((-c - v) / sd) for c in spec["cutpoints"]]
                probs, prev = {}, 0.0
                for lv, c in zip(spec["levels"], cdf + [1.0]):
                    probs[lv] = max(0.0, c - prev)
                    prev = c
            else:
                probs = _levels_probs(x, sd, spec["cutpoints"], spec["levels"])
            return probs, 1.0, {"pose_" + f + "_deg": round(v, 2), "sd": round(sd, 2)}
        self._per_input(o, fn)

    def _m_exif_flag(self, o: Obs, spec: dict):
        def fn(inp):
            v = (inp.get("exif") or {}).get(spec["exif_key"])
            if v is None:
                return None
            lv = spec["values"][bool(v)] if bool(v) in spec["values"] else spec["values"].get(str(bool(v)).lower())
            return {str(lv): 1.0}, 1.0, {"exif": {spec["exif_key"]: v}}
        self._per_input(o, fn)

    def _m_blendshape_top(self, o: Obs, spec: dict):
        thr = spec["threshold"]

        def fn(inp):
            top = get(inp, "expression", "blendshapes_top") or {}
            if not top:
                return None
            vals = [finite(top.get(n)) for n in spec["names"] if finite(top.get(n)) is not None]
            if vals:
                v = max(vals)
                p = _phi((v - thr) / 0.1)
            elif min(float(x) for x in top.values()) < thr:
                p, v = 0.08, None
            else:
                return None
            return {"present": p, "absent": 1 - p}, 0.88, {"blendshape_max": v}
        self._per_input(o, fn)

    def _m_custom(self, o: Obs, spec: dict):
        getattr(self, "_c_" + spec["function"])(o, spec)

    # ---- custom observation functions
    def _c_exposure(self, o: Obs, spec: dict):
        def fn(inp):
            if _metric(inp, "exposure", "skin_L_median") is None:
                return None
            u = _matching(inp, spec["issues_under"], "minor")
            ov = _matching(inp, spec["issues_over"], "minor")
            if u and not ov:
                return {"under": 0.9, "ok": 0.1}, 0.97, {"issues": [i.get("id") for i in u]}
            if ov and not u:
                return {"over": 0.9, "ok": 0.1}, 0.97, {"issues": [i.get("id") for i in ov]}
            if u and ov:
                return {"under": 0.45, "over": 0.45, "ok": 0.1}, 0.97, {"issues": [i.get("id") for i in u + ov]}
            return {"ok": 0.9, "under": 0.05, "over": 0.05}, 1.0, {"issues": []}
        self._per_input(o, fn)

    def _c_white_balance(self, o: Obs, spec: dict):
        dmap = spec["direction_map"]

        def fn(inp):
            if _metric(inp, "lighting", "cast_method") is None and _metric(inp, "lighting", "skin_hue_deg") is None:
                return None
            hits = _matching(inp, ["light.colour_cast"], "minor")
            if not hits:
                return {"neutral": 0.85, "warm": 0.05, "cool": 0.05, "green_magenta": 0.05}, 1.0, {"issues": []}
            h = hits[0]
            direction = str((h.get("evidence") or {}).get("cast_direction") or "").lower()
            lv = next((k for k, words in dmap.items() if any(w in direction for w in words)), None)
            if lv is None:
                return None
            cap = self.cm["detection_cap"].get(h.get("detection"), 0.6)
            return {lv: 0.9, "neutral": 0.1}, cap, {"issues": [h.get("id")], "cast_direction": direction}
        self._per_input(o, fn)

    def _c_framing(self, o: Obs, spec: dict):
        regs = set(spec["tight_regions"])

        def fn(inp):
            H = finite(inp.get("height"))
            fh = finite(_metric(inp, "resolution", "face_height_px"))
            crops = [i for i in _matching(inp, ["occlusion.cropped", "framing.tight"], "minor")
                     if i.get("id") == "framing.tight" or (i.get("evidence") or {}).get("region") in regs]
            if crops:
                return {"too_tight": 0.9, "balanced": 0.1}, 0.97, {"issues": [i.get("id") for i in crops]}
            if H and fh:
                frac = fh / H
                p_loose = _phi((spec["too_loose_face_height_frac"] - frac) / 0.02)
                return {"too_loose": p_loose, "balanced": 1 - p_loose}, 1.0, {"face_height_frac": round(frac, 3)}
            return None
        self._per_input(o, fn)

    def _c_duchenne(self, o: Obs, spec: dict):
        def fn(inp):
            sm = finite(_metric(inp, "expression", "scores.smile"))
            sq = finite(_metric(inp, "expression", "scores.squint"))
            if sm is None or sq is None or sm < 0.15:
                return None        # only meaningful while smiling (vocabulary)
            p = _phi((sq - spec["threshold"]) / spec["sd"])
            return {"present": p, "absent": 1 - p}, 0.88, {"smile": round(sm, 3), "eye_squint": round(sq, 3)}
        self._per_input(o, fn)

    def _c_eye_openness(self, o: Obs, spec: dict):
        def fn(inp):
            if _metric(inp, "expression", "scores") is None:
                return None
            if _matching(inp, ["expression.squint", "expression.eyes_closed"]):
                return {"narrowed": 0.85, "neutral": 0.15}, 0.88, {"issues": ["expression.squint|eyes_closed"]}
            top = get(inp, "expression", "blendshapes_top") or {}
            wide = max([finite(top.get(n)) or 0.0 for n in ("eyeWideLeft", "eyeWideRight")])
            if wide >= spec["wide_threshold"]:
                return {"wide": 0.8, "neutral": 0.2}, 0.88, {"eye_wide": wide}
            return {"neutral": 0.85, "narrowed": 0.1, "wide": 0.05}, 0.88, {}
        self._per_input(o, fn)
        if o.n_inputs < 2:
            o.cap = min(o.cap, float(spec.get("single_photo_cap", 0.7)))
            o.reason = "person-relative key: needs several photos to compare against your own baseline"

    def _cov(self, inp: dict, region: str) -> Optional[float]:
        a = finite(_metric(inp, "occlusion", f"hair_cov_multiclass.{region}"))
        b = finite(_metric(inp, "occlusion", f"hair_cov_hairseg.{region}"))
        vals = [v for v in (a, b) if v is not None]
        return sum(vals) / len(vals) if vals else None

    def _c_hair_region_coverage(self, o: Obs, spec: dict):
        def fn(inp):
            covs = [self._cov(inp, r) for r in spec["regions"]]
            covs = [c for c in covs if c is not None]
            if not covs:
                return None
            x = max(covs) if spec.get("reduce") == "max" else sum(covs) / len(covs)
            det = _det_class(inp, "occlusion")
            return (_levels_probs(x, spec.get("sd", 0.05), spec["cutpoints"], spec["levels"]),
                    self.cm["detection_cap"].get(det, 0.88), {"hair_coverage": round(x, 3), "regions": spec["regions"]})
        self._per_input(o, fn)

    def _c_scalp_coverage(self, o: Obs, spec: dict):
        def fn(inp):
            band = self._cov(inp, "hairline_band")
            if band is None:
                return None
            temples = [self._cov(inp, r) for r in ("temple_r", "temple_l")]
            temples = [t for t in temples if t is not None]
            if band >= spec["full_min"]:
                probs = {"full": 0.85, "partial": 0.15}
            elif band <= spec["none_max"] and all(t <= spec["none_max"] for t in temples):
                probs = {"shaved_or_none": 0.7, "partial": 0.3}
            else:
                probs = {"partial": 0.5, "full": 0.4, "shaved_or_none": 0.1}
            return probs, float(spec.get("cap", 0.8)), {"hairline_band_hair": round(band, 3)}
        self._per_input(o, fn)

    def _c_facial_hair(self, o: Obs, spec: dict):
        def fn(inp):
            fh = _metric(inp, "occlusion", "facial_hair_coverage")
            beard = _matching(inp, ["occlusion.beard"], "info")
            moust = _matching(inp, ["occlusion.moustache"], "info")
            if not isinstance(fh, dict) and not beard and not moust:
                return None
            fh = fh if isinstance(fh, dict) else {}
            jaw = max([finite(fh.get(k)) or 0.0 for k in ("jaw_zone", "chin", "jawline_band")] or [0.0])
            lip = finite(fh.get("upper_lip")) or 0.0
            if beard:
                cap = self.cm["detection_cap"].get(beard[0].get("detection"), 0.6)
                return ({"short_beard": 0.4, "full_beard": 0.4, "heavy_stubble": 0.2}, cap,
                        {"issues": ["occlusion.beard"], "jaw_coverage": round(jaw, 3)})
            if moust:
                cap = self.cm["detection_cap"].get(moust[0].get("detection"), 0.6)
                return {"moustache_or_goatee_only": 0.8, "heavy_stubble": 0.2}, cap, {"issues": ["occlusion.moustache"]}
            if jaw <= spec["none_max"] and lip <= spec["none_max"]:
                return ({"none": 0.75, "light_stubble": 0.25}, float(spec["absent_cap"]),
                        {"jaw_coverage": round(jaw, 3), "upper_lip_coverage": round(lip, 3)})
            return ({"light_stubble": 0.5, "heavy_stubble": 0.3, "none": 0.2}, float(spec["absent_cap"]),
                    {"jaw_coverage": round(jaw, 3), "upper_lip_coverage": round(lip, 3)})
        self._per_input(o, fn)

    def _c_teeth_visible(self, o: Obs, spec: dict):
        def fn(inp):
            sc = _metric(inp, "expression", "scores")
            if not isinstance(sc, dict):
                return None
            st = _matching(inp, ["expression.open_mouth", "expression.broad_smile"], "info")
            if st:
                return {"yes": 0.75, "no": 0.25}, 0.88, {"issues": [i.get("id") for i in st]}
            return {"no": 0.9, "yes": 0.1}, 0.88, {}
        self._per_input(o, fn)

    def _c_brow_tail(self, o: Obs, spec: dict):
        lm = spec["landmarks"]

        def fn(inp):
            L = inp.get("landmarks")
            S = inp.get("landmark_sd")
            p = inp.get("pose") or {}
            if not L or len(L) < 468 or abs(finite(p.get("yaw")) or 0.0) > spec["max_abs_yaw"]:
                return None
            if _matching(inp, ["occlusion.hair.brow_r", "occlusion.hair.brow_l", "occlusion.glasses",
                               "occlusion.sunglasses", "expression.brow_raise", "expression.frown"], "minor"):
                return None
            iod = math.dist(L[33][:2], L[263][:2])
            res = []
            for side in (0, 1):
                t, a, c = (L[lm["brow_tail"][side]], L[lm["alar"][side]], L[lm["lateral_canthus"][side]])
                # x of the line a->c extended to the brow-tail height; tail is 'short' if it ends medial to it
                if abs(c[1] - a[1]) < 1e-6:
                    return None
                xs = a[0] + (t[1] - a[1]) * (c[0] - a[0]) / (c[1] - a[1])
                lateral = (t[0] - xs) * (1 if c[0] > a[0] else -1)   # + = tail beyond the line (lateral)
                res.append(lateral / max(iod, 1e-6))
            margin = spec["margin_rel_iod"]
            sd_rel = 0.0
            if S and len(S) > max(lm["brow_tail"]):
                sd_rel = max(finite(S[lm["brow_tail"][0]][0]) or 0.0, finite(S[lm["brow_tail"][1]][0]) or 0.0) / max(iod, 1e-6)
            x = sum(res) / 2
            sd = math.hypot(margin, sd_rel)
            p_short = _phi((0.0 - x) / sd)
            return {"short": p_short, "typical": 1 - p_short}, 0.9, {"tail_beyond_line_rel_iod": round(x, 4)}
        self._per_input(o, fn)
        o.source = "landmarks" if o.probs or o.n_inputs else o.source


def compute(mapping: dict, vocab: dict, measurements: list, inputs: list, options: dict) -> dict:
    return Observer(mapping, vocab, measurements, inputs, options).run()
