"""Command line interface.

    python -m aesthetica analyze <paths...> --out DIR [--sex male|female|unspecified] [--tta K]
    python -m aesthetica serve                      # JSON-RPC 2.0 over stdin/stdout (see server.py)
    python -m aesthetica selftest [--json]          # model presence + SHA-256, detection on a bundled image

Logs go to stderr only. ``analyze`` prints a one-line JSON summary to stdout.
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import time


def _setup_logging(level: str = "INFO") -> None:
    logging.basicConfig(stream=sys.stderr, level=getattr(logging, level.upper(), logging.INFO),
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    os.environ.setdefault("GLOG_minloglevel", "2")       # quieten MediaPipe C++ logging
    os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "2")


def cmd_analyze(a) -> int:
    from .errors import CancelledError
    from .pipeline import analyze
    out = a.out
    os.makedirs(out, exist_ok=True)
    last = [0.0]

    def progress(stage, frac, msg):
        if frac - last[0] >= 0.05 or frac >= 1.0:
            last[0] = frac
            print(f"[{frac * 100:5.1f}%] {stage}: {msg}", file=sys.stderr, flush=True)

    opts = {"output_dir": out, "sex_presentation": a.sex, "tta": a.tta, "max_video_frames": a.max_video_frames,
            "frameworks": a.frameworks.split(",") if a.frameworks else []}
    t0 = time.time()
    try:
        res = analyze(a.paths, opts, progress)
    except CancelledError:
        print(json.dumps({"status": "cancelled"}))
        return 130
    summary = {"status": res["status"], "analysis_id": res["analysis_id"], "result": res.get("result_path"),
               "n_inputs": len(res["inputs"]), "faces_detected": sum(1 for e in res["inputs"] if e["face_detected"]),
               "limitations": res["limitations"], "seconds": round(time.time() - t0, 2)}
    print(json.dumps(summary))
    return 0 if res["status"] in ("complete", "partial", "qualitative_only") else 2


def cmd_serve(a) -> int:
    from .server import serve
    return serve()


def _sha256(path) -> str:
    import hashlib
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def run_selftest() -> dict:
    """Checks: library imports, model files (+SHA-256 against registry/models.yaml), symmetry permutation,
    detection + pose + pipeline on the bundled synthetic face. No rendering, no network."""
    import tempfile
    from pathlib import Path

    from .paths import models_dir, registry_dir, repo_root
    checks = []

    def add(name, ok, detail=""):
        checks.append({"name": name, "ok": bool(ok), "detail": detail})

    try:
        import cv2
        import mediapipe
        import numpy
        import PIL
        add("imports", True, f"numpy {numpy.__version__}, opencv {cv2.__version__}, mediapipe {mediapipe.__version__}, "
                             f"pillow {PIL.__version__}")
    except Exception as e:  # pragma: no cover
        add("imports", False, f"{type(e).__name__}: {e}")
    try:
        import pillow_heif  # noqa: F401
        add("heic_support", True, f"pillow-heif {pillow_heif.__version__}")
    except Exception as e:  # pragma: no cover
        add("heic_support", False, f"{type(e).__name__}: {e}")
    # models + hashes
    from .detect.landmarker import _resolve_model
    lm_path = Path(_resolve_model())
    add("face_landmarker_present", lm_path.exists(), str(lm_path.name))
    try:
        import yaml
        reg = yaml.load((registry_dir() / "models.yaml").read_text(), Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader)) or {}
        for m in reg.get("models", []) or []:
            fn, sha = m.get("file_name"), m.get("sha256")
            if not fn or not sha:
                continue
            cands = [repo_root() / fn, models_dir() / Path(fn).name, models_dir() / Path(*Path(fn).parts[1:])]
            f = next((c for c in cands if c.exists()), None)
            if f is None:
                add(f"model:{m.get('id')}", m.get("id") != "mediapipe_face_landmarker", f"{fn} not installed")
                continue
            got = _sha256(f)
            add(f"model:{m.get('id')}", got == sha, f"sha256 {'match' if got == sha else 'MISMATCH ' + got[:16]}")
    except FileNotFoundError:
        add("registry_models_yaml", False, "registry/models.yaml not found (hashes not verified)")
    except Exception as e:  # noqa: BLE001
        add("registry_models_yaml", False, f"{type(e).__name__}: {e}")
    # topology
    from .detect.topology import SYMMETRY_PERM, symmetry_diagnostics
    d = symmetry_diagnostics(SYMMETRY_PERM)
    add("symmetry_permutation", d["involution"] and d["max_residual_cm"] < 1e-6 and
        d["triangles_mirrored"] == d["n_triangles"], str(d))
    # detection on the bundled image
    from .detect._selftest_image import jpeg_bytes
    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / "selftest_face.jpg"
        p.write_bytes(jpeg_bytes())
        try:
            from .detect import detect_faces
            from .geometry import estimate_camera_pose
            from .io import load_image
            img = load_image(str(p))
            t0 = time.time()
            faces = detect_faces(img, tta=4)
            dt = time.time() - t0
            ok = len(faces) == 1 and faces[0].landmarks.shape == (478, 3)
            add("detect_bundled_face", ok, f"{len(faces)} face(s), {dt:.2f}s with TTA 4")
            if ok:
                pose = estimate_camera_pose(img, faces[0])
                add("pose_bundled_face", abs(pose.yaw) < 20 and abs(pose.roll) < 15,
                    f"yaw {pose.yaw:.1f} pitch {pose.pitch:.1f} roll {pose.roll:.1f} ({pose.view_class})")
            from .pipeline import analyze
            res = analyze([str(p)], {"output_dir": str(Path(td) / "out"), "tta": 2})
            add("pipeline_bundled_face", res["status"] != "failed" and res["inputs"][0]["face_detected"]
                and (Path(td) / "out" / "result.json").exists(), f"status {res['status']}")
        except Exception as e:  # noqa: BLE001
            add("detect_bundled_face", False, f"{type(e).__name__}: {e}")
    return {"ok": all(c["ok"] for c in checks), "checks": checks}


def cmd_selftest(a) -> int:
    rep = run_selftest()
    if a.json:
        print(json.dumps(rep, indent=1))
    else:
        for c in rep["checks"]:
            print(f"[{'PASS' if c['ok'] else 'FAIL'}] {c['name']}: {c.get('detail', '')}")
        print("OK" if rep["ok"] else "FAILED")
    return 0 if rep["ok"] else 1


def main(argv=None) -> int:
    # Thread pools sized for the machine (Apple Silicon: performance cores only) BEFORE numpy/scipy/onnxruntime load
    # their BLAS / thread pools (aesthetica/perf.py, docs/PERFORMANCE.md). Explicit environment values win.
    from .perf import apply_env
    apply_env()
    ap = argparse.ArgumentParser(prog="aesthetica", description="Aesthetica local analysis engine")
    ap.add_argument("--log-level", default=os.environ.get("AESTHETICA_LOG_LEVEL", "WARNING"))
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("analyze", help="analyse photos / videos")
    p.add_argument("paths", nargs="+")
    p.add_argument("--out", required=True, help="output directory (result.json + artifacts)")
    p.add_argument("--sex", default="unspecified", choices=["male", "female", "unspecified"],
                   help="user-selected presentation for reference ranges (never inferred)")
    p.add_argument("--tta", type=int, default=8, help="test-time-augmentation passes (1 = off)")
    p.add_argument("--max-video-frames", type=int, default=8)
    p.add_argument("--frameworks", default="")
    p.set_defaults(fn=cmd_analyze)
    p = sub.add_parser("serve", help="JSON-RPC 2.0 server on stdin/stdout")
    p.set_defaults(fn=cmd_serve)
    p = sub.add_parser("selftest", help="verify models and run a bundled detection test")
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_selftest)
    a = ap.parse_args(argv)
    _setup_logging(a.log_level)
    # A-11: MediaPipe Tasks phones home (play.googleapis.com/log); block all proxy-aware egress before any model loads.
    from .offline import enforce_offline
    enforce_offline()
    return int(a.fn(a) or 0)


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
