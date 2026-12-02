"""Personalised appearance recommendations (docs/ARCHITECTURE.md §4 ``recommendations``, §8 entry point).

    aesthetica.recommend.generate(measurements, regions, assessment, options, inputs_summary=None) -> list[dict]
    aesthetica.recommend.explain(measurements, regions, assessment, options, inputs_summary=None) -> dict
        {recommendations, observations, suppressed, withheld, counts, policy_notes}

The pipeline calls ``generate(measurements, regions, assessment, a_opts)`` without the per-input summaries; photo
observations (lighting, pose, glasses, hair coverage, ...) need them, so the guidance stage — which the pipeline calls
first with the SAME ``measurements`` list object — registers its inputs via :func:`register_inputs`. Callers may
also pass ``inputs_summary`` explicitly (preferred; proposed pipeline change in
research/reviews/proposals_guidance_recommend.md).

options = {sex_presentation (user-selected, never inferred), frameworks, user_prefs: {budget, maintenance, goal,
makeup_interest, facial_hair_openness, photo_purpose, appearance_distress, ... any vocabulary key or alias,
show_all_styling_options: bool, max_visible: int}}.

Reviewer wave 1 (research/reviews/review_wave1.md F-05..F-08) is enforced here and in registry/observation_mapping.yaml:
anatomical keys use 10th/90th-percentile cutpoints, need P >= 0.975 (95% CI excludes the boundary), pass T6 capture
gates (distance >= 1.2 m, |yaw|,|pitch| <= 8 deg) and the measurement's own reliability >= moderate; face-shape styling
rules need the user's goal opt-in; contrast / eyelid keys are never derived against population cutpoints (fairness);
rules found firing for most inputs in the audit are labelled general tips.

Each recommendation: rule_id, title, domain, category, priority_tier (high | optional | low_confidence), section
(suggested | more | learn_more | safety), visible, rank, score, observation_basis [...], proposed_change, rationale
(personalised), evidence {class, label, summary, source_ids}, limitations, cost, effort, maintenance, reversibility,
risks, risk_level, confidence {label, value, rule}, steps, stylist_script, caveats, related_articles,
conflicts_resolved, preference_notes.
"""
from __future__ import annotations

import threading
from functools import lru_cache
from pathlib import Path
from typing import Optional

from ..guidance._common import as_dict
from ..paths import registry_dir
from . import engine as _eng
from .observe import compute as _compute_obs
from .text import personalise

__all__ = ["generate", "explain", "register_inputs", "load_registries"]

_HERE = Path(__file__).resolve().parent
_CTX = threading.local()


def register_inputs(measurements, inputs_summary) -> None:
    """Called by the guidance stage: remember the input summaries for the same measurements object."""
    _CTX.meas = measurements
    _CTX.inputs = inputs_summary


def _registered_inputs(measurements):
    if getattr(_CTX, "meas", None) is not None and _CTX.meas is measurements:
        return getattr(_CTX, "inputs", None)
    return None


@lru_cache(maxsize=1)
def load_registries() -> dict:
    import yaml
    loader = getattr(yaml, "CSafeLoader", yaml.SafeLoader)

    def load(p):
        return yaml.load(Path(p).read_text(), Loader=loader) or {}
    reg = registry_dir()
    rules = load(reg / "recommendations.yaml").get("rules", [])
    vocab = {k["key"]: k for k in load(reg / "observation_vocabulary.yaml").get("keys", [])}
    mapping = load(reg / "observation_mapping.yaml")
    policy = load(_HERE / "policy.yaml")
    return {"rules": rules, "vocab": vocab, "mapping": mapping, "policy": policy}


def _rule_keys(rule: dict) -> list:
    return [_eng.parse_trigger(t)[0] for t in (rule.get("triggers") or []) + (rule.get("triggers_any") or [])]


def _policy_block(rule: dict, obs: dict, prefs: dict, pol: dict, mapping: dict, opts: dict) -> Optional[str]:
    rid, dom = rule["id"], rule.get("domain")
    # sex scope (user-selected only)
    for t in rule.get("triggers") or []:
        k, vals = _eng.parse_trigger(t)
        if k == "sex_presentation" and vals != ["any"]:
            sp = opts.get("sex_presentation") or "unspecified"
            if sp not in vals and not prefs.get(pol["sex_scope"]["show_all_pref"]):
                return f"scoped to sex presentation {vals}; user selected '{sp}' (enable 'show all styling options' to see it)"
    # topics that only the user's own answers may trigger (never a photo observation)
    if rid in (pol.get("user_input_only_rules") or []):
        mk = mapping.get("keys", {})
        for k in _rule_keys(rule):
            if mk.get(k, {}).get("status") not in ("user_input",) and k != "sex_presentation":
                return f"policy: '{rid}' may only be triggered by your own answers, not by photo key {k}"
    # opt-ins
    for name, oi in (pol.get("opt_in") or {}).items():
        applies = rid in (oi.get("rules") or []) or (dom in (oi.get("domains") or []) and rid not in (oi.get("exempt_rules") or []))
        if applies:
            o = obs.get(oi["key"])
            if o is None or o.p_allowed(oi["allowed"]) < 1.0:
                return f"opt-in required ({oi['key']} in {oi['allowed']})"
    # face-shape styling only on the user's goal opt-in (reviewer F-05)
    fs = pol.get("anatomy_styling_opt_in") or {}
    if fs and rule.get("category") in (fs.get("categories") or []):
        mk = mapping.get("keys", {})
        if any(mk.get(k, {}).get("method") == "measurement_levels" for k in _rule_keys(rule)):
            o = obs.get(fs["key"])
            if o is None or o.p_allowed(fs["allowed"]) < 1.0:
                return f"face-shape styling ideas are shown only if you ask for everyday-appearance help ({fs['key']} in {fs['allowed']})"
    # cultural / religious constraints
    cu = pol.get("cultural") or {}
    o = obs.get(cu.get("key"))
    if o is not None and o.p_allowed(cu.get("values", [])) >= 1.0 and dom in (cu.get("suppress_domains") or []):
        user_only = all(mapping.get("keys", {}).get(k, {}).get("status") == "user_input" for k in _rule_keys(rule))
        if not (user_only and rid in (pol["opt_in"]["facial_hair"].get("exempt_rules") or [])):
            return "hidden because you indicated cultural/religious grooming practices (you can show it)"
    return None


def explain(measurements, regions=None, assessment=None, options: Optional[dict] = None, inputs_summary=None) -> dict:
    R = load_registries()
    pol, mapping, vocab = R["policy"], R["mapping"], R["vocab"]
    cm = mapping.get("certainty_model", {})
    opts = dict(options or {})
    if inputs_summary is None:
        inputs_summary = _registered_inputs(measurements)
    obs = _compute_obs(mapping, vocab, measurements or [], inputs_summary or [], opts)
    prefs = {k: (o.level if o.values is None else o.values) for k, o in obs.items() if o.source == "user" and o.state != "unknown"}
    prefs.update({k: v for k, v in (opts.get("user_prefs") or {}).items() if k in ("show_all_styling_options", "max_visible")})
    wb = pol.get("wellbeing") or {}
    distress = obs.get(wb.get("key"))
    wellbeing = bool(distress and distress.p_allowed(wb.get("values", [])) >= 1.0)
    weak = (assessment or {}).get("weaker_points") if isinstance(assessment, dict) else None
    weak_basis = {b for w in (weak or []) for b in (w.get("basis") or [])}

    fired, suppressed, withheld = [], [], []
    for rule in R["rules"]:
        ev = _eng.evaluate_rule(rule, obs, cm)
        rid = rule["id"]
        if ev["status"] in ("fails",):
            continue
        if ev["status"] == "unknown":
            # would anything else have held? record as withheld (needs a better photo / an answer)
            unk = [x["key"] for x in ev["triggers"] + ev["triggers_any"] if x["status"] == "unknown"]
            others = [x for x in ev["triggers"] if x["status"] not in ("unknown",) and not x.get("any")]
            if others and all(x["status"] in ("holds", "uncertain") for x in others):
                withheld.append({"rule_id": rid, "unknown_keys": unk,
                                 "reasons": [obs[k].reason for k in unk if k in obs and obs[k].reason][:2]})
            continue
        block = _policy_block(rule, obs, prefs, pol, mapping, opts)
        if block:
            suppressed.append({"rule_id": rid, "reason": block})
            continue
        sup, caveats = _eng.when_not_to_apply(rule, obs)
        if sup:
            suppressed.append({"rule_id": rid, "reason": "; ".join(sup)})
            continue
        if ev["status"] == "uncertain":
            uf = pol["tiers"]["uncertain_fire"]
            bucket, lo, hi = _eng.cost_bucket(rule.get("cost"))
            unc_src = {x.get("source") for x in ev["used"] if x["status"] == "uncertain"}
            low_rel = any(x.get("low_reliability") for x in ev["used"] if x["status"] == "uncertain")
            ok = (rule.get("category") in uf["categories"] and rule.get("reversibility") in uf["reversibility"]
                  and rule.get("effort") in uf["effort"] and (hi if hi is not None else 1e9) <= uf["max_cost_usd"]
                  and not (unc_src & set(uf["never_for_sources"])) and not low_rel)
            if not ok:
                withheld.append({"rule_id": rid, "uncertain_keys": [x["key"] for x in ev["used"] if x["status"] == "uncertain"],
                                 "reasons": ["observation uncertain and the rule is not low-risk enough to suggest at low confidence"]})
                continue
        sc = _eng.score_rule(rule, ev, obs, prefs, pol)
        meas_ids = {b.get("measurement_id") for x in ev["used"] for b in (obs[x["key"]].basis if x["key"] in obs else [])}
        if weak_basis & meas_ids:
            sc["score"] += 0.5
            sc["preference_notes"].append("Relates to a point highlighted in your assessment.")
        fired.append({"rule": rule, "ev": ev, "caveats": caveats, "rule_id": rid, **sc})

    # well-being override
    if wellbeing:
        hide = set()
        for name in wb.get("hide_rules_from_opt_in", []):
            hide |= set(pol["opt_in"][name].get("rules", []))
        keep = []
        for f in fired:
            r = f["rule"]
            if f["rule_id"] in hide:
                suppressed.append({"rule_id": f["rule_id"], "reason": "well-being override: procedure cards hidden"})
                continue
            if r.get("category") != "educational_only":
                so = wb.get("suggested_only", {})
                if r.get("category") not in so.get("category", []) or r.get("effort") not in so.get("effort", []):
                    suppressed.append({"rule_id": f["rule_id"], "reason": "well-being override: only low-effort photo suggestions are shown"})
                    continue
            keep.append(f)
        fired = keep

    fired, contra = _eng.resolve_contradictions(fired, pol.get("effects") or {})
    suppressed += contra

    # ---- assemble
    recs = []
    for f in fired:
        r, ev = f["rule"], f["ev"]
        rationale, bases = personalise(r, ev, obs)
        cls = int((r.get("evidence") or {}).get("class") or 4)
        basis = []
        for x in ev["used"]:
            o = obs.get(x["key"])
            if o is None or x["key"] == "sex_presentation":
                continue
            basis.append({"key": o.key, "level": o.level, "state": o.state, "certainty": round(o.certainty, 3),
                          "trigger_allowed": x["allowed"], "trigger_status": x["status"], "source": o.source,
                          "n_photos": o.n_photos, "n_inputs": o.n_inputs,
                          "measurements": [b for b in o.basis if b.get("measurement_id")],
                          "photo_evidence": [b for b in o.basis if not b.get("measurement_id")][:4] if o.source not in ("user", "measurement") else [],
                          "answer": (o.basis[0].get("answer") if o.source == "user" and o.basis else None)})
        cat = r.get("category")
        section = ("safety" if r["id"].startswith("warn.") else "learn_more") if cat == "educational_only" else "suggested"
        conf_val = f["confidence"]
        general = r["id"] in set(pol.get("general_tip_rules") or [])
        title = (pol.get("title_overrides") or {}).get(r["id"], r.get("title"))
        if general:
            title = "General tip: " + title
            rationale = "General tip (suggested for most photos, not a finding specific to you). " + rationale
        recs.append({
            "rule_id": r["id"], "title": title, "registry_title": r.get("title"), "personalised": not general,
            "domain": r.get("domain"), "category": cat,
            "priority_tier": f["tier"], "section": section, "visible": False, "rank": 0, "score": f["score"],
            "observation_basis": basis, "proposed_change": r.get("proposed_change"), "rationale": rationale,
            "evidence": {"class": cls, "label": EVIDENCE_LABEL_SAFE(cls), "secondary_classes": (r.get("evidence") or {}).get("secondary_classes"),
                         "summary": (r.get("evidence") or {}).get("summary"), "source_ids": (r.get("evidence") or {}).get("source_ids")},
            "limitations": r.get("limitations"), "cost": r.get("cost"), "effort": r.get("effort"),
            "maintenance": r.get("maintenance"), "reversibility": r.get("reversibility"), "risks": r.get("risks"),
            "risk_level": f["risk_level"],
            "confidence": {"label": "high" if conf_val >= 0.6 else "medium" if conf_val >= 0.35 else "low",
                           "value": conf_val, "rule": r.get("confidence"), "observation_strength": f["observation_strength"]},
            "steps": list(r.get("implementation_steps") or []), "stylist_script": r.get("what_to_tell_barber_or_stylist"),
            "caveats": f["caveats"], "related_articles": r.get("related_articles") or [],
            "conflicts_resolved": f.get("conflicts_resolved", []), "preference_notes": f["preference_notes"],
            "fired_on_uncertain_observation": ev["status"] == "uncertain",
        })
    tier_order = {"high": 0, "optional": 1, "low_confidence": 2}
    pin = wb.get("pin_first") if wellbeing else None
    recs.sort(key=lambda x: (x["rule_id"] != pin, {"suggested": 0, "safety": 1, "learn_more": 2}[x["section"]],
                             tier_order[x["priority_tier"]], -x["score"], x["rule_id"]))
    disp = pol.get("display", {})
    cap = int(prefs.get("max_visible") or disp.get("visible_default", 6))
    cap = max(disp.get("visible_min", 5), min(disp.get("visible_max", 7), cap))
    if wellbeing:
        cap = int(wb.get("max_visible", 3))
    n_vis = 0
    for x in recs:
        if x["rule_id"] == pin:
            x["visible"] = True
            x["section"] = "suggested"
            continue
        if x["section"] == "suggested":
            # high and optional first (list is sorted by tier); low_confidence items (already restricted to low-risk,
            # fully reversible changes and labelled as uncertain) only fill remaining slots
            if n_vis < cap:
                x["visible"] = True
                n_vis += 1
            else:
                x["section"] = "more"
        elif x["section"] == "safety":
            x["visible"] = True
    recs.sort(key=lambda x: (x["rule_id"] != pin, not x["visible"], {"suggested": 0, "safety": 1, "more": 2, "learn_more": 3}[x["section"]],
                             tier_order[x["priority_tier"]], -x["score"]))
    for i, x in enumerate(recs, 1):
        x["rank"] = i
    counts = {"rules": len(R["rules"]), "fired": len(recs), "visible": sum(x["visible"] for x in recs),
              "suppressed": len(suppressed), "withheld": len(withheld),
              "observations": {s: sum(1 for o in obs.values() if o.state == s) for s in ("confident", "uncertain", "ambiguous", "unknown")}}
    return {"recommendations": recs, "observations": {k: o.summary() for k, o in obs.items()},
            "suppressed": suppressed, "withheld": withheld, "counts": counts, "wellbeing_override": wellbeing}


def EVIDENCE_LABEL_SAFE(cls: int) -> str:
    return _eng.EVIDENCE_LABEL.get(cls, "unclassified")


def generate(measurements, regions=None, assessment=None, options: Optional[dict] = None, inputs_summary=None) -> list[dict]:
    """§8 entry point."""
    return explain(measurements, regions, assessment, options, inputs_summary)["recommendations"]
