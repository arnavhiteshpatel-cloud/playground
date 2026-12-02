#!/usr/bin/env python3
"""Build Aesthetica's offline knowledge base (encyclopedia) for the macOS app.

    python scripts/build_knowledge.py                 # writes knowledge/index.json, search_index.json, sources.json
    python scripts/build_knowledge.py --check         # build in memory, compare with knowledge/ (exit 1 if stale)
    python scripts/build_knowledge.py --out DIR       # write elsewhere (tests)

Inputs (all inside the repository):
  * research/improvement/encyclopedia/*.md   - improvement articles (T10)
  * research/encyclopedia_extra/*.md         - articles written by the Report & Knowledge team
  * registry/measurements.yaml (+ landmark_map.yaml, community_measurements.yaml)
                                             - one generated article per measurement
  * research/science/evidence.yaml           - one generated article per evidence feature family
  * registry/terminology.yaml                - generated community-vocabulary glossary (display terms only)
  * docs/*.md listed in DOC_ARTICLES         - user-facing documents (user manual, executive summary, methodology
                                               summary, privacy, photographic robustness) as plain articles
  * research/*/sources.json                  - citation table

Every citation id used by an article (front-matter ``sources``, inline ``[id]`` / ``[id1, id2]`` references and
registry source fields) must resolve; otherwise the build FAILS and lists the unresolved ids per article.
Related measurement ids must exist in the measurement registry. Output is byte-deterministic for identical inputs
(no timestamps; everything sorted). Format: knowledge/README.md.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
FORMAT = "aesthetica.knowledge/1"
SEARCH_FORMAT = "aesthetica.knowledge.search/1"
BUILDER_VERSION = "1.0.0"
LOADER = getattr(yaml, "CSafeLoader", yaml.SafeLoader)

SOURCE_AREA_PRIORITY = ("science", "photography", "anatomy", "improvement", "community", "competitors",
                        "datasets_models")

CATEGORIES = {
    "guide": "Using Aesthetica", "methodology": "How the analysis works", "photography": "Photography & perspective",
    "anatomy": "Facial anatomy & landmarks", "measurement": "Measurements explained", "science": "Attractiveness research",
    "science_evidence": "Evidence by topic", "community": "Looksmaxxing culture & terminology",
    "glossary": "Glossary", "privacy": "Privacy", "brows": "Eyebrows", "hair": "Hair", "facial_hair": "Facial hair",
    "glasses": "Glasses", "grooming": "Grooming", "skin": "Skin", "makeup": "Makeup", "expression": "Expression",
    "posture": "Posture", "clothing": "Clothing & colour", "educational_medical": "Medical topics (educational)",
    "weight_health": "Weight & health", "health_general": "Health & weight",
}
EVIDENCE_CLASSES = {
    "1": {"code": "E1", "label": "Measurable", "description": "directly measurable characteristic"},
    "2": {"code": "E2", "label": "Supported", "description": "statistically supported attractiveness association"},
    "3": {"code": "E3", "label": "Preference", "description": "subjective / variable preference"},
    "4": {"code": "E4", "label": "Convention", "description": "community-specific convention"},
    "5": {"code": "E5", "label": "Unsupported", "description": "speculative, unsupported or contradicted"},
}
REGION_NAMES = {
    "overall": "Overall proportions", "upper_face": "Upper face", "forehead": "Forehead", "hairline": "Hairline",
    "temples": "Temples", "brows": "Eyebrows", "eyes": "Eyes", "periorbital": "Eye surroundings", "midface": "Midface",
    "cheekbones": "Cheekbones", "nose": "Nose", "philtrum": "Philtrum", "lips": "Lips", "mouth": "Mouth",
    "chin": "Chin", "jaw": "Jaw", "lower_face": "Lower face", "profile": "Profile", "skin": "Skin", "hair": "Hair",
    "facial_hair": "Facial hair", "ears": "Ears", "neck": "Neck", "smile": "Smile",
}
# Related measurements for improvement articles (files owned by another team; mapping maintained here).
IMPROVEMENT_RELATED = {
    "eyebrows": ["brow_slope_deg", "brow_apex_position", "brow_thickness_ratio", "brow_to_lid_distance_ratio",
                 "interbrow_distance_ratio"],
    "face-shape-and-hairstyle-selection": ["facial_index", "forehead_height_mm", "upper_third_proportion",
                                           "hair_forehead_coverage"],
    "hairline-and-hair-loss": ["hair_forehead_coverage", "forehead_height_mm", "upper_third_proportion"],
    "facial-hair": ["facial_hair_coverage", "jaw_contour_angle_frontal_deg", "bigonial_bizygomatic_ratio"],
    "skin-care-basics": ["skin_texture_index", "skin_tone_evenness", "periorbital_darkness"],
    "dermatological-procedures": ["skin_texture_index", "skin_tone_evenness"],
    "dental-aesthetics": ["smile_gingival_display", "smile_buccal_corridor_ratio", "smile_width_ratio"],
    "orthodontics": ["smile_gingival_display", "smile_buccal_corridor_ratio", "e_line_lower_lip_mm"],
    "glasses-and-frames": ["interpupillary_distance_mm", "eye_to_face_width_ratio", "face_width_mm"],
    "expression-and-smiling": ["smile_width_ratio", "commissure_tilt_deg", "smile_gingival_display"],
    "photography-for-flattering-and-accurate-portraits": ["nose_to_face_width_ratio", "nasal_width_mm", "fwhr"],
    "posture-and-head-angle-in-photos": ["canthal_tilt_deg", "facial_index", "upper_third_proportion"],
    "weight-health-and-facial-appearance": ["fwhr", "bigonial_bizygomatic_ratio", "face_width_mm"],
    "makeup-basics-and-evidence": ["skin_tone_evenness", "lip_fullness_ratio", "brow_thickness_ratio"],
    "harmful-looksmaxxing-practices": ["gonial_angle_softtissue_deg", "bigonial_bizygomatic_ratio"],
    "facial-cosmetic-and-surgical-procedures": ["nasal_width_mm", "chin_height_mm", "e_line_lower_lip_mm"],
}

STOPWORDS = sorted(set("""a about above after again against all also am an and any are as at be because been before being
below between both but by can could did do does doing down during each few for from further had has have having he her
here hers herself him himself his how i if in into is it its itself just me more most my myself no nor not now of off on
once only or other our ours ourselves out over own same she should so some such than that the their theirs them
themselves then there these they this those through to too under until up very was we were what when where which while
who whom why will with would you your yours yourself yourselves""".split()))
FIELD_WEIGHTS = {"title": 4.0, "keywords": 3.0, "headings": 2.0, "body": 1.0}
BM25_K1, BM25_B = 1.2, 0.75

ID_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_\-]*(?::[A-Za-z0-9_\-]+)?$|^(?:registry|research)/[A-Za-z0-9_./\-]+(?:#[A-Za-z0-9_\-]+)?$")
BRACKET_RE = re.compile(r"\[([^\[\]\n]{1,300})\](?!\()")
# User-facing documents shown in the Encyclopedia: (path, slug -> id "docs/<slug>", category, section, title).
# section: the "## <section>" heading to extract (None = whole file); title None = the file's first "# " heading.
DOC_ARTICLES = (
    ("docs/USER_MANUAL.md", "user-manual", "guide", None, None),
    ("docs/EXECUTIVE_SUMMARY.md", "executive-summary", "guide", None, None),
    ("docs/METHODOLOGY.md", "methodology-summary", "methodology", "0. Summary",
     "Methodology summary: what the overall estimate is and how good it is"),
    ("docs/PRIVACY.md", "privacy", "privacy", None, None),
    ("docs/PHOTOGRAPHIC_ROBUSTNESS.md", "photographic-robustness", "photography", None, None),
)
# relative Markdown links (other repository files, in-page anchors) cannot be opened in the app: keep their text
REL_LINK_RE = re.compile(r"\[([^\]\n]+)\]\((?!https?://|mailto:)[^)\s]*\)")


class BuildError(Exception):
    pass


# ------------------------------------------------------------------------------------------------ helpers
def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def rel(p: Path) -> str:
    return p.resolve().relative_to(ROOT).as_posix()


def parse_front_matter(text: str, path: Path) -> tuple[dict, str]:
    if not text.startswith("---"):
        raise BuildError(f"{rel(path)}: missing YAML front matter")
    parts = text.split("\n---", 1)
    fm = yaml.load(parts[0][3:], Loader=LOADER) or {}
    body = parts[1].lstrip("-").lstrip("\n") if len(parts) > 1 else ""
    if not isinstance(fm, dict) or not fm.get("title"):
        raise BuildError(f"{rel(path)}: front matter needs at least a title")
    return fm, body


def inline_citations(body: str) -> list[str]:
    out = []
    for m in BRACKET_RE.finditer(body):
        toks = [t.strip() for t in re.split(r"[,;]", m.group(1))]
        if not toks or any(not t for t in toks):
            continue
        if all(t.isdigit() for t in toks):
            continue
        if all(ID_RE.match(t) for t in toks) and not all(t.isupper() and len(t) <= 4 for t in toks):
            out.extend(toks)
    return out


def summary_of(body: str, max_chars: int = 320) -> str:
    for para in re.split(r"\n\s*\n", body):
        p = para.strip()
        if not p or p.startswith(("#", "|", "-", "*", ">", "```")) or re.match(r"^\d+\.", p):
            continue
        p = re.sub(r"\s*\[[^\]]+\](?!\()", "", p)
        p = re.sub(r"[*_`]", "", p)
        p = re.sub(r"\s+", " ", p)
        return p if len(p) <= max_chars else p[:max_chars].rsplit(" ", 1)[0] + "…"
    return ""


def tokenize(text: str) -> list[str]:
    t = unicodedata.normalize("NFKD", text)
    t = "".join(ch for ch in t if not unicodedata.combining(ch)).lower()
    toks = re.split(r"[^a-z0-9]+", t)
    return [w for w in toks if (len(w) >= 2 or w.isdigit()) and w not in STOPWORDS]


def as_class(v):
    if v is None:
        return None
    if isinstance(v, int):
        return v if 1 <= v <= 5 else None
    m = re.match(r"\s*\(?([1-5])\)?", str(v))
    return int(m.group(1)) if m else None


def fmt_num(v) -> str:
    if isinstance(v, bool) or v is None:
        return "–"
    if isinstance(v, (int, float)):
        f = float(v)
        if abs(f) >= 100 or f == int(f):
            return f"{f:.0f}" if f == int(f) else f"{f:.1f}"
        return f"{f:.3g}"
    return str(v)


def md_escape_cell(s) -> str:
    return str(s if s is not None else "–").replace("|", "/").replace("\n", " ").strip()


# ------------------------------------------------------------------------------------------------ sources
class Sources:
    def __init__(self, root: Path):
        self.table: dict[str, dict] = {}
        self.files: list[Path] = []
        rdir = root / "research"
        areas = sorted((p.parent.name for p in rdir.glob("*/sources.json")),
                       key=lambda a: (SOURCE_AREA_PRIORITY.index(a) if a in SOURCE_AREA_PRIORITY else 99, a))
        for area in areas:
            f = rdir / area / "sources.json"
            self.files.append(f)
            d = json.loads(f.read_text(encoding="utf-8"))
            for s in (d.get("sources", []) if isinstance(d, dict) else d):
                if not isinstance(s, dict) or not s.get("id"):
                    continue
                rec = self._record(s, area)
                self.table[f"{area}:{s['id']}"] = rec
                if s["id"] in self.table:
                    also = self.table[s["id"]].setdefault("also_in", [])
                    if area not in also:
                        also.append(area)
                else:
                    self.table[s["id"]] = dict(rec)
        self.used: dict[str, dict] = {}

    @staticmethod
    def _record(s: dict, area: str) -> dict:
        au = s.get("authors") or s.get("author_if_known")
        if isinstance(au, list):
            au = ", ".join(map(str, au[:3])) + (" et al." if len(au) > 3 else "")
        year = s.get("year") or (str(s.get("date_if_known"))[:4] if s.get("date_if_known") else None)
        title = s.get("title") or s.get("topic") or s["id"]
        head = " ".join(x for x in (au, f"({year})" if year else None) if x)
        cit = (head + ". " if head else "") + str(title).rstrip(".") + "."
        venue = s.get("venue") or s.get("site_or_community") or s.get("product")
        if venue:
            cit += f" {venue}."
        if s.get("doi"):
            cit += f" doi:{s['doi']}"
        elif s.get("url"):
            cit += f" {s['url']}"
        return {"id": s["id"], "area": area, "citation": cit, "authors": au, "year": year, "title": title,
                "venue": venue, "doi": s.get("doi"), "url": s.get("url"), "type": s.get("type"),
                "accessed": s.get("accessed"), "fulltext_read": s.get("fulltext_read")}

    def resolve(self, ref: str):
        if ref in self.table:
            return self.table[ref]
        if "/" in ref:
            path, _, anchor = ref.partition("#")
            p = ROOT / path
            if not p.is_file():
                return None
            if anchor:
                d = yaml.load(p.read_text(encoding="utf-8"), Loader=LOADER) or {}
                ids = set()
                for v in d.values():
                    if isinstance(v, list):
                        ids |= {str(x.get("id")) for x in v if isinstance(x, dict) and x.get("id") is not None}
                    elif isinstance(v, dict):
                        ids |= set(map(str, v))
                if anchor not in ids:
                    return None
            kind = "registry" if path.startswith("registry/") else "document"
            return {"id": ref, "area": "project", "type": "internal",
                    "citation": f"Aesthetica project {kind}: {ref}", "doi": None, "url": None}
        return None

    def resolve_all(self, refs, where: str, errors: dict) -> list[dict]:
        out, seen = [], set()
        for r in refs:
            if not isinstance(r, str) or r in seen:
                continue
            seen.add(r)
            rec = self.resolve(r)
            if rec is None:
                errors.setdefault(where, []).append(r)
                continue
            self.used[r] = rec
            out.append({k: rec.get(k) for k in ("id", "citation", "url", "doi", "area", "year", "type")})
        return out


# ------------------------------------------------------------------------------------------------ articles
def load_markdown_articles(src: Sources, errors: dict, measurement_ids: set) -> list[dict]:
    arts = []
    for prefix, d in (("improvement", ROOT / "research/improvement/encyclopedia"),
                      ("extra", ROOT / "research/encyclopedia_extra")):
        for f in sorted(d.glob("*.md")):
            text = f.read_text(encoding="utf-8")
            fm, body = parse_front_matter(text, f)
            slug = f.stem
            aid = f"{prefix}/{slug}"
            refs = list(fm.get("sources") or []) + inline_citations(body)
            sources = src.resolve_all(refs, aid, errors)
            related = list(fm.get("related_measurements") or IMPROVEMENT_RELATED.get(slug, []))
            bad = [m for m in related if m not in measurement_ids]
            if bad:
                errors.setdefault(aid, []).extend(f"unknown measurement id {m}" for m in bad)
            ec = sorted({c for c in (as_class(x) for x in fm.get("evidence_classes") or []) if c})
            arts.append({
                "id": aid, "slug": slug, "title": str(fm["title"]), "category": str(fm.get("category") or "general"),
                "evidence_classes": ec, "summary": summary_of(body), "body_markdown": body.strip() + "\n",
                "sources": sources, "related_measurements": related, "keywords": [],
                "source_file": rel(f), "generated": False, "last_reviewed": str(fm.get("last_reviewed") or "") or None,
            })
    return arts


def doc_articles(src: Sources, errors: dict) -> list[dict]:
    """User documents from docs/ (DOC_ARTICLES). No front matter; inline [id] citations must still resolve.
    A missing file is skipped (minimal source trees in tests); a missing section is a build error."""
    arts = []
    for path, slug, category, section, title in DOC_ARTICLES:
        f = ROOT / path
        if not f.is_file():
            continue
        aid = f"docs/{slug}"
        text = f.read_text(encoding="utf-8")
        h1 = re.search(r"^# (.+)$", text, flags=re.M)
        if section:
            m = re.search(rf"^## {re.escape(section)}[ \t]*\n(.*?)(?=^## |\Z)", text, flags=re.M | re.S)
            if not m:
                errors.setdefault(aid, []).append(f"section '## {section}' not found in {path}")
                continue
            part = re.sub(r"\n-{3,}\s*$", "", m.group(1).strip()).strip()
            body = (f"# {title}\n\nThe summary section of the methodology document ({path}). The full document, with "
                    "every number behind the overall estimate, is in the project folder and in the app bundle.\n\n"
                    + part + "\n")
        else:
            body = text
            title = title or (h1.group(1).strip() if h1 else slug.replace("-", " ").capitalize())
        body = REL_LINK_RE.sub(r"\1", body)
        body = re.sub(r'<a id="[^"]*"></a>\n*', "", body).strip() + "\n"
        sources = src.resolve_all(inline_citations(body), aid, errors)
        arts.append({
            "id": aid, "slug": slug, "title": title, "category": category, "evidence_classes": [],
            "summary": summary_of(body), "body_markdown": body, "sources": sources, "related_measurements": [],
            "keywords": [], "source_file": rel(f), "generated": False, "last_reviewed": None,
        })
    return arts


def measurement_articles(src: Sources, errors: dict, specs: list[dict], lmap: dict, cmetrics: dict) -> list[dict]:
    arts = []
    for m in specs:
        mid = m["id"]
        aid = f"measurement/{mid}"
        region = REGION_NAMES.get(m.get("region"), str(m.get("region")))
        refs: list[str] = list(m.get("academic_sources") or [])
        lines = [f"# {m['name']}", "",
                 f"**Region:** {region} · **View:** {m.get('view', '–')} · **Unit:** {m.get('unit', '–')} · "
                 f"**Role in Aesthetica:** {m.get('role', '–')} · **Measurement id:** `{mid}`", "",
                 "## What it measures", "", str(m.get("definition") or "–").strip(), "",
                 "## How it is computed", "", f"- Formula: `{m.get('formula', '–')}`"]
        lm_parts = []
        for lid in m.get("anatomical_landmarks") or []:
            e = lmap.get(lid) or {}
            lm_parts.append(f"{e.get('name', lid)} (`{lid}`, {e.get('fidelity', 'unknown')} correspondence)")
        if lm_parts:
            lines.append("- Landmarks: " + "; ".join(lm_parts))
        if m.get("mediapipe_construction"):
            lines.append(f"- MediaPipe construction: {m['mediapipe_construction']}")
        lines.append(f"- Computed in {m.get('dims', '2d')}" + (f" ({m['compute_frame']} frame)" if m.get("compute_frame") else ""))
        lines.append("- Absolute scale needed: " + ("yes - millimetres come from the iris-diameter scale and are "
                                                    "reported as estimated" if m.get("absolute_scale_required") else "no (scale-free)"))
        rq = m.get("required_image_quality") or {}
        lines += ["", "## Photo requirements", ""]
        req = []
        if rq.get("min_iod_px"):
            req.append(f"at least {rq['min_iod_px']} px between the outer eye corners")
        if rq.get("max_abs_yaw_deg_raw") is not None:
            req.append(f"head turn within ±{rq['max_abs_yaw_deg_raw']}° (without validated correction)")
        if rq.get("max_abs_pitch_deg_raw") is not None:
            req.append(f"head tilt up/down within ±{rq['max_abs_pitch_deg_raw']}°")
        for k, t in (("eyes_open", "eyes open"), ("mouth_closed", "mouth closed"),
                     ("neutral_expression", "neutral expression")):
            if rq.get(k):
                req.append(t)
        lines.append(f"- View: {m.get('view', '–')}")
        lines += [f"- {r[0].upper() + r[1:]}" for r in req]
        if rq.get("status"):
            lines.append(f"- Threshold status: {str(rq['status']).replace('_', ' ')}")
        sens = m.get("sensitivity") or {}
        if sens:
            lines += ["", "## Sensitivity", "", "| Factor | Level | Why |", "|---|---|---|"]
            for k in sorted(sens):
                v = sens[k] or {}
                if not isinstance(v, dict):
                    continue
                obs = (v.get("observed") or {}).get("observed_level") if isinstance(v.get("observed"), dict) else None
                lvl = str(v.get("level", "–")) + (f" (observed: {obs})" if obs and obs != v.get("level") else "")
                lines.append(f"| {k.replace('_', ' ')} | {md_escape_cell(lvl)} | {md_escape_cell(v.get('reason'))} |")
        err = m.get("expected_measurement_error") or {}
        if err.get("tta_sd_median_synthetic") is not None or err.get("between_face_sd_synthetic") is not None:
            lines += ["", "## Expected measurement error (development data)", ""]
            if err.get("tta_sd_median_synthetic") is not None:
                lines.append(f"- Typical repeat-detection spread (median SD): {fmt_num(err['tta_sd_median_synthetic'])} {err.get('unit', '')}")
            if err.get("between_face_sd_synthetic") is not None:
                lines.append(f"- Typical spread between different faces (SD): {fmt_num(err['between_face_sd_synthetic'])} {err.get('unit', '')}")
            if err.get("status"):
                lines.append(f"- Status: {str(err['status']).replace('_', ' ')}")
        norms = [n for n in (m.get("reference_norms") or []) if isinstance(n, dict)]
        if norms:
            lines += ["", "## Published reference values (context, not ideals)", "",
                      "| Population | Sex | Mean | SD | n | Source |", "|---|---|---|---|---|---|"]
            for n in norms[:16]:
                sids = [x for x in (n.get("source_id"), n.get("via")) if x]
                refs += sids
                lines.append(f"| {md_escape_cell(n.get('population'))} | {md_escape_cell(n.get('sex'))} | "
                             f"{fmt_num(n.get('mean'))} {md_escape_cell(n.get('unit') or '')} | {fmt_num(n.get('sd'))} | "
                             f"{fmt_num(n.get('n'))} | {' '.join(f'[{s}]' for s in sids)} |")
            if len(norms) > 16:
                lines.append(f"\n({len(norms) - 16} further groups in the registry.)")
            if m.get("population_limitations"):
                lines += ["", str(m["population_limitations"]).strip()]
        cids = m.get("community_metric_ids") or []
        cci = m.get("community_claimed_ideal")
        if cids or cci:
            lines += ["", "## Community view (convention, not evidence)", ""]
            for cid in cids:
                c = cmetrics.get(cid)
                if not c:
                    continue
                refs.append(f"registry/community_measurements.yaml#{cid}")
                lines.append(f"- **{c.get('name', cid)}** - as described in the community: {str(c.get('what_it_measures', '')).strip()}")
                for ir in (c.get("claimed_ideal_ranges") or [])[:4]:
                    sids = list(ir.get("source_ids") or [])
                    refs += sids
                    lines.append(f"  - Claimed ideal ({ir.get('sex', 'unspecified')}): {str(ir.get('range')).strip()} "
                                 f"(E4 convention) {' '.join(f'[{s}]' for s in sids)}".rstrip())
                for dis in (c.get("disagreements") or [])[:3]:
                    lines.append(f"  - Disagreement: {str(dis).strip()}")
                es = c.get("evidence_status") or {}
                if es.get("rationale"):
                    lines.append(f"  - Evidence note: {str(es['rationale']).strip()}")
            if isinstance(cci, dict) and cci.get("claim"):
                srcs = cci.get("source") or []
                srcs = [srcs] if isinstance(srcs, str) else list(srcs)
                refs += srcs
                lines.append(f"- Registry note: {str(cci['claim']).strip()} (evidence class {cci.get('evidence_class', '–')}; "
                             f"{str(cci.get('note') or '').strip()})")
        aae = m.get("aesthetic_association_evidence") or {}
        ac = as_class(aae.get("class"))
        refs += [s for s in (aae.get("source_ids") or [])]
        lines += ["", "## Evidence", "", "- As a measurement: E1 (directly measurable characteristic)",
                  "- Association with attractiveness: " + (f"E{ac} ({EVIDENCE_CLASSES[str(ac)]['description']})" if ac
                                                           else "pending review by the science team"),
                  f"- Interpretation confidence: {m.get('interpretation_confidence', '–')}"]
        if aae.get("note"):
            lines.append(f"- Note: {str(aae['note']).strip()}")
        if m.get("notes"):
            lines += ["", "## Notes", "", str(m["notes"]).strip()]
        if m.get("academic_sources"):
            lines += ["", "Key sources: " + " ".join(f"[{s}]" for s in m["academic_sources"])]
        refs += list(m.get("community_sources") or [])
        body = "\n".join(lines).strip() + "\n"
        sources = src.resolve_all(refs, aid, errors)
        ec = sorted({1} | ({ac} if ac else set()) | ({4} if (cids or cci) else set()))
        arts.append({
            "id": aid, "slug": mid, "title": f"{m['name']}", "category": "measurement", "evidence_classes": ec,
            "summary": str(m.get("definition") or "").strip(), "body_markdown": body, "sources": sources,
            "related_measurements": [mid], "keywords": sorted({mid, mid.replace("_", " "), region.lower()}
                                                              | {str(x) for x in (m.get("tags") or []) if ":" not in str(x)}),
            "source_file": "registry/measurements.yaml", "generated": True, "last_reviewed": None,
            "region": m.get("region"), "unit": m.get("unit"), "role": m.get("role"),
        })
    return arts


# Evidence feature family -> related measurement ids (explicit) or regions ("region:<id>"); validated at build time.
FAMILY_MEASUREMENTS = {
    "adiposity": ["fwhr", "face_width_mm", "bigonial_bizygomatic_ratio"],
    "averageness": ["shape_typicality_distance"], "chin_jaw": ["region:chin", "region:jaw"],
    "dental_smile": ["region:smile"], "dimorphism": ["shape_dimorphism_index", "fwhr", "bigonial_bizygomatic_ratio"],
    "eye_region": ["region:eyes"], "eyebrows": ["region:brows"], "fwhr": ["fwhr"],
    "hair_facial_hair": ["hair_forehead_coverage", "facial_hair_coverage"], "lips": ["region:lips"],
    "nose": ["region:nose"], "profile": ["region:profile"], "skin_colour": ["region:skin"],
    "skin_contrast": ["region:skin"], "skin_homogeneity": ["region:skin"], "skin_texture": ["region:skin"],
    "symmetry": ["facial_asymmetry_index", "eyes_region_asymmetry", "nose_region_asymmetry", "mouth_region_asymmetry",
                 "jaw_region_asymmetry", "hemiface_width_asymmetry"],
    "thirds_proportions": ["upper_third_proportion", "thirds_mid_to_lower_ratio", "lower_face_proportion",
                           "facial_index", "eye_separation_ratio"],
    "photo_conditions": ["nose_to_face_width_ratio", "fwhr", "canthal_tilt_deg"], "expression": ["smile_width_ratio"],
}

FAMILY_TITLES = {"rater_agreement": "Rater agreement and personal taste", "fwhr": "Facial width-to-height ratio (FWHR)",
                 "thirds_proportions": "Thirds, canons and proportions", "dental_smile": "Teeth and smile",
                 "hair_facial_hair": "Hair and facial hair", "photo_conditions": "Photo conditions",
                 "computational": "Computer prediction of attractiveness", "eye_region": "Eye region",
                 "chin_jaw": "Chin and jaw", "health_signalling": "Attractiveness and health"}


def evidence_articles(src: Sources, errors: dict, specs: list[dict]) -> list[dict]:
    f = ROOT / "research/science/evidence.yaml"
    if not f.is_file():
        return []
    d = yaml.load(f.read_text(encoding="utf-8"), Loader=LOADER) or {}
    fams = defaultdict(list)
    for x in d.get("findings") or []:
        if isinstance(x, dict) and x.get("id"):
            fams[str(x.get("feature_family") or "other")].append(x)
    arts = []
    for fam in sorted(fams):
        items = sorted(fams[fam], key=lambda x: str(x["id"]))
        title = FAMILY_TITLES.get(fam, fam.replace("_", " ").capitalize())
        lines = [f"# Evidence: {title}", "",
                 "Generated from the science team's graded evidence register (research/science/evidence.yaml). "
                 "Each finding states its status, evidence class, effect size and limitations.", ""]
        refs, classes = [], set()
        for x in items:
            c = as_class(x.get("evidence_class"))
            if c:
                classes.add(c)
            es = x.get("effect_size") or {}
            st = x.get("study") or {}
            sids = list(x.get("source_ids") or [])
            refs += sids
            lines += [f"## {x['id']}: {str(x.get('claim', '')).strip()}", "",
                      f"- **Status:** {x.get('status', '–')} · **Class:** {('E' + str(c)) if c else '–'} · "
                      f"**Applies to:** {x.get('applies_to_sex', '–')} · **Photo applicability:** {x.get('photo_applicability', '–')}"]
            if x.get("direction"):
                lines.append(f"- **Direction:** {str(x['direction']).strip()}")
            if es:
                lines.append(f"- **Effect size:** {str(es.get('value', '–')).strip()}"
                             + (f" ({es.get('metric')})" if es.get("metric") else "")
                             + (f"; {str(es.get('ci_or_se')).strip()}" if es.get("ci_or_se") else ""))
            if st:
                lines.append("- **Studies:** " + "; ".join(f"{k.replace('_', ' ')}: {str(v).strip()}" for k, v in st.items() if v))
            if x.get("replication"):
                lines.append(f"- **Replication:** {str(x['replication']).strip()}")
            if x.get("limitations"):
                lines.append(f"- **Limitations:** {str(x['limitations']).strip()}")
            if sids:
                lines.append("- **Sources:** " + " ".join(f"[{s}]" for s in sids))
            lines.append("")
        aid = f"evidence/{fam}"
        body = "\n".join(lines).strip() + "\n"
        sources = src.resolve_all(refs, aid, errors)
        related = []
        for r in FAMILY_MEASUREMENTS.get(fam, []):
            if r.startswith("region:"):
                related += [m["id"] for m in specs if m.get("region") == r[7:]][:10]
            elif r in {m["id"] for m in specs}:
                related.append(r)
            else:
                errors.setdefault(aid, []).append(f"unknown measurement id {r}")
        claims = [str(x.get("claim", "")).strip() for x in items]
        summ = f"{len(items)} graded finding(s). " + " ".join(claims[:2])
        arts.append({"id": aid, "slug": fam, "title": f"Evidence: {title}", "category": "science_evidence",
                     "evidence_classes": sorted(classes),
                     "summary": summ if len(summ) <= 320 else summ[:320].rsplit(" ", 1)[0] + "…",
                     "body_markdown": body, "sources": sources, "related_measurements": list(dict.fromkeys(related)),
                     "keywords": sorted({fam.replace("_", " ")} | {str(x["id"]).lower() for x in items}),
                     "source_file": rel(f), "generated": True, "last_reviewed": str(d.get("generated") or "") or None})
    return arts


def glossary_article(src: Sources, errors: dict) -> list[dict]:
    f = ROOT / "registry/terminology.yaml"
    d = yaml.load(f.read_text(encoding="utf-8"), Loader=LOADER) or {}
    terms = [t for t in d.get("terms") or [] if isinstance(t, dict)
             and t.get("app_usage") in ("display", "display_with_neutral_alternative") and not t.get("offensive")]
    terms.sort(key=lambda t: str(t.get("term")).lower())
    lines = ["# Community vocabulary glossary", "",
             "Terms used in looksmaxxing and face-rating communities, explained neutrally. Where a term has a "
             "neutral alternative, Aesthetica uses the alternative in its interface. Terms that are offensive, "
             "dehumanising or ideological are deliberately not listed; they are recorded in the registry only so "
             "that the app can recognise and deflect them. Community definitions describe what a community "
             "believes, not facts.", ""]
    refs = []
    for t in terms:
        defs = t.get("definitions") or []
        first = defs[0] if defs else {}
        sids = list(first.get("source_ids") or [])
        refs += sids
        alt = t.get("neutral_alternative")
        line = f"**{t['term']}**"
        if alt:
            line += f" - *neutral term:* {alt}."
        line += f" {str(first.get('definition') or '').strip()}"
        if first.get("community") or first.get("era"):
            line += f" ({', '.join(str(x) for x in (first.get('community'), first.get('era')) if x)})"
        if sids:
            line += " " + " ".join(f"[{s}]" for s in sids)
        lines += [line, ""]
    aid = "glossary/community-vocabulary"
    body = "\n".join(lines).strip() + "\n"
    sources = src.resolve_all(refs, aid, errors)
    return [{"id": aid, "slug": "community-vocabulary", "title": "Community vocabulary glossary", "category": "glossary",
             "evidence_classes": [4], "summary": summary_of("\n".join(lines[2:])), "body_markdown": body,
             "sources": sources, "related_measurements": [],
             "keywords": sorted({str(t["term"]).lower() for t in terms}), "source_file": rel(f), "generated": True,
             "last_reviewed": str(d.get("updated") or "") or None}]


# ------------------------------------------------------------------------------------------------ search
def build_search(articles: list[dict]) -> dict:
    docs = [a["id"] for a in articles]
    tfs, lens = [], []
    for a in articles:
        headings = " ".join(re.findall(r"^#+\s*(.+)$", a["body_markdown"], flags=re.M))
        body = re.sub(r"\[([^\]]+)\]\((?:[^)]+)\)", r"\1", a["body_markdown"])
        fields = {"title": a["title"], "keywords": " ".join(a.get("keywords") or []) + " " +
                  " ".join(a.get("related_measurements") or []), "headings": headings, "body": body}
        tf: Counter = Counter()
        n = 0
        for fname, text in fields.items():
            toks = tokenize(text)
            n += len(toks) if fname == "body" else 0
            for w in toks:
                tf[w] += FIELD_WEIGHTS[fname]
        tfs.append(tf)
        lens.append(max(1, n))
    N = len(articles)
    avg = sum(lens) / max(1, N)
    df = Counter(w for tf in tfs for w in tf)
    terms: dict[str, list] = {}
    for w in sorted(df):
        idf = math.log(1 + (N - df[w] + 0.5) / (df[w] + 0.5))
        post = []
        for i, tf in enumerate(tfs):
            f = tf.get(w)
            if not f:
                continue
            s = idf * f * (BM25_K1 + 1) / (f + BM25_K1 * (1 - BM25_B + BM25_B * lens[i] / avg))
            post.append([i, round(s, 4)])
        post.sort(key=lambda p: (-p[1], p[0]))
        terms[w] = post
    return {"format": SEARCH_FORMAT,
            "tokenizer": {"normalization": "Unicode NFKD, remove combining marks, lowercase",
                          "split_regex": "[^a-z0-9]+", "min_length": 2, "keep_single_digits": True,
                          "stopwords": STOPWORDS},
            "scoring": {"model": "BM25 (precomputed per term and document)", "k1": BM25_K1, "b": BM25_B,
                        "field_weights": FIELD_WEIGHTS,
                        "query": "tokenize the query identically; score(doc) = sum of the weights of matching terms; "
                                 "optionally treat the last query token as a prefix over the sorted term list"},
            "docs": docs, "n_terms": len(terms), "terms": terms}


# ------------------------------------------------------------------------------------------------ main build
def build() -> dict[str, bytes]:
    errors: dict[str, list] = {}
    src = Sources(ROOT)
    mdoc = yaml.load((ROOT / "registry/measurements.yaml").read_text(encoding="utf-8"), Loader=LOADER) or {}
    specs = [m for m in mdoc.get("measurements") or [] if isinstance(m, dict) and m.get("id")]
    mids = {m["id"] for m in specs}
    lmap = (yaml.load((ROOT / "registry/landmark_map.yaml").read_text(encoding="utf-8"), Loader=LOADER) or {}).get("landmarks") or {}
    cm = yaml.load((ROOT / "registry/community_measurements.yaml").read_text(encoding="utf-8"), Loader=LOADER) or {}
    cmetrics = {c["id"]: c for c in cm.get("metrics") or [] if isinstance(c, dict) and c.get("id")}

    articles = load_markdown_articles(src, errors, mids)
    articles += measurement_articles(src, errors, specs, lmap, cmetrics)
    articles += evidence_articles(src, errors, specs)
    articles += glossary_article(src, errors)
    articles += doc_articles(src, errors)
    if errors:
        lines = ["unresolved citation ids / invalid references:"]
        for aid in sorted(errors):
            lines.append(f"  {aid}: {', '.join(sorted(set(errors[aid])))}")
        raise BuildError("\n".join(lines))
    ids = [a["id"] for a in articles]
    dup = [i for i, c in Counter(ids).items() if c > 1]
    if dup:
        raise BuildError(f"duplicate article ids: {dup}")
    articles.sort(key=lambda a: a["id"])

    # related articles: shared related measurements (measurement articles link back to articles citing them)
    by_m = defaultdict(set)
    for a in articles:
        for m in a["related_measurements"]:
            by_m[m].add(a["id"])
    for a in articles:
        score = Counter()
        for m in a["related_measurements"]:
            for other in by_m[m]:
                if other != a["id"]:
                    score[other] += 1
        a["related_articles"] = [k for k, _ in sorted(score.items(), key=lambda kv: (-kv[1], kv[0]))[:8]]
        a["word_count"] = len(re.findall(r"\w+", a["body_markdown"]))

    inputs = sorted({a["source_file"] for a in articles} | {rel(p) for p in src.files}
                    | {"registry/landmark_map.yaml", "registry/community_measurements.yaml"})
    input_hashes = [{"path": p, "sha256": sha256_bytes((ROOT / p).read_bytes())} for p in inputs]
    cats = Counter(a["category"] for a in articles)
    index = {
        "format": FORMAT,
        "build": {"builder": "scripts/build_knowledge.py", "builder_version": BUILDER_VERSION,
                  "inputs_sha256": sha256_bytes(json.dumps(input_hashes, sort_keys=True).encode()),
                  "inputs": input_hashes, "n_articles": len(articles),
                  "n_sources_cited": len(src.used)},
        "evidence_classes": EVIDENCE_CLASSES,
        "categories": [{"id": c, "title": CATEGORIES.get(c, c.replace("_", " ").capitalize()), "n_articles": cats[c]}
                       for c in sorted(cats)],
        "articles": articles,
    }
    sources_doc = {"format": "aesthetica.sources/1",
                   "note": "All citation records from research/*/sources.json (plain and 'area:id' keys) plus the "
                           "internal references used by the knowledge base; used by aesthetica.report when the "
                           "research tree is not installed.",
                   "sources": {k: src.table[k] for k in sorted(src.table)} | {k: v for k, v in sorted(src.used.items())
                                                                              if k not in src.table}}
    search = build_search(articles)

    def dump(o):
        return (json.dumps(o, ensure_ascii=False, indent=1, sort_keys=False) + "\n").encode("utf-8")
    return {"index.json": dump(index), "search_index.json": (json.dumps(search, ensure_ascii=False,
                                                                        separators=(",", ":")) + "\n").encode("utf-8"),
            "sources.json": dump(sources_doc)}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out", default=str(ROOT / "knowledge"))
    ap.add_argument("--check", action="store_true", help="verify that the files in --out are up to date")
    a = ap.parse_args(argv)
    try:
        files = build()
    except BuildError as e:
        print(f"build_knowledge: FAILED\n{e}", file=sys.stderr)
        return 1
    out = Path(a.out)
    if a.check:
        stale = [n for n, b in files.items() if not (out / n).is_file() or (out / n).read_bytes() != b]
        if stale:
            print(f"build_knowledge: stale files in {out}: {', '.join(stale)}", file=sys.stderr)
            return 1
        print("build_knowledge: up to date")
        return 0
    out.mkdir(parents=True, exist_ok=True)
    for n, b in files.items():
        tmp = out / (n + ".tmp")
        tmp.write_bytes(b)
        tmp.replace(out / n)
    idx = json.loads(files["index.json"])
    print(f"build_knowledge: {idx['build']['n_articles']} articles, {idx['build']['n_sources_cited']} cited sources, "
          f"{json.loads(files['search_index.json'])['n_terms']} search terms -> {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
