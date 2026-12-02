"""Personalised retake / capture guidance (docs/ARCHITECTURE.md §4 ``guidance``, §8 entry point).

    aesthetica.guidance.generate(inputs_summary, measurements, assessment) -> list[dict]
    aesthetica.guidance.explain(inputs_summary, measurements, assessment)  -> {items, factor_values, dominant_factor,
                                                                              capture_plan, ...}
    aesthetica.guidance.capture_plan(inputs_summary, measurements, assessment) -> dict

``inputs_summary`` is the pipeline's list of §4 input entries (quality issues may still be QualityIssue dataclasses;
they are normalised here). Items follow the §4 schema (priority, title, instruction, rationale, issue_ids, kind,
expected_benefit, affected_measurements) plus: id, scope ("input" | "analysis"), input_ids, factor, priority_class,
measured (what was measured in this photo, with its uncertainty), target (target setup), quantified, confidence,
show_in_retake (top 3 actionable items, spec e.1 rule 2), benefit {score, share, measurements, regions}, caveats.
The last item (kind target_setup, factor "protocol") carries the machine-readable ``capture_plan``.
Ranking: see core.py.
"""
from __future__ import annotations

from typing import Optional

from ._common import FACTORS, ROLE_W, as_dict, get, uniq
from ._data import measurement_specs, sensitivity_table
from . import core
from .core import Finding, benefits, extract_findings, value
from . import plan as _plan

__all__ = ["generate", "explain", "capture_plan"]

MAX_RETAKE_ITEMS = 3        # spec e.1 rule 2


def _usage(inp: dict) -> float:
    if inp.get("selected") or inp.get("used_for"):
        return 1.0
    return 0.5 if inp.get("face_detected") else 1.0


def _pseudo_measurements(specs: dict) -> list[dict]:
    """When no measurements are available (measure stage missing / photo lab), rank with every registry
    measurement treated as present (generic region-penalty benefits only)."""
    return [{"id": k, "status": "measured", "reasons": [], "per_input": [], "role": v.get("role")} for k, v in specs.items()]


def _view_of(inp: dict) -> Optional[str]:
    p = core._pose(inp)
    if not inp.get("face_detected") or p is None:
        return None
    y = p["yaw"]
    a = abs(y)
    side = "left" if y > 0 else "right"     # yaw + = subject turned to own left
    if a <= 20:
        return "frontal"
    if a <= 67.5:
        return "three_quarter_" + side
    return "profile_" + side


def _benefit_text(ben: dict, specs: dict, n_total: int) -> tuple[str, list, list]:
    top = sorted(ben.items(), key=lambda kv: -kv[1])
    mids = [m for m, b in top if b >= 0.05]
    regions = uniq(specs.get(m, {}).get("region") for m in mids)
    if not mids:
        return "Small expected effect on the measurements.", [], []
    names = [specs.get(m, {}).get("name", m).split(" (")[0] for m in mids[:4]]
    n_full = sum(1 for _, b in top if b >= 0.99)
    txt = f"Improves {len(mids)} of {n_total} measurements"
    if n_full:
        txt += f" ({n_full} become measurable at all)"
    txt += f", mainly in {', '.join(regions[:4])}: e.g. {'; '.join(names)}."
    return txt, mids, regions


def _analysis_findings(inputs: list[dict], meas: list[dict], ctx: dict) -> list[tuple[Finding, dict]]:
    specs = ctx["specs"]
    usable = [i for i in inputs if i.get("face_detected")]
    if not usable:
        return []
    fusion = ctx["fusion"]
    multi = 1.0 if fusion else 0.25   # without fusion only one photo feeds the measurements (pipeline fallback)
    views = {v for v in (_view_of(i) for i in usable) if v}
    sel = next((i for i in usable if i.get("selected")), usable[0])
    out = []
    caveat = None if fusion else ("Multi-photo fusion is not available in this engine build, so extra views are stored "
                                  "but not yet combined into the measurements.")
    # frontal view missing
    if "frontal" not in views:
        ben = {m["id"]: (core.COVERAGE_WEIGHT if m.get("status") == "not_measurable" else 0.5) for m in meas
               if specs.get(m["id"], {}).get("view") == "frontal"
               and (m.get("status") == "not_measurable" or m.get("reliability") in ("low", "unavailable"))}
        # not blocking: a turned photo is still usable; the measured 'turn your head' fix ranks first (validation v2)
        out.append((Finding("view_frontal", None, data={"views": sorted(views)}), ben))
    # profile
    if not any(v.startswith("profile") for v in views):
        ben = {m["id"]: core.COVERAGE_WEIGHT for m in meas if m.get("status") == "not_measurable"
               and "view_profile" in core._blocked_by(m, sel, specs.get(m["id"]))}
        if ben:
            out.append((Finding("view_profile", None, p_real=multi, data={"views": sorted(views), "caveat": caveat}), ben))
    # three-quarter
    if not any(v.startswith("three_quarter") for v in views):
        # [heuristic] fusion works at the measurement level, so an oblique view helps frontal contour measurements
        # only indirectly (multi-view 3D fit / consistency checks): small benefit
        ben = {m["id"]: 0.1 for m in meas if "contour" in specs.get(m["id"], {}).get("tags", [])
               and m.get("status") != "not_measurable"}
        if ben:
            out.append((Finding("view_oblique", None, p_real=multi, data={"views": sorted(views), "caveat": caveat}), ben))
    # smiling photo for smile measurements
    smile_blocked = {m["id"]: core.COVERAGE_WEIGHT for m in meas if m.get("status") == "not_measurable"
                     and "smile_photo" in core._blocked_by(m, sel, specs.get(m["id"]))}
    any_smile = any(get(i, "expression", "state") in ("smile", "broad_smile") for i in usable)
    if smile_blocked and not any_smile:
        out.append((Finding("smile_photo", None, data={}), smile_blocked))
    # video: multi-frame averaging + all views at once
    # multi-frame averaging: sigma_N^2 = sigma_1^2 (rho + (1-rho)/N), rho = 0.5, N = 8 -> -25% landmark SD (spec c.2);
    # benefit = 0.25 x min(1, SD_m / between-face SD_m) for precision-limited measurements, and only with fusion
    prec = {}
    if fusion:
        for m in meas:
            if m.get("status") == "not_measurable" or not any("precision" in str(r) for r in (m.get("reasons") or [])):
                continue
            bsd = (ctx["sens"].get(m["id"]) or {}).get("between_sd") or specs.get(m["id"], {}).get("between_sd")
            sd = m.get("sd")
            if bsd and sd:
                prec[m["id"]] = round(0.25 * min(1.0, float(sd) / float(bsd)), 4)
    # the video's value is counted only for the averaging; the views it also covers are already valued in the
    # view items (the video is presented as an alternative to them, not double-counted)
    if prec and not any(i.get("kind") == "video_frame" for i in inputs):
        out.append((Finding("video", None, p_real=multi, data={"caveat": caveat}), prec))
    return out


_ANALYSIS_TEXT = {
    "view_frontal": ("Add a frontal photo",
                     "None of your photos faces the camera (all are turned more than 20°).",
                     "Take a frontal photo: face the lens squarely at eye level, 1.5-2 m away.",
                     "Most measurements (ratios, angles, symmetry) are defined on a frontal view."),
    "view_profile": ("Add side (profile) photos",
                     "No profile view was provided, so profile measurements (nasolabial, nasofrontal and mentolabial "
                     "angles, chin projection, E-line) cannot be made.",
                     "Turn your whole body/chair 90° to each side (tape marks on the floor help), keep the camera fixed "
                     "at eye level 1.5-2 m away, neutral expression, hair behind the ear. (A slow head-turn video "
                     "covers all views at once.)",
                     "Profile angles are only observable in a true side view (85-95°)."),
    "view_oblique": ("Add three-quarter photos",
                     "No three-quarter (45°) view was provided.",
                     "Turn your whole body/chair about 45° to each side with the camera fixed; keep looking straight ahead.",
                     "Oblique views show the cheek and jaw contour and constrain the 3D face shape used to correct "
                     "perspective and pose."),
    "smile_photo": ("Optional: add one smiling frontal photo",
                    "All photos show a neutral expression, so smile measurements (e.g., smile width) are not available.",
                    "If you want smile measurements, add one frontal photo with a natural smile (same setup). Keep the "
                    "neutral photos for everything else.",
                    "Smile measurements need a smile; every other measurement needs a neutral face."),
    "video": ("Optional: a slow head-turn video for averaging",
              "Some measurements are limited by landmark precision in a single photo; a video also covers the missing views.",
              "With the camera fixed at eye level about 1.5 m away, start facing left (profile), turn slowly to the "
              "right profile over 12-18 s with a neutral face, then do a slow small nod.",
              "A video provides all views at once and lets the engine average landmarks over frames (spec f.1)."),
}


def explain(inputs_summary, measurements, assessment=None, options: Optional[dict] = None) -> dict:
    inputs = [as_dict(i) for i in (inputs_summary or [])]
    meas = [as_dict(m) for m in (measurements or [])]
    specs = measurement_specs()
    if not meas:
        meas = _pseudo_measurements(specs)
    used_by: dict = {}
    for m in meas:
        srcs = {p.get("input_id") for p in (m.get("per_input") or []) if (p.get("weight") or 0) > 0}
        if srcs:
            used_by[m["id"]] = srcs
    ctx = {"specs": specs, "sens": sensitivity_table(), "used_by": used_by, "fusion": core._fusion_available(),
           "penalties": {i.get("input_id"): core.region_penalties(i) for i in inputs}}
    n_meas_total = sum(1 for m in meas if specs.get(m["id"]))

    # ---- per-input findings with values
    scored: list[dict] = []
    for inp in inputs:
        for f in extract_findings(inp, inputs):
            ben = benefits(f, inp, meas, ctx) if not f.blocking else {m["id"]: 1.0 for m in meas if specs.get(m["id"])}
            ev = value(f, ben, ctx, _usage(inp))
            if f.informational:
                ev *= 0.25
            scored.append({"finding": f, "inp": inp, "benefit": ben, "ev": ev})
    # ---- group the same factor across inputs (one analysis-level item listing every affected input)
    groups: dict = {}
    for s in scored:
        f = s["finding"]
        key = f.factor if not f.blocking else (f.factor, f.input_id)
        groups.setdefault(key, []).append(s)
    entries = []
    for key, lst in groups.items():
        lst.sort(key=lambda s: -s["ev"])
        lead = lst[0]
        ben: dict = {}
        for s in lst:
            for k, v in s["benefit"].items():
                ben[k] = max(ben.get(k, 0.0), v)
        entries.append({"finding": lead["finding"], "inp": lead["inp"], "benefit": ben,
                        "ev": sum(s["ev"] for s in lst), "members": lst})
    # ---- analysis-level findings
    for f, ben in _analysis_findings(inputs, meas, ctx):
        ev = value(f, ben, ctx, 1.0)
        if f.factor in ("smile_photo",):
            ev *= 0.5
        entries.append({"finding": f, "inp": None, "benefit": ben, "ev": ev, "members": []})

    def tier(e):
        """Ordering groups (validation v2, 12/25 loops had a generic view request above the specific fix):
        0 inputs unusable for the analysis (no face, unreadable, face below the hard size limit, ambiguous subject);
        1 measured, input-specific corrections of the photos already taken (pose, distance, light, occlusion,
          expression, ...); 2 generic additions (extra views, smiling photo, video); 3 informational / lens metadata."""
        f = e["finding"]
        if f.blocking:
            return 0
        if f.informational or f.factor == "intrinsics":
            return 3
        if f.input_id is None and not e["members"]:
            return 2
        return 1

    def sort_key(e):
        pclass = FACTORS.get(e["finding"].factor, (4,))[0]
        return (tier(e), -round(e["ev"], 6), pclass)
    entries = [e for e in entries if e["finding"].blocking or e["ev"] >= 0.01
               or e["finding"].factor in ("intrinsics",)]
    entries.sort(key=sort_key)
    total_ev = sum(e["ev"] for e in entries if not e["finding"].blocking) or 1.0

    # ---- render
    from ._text import render
    items = []
    for e in entries:
        f = e["finding"]
        if f.input_id is not None or e["members"]:
            txt = render(f, e["inp"])
            members = e["members"]
            input_ids = uniq(s["finding"].input_id for s in members) or [f.input_id]
            if len(input_ids) > 1:
                txt["measured"] = f"In {len(input_ids)} of your photos ({', '.join(input_ids)}). Example ({f.input_id}): " + (txt.get("measured") or "")
            scope = "input" if len(input_ids) == 1 else "analysis"
            issue_ids = uniq(i for s in members for i in s["finding"].issue_ids)
        else:
            title, meas_txt, instr, why = _ANALYSIS_TEXT[f.factor]
            txt = {"title": title, "measured": meas_txt, "instruction": instr, "rationale": why,
                   "kind": "target_setup", "quantified": False, "target": None,
                   "confidence": "high" if f.p_real >= 0.85 else "moderate"}
            input_ids, scope, issue_ids = [], "analysis", []
        btxt, mids, regions = _benefit_text(e["benefit"], specs, n_meas_total)
        caveats = [c for c in [f.data.get("caveat")] if c]
        items.append({
            "priority": 0, "id": f"g:{f.factor}:{'+'.join(input_ids) or 'all'}", "scope": scope, "input_ids": input_ids,
            "factor": f.factor, "priority_class": "P%d" % FACTORS.get(f.factor, (4,))[0],
            "title": txt["title"], "measured": txt.get("measured"), "instruction": txt["instruction"],
            "target": txt.get("target"), "rationale": txt["rationale"], "issue_ids": issue_ids,
            "kind": txt.get("kind", "measured_adjustment"), "quantified": bool(txt.get("quantified")),
            "confidence": txt.get("confidence"), "detection": f.detection, "blocking": f.blocking,
            "informational": f.informational,
            "expected_benefit": btxt, "affected_measurements": mids,
            "benefit": {"score": round(e["ev"], 3), "share": round(e["ev"] / total_ev, 3) if not f.blocking else None,
                        "measurements": mids, "regions": regions},
            "caveats": caveats, "show_in_retake": False,
        })
    for n, it in enumerate(items, 1):
        it["priority"] = n
    k = 0
    for it in items:
        # the retake card shows fixes for the photos already taken (spec e.1 rule 2); added views live in the plan
        if k < MAX_RETAKE_ITEMS and not it["informational"] and (it["kind"] == "measured_adjustment" or it["blocking"]) \
                and it["factor"] not in ("intrinsics",):
            it["show_in_retake"] = True
            k += 1

    # ---- capture plan (personalised view status + emphasis)
    usable = [i for i in inputs if i.get("face_detected")]
    have = {}
    for i in usable:
        v = _view_of(i)
        if v:
            have.setdefault(v, []).append(i.get("input_id"))
    view_status = {}
    retake_inputs = {iid for it in items if it["kind"] == "measured_adjustment" and not it["informational"]
                     and it["factor"] not in ("roll", "intrinsics") for iid in it["input_ids"]}
    for v in [x["id"] for x in _plan.VIEWS]:
        base = v.replace("_left", "").replace("_right", "")
        if v in have:
            st = "retake" if set(have[v]) <= retake_inputs else "have"
            view_status[v] = {"status": st, "inputs": have[v], "reason": "issues found in this view" if st == "retake" else None, "ev": 0.0}
        else:
            ev = next((e["ev"] for e in entries if e["finding"].factor == {"frontal": "view_frontal", "profile": "view_profile",
                                                                          "three_quarter": "view_oblique"}.get(base)), 0.0)
            req = v == "frontal"
            view_status[v] = {"status": "needed" if req else ("recommended" if ev > 0 else "optional"), "inputs": [],
                              "reason": None, "ev": round(ev, 3)}
    if any(any(get(i, "expression", "state") in ("smile", "broad_smile") for i in usable) for _ in [0]):
        view_status["frontal_smile"] = {"status": "have", "inputs": [i["input_id"] for i in usable
                                                                     if get(i, "expression", "state") in ("smile", "broad_smile")], "ev": 0.0, "reason": None}
    view_status["_video"] = {"recommended": any(it["factor"] == "video" for it in items[:6])}
    ranked = [(e["finding"].factor, e["ev"], e["finding"].data) for e in entries if not e["finding"].informational]
    measured_summary = {it["factor"]: it["measured"] for it in items if it.get("measured")}
    cplan = _plan.build(ranked, view_status, ctx["fusion"], measured_summary)
    items.append({
        "priority": len(items) + 1, "id": "g:protocol:all", "scope": "analysis", "input_ids": [], "factor": "protocol",
        "priority_class": "P4", "title": "Standard capture setup",
        "measured": None, "instruction": " ".join(cplan["pre_capture_checklist"]),
        "target": "Frontal view (burst of 5) at 0° ±2°, then optionally ±45° and ±90° by rotating the whole body; "
                  "camera fixed at eye level 1.5-2 m away.",
        "rationale": "Clinical-style standardised capture adapted for home use (research/photography ROBUSTNESS_SPEC_DRAFT part f).",
        "issue_ids": [], "kind": "target_setup", "quantified": False, "confidence": "high", "detection": None,
        "blocking": False, "informational": False, "expected_benefit": "Keeps future photos comparable and within the "
        "validated measurement limits.", "affected_measurements": [], "benefit": {"score": 0.0, "share": 0.0,
                                                                                 "measurements": [], "regions": []},
        "caveats": [], "show_in_retake": False, "capture_plan": cplan})

    fv: dict = {}
    for e in entries:
        fv[e["finding"].factor] = round(fv.get(e["finding"].factor, 0.0) + e["ev"], 4)
    nonblock = [e for e in entries if not e["finding"].blocking and not e["finding"].informational]
    dom = entries[0]["finding"].factor if entries and entries[0]["finding"].blocking else (nonblock[0]["finding"].factor if nonblock else None)
    return {"items": items, "factor_values": fv, "dominant_factor": dom, "capture_plan": cplan,
            "fusion_available": ctx["fusion"], "n_measurements": n_meas_total}


def generate(inputs_summary, measurements, assessment=None, options: Optional[dict] = None) -> list[dict]:
    """§8 entry point: prioritised guidance items (see module docstring)."""
    try:   # make the inputs available to the recommendation stage (pipeline passes it only measurements)
        from ..recommend import register_inputs
        register_inputs(measurements, inputs_summary)
    except Exception:  # noqa: BLE001
        pass
    return explain(inputs_summary, measurements, assessment, options)["items"]


def capture_plan(inputs_summary, measurements, assessment=None, options: Optional[dict] = None) -> dict:
    return explain(inputs_summary, measurements, assessment, options)["capture_plan"]
