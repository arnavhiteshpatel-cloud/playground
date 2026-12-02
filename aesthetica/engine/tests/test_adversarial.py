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
