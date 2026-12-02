"""Regression tests for the adversarial audit (research/reviews/adversarial_audit_v1.md).

Each test names the finding id it guards. They are deliberately cheap: no MediaPipe/SigLIP inference except where a
finding can only be reproduced end to end.
"""
from __future__ import annotations

import io as pyio
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import numpy as np
import pytest

from aesthetica.server import Server


# ---------------------------------------------------------------------------------------------- JSON-RPC server
class _Sink(pyio.StringIO):
    def messages(self):
        return [json.loads(x) for x in self.getvalue().splitlines() if x.strip()]


def _server():
    out = _Sink()
    return Server(rx=pyio.StringIO(""), tx=out), out


def _wait(srv: Server, timeout=60.0):
    t0 = time.time()
    while srv._jobs and time.time() - t0 < timeout:
        time.sleep(0.02)
    srv._pool.shutdown(wait=True)


def test_A01_deeply_nested_json_does_not_kill_server():
    srv, out = _server()
    hostile = '{"jsonrpc":"2.0","id":1,"method":"ping","params":{"a":' + "[" * 200_000 + "]" * 200_000 + "}}"
    srv.handle_line(hostile)                                     # used to raise RecursionError out of serve_forever
    srv.handle_line('{"jsonrpc":"2.0","id":2,"method":"ping"}')
    _wait(srv)
    msgs = out.messages()
    assert msgs[0]["error"]["code"] == -32700
    assert [m for m in msgs if m.get("id") == 2][0]["result"]["schema_version"]


def test_A01_serve_forever_survives_hostile_line_end_to_end():
    lines = ['{"jsonrpc":"2.0","id":1,"method":"ping","params":{"a":' + "[" * 100_000 + "]" * 100_000 + "}}",
             '{"jsonrpc":"2.0","id":2,"method":"ping"}']
    rx = pyio.StringIO("\n".join(lines) + "\n")
    out = _Sink()
    assert Server(rx=rx, tx=out).serve_forever() == 0
    ids = [m.get("id") for m in out.messages()]
    assert 2 in ids


def test_A02_non_scalar_ids_rejected_cleanly():
    srv, out = _server()
    srv.handle_line('{"jsonrpc":"2.0","id":{"a":1},"method":"analyze","params":{"inputs":[]}}')
    srv.handle_line('{"jsonrpc":"2.0","id":[1],"method":"ping"}')
    srv.handle_line('{"jsonrpc":"2.0","id":true,"method":"ping"}')
    srv.handle_line('{"jsonrpc":"2.0","id":7,"method":"ping"}')
    _wait(srv)
    msgs = out.messages()
    assert [m["error"]["code"] for m in msgs[:3]] == [-32600, -32600, -32600]
    assert all(m["id"] is None for m in msgs[:3])
    assert msgs[3]["id"] == 7 and "result" in msgs[3]


def test_A03_invalid_utf8_on_stdin_does_not_kill_engine():
    """The app launches the engine with PYTHONIOENCODING=utf-8 (strict decoding)."""
    data = b'{"jsonrpc":"2.0","id":1,"method":"ping","x":"\xff\xfe"}\n{"jsonrpc":"2.0","id":2,"method":"ping"}\n' \
           b'{"jsonrpc":"2.0","id":3,"method":"shutdown"}\n'
    env = dict(os.environ, PYTHONIOENCODING="utf-8", LANG="en_US.UTF-8", GLOG_minloglevel="2")
    p = subprocess.run([sys.executable, "-m", "aesthetica", "serve"], input=data, capture_output=True, timeout=120,
                       env=env, cwd=str(Path(__file__).resolve().parents[1]))
    assert p.returncode == 0, p.stderr[-1500:]
    ids = [json.loads(x).get("id") for x in p.stdout.decode().splitlines() if x.strip()]
    assert 2 in ids and 3 in ids


def test_A08_bad_export_and_dispatch_params_are_invalid_params(tmp_path):
    srv, out = _server()
    srv.handle_line(json.dumps({"jsonrpc": "2.0", "id": 1, "method": "export",
                                "params": {"analysis_dir": str(tmp_path), "format": "exe"}}))
    srv.handle_line(json.dumps({"jsonrpc": "2.0", "id": 2, "method": "export",
                                "params": {"analysis_dir": str(tmp_path), "bogus": 1}}))
    srv.handle_line(json.dumps({"jsonrpc": "2.0", "id": 3, "method": "export",
                                "params": {"analysis_dir": str(tmp_path), "privacy": {"include_gps": True}}}))
    _wait(srv)
    msgs = {m["id"]: m for m in out.messages()}
    assert msgs[1]["error"]["code"] == -32602
    assert msgs[2]["error"]["code"] == -32602
    assert msgs[3]["error"]["code"] == -32602


# ---------------------------------------------------------------------------------------------- path traversal
@pytest.mark.parametrize("bad_id", ["../../ESCAPED", "/tmp/ESCAPED_ABS", "..", "a/b", "img0/../../x", ""])
def test_A04_simulate_input_id_cannot_escape_analysis_dir(tmp_path, bad_id):
    from aesthetica.simulate import simulate
    from aesthetica.simulate.errors import SimulationParamError
    adir = tmp_path / "deep" / "analysis"
    adir.mkdir(parents=True)
    (adir / "result.json").write_text('{"inputs": []}')
    before = {p for p in tmp_path.rglob("*")}
    with pytest.raises(SimulationParamError):
        simulate(analysis_dir=str(adir), input_id=bad_id, kind="hair_colour", params={"preset": "auburn"},
                 source_path=str(tmp_path / "nonexistent.jpg"))
    assert {p for p in tmp_path.rglob("*")} == before
    assert not list(Path("/tmp").glob("ESCAPED_ABS*"))


def test_A05_export_default_name_cannot_escape_exports(tmp_path):
    from aesthetica.report import _default_path
    for aid in ("/../../x", "../../..", "..\\..\\x", "a/../b", "∕∕x"):
        p = _default_path(tmp_path, {"analysis_id": aid}, "pdf")
        assert p.parent == tmp_path / "exports", (aid, p)
        assert p.resolve().parent == (tmp_path / "exports").resolve()
    assert _default_path(tmp_path, {"analysis_id": "4609b80d-feb0"}, "json").name == "aesthetica_report_4609b80d.json"


# ---------------------------------------------------------------------------------------------- withholding
def _scorable_input(**over) -> dict:
    inp = {"input_id": "img0", "face_detected": True, "landmarks": [[0.0, 0.0, 0.0]] * 478,
           "pose": {"yaw": 2.0, "pitch": 1.0, "off_axis_deg": 2.2, "view_class": "frontal"},
           "expression": {"state": "neutral"}, "quality": {"overall_label": "good", "issues": []},
           "region_reliability": {r: {"score": 0.95, "label": "high", "reasons": []}
                                  for r in ("eyes", "brows", "nose", "lips", "chin", "jaw", "cheekbones", "forehead")},
           "detection": {"other_faces": []}}
    inp.update(over)
    return inp


def test_eligibility_baseline_input_is_scorable():
    from aesthetica.aesthetics.assess import eligibility, load_model
    cfg, _ = load_model()
    ok, why, _ = eligibility(_scorable_input(), cfg)
    assert ok, why


def test_A06_hidden_eyes_withhold_score():
    from aesthetica.aesthetics.assess import eligibility, load_model
    cfg, _ = load_model()
    inp = _scorable_input()
    inp["region_reliability"]["eyes"] = {"score": 0.0, "label": "unusable", "reasons": ["occlusion.sunglasses"]}
    inp["quality"]["issues"] = [{"id": "occlusion.sunglasses", "severity": "critical", "detection": "suspected"}]
    ok, why, _ = eligibility(inp, cfg)
    assert not ok and any("eyes region not usable" in w for w in why)


def test_A07_ambiguous_subject_withholds_score():
    from aesthetica.aesthetics.assess import eligibility, load_model
    cfg, _ = load_model()
    inp = _scorable_input(detection={"other_faces": [{"bbox": [0, 0, 10, 10], "relative_area": 0.92}]})
    ok, why, _ = eligibility(inp, cfg)
    assert not ok and any("not clear who the subject is" in w for w in why)
    small = _scorable_input(detection={"other_faces": [{"bbox": [0, 0, 10, 10], "relative_area": 0.2}]})
    assert eligibility(small, cfg)[0]


# ---------------------------------------------------------------------------------------------- text honesty
def test_A09_recommendation_text_never_states_unmeasurable_distance():
    """Without a trusted EXIF focal, geometry withholds the distance number (D-009); recommendation rationales used
    to print the geometric mean of the 95% bounds as '(estimated 0.42 m)'."""
    from aesthetica.recommend.observe import Obs
    from aesthetica.recommend.text import basis_sentence
    o = Obs(key="photo.camera_distance", source="photo", level="near", n_photos=1, n_inputs=1,
            phrase="camera-to-face distance",
            basis=[{"input_id": "img0", "distance_m": 0.423, "distance_numeric": False, "interval95": [0.148, 1.21],
                    "method": "iris+focal_prior", "f35_source": "prior"}])
    s = basis_sentence(o)
    assert "0.42" not in s and "estimated" not in s and "0.1-1.2 m" in s
    o.basis[0].update({"distance_numeric": True})
    assert "estimated 0.42 m" in basis_sentence(o)


def test_A09_observer_marks_non_numeric_distance():
    from aesthetica.recommend import observe as OB
    inp = {"input_id": "img0", "face_detected": True,
           "camera": {"f35_source": "prior", "distance_m": {"est": None, "lo": 0.15, "hi": 1.21, "numeric": False}}}
    captured = {}

    class _O:
        def _per_input(self, o, fn):
            captured["r"] = fn(inp)
    OB.Observer._m_distance_levels(_O(), None, {"cutpoints_m": [0.5, 1.2], "levels": ["near", "mid", "far"]})
    assert captured["r"][2]["distance_numeric"] is False


# ---------------------------------------------------------------------------------------------- option validation
@pytest.mark.parametrize("opts", [{"tta": "abc"}, {"tta": 0}, {"tta": 10_000}, {"max_faces": 0}, {"max_faces": -1},
                                  {"max_video_frames": 10**9}, {"tta": 2.5}, {"tta": True}, {"frameworks": "x"},
                                  {"user_prefs": [1]}, {"output_dir": 5}])
def test_A10_invalid_options_rejected_before_any_work(opts):
    from aesthetica import pipeline
    with pytest.raises(pipeline.OptionError):
        pipeline.analyze(["/nonexistent/should_not_be_read.jpg"], opts)


def test_A10_invalid_options_are_invalid_params_over_rpc():
    srv, out = _server()
    srv.handle_line(json.dumps({"jsonrpc": "2.0", "id": 1, "method": "analyze",
                                "params": {"inputs": ["/nonexistent.jpg"], "options": {"max_faces": 0}}}))
    _wait(srv)
    m = out.messages()[0]
    assert m["error"]["code"] == -32602 and m["error"]["data"]["code"] == "invalid_option"


# ---------------------------------------------------------------------------------------------- network egress
def _proxy_listener():
    import socket
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(8)
    srv.settimeout(0.5)
    hits = []
    stop = threading.Event()

    def loop():
        while not stop.is_set():
            try:
                c, _ = srv.accept()
            except OSError:
                continue
            try:
                c.settimeout(2)
                hits.append(c.recv(512))
            except OSError:
                hits.append(b"?")
            c.close()
    t = threading.Thread(target=loop, daemon=True)
    t.start()
    return srv, hits, stop


def _run_selftest_via_proxy(extra_env: dict) -> list:
    srv, hits, stop = _proxy_listener()
    port = srv.getsockname()[1]
    env = dict(os.environ, GLOG_minloglevel="2", HTTPS_PROXY=f"http://127.0.0.1:{port}",
               https_proxy=f"http://127.0.0.1:{port}", HTTP_PROXY=f"http://127.0.0.1:{port}",
               http_proxy=f"http://127.0.0.1:{port}")
    for k in ("NO_PROXY", "no_proxy"):
        env.pop(k, None)
    env.update(extra_env)
    p = subprocess.run([sys.executable, "-m", "aesthetica", "selftest", "--json"], capture_output=True, timeout=600,
                       env=env, cwd=str(Path(__file__).resolve().parents[1]))
    time.sleep(1.0)
    stop.set()
    srv.close()
    assert p.returncode in (0, 1), p.stderr[-1500:]
    return hits


def test_A11_engine_entry_point_makes_no_network_requests():
    """MediaPipe Tasks sends usage logs to play.googleapis.com; the engine entry point must block it. The canary
    proxy listener sees the CONNECT when the kill switch is disabled (AESTHETICA_ALLOW_NETWORK=1)."""
    hits = _run_selftest_via_proxy({})
    assert hits == [], hits


def test_A11_canary_detects_telemetry_without_kill_switch():
    hits = _run_selftest_via_proxy({"AESTHETICA_ALLOW_NETWORK": "1"})
    if not hits:
        pytest.skip("this MediaPipe build sent no telemetry (nothing to detect)")
    assert any(b"play.googleapis.com" in h or h == b"?" for h in hits), hits


def test_A11_enforce_offline_sets_dead_proxies():
    from aesthetica.offline import DEAD_PROXY, enforce_offline
    env = {"HTTPS_PROXY": "http://corp:3128", "NO_PROXY": "play.googleapis.com"}
    assert enforce_offline(env)
    assert env["HTTPS_PROXY"] == env["https_proxy"] == env["ALL_PROXY"] == DEAD_PROXY and "NO_PROXY" not in env
    env2 = {"AESTHETICA_ALLOW_NETWORK": "1"}
    assert not enforce_offline(env2) and "HTTPS_PROXY" not in env2


# ---------------------------------------------------------------------------------------------- huge inputs
def test_A12_large_rgba_png_decodes_within_memory_budget(tmp_path):
    """A 64 MP RGBA PNG was OOM-killed (> 5 GB) by float32 alpha compositing; uint8 compositing + early integer
    reduction keep a 36 MP RGBA decode well under 1.2 GB peak RSS (measured in a fresh interpreter)."""
    from PIL import Image
    p = tmp_path / "big_rgba.png"
    Image.new("RGBA", (6000, 6000), (120, 90, 60, 200)).save(p, compress_level=1)
    code = ("import resource, json; from aesthetica.io import load_image; im = load_image(%r); "
            "print(json.dumps({'shape': list(im.rgb.shape), 'px': [int(v) for v in im.rgb[3, 3]], "
            "'rss_mb': resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024}))" % str(p))
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=300,
                       cwd=str(Path(__file__).resolve().parents[1]))
    assert r.returncode == 0, r.stderr[-1500:]
    out = json.loads(r.stdout.strip().splitlines()[-1])
    assert out["shape"] == [6000, 6000, 3]
    assert all(abs(a - b) <= 1 for a, b in zip(out["px"], (122, 98, 75)))     # 0.784*c + 0.216*128
    if sys.platform.startswith("linux"):                                       # ru_maxrss is KiB on Linux
        assert out["rss_mb"] < 1200, out


def test_A12_huge_png_is_reduced_before_conversion(tmp_path):
    from PIL import Image
    from aesthetica.io import load_image
    p = tmp_path / "huge.png"
    Image.new("LA", (12000, 9000), (100, 255)).save(p, compress_level=1)      # 108 MP, alpha path
    im = load_image(str(p), max_analysis_pixels=20_000_000)
    assert im.rgb.shape[0] * im.rgb.shape[1] <= 20_000_000 * 1.01
    assert im.exif["had_alpha"] and abs(im.exif["decode_scale"] - im.rgb.shape[1] / 12000) < 1e-6


# ---------------------------------------------------------------------------------------------- deletion
def test_A13_deleted_output_dir_is_not_resurrected(tmp_path):
    """Deleting an analysis while it runs (app 'Delete' / 'Delete all data') used to let the engine re-create the
    folder and write result.json, landmark arrays and overlays into it."""
    import shutil
    from PIL import Image
    from aesthetica import pipeline
    from aesthetica.detect._selftest_image import jpeg_bytes
    from aesthetica.errors import CancelledError
    face = tmp_path / "face.jpg"
    Image.open(pyio.BytesIO(jpeg_bytes())).convert("RGB").save(face, "JPEG", quality=92)
    out = tmp_path / "library" / "entry1"
    out.mkdir(parents=True)

    def progress(stage, fraction, message=""):
        if stage == "geometry" and out.exists():
            shutil.rmtree(out)            # user deletes the analysis mid-run
    with pytest.raises(CancelledError):
        pipeline.analyze([str(face)], {"output_dir": str(out), "tta": 1, "reconstruct": False,
                                       "sex_presentation": "female"}, progress)
    assert not out.exists()


# ================================================================================================ audit v2
def _embeddings_with_gram(G):
    """Embeddings whose centred cosines (vs the cohort mean) equal the given Gram matrix."""
    from aesthetica.fusion import identity as I
    m = I.cohort_mean()
    C = np.linalg.cholesky(np.asarray(G, float))
    out = []
    for row in C:
        v = np.zeros_like(m)
        v[:len(row)] = row
        out.append(m + v)
    return out


def test_V2_01_unconfirmed_pair_cannot_outvote_and_be_fused():
    """Three different people: B-C at similarity 0.75 ('unconfirmed') formed a 2-of-3 'majority', excluded A (the best
    photo) and B+C were fused and scored. Once a 'different' pair proves the set mixes people, an unconfirmed group
    must not be treated as one person."""
    from aesthetica.fusion.identity import same_subject_check
    e = _embeddings_with_gram([[1, .42, .48], [.42, 1, .75], [.48, .75, 1]])
    items = [{"input_id": f"img{k}", "yaw": 3.0, "quality_key": (False, -300 + k, 3.0), "embedding": e[k]}
             for k in range(3)]
    rep = same_subject_check(items)
    assert [p["verdict"] for p in rep["pairs"]] == ["different", "different", "unconfirmed"]
    assert rep["status"] == "no_majority" and rep["main"] == []
    # a CONFIRMED pair of the same person still outvotes a different third person
    e2 = _embeddings_with_gram([[1, .42, .48], [.42, 1, .95], [.48, .95, 1]])
    rep2 = same_subject_check([dict(it, embedding=e2[k]) for k, it in enumerate(items)])
    assert rep2["status"] == "majority" and sorted(rep2["main"]) == ["img1", "img2"]
    assert not any("embedding" in json.dumps(p) for p in rep2["pairs"])


def _recompute_result(n_inputs=1, excluded=()):
    from aesthetica.measure.recompute import _canonical_face
    L = _canonical_face().tolist()
    inputs = [{"input_id": f"img{k}", "landmarks": L, "width": 1000, "height": 1200,
               "used_for": [] if f"img{k}" in excluded else ["measurements"]} for k in range(n_inputs)]
    return {"inputs": inputs, "same_subject_check": {"status": "majority" if excluded else "consistent",
                                                     "excluded": [{"input_id": i, "reason": "appears to show a "
                                                                   "different person"} for i in excluded]}}, L


def test_V2_02_recompute_rejects_identity_excluded_input():
    from aesthetica.measure.recompute import OverrideError, _validate
    res, L = _recompute_result(3, excluded=("img2",))
    with pytest.raises(OverrideError) as ei:
        _validate(res, {"img2": {"33": [L[33][0] + 2, L[33][1]]}})
    assert "not part of this analysis" in ei.value.message
    assert _validate(res, {"img0": {"33": [L[33][0] + 2, L[33][1]]}})       # included inputs still work


@pytest.mark.parametrize("make", [
    lambda L: {str(i): [0.0, 0.0] for i in range(478)},                                       # collapsed
    lambda L: {"33": L[263][:2], "263": L[33][:2], "133": L[362][:2], "362": L[133][:2]},     # eyes swapped
    lambda L: {"152": [L[152][0], L[10][1] - 5]},                                             # chin above forehead
    lambda L: {"1": [L[1][0] + 400, L[1][1]]},                                                # far from detection
    lambda L: {"61": L[291][:2], "291": L[61][:2]},                    # mouth corners swapped (< 1 IOD each)
    lambda L: {"13": [L[13][0], L[1][1] - 3]},                         # upper lip above the nose tip (small move)
])
def test_V2_03_recompute_rejects_absurd_anatomy(make):
    from aesthetica.measure.recompute import OverrideError, _validate
    res, L = _recompute_result()
    with pytest.raises(OverrideError):
        _validate(res, {"img0": make(L)})


def test_V2_03_small_corrections_still_accepted():
    from aesthetica.measure.recompute import _validate
    res, L = _recompute_result()
    ov = {str(i): [L[i][0] + 3.0, L[i][1] - 2.0] for i in (1, 33, 152, 61, 291)}
    assert set(_validate(res, {"img0": ov})["img0"]) == {1, 33, 152, 61, 291}


def test_V2_04_recompute_bounded_errors_and_bigint():
    from aesthetica.measure.recompute import OverrideError, _validate
    res, L = _recompute_result()
    with pytest.raises(OverrideError) as ei:
        _validate(res, {"img0": {str(i): [1, 1] for i in range(100_000)}})
    assert len(ei.value.message) < 5_000
    with pytest.raises(OverrideError) as ei:
        _validate(res, {f"x{i}": {"1": [1, 1]} for i in range(100_000)})
    assert len(ei.value.message) < 5_000 and ei.value.details["n_problems"] == 100_000
    with pytest.raises(OverrideError) as ei:
        _validate(res, json.loads('{"img0": {"1": [1%s, 5]}}' % ("0" * 400)))
    assert "finite" in ei.value.message


def test_V2_05_video_without_dominant_person_withholds_score():
    from types import SimpleNamespace
    from aesthetica.pipeline import _ambiguous_video_subject
    va = SimpleNamespace(video_id="vid0", identity={"status": "several_people", "main_share_of_face_frames": 0.52})
    ctx = SimpleNamespace(videos=[va])
    assert "none clearly dominates" in _ambiguous_video_subject(ctx, [{"video_id": "vid0"}])
    va.identity["main_share_of_face_frames"] = 0.9           # one clear subject: score allowed (frames excluded)
    assert _ambiguous_video_subject(ctx, [{"video_id": "vid0"}]) is None
    va.identity.update({"status": "one_person", "main_share_of_face_frames": 1.0})
    assert _ambiguous_video_subject(ctx, [{"video_id": "vid0"}]) is None


def test_V2_06_no_coordinates_survive_include_landmarks_false():
    from aesthetica.report.privacy import Privacy, apply_privacy
    pts = [[101.25, 202.5], [303.75, 404.125]]
    res = {"inputs": [{"input_id": "img0", "bbox": [100.5, 200.25, 300.75, 400.125], "landmarks": pts,
                       "manual_landmarks": {"33": [111.5, 222.5]},
                       "detection": {"other_faces": [{"bbox": [1.5, 2.5, 30.5, 40.5], "relative_area": 0.2}]}}],
           "videos": [{"selection": {"frames": [{"bbox": [118.1, 172.4, 462.5, 600.9], "frame_index": 2}]}}],
           "measurements": [{"id": "m", "value": 0.5, "geometry": {"points": pts},
                             "original": {"value": 0.4, "geometry": {"points": pts}}}],
           "separate_analyses": [{"input_id": "img0", "measurements": [{"id": "m", "geometry": {"segments": pts}}]}],
           "manual_overrides": {"overrides": {"img0": {"33": [111.5, 222.5]}}, "changed_measurements": ["m"]}}
    out, removed = apply_privacy(res, Privacy(include_landmarks=False))
    txt = json.dumps(out)
    for needle in ("bbox", "landmarks", "geometry", "101.25", "100.5", "118.1", "111.5", "1.5, 2.5"):
        assert needle not in txt, needle
    assert out["measurements"][0]["value"] == 0.5 and out["videos"][0]["selection"]["frames"][0]["frame_index"] == 2


def test_V2_07_export_does_not_resurrect_deleted_analysis(tmp_path, monkeypatch):
    import shutil
    from aesthetica import report
    from aesthetica.report import ExportError, export
    adir = tmp_path / "library" / "entry1"
    adir.mkdir(parents=True)
    (adir / "result.json").write_text(json.dumps({"analysis_id": "abc", "inputs": [], "measurements": []}))
    import aesthetica.report.jsonexport as JE
    real = JE.render_json

    def slow_render(result, pv, tmp):        # the user deletes the analysis while the export is being prepared
        shutil.rmtree(adir)
        return real(result, pv, tmp)
    monkeypatch.setattr(JE, "render_json", slow_render)
    monkeypatch.setattr(report, "_load_result", lambda ad: (shutil.rmtree(ad), {"analysis_id": "abc"})[1])
    with pytest.raises(ExportError):
        export(str(adir), "json")
    assert not adir.exists()


def test_V2_07_simulation_does_not_resurrect_deleted_analysis(tmp_path):
    import shutil
    from PIL import Image
    from aesthetica.detect._selftest_image import jpeg_bytes
    from aesthetica.simulate import simulate
    from aesthetica.simulate.errors import SimulationInputError
    face = tmp_path / "face.jpg"
    Image.open(pyio.BytesIO(jpeg_bytes())).convert("RGB").save(face, "JPEG", quality=92)
    adir = tmp_path / "library" / "entry1"
    adir.mkdir(parents=True)
    (adir / "result.json").write_text('{"inputs": []}')

    def progress(stage, fraction, message=""):
        if fraction >= 0.8 and adir.exists():
            shutil.rmtree(adir)              # user deletes the analysis while the simulation renders
    with pytest.raises(SimulationInputError):
        simulate(analysis_dir=str(adir), input_id="img0", kind="hair_colour", params={"preset": "auburn"},
                 source_path=str(face), progress_cb=progress)
    assert not adir.exists()


def test_V2_08_video_frames_do_not_outvote_a_photo():
    from aesthetica.fusion.identity import same_subject_check
    e = _embeddings_with_gram([[1, .96, .95, .42], [.96, 1, .97, .42], [.95, .97, 1, .42], [.42, .42, .42, 1]])
    items = [{"input_id": f"vid0_f{k:05d}", "source": "vid0", "yaw": 2.0, "quality_key": (False, -300, 2.0),
              "embedding": e[k]} for k in range(3)]
    items.append({"input_id": "img0", "source": "img0", "yaw": 2.0, "quality_key": (False, -400, 2.0), "embedding": e[3]})
    rep = same_subject_check(items)
    assert rep["status"] == "no_majority"          # one clip vs one photo of another person: 1 source each
    items2 = items + [{"input_id": "img1", "source": "img1", "yaw": 2.0, "quality_key": (False, -350, 2.0),
                       "embedding": e[0]}]           # a second photo of the clip's person: 2 of 3 sources
    rep2 = same_subject_check(items2)
    assert rep2["status"] == "majority" and "img0" in [x["input_id"] for x in rep2["excluded"]]


def test_V2_09_unverifiable_profile_photo_is_never_merged_silently(tmp_path, monkeypatch):
    from PIL import Image
    from aesthetica import pipeline
    from aesthetica.detect._selftest_image import jpeg_bytes
    face = tmp_path / "face.jpg"
    Image.open(pyio.BytesIO(jpeg_bytes())).convert("RGB").save(face, "JPEG", quality=92)
    side = tmp_path / "someone_else_profile.jpg"
    Image.open(pyio.BytesIO(jpeg_bytes())).convert("RGB").save(side, "JPEG", quality=91)
    real = pipeline._analyze_input

    def fake(i, rec, opts, ctx):
        if rec["input_id"] == "img1":                 # the profile module analysed a side view of (maybe) someone else
            rec.update({"faces": [], "face": None, "pose": None, "usable": False, "reasons": ["no face detected"],
                        "profile_usable": True, "profile_measurements": [], "profile_note": "lateral view"})
            return rec
        return real(i, rec, opts, ctx)
    monkeypatch.setattr(pipeline, "_analyze_input", fake)
    res = pipeline.analyze([str(face), str(side)], {"tta": 1, "reconstruct": False, "sex_presentation": "female",
                                                     "write_artifacts": False})
    assert any("WITHOUT a same-person check" in x for x in res["limitations"])
    assert [e for e in res["inputs"] if e["input_id"] == "img1"][0]["identity_check"] == "not_possible_profile_view"
