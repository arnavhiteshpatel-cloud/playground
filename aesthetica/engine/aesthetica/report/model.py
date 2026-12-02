"""Report view model: one renderer-independent description of an export, built from a privacy-filtered result.

PDF and HTML render exactly this model, so both formats always contain the same information. Missing or partial
sections are represented explicitly (``available: False`` + a reason) - the model never invents numbers: every
numeric value shown comes from the engine result or, for population context, from the registry with its source.
"""
from __future__ import annotations

import datetime as _dt
import math
import re
from pathlib import Path
from typing import Optional

from .. import __version__ as ENGINE_VERSION
from . import refdata, texts
from .privacy import Privacy, apply_privacy
from .sources import resolve_many

REPORT_VERSION = "1.0.0"
MAX_PHOTO_INPUTS = 4
_REL_ORDER = {"high": 0, "moderate": 1, "low": 2, "unusable": 3, "unavailable": 4}
_TIER_ORDER = {"high": 0, "optional": 1, "low_confidence": 2}
METHOD_SOURCE_IDS = ("mediapipe_face_landmarker_docs", "mediapipe_facemesh_v2_card", "burgos_artizzu_2014",
                     "ward_2018", "rufer_2005", "hashemi_2015")


# ------------------------------------------------------------------------------------------------ formatting
def _num(v) -> Optional[float]:
    if isinstance(v, bool) or v is None:
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def decimals_for(sd: Optional[float], unit: str = "") -> int:
    sd = _num(sd)
    if sd and sd > 0:
        return int(min(4, max(0, 1 - math.floor(math.log10(sd)))))
    u = (unit or "").lower()
    if u.startswith("ratio"):
        return 3
    return 1 if (u.startswith(("deg", "mm", "index", "%")) or "%" in u) else 2


def unit_suffix(unit: str) -> str:
    u = (unit or "").strip()
    ul = u.lower()
    if ul in ("deg", "degree", "degrees"):
        return "°"
    if ul == "mm":
        return " mm"
    if ul.startswith("%"):
        return "%"
    return ""


def unit_label(unit: str) -> str:
    u = (unit or "").strip()
    return {"deg": "degrees", "mm": "mm (estimated scale)", "ratio": "ratio", "index (x100)": "index ×100"}.get(u, u)


def fmt(v, dec: int) -> str:
    f = _num(v)
    if f is None:
        return "–"
    s = f"{f:.{dec}f}"
    return "0" + s[2:] if s.startswith("-0") and float(s) == 0 else s.replace("-", "−")


def fmt_plain(v, maxdec: int = 3) -> str:
    """Compact rendering of evidence values (no fixed precision)."""
    if isinstance(v, bool):
        return "yes" if v else "no"
    f = _num(v)
    if f is None:
        if isinstance(v, (list, tuple)):
            return ", ".join(fmt_plain(x, maxdec) for x in v[:6])
        return str(v) if v is not None else "–"
    if abs(f) >= 100 or f == int(f):
        return f"{f:.0f}" if abs(f - round(f)) < 1e-9 or abs(f) >= 100 else f"{f:.1f}"
    return f"{f:.{maxdec}g}"


def _fmt_evidence_value(v) -> Optional[str]:
    if isinstance(v, dict):
        if _num(v.get("est")) is not None:
            lo, hi = _num(v.get("lo")), _num(v.get("hi"))
            return fmt_plain(v["est"]) + (f" ({fmt_plain(lo)} to {fmt_plain(hi)})" if lo is not None and hi is not None else "")
        parts = [f"{k.replace('_', ' ')} {fmt_plain(x)}" for k, x in v.items()
                 if isinstance(x, (int, float, bool)) or (isinstance(x, str) and len(x) < 24)]
        return ", ".join(parts[:4]) if parts else None
    if isinstance(v, list):
        if all(isinstance(x, (int, float, str, bool)) or x is None for x in v):
            return fmt_plain(v)
        return None
    return fmt_plain(v)


def format_evidence(ev, max_chars: int = 240) -> list[str]:
    """Compact 'key: value' strings for quality-issue evidence (nested structures summarised, never dumped)."""
    if not isinstance(ev, dict):
        return []
    out, total = [], 0
    for k, v in ev.items():
        t = _fmt_evidence_value(v)
        if t is None or t == "":
            continue
        item = f"{str(k).replace('_', ' ')}: {t}"
        if total + len(item) > max_chars:
            out.append("…")
            break
        out.append(item)
        total += len(item)
    return out


_SENT_END = re.compile(r"(?<!\bcf)(?<!\be\.g)(?<!\bi\.e)(?<!\bal)(?<!\bvs)(?<!\bapprox)(?<!\bca)(?<!\bFig)\.\s+(?=[A-Z(])")


def first_sentence(text: str, max_chars: int = 170) -> str:
    t = (text or "").strip()
    m = _SENT_END.search(t)
    if m and m.start() < max_chars:
        return t[:m.start() + 1]
    i = t.find("; ")
    if 0 < i < max_chars:
        return t[:i]
    return t if len(t) <= max_chars else t[:max_chars].rsplit(" ", 1)[0] + "…"


def short_reason(text: str, max_chars: int = 150) -> str:
    t = (text or "").strip()
    cut = t.find("; ")
    if 0 < cut < max_chars:
        t = t[:cut]
    return t if len(t) <= max_chars else t[:max_chars].rsplit(" ", 1)[0] + "…"


def _iso_now() -> str:
    return _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds")


def _region_name(r) -> str:
    return texts.REGION_NAMES.get(r, str(r).replace("_", " ").capitalize())


# ------------------------------------------------------------------------------------------------ measurements
def _evidence(m: dict, spec: Optional[dict]) -> dict:
    interp = m.get("interpretation") or {}
    ec = interp.get("evidence_class")
    role = m.get("role") or (spec or {}).get("role")
    assoc = refdata.association_class(spec)
    code, label = texts.evidence_label(ec) if ec is not None else ("E1", "Measurable")
    src = "result" if ec is not None else "registry"
    if role == "community":
        a_code, a_label = ("E4", "Convention")  # community 'ideals' are conventions (registry role definition)
    else:
        a_code, a_label = texts.evidence_label(assoc)
    return {"code": code, "label": label, "source": src, "assoc_code": a_code, "assoc_label": a_label}


def _reference(m: dict, spec: Optional[dict], sex: str) -> Optional[dict]:
    ref = m.get("reference") or {}
    rng = ref.get("range") if isinstance(ref, dict) else None
    if isinstance(rng, (list, tuple)) and len(rng) == 2 and _num(rng[0]) is not None and _num(rng[1]) is not None:
        lo, hi = sorted((_num(rng[0]), _num(rng[1])))
        return {"kind": "result", "bands": [{"lo": lo, "hi": hi, "strong": True}], "ticks": [],
                "label": ref.get("description") or "Reference range (methodology module)",
                "source_ids": list(ref.get("source_ids") or [])}
    norms = refdata.reference_norms(spec, sex)
    if not norms:
        return None
    means = [float(n["mean"]) for n in norms]
    lo_sd = [float(n["mean"]) - float(n["sd"]) for n in norms if _num(n.get("sd"))]
    hi_sd = [float(n["mean"]) + float(n["sd"]) for n in norms if _num(n.get("sd"))]
    bands = []
    if lo_sd:
        bands.append({"lo": min(lo_sd + means), "hi": max(hi_sd + means), "strong": False})
    bands.append({"lo": min(means), "hi": max(means), "strong": True})
    pops = sorted({f"{n.get('population')} ({n.get('sex')})" for n in norms})
    sids = []
    for n in norms:
        for k in ("source_id", "via"):
            if n.get(k) and n[k] not in sids:
                sids.append(n[k])
    label = (f"Published means of {len(norms)} group(s)" + (f", {sex} reference" if sex in ("male", "female")
                                                             else ", both sexes"))
    ticks = sorted(set(means))
    if len(ticks) > 8:  # keep the chart readable: extremes + evenly spaced subset (the band shows the full range)
        step = (len(ticks) - 1) / 7.0
        ticks = sorted({ticks[round(i * step)] for i in range(8)})
    return {"kind": "registry_norms", "bands": bands, "ticks": ticks, "label": label,
            "populations": pops, "source_ids": sids}


def _chart(row: dict, spec: Optional[dict]) -> Optional[dict]:
    v = row["value"]
    if v is None:
        return None
    ci = row.get("ci95")
    ref = row.get("reference")
    xs = [v] + ([c for c in ci if c is not None] if ci else [])
    if ref:
        for b in ref["bands"]:
            xs += [b["lo"], b["hi"]]
        kind = "reference"
    else:
        bf = _num(((spec or {}).get("expected_measurement_error") or {}).get("between_face_sd_synthetic"))
        if not bf or bf <= 0:
            return None
        xs += [v - 2.5 * bf, v + 2.5 * bf]
        kind = "precision"
    lo, hi = min(xs), max(xs)
    span = hi - lo or (abs(v) * 0.1 or 1.0)
    lo, hi = lo - 0.08 * span, hi + 0.08 * span
    return {"kind": kind, "lo": lo, "hi": hi, "value": v, "ci": ci,
            "bands": (ref or {}).get("bands", []), "ticks": (ref or {}).get("ticks", []),
            "dec": row["dec"], "suffix": row["suffix"]}


def measurement_row(m: dict, sex: str) -> dict:
    spec = refdata.measurement_spec(m.get("id"))
    unit = m.get("unit") or (spec or {}).get("unit") or ""
    value, sd = _num(m.get("value")), _num(m.get("sd"))
    ci = m.get("ci95") if isinstance(m.get("ci95"), (list, tuple)) and len(m.get("ci95")) == 2 else None
    ci = [_num(ci[0]), _num(ci[1])] if ci else None
    if ci and (ci[0] is None or ci[1] is None):
        ci = None
    status = m.get("status") or ("not_measurable" if value is None else "measured")
    if value is None:
        status = "not_measurable"
    dec = decimals_for(sd, unit)
    suf = unit_suffix(unit)
    reasons = [str(x) for x in (m.get("reasons") or [])]
    row = {
        "id": m.get("id"), "name": m.get("name") or (spec or {}).get("name") or m.get("id"),
        "region": m.get("region") or (spec or {}).get("region"), "unit": unit, "unit_label": unit_label(unit),
        "status": status, "status_text": texts.STATUS_TEXT.get(status, str(status)),
        "reliability": m.get("reliability") if value is not None else "unavailable",
        "value": value, "sd": sd, "ci95": ci, "dec": dec, "suffix": suf,
        "value_text": (fmt(value, dec) + suf) if value is not None else "not measurable",
        "sd_text": (f"± {fmt(sd, dec)}{suf}" if sd is not None else "") if value is not None else "",
        "ci_text": (f"{fmt(ci[0], dec)} to {fmt(ci[1], dec)}{suf}" if ci else "–") if value is not None else "–",
        "vsd_text": ((fmt(value, dec) + (f" ± {fmt(sd, dec)}" if sd is not None else "") + suf)
                     if value is not None else "not measurable"),
        "reasons": reasons, "reason_short": short_reason(reasons[0]) if reasons else "",
        "role": m.get("role") or (spec or {}).get("role"),
        "evidence": _evidence(m, spec),
        "interpretation": ((m.get("interpretation") or {}).get("text") or None),
        "manual_override": bool(m.get("manual_override")),
        "definition": (spec or {}).get("definition"),
        "formula": (spec or {}).get("formula"),
        "registry_sources": list((spec or {}).get("academic_sources") or []),
    }
    row["reference"] = _reference(m, spec, sex) if value is not None else None
    row["chart"] = _chart(row, spec)
    return row


# ------------------------------------------------------------------------------------------------ inputs / issues
def _selected_inputs(inputs: list[dict]) -> list[dict]:
    sel = [i for i in inputs if i.get("selected")]
    rest = [i for i in inputs if not i.get("selected") and i.get("face_detected")]
    return sel + rest


def _affected_count(issue: dict, rows: list[dict]) -> int:
    keys = set(map(str, issue.get("affected_measurements") or []))
    if not keys:
        return 0
    n = 0
    for r in rows:
        if r["value"] is None:
            continue
        tags = set((refdata.measurement_spec(r["id"]) or {}).get("tags") or [])
        if r["id"] in keys or tags & keys:
            n += 1
    return n


def _correction_text(c: dict) -> tuple[str, str]:
    c = c or {}
    if c.get("performed"):
        txt = f"Corrected ({c.get('method') or 'method not stated'}; " + \
              ("validated" if c.get("validated") else "not yet validated") + ")"
        rem = c.get("residual_note") or "Residual effect after correction not quantified."
    else:
        txt = "No correction applied."
        rem = c.get("residual_note") or ("Not corrected: the effect remains in the affected measurements and is "
                                         "reflected in their reliability.")
    return txt, rem


def _issue_rows(inp: dict, guidance: list[dict], rows: list[dict]) -> list[dict]:
    issues = ((inp.get("quality") or {}).get("issues") or [])
    out = []
    for iss in issues:
        if not isinstance(iss, dict):
            continue
        iid = str(iss.get("id") or "")
        g = [x for x in guidance if iid and iid in (x.get("issue_ids") or [])]
        corr, rem = _correction_text(iss.get("correction"))
        ev_items = format_evidence(iss.get("evidence"))
        if g:
            instr, instr_src = " ".join(str(x.get("instruction") or x.get("title") or "") for x in g), "personalised"
        else:
            instr, instr_src = texts.general_advice(str(iss.get("type") or iid)), "general"
        out.append({
            "id": iid, "type": iss.get("type"), "title": texts.issue_title(iss),
            "severity": iss.get("severity") or "info",
            "detection": texts.DETECTION_TEXT.get(iss.get("detection"), iss.get("detection") or "–"),
            "evidence": ev_items,
            "regions": [_region_name(r) for r in iss.get("affected_regions") or []],
            "measurements": [str(x) for x in iss.get("affected_measurements") or []],
            "n_affected": _affected_count(iss, rows),
            "correction": corr, "remaining": rem, "impact": iss.get("impact") or "",
            "impact_short": first_sentence(iss.get("impact") or ""),
            "instruction": instr or "", "instruction_source": instr_src if instr else None,
        })
    out.sort(key=lambda r: (texts.SEVERITY_ORDER.get(r["severity"], 9), r["id"]))
    return out


def _capture(inp: dict, idx: int, privacy: Privacy) -> dict:
    pose = inp.get("pose") or {}
    cam = inp.get("camera") or {}
    dist = cam.get("distance_m") or {}
    ps = cam.get("perspective_strength") or {}
    expr = inp.get("expression") or {}
    det = inp.get("detection") or {}
    sd = pose.get("sd") or [None, None, None]

    def ang(k, i):
        v = _num(pose.get(k))
        if v is None:
            return "–"
        s = _num(sd[i]) if i < len(sd) else None
        return f"{fmt(v, 1)}°" + (f" ± {fmt(s, 1)}°" if s is not None else "")
    d_est, d_lo, d_hi = _num(dist.get("est")), _num(dist.get("lo")), _num(dist.get("hi"))
    f35 = _num(cam.get("f35"))
    fi = cam.get("f35_interval95") or [None, None]
    nm = _num(ps.get("nose_magnification_pct"))
    rows = [
        ("View", (pose.get("view_class") or "–").replace("_", " ")),
        ("Yaw (turn)", ang("yaw", 0)), ("Pitch (tilt up/down)", ang("pitch", 1)), ("Roll (tilt sideways)", ang("roll", 2)),
        ("Camera distance", (f"{fmt(d_est, 2)} m (95%: {fmt(d_lo, 2)} to {fmt(d_hi, 2)} m; {dist.get('method') or 'method n/a'})"
                             if d_est is not None else "not estimated")),
        ("Focal length (35 mm equiv.)", (f"{fmt(f35, 0)} mm, source: {cam.get('f35_source') or 'n/a'}"
                                          + (f" (95%: {fmt(_num(fi[0]), 0)} to {fmt(_num(fi[1]), 0)} mm)"
                                             if _num(fi[0]) is not None and _num(fi[1]) is not None else ""))
                                         if f35 is not None else "unknown"),
        ("Perspective: predicted nose-width enlargement", (f"{fmt(nm, 1)} % vs a distant camera" if nm is not None else "–")),
        ("Expression", str(expr.get("state") or "unknown").replace("_", " ")),
        ("Image quality (overall)", str((inp.get("quality") or {}).get("overall_label") or "not assessed").replace("_", " ")),
        ("Resolution", f"{inp.get('width')} × {inp.get('height')} px" + (
            f"; {fmt(_num(det.get('iod_px')), 0)} px between outer eye corners" if _num(det.get("iod_px")) else "")),
    ]
    if privacy.include_exif and isinstance(inp.get("exif"), dict):
        ex = inp["exif"]
        dev = " ".join(str(ex[k]) for k in ("make", "model") if ex.get(k))
        if dev:
            rows.append(("Camera (EXIF)", dev + (f", {ex['lens_model']}" if ex.get("lens_model") else "")))
        if ex.get("datetime"):
            rows.append(("Captured (EXIF)", str(ex["datetime"])))
        if ex.get("software"):
            rows.append(("Software (EXIF)", str(ex["software"])))
    name = inp.get("source_name") or inp.get("input_id")
    return {"input_id": inp.get("input_id"), "name": name, "label": f"{inp.get('input_id')} · {name}",
            "selected": bool(inp.get("selected")), "selection_reason": inp.get("selection_reason"),
            "used_for": inp.get("used_for") or [], "face_detected": bool(inp.get("face_detected")),
            "reasons": inp.get("reasons") or [], "rows": rows,
            "error": (inp.get("error") or {}).get("message") if isinstance(inp.get("error"), dict) else None}


# ------------------------------------------------------------------------------------------------ sections
def _overview(result: dict, rows: list[dict], sel: Optional[dict], recs: list[dict], issues: list[dict]) -> dict:
    a = result.get("assessment") or {}
    ov = a.get("overall") or {}
    score = _num(ov.get("score"))
    withheld = ov.get("withheld_reason")
    if score is not None and not withheld:
        iv = ov.get("interval") or [None, None]
        sc = {"state": "score", "score": score, "interval": [_num(iv[0]), _num(iv[1])] if iv else None,
              "scale_id": ov.get("scale_id"), "confidence": ov.get("confidence_label"), "basis": ov.get("basis")}
    else:
        st = result.get("status")
        sc = {"state": "withheld", "reason": withheld or texts.ANALYSIS_STATUS.get(st, ("", "No score was produced."))[1]}
    fws = []
    for f in a.get("frameworks") or []:
        tp = f.get("tier_probabilities") or {}
        probs = sorted(((str(k), _num(v)) for k, v in tp.items() if _num(v) is not None), key=lambda kv: -kv[1])
        iv = f.get("interval") or [None, None]
        fws.append({"name": f.get("name") or f.get("framework_id"), "score": _num(f.get("score")),
                    "interval": [_num(iv[0]), _num(iv[1])] if isinstance(iv, (list, tuple)) and len(iv) == 2 else None,
                    "tier": f.get("tier"), "probabilities": probs, "notes": f.get("notes")})
    strengths = [{"title": s.get("title"), "text": first_sentence(str(s.get("explanation") or ""), 140),
                  "confidence": s.get("confidence")} for s in (a.get("strengths") or [])[:3]]
    if recs:
        impr = [{"title": r["title"], "text": first_sentence(r.get("proposed_change") or "", 140),
                 "tag": r.get("priority_label")} for r in recs[:3]]
        impr_src = "recommendations"
    else:
        impr = [{"title": w.get("title"), "text": first_sentence(str(w.get("explanation") or ""), 140),
                 "tag": w.get("category")}
                for w in (a.get("weaker_points") or [])[:3]]
        impr_src = "weaker_points" if impr else None
    counts = {"measured": sum(1 for r in rows if r["status"] in ("measured", "corrected")),
              "estimated": sum(1 for r in rows if r["status"] == "estimated"),
              "not_measurable": sum(1 for r in rows if r["status"] == "not_measurable"),
              "by_reliability": {k: sum(1 for r in rows if r["reliability"] == k) for k in ("high", "moderate", "low")}}
    reg_rel = []
    if sel:
        for rid, rr in (sel.get("region_reliability") or {}).items():
            if isinstance(rr, dict):
                reg_rel.append({"id": rid, "name": _region_name(rid), "label": rr.get("label"),
                                "score": _num(rr.get("score"))})
        reg_rel.sort(key=lambda x: (texts.REGION_ORDER.index(x["id"]) if x["id"] in texts.REGION_ORDER else 99))
    has_fw = bool(fws) or sc["state"] == "score"
    sex = (result.get("options") or {}).get("sex_presentation") or "unspecified"
    ref_lines = [texts.CONVENTION_STATEMENT if has_fw else texts.NO_FRAMEWORK_STATEMENT]
    ref_lines.append(f"Sex presentation for reference data: {sex} (selected by the user; never inferred from the photo).")
    if sc["state"] == "score" and sc.get("basis"):
        ref_lines.append(f"Basis of the estimate: {sc['basis']}")
    return {"score": sc, "frameworks": fws, "reference_statement": ref_lines,
            "quality_label": ((sel or {}).get("quality") or {}).get("overall_label"),
            "region_reliability": reg_rel, "counts": counts,
            "strengths": strengths, "strengths_available": bool(strengths),
            "improvements": impr, "improvements_source": impr_src, "top_issues": issues[:3]}


def _label(v) -> str:
    if isinstance(v, dict):
        return str(v.get("label") or v.get("value") or "–")
    return str(v) if v not in (None, "") else "–"


def _obs_text(x) -> str:
    if isinstance(x, dict):
        key = str(x.get("key") or x.get("id") or "observation").replace("_", " ")
        lvl = x.get("level")
        return f"{key}: {lvl}" + (f" ({x['state']})" if x.get("state") else "") if lvl is not None else key
    return str(x)


def _article_titles(slugs) -> list[str]:
    """Titles of knowledge-base articles (improvement encyclopedia slugs) for 'related reading'."""
    try:
        from .sources import knowledge_dir
        idx = _KB_CACHE.get("idx")
        if idx is None:
            import json
            p = knowledge_dir() / "index.json"
            idx = {a["slug"]: a["title"] for a in json.loads(p.read_text(encoding="utf-8")).get("articles", [])} \
                if p.is_file() else {}
            _KB_CACHE["idx"] = idx
    except Exception:  # noqa: BLE001 - related reading is optional
        idx = {}
    out = []
    for s in slugs:
        if isinstance(s, str):
            out.append(idx.get(s) or s.replace("-", " ").capitalize())
    return out


_KB_CACHE: dict = {}


def _recommendations(result: dict) -> list[dict]:
    out = []
    for i, r in enumerate(result.get("recommendations") or []):
        if not isinstance(r, dict) or r.get("visible") is False:
            continue
        ev = r.get("evidence")
        if isinstance(ev, dict):
            code, label = texts.evidence_label(ev.get("class"))
            ev_text = (ev.get("summary") or "").strip()
            ev_ids = list(ev.get("source_ids") or [])
        else:
            code, label, ev_text, ev_ids = "-", "", str(ev or ""), []
        cost = r.get("cost")
        if isinstance(cost, dict):
            rng = cost.get("range_usd") or []
            if len(rng) == 2 and rng[0] == 0 and rng[1] == 0:
                ctext = "Free"
            elif len(rng) == 2:
                ctext = f"${fmt_plain(rng[0])}–{('$' + fmt_plain(rng[1])) if rng[1] is not None else 'open-ended'}"
            else:
                ctext = "not stated"
            extras = [x for x in ((("recurring" if cost.get("recurring") else "one-off") if "recurring" in cost else None),
                                  str(cost.get("basis")).replace("_", " ") if cost.get("basis") else None) if x]
            if extras:
                ctext += f" ({'; '.join(extras)})"
        else:
            ctext = str(cost) if cost else "not stated"
        tier = r.get("priority_tier") or "optional"
        out.append({
            "order": i, "rule_id": r.get("rule_id"), "title": r.get("title") or r.get("rule_id"),
            "domain": r.get("domain"), "category": r.get("category"), "priority_tier": tier,
            "priority_label": {"high": "High priority", "optional": "Optional",
                               "low_confidence": "Low confidence"}.get(tier, str(tier)),
            "proposed_change": r.get("proposed_change"), "rationale": r.get("rationale"),
            "evidence_code": code, "evidence_label": label, "evidence_text": ev_text, "evidence_ids": ev_ids,
            "limitations": r.get("limitations"), "cost": ctext, "effort": r.get("effort") or "–",
            "maintenance": r.get("maintenance") or "–", "reversibility": r.get("reversibility") or "–",
            "risks": r.get("risks") or "–", "confidence": _label(r.get("confidence")),
            "steps": [str(s) for s in (r.get("steps") or r.get("implementation_steps") or [])],
            "observation_basis": [_obs_text(x) for x in (r.get("observation_basis") or [])],
            "caveats": [str(c) for c in (r.get("caveats") or []) if c],
            "section": r.get("section"),
            "related_reading": _article_titles(r.get("related_articles") or []),
        })
    out.sort(key=lambda x: (_TIER_ORDER.get(x["priority_tier"], 9), x["order"]))
    return out


def _guidance(result: dict) -> list[dict]:
    out = []
    for g in result.get("guidance") or []:
        if isinstance(g, dict):
            if g.get("visible") is False:
                continue
            out.append({"priority": g.get("priority"), "title": g.get("title"), "instruction": g.get("instruction"),
                        "rationale": g.get("rationale"), "kind": g.get("kind"),
                        "measured": g.get("measured"), "target": g.get("target"),
                        "confidence": _label(g.get("confidence")) if g.get("confidence") is not None else None,
                        "expected_benefit": g.get("expected_benefit"), "issue_ids": g.get("issue_ids") or []})
    out.sort(key=lambda g: (_num(g["priority"]) if _num(g["priority"]) is not None else 99))
    return out


def _reason_titles(reasons: list, sel: Optional[dict]) -> list[str]:
    """'occlusion.hair.forehead (reliable_detection, -0.80): Hair covers ...' -> 'Hair covering the face (forehead)'."""
    issues = {str(i.get("id")): i for i in (((sel or {}).get("quality") or {}).get("issues") or []) if isinstance(i, dict)}
    out = []
    for r in reasons or []:
        key = str(r).split(" (")[0].split(":")[0].strip()
        t = texts.issue_title(issues[key]) if key in issues else (texts.issue_title({"id": key, "type": key})
                                                                  if "." in key else first_sentence(str(r), 80))
        if t not in out:
            out.append(t)
    return out


def _regions(result: dict, rows: list[dict], sel: Optional[dict]) -> list[dict]:
    obs = {r.get("id"): r for r in (result.get("regions") or []) if isinstance(r, dict)}
    rr = (sel or {}).get("region_reliability") or {}
    ids = set(r["region"] for r in rows if r["region"]) | set(obs)
    order = [x for x in texts.REGION_ORDER if x in ids] + sorted(i for i in ids if i not in texts.REGION_ORDER)
    out = []
    for rid in order:
        rrows = [r for r in rows if r["region"] == rid]
        rrows.sort(key=lambda r: (r["value"] is None, _REL_ORDER.get(r["reliability"], 9)))
        o = obs.get(rid) or {}
        rel = rr.get(rid) if isinstance(rr.get(rid), dict) else None
        out.append({
            "id": rid, "name": o.get("name") or _region_name(rid),
            "reliability": {"label": (rel or {}).get("label") or o.get("reliability"),
                            "score": _num((rel or {}).get("score")), "reasons": (rel or {}).get("reasons") or [],
                            "limited_by": _reason_titles((rel or {}).get("reasons") or [], sel)},
            "observations": [{"text": x.get("text"), "evidence_class": x.get("evidence_class"),
                              "certainty": x.get("certainty"), "basis": x.get("basis_measurements") or []}
                             for x in (o.get("observations") or []) if isinstance(x, dict)],
            "summary": o.get("summary"), "rows": rrows,
            "n_measured": sum(1 for r in rrows if r["value"] is not None),
            "n_not_measurable": sum(1 for r in rrows if r["value"] is None),
        })
    return out


def _methodology(result: dict, privacy: Privacy, removed: list[str]) -> dict:
    prov = result.get("provenance") or {}
    diag = result.get("diagnostics") or {}
    stages = []
    seen = set()
    for s in diag.get("stages") or []:
        key = (s.get("stage"), s.get("status"))
        if key in seen:
            continue
        seen.add(key)
        stages.append({"stage": s.get("stage"), "status": s.get("status"), "error": s.get("error")})
    norm = [(n.get("method"), n.get("units")) for n in ((result.get("artifacts") or {}).get("normalized") or [])]
    opts = result.get("options") or {}
    versions = [("Engine", result.get("engine_version") or ENGINE_VERSION),
                ("Methodology", result.get("methodology_version") or "–"),
                ("Result schema", result.get("schema_version") or "–"),
                ("Report generator", f"aesthetica.report {REPORT_VERSION}")]
    regs = sorted((str(k), str(v)) for k, v in (prov.get("registry_versions") or {}).items())
    models = [{"id": m.get("id"), "version": m.get("version"), "file": m.get("file"),
               "sha256": (m.get("sha256") or "")} for m in (prov.get("models") or []) if isinstance(m, dict)]
    text = [
        "Faces are located and 478 landmarks are placed with the MediaPipe Face Landmarker; landmark uncertainty is "
        "estimated from repeated passes on perturbed copies of the image (test-time augmentation).",
        "Head pose, camera focal length and distance are estimated with a perspective camera model; perspective "
        "strength predicts how much close-range photography enlarges central features.",
        "Image quality (lighting, blur, compression, occlusion, expression) is assessed per region; each measurement "
        "is gated on the view, expression, occlusion and quality it needs and reported with SD, 95% interval, "
        "status and reliability. Missing measurements are reported as not measurable - never imputed.",
        "Measurement definitions, formulas, landmark constructions, photo requirements and published population "
        "norms come from the versioned registries listed below. Evidence classes: E1 measurable · E2 statistically "
        "supported association · E3 subjective preference · E4 community convention · E5 unsupported.",
    ]
    return {"text": text, "versions": versions, "registries": regs, "models": models, "stages": stages,
            "unavailable_stages": diag.get("unavailable_stages") or [],
            "options": [("Sex presentation (user-selected)", opts.get("sex_presentation") or "unspecified"),
                        ("Frameworks", ", ".join(map(str, opts.get("frameworks") or [])) or "none"),
                        ("Landmark passes (TTA)", str(opts.get("tta") if opts.get("tta") is not None else "–"))],
            "normalisation": norm,
            "canonical_model": prov.get("canonical_face_model")}


# ------------------------------------------------------------------------------------------------ photos
def _photo_figures(result, sel_inputs, analysis_dir, privacy, photos, rows_raw):
    if not privacy.include_photos:
        return [], "Photos were excluded from this export by the privacy settings."
    from . import annotate, images
    out = []
    missing = []
    for inp in sel_inputs[:MAX_PHOTO_INPUTS]:
        ph = images.load_photo(result, inp, analysis_dir, photos, privacy)
        if ph is None:
            missing.append(inp.get("input_id"))
            continue
        entry = {"input_id": inp.get("input_id"), "name": inp.get("source_name") or inp.get("input_id"),
                 "thumbnail": images.thumbnail(ph), "figures": [], "annotated_source": ph.kind}
        if ph.kind == "artifact":
            W = float(inp.get("width") or ph.img.width / ph.scale)
            H = float(inp.get("height") or ph.img.height / ph.scale)
            img, s = images.crop(ph, (0, 0, W, H), max_side=1100)
            entry["figures"].append({"key": "artifact", "title": "Landmark overlay (engine artefact)",
                                     "box": [0, 0, W, H], "image": img, "s": s, "contours": [], "irises": [],
                                     "items": []})
        elif privacy.include_landmarks:
            for f in annotate.build_figures(inp, rows_raw):
                img, s = images.crop(ph, tuple(f["box"]), max_side=1100 if f["key"] in ("overview", "proportions") else 800)
                f["image"], f["s"] = img, s
                entry["figures"].append(f)
        else:
            W = float(inp.get("width") or ph.img.width / ph.scale)
            H = float(inp.get("height") or ph.img.height / ph.scale)
            img, s = images.crop(ph, (0, 0, W, H), max_side=1100)
            entry["figures"].append({"key": "photo", "title": "Photo (landmarks excluded)", "box": [0, 0, W, H],
                                     "image": img, "s": s, "contours": [], "irises": [], "items": []})
        out.append(entry)
    note = None
    if missing:
        note = ("The original photo file for " + ", ".join(map(str, missing)) + " was not found in the analysis "
                "folder, so it could not be shown.")
    return out, note


# ------------------------------------------------------------------------------------------------ main
def build_model(result: dict, analysis_dir=None, privacy=None, photos: Optional[dict] = None,
                exported_at: Optional[str] = None) -> dict:
    privacy = Privacy.from_any(privacy)
    analysis_dir = Path(analysis_dir) if analysis_dir else None
    filt, removed = apply_privacy(result, privacy)
    opts = filt.get("options") or {}
    sex = opts.get("sex_presentation") or "unspecified"
    inputs = [i for i in (filt.get("inputs") or []) if isinstance(i, dict)]
    sel_inputs = _selected_inputs(inputs)
    sel = sel_inputs[0] if sel_inputs else None
    raw_ms = [m for m in (filt.get("measurements") or []) if isinstance(m, dict)]
    rows = [measurement_row(m, sex) for m in raw_ms]
    guidance = _guidance(filt)
    recs = _recommendations(filt)
    issues_by_input = []
    for idx, inp in enumerate(inputs):
        issues_by_input.append({"capture": _capture(inp, idx, privacy), "issues": _issue_rows(inp, guidance, rows)})
    sel_issues = next((x["issues"] for x in issues_by_input if sel and x["capture"]["input_id"] == sel.get("input_id")), [])
    overview = _overview(filt, rows, sel, recs, sel_issues)
    regions = _regions(filt, rows, sel)
    photo_entries, photo_note = _photo_figures(filt, sel_inputs, analysis_dir, privacy, photos, raw_ms)
    rows_by_id = {r["id"]: r for r in rows}

    a = filt.get("assessment") or {}
    interactions = [{"title": x.get("title"), "text": x.get("explanation"),
                     "regions": [_region_name(r) for r in x.get("regions") or []], "basis": x.get("basis") or []}
                    for x in (a.get("interactions") or []) if isinstance(x, dict)]
    # general capture advice when no personalised guidance exists
    general = []
    if not guidance:
        seen = set()
        for x in issues_by_input:
            for iss in x["issues"]:
                if iss["instruction_source"] == "general" and iss["instruction"] and iss["instruction"] not in seen:
                    if texts.SEVERITY_ORDER.get(iss["severity"], 9) <= 2:
                        seen.add(iss["instruction"])
                        general.append({"title": iss["title"], "instruction": iss["instruction"]})

    lim_this = [str(x) for x in (filt.get("limitations") or [])]
    lim_this += [str(x) for x in (a.get("limitations") or []) if str(x) not in lim_this]
    rec_c = filt.get("reconstruction") or {}
    lim_this += [f"3D: {c}" for c in (rec_c.get("caveats") or [])]

    # sources
    ids: list[str] = []

    def add(xs):
        for x in xs or []:
            if isinstance(x, str) and x not in ids:
                ids.append(x)
    for r in rows:
        if r["reference"]:
            add(r["reference"].get("source_ids"))
    for r in recs:
        add(r["evidence_ids"])
    for r in rows:
        if r["value"] is not None:
            add(r["registry_sources"])
    add(METHOD_SOURCE_IDS)
    resolved, unresolved = resolve_many(ids)

    status = filt.get("status") or "partial"
    st_title, st_text = texts.ANALYSIS_STATUS.get(status, (str(status), ""))
    unavailable = (filt.get("diagnostics") or {}).get("unavailable_stages") or []
    meta = {
        "analysis_id": filt.get("analysis_id") or "", "short_id": str(filt.get("analysis_id") or "")[:8],
        "created_at": filt.get("created_at"), "exported_at": exported_at or _iso_now(),
        "status": status, "status_title": st_title, "status_text": st_text,
        "unavailable_stages": unavailable, "sex_presentation": sex,
        "n_inputs": len(inputs), "n_selected": sum(1 for i in inputs if i.get("selected")),
        "preliminary": status != "complete" or (overview["quality_label"] in ("limited", "insufficient")),
    }
    return {
        "meta": meta, "privacy": privacy.to_dict(), "privacy_lines": privacy.describe(), "removed": removed,
        "overview": overview, "photos": photo_entries, "photo_note": photo_note,
        "captures": issues_by_input, "regions": regions, "rows_by_id": rows_by_id,
        "interactions": interactions, "interactions_available": bool(interactions),
        "guidance": guidance, "general_advice": general, "recommendations": recs,
        "limitations_this": lim_this, "limitations_general": list(texts.STANDARD_LIMITATIONS),
        "sources": resolved, "unresolved_sources": unresolved,
        "methodology": _methodology(filt, privacy, removed),
        "provenance": {
            "rows": [("Analysis id", filt.get("analysis_id") or "–"), ("Analysed", filt.get("created_at") or "–"),
                     ("Exported", meta["exported_at"]), ("Engine version", filt.get("engine_version") or "–"),
                     ("Report generator", f"aesthetica.report {REPORT_VERSION}")],
            "inputs": [(i.get("input_id"), i.get("source_name"), i.get("kind"),
                        f"{i.get('width')} × {i.get('height')}",
                        "selected" if i.get("selected") else ("analysed" if i.get("face_detected") else "not used"),
                        ((i.get("exif") or {}).get("file_sha256") if privacy.include_exif else None))
                       for i in inputs],
        },
        "filtered_result": filt,
    }
