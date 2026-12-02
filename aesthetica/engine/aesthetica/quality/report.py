"""QualityReport container, detector results and issue construction helpers.

Design rules (see quality/README.md):
* Every detector returns values plus a reliability classification of the detection itself:
  "measured" (direct computation on pixels/landmarks with a known meaning), "reliable_detection" (model-based or
  multi-cue detection validated on synthetic sweeps), "suspected" (indicator only; never claimed as fact).
* No single global quality score. Each issue carries per-region penalties (0..1); region reliability is the
  product over issues of (1 - penalty). ``overall_label`` is a categorical summary only.
"""
from __future__ import annotations
from dataclasses import dataclass, field
from typing import Any, Optional

import numpy as np

from aesthetica.types import QualityIssue, REGIONS

SEVERITY_FROM_PENALTY = ((0.05, "info"), (0.15, "minor"), (0.35, "moderate"), (0.70, "major"), (1.01, "critical"))

# Measurement tags (measurement ids are still being defined by the measurement team)
TAG_H = "frontal_horizontal_ratio"
TAG_V = "vertical_ratio"
TAG_ANGLE = "angle"
TAG_PROFILE = "profile"
TAG_CONTOUR = "contour"
TAG_TEXTURE = "skin_texture"
TAG_COLOUR = "skin_colour"
ALL_GEOMETRY_TAGS = [TAG_H, TAG_V, TAG_ANGLE, TAG_CONTOUR]


def severity_for(penalty: float) -> str:
    for thr, name in SEVERITY_FROM_PENALTY:
        if penalty < thr:
            return name
    return "critical"


def weighted_severity(pen: dict) -> tuple[str, float]:
    """Severity from the importance-weighted maximum region penalty (importance in thresholds.yaml: core facial
    regions 1.0, peripheral regions such as temples/ears/neck lower), so that losing e.g. the neck in a tight crop
    is not reported with the same severity as losing the eyes."""
    from .common import config
    imp = config().get("region_importance", {})
    default = imp.get("_default", 1.0)
    m = max([p * imp.get(r, default) for r, p in pen.items()] or [0.0])
    return severity_for(m), m


def _jsonable(v: Any):
    if isinstance(v, dict):
        return {str(k): _jsonable(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_jsonable(x) for x in v]
    if isinstance(v, np.ndarray):
        return _jsonable(v.tolist())
    if isinstance(v, (np.floating, float)):
        f = float(v)
        return None if not np.isfinite(f) else round(f, 5)
    if isinstance(v, (np.integer,)):
        return int(v)
    if isinstance(v, (np.bool_,)):
        return bool(v)
    return v


@dataclass
class DetectorResult:
    name: str
    detection: str                       # measured | reliable_detection | suspected | not_assessable
    values: dict = field(default_factory=dict)
    issues: list = field(default_factory=list)          # list[QualityIssue]
    region_penalties: dict = field(default_factory=dict)  # issue id -> {region: penalty}
    notes: str = ""

    def add_issue(self, *, id: str, type: str, detection: str, penalty_by_region: dict, evidence: dict,
                  affected_measurements: list, impact: str, correction: Optional[dict] = None,
                  severity: Optional[str] = None) -> QualityIssue:
        pen = {r: float(np.clip(p, 0, 1)) for r, p in penalty_by_region.items() if p > 0}
        sev = severity or weighted_severity(pen)[0]
        iss = QualityIssue(id=id, type=type, severity=sev, detection=detection, evidence=_jsonable(evidence),
                           affected_regions=sorted(pen.keys(), key=lambda r: -pen[r]),
                           affected_measurements=list(affected_measurements),
                           correction=correction or {"performed": False, "method": None, "validated": False,
                                                     "residual_note": ""},
                           impact=impact)
        # accepted contract addition (ARCHITECTURE §9): QualityIssue.region_penalties {region: 0..1}. Set as an
        # attribute so it serialises via to_dict() even before types.py declares the field.
        iss.region_penalties = dict(pen)
        self.issues.append(iss)
        self.region_penalties[id] = pen
        return iss

    def to_dict(self) -> dict:
        return {"detection": self.detection, "values": _jsonable(self.values), "notes": self.notes}


@dataclass
class QualityReport:
    """Result of aesthetica.quality.assess (contract §8).

    issues: list[QualityIssue]; metrics: {detector: {detection, values, notes}}; region_reliability:
    {region: {score, label, reasons}}; expression: {state, states, scores}; overall_label: categorical summary.
    region_penalties: {issue_id: {region: penalty}} (proposed contract addition: per-issue region weights).
    """
    issues: list = field(default_factory=list)
    metrics: dict = field(default_factory=dict)
    region_reliability: dict = field(default_factory=dict)
    expression: dict = field(default_factory=dict)
    overall_label: str = "unknown"
    region_penalties: dict = field(default_factory=dict)
    face_detected: bool = False
    version: str = "quality-0.1"

    def issue(self, issue_id: str) -> Optional[QualityIssue]:
        for i in self.issues:
            if i.id == issue_id:
                return i
        return None

    def to_dict(self) -> dict:
        return _jsonable({
            "version": self.version,
            "face_detected": self.face_detected,
            "overall_label": self.overall_label,
            "issues": [i.to_dict() for i in self.issues],
            "metrics": self.metrics,
            "region_reliability": self.region_reliability,
            "expression": self.expression,
            "region_penalties": self.region_penalties,
        })


def label_for_score(score: float, cfg: dict) -> str:
    t = cfg["reliability_labels"]
    if score >= t["high"]:
        return "high"
    if score >= t["moderate"]:
        return "moderate"
    if score >= t["low"]:
        return "low"
    return "unusable"


def combine_region_reliability(results: list[DetectorResult], cfg: dict, face_detected: bool) -> dict:
    """score_r = prod_i (1 - p_{i,r}); reasons = issues with p >= reason_min, strongest first."""
    out = {}
    reason_min = cfg["reliability_labels"].get("reason_min_penalty", 0.03)
    for region in REGIONS:
        if not face_detected:
            out[region] = {"score": 0.0, "label": "unusable", "reasons": ["no face detected"]}
            continue
        score = 1.0
        reasons = []
        for res in results:
            for iss in res.issues:
                p = res.region_penalties.get(iss.id, {}).get(region, 0.0)
                if p <= 0:
                    continue
                score *= (1 - p)
                if p >= reason_min:
                    reasons.append((p, f"{iss.id} ({iss.detection}, -{p:.2f}): {iss.impact}"))
        reasons.sort(key=lambda x: -x[0])
        out[region] = {"score": round(float(score), 3), "label": label_for_score(score, cfg),
                       "reasons": [r for _, r in reasons]}
    return out
