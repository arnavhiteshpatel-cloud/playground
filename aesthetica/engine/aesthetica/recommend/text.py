"""Personalised rationale: fills registry rationale_template placeholders with the user's actual observations and
appends a 'Based on' sentence with the measured values and the number of supporting photos (REPORT §5.1)."""
from __future__ import annotations

import re

from .observe import Obs

BANNED = ("flaw", "defect", "fix your", "ugly", "abnormal", "deformit", "diagnos")


def _lv(level) -> str:
    return str(level).replace("_", " ") if level is not None else "unmeasured"


def basis_sentence(o: Obs) -> str:
    if o.source == "user":
        ans = o.basis[0].get("answer") if o.basis else o.level
        if isinstance(ans, list):
            ans = ", ".join(ans) or "none"
        return f"your answer for {o.key.split('.')[-1].replace('_', ' ')}: {_lv(ans)}"
    if o.source == "measurement" and o.basis:
        b = o.basis[0]
        name = (b.get("name") or b.get("measurement_id") or o.key).split(" (")[0]
        v, sd, unit = b.get("value"), b.get("sd"), b.get("unit") or ""
        prec = 3 if abs(v or 0) < 10 else 1
        txt = f"{name} {v:.{prec}f}"
        if sd:
            txt += f" ± {b.get('sd_incl_perspective_bias', sd):.{prec}f}"
        unit = "" if unit in ("ratio", "fraction") else (" " + unit.split(" ")[0])
        n = o.n_photos
        return (f"{txt}{unit} from {n} photo{'s' if n != 1 else ''} (reliability {b.get('reliability')}), "
                f"which reads as '{_lv(o.level)}' on this scale")
    n, N = o.n_photos, o.n_inputs
    vals = [b for b in o.basis if any(k for k in b if k not in ("input_id",))]
    det = ""
    if vals:
        b = vals[0]
        if "distance_m" in b:
            # A-09: without a trusted EXIF focal length geometry withholds the number (D-009); the bounds' geometric
            # mean used for the level probabilities must not be shown as "estimated 0.42 m".
            iv = b.get("interval95") or [None, None]
            if b.get("distance_numeric", True):
                det = f" (estimated {b['distance_m']:.2f} m)"
            elif all(isinstance(x, (int, float)) for x in iv):
                det = (f" (no lens data in the file, so only a range can be given: about {iv[0]:.1f}-{iv[1]:.1f} m)")
        elif "value" in b and isinstance(b["value"], (int, float)):
            det = f" ({b.get('metric', '').split('.')[-1].replace('_', ' ')} {b['value']:.2f})"
        elif b.get("issues"):
            det = f" (detected: {', '.join(b['issues'][:2])})"
    return f"{o.phrase}: '{_lv(o.level)}' in {n} of {N} photo{'s' if N != 1 else ''}{det}"


def personalise(rule: dict, ev: dict, obs: dict) -> tuple[str, list]:
    used = [x for x in ev["used"] if not x.get("any")]
    photo = [x for x in used if x.get("source") not in ("user", None)]
    primary_key = (photo or used or [{"key": "sex_presentation"}])[0]["key"]
    po = obs.get(primary_key)
    tpl = str(rule.get("rationale_template") or "")
    rep = {
        # {observation} names a PHOTO observation; for rules triggered only by answers it is left empty
        # (templates such as "You reported using sunscreen {key:user.sunscreen_use}{observation}." rely on that)
        "{observation}": (po.phrase if (po and photo) else ""),
        "{level}": _lv(po.level if po else None),
        "{photo_count}": str(max((obs[x["key"]].n_photos for x in photo if x["key"] in obs), default=0)),
    }
    for k, v in rep.items():
        tpl = tpl.replace(k, v)
    tpl = re.sub(r"\{key:([\w.]+)\}", lambda m: (_lv(obs[m.group(1)].level) if obs[m.group(1)].state in ("confident", "uncertain") else "unclear") if m.group(1) in obs and obs[m.group(1)].state != "unknown" else "unmeasured", tpl)
    tpl = re.sub(r"\b1 (quality-checked |of your |analysed |)photos\b", r"1 \1photo", tpl)
    tpl = re.sub(r"\bAcross 0 quality-checked photos?\b", "From your answers", tpl)
    bases = [basis_sentence(obs[x["key"]]) for x in used if x["key"] in obs and x["key"] != "sex_presentation"]
    if bases:
        tpl = tpl.rstrip() + " Based on: " + "; ".join(dict.fromkeys(bases)) + "."
    unc = [x["key"] for x in used if x["status"] == "uncertain"]
    if unc:
        tpl += (" This observation is uncertain in your current photos (" + ", ".join(unc) +
                "); confirm it with a photo taken following the capture guidance before acting on it.")
    return tpl, [b for b in bases]
