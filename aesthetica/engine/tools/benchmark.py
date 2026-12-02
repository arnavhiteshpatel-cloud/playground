#!/usr/bin/env python3
"""Aesthetica engine performance benchmark (Team 14).  Runs anywhere the engine runs (Linux dev container, macOS
arm64 CI runner, the user's Mac); inputs are generated at run time from TRACKED, non-personal assets only:

* ``face`` stills: the engine's bundled self-test face (``aesthetica/detect/_selftest_image.py``: 320 px SYNTHETIC
  StyleGAN2 face, MIT-tagged, not a real person) upscaled to 1024 px and placed in a 12 MP (4032x3024) frame with
  phone-like EXIF (26 mm equivalent).  ``--faces-dir data/dev_faces`` (git-ignored, synthetic GAN faces) uses a
  native 1024 px face instead (dev container numbers).
* ``render`` stills and videos: a small software rasteriser (numpy/OpenCV, below) of the CC-BY 3.0 Lee Perry-Smith
  head scan in ``validation/harness/assets`` (Infinite-Realities; closed eyes, no hair) with exact yaw/pitch/roll.
  Multi-image = 3 renders at yaw -25/0/+25 deg; videos = head-turn clips (hold, yaw sweep +-40 deg with a nod, hold)
  at 720p (12 s) and 1080p (60 s, full mode), H.264 via ffmpeg when present, else MPEG-4 via OpenCV.

Measured (see docs/PERFORMANCE.md for the reference tables):
  rpc        fresh ``python -m aesthetica serve``: spawn -> first ``ping`` (cold start), ping latency (idle and while
             an analysis runs), first (process-cold: model loads) vs second (warm) ``analyze``, quick_check, export,
             cancel latency, progress-notification count / largest gap (UI granularity)
  stages     per-stage times at 1024 px and 12 MP in a worker process: decode, detect with TTA K=1/4/8, geometry,
             segment, quality, measure, appearance embedding, then the pipeline's own stage log (reconstruct,
             fusion, aesthetics, guidance, recommend) and the PDF export; model-load (cold) costs separately
  scenarios  single photo, 3 photos, 12 s 720p video, 60 s 1080p video (full), each simulation kind
  memory     peak RSS per scenario (Linux: exact VmHWM, reset per scenario; macOS: 50 ms RSS sampling + the
             worker's ru_maxrss high-water mark) and CPU utilisation (CPU seconds / wall seconds = average busy cores)
  accel      Core ML vs CPU for the SigLIP model (``aesthetica.perf.verify_coreml``; macOS arm64 only) and a probe of
             MediaPipe's GPU delegate (subprocess; macOS only by default)
  sweep      (--sweep) thread-count sweeps for BLAS, ONNX Runtime and OpenCV

Usage:
  python engine/tools/benchmark.py --mode short            # CI (< 3 min on a 3-core M1 runner)
  python engine/tools/benchmark.py --mode full --sweep     # everything incl. 60 s 1080p video
  options: --out DIR (default validation/out/benchmark/<timestamp>), --json PATH, --md PATH, --python PY (engine
  interpreter, default this one), --faces-dir DIR, --only rpc,stages,multi,video,simulate,accel,sweep, --legacy
  (dev only: disable this team's optimisations to measure "before"), --coreml-calibrate (write the calibration)
Exit code is 0 unless the benchmark itself crashes: timings are reported, never asserted.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ENGINE = ROOT / "engine"
ASSETS = ROOT / "validation" / "harness" / "assets"
HERE = Path(__file__).resolve()


# ================================================================================================ helpers
def _median(xs):
    xs = sorted(x for x in xs if x is not None)
    if not xs:
        return None
    n = len(xs)
    return xs[n // 2] if n % 2 else 0.5 * (xs[n // 2 - 1] + xs[n // 2])


def _pct(xs, q):
    xs = sorted(x for x in xs if x is not None)
    if not xs:
        return None
    k = min(len(xs) - 1, max(0, int(math.ceil(q * len(xs))) - 1))
    return xs[k]


def _r(x, nd=3):
    return None if x is None else round(float(x), nd)


def _log(*a):
    print("[bench]", *a, file=sys.stderr, flush=True)


# ================================================================================================ process sampler
class ProcSampler(threading.Thread):
    """Samples RSS and CPU time of a child process. Linux: /proc (and exact VmHWM, reset per window via
    /proc/<pid>/clear_refs); macOS/other: `ps`. Windows (begin/end) give per-scenario peak RSS and CPU seconds."""

    def __init__(self, pid: int, interval: float = 0.05):
        super().__init__(daemon=True)
        self.pid = pid
        self.interval = interval if sys.platform.startswith("linux") else max(interval, 0.1)
        self.lock = threading.Lock()
        self.win = None
        self.stop_ev = threading.Event()
        self.linux = os.path.exists(f"/proc/{pid}/status")
        self.tick = os.sysconf("SC_CLK_TCK") if hasattr(os, "sysconf") else 100
        self.hwm_resettable = None
        self.last = (None, None)

    def read(self):
        try:
            if self.linux:
                rss = None
                with open(f"/proc/{self.pid}/status") as fh:
                    for line in fh:
                        if line.startswith("VmRSS:"):
                            rss = int(line.split()[1]) * 1024
                            break
                with open(f"/proc/{self.pid}/stat") as fh:
                    parts = fh.read().rsplit(")", 1)[1].split()
                cpu = (int(parts[11]) + int(parts[12])) / self.tick
                return rss, cpu
            out = subprocess.run(["ps", "-o", "rss=,time=", "-p", str(self.pid)], capture_output=True, text=True,
                                 timeout=5).stdout.split()
            if len(out) < 2:
                return None, None
            rss = int(out[0]) * 1024
            t = out[1].replace("-", ":").split(":")
            cpu = 0.0
            for part in t:
                cpu = cpu * 60 + float(part)
            return rss, cpu
        except Exception:  # noqa: BLE001
            return None, None

    def hwm(self):
        if not self.linux:
            return None
        try:
            with open(f"/proc/{self.pid}/status") as fh:
                for line in fh:
                    if line.startswith("VmHWM:"):
                        return int(line.split()[1]) * 1024
        except OSError:
            return None
        return None

    def _reset_hwm(self):
        if not self.linux or self.hwm_resettable is False:
            return
        try:
            with open(f"/proc/{self.pid}/clear_refs", "w") as fh:
                fh.write("5")
            self.hwm_resettable = True
        except OSError:
            self.hwm_resettable = False

    def run(self):
        while not self.stop_ev.is_set():
            rss, cpu = self.read()
            if rss is not None:
                self.last = (rss, cpu)
                with self.lock:
                    if self.win is not None:
                        self.win["peak"] = max(self.win["peak"], rss)
            self.stop_ev.wait(self.interval)

    def begin(self, name):
        self._reset_hwm()
        rss, cpu = self.read()
        with self.lock:
            self.win = {"name": name, "t0": time.perf_counter(), "peak": rss or 0, "rss0": rss, "cpu0": cpu}

    def end(self):
        rss, cpu = self.read()
        with self.lock:
            w, self.win = self.win, None
        if w is None:
            return {}
        wall = time.perf_counter() - w["t0"]
        peak = max(w["peak"], rss or 0)
        h = self.hwm() if self.hwm_resettable else None
        if h:
            peak = max(peak, h)
        cpu_s = (cpu - w["cpu0"]) if (cpu is not None and w["cpu0"] is not None) else None
        return {"peak_rss_mb": _r(peak / 2 ** 20, 0) if peak else None,
                "rss_start_mb": _r((w["rss0"] or 0) / 2 ** 20, 0), "cpu_s": _r(cpu_s, 2), "wall_s": _r(wall, 3),
                "avg_busy_cores": _r(cpu_s / wall, 2) if (cpu_s is not None and wall > 0) else None,
                "peak_method": "VmHWM (exact)" if h else "sampled RSS"}

    def stop(self):
        self.stop_ev.set()


# ================================================================================================ inputs
def _load_glb(path: Path):
    import numpy as np
    b = path.read_bytes()
    _, _, _ = struct.unpack("<III", b[:12])
    l0, _ = struct.unpack("<II", b[12:20])
    js = json.loads(b[20:20 + l0])
    off = 20 + l0
    l1, _ = struct.unpack("<II", b[off:off + 8])
    binc = b[off + 8: off + 8 + l1]
    prim = js["meshes"][0]["primitives"][0]

    def acc(i):
        a = js["accessors"][i]
        bv = js["bufferViews"][a["bufferView"]]
        dt = {5123: np.uint16, 5125: np.uint32, 5126: np.float32}[a["componentType"]]
        n = {"SCALAR": 1, "VEC2": 2, "VEC3": 3}[a["type"]]
        start = bv.get("byteOffset", 0) + a.get("byteOffset", 0)
        return np.frombuffer(binc, dt, count=a["count"] * n, offset=start).reshape(a["count"], n)
    V = acc(prim["attributes"]["POSITION"]).astype(np.float64)
    N = acc(prim["attributes"]["NORMAL"]).astype(np.float64)
    UV = acc(prim["attributes"]["TEXCOORD_0"]).astype(np.float64)
    F = acc(prim["indices"]).reshape(-1, 3).astype(np.int64)
    return V, N, UV, F


class HeadRenderer:
    """Minimal software rasteriser of the CC-BY head scan (validation/harness/assets), harness conventions:
    1 model unit = 0.05 m, pivot = (0, 1.5, 0.7) units, camera on +z at (dist + 0.0945) m from the pivot,
    rotation Euler YXZ (yaw, pitch, roll), f35 via the 43.27 mm diagonal. Painter's-algorithm triangle-id buffer
    (back faces culled), perspective-correct UV/normal interpolation, Lambert key + ambient light in linear sRGB."""

    S, PIVOT, NOSE_Z = 0.05, (0.0, 1.5, 0.7), 0.0945

    def __init__(self):
        import cv2
        import numpy as np
        self.np, self.cv2 = np, cv2
        self.V, self.N, self.UV, self.F = _load_glb(ASSETS / "LeePerrySmith.glb")
        tex = cv2.cvtColor(cv2.imread(str(ASSETS / "Map-COL.jpg")), cv2.COLOR_BGR2RGB).astype(np.float32) / 255.0
        self.tex_lin = np.where(tex <= 0.04045, tex / 12.92, ((tex + 0.055) / 1.055) ** 2.4).astype(np.float32)

    def render(self, W=1024, H=1365, yaw=0.0, pitch=0.0, roll=0.0, f35=26.0, dist=0.45, light=(0.35, 0.45, 1.0),
               key=1.6, amb=0.45, bg=(154, 154, 154), noise=1.5, seed=0):
        np, cv2 = self.np, self.cv2
        d2r = math.pi / 180
        cy_, sy_ = math.cos(yaw * d2r), math.sin(yaw * d2r)
        cx_, sx_ = math.cos(pitch * d2r), math.sin(pitch * d2r)
        cz_, sz_ = math.cos(roll * d2r), math.sin(roll * d2r)
        Ry = np.array([[cy_, 0, sy_], [0, 1, 0], [-sy_, 0, cy_]])
        Rx = np.array([[1, 0, 0], [0, cx_, -sx_], [0, sx_, cx_]])
        Rz = np.array([[cz_, -sz_, 0], [sz_, cz_, 0], [0, 0, 1]])
        R = Ry @ Rx @ Rz
        P = ((self.V - np.array(self.PIVOT)) * self.S) @ R.T          # world (three.js: y up, z to camera)
        Nw = self.N @ R.T
        camd = dist + self.NOSE_Z
        z = camd - P[:, 2]                                              # depth along the optical axis
        f = f35 * math.hypot(W, H) / 43.2666
        u = f * P[:, 0] / z + W / 2.0
        v = -f * P[:, 1] / z + H / 2.0
        tri = self.F
        p0, p1, p2 = (np.c_[u, v][tri[:, k]] for k in range(3))
        area = (p1[:, 0] - p0[:, 0]) * (p2[:, 1] - p0[:, 1]) - (p1[:, 1] - p0[:, 1]) * (p2[:, 0] - p0[:, 0])
        front = area < 0                                                # image y down flips the winding
        idx = np.where(front)[0]
        order = idx[np.argsort(-z[tri[idx]].mean(1))]                   # far -> near
        ids = np.full((H, W), -1, np.int32)
        pts = np.round(np.stack([p0, p1, p2], 1) * 16).astype(np.int32)
        for t in order:
            cv2.fillConvexPoly(ids, pts[t], int(t), lineType=cv2.LINE_8, shift=4)
        ys, xs = np.nonzero(ids >= 0)
        t = ids[ys, xs]
        a, b, c = p0[t], p1[t], p2[t]
        px = np.c_[xs + 0.5, ys + 0.5]
        den = (b[:, 1] - c[:, 1]) * (a[:, 0] - c[:, 0]) + (c[:, 0] - b[:, 0]) * (a[:, 1] - c[:, 1])
        den = np.where(np.abs(den) < 1e-12, 1e-12, den)
        w0 = ((b[:, 1] - c[:, 1]) * (px[:, 0] - c[:, 0]) + (c[:, 0] - b[:, 0]) * (px[:, 1] - c[:, 1])) / den
        w1 = ((c[:, 1] - a[:, 1]) * (px[:, 0] - c[:, 0]) + (a[:, 0] - c[:, 0]) * (px[:, 1] - c[:, 1])) / den
        w = np.clip(np.c_[w0, w1, 1 - w0 - w1], 0, 1)
        iz = 1.0 / z[tri[t]]
        wz = w * iz
        wz /= wz.sum(1, keepdims=True)                                  # perspective-correct weights
        uv = (self.UV[tri[t]] * wz[:, :, None]).sum(1)
        nn = (Nw[tri[t]] * wz[:, :, None]).sum(1)
        nn /= np.linalg.norm(nn, axis=1, keepdims=True) + 1e-12
        th, tw = self.tex_lin.shape[:2]
        npx = len(uv)
        cols = 1024
        rows = (npx + cols - 1) // cols                                 # remap needs maps < 32767 per side
        mapx = np.zeros(rows * cols, np.float32)
        mapy = np.zeros(rows * cols, np.float32)
        mapx[:npx] = uv[:, 0] * tw - 0.5
        mapy[:npx] = uv[:, 1] * th - 0.5
        alb = cv2.remap(self.tex_lin, mapx.reshape(rows, cols), mapy.reshape(rows, cols), cv2.INTER_LINEAR,
                        borderMode=cv2.BORDER_REFLECT).reshape(-1, 3)[:npx]
        L = np.asarray(light, float)
        L = L / np.linalg.norm(L)
        shade = amb + key * np.clip(nn @ L, 0, None)
        lin = alb * shade[:, None] * 0.8
        img = np.empty((H, W, 3), np.float32)
        g = np.linspace(1.0, 0.85, H, dtype=np.float32)[:, None, None]
        bgl = (np.asarray(bg, np.float32) / 255.0) ** 2.2
        img[:] = bgl * g
        img[ys, xs] = lin
        srgb = np.where(img <= 0.0031308, 12.92 * img, 1.055 * np.power(np.clip(img, 0, None), 1 / 2.4) - 0.055)
        out = np.clip(srgb * 255.0, 0, 255).astype(np.float32)
        out = cv2.GaussianBlur(out, (0, 0), 0.6)                          # soften aliased silhouette edges
        if noise:
            out += np.random.default_rng(seed).normal(0, noise, out.shape).astype(np.float32)
        return np.clip(out + 0.5, 0, 255).astype(np.uint8)


def _exif_bytes(W, H, f35=26, focal_mm=6.86, make="SyntheticCam", model="Benchmark 12MP"):
    from PIL import Image
    ex = Image.Exif()
    ex[0x010F] = make
    ex[0x0110] = model
    ifd = ex.get_ifd(0x8769)
    ifd[0xA405] = int(f35)
    ifd[0x920A] = float(focal_mm)
    ifd[0xA002] = int(W)
    ifd[0xA003] = int(H)
    return ex.tobytes()


def _face_source(faces_dir):
    """RGB uint8 face image: a native dev face (git-ignored dir, local runs) or the bundled 320 px self-test face."""
    import io

    import numpy as np
    from PIL import Image
    if faces_dir:
        cands = sorted(Path(faces_dir).glob("tpdne_1.jpg")) or sorted(Path(faces_dir).glob("*.jpg"))
        if cands:
            return np.asarray(Image.open(cands[0]).convert("RGB")), f"{cands[0].name} (dev face, synthetic GAN)"
    sys.path.insert(0, str(ENGINE))
    from aesthetica.detect._selftest_image import jpeg_bytes
    return (np.asarray(Image.open(io.BytesIO(jpeg_bytes())).convert("RGB")),
            "bundled self-test face (synthetic StyleGAN2, 320 px) upscaled")


def _photo_like(img, seed, noise=2.0, sharpen=0.6):
    import cv2
    import numpy as np
    x = img.astype(np.float32)
    if sharpen:
        x = cv2.addWeighted(x, 1 + sharpen, cv2.GaussianBlur(x, (0, 0), 1.2), -sharpen, 0)
    x += np.random.default_rng(seed).normal(0, noise, x.shape).astype(np.float32)
    return np.clip(x + 0.5, 0, 255).astype(np.uint8)


def make_inputs(out: Path, mode: str, faces_dir=None, want_video=True) -> dict:
    import cv2
    import numpy as np
    from PIL import Image
    out.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()
    inp: dict = {"notes": {}}
    face, src_note = _face_source(faces_dir)
    inp["notes"]["face"] = src_note
    # ---- 1024 px still
    f1024 = face if face.shape[0] == 1024 else cv2.resize(face, (1024, 1024), interpolation=cv2.INTER_LANCZOS4)
    if face.shape[0] != 1024:
        f1024 = _photo_like(f1024, 1)
    p = out / "face_1024.jpg"
    Image.fromarray(f1024).save(p, "JPEG", quality=92, exif=_exif_bytes(1024, 1024, model="Benchmark 1MP"))
    inp["face_1024"] = str(p)
    # ---- 12 MP still (4032x3024, face ~2300 px tall) with phone-like EXIF
    W, H = 4032, 3024
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    bg = (140 + 25 * (xx / W) - 20 * (yy / H)).astype(np.float32)
    canvas = np.repeat(bg[..., None], 3, 2)
    canvas[..., 2] += 8
    side = 2300
    big = cv2.resize(face, (side, side), interpolation=cv2.INTER_CUBIC).astype(np.float32)
    x0, y0 = (W - side) // 2, (H - side) // 2 + 200
    y1 = min(H, y0 + side)
    canvas[y0:y1, x0:x0 + side] = big[: y1 - y0]
    canvas = _photo_like(np.clip(canvas, 0, 255).astype(np.uint8), 2, noise=2.5, sharpen=0.4)
    p = out / "face_12mp.jpg"
    Image.fromarray(canvas).save(p, "JPEG", quality=90, exif=_exif_bytes(W, H))
    inp["face_12mp"] = str(p)
    del canvas, big, yy, xx, bg
    # ---- head-scan renders: 3 photos at yaw -25/0/+25
    rend = HeadRenderer()
    t1 = time.perf_counter()
    multi = []
    for k, yaw in enumerate((-25.0, 0.0, 25.0)):
        im = rend.render(1024, 1365, yaw=yaw, pitch=2.0, f35=26, dist=0.45, seed=10 + k)
        p = out / f"render_yaw{int(yaw):+d}.jpg"
        Image.fromarray(im).save(p, "JPEG", quality=92, exif=_exif_bytes(1024, 1365, model="Benchmark render"))
        multi.append(str(p))
    inp["multi3"] = multi
    inp["notes"]["render_s_per_frame_1024x1365"] = _r((time.perf_counter() - t1) / 3, 3)
    inp["notes"]["renders"] = "CC-BY 3.0 Lee Perry-Smith head scan (Infinite-Realities), software-rendered"
    # ---- videos
    if want_video:
        specs = [("video_12s_720p", 720, 1280, 12.0, 49)]
        if mode == "full":
            specs.append(("video_60s_1080p", 1080, 1920, 60.0, 61))
        for name, vw, vh, dur, n_unique in specs:
            t2 = time.perf_counter()
            try:
                path, codec = make_video(rend, out / f"{name}.mp4", vw, vh, dur, n_unique)
            except Exception as e:  # noqa: BLE001 - report, keep benchmarking the rest
                inp["notes"][name] = {"error": f"{type(e).__name__}: {e}"}
                continue
            inp[name] = str(path)
            inp["notes"][name] = {"codec": codec, "seconds_to_generate": _r(time.perf_counter() - t2, 1),
                                  "unique_rendered_poses": n_unique, "size": [vw, vh], "duration_s": dur}
    inp["notes"]["generate_s"] = _r(time.perf_counter() - t0, 1)
    return inp


def _traj(t: float, dur: float) -> tuple[float, float]:
    """Head-turn trajectory (deg): 1.5 s hold, sinusoidal yaw sweeps +-40 deg (period 8 s) with a +-4 deg nod,
    then 1 s hold; repeats for long clips."""
    if t < 1.5 or t > dur - 1.0:
        return 0.0, 0.0
    tt = t - 1.5
    return 40.0 * math.sin(2 * math.pi * tt / 8.0), 4.0 * math.sin(2 * math.pi * tt / 5.0)


def make_video(rend, path: Path, W: int, H: int, dur: float, n_unique: int, fps: int = 30):
    import numpy as np
    yaws = np.linspace(-40, 40, n_unique)
    cache = {}
    n = int(round(dur * fps))
    rng = np.random.default_rng(5)
    noise_bank = [rng.normal(0, 1.8, (H, W, 3)).astype(np.float32) for _ in range(4)]

    import cv2

    def frame(k):
        yaw, pitch = _traj(k / fps, dur)
        j = int(np.argmin(np.abs(yaws - yaw)))
        pq = round(pitch / 4.0) * 4.0
        key = (j, pq)
        if key not in cache:          # rendered at half resolution and upscaled (phone video is soft anyway)
            r = rend.render(W // 2, H // 2, yaw=float(yaws[j]), pitch=pq, f35=26, dist=0.40, noise=0)
            cache[key] = cv2.resize(r, (W, H), interpolation=cv2.INTER_CUBIC).astype(np.float32)
        f = cache[key] + noise_bank[k % 4]
        return np.clip(f + 0.5, 0, 255).astype(np.uint8)

    ff = shutil.which("ffmpeg")
    if ff:
        cmd = [ff, "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(fps),
               "-i", "-", "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-pix_fmt", "yuv420p", "-g", "60",
               "-movflags", "+faststart", str(path)]
        pr = subprocess.Popen(cmd, stdin=subprocess.PIPE)
        try:
            for k in range(n):
                pr.stdin.write(frame(k).tobytes())
        finally:
            pr.stdin.close()
            pr.wait()
        if pr.returncode == 0 and path.exists():
            return path, "h264 (ffmpeg libx264, CRF 23, GOP 60)"
    for cc, label in (("mp4v", "mpeg4 part 2 (OpenCV VideoWriter mp4v; ffmpeg not found)"),
                      ("avc1", "h264 (OpenCV VideoWriter avc1; ffmpeg not found)")):
        vw = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*cc), fps, (W, H))
        if not vw.isOpened():
            continue
        for k in range(n):
            vw.write(cv2.cvtColor(frame(k), cv2.COLOR_RGB2BGR))
        vw.release()
        cap = cv2.VideoCapture(str(path))
        ok = cap.isOpened() and cap.read()[0]
        cap.release()
        if ok:
            return path, label
    raise RuntimeError("no video encoder available (ffmpeg missing and OpenCV could not write mp4v/avc1)")


# ================================================================================================ worker
class _Emitter:
    def __init__(self):
        fd = os.dup(1)
        os.dup2(2, 1)                 # native-library prints must not corrupt the protocol
        sys.stdout = sys.stderr
        self.out = os.fdopen(fd, "w", buffering=1)

    def __call__(self, **kw):
        self.out.write(json.dumps(kw, default=str) + "\n")
        self.out.flush()


def _ru():
    import resource
    ru = resource.getrusage(resource.RUSAGE_SELF)
    mx = ru.ru_maxrss * (1 if sys.platform == "darwin" else 1024)
    return ru.ru_utime + ru.ru_stime, mx


def worker_main(plan_path: str) -> int:
    emit = _Emitter()
    plan = json.loads(Path(plan_path).read_text())
    t_imp = time.perf_counter()
    sys.path.insert(0, str(ENGINE))
    from aesthetica.perf import apply_env
    apply_env()
    import numpy  # noqa: F401  (loads BLAS after the thread variables are set, as in the engine process)
    from aesthetica import pipeline
    from aesthetica.offline import enforce_offline
    enforce_offline()
    emit(ev="info", import_s=round(time.perf_counter() - t_imp, 3))
    if plan.get("legacy"):
        _apply_legacy()
    else:
        from aesthetica.perf import apply_runtime
        apply_runtime()
    from aesthetica.perf import blas_info, cpu_topology, thread_plan
    emit(ev="info", topology=cpu_topology(), thread_plan=thread_plan(), blas=blas_info())
    for sc in plan["scenarios"]:
        name = sc["name"]
        emit(ev="begin", name=name)
        c0, _ = _ru()
        w0 = time.perf_counter()
        try:
            res = SCENARIOS[sc["kind"]](sc, plan, pipeline)
            err = None
        except Exception as e:  # noqa: BLE001
            import traceback
            traceback.print_exc()
            res, err = {}, f"{type(e).__name__}: {str(e)[:300]}"
        c1, mx = _ru()
        wall = time.perf_counter() - w0
        emit(ev="end", name=name, result=res, error=err, wall_s=round(wall, 3), cpu_s=round(c1 - c0, 2),
             avg_busy_cores=round((c1 - c0) / wall, 2) if wall > 0 else None, ru_maxrss_mb=round(mx / 2 ** 20))
    return 0


def _apply_legacy():
    """Dev-only 'before' configuration (Team 14 changes undone in this worker process): library-default BLAS pools,
    ONNX Runtime 2 threads with spinning, full-resolution segmenter crops, uncached segmenter model hashes,
    pure-Python YAML parsing, the duplicate simulated-image check in simulate(). (The query-gray reuse in the
    simulation registry check is not undone; the RPC scenario only disables warm-up and thread settings.)"""
    import hashlib

    import yaml

    import aesthetica.perf as P
    import aesthetica.segment.core as SC
    import aesthetica.segment.models as SM
    import aesthetica.simulate.context as C
    os.environ["AESTHETICA_THREADS"] = "off"
    SC.SEG_INPUT_MAX_SIDE = None
    yaml.CSafeLoader = yaml.SafeLoader
    SM.model_info = lambda name: {"id": name, "path": str(SM.find_model(name)),
                                  "sha256": hashlib.sha256(SM.find_model(name).read_bytes()).hexdigest()}
    so = P.session_options
    P.session_options = lambda threads=None, allow_spinning=None, static_shapes=None, log_severity=None: so(
        threads or 2, True if allow_spinning is None else allow_spinning, static_shapes, log_severity)
    dec = C._decode

    def _decode(path, entry, input_id):
        from aesthetica.simulate.label import is_simulation
        if is_simulation(path):
            raise C._simulation_as_source(path)
        return dec(path, entry, input_id)
    C._decode = _decode


def _timed(fn, reps):
    ts, out = [], None
    for _ in range(max(1, reps)):
        t = time.perf_counter()
        out = fn()
        ts.append(time.perf_counter() - t)
    return _median(ts), ts, out


def sc_models(sc, plan, pipeline):
    """Process-cold model loads: first call minus warm call, on the bundled 320 px face."""
    import io

    import numpy as np
    from PIL import Image

    from aesthetica.detect import detect_faces
    from aesthetica.detect._selftest_image import jpeg_bytes
    from aesthetica.types import ImageInput
    rgb = np.asarray(Image.open(io.BytesIO(jpeg_bytes())).convert("RGB"))
    img = ImageInput(input_id="m", kind="image", source_path="", rgb=rgb)
    out = {}
    t = time.perf_counter()
    faces = detect_faces(img, tta=4)
    out["detect_first_s"] = _r(time.perf_counter() - t)
    out["detect_warm_s"] = _r(_timed(lambda: detect_faces(img, tta=4), 2)[0])
    import aesthetica.segment as S
    t = time.perf_counter()
    S.segment(img, faces[0])
    out["segment_first_s"] = _r(time.perf_counter() - t)
    out["segment_warm_s"] = _r(_timed(lambda: S.segment(img, faces[0]), 2)[0])
    try:
        from aesthetica.aesthetics import appearance as A
        if A.available():
            t = time.perf_counter()
            A._session()
            out["appearance_session_s"] = _r(time.perf_counter() - t)
            out["appearance_session"] = dict(next(iter(A.SESSION_INFO.values()), {}))
        else:
            out["appearance_session"] = "model not installed"
    except Exception as e:  # noqa: BLE001
        out["appearance_session"] = f"error {type(e).__name__}: {e}"
    t = time.perf_counter()
    from aesthetica.aesthetics.assess import load_model
    load_model()
    out["aesthetic_params_load_s"] = _r(time.perf_counter() - t)
    # whole pipeline once more: the remaining lazy imports / registry parsing (process-cold) vs warm
    work = Path(tempfile.mkdtemp(prefix="bench_models_"))
    src = work / "selftest_face.jpg"
    src.write_bytes(jpeg_bytes())
    for label in ("analyze_320_first_s", "analyze_320_warm_s"):
        t = time.perf_counter()
        pipeline.analyze([str(src)], {"output_dir": str(work / label), "tta": 2})
        out[label] = _r(time.perf_counter() - t)
    return out


def sc_stages(sc, plan, pipeline):
    """Per-stage times on one image (warm: models already loaded by the 'models' scenario)."""
    import aesthetica.measure as M
    import aesthetica.quality as Q
    import aesthetica.segment as S
    from aesthetica.detect import detect_faces
    from aesthetica.geometry import estimate_camera_pose, normalize_face
    from aesthetica.io import load_image
    reps = int(sc.get("reps", 3))
    path = sc["path"]
    st: dict = {}
    m, _, img = _timed(lambda: load_image(path, "img0"), reps)
    st["decode (load_image)"] = m
    for K in sc.get("tta", (1, 4, 8)):
        m, _, faces = _timed(lambda K=K: detect_faces(img, tta=K), reps)
        st[f"detect TTA K={K}"] = m
    faces = detect_faces(img, tta=8)
    f = faces[0]
    m, _, pose = _timed(lambda: estimate_camera_pose(img, f), reps)
    st["geometry: pose"] = m
    m, _, nf = _timed(lambda: normalize_face(img, f, pose), reps)
    st["geometry: normalise"] = m
    m, _, masks = _timed(lambda: S.segment(img, f), reps)
    st["segment"] = m
    m, _, q = _timed(lambda: Q.assess(img, f, pose, masks), reps)
    st["quality"] = m
    m, _, _ = _timed(lambda: M.compute_all(img, f, pose, nf, q), reps)
    st["measure"] = m
    from aesthetica.aesthetics.assess import input_features
    m, _, feat = _timed(lambda: input_features(img, f, masks), reps)
    st["appearance embedding (+skin stats)"] = m
    res = {"stages": {k: _r(v) for k, v in st.items()}, "image": [img.width, img.height],
           "embedding": feat.get("embedding") is not None, "appearance_errors": feat.get("errors")}
    # full pipeline (global stages from its own stage log) + PDF export
    work = Path(tempfile.mkdtemp(prefix="bench_an_"))
    (work / "inputs").mkdir()
    src = work / "inputs" / Path(path).name
    shutil.copy(path, src)
    walls, logs, r = [], [], None
    for _ in range(int(sc.get("full_reps", 1))):
        t = time.perf_counter()
        r = pipeline.analyze([str(src)], {"output_dir": str(work), "sex_presentation": "female", "tta": 8})
        walls.append(time.perf_counter() - t)
        logs.append(r["diagnostics"]["stages"])
    agg: dict = {}
    for lg in logs:
        acc: dict = {}
        for s in lg:
            acc[s["stage"]] = acc.get(s["stage"], 0.0) + s["seconds"]
        for k, v in acc.items():
            agg.setdefault(k, []).append(v)
    res["pipeline"] = {"wall_s": _r(_median(walls)), "status": r["status"],
                       "stage_log_s": {k: _r(_median(v)) for k, v in agg.items()},
                       "n_measurements": len(r["measurements"]),
                       "score": (r.get("assessment") or {}).get("overall", {}).get("score")}
    try:
        if int(sc.get("export_reps", 1)) < 1:
            raise StopIteration
        from aesthetica.report import export
        m, _, pdf = _timed(lambda: export(str(work), "pdf", {"include_photos": True}), int(sc.get("export_reps", 1)))
        res["stages"]["report: PDF export"] = _r(m)
        res["pdf_kb"] = _r(Path(pdf).stat().st_size / 1024, 0)
    except StopIteration:
        pass
    except Exception as e:  # noqa: BLE001
        res["export_error"] = f"{type(e).__name__}: {e}"
    res["analysis_dir"] = str(work)
    return res


def sc_analyze(sc, plan, pipeline):
    """Full analysis of one or more inputs (photos or videos), with progress-callback granularity."""
    work = Path(tempfile.mkdtemp(prefix="bench_an_"))
    ev = []

    def cb(stage, frac, msg):
        ev.append((time.perf_counter(), float(frac), stage))
    opts = {"output_dir": str(work), "sex_presentation": "female", "tta": int(sc.get("tta", 8))}
    opts.update(sc.get("options") or {})
    t = time.perf_counter()
    r = pipeline.analyze(sc["paths"], opts, cb)
    wall = time.perf_counter() - t
    times = [t] + [e[0] for e in ev] + [t + wall]
    gaps = [b - a for a, b in zip(times, times[1:])]
    acc: dict = {}
    for s in r["diagnostics"]["stages"]:
        acc[s["stage"]] = acc.get(s["stage"], 0.0) + s["seconds"]
    out = {"wall_s": _r(wall), "status": r["status"], "n_inputs": len(r["inputs"]),
           "stage_log_s": {k: _r(v) for k, v in acc.items()},
           "progress": {"n_events": len(ev), "max_gap_s": _r(max(gaps)) if gaps else None,
                        "p90_gap_s": _r(_pct(gaps, 0.9)), "monotonic": all(b[1] >= a[1] for a, b in zip(ev, ev[1:]))},
           "reconstruction": {k: (r.get("reconstruction") or {}).get(k) for k in ("available", "multi_view", "n_views")}}
    if r.get("videos"):
        v = r["videos"][0]
        out["video"] = {"timing": v.get("timing"), "n_selected": len((v.get("selection") or {}).get("selected") or []),
                        "meta": {k: (v.get("meta") or {}).get(k) for k in ("fps", "n_frames", "width", "height", "codec")}}
    return out


SIM_PARAMS = {"hair_colour": {"preset": "auburn"}, "glasses": {"style": "round"},
              "facial_hair": {"style": "short_beard"}, "brows": {"thickness_delta": 0.5},
              "makeup": {"lip_tint": "rose"}, "hairstyle": {"top_volume_mm": 5.0},
              "geometry_warp": {"feature": "jaw_width", "amount": 0.04},
              "combo": {"steps": [{"kind": "hair_colour", "params": {"preset": "chestnut"}},
                                  {"kind": "glasses", "params": {"style": "round"}}]}}


def sc_simulate(sc, plan, pipeline):
    from aesthetica.simulate import simulate
    adir = sc.get("analysis_dir")
    if not adir:
        work = Path(tempfile.mkdtemp(prefix="bench_sim_"))
        (work / "inputs").mkdir()
        src = work / "inputs" / Path(sc["path"]).name
        shutil.copy(sc["path"], src)
        pipeline.analyze([str(src)], {"output_dir": str(work), "tta": 1})
        adir = str(work)
    out = {}
    for kind, params in SIM_PARAMS.items():
        t = time.perf_counter()
        try:
            r = simulate(adir, "img0", kind, dict(params))
            out[kind] = {"s": _r(time.perf_counter() - t), "ok": True,
                         "size": r.get("size") or r.get("output_size")}
        except Exception as e:  # noqa: BLE001
            out[kind] = {"s": _r(time.perf_counter() - t), "ok": False, "error": f"{type(e).__name__}: {str(e)[:160]}"}
    return out


def sc_sweep(sc, plan, pipeline):
    """Thread-count sweeps (BLAS dense inverse as in the 3D reconstruction, ONNX embedding, OpenCV resize/warp)."""
    import cv2
    import numpy as np
    import scipy.linalg
    from threadpoolctl import threadpool_limits

    from aesthetica.perf import cpu_topology
    topo = cpu_topology()
    cand = sorted({1, 2, 3, 4, topo.get("perf_cores") or 4, topo["available_cpus"]})
    cand = [c for c in cand if 1 <= c <= topo["available_cpus"]]
    out = {"candidates": cand, "blas_inv_1434_s": {}, "onnx_ms_per_face": {}, "opencv_12mp_ops_s": {}}
    A = np.random.default_rng(0).random((1434, 1434))
    A = A @ A.T + np.eye(1434)
    for n in cand:
        with threadpool_limits(limits=n, user_api="blas"):
            out["blas_inv_1434_s"][n] = _r(_timed(lambda: scipy.linalg.inv(A, check_finite=False), 3)[0])
    try:
        import onnxruntime as ort

        from aesthetica import perf
        from aesthetica.aesthetics import appearance as Ap
        if Ap.available():
            x = np.random.default_rng(1).integers(0, 255, (2, 224, 224, 3)).astype(np.uint8)
            for n in cand:
                s = ort.InferenceSession(str(Ap.model_path()), perf.session_options(threads=n),
                                         providers=["CPUExecutionProvider"])
                Ap.embed_crops(x, s)
                out["onnx_ms_per_face"][n] = _r(1000 * _timed(lambda: Ap.embed_crops(x, s), 5)[0], 1)
                del s
    except Exception as e:  # noqa: BLE001
        out["onnx_error"] = f"{type(e).__name__}: {e}"
    big = np.random.default_rng(2).integers(0, 255, (3024, 4032, 3)).astype(np.uint8)
    M = cv2.getRotationMatrix2D((2016, 1512), 7, 0.9)
    prev = cv2.getNumThreads()

    def ops():
        cv2.resize(big, (1024, 768), interpolation=cv2.INTER_AREA)
        cv2.warpAffine(big, M, (4032, 3024))
        cv2.GaussianBlur(big, (0, 0), 2.0)
    for n in cand:
        cv2.setNumThreads(n)
        out["opencv_12mp_ops_s"][n] = _r(_timed(ops, 3)[0])
    cv2.setNumThreads(prev)
    return out


SCENARIOS = {"models": sc_models, "stages": sc_stages, "analyze": sc_analyze, "simulate": sc_simulate,
             "sweep": sc_sweep}


# ================================================================================================ driver
def run_worker(py: str, scenarios: list, env: dict, legacy: bool = False, timeout: float = 3600) -> dict:
    plan = {"scenarios": scenarios, "legacy": legacy}
    fd, plan_path = tempfile.mkstemp(suffix=".json", prefix="bench_plan_")
    os.write(fd, json.dumps(plan).encode())
    os.close(fd)
    t0 = time.perf_counter()
    errlog = tempfile.TemporaryFile(mode="w+")
    p = subprocess.Popen([py, str(HERE), "--worker", plan_path], stdout=subprocess.PIPE, stderr=errlog, env=env,
                         text=True, cwd=str(ENGINE))
    smp = ProcSampler(p.pid)
    smp.start()
    out: dict = {"info": {}, "scenarios": {}}
    deadline = t0 + timeout
    try:
        for line in p.stdout:
            try:
                msg = json.loads(line)
            except ValueError:
                continue
            if msg["ev"] == "info":
                out["info"].update({k: v for k, v in msg.items() if k != "ev"})
            elif msg["ev"] == "begin":
                smp.begin(msg["name"])
                _log("  ", msg["name"], "...")
            elif msg["ev"] == "end":
                w = smp.end()
                rec = {k: v for k, v in msg.items() if k not in ("ev", "name")}
                rec["process"] = w
                out["scenarios"][msg["name"]] = rec
                _log("  ", msg["name"], f"{msg['wall_s']} s", f"peak {w.get('peak_rss_mb')} MB",
                     "ERROR " + msg["error"] if msg.get("error") else "")
            if time.perf_counter() > deadline:
                p.kill()
                out["error"] = "timeout"
                break
        p.wait(timeout=60)
    finally:
        smp.stop()
        os.unlink(plan_path)
    out["returncode"] = p.returncode
    out["total_s"] = _r(time.perf_counter() - t0, 1)
    if p.returncode:
        errlog.seek(0)
        out["stderr_tail"] = errlog.read()[-3000:]
    return out


class RpcClient:
    def __init__(self, py, env):
        self.t_spawn = time.perf_counter()
        self.err = tempfile.TemporaryFile(mode="w+")
        self.p = subprocess.Popen([py, "-m", "aesthetica", "serve"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  stderr=self.err, env=env, text=True, bufsize=1, cwd=str(ENGINE))
        self.smp = ProcSampler(self.p.pid)
        self.smp.start()
        self.lock = threading.Lock()
        self.waiters: dict = {}
        self.results: dict = {}
        self.progress: dict = {}
        self.next_id = 0
        threading.Thread(target=self._reader, daemon=True).start()

    def _reader(self):
        for line in self.p.stdout:
            now = time.perf_counter()
            try:
                msg = json.loads(line)
            except ValueError:
                continue
            if msg.get("method") == "progress":
                rid = (msg.get("params") or {}).get("request_id")
                with self.lock:
                    self.progress.setdefault(rid, []).append((now, msg["params"].get("fraction"), msg["params"].get("stage")))
                continue
            rid = msg.get("id")
            with self.lock:
                self.results[rid] = (now, msg)
                ev = self.waiters.get(rid)
            if ev:
                ev.set()

    def send(self, method, params=None):
        with self.lock:
            self.next_id += 1
            rid = self.next_id
            self.waiters[rid] = threading.Event()
        t = time.perf_counter()
        self.p.stdin.write(json.dumps({"jsonrpc": "2.0", "id": rid, "method": method, "params": params or {}}) + "\n")
        self.p.stdin.flush()
        return rid, t

    def wait(self, rid, timeout=1800):
        self.waiters[rid].wait(timeout)
        with self.lock:
            return self.results.get(rid, (None, None))

    def call(self, method, params=None, timeout=1800):
        rid, t = self.send(method, params)
        tr, msg = self.wait(rid, timeout)
        return (tr - t) if tr else None, msg, rid

    def close(self):
        try:
            self.call("shutdown", timeout=120)
            self.p.wait(timeout=120)
        except Exception:  # noqa: BLE001
            self.p.kill()
        self.smp.stop()


def _progress_stats(events, t_send, t_done):
    times = [t_send] + [e[0] for e in events] + ([t_done] if t_done else [])
    gaps = [b - a for a, b in zip(times, times[1:])]
    return {"n_events": len(events), "max_gap_s": _r(max(gaps)) if gaps else None, "p90_gap_s": _r(_pct(gaps, 0.9)),
            "monotonic": all((b[1] or 0) >= (a[1] or 0) for a, b in zip(events, events[1:]))}


def rpc_scenario(py, env, inputs, mode) -> dict:
    out: dict = {}
    c = RpcClient(py, env)
    try:
        c.smp.begin("cold_start")
        dt, msg, _ = c.call("ping", timeout=300)
        out["spawn_to_first_ping_s"] = _r(time.perf_counter() - c.t_spawn)
        out["ping_result"] = (msg or {}).get("result")
        wu = ((msg or {}).get("result") or {}).get("warmup") or {}
        while wu.get("status") in ("queued", "running") and time.perf_counter() - c.t_spawn < 600:
            time.sleep(0.1)
            wu = ((c.call("ping")[1] or {}).get("result") or {}).get("warmup") or {}
        out["warmup"] = dict(wu, spawn_to_ready_s=_r(time.perf_counter() - c.t_spawn))
        out["cold_start"] = c.smp.end()
        lat = [c.call("ping")[0] for _ in range(20 if mode == "short" else 100)]
        out["ping_idle_ms"] = {"p50": _r(1000 * _median(lat), 2), "p95": _r(1000 * _pct(lat, 0.95), 2),
                               "max": _r(1000 * max(lat), 2)}
        work = Path(tempfile.mkdtemp(prefix="bench_rpc_"))
        first = "analyze_1024_first (after warm-up)" if out["warmup"].get("status") == "done" else \
            "analyze_1024_first (process-cold: model loads)"
        for label in (first, "analyze_1024_warm"):
            od = work / label.split(" ")[0]
            od.mkdir()
            c.smp.begin(label)
            rid, t = c.send("analyze", {"inputs": [inputs["face_1024"]],
                                        "options": {"output_dir": str(od), "sex_presentation": "female", "tta": 8}})
            busy = []
            if "warm" in label:                           # responsiveness while a job runs
                while not c.waiters[rid].is_set():
                    d, _, _ = c.call("ping", timeout=60)
                    busy.append(d)
                    time.sleep(0.2)
            tr, msg = c.wait(rid)
            w = c.smp.end()
            out[label] = {"s": _r(tr - t), "status": ((msg or {}).get("result") or {}).get("status"),
                          "error": (msg or {}).get("error"), "process": w,
                          "progress": _progress_stats(c.progress.get(rid, []), t, tr)}
            if busy:
                out[label]["ping_while_busy_ms"] = {"n": len(busy), "p50": _r(1000 * _median(busy), 1),
                                                    "max": _r(1000 * max(busy), 1)}
            out["_analysis_dir"] = str(od)
        dt, msg, _ = c.call("quick_check", {"path": inputs["face_1024"]})
        out["quick_check_warm_s"] = _r(dt)
        dt, msg, _ = c.call("export", {"analysis_dir": out["_analysis_dir"], "format": "pdf",
                                       "privacy": {"include_photos": True}})
        out["export_pdf_s"] = _r(dt)
        out["export_error"] = (msg or {}).get("error")
        # cancel latency on a 12 MP analysis
        od = work / "cancel"
        od.mkdir()
        rid, t = c.send("analyze", {"inputs": [inputs["face_12mp"]], "options": {"output_dir": str(od), "tta": 8}})
        time.sleep(1.0)
        tc = time.perf_counter()
        c.call("cancel", {"request_id": rid})
        tr, msg = c.wait(rid)
        out["cancel_to_response_s"] = _r(tr - tc) if tr else None
        out["cancel_response_code"] = ((msg or {}).get("error") or {}).get("code")
    finally:
        c.close()
        c.err.seek(0)
        tail = c.err.read()[-2000:]
        if c.p.returncode not in (0, None):
            out["stderr_tail"] = tail
    if mode == "full":                    # the same first analysis without the warm-up (what warm-up saves)
        c = RpcClient(py, dict(env, AESTHETICA_WARMUP="0"))
        try:
            c.call("ping", timeout=300)
            od = Path(tempfile.mkdtemp(prefix="bench_rpc_cold_"))
            c.smp.begin("cold")
            dt, msg, rid = c.call("analyze", {"inputs": [inputs["face_1024"]],
                                              "options": {"output_dir": str(od), "sex_presentation": "female", "tta": 8}})
            out["analyze_1024_first (no warm-up: process-cold)"] = {
                "s": _r(dt), "status": ((msg or {}).get("result") or {}).get("status"), "process": c.smp.end(),
                "progress": _progress_stats(c.progress.get(rid, []), 0, None) | {"max_gap_s": None}}
        finally:
            c.close()
    return out


def accel_scenario(py, env, calibrate_write: bool) -> dict:
    cmd = [py, "-m", "aesthetica.perf", "calibrate", "--json"] + (["--write"] if calibrate_write else [])
    t = time.perf_counter()
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, env=env, cwd=str(ENGINE), timeout=900)
        rep = json.loads(p.stdout) if p.stdout.strip().startswith("{") else {"error": p.stderr[-1500:]}
    except Exception as e:  # noqa: BLE001
        rep = {"error": f"{type(e).__name__}: {e}"}
    rep["wall_s"] = _r(time.perf_counter() - t, 1)
    return rep


MP_GPU_PROBE = r"""
import io, json, sys, time
import numpy as np
from PIL import Image
sys.path.insert(0, sys.argv[1])
from aesthetica.detect._selftest_image import jpeg_bytes
from aesthetica.detect.landmarker import _resolve_model
from mediapipe.tasks.python import BaseOptions, vision
import mediapipe as mp
rgb = np.asarray(Image.open(io.BytesIO(jpeg_bytes())).convert("RGB"))
rgb = np.ascontiguousarray(np.asarray(Image.fromarray(rgb).resize((640, 640))))
out = {}
L = {}
for name, dlg in (("cpu", BaseOptions.Delegate.CPU), ("gpu", BaseOptions.Delegate.GPU)):
    try:
        t = time.perf_counter()
        o = vision.FaceLandmarkerOptions(base_options=BaseOptions(model_asset_path=_resolve_model(), delegate=dlg),
                                         running_mode=vision.RunningMode.IMAGE, num_faces=1,
                                         output_face_blendshapes=True)
        lm = vision.FaceLandmarker.create_from_options(o)
        out[name + "_create_s"] = round(time.perf_counter() - t, 3)
        img = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
        r = lm.detect(img)
        ts = []
        for _ in range(10):
            t = time.perf_counter(); r = lm.detect(img); ts.append(time.perf_counter() - t)
        out[name + "_detect_ms"] = round(1000 * sorted(ts)[5], 2)
        L[name] = np.array([[p.x * 640, p.y * 640] for p in r.face_landmarks[0]]) if r.face_landmarks else None
        lm.close()
    except Exception as e:
        out[name + "_error"] = f"{type(e).__name__}: {str(e)[:300]}"
if L.get("cpu") is not None and L.get("gpu") is not None:
    d = np.linalg.norm(L["cpu"] - L["gpu"], axis=1)
    out["gpu_vs_cpu_landmark_px"] = {"mean": round(float(d.mean()), 3), "max": round(float(d.max()), 3)}
print(json.dumps(out))
"""


def mp_gpu_probe(py, env) -> dict:
    t = time.perf_counter()
    try:
        p = subprocess.run([py, "-c", MP_GPU_PROBE, str(ENGINE)], capture_output=True, text=True, env=env,
                           timeout=180, cwd=str(ENGINE))
        line = [ln for ln in p.stdout.splitlines() if ln.startswith("{")]
        rep = json.loads(line[-1]) if line else {"error": f"rc {p.returncode}: " + p.stderr[-800:]}
    except Exception as e:  # noqa: BLE001
        rep = {"error": f"{type(e).__name__}: {e}"}
    rep["wall_s"] = _r(time.perf_counter() - t, 1)
    return rep


# ================================================================================================ report
def _fmt(x, nd=2):
    if x is None:
        return "–"
    if isinstance(x, float):
        return f"{x:.{nd}f}"
    return str(x)


def markdown(R: dict) -> str:
    L = []
    env = R.get("environment", {})
    topo = env.get("topology") or {}
    L.append(f"## Aesthetica engine benchmark — {R.get('mode')} mode, {R.get('started')}")
    L.append("")
    L.append(f"* machine: {topo.get('cpu_brand')} ({topo.get('machine')}, {topo.get('platform')} "
             f"{topo.get('os_release')}), {topo.get('available_cpus')} CPUs available"
             + (f", P-cores {topo.get('perf_cores')} / E-cores {topo.get('efficiency_cores')}" if topo.get("perf_cores") else "")
             + (f", RAM {topo.get('memory_bytes') / 2 ** 30:.0f} GB" if topo.get("memory_bytes") else ""))
    tp = env.get("thread_plan") or {}
    L.append(f"* thread plan: BLAS {tp.get('blas')}, ONNX intra-op {tp.get('onnx_intra')} (spinning "
             f"{'on' if tp.get('onnx_allow_spinning') else 'off'}), OpenCV {tp.get('opencv') or 'default'}"
             + (" — LEGACY (optimisations disabled)" if R.get("legacy") else ""))
    if env.get("blas"):
        L.append("* BLAS: " + "; ".join(f"{b.get('internal_api')} {b.get('version') or ''} x{b.get('num_threads')}"
                                         for b in env["blas"]))
    if env.get("load_avg"):
        L.append(f"* load average at start: {env['load_avg']}")
    L.append(f"* inputs: {json.dumps(R.get('inputs_notes', {}), default=str)[:600]}")
    L.append("")
    rpc = R.get("rpc")
    if rpc:
        L.append("### Engine process (JSON-RPC over stdio)")
        L.append("| metric | value |")
        L.append("|---|---|")
        L.append(f"| spawn → first `ping` reply (cold start: interpreter + server import) | {_fmt(rpc.get('spawn_to_first_ping_s'))} s |")
        pi = rpc.get("ping_idle_ms") or {}
        L.append(f"| `ping` latency idle p50 / p95 | {_fmt(pi.get('p50'))} / {_fmt(pi.get('p95'))} ms |")
        wu = rpc.get("warmup") or {}
        L.append(f"| engine warm-up (background, first worker job) | {wu.get('status')}, {_fmt(wu.get('seconds'))} s; "
                 f"spawn → warm {_fmt(wu.get('spawn_to_ready_s'))} s, peak RSS "
                 f"{_fmt((rpc.get('cold_start') or {}).get('peak_rss_mb'), 0)} MB |")
        for k in [k for k in rpc if k.startswith("analyze_1024")]:
            a = rpc.get(k) or {}
            pr = a.get("progress") or {}
            L.append(f"| `{k.split(' ')[0]}` {k[len(k.split(' ')[0]):]} | {_fmt(a.get('s'))} s, peak RSS "
                     f"{_fmt((a.get('process') or {}).get('peak_rss_mb'), 0)} MB, {pr.get('n_events')} progress events, "
                     f"largest gap {_fmt(pr.get('max_gap_s'))} s |")
            if a.get("ping_while_busy_ms"):
                b = a["ping_while_busy_ms"]
                L.append(f"| `ping` latency while analysing (n={b['n']}) p50 / max | {_fmt(b['p50'], 1)} / {_fmt(b['max'], 1)} ms |")
        L.append(f"| `quick_check` (warm) | {_fmt(rpc.get('quick_check_warm_s'))} s |")
        L.append(f"| `export` PDF (warm) | {_fmt(rpc.get('export_pdf_s'))} s |")
        L.append(f"| `cancel` → cancelled reply (12 MP job, 1 s in) | {_fmt(rpc.get('cancel_to_response_s'))} s (code {rpc.get('cancel_response_code')}) |")
        L.append("")
    W = (R.get("worker") or {}).get("scenarios", {})
    if W.get("models"):
        m = W["models"].get("result") or {}
        L.append("### Model loading (process-cold minus warm)")
        L.append(f"worker import (numpy, cv2, mediapipe, aesthetica.pipeline): {_fmt((R.get('worker') or {}).get('info', {}).get('import_s'))} s; "
                 f"first detect {_fmt(m.get('detect_first_s'))} s vs warm {_fmt(m.get('detect_warm_s'))} s; first segment "
                 f"{_fmt(m.get('segment_first_s'))} s vs warm {_fmt(m.get('segment_warm_s'))} s; SigLIP session (SHA-256 + "
                 f"load) {_fmt(m.get('appearance_session_s'))} s "
                 f"[{(m.get('appearance_session') or {}).get('provider') if isinstance(m.get('appearance_session'), dict) else m.get('appearance_session')}]; "
                 f"aesthetic params {_fmt(m.get('aesthetic_params_load_s'))} s; whole pipeline on the 320 px face: first "
                 f"{_fmt(m.get('analyze_320_first_s'))} s vs warm {_fmt(m.get('analyze_320_warm_s'))} s")
        L.append("")
    sizes = [k for k in ("stages_1024", "stages_12mp") if k in W]
    if sizes:
        L.append("### Single image, per stage (warm, median seconds)")
        hdr = ["stage"] + [W[k].get("result", {}).get("image") and "x".join(map(str, W[k]["result"]["image"])) or k
                           for k in sizes]
        L.append("| " + " | ".join(hdr) + " |")
        L.append("|" + "---|" * len(hdr))
        keys = []
        for k in sizes:
            for s in (W[k].get("result") or {}).get("stages", {}):
                if s not in keys:
                    keys.append(s)
        pkeys = []
        for k in sizes:
            for s in ((W[k].get("result") or {}).get("pipeline") or {}).get("stage_log_s", {}):
                if s not in pkeys and s not in ("segment", "quality", "measure"):
                    pkeys.append(s)
        for s in keys:
            L.append("| " + s + " | " + " | ".join(_fmt((W[k].get("result") or {}).get("stages", {}).get(s), 3) for k in sizes) + " |")
        for s in pkeys:
            L.append(f"| pipeline: {s} | " + " | ".join(_fmt(((W[k].get("result") or {}).get("pipeline") or {}).get("stage_log_s", {}).get(s), 3) for k in sizes) + " |")
        L.append("| **full `analyze` (TTA 8)** | " + " | ".join(
            "**" + _fmt(((W[k].get("result") or {}).get("pipeline") or {}).get("wall_s")) + "**" for k in sizes) + " |")
        L.append("| peak RSS of the scenario (MB) | " + " | ".join(_fmt((W[k].get("process") or {}).get("peak_rss_mb"), 0) for k in sizes) + " |")
        L.append("")
    L.append("### Scenarios (full analysis unless noted)")
    L.append("| scenario | wall s | peak RSS MB | avg busy cores | progress events / largest gap s | notes |")
    L.append("|---|---|---|---|---|---|")
    for name, s in W.items():
        if name in ("models", "sweep"):
            continue
        res = s.get("result") or {}
        pr = res.get("progress") or {}
        wall = res.get("wall_s") or s.get("wall_s")
        note = s.get("error") or ""
        if res.get("status"):
            note += f"status {res['status']}"
        if res.get("reconstruction", {}).get("multi_view"):
            note += f", multi-view 3D ({res['reconstruction'].get('n_views')} views)"
        if res.get("video"):
            vt = res["video"].get("timing") or {}
            note += f", {res['video'].get('n_selected')} frames selected; screening " + \
                    ", ".join(f"{k} {v}" for k, v in vt.items() if isinstance(v, (int, float)) and k.endswith("_s"))[:160]
        if name == "simulate":
            note += "; ".join(f"{k} {v.get('s')} s" + ("" if v.get("ok") else " (ERR)") for k, v in res.items())
        L.append(f"| {name} | {_fmt(wall)} | {_fmt((s.get('process') or {}).get('peak_rss_mb'), 0)} | "
                 f"{_fmt((s.get('process') or {}).get('avg_busy_cores') or s.get('avg_busy_cores'))} | "
                 f"{pr.get('n_events', '–')} / {_fmt(pr.get('max_gap_s'))} | {note} |")
    L.append("")
    acc = R.get("accel")
    if acc:
        L.append("### Core ML execution provider (SigLIP-B/16 appearance model)")
        if acc.get("error"):
            L.append(f"error: {acc['error']}")
        L.append(f"coreml_available={acc.get('coreml_available')}, onnxruntime {acc.get('onnxruntime')}, CPU "
                 f"{acc.get('cpu_ms_per_face')} ms/face; verdict: **{'ENABLE ' + json.dumps(acc.get('config')) if acc.get('enable') else 'CPU'}** — {acc.get('reason')}")
        if acc.get("configs"):
            L.append("")
            L.append("| config | ms/face | speed-up | compile s | cached reload s | cos min | score max diff | 2-dec mismatches | CoreML nodes | pass |")
            L.append("|---|---|---|---|---|---|---|---|---|---|")
            for c in acc["configs"]:
                if c.get("error"):
                    L.append(f"| {c['model_format']}/{c['compute_units']} | error: {c['error'][:120]} |||||||||")
                    continue
                pt = c.get("partitions") or {}
                L.append(f"| {c['model_format']}/{c['compute_units']} | {_fmt(c.get('ms_per_face'), 1)} | {_fmt(c.get('speedup'))} | "
                         f"{_fmt(c.get('load_s'))} | {_fmt(c.get('reload_s'))} | {c.get('cosine_min')} | {c.get('score_max_abs_diff')} | "
                         f"{c.get('score_round2_mismatches')} | {pt.get('nodes_coreml', '?')}/{pt.get('nodes', '?')} in {pt.get('partitions', '?')} partitions | "
                         f"{'yes' if c.get('passes_equivalence') else 'NO'}{' + faster' if c.get('faster') else ''} |")
        L.append("")
    if R.get("accel_pipeline"):
        ap_ = R["accel_pipeline"]
        cpu_st = ((W.get("stages_1024") or {}).get("result") or {})
        ses = ap_.get("session") if isinstance(ap_.get("session"), dict) else {}
        L.append(f"Pipeline with the calibrated accelerator (AESTHETICA_ONNX_ACCEL=auto; session provider "
                 f"{ses.get('provider')}, {ses.get('providers')}, load {ses.get('load_s')} s): appearance embedding "
                 f"stage {_fmt((cpu_st.get('stages') or {}).get('appearance embedding (+skin stats)'), 3)} s (CPU) → "
                 f"{_fmt((ap_.get('stages') or {}).get('appearance embedding (+skin stats)'), 3)} s; full analyze "
                 f"{_fmt((cpu_st.get('pipeline') or {}).get('wall_s'))} s → {_fmt((ap_.get('pipeline') or {}).get('wall_s'))} s; "
                 f"score CPU {(cpu_st.get('pipeline') or {}).get('score')} vs accelerated {(ap_.get('pipeline') or {}).get('score')}")
        L.append("")
    g = R.get("mediapipe_gpu")
    if g:
        L.append("### MediaPipe GPU delegate probe")
        L.append(json.dumps(g, default=str))
        L.append("")
    sw = (W.get("sweep") or {}).get("result")
    if sw:
        L.append("### Thread sweeps")
        L.append("| threads | " + " | ".join(str(n) for n in sw.get("candidates", [])) + " |")
        L.append("|---|" + "---|" * len(sw.get("candidates", [])))
        for key, lab in (("blas_inv_1434_s", "BLAS: inverse 1434² (s)"), ("onnx_ms_per_face", "ONNX SigLIP (ms/face)"),
                         ("opencv_12mp_ops_s", "OpenCV 12 MP resize+warp+blur (s)")):
            d = sw.get(key) or {}
            L.append(f"| {lab} | " + " | ".join(_fmt(d.get(str(n), d.get(n)), 3) for n in sw.get("candidates", [])) + " |")
        L.append("")
    L.append(f"_total benchmark wall time {R.get('total_s')} s_")
    return "\n".join(L)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--worker", help=argparse.SUPPRESS)
    ap.add_argument("--mode", choices=["short", "full"], default="short")
    ap.add_argument("--out", default=None)
    ap.add_argument("--json", default=None)
    ap.add_argument("--md", default=None)
    ap.add_argument("--python", default=sys.executable)
    ap.add_argument("--faces-dir", default=None)
    ap.add_argument("--only", default=None, help="comma list: rpc,stages,multi,video,simulate,accel,mpgpu,sweep")
    ap.add_argument("--sweep", action="store_true")
    ap.add_argument("--legacy", action="store_true", help="dev only: measure with this team's optimisations disabled")
    ap.add_argument("--coreml-calibrate", action="store_true", help="write the Core ML calibration record")
    ap.add_argument("--mp-gpu", action="store_true", help="probe MediaPipe's GPU delegate (default: macOS only)")
    a = ap.parse_args(argv)
    if a.worker:
        return worker_main(a.worker)
    t0 = time.perf_counter()
    only = set(a.only.split(",")) if a.only else None

    def want(x):
        return only is None or x in only
    out = Path(a.out or (ROOT / "validation" / "out" / "benchmark" / time.strftime("%Y%m%d-%H%M%S")))
    out.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ)
    env.setdefault("AESTHETICA_LOG_LEVEL", "ERROR")
    env.setdefault("GLOG_minloglevel", "2")
    env.setdefault("TF_CPP_MIN_LOG_LEVEL", "3")
    env["PYTHONPATH"] = str(ENGINE) + os.pathsep + env.get("PYTHONPATH", "")
    env.setdefault("AESTHETICA_APP_SUPPORT", str(out / "app_support"))      # simulation hash index: isolated
    if a.legacy:
        env["AESTHETICA_THREADS"] = "off"
        env["AESTHETICA_WARMUP"] = "0"
    R: dict = {"mode": a.mode, "legacy": a.legacy, "started": time.strftime("%Y-%m-%d %H:%M:%S"),
               "python": a.python, "out": str(out)}
    try:
        R["environment"] = {"load_avg": list(os.getloadavg()) if hasattr(os, "getloadavg") else None}
    except OSError:
        R["environment"] = {}
    _log("generating inputs ->", out / "inputs")
    inputs = make_inputs(out / "inputs", a.mode, a.faces_dir, want_video=want("video"))
    R["inputs"] = {k: v for k, v in inputs.items() if k != "notes"}
    R["inputs_notes"] = inputs["notes"]
    _log("inputs ready in", inputs["notes"]["generate_s"], "s")
    reps = 2 if a.mode == "short" else 5
    if want("rpc"):
        _log("rpc scenario (fresh `python -m aesthetica serve`)")
        R["rpc"] = rpc_scenario(a.python, env, inputs, a.mode)
    scen: list = [{"name": "models", "kind": "models"}]
    if want("stages"):
        scen.append({"name": "stages_1024", "kind": "stages", "path": inputs["face_1024"], "reps": reps,
                     "full_reps": 1 if a.mode == "short" else 3})
        scen.append({"name": "stages_12mp", "kind": "stages", "path": inputs["face_12mp"], "reps": 1 if a.mode == "short" else 3,
                     "tta": (1, 8) if a.mode == "short" else (1, 4, 8), "full_reps": 1})
    if want("multi"):
        scen.append({"name": "multi_3_photos", "kind": "analyze", "paths": inputs["multi3"]})
    if want("video") and "video_12s_720p" in inputs:
        scen.append({"name": "video_12s_720p", "kind": "analyze", "paths": [inputs["video_12s_720p"]]})
        if "video_60s_1080p" in inputs:
            scen.append({"name": "video_60s_1080p", "kind": "analyze", "paths": [inputs["video_60s_1080p"]]})
    if want("simulate"):
        scen.append({"name": "simulate", "kind": "simulate", "path": inputs["face_1024"]})
    if a.sweep or (only and "sweep" in only):
        scen.append({"name": "sweep", "kind": "sweep"})
    if len(scen) > 1 or (only and "models" in only):
        _log("worker scenarios:", [s["name"] for s in scen])
        R["worker"] = run_worker(a.python, scen, env, legacy=a.legacy)
        R["environment"].update({k: R["worker"]["info"].get(k) for k in ("topology", "thread_plan", "blas")})
    on_mac = sys.platform == "darwin"
    if want("accel") and (on_mac or (only and "accel" in only)):
        _log("Core ML equivalence/speed check")
        cenv = dict(env)
        R["accel"] = accel_scenario(a.python, cenv, a.coreml_calibrate)
        if R["accel"].get("enable") and a.coreml_calibrate:
            _log("pipeline with the calibrated accelerator")
            aenv = dict(env, AESTHETICA_ONNX_ACCEL="auto")
            w = run_worker(a.python, [{"name": "models", "kind": "models"},
                                      {"name": "stages_1024_accel", "kind": "stages", "path": inputs["face_1024"],
                                       "reps": 2, "tta": (8,), "full_reps": 1, "export_reps": 0}], aenv)
            R["accel_pipeline"] = {"session": ((w["scenarios"].get("models") or {}).get("result") or {}).get("appearance_session"),
                                   "stages": ((w["scenarios"].get("stages_1024_accel") or {}).get("result") or {}).get("stages"),
                                   "pipeline": ((w["scenarios"].get("stages_1024_accel") or {}).get("result") or {}).get("pipeline")}
    if (want("mpgpu") and on_mac) or a.mp_gpu or (only and "mpgpu" in only):
        _log("MediaPipe GPU delegate probe")
        R["mediapipe_gpu"] = mp_gpu_probe(a.python, env)
    R["total_s"] = _r(time.perf_counter() - t0, 1)
    jp = Path(a.json) if a.json else out / "benchmark.json"
    mp = Path(a.md) if a.md else out / "benchmark.md"
    jp.write_text(json.dumps(R, indent=1, default=str))
    md = markdown(R)
    mp.write_text(md)
    print(md)
    _log("wrote", jp, "and", mp)
    return 0


if __name__ == "__main__":
    sys.exit(main())
