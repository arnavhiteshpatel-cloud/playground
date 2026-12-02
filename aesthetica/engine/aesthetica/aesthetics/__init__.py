"""Aesthetic methodology (Team 9): calibrated panel-position estimate, tiers, components, strengths / weaker
points, uncertainty.  Specification: docs/METHODOLOGY.md; policy registry/aesthetic_model.yaml; fitted
parameters registry/aesthetic_model_params.json.

Entry points:
    assess(measurements, inputs_summary, options) -> dict      # docs/ARCHITECTURE.md §4 'assessment'
    input_features(img, face, masks=None) -> dict              # proposed per-input hook (appearance embedding,
                                                               # skin statistics) for the hybrid model
"""
from .assess import VERSION as METHODOLOGY_ID, assess, input_features, load_model  # noqa: F401

__all__ = ["assess", "input_features", "load_model", "METHODOLOGY_ID"]
