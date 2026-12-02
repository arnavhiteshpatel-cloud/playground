"""Process-level performance settings: thread pools for Apple Silicon (and elsewhere), ONNX Runtime execution
providers (Core ML on macOS arm64, gated by a numerical-equivalence check) and the calibration record.

Why (measured, docs/PERFORMANCE.md): the engine mixes several thread pools in one process - BLAS (numpy/scipy:
OpenBLAS on Linux/x86 wheels, Accelerate or OpenBLAS on macOS arm64 wheels), ONNX Runtime's intra-op pool (SigLIP
embedding), MediaPipe/TFLite's XNNPACK pool and OpenCV's parallel_for. Left at their defaults every pool sizes itself
to *all* logical cores; with spin-waiting BLAS barriers that oversubscription was catastrophic (one 1434x1434 dense
inverse in the 3D reconstruction: 0.09 s with 2 threads vs 4.3 s with 4 threads on a loaded 4-core machine; full
single-photo analysis 8.2 s -> 3.0 s). On Apple Silicon the efficiency cores are much slower than the performance
cores, so a pool that spans both waits for its slowest (E-core) worker at every barrier.

Plan (``thread_plan``; every value can be overridden by an environment variable):
  * BLAS threads  (``AESTHETICA_BLAS_THREADS``)  = 1. The engine's dense algebra is small (largest: one 1434^2
    inverse per reconstruction); a single thread costs ~0.04 s on an idle machine but is immune to spin-barrier
    stalls when other work competes for the cores (A/B under load: reconstruction 0.29-0.55 s with 1 thread vs
    0.7-8.0 s with 2, 4-36 s with the library default)
  * ONNX intra-op (``AESTHETICA_ONNX_THREADS``)  = clamp(min(P-cores, ceil(available / 2)), 1, 4); spinning disabled
    (one inference per input: the pool must not keep burning cores while MediaPipe / OpenCV run next)
  * OpenCV        (``AESTHETICA_CV_THREADS``)    = library default unless overridden (no measurable effect on the
    engine's image sizes in the dev container; re-check on Apple Silicon with ``tools/benchmark.py --sweep``)
  * MediaPipe: the Python Tasks API exposes no thread setting (XNNPACK sizes itself); GPU delegate see below.
P-cores = ``hw.perflevel0.physicalcpu`` on Apple Silicon, else the CPUs available to this process.
``AESTHETICA_THREADS=off`` disables everything here (library defaults).

Core ML (``AESTHETICA_ONNX_ACCEL`` = auto | cpu | coreml):
  * ``auto`` (default): CPUExecutionProvider, unless a calibration record written by
    ``python -m aesthetica.perf calibrate --write`` *on this machine* (same onnxruntime version, model SHA-256 and
    macOS major version) says Core ML reproduced the CPU embeddings (cosine >= 0.999 on every test crop, downstream
    appearance scores within 0.005 and identical when rounded to 2 decimals) AND was faster. Then the recorded
    configuration (MLProgram, compute units ALL / CPUAndNeuralEngine / CPUAndGPU) is used with CPU as fallback for
    unsupported nodes; any failure to create the Core ML session falls back to CPU.
  * ``cpu``: always CPU (exact reproduction of the fitted model). ``coreml``: force the default Core ML
    configuration (testing only; still falls back to CPU if the session cannot be created).
The record lives in the cache directory (``AESTHETICA_CACHE_DIR``, default ``~/Library/Caches/Aesthetica`` on macOS,
``~/.cache/aesthetica`` elsewhere) next to Core ML's compiled-model cache, so clearing caches simply returns to CPU.

CLI:  python -m aesthetica.perf info            # topology + thread plan + providers (JSON)
      python -m aesthetica.perf calibrate [--write] [--json]
"""
from __future__ import annotations

import json
import os
import platform
import sys
import threading
import time
from pathlib import Path
from typing import Any, Optional

THREADS_ENV = "AESTHETICA_THREADS"
ACCEL_ENV = "AESTHETICA_ONNX_ACCEL"
BLAS_ENV_VARS = ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "VECLIB_MAXIMUM_THREADS", "MKL_NUM_THREADS")
MAX_POOL_THREADS = 4          # the engine's matrices (<= ~1500^2) and 224 px ViT batches gain nothing beyond 4

COREML_COS_MIN = 0.999        # acceptance: cosine(CPU, CoreML) on every test crop
COREML_SCORE_TOL = 0.005      # acceptance: |appearance score difference| (display scale) and equal at 2 decimals
COREML_SPEEDUP_MIN = 1.10     # acceptance: Core ML must be >= 10 % faster (warm) than CPU to be enabled
COREML_CONFIGS = (("MLProgram", "ALL"), ("MLProgram", "CPUAndNeuralEngine"), ("MLProgram", "CPUAndGPU"))
CALIBRATION_FILE = "onnx_accel.json"
CALIBRATION_VERSION = 1

_LOCK = threading.Lock()
_RUNTIME_APPLIED: dict = {}


# ------------------------------------------------------------------------------------------------ topology
def _sysctl_raw(name: str) -> Optional[bytes]:
    """sysctlbyname via ctypes (macOS); None if unavailable. No subprocess (works under sandbox-exec)."""
    if sys.platform != "darwin":
        return None
    try:
        import ctypes
        libc = ctypes.CDLL(None)
        fn = libc.sysctlbyname
        fn.argtypes = [ctypes.c_char_p, ctypes.c_void_p, ctypes.POINTER(ctypes.c_size_t), ctypes.c_void_p,
                       ctypes.c_size_t]
        fn.restype = ctypes.c_int
        size = ctypes.c_size_t(0)
        if libc.sysctlbyname(name.encode(), None, ctypes.byref(size), None, 0) != 0 or size.value == 0:
            return None
        buf = ctypes.create_string_buffer(size.value)
        if libc.sysctlbyname(name.encode(), buf, ctypes.byref(size), None, 0) != 0:
            return None
        return buf.raw[:size.value]
    except Exception:  # noqa: BLE001
        return None


def _sysctl(name: str) -> Optional[str]:
    raw = _sysctl_raw(name)
    return None if raw is None else raw.rstrip(b"\0").decode(errors="replace")


def _sysctl_int(name: str) -> Optional[int]:
    raw = _sysctl_raw(name)
    if raw is None or len(raw) not in (4, 8):
        return None
    return int.from_bytes(raw, sys.byteorder, signed=False)


def cpu_topology() -> dict:
    """Logical CPUs available to this process, and on Apple Silicon the performance/efficiency core split."""
    logical = os.cpu_count() or 1
    try:
        avail = len(os.sched_getaffinity(0))      # Linux containers / taskset
    except (AttributeError, OSError):
        avail = logical
    out: dict[str, Any] = {"platform": sys.platform, "machine": platform.machine(), "logical_cpus": logical,
                           "available_cpus": avail, "perf_cores": None, "efficiency_cores": None, "cpu_brand": None,
                           "apple_silicon": sys.platform == "darwin" and platform.machine() == "arm64"}
    if sys.platform == "darwin":
        out["perf_cores"] = _sysctl_int("hw.perflevel0.physicalcpu")
        out["efficiency_cores"] = _sysctl_int("hw.perflevel1.physicalcpu")
        out["physical_cpus"] = _sysctl_int("hw.physicalcpu")
        out["cpu_brand"] = _sysctl("machdep.cpu.brand_string")
        out["memory_bytes"] = _sysctl_int("hw.memsize")
        out["os_release"] = platform.mac_ver()[0] or None
    else:
        try:
            with open("/proc/cpuinfo") as fh:
                for line in fh:
                    if line.lower().startswith("model name"):
                        out["cpu_brand"] = line.split(":", 1)[1].strip()
                        break
            with open("/proc/meminfo") as fh:
                for line in fh:
                    if line.startswith("MemTotal:"):
                        out["memory_bytes"] = int(line.split()[1]) * 1024
                        break
        except OSError:
            pass
        out["os_release"] = platform.release()
    return out


def _env_int(name: str, env=None) -> Optional[int]:
    env = os.environ if env is None else env
    v = str(env.get(name, "")).strip()
    if not v:
        return None
    try:
        n = int(v)
    except ValueError:
        return None
    return n if n >= 1 else None


def thread_plan(topology: Optional[dict] = None, env=None) -> dict:
    """Thread counts for the engine's pools (see module docstring). Pure function of topology + environment."""
    env = os.environ if env is None else env
    topo = topology or cpu_topology()
    enabled = str(env.get(THREADS_ENV, "")).strip().lower() not in ("off", "0", "false", "no")
    avail = max(1, int(topo.get("available_cpus") or topo.get("logical_cpus") or 1))
    perf = topo.get("perf_cores") if topo.get("apple_silicon") else None
    compute = int(perf) if perf else avail
    half = (avail + 1) // 2
    default = max(1, min(compute, half, MAX_POOL_THREADS))
    plan = {"enabled": enabled, "compute_cores": compute,
            "blas": _env_int("AESTHETICA_BLAS_THREADS", env) or 1,
            "onnx_intra": _env_int("AESTHETICA_ONNX_THREADS", env) or default,
            "onnx_allow_spinning": False,
            "opencv": _env_int("AESTHETICA_CV_THREADS", env),        # None = OpenCV default
            "rule": "BLAS 1; ONNX clamp(min(P-cores or available CPUs, ceil(available/2)), 1, 4)"}
    if not enabled:
        plan.update({"blas": None, "onnx_intra": None, "opencv": None, "onnx_allow_spinning": True})
    return plan


def apply_env(plan: Optional[dict] = None, env=None) -> dict:
    """Set BLAS/OpenMP thread variables (setdefault: explicit user values win). Only effective before numpy/scipy
    are imported - the CLI calls this first thing. Returns the variables it set."""
    env = os.environ if env is None else env
    plan = plan or thread_plan(env=env)
    done = {}
    if not plan.get("enabled") or not plan.get("blas"):
        return done
    for k in BLAS_ENV_VARS:
        if k not in env:
            env[k] = str(plan["blas"])
            done[k] = env[k]
    return done


def apply_runtime(plan: Optional[dict] = None) -> dict:
    """Limit already-loaded BLAS libraries (threadpoolctl) and OpenCV once per process. Idempotent, never raises."""
    with _LOCK:
        if _RUNTIME_APPLIED:
            return dict(_RUNTIME_APPLIED)
        plan = plan or thread_plan()
        info: dict[str, Any] = {"plan": plan}
        if plan.get("enabled") and plan.get("blas"):
            try:
                from threadpoolctl import threadpool_limits
                threadpool_limits(limits=int(plan["blas"]), user_api="blas")
                info["blas_limited"] = int(plan["blas"])
            except Exception as e:  # noqa: BLE001 - threadpoolctl is optional (scikit-learn dependency)
                info["blas_limited"] = f"unavailable ({type(e).__name__})"
        if plan.get("enabled") and plan.get("opencv"):
            try:
                import cv2
                cv2.setNumThreads(int(plan["opencv"]))
                info["opencv_threads"] = int(plan["opencv"])
            except Exception as e:  # noqa: BLE001
                info["opencv_threads"] = f"failed ({type(e).__name__})"
        _RUNTIME_APPLIED.update(info)
        return dict(info)


def blas_info() -> list[dict]:
    """Loaded BLAS/OpenMP libraries and their current thread counts (diagnostics)."""
    try:
        from threadpoolctl import threadpool_info
        return [{k: d.get(k) for k in ("user_api", "internal_api", "num_threads", "version", "prefix")}
                for d in threadpool_info()]
    except Exception:  # noqa: BLE001
        return []


# ------------------------------------------------------------------------------------------------ ONNX Runtime
def cache_dir() -> Path:
    env = os.environ.get("AESTHETICA_CACHE_DIR")
    if env:
        return Path(env)
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Caches" / "Aesthetica"
    return Path(os.environ.get("XDG_CACHE_HOME") or (Path.home() / ".cache")) / "aesthetica"


def coreml_available() -> bool:
    if sys.platform != "darwin":
        return False
    try:
        import onnxruntime as ort
        return "CoreMLExecutionProvider" in ort.get_available_providers()
    except Exception:  # noqa: BLE001
        return False


def coreml_options(model_format: str = "MLProgram", compute_units: str = "ALL",
                   model_sha256: Optional[str] = None, minimal: bool = False) -> dict:
    """CoreMLExecutionProvider options (onnxruntime >= 1.20 key names). The compiled-model cache is keyed by the
    model's SHA-256 so a different model file can never reuse a stale compilation. ``minimal``: only the two keys
    every Core ML-capable onnxruntime accepts (used when a build rejects the others)."""
    opts = {"ModelFormat": model_format, "MLComputeUnits": compute_units}
    if minimal:
        return opts
    opts.update({"RequireStaticInputShapes": "1", "EnableOnSubgraphs": "0", "SpecializationStrategy": "FastPrediction"})
    if model_sha256:
        d = cache_dir() / "coreml" / f"{model_sha256[:16]}-{model_format}-{compute_units}"
        try:
            d.mkdir(parents=True, exist_ok=True)
            opts["ModelCacheDirectory"] = str(d)
        except OSError:
            pass
    return opts


def session_options(threads: Optional[int] = None, allow_spinning: Optional[bool] = None,
                    static_shapes: Optional[dict] = None, log_severity: Optional[int] = None):
    import onnxruntime as ort
    plan = thread_plan()
    so = ort.SessionOptions()
    n = threads or plan.get("onnx_intra")
    if n:
        so.intra_op_num_threads = int(n)
    so.inter_op_num_threads = 1
    spin = plan.get("onnx_allow_spinning", True) if allow_spinning is None else allow_spinning
    try:
        so.add_session_config_entry("session.intra_op.allow_spinning", "1" if spin else "0")
    except Exception:  # noqa: BLE001
        pass
    for name, v in (static_shapes or {}).items():
        try:
            so.add_free_dimension_override_by_name(name, int(v))
        except Exception:  # noqa: BLE001
            pass
    if log_severity is not None:
        so.log_severity_level = int(log_severity)
    return so


def _ort_version() -> Optional[str]:
    try:
        import onnxruntime as ort
        return ort.__version__
    except Exception:  # noqa: BLE001
        return None


def _calib_key(model_sha256: str) -> dict:
    topo = cpu_topology()
    return {"onnxruntime": _ort_version(), "model_sha256": model_sha256, "platform": sys.platform,
            "machine": platform.machine(), "os_major": (topo.get("os_release") or "").split(".")[0] or None,
            "cpu_brand": topo.get("cpu_brand")}


def load_calibration() -> dict:
    p = cache_dir() / CALIBRATION_FILE
    try:
        return json.loads(p.read_text())
    except (OSError, ValueError):
        return {}


def save_calibration(model_id: str, record: dict) -> Path:
    p = cache_dir() / CALIBRATION_FILE
    p.parent.mkdir(parents=True, exist_ok=True)
    data = load_calibration()
    data.setdefault("version", CALIBRATION_VERSION)
    data.setdefault("models", {})[model_id] = record
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=1))
    os.replace(tmp, p)
    return p


def calibrated_config(model_id: str, model_sha256: str) -> Optional[dict]:
    """The Core ML configuration recorded as passing+faster for exactly this machine/runtime/model, else None."""
    rec = (load_calibration().get("models") or {}).get(model_id)
    if not rec or not rec.get("enable") or not rec.get("config"):
        return None
    if rec.get("key") != _calib_key(model_sha256):
        return None
    return rec["config"]


def accel_mode() -> str:
    m = str(os.environ.get(ACCEL_ENV, "auto")).strip().lower()
    return m if m in ("auto", "cpu", "coreml") else "auto"


def providers_for(model_id: str, model_sha256: str) -> tuple[list, dict]:
    """(providers, info) for onnxruntime.InferenceSession following the policy in the module docstring."""
    mode = accel_mode()
    info = {"mode": mode, "provider": "CPUExecutionProvider", "config": None, "reason": None}
    if mode == "cpu":
        info["reason"] = f"{ACCEL_ENV}=cpu"
        return ["CPUExecutionProvider"], info
    if not coreml_available():
        info["reason"] = "Core ML execution provider not available on this platform"
        return ["CPUExecutionProvider"], info
    cfg = {"model_format": "MLProgram", "compute_units": "ALL"} if mode == "coreml" else \
        calibrated_config(model_id, model_sha256)
    if cfg is None:
        info["reason"] = ("no passing Core ML calibration for this machine/runtime/model "
                          "(run: python -m aesthetica.perf calibrate --write)")
        return ["CPUExecutionProvider"], info
    opts = coreml_options(cfg.get("model_format", "MLProgram"), cfg.get("compute_units", "ALL"), model_sha256,
                          minimal=bool(cfg.get("minimal_options")))
    info.update({"provider": "CoreMLExecutionProvider", "config": cfg,
                 "reason": "forced" if mode == "coreml" else "calibration passed on this machine"})
    return [("CoreMLExecutionProvider", opts), "CPUExecutionProvider"], info


# ------------------------------------------------------------------------------------------------ verification
class _CaptureStderr:
    """Capture native (fd 2) log output, e.g. onnxruntime's Core ML partitioning summary."""

    def __enter__(self):
        import tempfile
        self._f = tempfile.TemporaryFile(mode="w+b")
        sys.stderr.flush()
        self._saved = os.dup(2)
        os.dup2(self._f.fileno(), 2)
        return self

    def __exit__(self, *exc):
        try:
            sys.stderr.flush()
        except Exception:  # noqa: BLE001
            pass
        os.dup2(self._saved, 2)
        os.close(self._saved)
        self._f.seek(0)
        self.text = self._f.read().decode(errors="replace")
        self._f.close()
        return False


def _partition_summary(log: str) -> dict:
    import re
    out: dict[str, Any] = {}
    m = re.findall(r"number of partitions supported by CoreML:\s*(\d+).*?number of nodes in the graph:\s*(\d+)"
                   r".*?number of nodes supported by CoreML:\s*(\d+)", log, flags=re.S)
    if m:
        p, n, s = (int(x) for x in m[-1])
        out = {"partitions": p, "nodes": n, "nodes_coreml": s, "fraction_coreml": round(s / n, 4) if n else None}
    return out


def test_crops(n: int = 8) -> "Any":
    """Face crops for the equivalence check, built from the bundled synthetic self-test face (StyleGAN2, not a real
    person): the model's aligned crop + mirrored, exposure, rotation and shift variants. (n,224,224,3) uint8."""
    import io
    import numpy as np
    from PIL import Image
    from .aesthetics import appearance as A
    from .detect import detect_faces
    from .detect._selftest_image import jpeg_bytes
    from .types import ImageInput
    rgb = np.asarray(Image.open(io.BytesIO(jpeg_bytes())).convert("RGB"))
    img = ImageInput(input_id="perf_check", kind="image", source_path="", rgb=rgb)
    L = np.asarray(detect_faces(img, tta=1)[0].landmarks)
    crops = []
    rng = np.random.default_rng(7)
    for k in range(n):
        Lk = L.copy()
        if k >= 2:
            ang = np.deg2rad(rng.uniform(-6, 6))
            c = Lk[:, :2].mean(0)
            R = np.array([[np.cos(ang), -np.sin(ang)], [np.sin(ang), np.cos(ang)]]) * rng.uniform(0.92, 1.08)
            Lk[:, :2] = (Lk[:, :2] - c) @ R.T + c + rng.uniform(-6, 6, 2)
        cr = A.aligned_crop(rgb, Lk)
        if k % 2 == 1:
            cr = cr[:, ::-1]
        if k >= 4:
            g = rng.uniform(0.75, 1.3)
            cr = np.clip(255.0 * (cr / 255.0) ** g, 0, 255).astype(np.uint8)
        crops.append(np.ascontiguousarray(cr))
    return np.stack(crops)


def _time_runs(fn, n: int) -> list[float]:
    ts = []
    for _ in range(n):
        t = time.perf_counter()
        fn()
        ts.append(time.perf_counter() - t)
    return ts


def verify_coreml(model_id: Optional[str] = None, configs=COREML_CONFIGS, n_timing: int = 7,
                  write: bool = False, crops=None) -> dict:
    """Compare Core ML against the CPU reference for the appearance model (see module docstring for the
    acceptance rule). Never raises; returns a JSON-safe report. ``write`` stores the verdict as this machine's
    calibration record (used by ``AESTHETICA_ONNX_ACCEL=auto``)."""
    import numpy as np
    rep: dict[str, Any] = {"topology": cpu_topology(), "thread_plan": thread_plan(), "onnxruntime": _ort_version(),
                           "coreml_available": coreml_available(), "configs": [], "enable": False, "config": None,
                           "criteria": {"cosine_min": COREML_COS_MIN, "score_abs_tol": COREML_SCORE_TOL,
                                        "score_rounding": "identical at 2 decimals", "speedup_min": COREML_SPEEDUP_MIN}}
    try:
        import onnxruntime as ort
        from .aesthetics import appearance as A
        from .aesthetics.assess import appearance_predict, load_model
    except Exception as e:  # noqa: BLE001
        rep["error"] = f"{type(e).__name__}: {e}"
        return rep
    mid = model_id or A.MODEL_ID
    mp = A.model_path(mid)
    if mp is None:
        rep["error"] = "appearance model not installed"
        return rep
    sha = A._sha256(mp)
    rep.update({"model_id": mid, "model_sha256": sha, "model_sha_ok": sha == A.MODELS[mid]["sha256"]})
    try:
        _, P = load_model()
    except Exception:  # noqa: BLE001
        P = None
    X = test_crops() if crops is None else crops
    rep["n_crops"] = int(len(X))
    static = {"batch_size": 2, "num_channels": 3, "height": A.OUT_SIZE, "width": A.OUT_SIZE}

    def embed_all(sess):
        out = [A.embed_crops(X[i:i + 2], sess, mid) for i in range(0, len(X), 2)]
        return np.concatenate(out, 0)

    t = time.perf_counter()
    cpu = ort.InferenceSession(str(mp), session_options(), providers=["CPUExecutionProvider"])
    rep["cpu_load_s"] = round(time.perf_counter() - t, 3)
    E0 = embed_all(cpu)
    pair = X[:2]
    rep["cpu_ms_per_face"] = round(1000 * float(np.median(_time_runs(lambda: A.embed_crops(pair, cpu, mid),
                                                                     n_timing))), 1)

    def scores(E):
        if P is None or "_app" not in P:
            return None
        out = []
        for i in range(0, len(E), 2):
            e = E[i:i + 2].mean(0)
            out += [appearance_predict(e, s, P) for s in ("female", "male")]
        return np.array(out, float)

    S0 = scores(E0)
    if not rep["coreml_available"]:
        rep["reason"] = "Core ML execution provider not available (not macOS arm64 or onnxruntime build without it)"
        return _write_record(rep, mid, sha) if write else rep
    for fmt, units in configs:
        c: dict[str, Any] = {"model_format": fmt, "compute_units": units}
        try:
            opts = coreml_options(fmt, units, sha)
            with _CaptureStderr() as cap:
                t = time.perf_counter()
                try:
                    s = ort.InferenceSession(str(mp), session_options(static_shapes=static, log_severity=1),
                                             providers=[("CoreMLExecutionProvider", opts), "CPUExecutionProvider"])
                except Exception as e:  # noqa: BLE001 - e.g. an onnxruntime build that rejects newer option keys
                    c["full_options_error"] = f"{type(e).__name__}: {str(e)[:200]}"
                    c["minimal_options"] = True
                    opts = coreml_options(fmt, units, sha, minimal=True)
                    t = time.perf_counter()
                    s = ort.InferenceSession(str(mp), session_options(static_shapes=static, log_severity=1),
                                             providers=[("CoreMLExecutionProvider", opts), "CPUExecutionProvider"])
                c["load_s"] = round(time.perf_counter() - t, 3)
            c["partitions"] = _partition_summary(cap.text)
            c["providers"] = s.get_providers()
            t = time.perf_counter()
            E1 = embed_all(s)
            c["first_run_s"] = round(time.perf_counter() - t, 3)
            c["ms_per_face"] = round(1000 * float(np.median(_time_runs(lambda: A.embed_crops(pair, s, mid),
                                                                       n_timing))), 1)
            cos = (E0 * E1).sum(1) / (np.linalg.norm(E0, axis=1) * np.linalg.norm(E1, axis=1))
            c["cosine_min"] = round(float(cos.min()), 6)
            c["cosine_mean"] = round(float(cos.mean()), 6)
            c["max_abs_diff"] = float(np.abs(E0 - E1).max())
            S1 = scores(E1)
            if S0 is not None and S1 is not None:
                d = np.abs(S0 - S1)
                c["score_max_abs_diff"] = round(float(d.max()), 6)
                c["score_round2_mismatches"] = int(np.sum(np.round(S0, 2) != np.round(S1, 2)))
            else:
                c["score_max_abs_diff"] = None
                c["score_round2_mismatches"] = None
            s = None   # release the session before measuring the cached reload
            # second creation: Core ML compiled-model cache hit (engine warm start)
            t = time.perf_counter()
            s2 = ort.InferenceSession(str(mp), session_options(static_shapes=static),
                                      providers=[("CoreMLExecutionProvider", opts), "CPUExecutionProvider"])
            c["reload_s"] = round(time.perf_counter() - t, 3)
            s2 = None  # noqa: F841
            ok = c["cosine_min"] >= COREML_COS_MIN and (
                c["score_max_abs_diff"] is None or (c["score_max_abs_diff"] < COREML_SCORE_TOL
                                                    and c["score_round2_mismatches"] == 0))
            c["passes_equivalence"] = bool(ok)
            c["speedup"] = round(rep["cpu_ms_per_face"] / max(c["ms_per_face"], 1e-6), 3)
            c["faster"] = c["speedup"] >= COREML_SPEEDUP_MIN
            c["uses_coreml"] = "CoreMLExecutionProvider" in (c.get("providers") or [])
        except Exception as e:  # noqa: BLE001
            c["error"] = f"{type(e).__name__}: {str(e)[:300]}"
            c["passes_equivalence"] = False
            c["faster"] = False
        rep["configs"].append(c)
    good = [c for c in rep["configs"] if c.get("passes_equivalence") and c.get("faster") and c.get("uses_coreml")]
    if good:
        best = min(good, key=lambda c: c["ms_per_face"])
        rep["enable"] = True
        rep["config"] = {"model_format": best["model_format"], "compute_units": best["compute_units"],
                         "minimal_options": bool(best.get("minimal_options"))}
        rep["reason"] = (f"{best['model_format']}/{best['compute_units']}: cosine >= {best['cosine_min']}, score diff "
                         f"<= {best['score_max_abs_diff']}, {best['speedup']}x faster than CPU")
    else:
        rep["reason"] = "no Core ML configuration both reproduced the CPU embeddings and was faster: CPU stays in use"
    return _write_record(rep, mid, sha) if write else rep


def _write_record(rep: dict, model_id: str, sha: str) -> dict:
    try:
        rec = {"enable": bool(rep.get("enable")), "config": rep.get("config"), "key": _calib_key(sha),
               "measured_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "cpu_ms_per_face": rep.get("cpu_ms_per_face"),
               "configs": rep.get("configs"), "reason": rep.get("reason")}
        rep["written_to"] = str(save_calibration(model_id, rec))
    except Exception as e:  # noqa: BLE001
        rep["write_error"] = f"{type(e).__name__}: {e}"
    return rep


def info() -> dict:
    out = {"topology": cpu_topology(), "thread_plan": thread_plan(), "accel_mode": accel_mode(),
           "onnxruntime": _ort_version(), "coreml_available": coreml_available(), "cache_dir": str(cache_dir()),
           "calibration": load_calibration() or None}
    try:
        import onnxruntime as ort
        out["onnx_providers_available"] = ort.get_available_providers()
    except Exception:  # noqa: BLE001
        pass
    out["blas"] = blas_info()
    return out


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(prog="python -m aesthetica.perf")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("info")
    c = sub.add_parser("calibrate", help="Core ML vs CPU equivalence + speed check for the appearance model")
    c.add_argument("--write", action="store_true", help="store the verdict as this machine's calibration record")
    c.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    apply_env()
    from .offline import enforce_offline
    enforce_offline()
    if a.cmd == "info":
        apply_runtime()
        print(json.dumps(info(), indent=1, default=str))
        return 0
    apply_runtime()
    rep = verify_coreml(write=a.write)
    if a.json:
        print(json.dumps(rep, indent=1, default=str))
    else:
        print(f"onnxruntime {rep.get('onnxruntime')}  coreml_available={rep.get('coreml_available')}  "
              f"CPU {rep.get('cpu_ms_per_face')} ms/face (load {rep.get('cpu_load_s')} s)")
        for c in rep.get("configs", []):
            if c.get("error"):
                print(f"  {c['model_format']}/{c['compute_units']}: ERROR {c['error']}")
                continue
            print(f"  {c['model_format']}/{c['compute_units']}: {c['ms_per_face']} ms/face ({c['speedup']}x), "
                  f"compile {c['load_s']} s, cached reload {c['reload_s']} s, cos min {c['cosine_min']}, "
                  f"score diff {c['score_max_abs_diff']} (2-dec mismatches {c['score_round2_mismatches']}), "
                  f"partitions {c.get('partitions') or 'n/a'}, providers {c.get('providers')} -> "
                  f"{'PASS' if c['passes_equivalence'] else 'FAIL'}{' faster' if c['faster'] else ' not faster'}")
        print(("ENABLE " + json.dumps(rep["config"])) if rep.get("enable") else "CPU", "-", rep.get("reason"))
        if rep.get("written_to"):
            print("calibration written to", rep["written_to"])
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
