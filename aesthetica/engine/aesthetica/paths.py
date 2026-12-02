"""Resolution of model, registry and data directories (dev checkout or installed app)."""
from __future__ import annotations
import os
from pathlib import Path

_PKG = Path(__file__).resolve().parent
_REPO = _PKG.parent.parent  # engine/aesthetica -> repo root (dev checkout)


def repo_root() -> Path:
    return Path(os.environ.get("AESTHETICA_ROOT", _REPO))


def models_dir() -> Path:
    env = os.environ.get("AESTHETICA_MODELS")
    if env:
        return Path(env)
    for cand in (repo_root() / "models",
                 Path.home() / "Library/Application Support/Aesthetica/engine/models"):
        if cand.exists():
            return cand
    return repo_root() / "models"


def registry_dir() -> Path:
    env = os.environ.get("AESTHETICA_REGISTRY")
    return Path(env) if env else repo_root() / "registry"


def model_path(name: str) -> Path:
    p = models_dir() / name
    if not p.exists():
        raise FileNotFoundError(f"Model file '{name}' not found in {models_dir()}. Run scripts/install_engine.sh (it downloads and SHA-256-verifies all runtime models).")
    return p
