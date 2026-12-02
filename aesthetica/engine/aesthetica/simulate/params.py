"""Declarative parameter specifications + strict validation for simulation kinds.

Every kind declares a tuple of ``Param``. ``validate(kind, specs, params)`` returns a fully resolved dict
(defaults filled in, aliases mapped, enums/ranges checked). Unknown keys and out-of-range values raise
``SimulationParamError`` with the valid alternatives - values are never silently clamped, so the parameters
recorded in an output's metadata are exactly the ones that produced it.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from typing import Any, Optional, Sequence

from .errors import SimulationParamError

_HEX = re.compile(r"^#?([0-9a-fA-F]{6}|[0-9a-fA-F]{3})$")


@dataclass(frozen=True)
class Param:
    name: str
    type: str                       # float | int | bool | enum | color | str | list
    default: Any = None
    lo: Optional[float] = None
    hi: Optional[float] = None
    choices: Optional[Sequence[str]] = None
    aliases: tuple = ()
    help: str = ""
    nullable: bool = False
    choice_aliases: dict = field(default_factory=dict)

    def describe(self) -> dict:
        d = {"name": self.name, "type": self.type, "default": self.default, "help": self.help}
        if self.lo is not None or self.hi is not None:
            d["range"] = [self.lo, self.hi]
        if self.choices is not None:
            d["choices"] = list(self.choices)
        if self.aliases:
            d["aliases"] = list(self.aliases)
        return d


def parse_hex(value: Any, *, kind: str = "", name: str = "") -> tuple[int, int, int]:
    if isinstance(value, (list, tuple)) and len(value) == 3 and all(isinstance(v, (int, float)) for v in value):
        if all(0 <= v <= 255 for v in value):
            return tuple(int(round(v)) for v in value)  # type: ignore[return-value]
    if isinstance(value, str):
        m = _HEX.match(value.strip())
        if m:
            h = m.group(1)
            if len(h) == 3:
                h = "".join(c * 2 for c in h)
            return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    raise SimulationParamError(f"{kind}: parameter '{name}' must be a colour '#RRGGBB' (got {value!r})",
                               kind=kind, param=name)


def _coerce(p: Param, v: Any, kind: str) -> Any:
    if v is None:
        if p.nullable:
            return None
        raise SimulationParamError(f"{kind}: parameter '{p.name}' must not be null", kind=kind, param=p.name)
    if p.type in ("float", "int"):
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            raise SimulationParamError(f"{kind}: parameter '{p.name}' must be a number (got {v!r})",
                                       kind=kind, param=p.name)
        if not math.isfinite(float(v)):
            raise SimulationParamError(f"{kind}: parameter '{p.name}' must be finite", kind=kind, param=p.name)
        if p.type == "int":
            if float(v) != int(v):
                raise SimulationParamError(f"{kind}: parameter '{p.name}' must be an integer (got {v!r})",
                                           kind=kind, param=p.name)
            v = int(v)
        else:
            v = float(v)
        if (p.lo is not None and v < p.lo) or (p.hi is not None and v > p.hi):
            raise SimulationParamError(f"{kind}: parameter '{p.name}'={v} is outside the allowed range "
                                       f"[{p.lo}, {p.hi}]", kind=kind, param=p.name, valid=[p.lo, p.hi])
        return v
    if p.type == "bool":
        if not isinstance(v, bool):
            raise SimulationParamError(f"{kind}: parameter '{p.name}' must be true/false (got {v!r})",
                                       kind=kind, param=p.name)
        return v
    if p.type == "enum":
        if not isinstance(v, str):
            raise SimulationParamError(f"{kind}: parameter '{p.name}' must be one of {list(p.choices or [])}",
                                       kind=kind, param=p.name, valid=list(p.choices or []))
        key = v.strip().lower().replace("-", "_").replace(" ", "_")
        key = p.choice_aliases.get(key, key)
        if key not in (p.choices or ()):
            raise SimulationParamError(f"{kind}: unknown {p.name} '{v}'. Valid: {', '.join(p.choices or [])}",
                                       kind=kind, param=p.name, valid=list(p.choices or []))
        return key
    if p.type == "color":
        r, g, b = parse_hex(v, kind=kind, name=p.name)
        return f"#{r:02X}{g:02X}{b:02X}"
    if p.type == "str":
        if not isinstance(v, str):
            raise SimulationParamError(f"{kind}: parameter '{p.name}' must be a string", kind=kind, param=p.name)
        return v
    if p.type == "list":
        if not isinstance(v, list):
            raise SimulationParamError(f"{kind}: parameter '{p.name}' must be a list", kind=kind, param=p.name)
        return v
    raise AssertionError(p.type)  # pragma: no cover


def validate(kind: str, specs: Sequence[Param], params: Optional[dict]) -> dict:
    """Validate ``params`` against ``specs``. Returns a new dict with every declared parameter present."""
    if params is None:
        params = {}
    if not isinstance(params, dict):
        raise SimulationParamError(f"{kind}: params must be an object (got {type(params).__name__})", kind=kind)
    by_name = {p.name: p for p in specs}
    alias = {a: p.name for p in specs for a in p.aliases}
    out: dict[str, Any] = {}
    seen_from: dict[str, str] = {}
    for k, v in params.items():
        name = k if k in by_name else alias.get(k)
        if name is None:
            raise SimulationParamError(
                f"{kind}: unknown parameter '{k}'. Valid parameters: {', '.join(sorted(by_name))}",
                kind=kind, param=k, valid=sorted(by_name))
        if name in seen_from:
            raise SimulationParamError(f"{kind}: parameter '{name}' given twice ('{seen_from[name]}' and '{k}')",
                                       kind=kind, param=name)
        seen_from[name] = k
        out[name] = _coerce(by_name[name], v, kind)
    for p in specs:
        if p.name not in out:
            out[p.name] = p.default
    return out


def describe(specs: Sequence[Param]) -> list[dict]:
    return [p.describe() for p in specs]


# Parameters shared by every kind (handled by the dispatcher, not by the feature implementations).
COMMON = (
    Param("label_corner", "enum", "bottom_right", choices=("top_left", "top_right", "bottom_left", "bottom_right"),
          help="Corner of the mandatory SIMULATION badge (the badge itself cannot be disabled)."),
    Param("label_scale", "float", 1.0, 0.5, 2.5, help="Badge size multiplier."),
    Param("compare", "bool", False, help="Also write a side-by-side ORIGINAL | SIMULATION image (compare_path)."),
    Param("max_side", "int", 2560, 512, 4096,
          help="Longest side of the output; larger photos are downscaled for the preview (original untouched)."),
    Param("seed", "int", 0, 0, 2**31 - 1, help="Variation seed for procedural textures (same seed = same output)."),
)
COMMON_NAMES = tuple(p.name for p in COMMON)
