"""Rule evaluation, design-rule enforcement, prioritisation and contradiction resolution.

Pipeline per rule (registry/recommendations.yaml):
 1. triggers  — every entry must hold (AND), ``triggers_any`` at least one; a trigger 'holds' when
    P(observed level in allowed set) x observation cap >= 0.75, is 'uncertain' when >= 0.5 with the observation
    itself not unknown, 'fails' below, 'unknown' when the observation is unknown. Never fires on unknown.
 2. policy    — sex scope (user-selected only), opt-ins (makeup / facial hair / procedures / weight), user-input-only
    rules (no weight or medical topic from a photo), cultural constraints, machine-checkable when_not_to_apply,
    well-being override (policy.yaml; research/improvement/REPORT.md §5).
 3. scoring   — priority_hint, evidence class, observation strength, cost x budget, effort, maintenance x
    preference, reversibility, risk (policy.yaml weights); tier high / optional / low_confidence.
 4. contradictions — rules moving the same attribute in opposite directions (policy.yaml ``effects``): the
    higher-scoring one is kept, the other is suppressed with the reason.
 5. display   — suggestions capped at 5-7 visible (3 under the well-being override); the rest in 'more';
    educational_only rules only in 'learn_more' (harm-reduction cards in 'safety').
"""
from __future__ import annotations

import re
from typing import Optional

from .observe import Obs

TRIG_RX = re.compile(r"^\s*([A-Za-z_][\w.]*)\s*:\s*([^\s].*?)\s*$")
WNTA_RX = re.compile(r"^\s*([a-z_]+(?:\.[a-z_]+)+)\s*:\s*([A-Za-z0-9_|]+)\s*(?:[-–]\s*(.*))?$")
NOTE_WORDS = ("suggest", "discuss", "consult")
EVIDENCE_LABEL = {1: "measurable effect", 2: "statistically supported", 3: "subjective preference",
                  4: "community / professional convention", 5: "unsupported or harmful (warning)"}


def parse_trigger(t: str) -> tuple[str, list]:
    m = TRIG_RX.match(str(t))
    if not m:
        return str(t), []
    return m.group(1), [v.strip() for v in m.group(2).split("|")]


def eval_trigger(t: str, obs: dict, cm: dict) -> dict:
    key, allowed = parse_trigger(t)
    if key == "sex_presentation":
        # scope (male/female rules) is enforced by the policy step, which also honours 'show all styling options'
        # and never infers sex; here the trigger is treated as satisfied
        if allowed != ["any"]:
            return {"key": key, "status": "holds", "p": 1.0, "allowed": allowed, "any": True, "scoped": True}
        return {"key": key, "status": "holds", "p": 1.0, "allowed": allowed, "any": True}
    o: Optional[Obs] = obs.get(key)
    if o is None or (o.values is None and not o.probs):
        return {"key": key, "status": "unknown", "p": 0.0, "allowed": allowed,
                "reason": (o.reason if o else "key not in vocabulary")}
    p = o.p_allowed(allowed)
    c = p * (o.cap if o.values is None else 1.0)
    if o.state == "unknown":
        # never fire on an unknown observation (no usable data / gated)
        st = "unknown"
    elif c >= (o.confident_min or cm["confident_min"]):
        st = "holds"
    elif p >= 0.5 and c >= cm["uncertain_min"]:
        st = "uncertain"
    else:
        st = "fails"
    return {"key": key, "status": st, "p": round(p, 3), "certainty": round(c, 3), "allowed": allowed,
            "source": o.source, "low_reliability": o.low_reliability}


def evaluate_rule(rule: dict, obs: dict, cm: dict) -> dict:
    trig = [eval_trigger(t, obs, cm) for t in rule.get("triggers") or []]
    anyt = [eval_trigger(t, obs, cm) for t in rule.get("triggers_any") or []]
    sts = [x["status"] for x in trig]
    status = "fires"
    if "fails" in sts:
        status = "fails"
    elif "unknown" in sts:
        status = "unknown"
    elif "uncertain" in sts:
        status = "uncertain"
    if anyt and status != "fails":
        a = [x["status"] for x in anyt]
        if "holds" in a:
            pass
        elif "uncertain" in a:
            status = "uncertain" if status == "fires" else status
        elif "unknown" in a:
            status = "unknown" if status in ("fires", "uncertain") else status
        else:
            status = "fails"
    used = [x for x in trig if not x.get("any")] + [x for x in anyt if x["status"] in ("holds", "uncertain")]
    return {"status": status, "triggers": trig, "triggers_any": anyt, "used": used}


def when_not_to_apply(rule: dict, obs: dict) -> tuple[list, list]:
    """-> (suppress_reasons, caveat_texts)"""
    sup, cav = [], []
    for w in rule.get("when_not_to_apply") or []:
        m = WNTA_RX.match(str(w))
        if not m or m.group(1) not in obs:
            cav.append(str(w))
            continue
        key, vals, note = m.group(1), m.group(2).split("|"), (m.group(3) or "")
        o = obs[key]
        if o.values is None and not o.probs:
            continue
        if o.p_allowed(vals) >= 0.5:
            if any(wd in note.lower() for wd in NOTE_WORDS):
                cav.append(str(w))
            else:
                sup.append(f"when_not_to_apply: {w}")
    return sup, cav


def risk_level(text: str, kw: dict) -> str:
    t = str(text or "").lower()
    if any(k in t for k in kw.get("high", [])):
        return "high"
    if any(k in t for k in kw.get("med", [])):
        return "med"
    return "low"


def cost_bucket(cost: dict) -> tuple[str, Optional[float], Optional[float]]:
    rng = (cost or {}).get("range_usd")
    if not rng:
        return ">500", None, None
    lo, hi = rng[0], rng[1]
    top = hi if hi is not None else (lo if lo is not None else None)
    if hi is None and lo is not None and lo > 0:
        return ">500" if lo > 500 else "<=500", lo, None
    if top is None:
        return ">500", lo, hi
    if top <= 0:
        return "free", lo, hi
    if top <= 25:
        return "<=25", lo, hi
    if top <= 100:
        return "<=100", lo, hi
    if top <= 500:
        return "<=500", lo, hi
    return ">500", lo, hi


def score_rule(rule: dict, ev: dict, obs: dict, prefs: dict, pol: dict) -> dict:
    sc = pol["scoring"]
    tiers = pol["tiers"]
    cls = int((rule.get("evidence") or {}).get("class") or 4)
    hint = float(rule.get("priority_hint") or 1)
    certs = [x.get("certainty", 1.0) for x in ev["used"] if x.get("source") not in (None, "user")]
    strength = sum(certs) / len(certs) if certs else 1.0
    budget = prefs.get("pref.budget") or "medium"
    maint = prefs.get("pref.maintenance") or "medium"
    bucket, lo, hi = cost_bucket(rule.get("cost"))
    risk = risk_level(rule.get("risks"), pol.get("risk_keywords", {}))
    s = sc["priority_hint"] * hint + sc["evidence_bonus"].get(cls, 0.0) + sc["observation_strength"] * strength
    s -= sc["cost_penalty"][bucket] * sc["budget_multiplier"].get(budget, 1.0)
    s -= sc["effort_penalty"].get(rule.get("effort"), 0.4)
    s -= sc["maintenance_penalty"].get(rule.get("maintenance"), 0.3) * sc["maintenance_multiplier"].get(maint, 1.0)
    s += sc["reversibility_bonus"].get(rule.get("reversibility"), 0.0)
    s -= sc["risk_penalty"][risk]
    goal = prefs.get("pref.goal")
    purpose = prefs.get("user.photo_purpose")
    if rule.get("category") == "photo_presentation" and (goal in ("photo_presentation", "both") or purpose):
        s += sc["photo_purpose_bonus"]
    conf = tiers["confidence_label"].get(rule.get("confidence"), 0.5) * strength * tiers["evidence_factor"].get(cls, 0.85)
    notes = []
    cap = tiers["budget_cap_usd"].get(budget)
    over_budget = cap is not None and lo is not None and lo > cap
    if over_budget:
        notes.append(f"Costs at least ${lo:.0f} — above your budget preference ({budget}).")
    high_maint = maint == "low" and rule.get("maintenance") == "high"
    if high_maint:
        notes.append("Needs high upkeep — more than your maintenance preference (low).")
    if ev["status"] == "uncertain":
        tier = "low_confidence"
    elif conf < tiers["low_confidence_below"]:
        tier = "low_confidence"
    elif s >= tiers["high_min_score"] and conf >= tiers["high_min_confidence"] and not over_budget and not high_maint:
        tier = "high"
    else:
        tier = "optional"
    return {"score": round(s, 3), "confidence": round(conf, 3), "tier": tier, "risk_level": risk,
            "cost_bucket": bucket, "observation_strength": round(strength, 3), "preference_notes": notes}


def resolve_contradictions(fired: list[dict], effects: dict) -> tuple[list, list]:
    """fired: [{rule_id, score, ...}] -> (kept, suppressed[{rule_id, reason}])."""
    by_attr: dict = {}
    for r in fired:
        for attr, d in (effects.get(r["rule_id"]) or {}).items():
            by_attr.setdefault(attr, []).append((r, int(d)))
    drop: dict = {}
    notes: dict = {}
    for attr, lst in by_attr.items():
        dirs = {d for _, d in lst}
        if len(dirs) < 2:
            continue
        best = max(lst, key=lambda x: (x[0]["score"], x[0]["confidence"]))
        for r, d in lst:
            if d != best[1] and r["rule_id"] not in drop:
                drop[r["rule_id"]] = (f"contradicts {best[0]['rule_id']} on '{attr}' (opposite direction); kept the "
                                      f"higher-ranked suggestion (score {best[0]['score']:.2f} vs {r['score']:.2f})")
                notes.setdefault(best[0]["rule_id"], []).append(
                    f"Chosen over {r['rule_id']} (both adjust {attr} in opposite directions).")
    kept = []
    for r in fired:
        if r["rule_id"] in drop:
            continue
        r["conflicts_resolved"] = notes.get(r["rule_id"], [])
        kept.append(r)
    return kept, [{"rule_id": k, "reason": v} for k, v in drop.items()]
