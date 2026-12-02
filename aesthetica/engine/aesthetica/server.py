"""JSON-RPC 2.0 server over stdin/stdout (newline-delimited JSON), used by the macOS app.

Transport rules
* One JSON object (or batch array) per line on stdin; one JSON object per line on stdout. Nothing else is ever
  written to stdout: at start-up file descriptor 1 is redirected to stderr (so stray prints from native libraries
  cannot corrupt the stream) and responses go to a private duplicate of the original stdout.
* Logs: stderr only; they never contain image data or landmarks.

Methods (docs/ARCHITECTURE.md §5)
  ping                                   -> {version, methodology_version, schema_version, models_ok, registry_ok}
  analyze   {inputs:[paths], options}    -> analysis result (§4); streams notifications
                                            {"method":"progress","params":{request_id, stage, fraction, message}}
  cancel    {request_id}                 -> {cancelled: bool}; the cancelled request answers with error -32800
  quick_check {path}                     -> fast single-frame check
  photo_lab {paths}                      -> per-photo presentation/quality comparison (no scoring)
  recompute / simulate / export          -> dispatched to aesthetica.measure.recompute / aesthetica.simulate.simulate /
                                            aesthetica.report.export when those modules provide them (else -32004)
  shutdown                               -> {ok: true}; finishes running jobs, then exits

Error codes: -32700 parse, -32600 invalid request, -32601 unknown method, -32602 invalid params, -32603 internal,
-32800 cancelled, -32001 input error (data.code = unsupported_format | corrupted | too_small | ...),
-32002 model error, -32004 not implemented in this engine build.
Heavy methods run on a single worker thread (one analysis at a time, queued in order); ping/cancel are answered
immediately.

Warm-up (docs/PERFORMANCE.md): ``python -m aesthetica serve`` queues, as the worker's first job, a silent analysis of
the bundled synthetic self-test face (no files written) so that imports, model loading (MediaPipe landmarker and
segmenters, SigLIP session incl. its SHA-256 check) and registry parsing happen while the app is idle rather than in
the user's first analysis (process-cold first analysis ~9 s vs ~3 s warm in the dev container). It is cancelled by
``shutdown`` / EOF, never reported as a request, and its state is in ``ping`` -> ``warmup``.
``AESTHETICA_WARMUP=0`` disables it.
"""
from __future__ import annotations

import importlib
import inspect
import io
import json
import logging
import os
import sys
import tempfile
import threading
import time
import traceback
from concurrent.futures import Future, ThreadPoolExecutor
from typing import Any, Optional

from . import METHODOLOGY_VERSION, SCHEMA_VERSION, __version__
from .errors import AestheticaError, CancelledError, InputError, ModelError
from .jsonutil import to_jsonable

log = logging.getLogger("aesthetica.server")

PARSE_ERROR, INVALID_REQUEST, METHOD_NOT_FOUND, INVALID_PARAMS, INTERNAL_ERROR = -32700, -32600, -32601, -32602, -32603
CANCELLED, INPUT_ERROR, MODEL_ERROR, NOT_IMPLEMENTED = -32800, -32001, -32002, -32004


class RpcError(Exception):
    def __init__(self, code: int, message: str, data: Any = None):
        super().__init__(message)
        self.code, self.message, self.data = code, message, data


def _health() -> dict:
    from .paths import registry_dir
    out = {"version": __version__, "methodology_version": METHODOLOGY_VERSION, "schema_version": SCHEMA_VERSION}
    try:
        from .detect.landmarker import _resolve_model
        out["models_ok"] = os.path.exists(_resolve_model())
    except Exception:
        out["models_ok"] = False
    try:
        out["registry_ok"] = registry_dir().is_dir() and any(registry_dir().glob("*.yaml"))
    except Exception:
        out["registry_ok"] = False
    return out


def _valid_id(rid: Any) -> bool:
    return rid is None or (isinstance(rid, (str, int, float)) and not isinstance(rid, bool))


WARMUP_ENV = "AESTHETICA_WARMUP"


class Server:
    def __init__(self, rx=None, tx=None, warmup: bool = False):
        self.rx = rx if rx is not None else sys.stdin
        self.tx = tx if tx is not None else sys.stdout
        self._lock = threading.Lock()
        self._jobs: dict[Any, dict] = {}
        self._jobs_lock = threading.Lock()
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="aesthetica-job")
        self._stop = False
        self._warm_cancel = threading.Event()
        self.warmup_state: dict = {"status": "disabled"}
        if warmup:
            self.warmup_state = {"status": "queued"}
            self._pool.submit(self._warmup)

    def _warmup(self) -> None:
        """First job on the worker thread: load everything a real analysis needs (see module docstring)."""
        if self._warm_cancel.is_set():
            self.warmup_state = {"status": "cancelled", "seconds": 0.0}
            return
        t0 = time.perf_counter()
        self.warmup_state = {"status": "running"}
        tmp = None
        try:
            from . import pipeline
            from .detect._selftest_image import jpeg_bytes
            fd, tmp = tempfile.mkstemp(suffix=".jpg", prefix="aesthetica_warmup_")
            with os.fdopen(fd, "wb") as fh:
                fh.write(jpeg_bytes())
            pipeline.analyze([tmp], {"write_artifacts": False, "tta": 2}, None, self._warm_cancel)
            importlib.import_module("aesthetica.report")
            self.warmup_state = {"status": "done", "seconds": round(time.perf_counter() - t0, 3)}
        except CancelledError:
            self.warmup_state = {"status": "cancelled", "seconds": round(time.perf_counter() - t0, 3)}
        except Exception as e:  # noqa: BLE001 - a failed warm-up only means the first analysis is slower
            log.warning("engine warm-up failed: %s", type(e).__name__)
            self.warmup_state = {"status": "failed", "error": type(e).__name__,
                                 "seconds": round(time.perf_counter() - t0, 3)}
        finally:
            if tmp:
                try:
                    os.unlink(tmp)
                except OSError:
                    pass

    # ---------------------------------------------------------------------------------------- transport
    def send(self, obj: dict) -> None:
        line = json.dumps(to_jsonable(obj), allow_nan=False, separators=(",", ":"))
        with self._lock:
            self.tx.write(line + "\n")
            self.tx.flush()

    def _error(self, rid, code, message, data=None):
        err = {"code": code, "message": message}
        if data is not None:
            err["data"] = data
        self.send({"jsonrpc": "2.0", "id": rid, "error": err})

    def _result(self, rid, result):
        self.send({"jsonrpc": "2.0", "id": rid, "result": result})

    # ---------------------------------------------------------------------------------------- dispatch
    def handle_line(self, line: str) -> None:
        # Adversarial audit A-01: a single hostile line (e.g. 100k nested brackets -> RecursionError inside
        # json.loads) used to propagate out of serve_forever and kill the engine process. Any failure to parse or
        # dispatch one line is now answered with a JSON-RPC error and the loop keeps serving.
        try:
            line = line.strip()
            if not line:
                return
            try:
                msg = json.loads(line)
            except json.JSONDecodeError as e:
                self._error(None, PARSE_ERROR, f"parse error: {e.msg}")
                return
            except (RecursionError, ValueError, MemoryError) as e:
                self._error(None, PARSE_ERROR, f"parse error: {type(e).__name__}")
                return
            if isinstance(msg, list):
                if not msg:
                    self._error(None, INVALID_REQUEST, "empty batch")
                for m in msg:
                    self.handle_message(m)
            else:
                self.handle_message(msg)
        except Exception as e:  # noqa: BLE001 - the protocol loop must survive any single bad line
            log.error("unhandled error for one request line: %s", type(e).__name__)
            try:
                self._error(None, INTERNAL_ERROR, f"internal error: {type(e).__name__}")
            except Exception:  # noqa: BLE001
                pass

    def handle_message(self, msg: Any) -> None:
        if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0" or not isinstance(msg.get("method"), str):
            rid = msg.get("id") if isinstance(msg, dict) else None
            if not _valid_id(rid):
                rid = None
            self._error(rid, INVALID_REQUEST, "invalid JSON-RPC 2.0 request")
            return
        rid = msg.get("id")
        if not _valid_id(rid):   # JSON-RPC 2.0: id is a string, number or null (A-02: dict ids crashed _submit)
            self._error(None, INVALID_REQUEST, "invalid request id (must be a string, number or null)")
            return
        is_notification = "id" not in msg
        method = msg["method"]
        params = msg.get("params") or {}
        if not isinstance(params, (dict, list)):
            if not is_notification:
                self._error(rid, INVALID_PARAMS, "params must be an object")
            return
        try:
            if method == "ping":
                res = _health()
                res["warmup"] = dict(self.warmup_state)
            elif method == "cancel":
                res = self._cancel(params)
            elif method == "shutdown":
                self._stop = True
                self._warm_cancel.set()
                res = {"ok": True}
            elif method in ("analyze", "quick_check", "photo_lab", "recompute", "simulate", "export"):
                self._submit(rid, method, params, is_notification)
                return
            else:
                raise RpcError(METHOD_NOT_FOUND, f"method not found: {method}")
        except RpcError as e:
            if not is_notification:
                self._error(rid, e.code, e.message, e.data)
            return
        except Exception as e:  # noqa: BLE001
            log.error("internal error in %s: %s\n%s", method, e, traceback.format_exc())
            if not is_notification:
                self._error(rid, INTERNAL_ERROR, f"{type(e).__name__}: {e}")
            return
        if not is_notification:
            self._result(rid, res)

    def _cancel(self, params) -> dict:
        target = params.get("request_id") if isinstance(params, dict) else None
        with self._jobs_lock:
            job = self._jobs.get(target)
        if job is None:
            return {"cancelled": False, "reason": "no such running request"}
        job["event"].set()
        fut: Optional[Future] = job["future"]
        if fut is not None and fut.cancel():  # still queued -> answer the original request now
            with self._jobs_lock:
                self._jobs.pop(target, None)
            if not job["notification"]:
                self._error(target, CANCELLED, "request cancelled")
        return {"cancelled": True}

    def _submit(self, rid, method, params, is_notification) -> None:
        ev = threading.Event()
        job = {"event": ev, "notification": is_notification, "future": None}
        if rid is not None:
            with self._jobs_lock:
                if rid in self._jobs:
                    self._error(rid, INVALID_REQUEST, "duplicate request id still running")
                    return
                self._jobs[rid] = job
        job["future"] = self._pool.submit(self._run_job, rid, method, params, ev, is_notification, job)

    def _progress_cb(self, rid):
        def cb(stage, fraction, message=""):
            self.send({"jsonrpc": "2.0", "method": "progress",
                       "params": {"request_id": rid, "stage": stage, "fraction": round(float(fraction), 4),
                                  "message": message}})
        return cb

    def _run_job(self, rid, method, params, ev: threading.Event, is_notification: bool, job: dict) -> None:
        try:
            if ev.is_set():
                raise CancelledError("cancelled before start")
            res = self._call(rid, method, params, ev)
            if not is_notification:
                self._result(rid, res)
        except CancelledError:
            if not is_notification:
                self._error(rid, CANCELLED, "request cancelled")
        except RpcError as e:
            if not is_notification:
                self._error(rid, e.code, e.message, e.data)
        except InputError as e:
            if not is_notification:
                self._error(rid, INPUT_ERROR, e.message, e.to_dict())
        except ModelError as e:
            if not is_notification:
                self._error(rid, MODEL_ERROR, e.message, e.to_dict())
        except NotImplementedError as e:
            if not is_notification:
                self._error(rid, NOT_IMPLEMENTED, f"{method} not implemented in this engine build: {e}")
        except AestheticaError as e:
            if not is_notification:
                self._error(rid, INTERNAL_ERROR, e.message, e.to_dict())
        except Exception as e:  # noqa: BLE001
            log.error("job %s (%s) failed: %s\n%s", rid, method, e, traceback.format_exc())
            if not is_notification:
                self._error(rid, INTERNAL_ERROR, f"{type(e).__name__}: {e}")
        finally:
            with self._jobs_lock:
                if self._jobs.get(rid) is job:
                    self._jobs.pop(rid, None)

    def _call(self, rid, method, params, ev):
        from . import pipeline
        p = params if isinstance(params, dict) else {}
        if method == "analyze":
            inputs = p.get("inputs")
            if not isinstance(inputs, list) or not all(isinstance(x, str) for x in inputs):
                raise RpcError(INVALID_PARAMS, "analyze requires params.inputs: [path, ...]")
            opts = p.get("options") or {}
            if not isinstance(opts, dict):
                raise RpcError(INVALID_PARAMS, "options must be an object")
            try:
                return pipeline.analyze(inputs, opts, self._progress_cb(rid), ev)
            except pipeline.OptionError as e:
                raise RpcError(INVALID_PARAMS, e.message, e.to_dict())
        if method == "quick_check":
            if not isinstance(p.get("path"), str):
                raise RpcError(INVALID_PARAMS, "quick_check requires params.path")
            return pipeline.quick_check(p["path"])
        if method == "photo_lab":
            paths = p.get("paths")
            if not isinstance(paths, list) or not all(isinstance(x, str) for x in paths):
                raise RpcError(INVALID_PARAMS, "photo_lab requires params.paths: [path, ...]")
            return pipeline.photo_lab(paths, self._progress_cb(rid), ev)
        target = {"recompute": ("measure", "recompute"), "simulate": ("simulate", "simulate"),
                  "export": ("report", "export")}[method]
        try:
            mod = importlib.import_module(f"aesthetica.{target[0]}")
        except ImportError as e:
            raise RpcError(NOT_IMPLEMENTED, f"{method}: module aesthetica.{target[0]} unavailable ({e})")
        fn = getattr(mod, target[1], None)
        if fn is None:
            raise RpcError(NOT_IMPLEMENTED, f"{method} not implemented in this engine build "
                                            f"(aesthetica.{target[0]}.{target[1]} missing)")
        try:   # A-08: unknown / missing parameters are the caller's error (-32602), not an internal error
            inspect.signature(fn).bind(**p)
        except TypeError as e:
            raise RpcError(INVALID_PARAMS, f"{method}: {e}")
        except ValueError:   # signature not introspectable
            pass
        try:
            return fn(**p)
        except RpcError:
            raise
        except (InputError, ModelError, CancelledError, NotImplementedError):
            raise
        except ValueError as e:
            # report.ExportError / report.PrivacyError (ValueError subclasses) describe a bad request
            if type(e).__module__.startswith("aesthetica.report"):
                raise RpcError(INVALID_PARAMS, f"{type(e).__name__}: {e}")
            raise

    # ---------------------------------------------------------------------------------------- loop
    def serve_forever(self) -> int:
        for line in self.rx:
            self.handle_line(line)
            if self._stop:
                break
        # EOF or shutdown: cancel queued work only on EOF (app went away); let running jobs finish on shutdown
        self._warm_cancel.set()
        if not self._stop:
            with self._jobs_lock:
                for job in self._jobs.values():
                    job["event"].set()
        self._pool.shutdown(wait=True)
        return 0


def serve() -> int:
    """Entry point for ``python -m aesthetica serve``."""
    # protect the protocol stream: anything written to fd 1 after this goes to stderr
    out_fd = os.dup(1)
    os.dup2(2, 1)
    tx = os.fdopen(out_fd, "w", buffering=1, encoding="utf-8")
    sys.stdout = sys.stderr
    # A-03: the app launches the engine with PYTHONIOENCODING=utf-8 (strict); one invalid UTF-8 byte on stdin then
    # raised UnicodeDecodeError inside the read loop and killed the engine. Decode leniently (U+FFFD) instead.
    try:
        rx = io.TextIOWrapper(sys.stdin.buffer, encoding="utf-8", errors="replace", newline=None)
    except Exception:  # noqa: BLE001 - no binary buffer (embedded use)
        rx = sys.stdin
    log.info("aesthetica engine %s serving JSON-RPC on stdio", __version__)
    try:
        return Server(rx, tx, warmup=os.environ.get(WARMUP_ENV, "1").strip() not in ("0", "false", "no")).serve_forever()
    finally:
        try:
            tx.flush()
        except Exception:
            pass
