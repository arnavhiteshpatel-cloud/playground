"""Report & export module (ARCHITECTURE §2 ``report/``, §5 RPC ``export``, §8 ``export_pdf``).

    export(analysis_dir, format="pdf"|"html"|"json", privacy={...}, output_path=None, page_size="A4", photos=None)
        -> str (path of the written file)          # JSON-RPC `export` (server calls aesthetica.report.export(**params))
    export_pdf(result, analysis_dir, privacy, output_path=None, page_size="A4", photos=None) -> str
    export_html(result, analysis_dir, privacy, output_path=None, photos=None) -> str
    export_json(result, analysis_dir, privacy, output_path=None) -> str

Privacy (all formats): ``include_photos`` (default true), ``include_exif`` (default false), ``include_landmarks``
(default true), ``include_source_names`` (default true). Unknown keys are rejected. See ``privacy.py``.
Exports are written to ``<analysis_dir>/exports/`` unless ``output_path`` is given; writes are atomic.
"""
from __future__ import annotations

import json
import logging
import os
import tempfile
from pathlib import Path
from typing import Optional

from .model import REPORT_VERSION, build_model
from .privacy import Privacy, PrivacyError

log = logging.getLogger("aesthetica.report")

FORMATS = ("pdf", "html", "json")
__all__ = ["export", "export_pdf", "export_html", "export_json", "build_model", "REPORT_VERSION", "FORMATS",
           "PrivacyError", "ExportError"]


class ExportError(ValueError):
    """Invalid export request (bad format, missing result, ...)."""


def _load_result(analysis_dir: Path) -> dict:
    p = analysis_dir / "result.json"
    if not p.is_file():
        raise ExportError(f"no result.json in analysis directory {analysis_dir}")
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except ValueError as e:
        raise ExportError(f"result.json is not valid JSON ({e})") from e


def _default_path(analysis_dir: Optional[Path], result: dict, ext: str) -> Path:
    # A-05: analysis_id comes from result.json; "/../../x" escaped <analysis_dir>/exports/. Keep [A-Za-z0-9-] only.
    short = "".join(ch for ch in str(result.get("analysis_id") or "") if ch.isascii() and (ch.isalnum() or ch == "-"))[:8]
    short = short or "analysis"
    base = (analysis_dir / "exports") if analysis_dir is not None else Path(tempfile.gettempdir())
    return base / f"aesthetica_report_{short}.{ext}"


def _atomic(out: Path, writer, analysis_dir: Optional[Path] = None) -> str:
    # adversarial audit v2 (V2-07): an export into <analysis>/exports/ must not re-create an analysis folder that the
    # user deleted while the export was rendering
    if analysis_dir is not None and analysis_dir in out.parents and not analysis_dir.is_dir():
        raise ExportError("the analysis was deleted while the export was being written; nothing was written")
    out.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=out.name + ".", suffix=".tmp", dir=str(out.parent))
    os.close(fd)
    try:
        writer(tmp)
        os.replace(tmp, out)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    return str(out)


def export_pdf(result: dict, analysis_dir=None, privacy=None, output_path=None, page_size: str = "A4",
               photos: Optional[dict] = None) -> str:
    from .pdf import render_pdf
    ad = Path(analysis_dir) if analysis_dir else None
    M = build_model(result, ad, Privacy.from_any(privacy), photos)
    out = Path(output_path) if output_path else _default_path(ad, result, "pdf")
    return _atomic(out, lambda tmp: render_pdf(M, tmp, page_size), ad)


def export_html(result: dict, analysis_dir=None, privacy=None, output_path=None, photos: Optional[dict] = None) -> str:
    from .html import render_html
    ad = Path(analysis_dir) if analysis_dir else None
    M = build_model(result, ad, Privacy.from_any(privacy), photos)
    out = Path(output_path) if output_path else _default_path(ad, result, "html")
    return _atomic(out, lambda tmp: render_html(M, tmp), ad)


def export_json(result: dict, analysis_dir=None, privacy=None, output_path=None) -> str:
    from .jsonexport import render_json
    ad = Path(analysis_dir) if analysis_dir else None
    pv = Privacy.from_any(privacy)
    out = Path(output_path) if output_path else _default_path(ad, result, "json")
    return _atomic(out, lambda tmp: render_json(result, pv, tmp), ad)


def export(analysis_dir: Optional[str] = None, format: str = "pdf", privacy: Optional[dict] = None,  # noqa: A002
           output_path: Optional[str] = None, page_size: str = "A4", photos: Optional[dict] = None) -> str:
    """JSON-RPC ``export`` entry point. Reads ``<analysis_dir>/result.json`` and writes one export file.

    Returns the absolute path of the written file. Raises ExportError / PrivacyError (ValueError) on bad requests.
    """
    if not analysis_dir or not isinstance(analysis_dir, str):
        raise ExportError("export requires params.analysis_dir (string)")
    fmt = str(format or "pdf").lower()
    if fmt not in FORMATS:
        raise ExportError(f"unsupported export format {format!r}; use one of {', '.join(FORMATS)}")
    pv = Privacy.from_any(privacy)  # validate before any work
    if photos is not None and not isinstance(photos, dict):
        raise ExportError("photos must be an object {input_id: path}")
    ad = Path(analysis_dir).expanduser()
    result = _load_result(ad)
    if fmt == "pdf":
        path = export_pdf(result, ad, pv, output_path, page_size, photos)
    elif fmt == "html":
        path = export_html(result, ad, pv, output_path, photos)
    else:
        path = export_json(result, ad, pv, output_path)
    log.info("export written: %s (%s)", os.path.basename(path), fmt)
    return str(Path(path).resolve())
