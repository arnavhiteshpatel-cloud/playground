"""Single-file HTML export: inline CSS, inline SVG (charts and vector overlays), photos as data URIs.

No scripts, fonts, stylesheets or images are loaded from anywhere: the file renders offline and can be opened in
any browser or Quick Look. Content and wording match the PDF (both render the same report model).
"""
from __future__ import annotations

from html import escape

from . import images, texts
from .model import REPORT_VERSION, fmt

SERIES = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]
REL_CLASS = {"high": "good", "moderate": "warning", "low": "serious", "unusable": "critical"}
SEV_CLASS = {"critical": "critical", "major": "serious", "moderate": "warning"}
QUALITY_CHIP = {"good": "high", "usable_with_limitations": "moderate", "limited": "low", "insufficient": "unusable"}

CSS = """
:root{color-scheme:light;--ink:#191919;--ink2:#666;--hair:#e7e7e7;--axis:#c2c2c2;--plane:#f6f7f9;--accent:#1757ac;
--good:#0aac23;--warning:#fbb315;--serious:#f18a59;--critical:#dc3c3d;--neutral:#e3e5e8;--s1:#257de0}
*{box-sizing:border-box}
body{margin:0;background:#fff;color:var(--ink);font:14px/1.5 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}
main{max-width:980px;margin:0 auto;padding:32px 28px 64px}
h1{font-size:26px;margin:0 0 4px}h2{font-size:20px;margin:40px 0 12px;padding-top:12px;border-top:1px solid var(--hair)}
h3{font-size:15px;margin:22px 0 8px}h4{font-size:13px;margin:14px 0 6px}
.sub{color:var(--ink2);font-size:13px}.muted{color:var(--ink2)}.small{font-size:12px}.tiny{font-size:11px;color:var(--ink2)}
.banner{background:var(--plane);border-left:4px solid var(--warning);padding:10px 14px;margin:16px 0;border-radius:4px}
.banner.complete{border-left-color:var(--good)}
.grid2{display:grid;grid-template-columns:1fr 1fr;gap:16px}.grid3{display:grid;grid-template-columns:repeat(3,1fr);gap:12px}
@media (max-width:760px){.grid2,.grid3{grid-template-columns:1fr}}
.panel{background:var(--plane);border-radius:8px;padding:14px 16px}
.label{font-size:11px;font-weight:700;letter-spacing:.04em;color:var(--ink2);text-transform:uppercase;margin-bottom:6px}
.big{font-size:44px;font-weight:700;line-height:1.05}.withheld{font-size:24px;font-weight:700;color:var(--ink2)}
.chip{display:inline-block;border-radius:999px;padding:1px 8px;font-size:11px;font-weight:700;line-height:17px;
background:var(--neutral);color:#0b0b0b;white-space:nowrap;vertical-align:middle}
.chip.good{background:var(--good);color:#fff}.chip.warning{background:var(--warning)}.chip.serious{background:var(--serious)}
.chip.critical{background:var(--critical);color:#fff}.chip.n{color:#fff;min-width:20px;text-align:center;padding:1px 5px}
table{border-collapse:collapse;width:100%;font-size:12.5px;margin:6px 0 10px}
th{background:var(--plane);text-align:left;font-weight:600;border-bottom:1px solid var(--axis);padding:5px 6px}
td{border-bottom:1px solid var(--hair);padding:5px 6px;vertical-align:top}
td.num{font-variant-numeric:tabular-nums;white-space:nowrap}
.kv td:first-child{color:var(--ink2);width:34%}
.fig{margin:0 0 14px}.fig svg{width:100%;height:auto;border-radius:6px;display:block;background:#222}
.figs{display:grid;grid-template-columns:1fr 1fr;gap:18px}
.thumbs img{width:110px;height:auto;border-radius:4px;margin-right:8px}
.bar{height:8px;background:var(--hair);border-radius:4px;overflow:hidden}.bar>span{display:block;height:100%;background:var(--s1)}
.card{border:1px solid var(--hair);border-radius:8px;padding:12px 14px;margin:10px 0;break-inside:avoid}
.facts{display:grid;grid-template-columns:repeat(3,1fr);gap:6px 14px;margin-top:8px;font-size:12.5px}
.facts div span{display:block;color:var(--ink2);font-size:11px}
.note{color:var(--ink2);font-style:italic}
ul{padding-left:20px}li{margin:3px 0}
@media print{main{max-width:none;padding:0}h2{break-before:page;border-top:0}.card,.fig,tr{break-inside:avoid}
@page{size:A4;margin:16mm}}
"""


def E(s) -> str:
    return escape(str(s if s is not None else ""))


def chip(text, cls="") -> str:
    return f'<span class="chip {cls}">{E(text)}</span>'


def rel_chip(label) -> str:
    return chip(texts.RELIABILITY_LABELS.get(label, str(label or "Unknown").capitalize()), REL_CLASS.get(label, ""))


def sev_chip(sev) -> str:
    return chip(str(sev or "info").capitalize(), SEV_CLASS.get(sev, ""))


def range_svg(ch: dict, w: int = 170, h: int = 26) -> str:
    lo, hi = ch["lo"], ch["hi"]

    def X(v):
        return round((v - lo) / (hi - lo) * w, 2) if hi > lo else w / 2
    y = 11
    parts = [f'<svg width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-label="value with interval">']
    if ch["kind"] == "reference":
        for b in ch["bands"]:
            x0, x1 = X(b["lo"]), X(b["hi"])
            parts.append(f'<rect x="{x0}" y="{y - 4}" width="{max(x1 - x0, 1.5)}" height="8" '
                         f'fill="{"#c2c2c2" if b.get("strong") else "#e7e7e7"}"/>')
        for t in ch["ticks"]:
            parts.append(f'<line x1="{X(t)}" x2="{X(t)}" y1="{y - 5}" y2="{y + 5}" stroke="#666" stroke-width="1"/>')
    parts.append(f'<line x1="0" x2="{w}" y1="{y}" y2="{y}" stroke="#c2c2c2" stroke-width="0.6"/>')
    ci = ch.get("ci")
    if ci and ci[0] is not None and ci[1] is not None:
        parts.append(f'<line x1="{X(ci[0])}" x2="{X(ci[1])}" y1="{y}" y2="{y}" stroke="#257de0" stroke-width="2.6" '
                     f'stroke-linecap="round"/>')
    parts.append(f'<circle cx="{X(ch["value"])}" cy="{y}" r="4" fill="#257de0" stroke="#fff" stroke-width="1.2"/>')
    if ch["kind"] == "reference":
        parts.append(f'<text x="0" y="{h - 1}" font-size="8" fill="#666">{E(fmt(lo, ch["dec"]))}</text>'
                     f'<text x="{w}" y="{h - 1}" font-size="8" fill="#666" text-anchor="end">{E(fmt(hi, ch["dec"]))}</text>')
    parts.append("</svg>")
    return "".join(parts)


def figure_svg(fig: dict, contours: bool = True) -> str:
    img = fig["image"]
    w, h = img.width, img.height
    bx0, by0 = fig["box"][0], fig["box"][1]
    s = fig["s"]

    def P(p):
        return f"{(p[0] - bx0) * s:.1f},{(p[1] - by0) * s:.1f}"
    sw = max(w, h) / 420.0
    out = [f'<svg viewBox="0 0 {w} {h}" role="img" aria-label="{E(fig["title"])}">',
           f'<image href="{images.data_uri(img)}" x="0" y="0" width="{w}" height="{h}"/>']
    if contours:
        for line in fig.get("contours") or []:
            out.append(f'<polyline points="{" ".join(P(p) for p in line)}" fill="none" stroke="#fff" '
                       f'stroke-opacity="0.75" stroke-width="{sw * 0.8:.2f}" stroke-linejoin="round"/>')
        for cx, cy, r in fig.get("irises") or []:
            out.append(f'<circle cx="{(cx - bx0) * s:.1f}" cy="{(cy - by0) * s:.1f}" r="{r * s:.1f}" fill="none" '
                       f'stroke="#00b894" stroke-width="{sw * 0.8:.2f}"/>')
    for it in fig.get("items") or []:
        col = SERIES[(it["n"] - 1) % len(SERIES)]
        for line in it["polylines"]:
            pts = " ".join(P(p) for p in line)
            out.append(f'<polyline points="{pts}" fill="none" stroke="#000" stroke-opacity="0.55" '
                       f'stroke-width="{sw * 3.2:.2f}" stroke-linecap="round" stroke-linejoin="round"/>')
            out.append(f'<polyline points="{pts}" fill="none" stroke="{col}" stroke-width="{sw * 1.5:.2f}" '
                       f'stroke-linecap="round" stroke-linejoin="round"/>')
            for p in line:
                x, y = P(p).split(",")
                out.append(f'<circle cx="{x}" cy="{y}" r="{sw * 1.9:.2f}" fill="#fff" stroke="#000" '
                           f'stroke-opacity="0.7" stroke-width="{sw * 0.6:.2f}"/>')
    for it in fig.get("items") or []:
        col = SERIES[(it["n"] - 1) % len(SERIES)]
        ax, ay = (it["anchor"][0] - bx0) * s, (it["anchor"][1] - by0) * s + sw * 9
        r = sw * 6.5
        ax, ay = min(max(ax, r), w - r), min(max(ay, r), h - r)
        out.append(f'<circle cx="{ax:.1f}" cy="{ay:.1f}" r="{r:.1f}" fill="{col}" stroke="#fff" '
                   f'stroke-width="{sw:.2f}"/><text x="{ax:.1f}" y="{ay + r * 0.38:.1f}" font-size="{r * 1.15:.1f}" '
                   f'font-weight="700" text-anchor="middle" fill="{"#0b0b0b" if it["n"] in (3, 4, 5) else "#fff"}">'
                   f'{it["n"]}</text>')
    out.append("</svg>")
    return "".join(out)


def _na(text) -> str:
    return f'<p class="note">{E(text)}</p>'


def _cover(M) -> str:
    meta, ov = M["meta"], M["overview"]
    h = [f"<h1>Facial analysis report</h1><div class='sub'>Analysis {E(meta['analysis_id'])} · analysed "
         f"{E(meta['created_at'] or '–')} · exported {E(meta['exported_at'])}</div>"]
    btxt = f"<b>{E(meta['status_title'])}.</b> {E(meta['status_text'])}"
    if meta["unavailable_stages"]:
        btxt += " " + E("Not available in this engine build: " + ", ".join(meta["unavailable_stages"]) + ".")
    if meta["preliminary"]:
        btxt = "<b>Preliminary.</b> " + btxt
    h.append(f"<div class='banner {E(meta['status'])}'>{btxt}</div>")
    sc = ov["score"]
    left = ["<div class='label'>Overall estimate</div>"]
    if sc["state"] == "score":
        iv = sc.get("interval") or [None, None]
        left.append(f"<div class='big'>{E(fmt(sc['score'], 1))}</div>")
        if iv and iv[0] is not None:
            left.append(f"<div class='small'>Interval {E(fmt(iv[0], 1))} to {E(fmt(iv[1], 1))}"
                        + (f" · confidence: {E(sc['confidence'])}" if sc.get("confidence") else "")
                        + (f" · scale: {E(sc['scale_id'])}" if sc.get("scale_id") else "") + "</div>")
    else:
        left.append("<div class='withheld'>Score withheld</div>")
        left.append(f"<div class='small'>{E(sc['reason'])}</div>")
        left.append("<div class='tiny'>No number is shown rather than a guess. Measurements below are still reported "
                    "with their uncertainty and reliability.</div>")
    for fw in ov["frameworks"]:
        left.append(f"<h4>{E(fw['name'])}: {E(fw['tier'] or 'tier withheld')}"
                    + (f" ({E(fmt(fw['score'], 1))})" if fw["score"] is not None else "") + "</h4>")
        for lab, p in fw["probabilities"][:8]:
            left.append(f"<div class='small' style='display:grid;grid-template-columns:40% 1fr 40px;gap:8px;"
                        f"align-items:center'><span>{E(lab)}</span><div class='bar'><span style='width:"
                        f"{max(1, min(100, p * 100)):.0f}%'></span></div><span>{p * 100:.0f}%</span></div>")
        if fw.get("notes"):
            left.append(f"<div class='tiny'>{E(fw['notes'])}</div>")
    ql = ov.get("quality_label")
    cn = ov["counts"]
    right = ["<div class='label'>Reliability of this analysis</div>",
             f"<div>{rel_chip(QUALITY_CHIP.get(ql, 'unavailable'))} Overall input quality: "
             f"{E(str(ql or 'not assessed').replace('_', ' '))}</div>",
             f"<div class='small'>{cn['measured']} measured · {cn['estimated']} estimated · {cn['not_measurable']} not "
             f"measurable. Reliability: {cn['by_reliability']['high']} high, {cn['by_reliability']['moderate']} "
             f"moderate, {cn['by_reliability']['low']} low.</div>"]
    if ov["region_reliability"]:
        right.append("<div class='small' style='display:grid;grid-template-columns:1fr 1fr;gap:4px;margin-top:8px'>"
                     + "".join(f"<div>{rel_chip(r['label'])} {E(r['name'])}</div>" for r in ov["region_reliability"])
                     + "</div>")
    h.append(f"<div class='grid2'><div class='panel'>{''.join(left)}</div><div class='panel'>{''.join(right)}</div></div>")
    h.append("<h3>Reference framework</h3>" + "".join(f"<p class='small'>{E(x)}</p>" for x in ov["reference_statement"]))
    st = "".join(f"<li><b>{E(s['title'])}</b> {E(s.get('text') or '')}</li>" for s in ov["strengths"])
    st = f"<ul>{st}</ul>" if st else _na("Not available: strengths are produced by the methodology (aesthetics) "
                                         "module, which did not run in this engine build.")
    im = "".join(f"<li><b>{E(s['title'])}</b> {E(s.get('text') or '')}"
                 + (f" <span class='muted'>[{E(s['tag'])}]</span>" if s.get("tag") else "") + "</li>"
                 for s in ov["improvements"])
    im = f"<ul>{im}</ul>" if im else _na("Not available: no recommendations were produced (recommendation module "
                                         "unavailable or nothing applicable).")
    h.append(f"<div class='grid2'><div><h3>Strengths</h3>{st}</div><div><h3>Top improvements</h3>{im}</div></div>")
    if ov["top_issues"]:
        h.append("<h3>Main photo issues</h3><ul>" + "".join(
            f"<li>{sev_chip(i['severity'])} <b>{E(i['title'])}</b> <span class='muted'>– {E(i['impact'])}</span></li>"
            for i in ov["top_issues"]) + "</ul>")
    if M["photos"]:
        h.append("<div class='thumbs'>" + "".join(
            f"<img alt='{E(p['input_id'])}' src='{images.data_uri(p['thumbnail'])}'>" for p in M["photos"][:4]) + "</div>")
    h.append(f"<p class='tiny'>{E(texts.PRIVACY_STATEMENT)} {E(' '.join(M['privacy_lines']))}</p>")
    return "".join(h)


def _legend(fig, M) -> str:
    rows = []
    for it in fig["items"]:
        r = M["rows_by_id"].get(it["measurement_id"])
        if not r:
            continue
        col = SERIES[(it["n"] - 1) % len(SERIES)]
        rows.append(f"<tr><td><span class='chip n' style='background:{col};color:"
                    f"{'#0b0b0b' if it['n'] in (3, 4, 5) else '#fff'}'>{it['n']}</span></td><td>{E(r['name'])}</td>"
                    f"<td class='num'>{E(r['value_text'])} {E(r['sd_text'])}</td><td>{rel_chip(r['reliability'])}</td></tr>")
    return f"<table class='small'>{''.join(rows)}</table>" if rows else ""


def _photos(M) -> str:
    h = ["<h2>Photos, landmarks &amp; measurement overlays</h2>"]
    if not M["privacy"]["include_photos"]:
        return h[0] + _na("Photos were excluded from this export by the privacy settings, so no face imagery "
                          "(photos, crops or overlays) is included.")
    if not M["photos"]:
        return h[0] + _na(M.get("photo_note") or "No photo with a detected face is available.")
    if M.get("photo_note"):
        h.append(_na(M["photo_note"]))
    h.append("<p class='tiny'>Lines show how each numbered measurement is constructed from landmarks on your photo "
             "(white: feature contours; numbered colours: measurements). Values are the engine's reported values; "
             "see the regional tables for uncertainty and status.</p>")
    for p in M["photos"]:
        h.append(f"<h3>{E(p['input_id'])} · {E(p['name'])}</h3>")
        figs = p["figures"]
        ov = next((f for f in figs if f["key"] in ("overview", "artifact", "photo")), None)
        if ov is not None:
            h.append(f"<figure class='fig' style='max-width:520px'>{figure_svg(ov, ov['key'] == 'overview')}"
                     f"<figcaption class='tiny'>{E(ov['title'])}</figcaption></figure>")
        rest = [f for f in figs if f is not ov]
        if rest:
            h.append("<div class='figs'>" + "".join(
                f"<figure class='fig'><h4>{E(f['title'])}</h4>{figure_svg(f)}{_legend(f, M)}</figure>" for f in rest)
                + "</div>")
    return "".join(h)


def _quality(M) -> str:
    h = ["<h2>Input quality &amp; capture conditions</h2>"]
    for cap in M["captures"]:
        c = cap["capture"]
        h.append(f"<h3>{E(c['label'])}{' · selected for measurement' if c['selected'] else ''}</h3>")
        if c.get("error"):
            h.append(_na(f"Not analysed: {c['error']}"))
        if c["reasons"]:
            h.append(_na("; ".join(c["reasons"])))
        if c["face_detected"]:
            h.append("<table class='kv'>" + "".join(f"<tr><td>{E(k)}</td><td>{E(v)}</td></tr>" for k, v in c["rows"])
                     + "</table>")
        if not cap["issues"]:
            if c["face_detected"]:
                h.append("<p class='tiny'>No quality issues were reported for this input.</p>")
            continue
        rows = []
        for x in cap["issues"]:
            aff = []
            if x["regions"]:
                aff.append("Regions: " + ", ".join(x["regions"]))
            if x["measurements"]:
                aff.append("Measurement types: " + ", ".join(x["measurements"])
                           + (f" ({x['n_affected']} reported values)" if x["n_affected"] else ""))
            instr = ""
            if x["instruction"]:
                instr = ("<b>Instruction:</b> " if x["instruction_source"] == "personalised" else
                         "<b>General advice:</b> ") + E(x["instruction"])
            rows.append(f"<tr><td><b>{E(x['title'])}</b><br>{sev_chip(x['severity'])}<div class='tiny'>"
                        f"{E(x['detection'])}<br>{E(x['id'])}</div></td>"
                        f"<td class='small'>{E('; '.join(x['evidence']) or '–')}<div class='tiny'>{E(' · '.join(aff))}</div></td>"
                        f"<td class='small'>{E(x['correction'])}<div class='tiny'>{E(x['remaining'])}</div></td>"
                        f"<td class='small'>{E(x['impact'])}{('<br>' + instr) if instr else ''}</td></tr>")
        h.append("<table><thead><tr><th>Issue</th><th>Evidence &amp; affected</th><th>Correction &amp; remaining "
                 "uncertainty</th><th>Impact &amp; what to do</th></tr></thead><tbody>" + "".join(rows) + "</tbody></table>")
    return "".join(h)


def _guidance(M) -> str:
    h = ["<h3>Retake guidance</h3>"]
    if M["guidance"]:
        h.append("<table><thead><tr><th>#</th><th>What to do</th><th>Why</th><th>Expected benefit</th></tr></thead><tbody>"
                 + "".join(f"<tr><td>{i}</td><td><b>{E(g['title'])}</b>"
                           + (f"<div class='tiny'>Measured: {E(g['measured'])}</div>" if g.get("measured") else "")
                           + f"<div>{E(g['instruction'])}</div>"
                           + (f"<div class='tiny'>Target: {E(g['target'])}</div>" if g.get("target") else "") + "</td>"
                           f"<td class='small'>{E(g.get('rationale') or '')}</td><td class='small'>"
                           f"{E(g.get('expected_benefit') or '')}</td></tr>" for i, g in enumerate(M["guidance"], 1))
                 + "</tbody></table>")
    else:
        h.append(_na("Personalised retake guidance is not available in this engine build (guidance module unavailable)."))
        if M["general_advice"]:
            h.append("<p>General capture advice for the issues detected in your photos:</p><ul>"
                     + "".join(f"<li><b>{E(g['title'])}:</b> {E(g['instruction'])}</li>" for g in M["general_advice"])
                     + "</ul>")
    return "".join(h)


def _regions(M) -> str:
    h = ["<h2>Regional analysis</h2>"]
    if not M["regions"]:
        return h[0] + _na("No measurements are available for this analysis.")
    if not any(r["observations"] for r in M["regions"]):
        h.append(_na("Written regional interpretations are not available in this engine build (methodology module "
                     "unavailable); the tables report measurements only."))
    h.append("<p class='tiny'>Value ± SD and the 95% interval include landmark scatter and modelled pose/scale effects. "
             "Status: measured (direct), corrected (validated correction), estimated (scale or geometry inferred; less "
             "reliable). Evidence: E-class of the measurement (E1 = directly measurable) and of its attractiveness "
             f"association (A; – = still under review). Chart: dot = value, blue bar = 95% interval. "
             f"{E(texts.REFERENCE_NORMS_NOTE)} {E(texts.PRECISION_CHART_NOTE)}</p>")
    for reg in M["regions"]:
        h.append(f"<h3>{E(reg['name'])} {rel_chip(reg['reliability']['label']) if reg['reliability']['label'] else ''}</h3>")
        if reg["reliability"]["reasons"]:
            h.append("<div class='tiny'>Region reliability: " + E(" ".join(r.split(":")[0] for r in reg["reliability"]["reasons"][:3]))
                     + "</div>")
        if reg.get("summary"):
            h.append(f"<p class='small'>{E(reg['summary'])}</p>")
        if reg["observations"]:
            h.append("<ul>" + "".join(f"<li>{E(o['text'])} <span class='muted'>[{E(texts.evidence_label(o.get('evidence_class'))[0])}"
                                      + (f", certainty {E(o['certainty'])}" if o.get("certainty") else "") + "]</span></li>"
                                      for o in reg["observations"]) + "</ul>")
        rows = []
        for r in reg["rows"]:
            title = f" title='{E(r['definition'])}'" if r.get("definition") else ""
            name = (f"<td{title}>{E(r['name'])}<div class='tiny'>{E(r['id'])}"
                    + (" · community metric" if r["role"] == "community" else "") + "</div></td>")
            if r["value"] is None:
                rows.append(f"<tr>{name}<td colspan='3' class='tiny'>Not measurable: {E(r['reason_short'] or 'no reason given')}"
                            f"</td><td>{rel_chip('unavailable')}</td><td class='tiny'>{E(r['evidence']['code'])}</td><td></td></tr>")
                continue
            a = r["evidence"]["assoc_code"]
            rows.append(f"<tr>{name}<td class='num'>{E(r['value_text'])} {E(r['sd_text'])}</td>"
                        f"<td class='num'>{E(r['ci_text'])}</td><td class='small'>{E(r['status_text'])}</td>"
                        f"<td>{rel_chip(r['reliability'])}</td><td>{E(r['evidence']['code'])}<div class='tiny'>A: "
                        f"{E(a if a != '-' else '–')}</div></td>"
                        f"<td>{range_svg(r['chart']) if r.get('chart') else '–'}</td></tr>")
        h.append("<table><thead><tr><th>Measurement</th><th>Value ± SD</th><th>95% interval</th><th>Status</th>"
                 "<th>Reliability</th><th>Evidence</th><th>vs reference</th></tr></thead><tbody>" + "".join(rows)
                 + "</tbody></table>")
        refs = [r for r in reg["rows"] if r.get("reference") and r["reference"]["kind"] == "registry_norms"]
        if refs:
            pops = sorted({p for r in refs for p in r["reference"].get("populations", [])})
            h.append(f"<div class='tiny'>Reference groups: {E('; '.join(pops))}</div>")
    h.append("<h3>Feature interactions</h3>")
    if M["interactions"]:
        h.append("<ul>" + "".join(f"<li><b>{E(x['title'])}</b> {E(x.get('text') or '')}</li>" for x in M["interactions"])
                 + "</ul>")
    else:
        h.append(_na("Not available: interactions between features are assessed by the methodology module, which did "
                     "not run in this engine build."))
    return "".join(h)


def _recommendations(M) -> str:
    h = ["<h2>Recommendations</h2>"]
    if not M["recommendations"]:
        return h[0] + _na("Not available: no recommendations were produced (the recommendation module is unavailable "
                          "in this engine build or no rule applied).")
    h.append("<p class='tiny'>Ordered by priority tier. Evidence classes: E1 measurable, E2 supported by studies, E3 "
             "preference, E4 convention, E5 unsupported. No suggestion promises a change in how attractive you are rated.</p>")
    for r in M["recommendations"]:
        facts = [("Cost", r["cost"]), ("Effort", r["effort"]), ("Maintenance", r["maintenance"]),
                 ("Reversibility", r["reversibility"]), ("Risks", r["risks"]), ("Confidence", r["confidence"])]
        h.append("<div class='card'>"
                 f"{chip(r['priority_label'], 'good' if r['priority_tier'] == 'high' else '')} "
                 f"{chip((r['evidence_code'] + ' ' + r['evidence_label']).strip())} <b>{E(r['title'])}</b>"
                 + (f"<p class='small'>{E(r['proposed_change'])}</p>" if r.get("proposed_change") else "")
                 + (f"<p class='small'><span class='muted'>Why:</span> {E(r['rationale'])}</p>" if r.get("rationale") else "")
                 + (f"<p class='small'><span class='muted'>Evidence:</span> {E(r['evidence_text'])}"
                    + (f" [{E(', '.join(r['evidence_ids']))}]" if r["evidence_ids"] else "") + "</p>" if r.get("evidence_text") else "")
                 + "<div class='facts'>" + "".join(f"<div><span>{E(k)}</span>{E(v)}</div>" for k, v in facts) + "</div>"
                 + (("<ol class='small'>" + "".join(f"<li>{E(s)}</li>" for s in r["steps"]) + "</ol>") if r.get("steps") else "")
                 + (f"<p class='tiny'>Based on: {E('; '.join(r['observation_basis'][:4]))}</p>" if r.get("observation_basis") else "")
                 + (f"<p class='tiny'>Limitations: {E(r['limitations'])}</p>" if r.get("limitations") else "")
                 + "".join(f"<p class='tiny'>Caveat: {E(c)}</p>" for c in r.get("caveats") or [])
                 + (f"<p class='tiny'>Read more in the encyclopedia: {E('; '.join(r['related_reading']))}</p>"
                    if r.get("related_reading") else "")
                 + "</div>")
    return "".join(h)


def _tail(M) -> str:
    m, p = M["methodology"], M["provenance"]
    h = ["<h2>Limitations</h2><h3>This analysis</h3>"]
    h.append("<ul>" + "".join(f"<li>{E(x)}</li>" for x in M["limitations_this"]) + "</ul>" if M["limitations_this"]
             else "<p class='tiny'>No analysis-specific limitations were recorded.</p>")
    h.append("<h3>Photographic analysis in general</h3><ul>" + "".join(f"<li>{E(x)}</li>" for x in M["limitations_general"])
             + "</ul>")
    h.append("<h2>Methodology &amp; model versions</h2>" + "".join(f"<p>{E(x)}</p>" for x in m["text"]))
    h.append("<table class='kv'>" + "".join(f"<tr><td>{E(k)}</td><td>{E(v)}</td></tr>" for k, v in m["versions"] + m["options"])
             + "</table>")
    if m["models"]:
        h.append("<h3>Models</h3><table><thead><tr><th>Model</th><th>Version</th><th>SHA-256</th></tr></thead><tbody>"
                 + "".join(f"<tr><td>{E(x['id'])}</td><td>{E(x['version'])}</td><td class='tiny'>{E(x['sha256'] or '–')}</td></tr>"
                           for x in m["models"]) + "</tbody></table>")
    if m["registries"]:
        h.append("<h3>Registries</h3><p class='small'>" + E(" · ".join(f"{k} {v}" for k, v in m["registries"])) + "</p>")
    if m["stages"]:
        h.append("<h3>Pipeline stages</h3><p class='small'>" + E(" · ".join(f"{s['stage']}: {s['status']}" for s in m["stages"]))
                 + "</p>")
    h.append("<h2>Provenance &amp; privacy</h2><table class='kv'>"
             + "".join(f"<tr><td>{E(k)}</td><td>{E(v)}</td></tr>" for k, v in p["rows"]) + "</table>")
    h.append("<table><thead><tr><th>Id</th><th>Name</th><th>Kind</th><th>Size (px)</th><th>Use</th><th>File SHA-256</th>"
             "</tr></thead><tbody>" + "".join("<tr>" + "".join(f"<td class='small'>{E(x if x is not None else '–')}</td>"
                                                                   for x in row) + "</tr>" for row in p["inputs"])
             + "</tbody></table>")
    h.append("<ul>" + "".join(f"<li>{E(x)}</li>" for x in M["privacy_lines"]) + "</ul>"
             f"<p class='tiny'>{E(texts.PRIVACY_STATEMENT)}</p>")
    h.append("<h2>Sources</h2>")
    if M["sources"]:
        h.append("<ul class='small'>" + "".join(f"<li><b>{E(s['id'])}</b> {E(s['citation'])}</li>" for s in M["sources"])
                 + "</ul>")
    if M["unresolved_sources"]:
        h.append(_na("Unresolved source ids (not found in the project source lists): " + ", ".join(M["unresolved_sources"])))
    return "".join(h)


def render_html(M: dict, out_path: str) -> str:
    doc = ("<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'>"
           "<meta name='viewport' content='width=device-width,initial-scale=1'>"
           "<meta http-equiv='Content-Security-Policy' content=\"default-src 'none'; img-src data:; style-src 'unsafe-inline'\">"
           f"<meta name='generator' content='aesthetica.report {REPORT_VERSION}'>"
           f"<title>Aesthetica facial analysis report {E(M['meta']['short_id'])}</title><style>{CSS}</style></head><body><main>"
           + _cover(M) + _photos(M) + _quality(M) + _guidance(M) + _regions(M) + _recommendations(M) + _tail(M)
           + "</main></body></html>")
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(doc)
    return out_path
