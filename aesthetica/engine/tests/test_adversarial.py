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
