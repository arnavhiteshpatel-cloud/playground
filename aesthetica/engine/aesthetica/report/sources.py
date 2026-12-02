"""Resolution of citation ids against the project's research source lists.

Source ids used anywhere in the engine output, the registries and the knowledge base refer to entries in
``research/<area>/sources.json``. At runtime in an installed app the research tree may be absent; the knowledge
build (``scripts/build_knowledge.py``) writes the same table to ``knowledge/sources.json`` which is used as a
fallback. Ids may be namespaced (``science:rhodes2006``) to pick one area when an id exists in several areas.

Besides bibliographic ids two kinds of *internal references* are accepted:
  * project documents: ``research/science/_notes.md`` (resolved if the file exists in the checkout), and
  * registry anchors: ``registry/community_measurements.yaml#fwhr`` (resolved if the entry id exists).
"""
from __future__ import annotations

import json
import os
import threading
from pathlib import Path
from typing import Optional

from ..paths import registry_dir, repo_root

# Priority when the same id exists in several areas (identical papers catalogued twice): the most bibliographic
# area first.
AREA_PRIORITY = ("science", "photography", "anatomy", "improvement", "community", "competitors", "datasets_models")

_LOCK = threading.Lock()
_CACHE: dict = {}


def research_dir() -> Path:
    return Path(os.environ.get("AESTHETICA_RESEARCH", repo_root() / "research"))


def knowledge_dir() -> Path:
    return Path(os.environ.get("AESTHETICA_KNOWLEDGE", repo_root() / "knowledge"))


def _authors_text(a) -> Optional[str]:
    if a is None:
        return None
    if isinstance(a, list):
        a = [str(x) for x in a if x]
        if not a:
            return None
        return ", ".join(a[:3]) + (" et al." if len(a) > 3 else "")
    return str(a).strip() or None


def format_citation(s: dict) -> str:
    """One-line human citation built from a sources.json record (any area's field conventions)."""
    parts = []
    au = _authors_text(s.get("authors")) or _authors_text(s.get("author_if_known"))
    if au:
        parts.append(au)
    year = s.get("year") or (str(s.get("date_if_known"))[:4] if s.get("date_if_known") else None)
    if year:
        parts.append(f"({year})")
    title = s.get("title") or s.get("topic") or s.get("id")
    head = " ".join(parts)
    txt = (head + ". " if head else "") + str(title).rstrip(".") + "."
    venue = s.get("venue") or s.get("site_or_community") or s.get("product")
    if venue:
        txt += f" {venue}."
    if s.get("doi"):
        txt += f" doi:{s['doi']}"
    elif s.get("url"):
        txt += f" {s['url']}"
    return txt.strip()


def _load_research(root: Path) -> dict:
    table: dict[str, dict] = {}
    if not root.is_dir():
        return table
    areas = sorted((p.parent.name for p in root.glob("*/sources.json")),
                   key=lambda a: (AREA_PRIORITY.index(a) if a in AREA_PRIORITY else 99, a))
    for area in areas:
        try:
            d = json.loads((root / area / "sources.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        lst = d.get("sources", []) if isinstance(d, dict) else d
        for s in lst:
            if not isinstance(s, dict) or not s.get("id"):
                continue
            sid = str(s["id"])
            rec = {"id": sid, "area": area, "citation": format_citation(s), "url": s.get("url"), "doi": s.get("doi"),
                   "year": s.get("year"), "type": s.get("type"), "title": s.get("title"),
                   "fulltext_read": s.get("fulltext_read"), "accessed": s.get("accessed")}
            table[f"{area}:{sid}"] = rec
            if sid in table:
                table[sid].setdefault("also_in", []).append(area)
            else:
                table[sid] = dict(rec)
    return table


def _load_knowledge_table(kdir: Path) -> dict:
    p = kdir / "sources.json"
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {k: v for k, v in (d.get("sources") or {}).items() if isinstance(v, dict)}


def source_table(refresh: bool = False) -> dict:
    """id -> resolved record (also 'area:id' keys)."""
    with _LOCK:
        if refresh or "t" not in _CACHE:
            t = _load_research(research_dir())
            if not t:
                t = _load_knowledge_table(knowledge_dir())
            _CACHE["t"] = t
        return _CACHE["t"]


def _registry_anchor(ref: str) -> Optional[dict]:
    path, _, anchor = ref.partition("#")
    p = repo_root() / path
    if path.startswith("registry/"):
        p = registry_dir() / path[len("registry/"):]
    if not p.is_file():
        return None
    if anchor:
        try:
            import yaml
            d = yaml.load(p.read_text(encoding="utf-8"), Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader)) or {}
        except Exception:
            return None
        ids = set()
        for v in d.values():
            if isinstance(v, list):
                ids |= {str(x.get("id")) for x in v if isinstance(x, dict) and x.get("id") is not None}
            elif isinstance(v, dict):
                ids |= set(map(str, v.keys()))
        if anchor not in ids:
            return None
    return {"id": ref, "area": "project", "citation": f"Aesthetica project registry: {ref}", "url": None,
            "doi": None, "type": "internal"}


def resolve(ref: str) -> Optional[dict]:
    """Resolve one id / internal reference; None if unresolved."""
    if not isinstance(ref, str) or not ref.strip():
        return None
    ref = ref.strip()
    t = source_table()
    if ref in t:
        return t[ref]
    if "/" in ref:  # internal reference
        if "#" in ref or ref.startswith("registry/"):
            return _registry_anchor(ref)
        p = repo_root() / ref
        if p.exists():
            return {"id": ref, "area": "project", "citation": f"Aesthetica project document: {ref}", "url": None,
                    "doi": None, "type": "internal"}
        # installed app without the research tree: accept references recorded by the knowledge build
        kt = _load_knowledge_table(knowledge_dir())
        return kt.get(ref)
    return None


def resolve_many(refs) -> tuple[list[dict], list[str]]:
    """Resolve an iterable of ids (order-preserving, de-duplicated). Returns (resolved, unresolved)."""
    seen = set()
    ok, bad = [], []
    for r in refs:
        if not isinstance(r, str) or r in seen:
            continue
        seen.add(r)
        rec = resolve(r)
        if rec is None:
            bad.append(r)
        else:
            ok.append(rec)
    return ok, bad
