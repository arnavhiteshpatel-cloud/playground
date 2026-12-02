"""Tests for the offline knowledge base build (scripts/build_knowledge.py -> knowledge/)."""
from __future__ import annotations

import importlib.util
import json
import re
import shutil
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "build_knowledge.py"


def _load_builder(name="build_knowledge_under_test"):
    spec = importlib.util.spec_from_file_location(name, SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def built():
    bk = _load_builder()
    files = bk.build()
    return bk, files, json.loads(files["index.json"]), json.loads(files["search_index.json"])


def test_build_is_deterministic(built):
    bk, files, _, _ = built
    again = bk.build()
    assert set(again) == set(files)
    for name in files:
        assert again[name] == files[name], f"{name} differs between two builds"


def test_committed_knowledge_is_up_to_date(built):
    _, files, _, _ = built
    kdir = ROOT / "knowledge"
    stale = [n for n, b in files.items() if not (kdir / n).is_file() or (kdir / n).read_bytes() != b]
    assert not stale, f"knowledge/ is stale ({stale}); run: python scripts/build_knowledge.py"


def test_articles_and_coverage(built):
    _, _, idx, _ = built
    arts = idx["articles"]
    ids = [a["id"] for a in arts]
    assert ids == sorted(ids) and len(ids) == len(set(ids)) == idx["build"]["n_articles"]
    specs = yaml.safe_load((ROOT / "registry/measurements.yaml").read_text())["measurements"]
    assert {f"measurement/{m['id']}" for m in specs} <= set(ids)          # every measurement explained
    enc = {f"improvement/{p.stem}" for p in (ROOT / "research/improvement/encyclopedia").glob("*.md")}
    extra = {f"extra/{p.stem}" for p in (ROOT / "research/encyclopedia_extra").glob("*.md")}
    assert enc <= set(ids) and extra <= set(ids)
    for topic in ("looksmaxxing-terminology-and-history", "rating-scales-and-tier-systems",
                  "attractiveness-research-overview", "facial-anatomy-and-landmarks", "photography-and-perspective",
                  "how-aesthetica-handles-imperfect-photos", "methodological-disagreements", "common-misconceptions",
                  "limitations-of-photographic-analysis", "privacy-and-local-processing"):
        assert f"extra/{topic}" in ids
    mids = {m["id"] for m in specs}
    cats = {c["id"] for c in idx["categories"]}
    for a in arts:
        assert a["title"] and a["body_markdown"].strip() and a["category"] in cats
        assert all(1 <= c <= 5 for c in a["evidence_classes"])
        assert set(a["related_measurements"]) <= mids
        assert set(a["related_articles"]) <= set(ids)


def test_user_documents_are_articles(built):
    """docs/*.md listed in DOC_ARTICLES appear as Encyclopedia articles with their full text (methodology: summary
    section only), without relative links the app cannot open."""
    bk, _, idx, _ = built
    arts = {a["id"]: a for a in idx["articles"]}
    assert {"docs/user-manual", "docs/methodology-summary", "docs/privacy",
            "docs/photographic-robustness"} <= set(arts)
    for path, slug, category, section, _title in bk.DOC_ARTICLES:
        a = arts[f"docs/{slug}"]
        assert a["category"] == category and a["source_file"] == path and not a["generated"]
        assert a["title"] and a["summary"] and len(a["body_markdown"]) > 1000
        assert "<a id=" not in a["body_markdown"]
        assert not re.search(r"\]\((?!https?://|mailto:)", a["body_markdown"]), f"relative link left in {path}"
        if section is None:
            first_h2 = re.search(r"^## .+$", (ROOT / path).read_text(encoding="utf-8"), flags=re.M).group(0)
            assert first_h2 in a["body_markdown"]
    meth = arts["docs/methodology-summary"]["body_markdown"]
    assert "score10 = 5 + z" in meth and not re.search(r"^## 1\.", meth, flags=re.M)


def test_missing_doc_section_fails_loudly(monkeypatch):
    bk = _load_builder("build_knowledge_doc_section")
    monkeypatch.setattr(bk, "DOC_ARTICLES", (("docs/METHODOLOGY.md", "x", "methodology", "99. No such section", "X"),))
    with pytest.raises(bk.BuildError, match="No such section"):
        bk.build()


def test_every_citation_resolved_to_full_citation(built):
    bk, _, idx, _ = built
    for a in idx["articles"]:
        have = {s["id"] for s in a["sources"]}
        for s in a["sources"]:
            assert s["citation"] and len(s["citation"]) > 10, (a["id"], s)
        if not a["generated"]:
            for cid in bk.inline_citations(a["body_markdown"]):
                assert cid in have, f"{a['id']}: inline citation {cid} not in resolved sources"
    hand = [a for a in idx["articles"] if a["id"].startswith("extra/")]
    assert all(len(a["sources"]) >= 3 for a in hand if a["slug"] != "privacy-and-local-processing")


def test_unresolved_citation_fails_loudly(tmp_path, capsys):
    """A citation id that is in no sources.json must make the build fail and be listed."""
    root = tmp_path / "repo"
    for rel in ("registry/measurements.yaml", "registry/landmark_map.yaml", "registry/community_measurements.yaml",
                "registry/terminology.yaml", "research/science/evidence.yaml", "research/science/_notes.md"):
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / rel, root / rel)
    for f in (ROOT / "research").glob("*/sources.json"):
        (root / "research" / f.parent.name).mkdir(parents=True, exist_ok=True)
        shutil.copy(f, root / "research" / f.parent.name / "sources.json")
    shutil.copytree(ROOT / "research/community/notes", root / "research/community/notes")
    (root / "research/improvement/encyclopedia").mkdir(parents=True, exist_ok=True)
    extra = root / "research/encyclopedia_extra"
    extra.mkdir(parents=True)
    (extra / "bad.md").write_text("---\ntitle: Bad\ncategory: science\nevidence_classes: [2]\n"
                                  "sources: [ward_2018, no_such_source_2099]\n---\n\n# Bad\n\nText [also_missing_x].\n")
    bk = _load_builder("build_knowledge_bad")
    bk.ROOT = root
    rc = bk.main(["--out", str(tmp_path / "out")])
    err = capsys.readouterr().err
    assert rc == 1
    assert "no_such_source_2099" in err and "also_missing_x" in err and "extra/bad" in err
    assert "ward_2018" not in err.split("extra/bad:")[1].splitlines()[0]
    assert not (tmp_path / "out" / "index.json").exists()


def test_search_index_format_and_ranking(built):
    bk, _, idx, s = built
    assert s["format"] == "aesthetica.knowledge.search/1"
    assert s["docs"] == [a["id"] for a in idx["articles"]]
    assert list(s["terms"]) == sorted(s["terms"]) and s["n_terms"] == len(s["terms"])
    assert set(s["tokenizer"]["stopwords"]) == set(bk.STOPWORDS)

    def query(q):
        sc = {}
        for t in bk.tokenize(q):
            for d, w in s["terms"].get(t, []):
                sc[d] = sc.get(d, 0) + w
        return [s["docs"][d] for d, _ in sorted(sc.items(), key=lambda kv: -kv[1])]
    assert "extra/common-misconceptions" in query("golden ratio")[:3]
    assert query("canthal tilt")[0] == "measurement/canthal_tilt_deg"
    assert "extra/privacy-and-local-processing" == query("privacy exif gps")[0]
    assert bk.tokenize("Canthal-Tilt ÉSR") == ["canthal", "tilt", "esr"]


def test_glossary_excludes_offensive_and_do_not_use_terms(built):
    _, _, idx, _ = built
    g = next(a for a in idx["articles"] if a["id"] == "glossary/community-vocabulary")
    terms = yaml.safe_load((ROOT / "registry/terminology.yaml").read_text())["terms"]
    bold = set(re.findall(r"^\*\*(.+?)\*\*", g["body_markdown"], flags=re.M))
    for t in terms:
        if t.get("offensive") or t.get("app_usage") in ("do_not_use", "internal_only"):
            assert t["term"] not in bold, t["term"]
    assert bold, "glossary empty"


def test_knowledge_sources_table_supports_report_fallback(built, monkeypatch, tmp_path):
    _, files, _, _ = built
    kdir = tmp_path / "knowledge"
    kdir.mkdir()
    (kdir / "sources.json").write_bytes(files["sources.json"])
    from aesthetica.report import sources as rs
    monkeypatch.setenv("AESTHETICA_RESEARCH", str(tmp_path / "no_research_here"))
    monkeypatch.setenv("AESTHETICA_KNOWLEDGE", str(kdir))
    rec = rs.source_table(refresh=True).get("rhodes2006")
    assert rec and "Rhodes" in rec["citation"]
    rs.source_table(refresh=True)  # restore cache for other tests
    monkeypatch.undo()
    rs.source_table(refresh=True)
