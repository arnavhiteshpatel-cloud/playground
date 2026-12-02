"""Font selection for PDF export (TrueType, embedded as subsets).

Preference: DejaVu Sans (broad Unicode coverage: Greek, math symbols) from matplotlib or the system, then macOS
Arial (Supplemental), then Bitstream Vera which ships with reportlab itself (always available). Characters the
chosen font cannot render are replaced by ASCII fallbacks (``sanitize``) so no tofu boxes appear.
"""
from __future__ import annotations

import importlib.util
import os
import threading
from pathlib import Path
from typing import Optional

_LOCK = threading.Lock()
_STATE: dict = {}

FAMILY = {"regular": "AesSans", "bold": "AesSans-Bold", "italic": "AesSans-Italic", "bolditalic": "AesSans-BoldItalic"}

_FALLBACK_CHARS = {
    "≈": "~", "≤": "<=", "≥": ">=", "≠": "!=", "−": "-", "–": "-", "—": "-", "×": "x", "·": "-", "•": "-",
    "‘": "'", "’": "'", "“": '"', "”": '"', "…": "...", "→": "->", "←": "<-", "Φ": "Phi", "φ": "phi",
    "σ": "sd", "Δ": "delta", "µ": "u", "²": "2", "³": "3", "±": "+/-", "°": " deg", " ": " ", " ": " ",
    "√": "sqrt", "∞": "inf", "≙": "=",
}


def _mpl_font_dir() -> Optional[Path]:
    try:
        spec = importlib.util.find_spec("matplotlib")
    except (ImportError, ValueError):
        return None
    if spec is None or not spec.origin:
        return None
    d = Path(spec.origin).parent / "mpl-data" / "fonts" / "ttf"
    return d if d.is_dir() else None


def _candidates() -> list[dict]:
    c = []
    env = os.environ.get("AESTHETICA_REPORT_FONT_DIR")
    names_dejavu = ("DejaVuSans.ttf", "DejaVuSans-Bold.ttf", "DejaVuSans-Oblique.ttf", "DejaVuSans-BoldOblique.ttf")
    dirs = [Path(env)] if env else []
    mpl = _mpl_font_dir()
    if mpl:
        dirs.append(mpl)
    dirs += [Path("/usr/share/fonts/truetype/dejavu"), Path("/usr/share/fonts/dejavu"),
             Path("/usr/share/fonts/TTF"), Path("/Library/Fonts"), Path.home() / "Library/Fonts"]
    for d in dirs:
        c.append({"name": "DejaVu Sans", "files": [d / n for n in names_dejavu]})
    sup = Path("/System/Library/Fonts/Supplemental")
    c.append({"name": "Arial", "files": [sup / "Arial.ttf", sup / "Arial Bold.ttf", sup / "Arial Italic.ttf",
                                         sup / "Arial Bold Italic.ttf"]})
    try:
        import reportlab
        rd = Path(reportlab.__file__).parent / "fonts"
        c.append({"name": "Bitstream Vera Sans", "files": [rd / "Vera.ttf", rd / "VeraBd.ttf", rd / "VeraIt.ttf",
                                                           rd / "VeraBI.ttf"]})
    except ImportError:
        pass
    return c


def setup() -> dict:
    """Register the font family once; returns {'name', 'regular', 'bold', 'italic', 'bolditalic', 'cmap'}."""
    with _LOCK:
        if "f" in _STATE:
            return _STATE["f"]
        from reportlab.lib.fonts import addMapping
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.ttfonts import TTFont
        chosen = None
        for cand in _candidates():
            if all(p.is_file() for p in cand["files"]):
                try:
                    fonts = [TTFont(FAMILY[k], str(p)) for k, p in zip(("regular", "bold", "italic", "bolditalic"),
                                                                        cand["files"])]
                except Exception:  # noqa: BLE001 - unreadable / unsupported font file
                    continue
                for f in fonts:
                    pdfmetrics.registerFont(f)
                pdfmetrics.registerFontFamily(FAMILY["regular"], normal=FAMILY["regular"], bold=FAMILY["bold"],
                                              italic=FAMILY["italic"], boldItalic=FAMILY["bolditalic"])
                addMapping(FAMILY["regular"], 0, 0, FAMILY["regular"])
                addMapping(FAMILY["regular"], 1, 0, FAMILY["bold"])
                addMapping(FAMILY["regular"], 0, 1, FAMILY["italic"])
                addMapping(FAMILY["regular"], 1, 1, FAMILY["bolditalic"])
                cmap = set(fonts[0].face.charToGlyph.keys()) & set(fonts[1].face.charToGlyph.keys())
                chosen = {"name": cand["name"], **FAMILY, "cmap": cmap}
                break
        if chosen is None:  # pragma: no cover - reportlab always ships Vera
            chosen = {"name": "Helvetica", "regular": "Helvetica", "bold": "Helvetica-Bold",
                      "italic": "Helvetica-Oblique", "bolditalic": "Helvetica-BoldOblique",
                      "cmap": set(range(32, 127)) | set(range(160, 256))}
        _STATE["f"] = chosen
        return chosen


def sanitize(text: str) -> str:
    """Replace characters the selected font cannot render."""
    if not text:
        return text
    cmap = setup()["cmap"]
    out = []
    for ch in text:
        if ord(ch) in cmap or ch in "\n\t":
            out.append(ch)
        else:
            out.append(_FALLBACK_CHARS.get(ch, "?"))
    return "".join(out)
