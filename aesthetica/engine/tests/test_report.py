"""Tests for aesthetica.report: PDF / HTML / JSON exports from a real pipeline result, privacy controls,
missing / partial sections, source resolution and the JSON-RPC `export` dispatch."""
from __future__ import annotations

import copy
import hashlib
import io as pyio
import json
import re
import shutil
import time
from pathlib import Path

import pytest
from PIL import Image

from aesthetica.paths import repo_root
from aesthetica.report import ExportError, PrivacyError, build_model, export, export_html, export_json, export_pdf
from aesthetica.report.privacy import Privacy, apply_privacy
from aesthetica.report.sources import resolve, resolve_many

EXIF_STRINGS = ("AcmeCam", "ZX-Proto 9", "PhotoTweak 3.1", "2024:05:17 10:11:12")
SRC_NAME = "holiday_selfie_original.jpg"


def _model_ok():
    try:
        import os
        from aesthetica.detect.landmarker import _resolve_model
        return os.path.exists(_resolve_model())
    except Exception:
        return False


needs_model = pytest.mark.skipif(not _model_ok(), reason="face_landmarker.task not installed")


def _face_image() -> Image.Image:
    dev = repo_root() / "data/dev_faces/tpdne_1.jpg"   # synthetic (StyleGAN) dev face, never copied anywhere tracked
    if dev.is_file():
        return Image.open(dev).convert("RGB")
    from aesthetica.detect._selftest_image import jpeg_bytes
    return Image.open(pyio.BytesIO(jpeg_bytes())).convert("RGB")


def _with_exif(img: Image.Image, path: Path):
    ex = Image.Exif()
    ex[0x010F] = EXIF_STRINGS[0]          # Make
    ex[0x0110] = EXIF_STRINGS[1]          # Model
    ex[0x0131] = EXIF_STRINGS[2]          # Software
    ex[0x0132] = EXIF_STRINGS[3]          # DateTime
    img.save(path, "JPEG", quality=93, exif=ex.tobytes())


@pytest.fixture(scope="module")
def analysis(tmp_path_factory):
    """Run the real pipeline once on a synthetic face carrying EXIF; place the photo where the app keeps inputs."""
    if not _model_ok():
        pytest.skip("face_landmarker.task not installed")
    from aesthetica.pipeline import analyze
    base = tmp_path_factory.mktemp("report")
    src = base / SRC_NAME
    _with_exif(_face_image(), src)
    adir = base / "analysis"
    res = analyze([str(src)], {"output_dir": str(adir), "tta": 2})
    assert res["inputs"][0]["face_detected"], "test face not detected"
    (adir / "inputs").mkdir(exist_ok=True)
    shutil.copy(src, adir / "inputs" / "img0.jpg")
    return {"dir": adir, "result": json.loads((adir / "result.json").read_text()), "src": src,
            "sha": hashlib.sha256(src.read_bytes()).hexdigest()}


# ------------------------------------------------------------------------------------------------ helpers
def _pdf_text(path) -> str:
    try:
        from pypdf import PdfReader
    except ImportError:
        import subprocess
        if shutil.which("pdftotext") is None:
            pytest.skip("neither pypdf nor pdftotext available")
        return subprocess.run(["pdftotext", str(path), "-"], capture_output=True, text=True).stdout
    r = PdfReader(str(path))
    return "\n".join((p.extract_text() or "") for p in r.pages)


def _pdf_image_count(path) -> int:
    from pypdf import PdfReader
    n = 0
    for page in PdfReader(str(path)).pages:
        xo = (page.get("/Resources") or {}).get("/XObject") or {}
        for k in xo:
            if xo[k].get_object().get("/Subtype") == "/Image":
                n += 1
    return n


def _pdf_image_streams(path) -> list[bytes]:
    from pypdf import PdfReader
    out = []
    for page in PdfReader(str(path)).pages:
        xo = (page.get("/Resources") or {}).get("/XObject") or {}
        for k in xo:
            o = xo[k].get_object()
            if o.get("/Subtype") == "/Image":
                out.append(o._data)  # raw (DCT) bytes
    return out


def _html_images(html: str) -> list[bytes]:
    import base64
    return [base64.b64decode(m) for m in re.findall(r"data:image/[a-z]+;base64,([A-Za-z0-9+/=]+)", html)]


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s)


# ------------------------------------------------------------------------------------------------ exports
@needs_model
def test_export_all_formats_from_real_result(analysis, tmp_path):
    adir = str(analysis["dir"])
    pdf = export(adir, "pdf", {"include_photos": True}, output_path=str(tmp_path / "r.pdf"))
    html = export(adir, "html", {"include_photos": True}, output_path=str(tmp_path / "r.html"))
    js = export(adir, "json", None, output_path=str(tmp_path / "r.json"))
    assert Path(pdf).read_bytes()[:5] == b"%PDF-"
    from pypdf import PdfReader
    assert len(PdfReader(pdf).pages) >= 6
    text = _norm(_pdf_text(pdf))
    for heading in ("Facial analysis report", "Photos, landmarks", "Input quality", "Retake guidance",
                    "Regional analysis", "Recommendations", "Limitations", "Methodology", "Provenance", "Sources"):
        assert heading in text, heading
    # the current pipeline has no aesthetics module: the score must be explicitly withheld, never a placeholder
    if analysis["result"]["assessment"]["overall"].get("score") is None:
        assert "Score withheld" in text
    # a real measurement appears with its value
    m = next(x for x in analysis["result"]["measurements"] if x.get("value") is not None)
    assert m["name"].split(" (")[0][:20] in text
    assert _pdf_image_count(pdf) >= 2           # photo figures embedded (photos included)
    h = Path(html).read_text()
    assert h.startswith("<!DOCTYPE html>")
    assert "Score withheld" in h or "Overall estimate" in h
    assert not re.search(r"<(script|link|iframe)\b", h, re.I)
    assert not re.search(r"""(src|href)\s*=\s*["']https?:""", h, re.I)   # fully self-contained
    assert "data:image/jpeg;base64," in h
    d = json.loads(Path(js).read_text(), parse_constant=lambda c: (_ for _ in ()).throw(ValueError(c)))
    assert d["export_schema"] == "aesthetica.export/1"
    assert d["analysis"]["analysis_id"] == analysis["result"]["analysis_id"]
    assert set(d["privacy"]) >= {"include_photos", "include_exif", "include_landmarks", "removed"}
    assert d["unresolved_source_ids"] == []


@needs_model
def test_default_output_location_and_atomicity(analysis):
    p = Path(export(str(analysis["dir"]), "json"))
    assert p.parent == (analysis["dir"] / "exports").resolve() and p.suffix == ".json"
    assert not list(p.parent.glob("*.tmp"))


@needs_model
def test_exclude_photos_removes_all_face_imagery(analysis, tmp_path):
    pv = {"include_photos": False, "include_landmarks": True}
    pdf = export_pdf(analysis["result"], analysis["dir"], pv, tmp_path / "np.pdf")
    html = export_html(analysis["result"], analysis["dir"], pv, tmp_path / "np.html")
    js = export_json(analysis["result"], analysis["dir"], pv, tmp_path / "np.json")
    assert _pdf_image_count(pdf) == 0
    raw = Path(pdf).read_bytes()
    assert b"/Subtype /Image" not in raw and b"/DCTDecode" not in raw
    h = Path(html).read_text()
    assert "data:image" not in h and "<img" not in h and "<image" not in h
    assert "excluded from this export" in h
    d = json.loads(Path(js).read_text())
    assert all(v == [] for v in d["analysis"]["artifacts"].values())
    assert "base64" not in Path(js).read_text()
    M = build_model(analysis["result"], analysis["dir"], pv)
    assert M["photos"] == []


@needs_model
def test_exif_excluded_by_default_and_included_on_request(analysis, tmp_path):
    res = analysis["result"]
    assert res["inputs"][0]["exif"].get("make") == EXIF_STRINGS[0]   # the pipeline really read the EXIF
    pdf = export_pdf(res, analysis["dir"], {"include_photos": True}, tmp_path / "ne.pdf")
    html = export_html(res, analysis["dir"], {"include_photos": True}, tmp_path / "ne.html")
    js = export_json(res, analysis["dir"], {"include_photos": True}, tmp_path / "ne.json")
    texts = {"pdf": _pdf_text(pdf), "html": Path(html).read_text(), "json": Path(js).read_text()}
    for fmt, t in texts.items():
        for s in EXIF_STRINGS:
            assert s not in t, f"EXIF value {s!r} leaked into {fmt}"
        assert analysis["sha"] not in t, f"file hash leaked into {fmt}"
    assert "exif" not in json.loads(texts["json"])["analysis"]["inputs"][0]
    # embedded images are re-encoded: no EXIF / APP1 segment, no original bytes
    imgs = _pdf_image_streams(pdf) + _html_images(texts["html"])
    assert imgs
    for b in imgs:
        assert b"Exif" not in b and EXIF_STRINGS[0].encode() not in b
    # positive control: include_exif really includes it
    js2 = export_json(res, analysis["dir"], {"include_exif": True}, tmp_path / "e.json")
    pdf2 = export_pdf(res, analysis["dir"], {"include_exif": True}, tmp_path / "e.pdf")
    assert EXIF_STRINGS[0] in Path(js2).read_text() and EXIF_STRINGS[0] in _pdf_text(pdf2)
    for b in _pdf_image_streams(pdf2):   # photos never carry metadata, whatever the setting
        assert b"Exif" not in b


@needs_model
def test_exif_strings_redacted_inside_messages(analysis):
    res = copy.deepcopy(analysis["result"])
    res["inputs"][0]["quality"]["issues"].append(
        {"id": "integrity.edited_metadata", "type": "integrity.edited_metadata", "severity": "minor",
         "detection": "suspected", "evidence": {"software": EXIF_STRINGS[2]}, "affected_regions": ["skin"],
         "affected_measurements": [], "correction": {"performed": False},
         "impact": f"Software tag says {EXIF_STRINGS[2]} on a {EXIF_STRINGS[1]}"})
    filt, removed = apply_privacy(res, Privacy())
    blob = json.dumps(filt)
    for s in EXIF_STRINGS:
        assert s not in blob
    assert "inputs[].exif" in removed


def test_absolute_paths_never_exported(tmp_path):
    r = {"analysis_id": "p", "status": "insufficient", "inputs": [
        {"input_id": "img0", "source_name": "me.jpg", "face_detected": False,
         "reasons": ["not_found: /Users/alice/Pictures/Private Album/me.jpg"],
         "error": {"message": "cannot read C:\\Users\\bob\\Desktop\\me.jpg"}}],
         "limitations": ["img0 (/home/carol/photos/me.jpg) not analysed"], "result_path": "/Users/alice/lib/result.json"}
    for fn, ext in ((export_json, "json"), (export_html, "html"), (export_pdf, "pdf")):
        p = fn(r, None, {}, tmp_path / f"p.{ext}")
        txt = _pdf_text(p) if ext == "pdf" else Path(p).read_text()
        for who in ("alice", "bob", "carol", "Private Album"):
            assert who not in txt, (ext, who)
    filt, removed = apply_privacy(r, Privacy())
    assert "me.jpg" in json.dumps(filt) and "absolute file paths shortened to file names" in removed


@needs_model
def test_exclude_landmarks(analysis, tmp_path):
    pv = {"include_landmarks": False}
    js = export_json(analysis["result"], analysis["dir"], pv, tmp_path / "nl.json")
    inp = json.loads(Path(js).read_text())["analysis"]["inputs"][0]
    assert "landmarks" not in inp and "landmark_sd" not in inp and "visibility" not in inp
    html = Path(export_html(analysis["result"], analysis["dir"], pv, tmp_path / "nl.html")).read_text()
    assert "<polyline" not in html and "data:image" in html      # plain photo, no overlays
    M = build_model(analysis["result"], analysis["dir"], pv)
    figs = M["photos"][0]["figures"]
    assert [f["key"] for f in figs] == ["photo"] and not figs[0]["items"] and not figs[0]["contours"]
    # with landmarks: overlays with numbered measurement construction lines exist
    M2 = build_model(analysis["result"], analysis["dir"], {})
    assert any(f["items"] for f in M2["photos"][0]["figures"])


@needs_model
def test_source_names_can_be_hidden(analysis, tmp_path):
    pv = {"include_source_names": False}
    outs = [export_pdf(analysis["result"], analysis["dir"], pv, tmp_path / "s.pdf"),
            export_html(analysis["result"], analysis["dir"], pv, tmp_path / "s.html"),
            export_json(analysis["result"], analysis["dir"], pv, tmp_path / "s.json")]
    assert SRC_NAME not in _pdf_text(outs[0])
    assert SRC_NAME not in Path(outs[1]).read_text() and SRC_NAME not in Path(outs[2]).read_text()
    assert "Photo 1" in Path(outs[2]).read_text()


@needs_model
def test_privacy_validation_and_bad_requests(analysis):
    with pytest.raises(PrivacyError):
        export(str(analysis["dir"]), "pdf", {"include_photo": False})       # typo must not fall back to defaults
    with pytest.raises(PrivacyError):
        export(str(analysis["dir"]), "pdf", {"include_photos": "no"})
    with pytest.raises(ExportError):
        export(str(analysis["dir"]), "docx")
    with pytest.raises(ExportError):
        export(str(analysis["dir"] / "missing"), "json")
    with pytest.raises(ExportError):
        export(None, "json")


@needs_model
def test_photo_missing_is_reported_not_faked(analysis, tmp_path):
    adir = tmp_path / "copy"
    shutil.copytree(analysis["dir"], adir)
    shutil.rmtree(adir / "inputs")
    shutil.rmtree(adir / "artifacts")
    M = build_model(json.loads((adir / "result.json").read_text()), adir, {})
    assert M["photos"] == [] and "not found" in (M["photo_note"] or "")
    assert Path(export(str(adir), "pdf")).is_file()


# ------------------------------------------------------------------------------------------------ partial / full results
def _minimal_result(**kw):
    r = {"schema_version": "1.0", "analysis_id": "00000000-test", "status": "insufficient", "inputs": [],
         "measurements": [], "regions": [], "assessment": None, "guidance": [], "recommendations": [],
         "limitations": ["no analysable face: img0: no face detected"]}
    r.update(kw)
    return r


@pytest.mark.parametrize("result", [
    _minimal_result(),
    {"analysis_id": "bare"},                                              # nearly everything missing
    _minimal_result(status="partial", inputs=[{"input_id": "img0", "face_detected": True, "selected": True,
                                               "quality": {"issues": "garbage"}, "pose": None}],
                    measurements=[{"id": "fwhr", "value": None, "status": "not_measurable", "reasons": ["occluded"]},
                                  {"id": "unknown_metric_x", "value": 1.0, "sd": None}]),
])
def test_missing_and_partial_sections_render(result, tmp_path):
    for fn, ext in ((export_pdf, "pdf"), (export_html, "html"), (export_json, "json")):
        p = fn(result, None, {}, tmp_path / f"m.{ext}")
        assert Path(p).stat().st_size > 500
    text = _pdf_text(tmp_path / "m.pdf")
    assert "Score withheld" in text and "Not available" in text
    M = build_model(result, None, {})
    assert M["overview"]["score"]["state"] == "withheld"


def _full(result: dict) -> dict:
    r = copy.deepcopy(result)
    mids = [m["id"] for m in r["measurements"] if m.get("value") is not None][:3]
    r["status"] = "complete"
    r["options"]["frameworks"] = ["aesthetica_score10"]
    r["assessment"] = {
        "status": "complete",
        "overall": {"score": 6.37, "interval": [5.61, 7.02], "scale_id": "score10", "confidence_label": "moderate",
                    "basis": "TEST FIXTURE panel", "withheld_reason": None},
        "components": [], "frameworks": [{"framework_id": "aesthetica_score10", "name": "Aesthetica 1-10 (test)",
                                          "score": 6.37, "interval": [5.61, 7.02], "tier": "Above average",
                                          "tier_probabilities": {"Average": 0.31, "Above average": 0.58,
                                                                 "Very attractive": 0.11}, "notes": "fixture"}],
        "strengths": [{"title": "Fixture strength Alpha", "explanation": "x", "basis": mids, "confidence": "moderate"}],
        "weaker_points": [], "interactions": [{"title": "Fixture interaction Beta", "explanation": "y",
                                               "regions": ["eyes", "brows"], "basis": mids}],
        "explanation_trace": [], "sensitivity": {}, "limitations": ["fixture limitation"]}
    r["regions"] = [{"id": "eyes", "name": "Eyes", "reliability": "high",
                     "observations": [{"text": "Fixture observation Gamma", "basis_measurements": mids,
                                       "evidence_class": 1, "certainty": "high"}], "summary": "Fixture summary"}]
    r["guidance"] = [{"priority": 1, "title": "Fixture retake Delta", "instruction": "Step back to 2 m",
                      "rationale": "perspective", "issue_ids": [i["id"] for i in r["inputs"][0]["quality"]["issues"][:1]],
                      "kind": "measured_adjustment", "expected_benefit": "less nose magnification"}]
    r["recommendations"] = [{"rule_id": "photo.distance", "title": "Fixture recommendation Epsilon", "domain": "photo",
                             "category": "photo_presentation", "priority_tier": "high",
                             "proposed_change": "Use the rear camera", "rationale": "r",
                             "evidence": {"class": 1, "summary": "optics", "source_ids": ["ward_2018"]},
                             "limitations": "l", "cost": {"range_usd": [0, 0], "basis": "no_cost"}, "effort": "low",
                             "maintenance": "low", "reversibility": "fully", "risks": "none", "confidence": "high",
                             "steps": ["one", "two"]}]
    return r


@needs_model
def test_full_result_sections(analysis, tmp_path):
    r = _full(analysis["result"])
    pdf = export_pdf(r, analysis["dir"], {}, tmp_path / "full.pdf")
    t = _norm(_pdf_text(pdf))
    for s in ("6.4", "5.6 to 7.0", "Above average", "58%", "Fixture strength Alpha", "Fixture interaction Beta",
              "Fixture observation Gamma", "Fixture retake Delta", "Fixture recommendation Epsilon", "Free"):
        assert s in t, s
    assert "Score withheld" not in t
    h = Path(export_html(r, analysis["dir"], {}, tmp_path / "full.html")).read_text()
    assert "Fixture recommendation Epsilon" in h and "Above average" in h
    M = build_model(r, analysis["dir"], {})
    assert M["captures"][0]["issues"][0]["instruction_source"] in ("personalised", "general")
    assert any(i["instruction_source"] == "personalised" for i in M["captures"][0]["issues"])
    # a withheld score is never shown even if a number is present
    r2 = copy.deepcopy(r)
    r2["assessment"]["overall"]["withheld_reason"] = "test: photo evidence insufficient"
    M2 = build_model(r2, analysis["dir"], {})
    assert M2["overview"]["score"] == {"state": "withheld", "reason": "test: photo evidence insufficient"}


# ------------------------------------------------------------------------------------------------ sources
def test_source_resolution():
    assert resolve("ward_2018")["citation"].startswith("Brittany Ward")
    assert resolve("science:rhodes2006") is not None
    assert resolve("registry/community_measurements.yaml#fwhr") is not None
    assert resolve("registry/community_measurements.yaml#no_such_metric") is None
    assert resolve("definitely_not_a_source_2099") is None
    ok, bad = resolve_many(["ward_2018", "nope_x", "ward_2018"])
    assert len(ok) == 1 and bad == ["nope_x"]


@needs_model
def test_report_sources_resolve(analysis):
    M = build_model(analysis["result"], analysis["dir"], {})
    assert M["sources"] and M["unresolved_sources"] == []


# ------------------------------------------------------------------------------------------------ JSON-RPC
@needs_model
def test_server_export_dispatch(analysis):
    from aesthetica.server import Server

    class Sink(pyio.StringIO):
        def messages(self):
            return [json.loads(x) for x in self.getvalue().splitlines() if x.strip()]
    out = Sink()
    srv = Server(rx=pyio.StringIO(""), tx=out)
    req = {"jsonrpc": "2.0", "id": "e1", "method": "export",
           "params": {"analysis_dir": str(analysis["dir"]), "format": "html",
                      "privacy": {"include_photos": False, "include_exif": False}}}
    srv.handle_line(json.dumps(req))
    srv.handle_line(json.dumps({"jsonrpc": "2.0", "id": "e2", "method": "export",
                                "params": {"analysis_dir": str(analysis["dir"]), "format": "pdf",
                                           "privacy": {"bogus": True}}}))
    t0 = time.time()
    while srv._jobs and time.time() - t0 < 120:
        time.sleep(0.05)
    srv._pool.shutdown(wait=True)
    msgs = {m.get("id"): m for m in out.messages()}
    path = msgs["e1"]["result"]
    assert isinstance(path, str) and Path(path).is_file() and "data:image" not in Path(path).read_text()
    assert msgs["e2"]["error"]["code"] in (-32602, -32603) and "bogus" in msgs["e2"]["error"]["message"]
