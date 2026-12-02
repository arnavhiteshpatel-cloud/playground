"""Typed errors of the simulation module.

* ``SimulationParamError`` - bad ``kind`` / ``params``. When the JSON-RPC server class is importable it subclasses
  ``aesthetica.server.RpcError`` with code -32602 (invalid params) so the app gets a precise error; it is also a
  ``ValueError`` for direct Python callers and tests.
* ``FeatureUnavailableError`` - an optional model (LaMa, Stable Diffusion) or platform feature is not installed or
  is disabled. A ``ModelError`` (JSON-RPC -32002, ``data.code = "optional_model_not_installed"`` or
  ``"feature_disabled"``).
"""
from __future__ import annotations

from typing import Any, Optional

from ..errors import InputError, ModelError

try:  # the server module is light (json/logging only); fall back gracefully if it is absent
    from ..server import INVALID_PARAMS as _INVALID_PARAMS, RpcError as _RpcBase
except Exception:  # pragma: no cover - only without the server module
    _INVALID_PARAMS = -32602

    class _RpcBase(Exception):  # type: ignore[no-redef]
        def __init__(self, code: int, message: str, data: Any = None):
            super().__init__(message)
            self.code, self.message, self.data = code, message, data


class SimulationParamError(_RpcBase, ValueError):
    """Invalid simulation request (unknown kind, unknown/out-of-range parameter, ...)."""

    def __init__(self, message: str, *, kind: Optional[str] = None, param: Optional[str] = None,
                 valid: Any = None):
        data = {"type": "SimulationParamError", "code": "invalid_simulation_params"}
        if kind is not None:
            data["kind"] = kind
        if param is not None:
            data["param"] = param
        if valid is not None:
            data["valid"] = valid
        _RpcBase.__init__(self, _INVALID_PARAMS, message, data)
        self.kind, self.param, self.valid = kind, param, valid

    def __str__(self) -> str:
        return self.message


class FeatureUnavailableError(ModelError):
    """Optional model / feature not installed or disabled (message always says 'not available')."""

    code = "optional_model_not_installed"


class SimulationInputError(InputError):
    """Problem with the analysis directory / source photo of a simulation request."""

    code = "simulation_input"


__all__ = ["SimulationParamError", "FeatureUnavailableError", "SimulationInputError", "InputError", "ModelError"]
