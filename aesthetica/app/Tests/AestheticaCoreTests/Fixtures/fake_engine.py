#!/usr/bin/env python3
"""TEST DOUBLE for the AestheticaCore EngineClient tests. This is NOT the analysis engine.

Speaks the same framing as `python -m aesthetica serve`: newline-delimited JSON-RPC 2.0 on
stdin/stdout, logs on stderr. Behaviour is steered by `options.fake_mode` so the Swift tests can
exercise progress streaming, cancellation, crashes, hangs, NaN literals and stray stdout output.
"""
import json
import os
import sys
import threading
import time

_out_lock = threading.Lock()
_cancel_events = {}


def _write(text):
    with _out_lock:
        sys.stdout.write(text + "\n")
        sys.stdout.flush()


def send(obj):
    _write(json.dumps(obj))  # allow_nan=True (Python default) -> may emit bare NaN


def respond(rid, result):
    send({"jsonrpc": "2.0", "id": rid, "result": result})


def error(rid, code, message, data=None):
    err = {"code": code, "message": message}
    if data is not None:
        err["data"] = data
    send({"jsonrpc": "2.0", "id": rid, "error": err})


def analyze(req):
    rid = req.get("id")
    params = req.get("params") or {}
    opts = params.get("options") or {}
    mode = opts.get("fake_mode", "normal")
    steps = int(opts.get("fake_steps", 5))
    delay = float(opts.get("fake_delay", 0.02))
    ev = threading.Event()
    _cancel_events[rid] = ev
    if mode == "hang":
        time.sleep(3600)
        return
    for i in range(steps):
        if ev.is_set():
            error(rid, -32000, "cancelled", {"type": "cancelled"})
            return
        progress = {"stage": "stage_%d" % i, "fraction": (i + 1) / float(steps), "message": "step %d" % i}
        if mode != "no_request_id":
            progress["request_id"] = rid
        send({"jsonrpc": "2.0", "method": "progress", "params": progress})
        if mode == "crash" and i == 1:
            sys.stderr.write("fatal: simulated engine crash\n")
            sys.stderr.flush()
            os._exit(3)
        time.sleep(delay)
    if mode == "ignore_cancel":
        time.sleep(3600)
        return
    result = {
        "schema_version": "1.0",
        "engine_version": "fake-0.0",
        "analysis_id": "fake-analysis",
        "status": "complete",
        "options": {"sex_presentation": opts.get("sex_presentation", "unspecified")},
        "inputs": [{"input_id": "img%d" % i, "kind": "image", "source_name": os.path.basename(p)}
                   for i, p in enumerate(params.get("inputs") or [])],
        "measurements": [{"id": "m1", "name": "Fake measurement", "region": "nose", "value": 1.5,
                          "sd": float("nan"), "status": "measured", "reliability": "high"}],
        "assessment": {"overall": {"score": None, "withheld_reason": "fake engine never scores"}},
        "limitations": ["fake"],
    }
    out_dir = opts.get("output_dir")
    if out_dir and opts.get("write_result", True):
        os.makedirs(out_dir, exist_ok=True)
        with open(os.path.join(out_dir, "result.json"), "w") as f:
            json.dump(result, f)
    respond(rid, result)


def slow(req):
    params = req.get("params") or {}
    time.sleep(float(params.get("seconds", 1)))
    respond(req.get("id"), {"slept": params.get("seconds", 1)})


def main():
    sys.stderr.write("fake engine ready\n")
    sys.stderr.flush()
    while True:
        line = sys.stdin.readline()
        if not line:
            break  # stdin EOF: parent went away -> exit
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except ValueError:
            error(None, -32700, "parse error")
            continue
        method = req.get("method")
        rid = req.get("id")
        params = req.get("params") or {}
        if method == "ping":
            respond(rid, {"version": "fake-0.0", "models_ok": True, "registry_ok": True, "pid": os.getpid()})
        elif method == "analyze":
            threading.Thread(target=analyze, args=(req,), daemon=True).start()
        elif method == "cancel":
            ev = _cancel_events.get(params.get("request_id"))
            if ev is not None:
                ev.set()
            respond(rid, {"cancelled": ev is not None})
        elif method == "noise":
            _write("this line is not JSON")
            _write("")
            respond(rid, {"ok": True})
        elif method == "slow":
            threading.Thread(target=slow, args=(req,), daemon=True).start()
        elif method == "export":
            respond(rid, {"path": params.get("analysis_dir", "") + "/exports/report." + params.get("format", "pdf")})
        elif method == "exit":
            os._exit(int(params.get("code", 0)))
        else:
            error(rid, -32601, "Method not found: %s" % method)


if __name__ == "__main__":
    main()
