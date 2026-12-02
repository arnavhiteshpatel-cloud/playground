"""Structured, schema-versioned, privacy-filtered JSON export.

Envelope (``export_schema = "aesthetica.export/1"``)::

    {
      "export_schema": "aesthetica.export/1",
      "exported_at": ISO-8601 UTC,
      "generator": {"module": "aesthetica.report", "version": ..., "engine_version": ...},
      "privacy": {"include_photos": bool, "include_exif": bool, "include_landmarks": bool,
                  "include_source_names": bool, "removed": [field descriptions], "statement": [...]},
      "result_schema_version": "1.0",
      "analysis": { ... the ARCHITECTURE §4 result, privacy-filtered ... },
      "sources": {"<id>": {"citation", "url", "doi", "area", ...}},   # ids referenced by the analysis
      "unresolved_source_ids": [...]
    }

The JSON export never contains image pixels. Artefact file paths (relative to the private analysis folder) are
dropped because they are meaningless outside it; ``analysis.artifacts`` keeps its keys with empty lists.
"""
from __future__ import annotations

import datetime as _dt
from typing import Optional

from .. import __version__ as ENGINE_VERSION
from ..jsonutil import dumps
from .model import REPORT_VERSION
from .privacy import Privacy, apply_privacy
from .sources import resolve_many

EXPORT_SCHEMA = "aesthetica.export/1"


def _referenced_ids(r: dict) -> list[str]:
    ids: list[str] = []

    def add(xs):
        for x in xs or []:
            if isinstance(x, str) and x not in ids:
                ids.append(x)
    for m in r.get("measurements") or []:
        add(((m.get("reference") or {}).get("source_ids")) if isinstance(m.get("reference"), dict) else [])
        add(((m.get("interpretation") or {}).get("source_ids")) if isinstance(m.get("interpretation"), dict) else [])
    for rec in r.get("recommendations") or []:
        ev = rec.get("evidence")
        if isinstance(ev, dict):
            add(ev.get("source_ids"))
    return ids


def build_json(result: dict, privacy, exported_at: Optional[str] = None) -> dict:
    privacy = Privacy.from_any(privacy)
    filt, removed = apply_privacy(result, privacy)
    arts = filt.get("artifacts")
    if isinstance(arts, dict):
        for k in list(arts):
            if arts[k]:
                removed.append(f"artifacts.{k} (file paths are not part of a JSON export)")
            arts[k] = []
    rec = filt.get("reconstruction")
    if isinstance(rec, dict) and rec.get("mesh_path"):
        rec["mesh_path"] = None
        removed.append("reconstruction.mesh_path (file path)")
    resolved, unresolved = resolve_many(_referenced_ids(filt))
    return {
        "export_schema": EXPORT_SCHEMA,
        "exported_at": exported_at or _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds"),
        "generator": {"module": "aesthetica.report", "version": REPORT_VERSION, "engine_version": ENGINE_VERSION},
        "privacy": {**privacy.to_dict(), "removed": removed, "statement": privacy.describe()},
        "result_schema_version": filt.get("schema_version"),
        "analysis": filt,
        "sources": {s["id"]: {k: s.get(k) for k in ("citation", "url", "doi", "area", "year", "type")}
                    for s in resolved},
        "unresolved_source_ids": unresolved,
    }


def render_json(result: dict, privacy, out_path: str, exported_at: Optional[str] = None) -> str:
    doc = build_json(result, privacy, exported_at)
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(dumps(doc, indent=1, ensure_ascii=False))
    return out_path
