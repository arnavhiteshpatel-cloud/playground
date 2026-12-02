"""Tests for the performance layer (aesthetica/perf.py) and the performance edits it accompanies
(Core ML gating, static-batch embedding, segmenter input cap, cached model hashes, C YAML loader, server warm-up)."""
from __future__ import annotations

import hashlib
import io as pyio
import json
import os
import time
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from aesthetica import perf

ROOT = Path(__file__).resolve().parents[2]


def _lm_ok() -> bool:
    try:
        from aesthetica.detect.landmarker import _resolve_model
        return os.path.exists(_resolve_model())
    except Exception:  # noqa: BLE001
        return False


def _seg_ok() -> bool:
    try:
        from aesthetica.segment.models import find_model
        find_model("selfie_multiclass_256x256.tflite")
        find_model("hair_segmenter.tflite")
        return True
    except Exception:  # noqa: BLE001
        return False


def _app_ok() -> bool:
    try:
        from aesthetica.aesthetics import appearance as A
        return A.available()
    except Exception:  # noqa: BLE001
        return False


# ------------------------------------------------------------------------------------------------ thread plan
@pytest.mark.parametrize("topo,expect", [
    ({"available_cpus": 4, "apple_silicon": False}, 2),                                  # dev container
    ({"available_cpus": 3, "apple_silicon": True, "perf_cores": None}, 2),               # GitHub M1 runner (VM)
    ({"available_cpus": 10, "apple_silicon": True, "perf_cores": 4}, 4),                 # M4: 4P + 6E
    ({"available_cpus": 14, "apple_silicon": True, "perf_cores": 10}, 4),                # M4 Pro: capped at 4
    ({"available_cpus": 8, "apple_silicon": True, "perf_cores": 2}, 2),                  # few P-cores
    ({"available_cpus": 1, "apple_silicon": False}, 1),
])
def test_thread_plan_rule(topo, expect):
    p = perf.thread_plan(topo, env={})
    assert p["enabled"] and p["blas"] == 1 and p["onnx_intra"] == expect
    assert p["opencv"] is None and p["onnx_allow_spinning"] is False


def test_thread_plan_overrides_and_off():
    topo = {"available_cpus": 10, "apple_silicon": True, "perf_cores": 4}
    p = perf.thread_plan(topo, env={"AESTHETICA_BLAS_THREADS": "3", "AESTHETICA_ONNX_THREADS": "6",
                                    "AESTHETICA_CV_THREADS": "2"})
    assert (p["blas"], p["onnx_intra"], p["opencv"]) == (3, 6, 2)
    p = perf.thread_plan(topo, env={"AESTHETICA_BLAS_THREADS": "zero", "AESTHETICA_ONNX_THREADS": "-2"})
    assert p["blas"] == 1 and p["onnx_intra"] == 4                           # invalid -> defaults
    off = perf.thread_plan(topo, env={"AESTHETICA_THREADS": "off"})
    assert off["enabled"] is False and off["blas"] is None and off["onnx_intra"] is None


def test_apply_env_sets_defaults_without_overriding():
    env = {"OMP_NUM_THREADS": "7"}
    done = perf.apply_env(perf.thread_plan({"available_cpus": 4}, env={}), env=env)
    assert env["OMP_NUM_THREADS"] == "7" and "OMP_NUM_THREADS" not in done
    assert env["OPENBLAS_NUM_THREADS"] == "1" and env["VECLIB_MAXIMUM_THREADS"] == "1"
    env2 = {}
    assert perf.apply_env(perf.thread_plan({"available_cpus": 4}, env={"AESTHETICA_THREADS": "off"}), env=env2) == {}
    assert env2 == {}


def test_topology_and_apply_runtime_never_raise():
    t = perf.cpu_topology()
    assert t["logical_cpus"] >= 1 and t["available_cpus"] >= 1
    if os.uname().sysname != "Darwin":
        assert perf._sysctl_int("hw.perflevel0.physicalcpu") is None
    info = perf.apply_runtime()
    assert "plan" in info
    assert perf.apply_runtime() == info          # idempotent


# ------------------------------------------------------------------------------------------------ Core ML policy
def test_providers_cpu_mode_and_no_coreml(monkeypatch, tmp_path):
    monkeypatch.setenv("AESTHETICA_CACHE_DIR", str(tmp_path))
    monkeypatch.setenv(perf.ACCEL_ENV, "cpu")
    prov, info = perf.providers_for("siglip_b16_vision", "ab" * 32)
    assert prov == ["CPUExecutionProvider"] and info["provider"] == "CPUExecutionProvider"
    monkeypatch.setenv(perf.ACCEL_ENV, "auto")
    monkeypatch.setattr(perf, "coreml_available", lambda: False)
    prov, info = perf.providers_for("siglip_b16_vision", "ab" * 32)
    assert prov == ["CPUExecutionProvider"] and "not available" in info["reason"]


def test_calibration_gates_coreml(monkeypatch, tmp_path):
    """auto mode uses Core ML only with a passing record for exactly this runtime/model/machine."""
    monkeypatch.setenv("AESTHETICA_CACHE_DIR", str(tmp_path))
    monkeypatch.setenv(perf.ACCEL_ENV, "auto")
    monkeypatch.setattr(perf, "coreml_available", lambda: True)
    sha = "cd" * 32
    prov, info = perf.providers_for("m", sha)                        # no record -> CPU
    assert prov == ["CPUExecutionProvider"] and "calibration" in info["reason"]
    perf.save_calibration("m", {"enable": True, "config": {"model_format": "MLProgram", "compute_units": "ALL"},
                                "key": dict(perf._calib_key(sha), onnxruntime="0.0.0")})
    assert perf.providers_for("m", sha)[0] == ["CPUExecutionProvider"]      # stale runtime version -> CPU
    perf.save_calibration("m", {"enable": False, "config": None, "key": perf._calib_key(sha)})
    assert perf.providers_for("m", sha)[0] == ["CPUExecutionProvider"]      # failed calibration -> CPU
    perf.save_calibration("m", {"enable": True, "config": {"model_format": "MLProgram",
                                                           "compute_units": "CPUAndNeuralEngine"},
                                "key": perf._calib_key(sha)})
    prov, info = perf.providers_for("m", sha)
    assert prov[0][0] == "CoreMLExecutionProvider" and prov[-1] == "CPUExecutionProvider"
    assert prov[0][1]["MLComputeUnits"] == "CPUAndNeuralEngine" and prov[0][1]["ModelFormat"] == "MLProgram"
    assert prov[0][1]["ModelCacheDirectory"].startswith(str(tmp_path)) and sha[:16] in prov[0][1]["ModelCacheDirectory"]
    assert perf.providers_for("m", "ef" * 32)[0] == ["CPUExecutionProvider"]  # other model hash -> CPU
    data = json.loads((tmp_path / perf.CALIBRATION_FILE).read_text())
    assert data["version"] == perf.CALIBRATION_VERSION and "m" in data["models"]


def test_partition_summary_parser():
    log = ("[I:onnxruntime:, coreml_execution_provider.cc:123 GetCapability] CoreMLExecutionProvider::GetCapability,"
           " number of partitions supported by CoreML: 3 number of nodes in the graph: 1200 number of nodes "
           "supported by CoreML: 1150")
    assert perf._partition_summary(log) == {"partitions": 3, "nodes": 1200, "nodes_coreml": 1150,
                                            "fraction_coreml": 0.9583}
    assert perf._partition_summary("nothing") == {}


class _FakeSession:
    """Stand-in for a static-shape (batch 2) onnxruntime session."""

    class _IO:
        def __init__(self, name):
            self.name = name

    def __init__(self, batch=None):
        self.batch = batch
        self.calls = []

    def get_outputs(self):
        return [self._IO("last_hidden_state"), self._IO("pooler_output")]

    def get_inputs(self):
        return [self._IO("pixel_values")]

    def run(self, _names, feeds):
        x = feeds["pixel_values"]
        self.calls.append(x.shape[0])
        if self.batch is not None:
            assert x.shape[0] == self.batch
        pooled = np.concatenate([x.mean((2, 3)), x.std((2, 3))], 1)
        return [x[:, :, :2, :2].reshape(len(x), 1, -1), pooled]


@pytest.mark.parametrize("n", [1, 2, 3, 5])
def test_embed_crops_static_batch_chunks_exactly(n):
    from aesthetica.aesthetics import appearance as A
    crops = np.random.default_rng(n).integers(0, 255, (n, 224, 224, 3)).astype(np.uint8)
    ref = A.embed_crops(crops, _FakeSession())
    s = _FakeSession(batch=2)
    A._STATIC_BATCH[id(s)] = 2
    try:
        got = A.embed_crops(crops, s)
    finally:
        A._STATIC_BATCH.pop(id(s), None)
    assert got.shape == ref.shape == (n, 6)
    assert np.allclose(got, ref, atol=1e-6)
    assert s.calls == [2] * ((n + 1) // 2)


@pytest.mark.skipif(not (_app_ok() and _lm_ok()), reason="appearance model or landmarker not installed")
def test_verify_coreml_report_on_cpu_only_platform(monkeypatch, tmp_path):
    monkeypatch.setenv("AESTHETICA_CACHE_DIR", str(tmp_path))
    monkeypatch.setattr(perf, "coreml_available", lambda: False)
    crops = perf.test_crops(4)
    assert crops.shape == (4, 224, 224, 3) and crops.dtype == np.uint8
    rep = perf.verify_coreml(crops=crops, n_timing=1, write=True)
    assert rep["model_sha_ok"] and rep["cpu_ms_per_face"] > 0
    assert rep["enable"] is False and rep["configs"] == []
    assert json.loads((tmp_path / perf.CALIBRATION_FILE).read_text())["models"][rep["model_id"]]["enable"] is False


@pytest.mark.skipif(not _app_ok(), reason="appearance model not installed")
def test_appearance_session_uses_cpu_by_default_and_reports(monkeypatch):
    from aesthetica.aesthetics import appearance as A
    sess = A._session()
    info = A.SESSION_INFO[str(A.model_path())]
    if os.uname().sysname != "Darwin":
        assert info["provider"] == "CPUExecutionProvider" and sess.get_providers() == ["CPUExecutionProvider"]
    assert info["load_s"] >= 0


# ------------------------------------------------------------------------------------------------ segmentation
@pytest.mark.skipif(not _seg_ok(), reason="segmentation models not installed")
def test_segmenter_max_side_downscales_large_inputs_only():
    from aesthetica.segment import models
    big = np.random.default_rng(0).integers(0, 255, (1500, 2000, 3)).astype(np.uint8)
    view = big[100:1400, 50:1950]                                   # non-contiguous crop view
    p = models.run(models.MULTICLASS_MODEL, view, max_side=1024)
    assert p.shape[:2] == (round(1300 * 1024 / 1900), 1024) and p.shape[2] == 6
    small = big[:600, :800]
    assert models.run(models.MULTICLASS_MODEL, small, max_side=1024).shape[:2] == (600, 800)
    assert models.run(models.MULTICLASS_MODEL, small).shape[:2] == (600, 800)


@pytest.mark.skipif(not (_seg_ok() and _lm_ok()), reason="segmentation / landmark models not installed")
def test_segment_input_cap_identical_for_small_and_close_for_large(monkeypatch):
    import cv2

    import aesthetica.segment.core as SC
    from aesthetica.detect import detect_faces
    from aesthetica.detect._selftest_image import jpeg_bytes
    from aesthetica.segment import segment
    from aesthetica.types import ImageInput
    rgb = np.asarray(Image.open(pyio.BytesIO(jpeg_bytes())).convert("RGB"))

    def masks(img, cap):
        monkeypatch.setattr(SC, "SEG_INPUT_MAX_SIDE", cap)
        f = detect_faces(img, tta=1)[0]
        return segment(img, f)
    small = ImageInput(input_id="s", kind="image", source_path="", rgb=cv2.resize(rgb, (640, 640)))
    a, b = masks(small, None), masks(small, 1024)
    for k in ("hair", "face_skin", "background", "hair_segmenter"):
        assert np.array_equal(a.roi_mask(k), b.roi_mask(k)), k                  # <= 1024 px: unchanged
    big = np.full((2400, 3200, 3), 128, np.uint8)
    big[100:2300, 500:2700] = cv2.resize(rgb, (2200, 2200), interpolation=cv2.INTER_CUBIC)
    img = ImageInput(input_id="b", kind="image", source_path="", rgb=big)
    a, b = masks(img, None), masks(img, 1024)
    for k in ("hair", "face_skin", "background"):
        ma, mb = a.roi_mask(k) > 0.5, b.roi_mask(k) > 0.5
        iou = (ma & mb).sum() / max(1, (ma | mb).sum())
        assert iou > 0.97, (k, iou)


@pytest.mark.skipif(not _seg_ok(), reason="segmentation models not installed")
def test_segment_model_info_hash_cached_and_correct():
    from aesthetica.segment import models
    i1 = models.model_info(models.HAIR_MODEL)
    assert i1["sha256"] == hashlib.sha256(Path(i1["path"]).read_bytes()).hexdigest()
    t = time.perf_counter()
    for _ in range(20):
        assert models.model_info(models.HAIR_MODEL) == i1
    assert time.perf_counter() - t < 0.5


# ------------------------------------------------------------------------------------------------ YAML loader
def test_c_yaml_loader_matches_python_loader():
    yaml = pytest.importorskip("yaml")
    loader = getattr(yaml, "CSafeLoader", yaml.SafeLoader)
    for name in ("measurements.yaml", "landmark_map.yaml", "models.yaml", "aesthetic_model.yaml"):
        p = ROOT / "registry" / name
        if not p.exists():
            continue
        txt = p.read_text(encoding="utf-8")
        assert yaml.load(txt, Loader=loader) == yaml.safe_load(txt), name


# ------------------------------------------------------------------------------------------------ server warm-up
class _Sink(pyio.StringIO):
    def messages(self):
        return [json.loads(x) for x in self.getvalue().splitlines() if x.strip()]


def test_server_warmup_disabled_by_default_in_class():
    from aesthetica.server import Server
    out = _Sink()
    srv = Server(rx=pyio.StringIO(""), tx=out)
    srv.handle_line(json.dumps({"jsonrpc": "2.0", "id": 1, "method": "ping"}))
    assert out.messages()[0]["result"]["warmup"] == {"status": "disabled"}
    srv._pool.shutdown(wait=True)


@pytest.mark.skipif(not _lm_ok(), reason="face_landmarker.task not installed")
def test_server_warmup_runs_first_and_is_reported(tmp_path):
    from aesthetica.detect._selftest_image import jpeg_bytes
    from aesthetica.server import Server
    out = _Sink()
    srv = Server(rx=pyio.StringIO(""), tx=out, warmup=True)
    t0 = time.time()
    while srv.warmup_state["status"] in ("queued", "running") and time.time() - t0 < 300:
        time.sleep(0.05)
    assert srv.warmup_state["status"] == "done", srv.warmup_state
    srv.handle_line(json.dumps({"jsonrpc": "2.0", "id": 1, "method": "ping"}))
    p = tmp_path / "f.jpg"
    p.write_bytes(jpeg_bytes())
    srv.handle_line(json.dumps({"jsonrpc": "2.0", "id": 2, "method": "quick_check", "params": {"path": str(p)}}))
    t0 = time.time()
    while srv._jobs and time.time() - t0 < 120:
        time.sleep(0.05)
    srv._pool.shutdown(wait=True)
    msgs = {m.get("id"): m for m in out.messages()}
    assert msgs[1]["result"]["warmup"]["status"] == "done" and msgs[1]["result"]["warmup"]["seconds"] > 0
    assert msgs[2]["result"]["face_detected"]
    assert not list(tmp_path.glob("**/result.json"))                 # warm-up writes nothing


def test_server_warmup_cancelled_by_shutdown():
    from aesthetica.server import Server
    out = _Sink()
    srv = Server(rx=pyio.StringIO(json.dumps({"jsonrpc": "2.0", "id": 9, "method": "shutdown"}) + "\n"), tx=out,
                 warmup=True)
    t0 = time.time()
    assert srv.serve_forever() == 0
    assert time.time() - t0 < 120
    assert srv.warmup_state["status"] in ("cancelled", "done", "failed")
    assert out.messages()[-1]["id"] == 9
