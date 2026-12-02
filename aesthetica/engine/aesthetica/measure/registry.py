"""Loader + schema validation for registry/measurements.yaml (methodology data kept outside the code)."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Optional

import yaml

from .. import paths
from ..types import REGIONS
from . import defs
from .landmarks import load_landmark_map

REQUIRED_FIELDS = (
    "id", "name", "region", "definition", "anatomical_landmarks", "mediapipe_construction", "formula", "compute",
    "view", "dims", "absolute_scale_required", "unit", "required_image_quality", "expected_measurement_error",
    "sensitivity", "validation_datasets_available", "academic_sources", "community_sources",
    "aesthetic_association_evidence", "role", "interpretation_confidence", "population_limitations",
    "redundancy_group", "notes",
)
SENSITIVITY_KEYS = ("lighting", "yaw", "pitch", "roll", "perspective_distance", "lens_distortion", "expression",
                    "occlusion", "resolution")
LEVELS = ("low", "medium", "high")
VIEWS = ("frontal", "oblique", "profile", "any")
DIMS = ("2d", "3d")
ROLES = ("scored", "descriptive", "community")
CONFIDENCE = ("high", "moderate", "low")
EVIDENCE = (1, 2, 3, 4, 5, "to_be_reviewed")
GAIN_POLICIES = ("not_graded", "widen", "as_is", "no_correction")   # validation v2 landmark gain (conventions.gain_policy)


class RegistryError(ValueError):
    pass


def measurements_path() -> Path:
    return paths.registry_dir() / "measurements.yaml"


def validate_registry(doc: dict, lmap: Optional[dict] = None) -> list[str]:
    """Return a list of schema problems (empty = valid)."""
    errs: list[str] = []
    if not isinstance(doc, dict) or "measurements" not in doc:
        return ["top-level 'measurements' list missing"]
    lmap = lmap if lmap is not None else load_landmark_map()
    seen = set()
    for i, m in enumerate(doc["measurements"]):
        mid = m.get("id", f"#{i}")
        for f in REQUIRED_FIELDS:
            if f not in m:
                errs.append(f"{mid}: missing field '{f}'")
        if mid in seen:
            errs.append(f"{mid}: duplicate id")
        seen.add(mid)
        if m.get("region") not in REGIONS:
            errs.append(f"{mid}: region {m.get('region')!r} not a canonical region id")
        for r in m.get("depends_on_regions", []):
            if r not in REGIONS:
                errs.append(f"{mid}: depends_on_regions has unknown region {r!r}")
        if m.get("view") not in VIEWS:
            errs.append(f"{mid}: bad view {m.get('view')!r}")
        if m.get("dims") not in DIMS:
            errs.append(f"{mid}: bad dims {m.get('dims')!r}")
        if m.get("role") not in ROLES:
            errs.append(f"{mid}: bad role {m.get('role')!r}")
        if m.get("interpretation_confidence") not in CONFIDENCE:
            errs.append(f"{mid}: bad interpretation_confidence")
        if not isinstance(m.get("absolute_scale_required"), bool):
            errs.append(f"{mid}: absolute_scale_required must be bool")
        fn = m.get("compute")
        if not callable(getattr(defs, str(fn), None)):
            errs.append(f"{mid}: compute function '{fn}' not found in measure/defs.py")
        sens = m.get("sensitivity") or {}
        for k in SENSITIVITY_KEYS:
            s = sens.get(k)
            if not isinstance(s, dict) or s.get("level") not in LEVELS or not s.get("reason"):
                errs.append(f"{mid}: sensitivity.{k} needs level in {LEVELS} and a reason")
        ev = m.get("aesthetic_association_evidence")
        if not isinstance(ev, dict) or ev.get("class") not in EVIDENCE:
            errs.append(f"{mid}: aesthetic_association_evidence.class must be one of {EVIDENCE}")
        if m.get("role") == "scored" and isinstance(ev, dict) and ev.get("class") != 2:
            errs.append(f"{mid}: role 'scored' requires evidence class 2")
        cl = m.get("community_claimed_ideal")
        if cl is not None and cl.get("evidence_class") not in (4, 5):
            errs.append(f"{mid}: community_claimed_ideal.evidence_class must be 4 or 5")
        for lid in m.get("anatomical_landmarks", []):
            if " " in lid or "(" in lid:   # descriptive landmark-set text (e.g. "all bilateral pairs")
                continue
            if lid not in lmap:
                errs.append(f"{mid}: anatomical landmark '{lid}' not in landmark_map.yaml")
        for n in m.get("reference_norms", []) or []:
            if not n.get("source_id") or not n.get("population") or "sex" not in n:
                errs.append(f"{mid}: every reference norm needs population, sex and source_id")
        pol = m.get("normalization_policy")
        if pol is not None:
            if pol.get("mode") not in ("enable", "limit", "disable"):
                errs.append(f"{mid}: normalization_policy.mode must be enable|limit|disable")
            if pol.get("mode") in ("enable", "limit") and not (pol.get("conditions") or {}).get("requires_trusted_exif"):
                errs.append(f"{mid}: enabled normalisation must require trusted EXIF (validation v1)")
        gn = m.get("gain")
        if gn is not None:
            if gn.get("policy") not in GAIN_POLICIES:
                errs.append(f"{mid}: gain.policy must be one of {GAIN_POLICIES}")
            if not isinstance(gn.get("value"), (int, float)) or not gn.get("source"):
                errs.append(f"{mid}: gain needs a measured value and a source")
            ci = gn.get("ci95")
            if gn.get("policy") == "widen" and not (isinstance(ci, list) and len(ci) == 2 and 0 < ci[0] <= ci[1]):
                errs.append(f"{mid}: gain.policy widen needs ci95 [lo, hi] with lo > 0")
            if gn.get("policy") == "widen" and (gn.get("population_center") or {}).get("value") is None:
                errs.append(f"{mid}: gain.policy widen needs population_center.value")
        q = m.get("required_image_quality") or {}
        if not isinstance(q.get("min_iod_px"), (int, float)):
            errs.append(f"{mid}: required_image_quality.min_iod_px missing")
    return errs


@lru_cache(maxsize=4)
def _load_cached(path_str: str, mtime: float) -> dict:
    with open(path_str, "r", encoding="utf-8") as f:
        doc = yaml.load(f, Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader))
    errs = validate_registry(doc)
    if errs:
        raise RegistryError("measurements.yaml failed validation:\n  " + "\n  ".join(errs[:50]))
    return doc


def load_registry(path: Optional[Path] = None) -> dict:
    p = Path(path) if path else measurements_path()
    return _load_cached(str(p), p.stat().st_mtime)


def measurement_specs(path: Optional[Path] = None) -> list[dict]:
    return list(load_registry(path)["measurements"])


def get_spec(measure_id: str, path: Optional[Path] = None) -> dict:
    for m in measurement_specs(path):
        if m["id"] == measure_id:
            return m
    raise KeyError(f"unknown measurement id '{measure_id}'")


def default_thresholds(doc: dict, unit: str) -> dict:
    d = (doc.get("conventions") or {}).get("reliability_thresholds_default") or {}
    u = unit.lower()
    if u.startswith("deg"):
        return d.get("deg", {"kind": "abs", "high": 1.5, "moderate": 4.0})
    if u.startswith("mm"):
        return d.get("mm", {"kind": "cv", "high": 0.03, "moderate": 0.07})
    if u.startswith("index"):
        return d.get("index", {"kind": "cv", "high": 0.02, "moderate": 0.05})
    if u.startswith("ratio"):
        return d.get("ratio", {"kind": "cv", "high": 0.02, "moderate": 0.05})
    return d.get("other", {"kind": "cv", "high": 0.03, "moderate": 0.08})
