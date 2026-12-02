"""JSON helpers: numpy / dataclass conversion with NaN/inf -> null (strict JSON for the Swift app)."""
from __future__ import annotations

import dataclasses
import json
import math
from typing import Any

import numpy as np


def to_jsonable(o: Any, ndigits: int | None = None) -> Any:
    if o is None or isinstance(o, (bool, str)):
        return o
    if isinstance(o, (int, np.integer)):
        return int(o)
    if isinstance(o, (float, np.floating)):
        f = float(o)
        if not math.isfinite(f):
            return None
        return round(f, ndigits) if ndigits is not None else f
    if isinstance(o, np.ndarray):
        if o.dtype.kind in "fc":
            a = o.astype(np.float64)
            if ndigits is not None:
                a = np.round(a, ndigits)
            lst = a.tolist()
            return _nan_to_none(lst)
        return o.tolist()
    if isinstance(o, np.bool_):
        return bool(o)
    if dataclasses.is_dataclass(o) and not isinstance(o, type):
        if hasattr(o, "to_dict"):
            try:
                return to_jsonable(o.to_dict(), ndigits)
            except Exception:
                pass
        return {f.name: to_jsonable(getattr(o, f.name), ndigits) for f in dataclasses.fields(o)}
    if isinstance(o, dict):
        return {str(k): to_jsonable(v, ndigits) for k, v in o.items()}
    if isinstance(o, (list, tuple, set)):
        return [to_jsonable(v, ndigits) for v in o]
    if hasattr(o, "tolist"):
        return to_jsonable(o.tolist(), ndigits)
    if hasattr(o, "__fspath__"):
        return str(o)
    return str(o)


def _nan_to_none(x):
    if isinstance(x, list):
        return [_nan_to_none(v) for v in x]
    if isinstance(x, float) and not math.isfinite(x):
        return None
    return x


def dumps(o: Any, **kw) -> str:
    return json.dumps(to_jsonable(o), allow_nan=False, **kw)
