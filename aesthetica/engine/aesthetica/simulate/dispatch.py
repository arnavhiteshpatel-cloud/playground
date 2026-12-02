"""``simulate(analysis_dir, input_id, kind, params)`` - JSON-RPC entry point (server calls ``simulate(**params)``).

Contract
--------
* Reads the original photo of ``input_id`` (never modified) and the stored landmarks/pose of the analysis.
* Writes ``<analysis_dir>/simulations/<input_id>__<kind>__<hash>.png`` (+ ``_compare.png`` / ``_fit.png`` when
  requested) - every image carries a visible SIMULATION badge and PNG text metadata (kind, parameters, source hash,
  "simulated image" statement) - plus a ``.json`` sidecar with the same information.
* Never writes into ``result.json``, ``inputs/`` or ``artifacts/``; simulated images are refused as sources.
* Returns ``{"path", "relative_path", "label", "notes", "kind", "input_id", "params", ...}`` (``path`` absolute).
* ``kind="capabilities"`` (no analysis needed) returns the kinds, their parameter specs and availability.
* Deterministic: identical inputs and params produce byte-identical images (seeded procedural textures).
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import time
from pathlib import Path
from typing import Any, Callable, Optional

import numpy as np

from . import label as lab
from .errors import SimulationParamError
from .params import COMMON, COMMON_NAMES, describe, validate

log = logging.getLogger("aesthetica.simulate")

# kind -> (module name, label sub-line, educational?)
_KINDS: dict[str, dict] = {
    "hair_colour": {"module": "hair_colour", "title": "Hair colour"},
    "glasses": {"module": "glasses", "title": "Glasses try-on"},
    "facial_hair": {"module": "facial_hair", "title": "Facial hair"},
    "brows": {"module": "brows", "title": "Eyebrows"},
    "makeup": {"module": "makeup", "title": "Makeup / colour"},
    "hairstyle": {"module": "hairstyle", "title": "Hairstyle volume/length (limited, experimental)",
                  "experimental": True},
    "geometry_warp": {"module": "geometry_warp", "title": "Educational geometry visualisation",
                      "educational": True},
    "combo": {"module": None, "title": "Several styling simulations in one image"},
}
_ALIASES = {"hair_color": "hair_colour", "haircolour": "hair_colour", "haircolor": "hair_colour",
            "eyeglasses": "glasses", "sunglasses": "glasses", "beard": "facial_hair", "eyebrows": "brows",
            "brow": "brows", "warp": "geometry_warp", "geometry": "geometry_warp", "educational_warp": "geometry_warp",
            "make_up": "makeup"}

SUBLINE = "Illustration only - not a photo of a real outcome"
MAX_YAW_DEG = 50.0
EDU_SUBLINE = lab.EDU_TEXT


def _module(kind: str):
    import importlib
    return importlib.import_module(f"aesthetica.simulate.{_KINDS[kind]['module']}")


def _norm_kind(kind: Any) -> str:
    if not isinstance(kind, str) or not kind.strip():
        raise SimulationParamError(f"simulate requires 'kind' (one of: {', '.join(list(_KINDS) + ['capabilities'])})",
                                   param="kind", valid=list(_KINDS) + ["capabilities"])
    k = kind.strip().lower().replace("-", "_").replace(" ", "_")
    k = _ALIASES.get(k, k)
    if k not in _KINDS and k != "capabilities":
        raise SimulationParamError(f"unknown simulation kind '{kind}'. Valid kinds: "
                                   f"{', '.join(list(_KINDS) + ['capabilities'])}", param="kind",
                                   valid=list(_KINDS) + ["capabilities"])
    return k


def _split(kind: str, params: Optional[dict]) -> tuple[dict, dict]:
    if params is None:
        params = {}
    if not isinstance(params, dict):
        raise SimulationParamError(f"{kind}: params must be an object", kind=kind, param="params")
    common = {k: v for k, v in params.items() if k in COMMON_NAMES}
    rest = {k: v for k, v in params.items() if k not in COMMON_NAMES}
    return validate(kind, COMMON, common), rest


def capabilities() -> dict:
    """Kinds, parameter specs and availability of optional backends (for the app's Style Lab)."""
    out: dict[str, Any] = {"kinds": {}, "common_params": describe(COMMON),
                           "labelling": {"badge": lab.BADGE_TEXT, "png_text_key": lab.SIM_KEY,
                                         "output_folder": "simulations/"}}
    for k, info in _KINDS.items():
        entry = {"title": info["title"], "educational": bool(info.get("educational")),
                 "experimental": bool(info.get("experimental"))}
        if info["module"]:
            try:
                m = _module(k)
                entry["params"] = describe(m.SPECS)
                if hasattr(m, "availability"):
                    entry["availability"] = m.availability()
                entry["available"] = True
            except Exception as e:  # noqa: BLE001
                entry["available"] = False
                entry["error"] = f"{type(e).__name__}: {e}"
        else:
            entry["params"] = [{"name": "steps", "type": "list",
                                "help": "[{kind, params}, ...] applied in order on the original photo "
                                        "(geometry_warp not allowed)"}]
            entry["available"] = True
        out["kinds"][k] = entry
    return out


def _param_hash(kind: str, params: dict, sha: str) -> str:
    s = json.dumps({"k": kind, "p": params, "s": sha}, sort_keys=True, default=str)
    return hashlib.sha256(s.encode()).hexdigest()[:12]


def _run_kind(ctx, kind: str, raw: dict, seed: int) -> tuple[dict, dict]:
    m = _module(kind)
    p = validate(kind, m.SPECS, raw)
    p["seed"] = seed
    res = m.run(ctx, p)
    p.pop("seed", None)
    return p, res


def _run_combo(ctx, raw: dict, seed: int) -> tuple[dict, dict]:
    steps = raw.get("steps")
    extra = set(raw) - {"steps"}
    if extra:
        raise SimulationParamError(f"combo: unknown parameter(s) {sorted(extra)}; only 'steps' is accepted",
                                   kind="combo", param=sorted(extra)[0])
    if not isinstance(steps, list) or not steps or len(steps) > 6:
        raise SimulationParamError("combo: 'steps' must be a list of 1-6 {kind, params} objects", kind="combo",
                                   param="steps")
    from dataclasses import replace
    cur = ctx
    resolved, notes, warnings, mask = [], [], [], np.zeros((ctx.H, ctx.W), np.float32)
    diag = {}
    for i, st in enumerate(steps):
        if not isinstance(st, dict) or "kind" not in st:
            raise SimulationParamError(f"combo: step {i} must be an object with 'kind'", kind="combo", param="steps")
        k = _norm_kind(st["kind"])
        if k in ("combo", "capabilities", "geometry_warp"):
            raise SimulationParamError(f"combo: kind '{k}' cannot be combined", kind="combo", param="steps")
        p, res = _run_kind(cur, k, st.get("params") or {}, seed + i)
        resolved.append({"kind": k, "params": p})
        notes += [n for n in res.get("notes", []) if n not in notes]
        warnings += res.get("warnings", [])
        mask = np.maximum(mask, res["edit_mask"])
        diag[f"step{i}_{k}"] = res.get("diagnostics", {})
        img = np.ascontiguousarray(res["image"])
        img.setflags(write=False)
        # later steps see the edited pixels but keep the original geometry / segmentation of the photo
        nxt = replace(cur, rgb=img)
        nxt._masks = cur.masks
        nxt._head = cur._head
        cur = nxt
    return {"steps": resolved}, {"image": np.array(cur.rgb), "edit_mask": mask, "notes": notes,
                                 "warnings": warnings, "diagnostics": diag}


def simulate(analysis_dir: Optional[str] = None, input_id: Optional[str] = None, kind: Optional[str] = None,
             params: Optional[dict] = None, source_path: Optional[str] = None,
             progress_cb: Optional[Callable] = None, **unexpected) -> dict:
    """Generate a labelled simulation image. See module docstring for the contract."""
    t0 = time.perf_counter()
    if unexpected:
        raise SimulationParamError(f"simulate: unexpected argument(s) {sorted(unexpected)}; expected analysis_dir, "
                                   "input_id, kind, params", param=sorted(unexpected)[0],
                                   valid=["analysis_dir", "input_id", "kind", "params", "source_path"])
    k = _norm_kind(kind)
    if k == "capabilities":
        return capabilities()
    if isinstance(kind, str) and kind.strip().lower() == "sunglasses":
        params = dict(params or {})
        if not any(a in params for a in ("lens_tint", "tint")):
            params["lens_tint"] = "grey"
    common, raw = _split(k, params)
    if k == "geometry_warp" and not (isinstance(params, dict) and "compare" in params):
        common["compare"] = True          # educational warps are always shown side by side unless disabled
    if k != "combo":   # validate feature params before the (slow) photo loading
        validate(k, _module(k).SPECS, raw)
    from .context import load_context
    ctx = load_context(analysis_dir, input_id, source_path=source_path, max_side=common["max_side"])
    yaw = ctx.yaw_deg()
    if abs(yaw) > MAX_YAW_DEG:
        from .errors import SimulationInputError
        raise SimulationInputError(f"simulations need a frontal to oblique photo (head turned ~{abs(yaw):.0f} deg; "
                                   f"limit {MAX_YAW_DEG:.0f} deg) - landmark templates are not reliable in profile",
                                   "unsupported_view", {"yaw_deg": round(yaw, 1)})
    if progress_cb:
        progress_cb("simulate", 0.2, "loaded")
    if k == "combo":
        p, res = _run_combo(ctx, raw, common["seed"])
    else:
        p, res = _run_kind(ctx, k, raw, common["seed"])
    if progress_cb:
        progress_cb("simulate", 0.8, "rendering")
    return _write_outputs(ctx, k, p, common, res, t0)


def _write_outputs(ctx, kind: str, p: dict, common: dict, res: dict, t0: float) -> dict:
    educational = bool(_KINDS[kind].get("educational"))
    sub = EDU_SUBLINE if educational else SUBLINE
    full_params = {**p, **{k: common[k] for k in ("label_corner", "label_scale", "max_side", "seed")}}
    h = _param_hash(kind, {**full_params, "compare": common["compare"]}, ctx.source_sha256)
    out_dir = ctx.analysis_dir / "simulations"
    stem = f"{ctx.input_id}__{kind}__{h}"
    img = res["image"]
    assert img.shape == ctx.rgb.shape and img.dtype == np.uint8
    final = lab.draw_badge(img, common["label_corner"], common["label_scale"], sub)
    mask = res["edit_mask"]
    stats = _preservation_stats(ctx.rgb, img, mask)
    extra = {"Source-SHA256": ctx.source_sha256, "Input-Id": ctx.input_id, "Educational": str(educational).lower()}
    md = lab.png_metadata(kind, full_params, extra)
    path = out_dir / f"{stem}.png"
    if path.resolve().parent != out_dir.resolve():   # A-04: never write outside <analysis_dir>/simulations/
        raise SimulationParamError(f"invalid input_id {ctx.input_id[:40]!r}", param="input_id")
    src = Path(ctx.source_path).resolve()
    if path.resolve() == src:  # pragma: no cover - impossible by construction, kept as a hard guard
        raise RuntimeError("refusing to overwrite the original photo")
    _require_analysis_dir(ctx)
    lab.write_png(path, final, md)
    _register(ctx, path.name, kind, final, mask)
    out: dict[str, Any] = {
        "path": str(path), "relative_path": str(path.relative_to(ctx.analysis_dir)), "label": "Simulation",
        "simulation": True, "educational": educational, "kind": kind, "input_id": ctx.input_id,
        "params": full_params, "notes": [], "warnings": list(res.get("warnings", [])),
        "size": [int(final.shape[1]), int(final.shape[0])], "work_scale": ctx.work_scale,
        "pose_source": ctx.pose_source, "preservation": stats, "diagnostics": res.get("diagnostics", {}),
    }
    out["notes"] = ([EDU_SUBLINE + "."] if educational else
                    ["Simulation - an illustration, not a prediction of how you will look."]) \
        + list(res.get("notes", [])) + list(ctx.notes) + out["warnings"]
    if common["compare"]:
        cmp_img = lab.side_by_side(np.asarray(ctx.rgb), img, common["label_corner"], common["label_scale"], sub)
        cp = out_dir / f"{stem}_compare.png"
        _require_analysis_dir(ctx)
        lab.write_png(cp, cmp_img, {**md, "Aesthetica-Layout": "original|simulation"})
        _register(ctx, cp.name, kind, cmp_img, mask, layout="compare")
        out["compare_path"] = str(cp)
    for key, im in (res.get("extra_images") or {}).items():
        ep = out_dir / f"{stem}_{key}.png"
        eimg = lab.draw_badge(im, common["label_corner"], common["label_scale"], sub)
        _require_analysis_dir(ctx)
        lab.write_png(ep, eimg, {**md, "Aesthetica-Layer": key})
        _register(ctx, ep.name, kind, eimg, mask)
        out[f"{key}_path"] = str(ep)
    for key in ("fit", "info"):
        if key in res:
            out[key] = res[key]
    out["runtime_s"] = round(time.perf_counter() - t0, 3)
    side = {k: v for k, v in out.items() if k not in ("diagnostics",)}
    side["metadata"] = md
    import datetime
    side["created_at"] = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")
    side["diagnostics"] = res.get("diagnostics", {})
    tmp = path.with_suffix(".json.tmp")
    from ..jsonutil import to_jsonable
    _require_analysis_dir(ctx)
    tmp.write_text(json.dumps(to_jsonable(side), indent=1, allow_nan=False), encoding="utf-8")
    os.replace(tmp, path.with_suffix(".json"))
    return out


def _require_analysis_dir(ctx) -> None:
    """Adversarial audit v2 (V2-07): the app deletes an analysis folder without waiting for a running simulation;
    write_png's mkdir(parents=True) then re-created <analysis>/simulations/ with a simulated image of the user's
    face (and its hash registry) inside an analysis the user had deleted."""
    if not Path(ctx.analysis_dir).is_dir():
        from .errors import SimulationInputError
        raise SimulationInputError("the analysis was deleted while the simulation was running; nothing was written",
                                   "not_found")


def _register(ctx, name: str, kind: str, img: np.ndarray, mask: np.ndarray, layout: str = "single") -> None:
    """Perceptual-hash registry entry (hashes only) so re-encoded / resized / cropped copies stay recognisable."""
    from . import fingerprint
    try:
        fingerprint.register(ctx.analysis_dir, name, kind, img, np.asarray(ctx.rgb), mask, layout=layout)
    except Exception as e:  # noqa: BLE001 - badge + metadata still protect the file
        log.warning("simulation hash registry not updated: %s", e)


def _preservation_stats(orig: np.ndarray, sim: np.ndarray, mask: np.ndarray) -> dict:
    """Unaffected-region checks: changes outside the declared edit mask (dilated by 2 px)."""
    import cv2
    m = (mask > 0.0).astype(np.uint8)
    md = cv2.dilate(m, np.ones((5, 5), np.uint8)) > 0
    diff = np.abs(orig.astype(np.int16) - sim.astype(np.int16)).max(-1)
    outside = ~md
    return {"edit_area_fraction": round(float(m.mean()), 5),
            "changed_pixels_outside_mask": int((diff[outside] > 0).sum()),
            "max_abs_diff_outside_mask": int(diff[outside].max()) if outside.any() else 0,
            "mean_abs_diff_inside_mask": round(float(diff[md].mean()), 3) if md.any() else 0.0}
