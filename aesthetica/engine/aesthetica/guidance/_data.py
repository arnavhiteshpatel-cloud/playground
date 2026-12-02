"""Data used by the guidance stage: measurement registry facts and the empirical sensitivity table.

The sensitivity table (``sensitivity_table.json`` next to this file) is a compact, rounded copy of the anatomy team's
development sensitivity study (``research/anatomy/empirical/sensitivity_results.json``: harness renders of the 4 DEV
identities + 34 synthetic faces; drift = MediaPipe measurement minus the same identity's frontal 50 mm / 0.8 m
value). It ships with the engine because ``research/`` is not installed with the app. Rebuild with

    python -m aesthetica.guidance._data --rebuild

A test checks that the shipped table matches the research file when that file is present.
"""
from __future__ import annotations

import json
import math
from functools import lru_cache
from pathlib import Path
from typing import Optional

from ..paths import registry_dir, repo_root

_HERE = Path(__file__).resolve().parent
TABLE_PATH = _HERE / "sensitivity_table.json"
RESEARCH_PATH = Path("research/anatomy/empirical/sensitivity_results.json")

_CURVE_KEYS = {"yaw": "yaw_drift_mp", "pitch": "pitch_drift_mp", "roll": "roll_drift_mp",
               "distance": "distance_drift_vs_3m"}
_DICT_KEYS = {"occlusion": "occlusion_mean_abs_delta", "blur": "blur_mean_abs_delta",
              "compression": "compression_mean_abs_delta", "noise_exposure": "noise_exposure_colour_mean_abs_delta",
              "resolution": "resolution_delta"}


def _r(x, n=6):
    try:
        f = float(x)
    except (TypeError, ValueError):
        return None
    return None if not math.isfinite(f) else round(f, n)


def build_table(src: Path) -> dict:
    d = json.loads(Path(src).read_text())
    out = {"_provenance": {
        "source": str(RESEARCH_PATH), "generated_from_meta": d.get("meta", {}).get("generated"),
        "notes": (d.get("meta", {}).get("notes") or "") + " | DEVELOPMENT data only (harness DEV identities + 34 "
                 "synthetic faces); not a validation result. Drift units = measurement units; normalise by "
                 "between_sd (between-face SD of the 34 synthetic faces)."},
        "measurements": {}}
    for mid, m in (d.get("measurements") or {}).items():
        e = {"unit": m.get("unit"), "between_sd": _r(m.get("between_face_sd")),
             "between_median": _r(m.get("between_face_median")),
             "closed_eye_render_invalid": bool(m.get("closed_eye_render_invalid")),
             "lighting_median": _r(m.get("lighting_median_abs_delta")),
             "lighting_max": _r(m.get("lighting_max_abs_delta"))}
        for k, src_k in _CURVE_KEYS.items():
            cur = m.get(src_k) or {}
            pts = sorted((float(x), _r(y)) for x, y in cur.items() if _r(y) is not None)
            e[k] = [[round(x, 3), y] for x, y in pts]
        for k, src_k in _DICT_KEYS.items():
            e[k] = {str(c): _r(v) for c, v in (m.get(src_k) or {}).items() if _r(v) is not None}
        out["measurements"][mid] = e
    return out


@lru_cache(maxsize=1)
def sensitivity_table() -> dict:
    """{measurement_id: {between_sd, yaw:[[deg,drift]], pitch, roll, distance:[[m,drift]], lighting_median, ...}}"""
    if TABLE_PATH.exists():
        return json.loads(TABLE_PATH.read_text()).get("measurements", {})
    src = repo_root() / RESEARCH_PATH
    if src.exists():
        return build_table(src)["measurements"]
    return {}


@lru_cache(maxsize=1)
def measurement_specs() -> dict:
    """{id: {name, region, role, tags, view, levels{factor: level}, between_sd}} from registry/measurements.yaml."""
    doc = None
    try:   # reuse the measure module's cached parse (the 20k-line registry is already loaded by the measure stage)
        from ..measure.registry import load_registry
        doc = load_registry()
    except Exception:  # noqa: BLE001
        doc = None
    if not doc:
        import yaml
        p = registry_dir() / "measurements.yaml"
        try:
            doc = yaml.load(p.read_text(), Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader)) or {}
        except Exception:  # noqa: BLE001
            return {}
    out = {}
    for m in doc.get("measurements", []) or []:
        sens = m.get("sensitivity") or {}
        levels = {k: (v.get("level") if isinstance(v, dict) else v) for k, v in sens.items()}
        err = m.get("expected_measurement_error") or {}
        err = err if isinstance(err, dict) else {}
        out[m["id"]] = {"name": m.get("name", m["id"]), "region": m.get("region"), "role": m.get("role", "descriptive"),
                        "tags": list(m.get("tags") or []), "view": m.get("view", "frontal"), "unit": m.get("unit"),
                        "levels": levels, "between_sd": err.get("between_face_sd_synthetic"),
                        "depends_on_regions": list(m.get("depends_on_regions") or [m.get("region")])}
    return out


def interp(curve: list, x: float) -> Optional[float]:
    """Piecewise-linear interpolation on [[x, y], ...] (sorted by x), clamped at the ends."""
    if not curve:
        return None
    xs = [p[0] for p in curve]
    ys = [p[1] for p in curve]
    if x <= xs[0]:
        return ys[0]
    if x >= xs[-1]:
        return ys[-1]
    for i in range(1, len(xs)):
        if x <= xs[i]:
            t = (x - xs[i - 1]) / max(xs[i] - xs[i - 1], 1e-12)
            return ys[i - 1] + t * (ys[i] - ys[i - 1])
    return ys[-1]


def _main(argv=None):
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--rebuild", action="store_true")
    a = ap.parse_args(argv)
    if a.rebuild:
        t = build_table(repo_root() / RESEARCH_PATH)
        TABLE_PATH.write_text(json.dumps(t, indent=None, separators=(",", ":")))
        print(f"wrote {TABLE_PATH} ({len(t['measurements'])} measurements)")


if __name__ == "__main__":
    _main()
