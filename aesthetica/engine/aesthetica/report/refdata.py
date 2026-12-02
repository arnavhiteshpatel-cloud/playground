"""Read-only access to the methodology registries used by the report (measurements, landmark map).

The report never recomputes anything: registry data is used only to *explain* values the engine produced
(definition, formula, photo requirements, evidence class, published population norms as context).
"""
from __future__ import annotations

import threading
from pathlib import Path
from typing import Optional

from ..paths import registry_dir

_LOCK = threading.Lock()
_CACHE: dict = {}


def _load_yaml(name: str) -> dict:
    p: Path = registry_dir() / name
    try:
        mtime = p.stat().st_mtime
    except OSError:
        return {}
    key = (name, mtime)
    with _LOCK:
        if key in _CACHE:
            return _CACHE[key]
        try:
            import yaml
            loader = getattr(yaml, "CSafeLoader", yaml.SafeLoader)
            d = yaml.load(p.read_text(encoding="utf-8"), Loader=loader) or {}
        except Exception:
            d = {}
        _CACHE[key] = d
        return d


def measurement_specs() -> dict[str, dict]:
    d = _load_yaml("measurements.yaml")
    return {m["id"]: m for m in d.get("measurements") or [] if isinstance(m, dict) and m.get("id")}


def measurement_spec(mid: str) -> Optional[dict]:
    return measurement_specs().get(mid)


def landmark_map() -> dict:
    return _load_yaml("landmark_map.yaml").get("landmarks") or {}


def community_metrics() -> dict[str, dict]:
    d = _load_yaml("community_measurements.yaml")
    return {m["id"]: m for m in d.get("metrics") or [] if isinstance(m, dict) and m.get("id")}


def association_class(spec: Optional[dict]) -> Optional[int]:
    """Evidence class (1-5) of the attractiveness association recorded in the registry, None if pending."""
    if not spec:
        return None
    c = (spec.get("aesthetic_association_evidence") or {}).get("class")
    try:
        c = int(c)
    except (TypeError, ValueError):
        return None
    return c if 1 <= c <= 5 else None


def reference_norms(spec: Optional[dict], sex_presentation: str = "unspecified") -> list[dict]:
    """Published population norms with a mean (descriptive context; never ideals). Filtered by the user-selected
    sex presentation when it is male/female (never inferred)."""
    if not spec:
        return []
    out = []
    for n in spec.get("reference_norms") or []:
        if not isinstance(n, dict) or not isinstance(n.get("mean"), (int, float)):
            continue
        sex = str(n.get("sex") or "").lower()
        if sex_presentation in ("male", "female") and sex in ("male", "female") and sex != sex_presentation:
            continue
        out.append(n)
    return out
