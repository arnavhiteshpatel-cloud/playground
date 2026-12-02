"""PDF export (reportlab platypus; vector text and graphics, photos embedded as metadata-free JPEG).

Layout: A4 or US Letter, 18 mm margins, one 12-column grid, a single sans family (see fonts.py), colour-coded
reliability / severity chips that always carry a text label (colour is never the only cue).
"""
from __future__ import annotations

import io
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4, LETTER
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas as rl_canvas
from reportlab.platypus import (BaseDocTemplate, CondPageBreak, Flowable, Frame, KeepInFrame, KeepTogether,
                                PageBreak, PageTemplate, Paragraph, Spacer, Table, TableStyle)

from . import fonts, images, texts
from .model import REPORT_VERSION, fmt

# ------------------------------------------------------------------------------------------------ palette
INK = colors.HexColor("#191919")
INK2 = colors.HexColor("#666666")
HAIR = colors.HexColor("#e7e7e7")
AXIS = colors.HexColor("#c2c2c2")
PLANE = colors.HexColor("#f6f7f9")
ACCENT = colors.HexColor("#1757ac")
SERIES = [colors.HexColor(h) for h in ("#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17",
                                       "#6a4ce2", "#ec4647")]
STATUS = {"good": colors.HexColor("#0aac23"), "warning": colors.HexColor("#fbb315"),
          "serious": colors.HexColor("#f18a59"), "critical": colors.HexColor("#dc3c3d"),
          "neutral": colors.HexColor("#9c9c9c"), "light": colors.HexColor("#e3e5e8")}
DARK_TEXT = colors.HexColor("#0b0b0b")
WHITE = colors.white
REL_CHIP = {"high": ("good", WHITE), "moderate": ("warning", DARK_TEXT), "low": ("serious", DARK_TEXT),
            "unusable": ("critical", WHITE), "unavailable": ("light", DARK_TEXT), None: ("light", DARK_TEXT)}
SEV_CHIP = {"critical": ("critical", WHITE), "major": ("serious", DARK_TEXT), "moderate": ("warning", DARK_TEXT),
            "minor": ("light", DARK_TEXT), "info": ("light", DARK_TEXT)}
QUALITY_CHIP = {"good": "high", "usable_with_limitations": "moderate", "limited": "low", "insufficient": "unusable"}


def T(s) -> str:
    """Escape + font-sanitise plain text for Paragraph markup."""
    return escape(fonts.sanitize(str(s if s is not None else "")))


# ------------------------------------------------------------------------------------------------ styles
def _styles():
    f = fonts.setup()
    R, B, I = f["regular"], f["bold"], f["italic"]
    s = {
        "title": ParagraphStyle("title", fontName=B, fontSize=22, leading=26, textColor=INK, spaceAfter=2),
        "subtitle": ParagraphStyle("subtitle", fontName=R, fontSize=10, leading=13, textColor=INK2),
        "h1": ParagraphStyle("h1", fontName=B, fontSize=15, leading=19, textColor=INK, spaceBefore=4, spaceAfter=6),
        "h2": ParagraphStyle("h2", fontName=B, fontSize=11.5, leading=15, textColor=INK, spaceBefore=8, spaceAfter=4),
        "h3": ParagraphStyle("h3", fontName=B, fontSize=9.5, leading=12, textColor=INK, spaceBefore=6, spaceAfter=2),
        "body": ParagraphStyle("body", fontName=R, fontSize=9, leading=12.5, textColor=INK, spaceAfter=4),
        "small": ParagraphStyle("small", fontName=R, fontSize=7.6, leading=10, textColor=INK),
        "small2": ParagraphStyle("small2", fontName=R, fontSize=7.2, leading=9.4, textColor=INK2),
        "smallb": ParagraphStyle("smallb", fontName=B, fontSize=7.8, leading=10, textColor=INK),
        "cell": ParagraphStyle("cell", fontName=R, fontSize=7.8, leading=10, textColor=INK),
        "hdr": ParagraphStyle("hdr", fontName=B, fontSize=7, leading=9, textColor=INK),
        "cellr": ParagraphStyle("cellr", fontName=R, fontSize=7.8, leading=10, textColor=INK, alignment=TA_RIGHT),
        "note": ParagraphStyle("note", fontName=I, fontSize=8.2, leading=11, textColor=INK2, spaceAfter=4),
        "bullet": ParagraphStyle("bullet", fontName=R, fontSize=9, leading=12.5, textColor=INK, leftIndent=10,
                                 bulletIndent=0, spaceAfter=2),
        "big": ParagraphStyle("big", fontName=B, fontSize=30, leading=32, textColor=INK),
        "label": ParagraphStyle("label", fontName=B, fontSize=7, leading=9, textColor=INK2),
        "banner": ParagraphStyle("banner", fontName=R, fontSize=8.6, leading=11.5, textColor=INK),
    }
    return s


# ------------------------------------------------------------------------------------------------ flowables
class Chip(Flowable):
    def __init__(self, text: str, fill, ink, size: float = 6.8):
        super().__init__()
        self.text = fonts.sanitize(text)
        self.fill, self.ink, self.size = fill, ink, size
        self.font = fonts.setup()["bold"]
        from reportlab.pdfbase.pdfmetrics import stringWidth
        self.w = stringWidth(self.text, self.font, size) + 8
        self.h = size + 4.5

    def wrap(self, aw, ah):
        return self.w, self.h

    def draw(self):
        c = self.canv
        c.setFillColor(self.fill)
        c.setStrokeColor(self.fill)
        c.roundRect(0, 0, self.w, self.h, self.h / 2, stroke=0, fill=1)
        c.setFillColor(self.ink)
        c.setFont(self.font, self.size)
        c.drawCentredString(self.w / 2, 2.6, self.text)


def rel_chip(label) -> Chip:
    key = label if label in REL_CHIP else None
    fill, ink = REL_CHIP[key]
    return Chip(texts.RELIABILITY_LABELS.get(label, str(label or "Unknown").capitalize()), STATUS[fill], ink)


def sev_chip(sev) -> Chip:
    fill, ink = SEV_CHIP.get(sev, ("light", DARK_TEXT))
    return Chip(str(sev or "info").capitalize(), STATUS[fill], ink)


class ChipRow(Flowable):
    """Chips and at most one Paragraph side by side (the paragraph takes the remaining width)."""

    def __init__(self, items, gap=3):
        super().__init__()
        self.items, self.gap = [i for i in items if i is not None], gap
        self._sizes = []

    def wrap(self, aw, ah):
        fixed = [(i, i.wrap(aw, ah)) for i in self.items if not isinstance(i, Paragraph)]
        used = sum(w for _, (w, _) in fixed) + self.gap * max(0, len(self.items) - 1)
        rest = max(20.0, aw - used)
        self._sizes = []
        for i in self.items:
            self._sizes.append(i.wrap(rest, ah) if isinstance(i, Paragraph) else i.wrap(aw, ah))
        self.w = min(aw, sum(w for w, _ in self._sizes) + self.gap * max(0, len(self.items) - 1))
        self.h = max([h for _, h in self._sizes] or [0])
        return self.w, self.h

    def draw(self):
        lead = max([i.style.leading for i in self.items if isinstance(i, Paragraph)] or [0])
        x = 0
        for i, (w, h) in zip(self.items, self._sizes):
            if isinstance(i, Paragraph):
                y = self.h - h
            else:
                y = self.h - h - max(0.0, (lead - h) / 2) if lead else (self.h - h) / 2
            i.drawOn(self.canv, x, y)
            x += w + self.gap


class RangeChart(Flowable):
    """Value dot + 95% interval bar against reference bands (published population means) or a precision scale."""

    def __init__(self, chart: dict, width: float, height: float = 9.5 * mm):
        super().__init__()
        self.c, self.width, self.height = chart, width, height

    def wrap(self, aw, ah):
        return self.width, self.height

    def draw(self):
        ch, c = self.c, self.canv
        lo, hi = ch["lo"], ch["hi"]
        W = self.width
        y = self.height * 0.58

        def X(v):
            return (v - lo) / (hi - lo) * W if hi > lo else W / 2
        if ch["kind"] == "reference":
            for b in ch["bands"]:
                c.setFillColor(AXIS if b.get("strong") else HAIR)
                x0, x1 = X(b["lo"]), X(b["hi"])
                c.rect(x0, y - 3.2, max(x1 - x0, 1.2), 6.4, stroke=0, fill=1)
            c.setStrokeColor(INK2)
            c.setLineWidth(0.8)
            for t in ch["ticks"]:
                c.line(X(t), y - 3.6, X(t), y + 3.6)
        c.setStrokeColor(AXIS)
        c.setLineWidth(0.4)
        c.line(0, y, W, y)
        ci = ch.get("ci")
        if ci and ci[0] is not None and ci[1] is not None:
            c.setStrokeColor(SERIES[0])
            c.setLineWidth(1.8)
            c.setLineCap(1)
            c.line(X(ci[0]), y, X(ci[1]), y)
            c.setLineWidth(0.9)
            for v in ci:
                c.line(X(v), y - 2.2, X(v), y + 2.2)
        c.setFillColor(SERIES[0])
        c.setStrokeColor(WHITE)
        c.setLineWidth(0.8)
        c.circle(X(ch["value"]), y, 2.4, stroke=1, fill=1)
        f = fonts.setup()
        c.setFont(f["regular"], 5.4)
        c.setFillColor(INK2)
        if ch["kind"] == "reference":
            c.drawString(0, 0.6, fonts.sanitize(fmt(lo, ch["dec"])))
            c.drawRightString(W, 0.6, fonts.sanitize(fmt(hi, ch["dec"])))



class AnnotatedImage(Flowable):
    """Raster photo crop with vector overlays (feature contours, iris circles, numbered measurement lines)."""

    def __init__(self, fig: dict, width: float, show_contours: bool = True):
        super().__init__()
        self.fig, self.width = fig, width
        img = fig["image"]
        self.height = width * img.height / img.width
        self.jpeg = images.encode_jpeg(img)
        self.show_contours = show_contours

    def wrap(self, aw, ah):
        return self.width, self.height

    def draw(self):
        c, f = self.canv, self.fig
        bx0, by0, bx1, by1 = f["box"]
        k = self.width / (bx1 - bx0)  # analysis px -> pt

        def P(pt):
            return (pt[0] - bx0) * k, self.height - (pt[1] - by0) * k
        c.saveState()
        p = c.beginPath()
        p.roundRect(0, 0, self.width, self.height, 4)
        c.clipPath(p, stroke=0, fill=0)
        c.drawImage(ImageReader(io.BytesIO(self.jpeg)), 0, 0, self.width, self.height)
        c.setLineJoin(1)
        c.setLineCap(1)
        if self.show_contours:
            c.setStrokeColor(WHITE)
            c.setStrokeAlpha(0.75)
            c.setLineWidth(0.6)
            for line in f.get("contours") or []:
                path = c.beginPath()
                x, y = P(line[0])
                path.moveTo(x, y)
                for q in line[1:]:
                    path.lineTo(*P(q))
                c.drawPath(path, stroke=1, fill=0)
            c.setStrokeColor(colors.HexColor("#00b894"))
            for cx, cy, r in f.get("irises") or []:
                x, y = P((cx, cy))
                c.circle(x, y, r * k, stroke=1, fill=0)
            c.setStrokeAlpha(1)
        for it in f.get("items") or []:
            col = SERIES[(it["n"] - 1) % len(SERIES)]
            for halo in (True, False):
                c.setStrokeColor(colors.Color(0, 0, 0, alpha=0.55) if halo else col)
                c.setLineWidth(2.6 if halo else 1.2)
                for line in it["polylines"]:
                    path = c.beginPath()
                    path.moveTo(*P(line[0]))
                    for q in line[1:]:
                        path.lineTo(*P(q))
                    c.drawPath(path, stroke=1, fill=0)
            for line in it["polylines"]:
                for q in line:
                    x, y = P(q)
                    c.setFillColor(WHITE)
                    c.setStrokeColor(colors.Color(0, 0, 0, alpha=0.7))
                    c.setLineWidth(0.5)
                    c.circle(x, y, 1.5, stroke=1, fill=1)
        fb = fonts.setup()["bold"]
        for it in f.get("items") or []:
            col = SERIES[(it["n"] - 1) % len(SERIES)]
            x, y = P(it["anchor"])
            x = min(max(x, 6), self.width - 6)
            y = min(max(y + 7, 6), self.height - 6)
            c.setFillColor(col)
            c.setStrokeColor(WHITE)
            c.setLineWidth(0.8)
            c.circle(x, y, 5, stroke=1, fill=1)
            c.setFillColor(DARK_TEXT if it["n"] in (3, 4, 5) else WHITE)
            c.setFont(fb, 6.6)
            c.drawCentredString(x, y - 2.3, str(it["n"]))
        c.restoreState()
        c.setStrokeColor(HAIR)
        c.setLineWidth(0.5)
        c.roundRect(0, 0, self.width, self.height, 4, stroke=1, fill=0)


class Thumb(Flowable):
    def __init__(self, img, width):
        super().__init__()
        self.jpeg = images.encode_jpeg(img)
        self.width = width
        self.height = width * img.height / img.width

    def wrap(self, aw, ah):
        return self.width, self.height

    def draw(self):
        c = self.canv
        c.saveState()
        p = c.beginPath()
        p.roundRect(0, 0, self.width, self.height, 3)
        c.clipPath(p, stroke=0, fill=0)
        c.drawImage(ImageReader(io.BytesIO(self.jpeg)), 0, 0, self.width, self.height)
        c.restoreState()


class Bars(Flowable):
    """Horizontal probability bars (tier probabilities)."""

    def __init__(self, items, width):
        super().__init__()
        self.items, self.width = items[:8], width
        self.height = 11 * len(self.items) + 2

    def wrap(self, aw, ah):
        return self.width, self.height

    def draw(self):
        c = self.canv
        f = fonts.setup()
        lw = self.width * 0.42
        bw = self.width - lw - 30
        for i, (lab, p) in enumerate(self.items):
            y = self.height - 11 * (i + 1)
            c.setFont(f["regular"], 7.6)
            c.setFillColor(INK)
            c.drawString(0, y + 2, fonts.sanitize(str(lab))[:40])
            c.setFillColor(HAIR)
            c.rect(lw, y + 1.5, bw, 6, stroke=0, fill=1)
            c.setFillColor(SERIES[0])
            c.rect(lw, y + 1.5, max(0.8, bw * max(0.0, min(1.0, p))), 6, stroke=0, fill=1)
            c.setFillColor(INK)
            c.drawRightString(self.width, y + 2, f"{p * 100:.0f}%")


class ScoreScale(Flowable):
    def __init__(self, score, interval, width, lo=1.0, hi=10.0):
        super().__init__()
        self.score, self.iv, self.width, self.height = score, interval, width, 16
        self.lo, self.hi = lo, hi

    def wrap(self, aw, ah):
        return self.width, self.height

    def draw(self):
        c, W, y = self.canv, self.width, 10

        def X(v):
            return (min(max(v, self.lo), self.hi) - self.lo) / (self.hi - self.lo) * W
        c.setStrokeColor(AXIS)
        c.setLineWidth(0.5)
        c.line(0, y, W, y)
        f = fonts.setup()
        c.setFont(f["regular"], 5.6)
        c.setFillColor(INK2)
        for t in range(int(self.lo), int(self.hi) + 1):
            c.line(X(t), y - 1.5, X(t), y + 1.5)
            c.drawCentredString(X(t), 0.5, str(t))
        if self.iv and self.iv[0] is not None and self.iv[1] is not None:
            c.setStrokeColor(SERIES[0])
            c.setLineWidth(3)
            c.setLineCap(1)
            c.line(X(self.iv[0]), y, X(self.iv[1]), y)
        c.setFillColor(SERIES[0])
        c.setStrokeColor(WHITE)
        c.circle(X(self.score), y, 3.2, stroke=1, fill=1)


# ------------------------------------------------------------------------------------------------ document
class _NumberedCanvas(rl_canvas.Canvas):
    """Two-pass page numbering ("page N of M")."""

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self._saved = []

    def showPage(self):
        self._saved.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        n = len(self._saved)
        for st in self._saved:
            self.__dict__.update(st)
            self._footer(n)
            super().showPage()
        super().save()

    def _footer(self, n):
        f = fonts.setup()
        w, h = self._pagesize
        self.setFont(f["regular"], 7)
        self.setFillColor(INK2)
        self.drawRightString(w - 18 * mm, 10 * mm, f"Page {self._pageNumber} of {n}")
        self.drawString(18 * mm, 10 * mm, fonts.sanitize("Generated locally by Aesthetica · not a medical document"))


def _on_page(meta):
    def draw(c, doc):
        if doc.page == 1:
            return
        f = fonts.setup()
        w, h = doc.pagesize
        c.saveState()
        c.setStrokeColor(HAIR)
        c.setLineWidth(0.5)
        c.line(18 * mm, h - 13 * mm, w - 18 * mm, h - 13 * mm)
        c.setFont(f["bold"], 7.5)
        c.setFillColor(INK)
        c.drawString(18 * mm, h - 11.5 * mm, "Aesthetica")
        c.setFont(f["regular"], 7.5)
        c.setFillColor(INK2)
        from reportlab.pdfbase.pdfmetrics import stringWidth
        c.drawString(18 * mm + stringWidth("Aesthetica", f["bold"], 7.5) + 6, h - 11.5 * mm, "Facial analysis report")
        c.drawRightString(w - 18 * mm, h - 11.5 * mm, fonts.sanitize(f"Analysis {meta['short_id']} · {meta['status_title']}"))
        c.restoreState()
    return draw


def _grid_table(data, col_widths, style_extra=None, header=True, zebra=False):
    t = Table(data, colWidths=col_widths, repeatRows=1 if header else 0, hAlign="LEFT")
    st = [("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 3),
          ("RIGHTPADDING", (0, 0), (-1, -1), 3), ("TOPPADDING", (0, 0), (-1, -1), 2.5),
          ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5), ("LINEBELOW", (0, 0), (-1, -1), 0.35, HAIR)]
    if header:
        st += [("LINEBELOW", (0, 0), (-1, 0), 0.8, AXIS), ("BACKGROUND", (0, 0), (-1, 0), PLANE)]
    if zebra:
        for r in range(1 if header else 0, len(data)):
            if r % 2 == 0:
                st.append(("BACKGROUND", (0, r), (-1, r), colors.HexColor("#fbfbfc")))
    t.setStyle(TableStyle(st + (style_extra or [])))
    return t


def _kv_table(rows, S, widths):
    data = [[Paragraph(T(k), S["small2"]), Paragraph(T(v), S["cell"])] for k, v in rows]
    return _grid_table(data, widths, header=False)


def _panel(flowables, width, bg=PLANE, pad=7):
    t = Table([[flowables]], colWidths=[width], hAlign="LEFT")
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), bg), ("LEFTPADDING", (0, 0), (-1, -1), pad),
                           ("RIGHTPADDING", (0, 0), (-1, -1), pad), ("TOPPADDING", (0, 0), (-1, -1), pad),
                           ("BOTTOMPADDING", (0, 0), (-1, -1), pad), ("ROUNDEDCORNERS", [4, 4, 4, 4])]))
    return t


def _not_available(S, text):
    return Paragraph(T(text), S["note"])


# ------------------------------------------------------------------------------------------------ sections
def _cover(M, S, CW):
    meta, ov = M["meta"], M["overview"]
    out = [Paragraph("Facial analysis report", S["title"]),
           Paragraph(T(f"Analysis {meta['analysis_id']} · analysed {meta['created_at'] or '–'} · "
                       f"exported {meta['exported_at']}"), S["subtitle"]), Spacer(1, 8)]
    # status banner
    banner_col = STATUS["good"] if meta["status"] == "complete" else STATUS["warning"]
    btxt = f"<b>{T(meta['status_title'])}.</b> {T(meta['status_text'])}"
    if meta["unavailable_stages"]:
        btxt += " " + T("Not available in this engine build: " + ", ".join(meta["unavailable_stages"]) + ".")
    if meta["preliminary"]:
        btxt = "<b>Preliminary.</b> " + btxt
    bt = Table([[Paragraph(btxt, S["banner"])]], colWidths=[CW])
    bt.setStyle(TableStyle([("LINEBEFORE", (0, 0), (0, 0), 3, banner_col), ("BACKGROUND", (0, 0), (-1, -1), PLANE),
                            ("LEFTPADDING", (0, 0), (-1, -1), 8), ("TOPPADDING", (0, 0), (-1, -1), 6),
                            ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))
    out += [bt, Spacer(1, 10)]

    # score panel (left) + reliability (right)
    lw, rw = CW * 0.48, CW * 0.52 - 8
    sc = ov["score"]
    left = [Paragraph("OVERALL ESTIMATE", S["label"]), Spacer(1, 3)]
    if sc["state"] == "score":
        iv = sc.get("interval") or [None, None]
        left.append(Paragraph(T(fmt(sc["score"], 1)), S["big"]))
        if iv and iv[0] is not None:
            left.append(Paragraph(T(f"Interval {fmt(iv[0], 1)} to {fmt(iv[1], 1)}"
                                    + (f" · confidence: {sc['confidence']}" if sc.get("confidence") else "")
                                    + (f" · scale: {sc['scale_id']}" if sc.get("scale_id") else "")), S["small"]))
            if sc.get("scale_id") and "10" in str(sc["scale_id"]):
                left += [Spacer(1, 4), ScoreScale(sc["score"], iv, lw - 16)]
    else:
        left.append(Paragraph("Score withheld", ParagraphStyle("w", parent=S["h1"], textColor=INK2, spaceBefore=0)))
        left.append(Paragraph(T(sc["reason"]), S["small"]))
        left.append(Spacer(1, 3))
        left.append(Paragraph(T("No number is shown rather than a guess. Measurements below are still reported with "
                                "their uncertainty and reliability."), S["small2"]))
    if ov["frameworks"]:
        for fw in ov["frameworks"]:
            left += [Spacer(1, 6), Paragraph(T(f"{fw['name']}: {fw['tier'] or 'tier withheld'}"
                                               + (f" ({fmt(fw['score'], 1)})" if fw["score"] is not None else "")),
                                             S["smallb"])]
            if fw["probabilities"]:
                left.append(Bars(fw["probabilities"], lw - 16))
            if fw.get("notes"):
                left.append(Paragraph(T(fw["notes"]), S["small2"]))
    right = [Paragraph("RELIABILITY OF THIS ANALYSIS", S["label"]), Spacer(1, 3)]
    ql = ov.get("quality_label")
    right.append(ChipRow([rel_chip(QUALITY_CHIP.get(ql, "unavailable")),
                          Paragraph(T(f"Overall input quality: {str(ql or 'not assessed').replace('_', ' ')}"),
                                    S["small"])]))
    right.append(Spacer(1, 2))
    cn = ov["counts"]
    right.append(Paragraph(T(f"{cn['measured']} measured · {cn['estimated']} estimated · {cn['not_measurable']} not "
                             f"measurable. Reliability: {cn['by_reliability']['high']} high, "
                             f"{cn['by_reliability']['moderate']} moderate, {cn['by_reliability']['low']} low."),
                           S["small"]))
    if ov["region_reliability"]:
        right.append(Spacer(1, 4))
        cells, row = [], []
        for rr in ov["region_reliability"]:
            row.append(ChipRow([rel_chip(rr["label"]), Paragraph(T(rr["name"]), S["small"])], gap=3))
            if len(row) == 2:
                cells.append(row)
                row = []
        if row:
            cells.append(row + [""])
        rt = Table(cells, colWidths=[(rw - 14) / 2] * 2, hAlign="LEFT")
        rt.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 1.2),
                                ("BOTTOMPADDING", (0, 0), (-1, -1), 1.2)]))
        right.append(rt)
    top = Table([[_panel(left, lw), _panel(right, rw)]], colWidths=[lw + 8, rw], hAlign="LEFT")
    top.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                             ("RIGHTPADDING", (0, 0), (-1, -1), 0)]))
    out += [top, Spacer(1, 8)]

    out.append(Paragraph("Reference framework", S["h3"]))
    for line in ov["reference_statement"]:
        out.append(Paragraph(T(line), S["small"]))
    out.append(Spacer(1, 4))

    half = (CW - 10) / 2
    st = [Paragraph("Strengths", S["h3"])]
    if ov["strengths"]:
        for s in ov["strengths"]:
            st.append(Paragraph(f"<b>{T(s['title'])}</b> {T(s.get('text') or '')}", S["small"]))
    else:
        st.append(_not_available(S, "Not available: strengths are produced by the methodology (aesthetics) module, "
                                    "which did not run in this engine build."))
    im = [Paragraph("Top improvements", S["h3"])]
    if ov["improvements"]:
        for s in ov["improvements"]:
            im.append(Paragraph(f"<b>{T(s['title'])}</b> {T(s.get('text') or '')}"
                                + (f" <font color='#666666'>[{T(s['tag'])}]</font>" if s.get("tag") else ""), S["small"]))
    else:
        im.append(_not_available(S, "Not available: no recommendations were produced (recommendation module "
                                    "unavailable or nothing applicable)."))
    two = Table([[st, im]], colWidths=[half + 10, half], hAlign="LEFT")
    two.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0)]))
    out.append(two)

    if ov["top_issues"]:
        out.append(Paragraph("Main photo issues", S["h3"]))
        for iss in ov["top_issues"]:
            out.append(ChipRow([sev_chip(iss["severity"]), Paragraph(T(iss["title"]) + " <font color='#666666'>– "
                                                                     + T(iss["impact_short"]) + "</font>",
                                                                     ParagraphStyle("x", parent=S["small"]))]))
    priv = Paragraph(T(texts.PRIVACY_STATEMENT + " " + " ".join(M["privacy_lines"])), S["small2"])
    if M["photos"]:
        thumbs = [Thumb(p["thumbnail"], 20 * mm) for p in M["photos"][:4]]
        tw = 22 * mm * len(thumbs)
        t = Table([thumbs + [priv]], colWidths=[22 * mm] * len(thumbs) + [CW - tw], hAlign="LEFT")
        t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "BOTTOM"), ("LEFTPADDING", (0, 0), (-1, -1), 0)]))
        out += [Spacer(1, 6), t]
    else:
        out += [Spacer(1, 6), priv]
    return out


def _legend_rows(fig, M, S, width):
    data = []
    for it in fig["items"]:
        r = M["rows_by_id"].get(it["measurement_id"])
        if not r:
            continue
        col = SERIES[(it["n"] - 1) % len(SERIES)]
        data.append([Chip(str(it["n"]), col, DARK_TEXT if it["n"] in (3, 4, 5) else WHITE),
                     Paragraph(T(r["name"]), S["small"]),
                     Paragraph(T(r["vsd_text"]), S["cellr"]), rel_chip(r["reliability"])])
    if not data:
        return None
    t = Table(data, colWidths=[16, width - 16 - 72 - 46, 72, 46], hAlign="LEFT")
    t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LEFTPADDING", (0, 0), (-1, -1), 1),
                           ("RIGHTPADDING", (0, 0), (-1, -1), 2), ("TOPPADDING", (0, 0), (-1, -1), 1),
                           ("BOTTOMPADDING", (0, 0), (-1, -1), 1), ("LINEBELOW", (0, 0), (-1, -1), 0.3, HAIR)]))
    return t


def _photos(M, S, CW):
    out = [Paragraph("Photos, landmarks & measurement overlays", S["h1"])]
    if not M["privacy"]["include_photos"]:
        out.append(_not_available(S, "Photos were excluded from this export by the privacy settings, so no face "
                                     "imagery (photos, crops or overlays) is included."))
        return out
    if not M["photos"]:
        out.append(_not_available(S, M.get("photo_note") or "No photo with a detected face is available."))
        return out
    if M.get("photo_note"):
        out.append(Paragraph(T(M["photo_note"]), S["note"]))
    out.append(Paragraph(T("Lines show how each numbered measurement is constructed from landmarks on your photo "
                           "(white: feature contours; numbered colours: measurements). Values are the engine's "
                           "reported values; see the regional tables for uncertainty and status."), S["small2"]))
    for p in M["photos"]:
        out.append(Paragraph(T(f"{p['input_id']} · {p['name']}"), S["h2"]))
        colw = (CW - 10) / 2
        cells = []
        for f in p["figures"]:
            single = f["key"] in ("artifact", "photo")
            block = [Paragraph(T(f["title"]), S["h3"]),
                     AnnotatedImage(f, colw * (0.92 if f["key"] in ("overview", "proportions") else 1.0),
                                    show_contours=not single)]
            lg = _legend_rows(f, M, S, colw)
            if lg is not None:
                block += [Spacer(1, 3), lg]
            cells.append(block)
        for i in range(0, len(cells), 2):
            r = cells[i:i + 2]
            if len(r) == 1:
                r.append("")
            t = Table([r], colWidths=[colw + 10, colw], hAlign="LEFT")
            t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                                   ("BOTTOMPADDING", (0, 0), (-1, -1), 8)]))
            out.append(t)
    return out


def _quality(M, S, CW):
    out = [Paragraph("Input quality & capture conditions", S["h1"])]
    if not M["captures"]:
        out.append(_not_available(S, "No inputs were analysed."))
    for cap in M["captures"]:
        c = cap["capture"]
        head = f"{c['label']}" + (" · selected for measurement" if c["selected"] else "")
        out.append(Paragraph(T(head), S["h2"]))
        if c.get("error"):
            out.append(Paragraph(T(f"Not analysed: {c['error']}"), S["note"]))
        if c["reasons"]:
            out.append(Paragraph(T("; ".join(c["reasons"])), S["note"]))
        if c["face_detected"]:
            out.append(_kv_table(c["rows"], S, [CW * 0.32, CW * 0.68]))
        iss = cap["issues"]
        if not iss:
            out.append(Paragraph(T("No quality issues were reported for this input."
                                   if c["face_detected"] else ""), S["small2"]))
            continue
        out.append(Spacer(1, 4))
        hdr = [Paragraph("<b>Issue</b>", S["cell"]), Paragraph("<b>Evidence & affected</b>", S["cell"]),
               Paragraph("<b>Correction & remaining uncertainty</b>", S["cell"]),
               Paragraph("<b>Impact & what to do</b>", S["cell"])]
        data = [hdr]
        for x in iss:
            c1 = [Paragraph(f"<b>{T(x['title'])}</b>", S["cell"]), Spacer(1, 2),
                  ChipRow([sev_chip(x["severity"])]), Spacer(1, 1), Paragraph(T(x["detection"]), S["small2"]),
                  Paragraph(T(x["id"]), S["small2"])]
            aff = []
            if x["regions"]:
                aff.append("Regions: " + ", ".join(x["regions"]))
            if x["measurements"]:
                aff.append("Measurement types: " + ", ".join(x["measurements"]) +
                           (f" ({x['n_affected']} reported values)" if x["n_affected"] else ""))
            c2 = [Paragraph(T("; ".join(x["evidence"]) or "–"), S["small"]), Spacer(1, 2),
                  Paragraph(T(" · ".join(aff)), S["small2"])]
            c3 = [Paragraph(T(x["correction"]), S["small"]), Paragraph(T(x["remaining"]), S["small2"])]
            instr = ""
            if x["instruction"]:
                instr = ("<b>Instruction:</b> " if x["instruction_source"] == "personalised" else "<b>General advice:</b> ") + T(x["instruction"])
            c4 = [Paragraph(T(x["impact"]), S["small"])] + ([Spacer(1, 2), Paragraph(instr, S["small"])] if instr else [])
            data.append([c1, c2, c3, c4])
        out.append(_grid_table(data, [CW * 0.2, CW * 0.27, CW * 0.23, CW * 0.30]))
    return out


def _guidance(M, S, CW):
    out = [Paragraph("Retake guidance", S["h1"])]
    if M["guidance"]:
        data = [[Paragraph("<b>#</b>", S["cell"]), Paragraph("<b>What to do</b>", S["cell"]),
                 Paragraph("<b>Why</b>", S["cell"]), Paragraph("<b>Expected benefit</b>", S["cell"])]]
        for i, g in enumerate(M["guidance"], 1):
            what = [Paragraph(f"<b>{T(g['title'])}</b>", S["cell"])]
            if g.get("measured"):
                what.append(Paragraph("<font color='#666666'>Measured:</font> " + T(g["measured"]), S["small"]))
            what.append(Paragraph(T(g["instruction"]), S["small"]))
            if g.get("target"):
                what.append(Paragraph("<font color='#666666'>Target:</font> " + T(g["target"]), S["small"]))
            data.append([Paragraph(str(i), S["cell"]), what,
                         Paragraph(T(g.get("rationale") or ""), S["small"]),
                         Paragraph(T(g.get("expected_benefit") or ""), S["small"])])
        out.append(_grid_table(data, [CW * 0.05, CW * 0.4, CW * 0.33, CW * 0.22]))
    else:
        out.append(_not_available(S, "Personalised retake guidance is not available in this engine build "
                                     "(guidance module unavailable)."))
        if M["general_advice"]:
            out.append(Paragraph(T("General capture advice for the issues detected in your photos:"), S["body"]))
            for g in M["general_advice"]:
                out.append(Paragraph(f"<b>{T(g['title'])}:</b> {T(g['instruction'])}", S["bullet"], bulletText="•"))
    return out


def _regions(M, S, CW):
    out = [Paragraph("Regional analysis", S["h1"])]
    if not M["regions"]:
        out.append(_not_available(S, "No measurements are available for this analysis."))
        return out
    if not any(r["observations"] for r in M["regions"]):
        out.append(Paragraph(T("Written regional interpretations are not available in this engine build "
                               "(methodology module unavailable); the tables report measurements only."), S["note"]))
    out.append(Paragraph(T("Value ± SD and the 95% interval include landmark scatter and modelled pose/scale "
                           "effects. Status: measured (direct), corrected (validated correction), estimated (scale "
                           "or geometry inferred; less reliable). Evidence: E-class of the measurement (E1 = directly "
                           "measurable) and, below it, of its attractiveness association (A; – = still under review). Chart: dot = value, blue "
                           "bar = 95% interval. " + texts.REFERENCE_NORMS_NOTE + " " + texts.PRECISION_CHART_NOTE),
                         S["small2"]))
    chart_w = CW * 0.23
    widths = [CW * 0.25, CW * 0.13, CW * 0.12, CW * 0.09, CW * 0.11, CW * 0.07, chart_w]
    for reg in M["regions"]:
        head = ChipRow([Paragraph(T(reg["name"]), ParagraphStyle("rh", parent=S["h2"], spaceBefore=0, spaceAfter=0)),
                        rel_chip(reg["reliability"]["label"]) if reg["reliability"]["label"] else None], gap=6)
        block = [CondPageBreak(40 * mm), Spacer(1, 6), head, Spacer(1, 2)]
        if reg["reliability"]["limited_by"]:
            block.append(Paragraph(T("Reliability limited by: " + "; ".join(reg["reliability"]["limited_by"][:4])),
                                   S["small2"]))
        if reg.get("summary"):
            block.append(Paragraph(T(reg["summary"]), S["small"]))
        for o in reg["observations"]:
            code = texts.evidence_label(o.get("evidence_class"))[0]
            block.append(Paragraph(f"• {T(o['text'])} <font color='#666666'>[{T(code)}"
                                   + (f", certainty {T(o['certainty'])}" if o.get("certainty") else "") + "]</font>",
                                   S["small"]))
        hdr = [Paragraph(f"<b>{T(h)}</b>", S["hdr"]) for h in
               ("Measurement", "Value ± SD", "95% interval", "Status", "Reliability", "Class", "vs reference")]
        data = [hdr]
        spans = []
        for r in reg["rows"]:
            sub = r["id"] + (f" · {r['unit_label']}" if r["unit_label"] and r["unit"] not in ("deg", "mm") else "") \
                + (" · community metric" if r["role"] == "community" else "")
            name = [Paragraph(T(r["name"]), S["cell"]), Paragraph(T(sub), S["small2"])]
            if r["value"] is None:
                data.append([name, Paragraph(T("Not measurable: " + (r["reason_short"] or "no reason given")), S["small2"]),
                             "", "", rel_chip("unavailable"), Paragraph(T(r["evidence"]["code"]), S["small2"]), ""])
                spans.append(("SPAN", (1, len(data) - 1), (3, len(data) - 1)))
                continue
            ev = [Paragraph(T(r["evidence"]["code"]), S["cell"]),
                  Paragraph(T("A: " + (r["evidence"]["assoc_code"] if r["evidence"]["assoc_code"] != "-" else "–")), S["small2"])]
            chart = RangeChart(r["chart"], chart_w - 8) if r.get("chart") else Paragraph("–", S["small2"])
            data.append([name, Paragraph(T(r["vsd_text"]), S["cell"]),
                         Paragraph(T(r["ci_text"]), S["cell"]), Paragraph(T(r["status_text"]), S["small"]),
                         rel_chip(r["reliability"]), ev, chart])
        t = _grid_table(data, widths, spans + [("VALIGN", (4, 1), (4, -1), "MIDDLE"),
                                               ("VALIGN", (6, 1), (6, -1), "MIDDLE")])
        out += block + [t]
        refs = [r for r in reg["rows"] if r.get("reference") and r["reference"]["kind"] == "registry_norms"]
        if refs:
            pops = sorted({p for r in refs for p in r["reference"].get("populations", [])})
            out.append(Paragraph(T("Reference groups: " + "; ".join(pops[:8]) + ("; …" if len(pops) > 8 else "")),
                                 S["small2"]))
    return out


def _interactions(M, S, CW):
    out = [Paragraph("Feature interactions", S["h2"])]
    if not M["interactions"]:
        out.append(_not_available(S, "Not available: interactions between features are assessed by the methodology "
                                     "module, which did not run in this engine build."))
        return out
    for x in M["interactions"]:
        out.append(Paragraph(f"<b>{T(x['title'])}</b> {T(x.get('text') or '')}"
                             + (f" <font color='#666666'>({T(', '.join(x['regions']))})</font>" if x["regions"] else ""),
                             S["body"]))
    return out


def _recommendations(M, S, CW):
    out = [Paragraph("Recommendations", S["h1"])]
    if not M["recommendations"]:
        out.append(_not_available(S, "Not available: no recommendations were produced (the recommendation module "
                                     "is unavailable in this engine build or no rule applied)."))
        return out
    out.append(Paragraph(T("Ordered by priority tier. Evidence classes: E1 measurable, E2 supported by studies, "
                           "E3 preference, E4 convention, E5 unsupported. No suggestion promises a change in how "
                           "attractive you are rated."), S["small2"]))
    for r in M["recommendations"]:
        tier_chip = Chip(r["priority_label"], STATUS["good"] if r["priority_tier"] == "high" else STATUS["light"],
                         WHITE if r["priority_tier"] == "high" else DARK_TEXT)
        head = ChipRow([tier_chip, Chip(f"{r['evidence_code']} {r['evidence_label']}".strip(), STATUS["light"], DARK_TEXT),
                        Paragraph(f"<b>{T(r['title'])}</b>", S["body"])], gap=4)
        facts = [("Cost", r["cost"]), ("Effort", r["effort"]), ("Maintenance", r["maintenance"]),
                 ("Reversibility", r["reversibility"]), ("Risks", r["risks"]), ("Confidence", r["confidence"])]
        ft = Table([[Paragraph(f"<font color='#666666'>{T(k)}</font><br/>{T(v)}", S["small"]) for k, v in facts[:3]],
                    [Paragraph(f"<font color='#666666'>{T(k)}</font><br/>{T(v)}", S["small"]) for k, v in facts[3:]]],
                   colWidths=[(CW - 16) / 3] * 3, hAlign="LEFT")
        ft.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0)]))
        body = [head, Spacer(1, 3)]
        if r.get("proposed_change"):
            body.append(Paragraph(T(r["proposed_change"]), S["small"]))
        if r.get("rationale"):
            body.append(Paragraph("<font color='#666666'>Why:</font> " + T(r["rationale"]), S["small"]))
        if r.get("evidence_text"):
            body.append(Paragraph("<font color='#666666'>Evidence:</font> " + T(r["evidence_text"])
                                  + (f" [{T(', '.join(r['evidence_ids']))}]" if r["evidence_ids"] else ""), S["small"]))
        body += [Spacer(1, 3), ft]
        if r.get("steps"):
            body.append(Paragraph("<font color='#666666'>Steps:</font> " + T(" · ".join(r["steps"][:5])), S["small"]))
        if r.get("observation_basis"):
            body.append(Paragraph("<font color='#666666'>Based on:</font> " + T("; ".join(r["observation_basis"][:4])),
                                  S["small2"]))
        if r.get("limitations"):
            body.append(Paragraph("<font color='#666666'>Limitations:</font> " + T(r["limitations"]), S["small2"]))
        for c in r.get("caveats") or []:
            body.append(Paragraph("<font color='#666666'>Caveat:</font> " + T(c), S["small2"]))
        if r.get("related_reading"):
            body.append(Paragraph("<font color='#666666'>Read more in the encyclopedia:</font> "
                                  + T("; ".join(r["related_reading"])), S["small2"]))
        out += [KeepTogether([_panel(body, CW, bg=colors.HexColor("#fafbfc"))]), Spacer(1, 6)]
    return out


def _limitations(M, S, CW):
    out = [Paragraph("Limitations", S["h1"]), Paragraph("This analysis", S["h3"])]
    if M["limitations_this"]:
        for l in M["limitations_this"]:
            out.append(Paragraph(T(l), S["bullet"], bulletText="•"))
    else:
        out.append(Paragraph(T("No analysis-specific limitations were recorded."), S["small2"]))
    out.append(Paragraph("Photographic analysis in general", S["h3"]))
    for l in M["limitations_general"]:
        out.append(Paragraph(T(l), S["bullet"], bulletText="•"))
    return out


def _methodology(M, S, CW):
    m = M["methodology"]
    out = [Paragraph("Methodology & model versions", S["h1"])]
    for p in m["text"]:
        out.append(Paragraph(T(p), S["body"]))
    out.append(Paragraph("Versions", S["h3"]))
    out.append(_kv_table(m["versions"] + m["options"], S, [CW * 0.32, CW * 0.68]))
    if m["models"]:
        out.append(Paragraph("Models", S["h3"]))
        data = [[Paragraph(f"<b>{h}</b>", S["cell"]) for h in ("Model", "Version", "SHA-256")]]
        for x in m["models"]:
            data.append([Paragraph(T(x["id"]), S["cell"]), Paragraph(T(x["version"]), S["small"]),
                         Paragraph(T(x["sha256"] or "–"), S["small2"])])
        out.append(_grid_table(data, [CW * 0.3, CW * 0.25, CW * 0.45]))
    if m["registries"]:
        out.append(Paragraph("Registries", S["h3"]))
        out.append(Paragraph(T(" · ".join(f"{k} {v}" for k, v in m["registries"])), S["small"]))
    if m["stages"]:
        out.append(Paragraph("Pipeline stages", S["h3"]))
        out.append(Paragraph(T(" · ".join(f"{s['stage']}: {s['status']}" for s in m["stages"])), S["small"]))
    if m["normalisation"]:
        out.append(Paragraph(T("Pose/perspective normalisation: " + "; ".join(f"{a} ({b})" for a, b in m["normalisation"])
                               + ". Values marked 'estimated' were not corrected with a validated method."), S["small"]))
    return out


def _sources(M, S, CW):
    out = [Paragraph("Sources", S["h1"])]
    if not M["sources"] and not M["unresolved_sources"]:
        out.append(_not_available(S, "No sources are referenced."))
    for s in M["sources"]:
        out.append(Paragraph(f"<b>{T(s['id'])}</b> {T(s['citation'])}", ParagraphStyle("src", parent=S["small"], spaceAfter=2)))
    if M["unresolved_sources"]:
        out.append(Paragraph(T("Unresolved source ids (not found in the project source lists): "
                               + ", ".join(M["unresolved_sources"])), S["note"]))
    return out


def _provenance(M, S, CW):
    p = M["provenance"]
    out = [Paragraph("Provenance & privacy", S["h1"]), _kv_table(p["rows"], S, [CW * 0.32, CW * 0.68]),
           Paragraph("Inputs", S["h3"])]
    data = [[Paragraph(f"<b>{h}</b>", S["cell"]) for h in ("Id", "Name", "Kind", "Size (px)", "Use", "File SHA-256")]]
    for row in p["inputs"]:
        data.append([Paragraph(T(x if x is not None else "–"), S["small"]) for x in row])
    out.append(_grid_table(data, [CW * 0.1, CW * 0.2, CW * 0.1, CW * 0.13, CW * 0.1, CW * 0.37]))
    out.append(Paragraph("Privacy settings of this export", S["h3"]))
    for l in M["privacy_lines"]:
        out.append(Paragraph(T(l), S["bullet"], bulletText="•"))
    out.append(Paragraph(T(texts.PRIVACY_STATEMENT), S["small2"]))
    return out


# ------------------------------------------------------------------------------------------------ entry point
def render_pdf(M: dict, out_path: str, page_size: str = "A4") -> str:
    fonts.setup()
    S = _styles()
    ps = LETTER if str(page_size).lower() in ("letter", "us_letter", "usletter") else A4
    W, H = ps
    margin = 18 * mm
    CW = W - 2 * margin
    doc = BaseDocTemplate(out_path, pagesize=ps, leftMargin=margin, rightMargin=margin, topMargin=18 * mm,
                          bottomMargin=17 * mm, title="Aesthetica facial analysis report", author="",
                          subject="Local facial analysis export", creator=f"aesthetica.report {REPORT_VERSION}",
                          producer="Aesthetica (reportlab)", keywords="")
    frame = Frame(margin, 17 * mm, CW, H - 35 * mm, id="body", leftPadding=0, rightPadding=0, topPadding=0,
                  bottomPadding=0)
    doc.addPageTemplates([PageTemplate(id="page", frames=[frame], onPage=_on_page(M["meta"]))])
    story = []
    # the overview always fits on page 1 (shrunk slightly in the rare case of very long content)
    story.append(KeepInFrame(CW, H - 36 * mm, _cover(M, S, CW), mode="shrink"))
    story += [PageBreak()] + _photos(M, S, CW)
    story += [PageBreak()] + _quality(M, S, CW)
    story += [Spacer(1, 10)] + _guidance(M, S, CW)
    story += [PageBreak()] + _regions(M, S, CW)
    story += [Spacer(1, 6)] + _interactions(M, S, CW)
    story += [PageBreak()] + _recommendations(M, S, CW)
    story += [Spacer(1, 8)] + _limitations(M, S, CW)
    story += [PageBreak()] + _methodology(M, S, CW)
    story += [Spacer(1, 8)] + _provenance(M, S, CW)
    story += [PageBreak()] + _sources(M, S, CW)
    doc.build(story, canvasmaker=_NumberedCanvas)
    return out_path
