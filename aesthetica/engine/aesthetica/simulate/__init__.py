"""Appearance simulation (Team 11) - always-labelled illustrations that never feed back into analysis.

Entry point (JSON-RPC ``simulate``, docs/ARCHITECTURE.md §5):
    simulate(analysis_dir, input_id, kind, params) -> {"path", "relative_path", "label", "notes", ...}

Kinds: hair_colour, glasses, facial_hair, brows, makeup, hairstyle (limited), geometry_warp (educational),
combo (several styling steps), capabilities (parameter specs + availability, no image).
Every output: visible SIMULATION badge + PNG text metadata, written to ``<analysis_dir>/simulations/``; the original
photo is only read. ``is_simulation(path)`` lets other modules refuse simulated images as analysis input.
Benchmarks and limitations: research/simulation/BENCHMARK.md.
"""
from .dispatch import simulate, capabilities  # noqa: F401
from .errors import FeatureUnavailableError, SimulationInputError, SimulationParamError  # noqa: F401
from .label import is_simulation  # noqa: F401

KINDS = ("hair_colour", "glasses", "facial_hair", "brows", "makeup", "hairstyle", "geometry_warp", "combo")
