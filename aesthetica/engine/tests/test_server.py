"""Tests for the JSON-RPC 2.0 stdio server."""
from __future__ import annotations

import io as pyio
import json
import subprocess
import sys
import threading
import time

import pytest
from PIL import Image

from aesthetica.detect._selftest_image import jpeg_bytes
from aesthetica.server import Server


class _Sink(pyio.StringIO):
    def __init__(self):
        super().__init__()
        self.lock = threading.Lock()

    def messages(self):
        return [json.loads(x) for x in self.getvalue().splitlines() if x.strip()]


def _server():
    out = _Sink()
    return Server(rx=pyio.StringIO(""), tx=out), out


def _wait(srv: Server, timeout=120.0):
    t0 = time.time()
    while srv._jobs and time.time() - t0 < timeout:
        time.sleep(0.05)
    srv._pool.shutdown(wait=True)


@pytest.fixture
def face_jpg(tmp_path):
    p = tmp_path / "face.jpg"
    Image.open(pyio.BytesIO(jpeg_bytes())).convert("RGB").save(p, "JPEG", quality=92)
    return p


def test_ping_and_protocol_errors():
    srv, out = _server()
    srv.handle_line('{"jsonrpc":"2.0","id":1,"method":"ping"}')
    srv.handle_line("{not json")
    srv.handle_line('{"jsonrpc":"1.0","id":2,"method":"ping"}')
    srv.handle_line('{"jsonrpc":"2.0","id":3,"method":"does_not_exist"}')
    srv.handle_line('{"jsonrpc":"2.0","method":"ping"}')                      # notification: no response
    srv.handle_line('{"jsonrpc":"2.0","id":4,"method":"analyze","params":{"inputs":"x"}}')
    srv.handle_line('[{"jsonrpc":"2.0","id":5,"method":"ping"},{"jsonrpc":"2.0","id":6,"method":"cancel","params":{"request_id":99}}]')
    srv.handle_line('{"jsonrpc":"2.0","id":7,"method":"export","params":{}}')
    _wait(srv)
    msgs = {m.get("id"): m for m in out.messages()}
    assert msgs[1]["result"]["version"] and "models_ok" in msgs[1]["result"]
    assert msgs[None]["error"]["code"] == -32700
    assert msgs[2]["error"]["code"] == -32600
    assert msgs[3]["error"]["code"] == -32601
    assert msgs[4]["error"]["code"] == -32602
    assert msgs[5]["result"]["schema_version"] == "1.0"
    assert msgs[6]["result"]["cancelled"] is False
    assert msgs[7]["error"]["code"] in (-32004, -32602, -32603)   # -32602 since adversarial audit A-08
    assert len(out.messages()) == 8  # the notification produced nothing


def test_analyze_streams_progress(tmp_path, face_jpg):
    srv, out = _server()
    req = {"jsonrpc": "2.0", "id": "a1", "method": "analyze",
           "params": {"inputs": [str(face_jpg)], "options": {"output_dir": str(tmp_path / "o"), "tta": 2, "reconstruct": False}}}
    srv.handle_line(json.dumps(req))
    _wait(srv)
    msgs = out.messages()
    prog = [m for m in msgs if m.get("method") == "progress"]
    assert prog and all(p["params"]["request_id"] == "a1" for p in prog)
    fr = [p["params"]["fraction"] for p in prog]
    assert fr == sorted(fr) and fr[-1] == 1.0
    final = [m for m in msgs if m.get("id") == "a1"][0]
    assert final["result"]["inputs"][0]["face_detected"]
    assert (tmp_path / "o" / "result.json").exists()


def test_input_error_code(tmp_path):
    srv, out = _server()
    bad = tmp_path / "x.jpg"
    bad.write_text("nope")
    srv.handle_line(json.dumps({"jsonrpc": "2.0", "id": 1, "method": "quick_check", "params": {"path": str(bad)}}))
    _wait(srv)
    m = out.messages()[0]
    assert m["error"]["code"] == -32001 and m["error"]["data"]["code"] == "unsupported_format"


def test_cancel_running_and_queued(tmp_path, face_jpg):
    srv, out = _server()
    paths = [str(face_jpg)] * 6
    for rid in ("j1", "j2"):
        srv.handle_line(json.dumps({"jsonrpc": "2.0", "id": rid, "method": "analyze",
                                    "params": {"inputs": paths, "options": {"output_dir": str(tmp_path / rid), "tta": 8, "reconstruct": False}}}))
    # wait for j1 to start, then cancel both (j2 is still queued behind the single worker)
    t0 = time.time()
    while not any(m.get("method") == "progress" for m in out.messages()) and time.time() - t0 < 60:
        time.sleep(0.02)
    srv.handle_line('{"jsonrpc":"2.0","id":"c2","method":"cancel","params":{"request_id":"j2"}}')
    srv.handle_line('{"jsonrpc":"2.0","id":"c1","method":"cancel","params":{"request_id":"j1"}}')
    _wait(srv)
    msgs = {m.get("id"): m for m in out.messages() if "id" in m}
    assert msgs["c1"]["result"]["cancelled"] and msgs["c2"]["result"]["cancelled"]
    assert msgs["j1"]["error"]["code"] == -32800
    assert msgs["j2"]["error"]["code"] == -32800
    assert not (tmp_path / "j2" / "result.json").exists()


def test_stdout_is_pure_jsonrpc_subprocess(tmp_path, face_jpg):
    """Every stdout line of `python -m aesthetica serve` must be a JSON-RPC message (native logs -> stderr)."""
    reqs = [{"jsonrpc": "2.0", "id": 1, "method": "ping"},
            {"jsonrpc": "2.0", "id": 2, "method": "analyze",
             "params": {"inputs": [str(face_jpg)], "options": {"output_dir": str(tmp_path / "o"), "tta": 2, "reconstruct": False}}},
            {"jsonrpc": "2.0", "id": 3, "method": "shutdown"}]
    p = subprocess.run([sys.executable, "-m", "aesthetica", "serve"], input="\n".join(json.dumps(r) for r in reqs) + "\n",
                       capture_output=True, text=True, timeout=300)
    assert p.returncode == 0, p.stderr[-2000:]
    lines = [x for x in p.stdout.splitlines() if x.strip()]
    msgs = [json.loads(x) for x in lines]
    assert all(m.get("jsonrpc") == "2.0" for m in msgs)
    ids = [m.get("id") for m in msgs if "id" in m]
    assert ids.count(1) == 1 and ids.count(2) == 1 and ids.count(3) == 1
    res2 = [m for m in msgs if m.get("id") == 2][0]
    assert res2["result"]["inputs"][0]["face_detected"]
