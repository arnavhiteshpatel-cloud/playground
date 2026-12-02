# Performance & Apple Silicon (Team 14)

What the engine costs in time and memory, what was optimised (with before/after measurements), how Apple Silicon
acceleration is decided, and how to re-measure. Owner files: `engine/tools/benchmark.py`, `engine/aesthetica/perf.py`,
this document; CI step "Performance benchmark" in `.github/workflows/macos.yml` (engine job).

**Status of the numbers.** Linux numbers come from the development container: 4 shared x86 cores (Xeon 2.3 GHz),
16 GB, *heavily shared* with other teams' batch jobs (load average 3–35 during the measurements — given with every
table). They are good for before/after comparisons made back-to-back, not as absolute speeds. Apple Silicon numbers
come from the GitHub-hosted macOS arm64 runner (an M1-class VM with 3 vCPUs, no Neural Engine passthrough
expected) and are marked **TODO(CI)** until the coordinator relays a run; numbers for the user's M4 need a local run
(command in §6).

---

## 1. How to measure

```
.venv/bin/python engine/tools/benchmark.py --mode short            # ~2.5 min; what CI runs (+ --sweep --coreml-calibrate --mp-gpu)
.venv/bin/python engine/tools/benchmark.py --mode full --sweep     # + 60 s 1080p video, no-warm-up cold run, more repeats
.venv/bin/python engine/tools/benchmark.py --only rpc,stages --legacy   # dev only: this team's optimisations undone ("before")
.venv/bin/python -m aesthetica.perf info                           # topology, thread plan, providers, BLAS libraries
.venv/bin/python -m aesthetica.perf calibrate [--write]            # Core ML vs CPU check for the SigLIP model (§4)
```
Output: `validation/out/benchmark/<timestamp>/benchmark.{json,md}` (git-ignored) or `--out DIR`; CI appends the
markdown to the job summary and uploads the artifact `engine-benchmark`.

**Inputs (generated at run time, tracked assets only — `data/` is git-ignored):**
* *Stills*: the engine's bundled self-test face (`detect/_selftest_image.py`, 320 px **synthetic** StyleGAN2 face,
  not a real person) upscaled to 1024×1024 (Lanczos + mild sharpening + sensor-like noise), and the same face at
  ~2300 px inside a 4032×3024 (12 MP) frame with phone-like EXIF (26 mm equivalent). `--faces-dir data/dev_faces`
  substitutes a native 1024 px dev face locally.
* *Multi-view and video*: a numpy/OpenCV software rasteriser in `benchmark.py` of the CC-BY 3.0 Lee Perry-Smith head
  scan (`validation/harness/assets`, Infinite-Realities; closed eyes, no hair) with the validation harness' camera
  conventions (estimated yaw 24.2° for a 25° render). 3 photos = yaw −25/0/+25°, 1024×1365; videos = 1.5 s hold,
  ±40° yaw sweeps (8 s period) with a ±4° nod, 1 s hold, 30 fps: 12 s 720×1280 (short) and 60 s 1080×1920 (full),
  H.264 via ffmpeg (CRF 23, GOP 60) or MPEG-4 via OpenCV when ffmpeg is absent (GitHub macOS runners).
* Simulations run every kind (`hair_colour, glasses, facial_hair, brows, makeup, hairstyle, geometry_warp, combo`) on the
  1024 px analysis, with the simulation hash index isolated in the output folder (`AESTHETICA_APP_SUPPORT`).

**What is measured.** `rpc`: a fresh `python -m aesthetica serve` — spawn → first `ping`, background warm-up,
`ping` latency idle and *while an analysis runs*, first and second `analyze` (1024 px, TTA 8), `quick_check`,
`export` PDF, `cancel` latency, progress-notification count and largest gap. `stages`: per-stage medians in a worker
process at both sizes (decode, detect with TTA K = 1/4/8, pose, normalise, segment, quality, measure, appearance
embedding, the pipeline's own stage log for reconstruct/fusion/aesthetics/guidance/recommend, PDF export).
`models`: process-cold first call minus warm call. Peak RSS per scenario: Linux exact (`VmHWM`, reset per scenario
through `/proc/<pid>/clear_refs`), macOS 0.1 s RSS sampling plus the worker's `ru_maxrss`. CPU utilisation = CPU
seconds ÷ wall seconds ("average busy cores"). Cold = new process (OS file cache warm).

---

## 2. Reference numbers — Linux dev container (current code)

Short mode, 2026-12-02 08:40, load average 8.2 → 3.2 during the run (`--sweep`). Thread plan: BLAS 1, ONNX 2.

| JSON-RPC engine process | Linux (dev) | Apple Silicon CI | M4 |
|---|---|---|---|
| spawn → first `ping` reply | 0.17 s | TODO(CI) | TODO(M4) |
| background warm-up (first worker job) | 6.5 s (spawn → warm 6.7 s), RSS 1.1 GB | TODO(CI) | TODO(M4) |
| first `analyze` 1024 px, TTA 8, after warm-up | 3.5 s | TODO(CI) | TODO(M4) |
| second `analyze` (warm) | 4.1 s | TODO(CI) | TODO(M4) |
| `ping` while analysing, p50 / max | 0.5 / 65 ms | TODO(CI) | TODO(M4) |
| `quick_check` / `export` PDF | 1.2 s / 1.6 s | TODO(CI) | TODO(M4) |
| `cancel` → cancelled reply (12 MP job) | 0.04 s | TODO(CI) | TODO(M4) |
| progress notifications per photo / largest gap | 14 / 1.1–1.6 s | TODO(CI) | TODO(M4) |

| Single image, warm medians (s) | 1024² Linux | 12 MP Linux | 1024² CI | 12 MP CI |
|---|---|---|---|---|
| decode (`load_image`, incl. simulated-image check) | 0.23 | 0.45 | TODO(CI) | TODO(CI) |
| detect TTA K = 1 / 4 / 8 | 0.05 / 0.11 / 0.20 | 0.15 / – / 0.32 | TODO(CI) | TODO(CI) |
| geometry: pose + normalise | 0.02 | 0.10 | TODO(CI) | TODO(CI) |
| segment | 0.74 | 0.89 | TODO(CI) | TODO(CI) |
| quality | 1.25 | 4.18 | TODO(CI) | TODO(CI) |
| measure | 0.05 | 0.05 | TODO(CI) | TODO(CI) |
| appearance embedding (SigLIP, 2 crops) + skin stats | 0.66 | 0.58 | TODO(CI) | TODO(CI) |
| aesthetics assess / reconstruct / guidance + recommend | 0.55 / 0.34 / 0.03 | 0.54 / 0.28 / 0.02 | TODO(CI) | TODO(CI) |
| **full `analyze`** | **3.7** | **6.6** | TODO(CI) | TODO(CI) |
| PDF export | 1.3 | 0.9 | TODO(CI) | TODO(CI) |
| peak RSS (process, MB) | 1727 | 2164 | TODO(CI) | TODO(CI) |

| Scenario | wall s | peak RSS MB | busy cores | progress events / largest gap | CI (Apple Silicon) |
|---|---|---|---|---|---|
| 3 photos (yaw −25/0/+25, multi-view 3D) | 10.4 | 1760 | 1.2 | 26 / 1.8 s | TODO(CI) |
| video 12 s 720p (72 screened, 8 selected) | 28.5 | 1881 | 1.3 | 84 / 1.6 s | TODO(CI) |
| video 60 s 1080p (full mode) | see §2a | | | | TODO(CI: full mode not run in CI) |
| simulations, each kind (s) | hair_colour 2.3 · glasses 1.9 · facial_hair 1.8 · brows 1.4 · makeup 1.2 · hairstyle 2.3 · geometry_warp 1.9 · combo 3.8 | 1773 | 1.1 | – | TODO(CI) |

Model loading (process-cold minus warm): MediaPipe landmarker 0.75 s, segmenters 0.05 s, SigLIP session 0.9 s (of
which SHA-256 of the 372 MB file 0.3 s), whole first pipeline run on the 320 px face 4.4 s vs 2.6 s warm. Imports
(numpy, cv2, mediapipe, scipy) ≈ 0.6 s, mostly MediaPipe pulling in matplotlib.

Thread sweep (s; load ≈ 5): BLAS 1434² inverse 0.18 / 0.12 / 0.09 / 0.70 for 1/2/3/4 threads; SigLIP 623 / 442 /
317 / 333 ms per face; OpenCV 12 MP resize+warp+blur 0.17 / 0.12 / 0.08 / 0.08 s. Apple Silicon: TODO(CI).

### 2a. Full mode (60 s 1080p video, no-warm-up cold start)
Full mode, 2026-12-02 08:42, load average 2.9 → 2.2 (quietest run of the day). Thread plan as above.

| Measurement | Linux (dev) | Apple Silicon |
|---|---|---|
| first `analyze` 1024 px **without** warm-up (process-cold) | 6.4 s, 14 progress events | TODO(M4) |
| first `analyze` after the 7.1 s background warm-up / second (warm) | 4.0 s / 3.2 s | TODO(M4) |
| full `analyze` 1024² / 12 MP (worker, warm) | 3.4 s / 7.5 s | TODO(M4) |
| detect TTA K = 1 / 4 / 8 at 12 MP | 0.13 / 0.21 / 0.31 s | TODO(M4) |
| peak RSS 12 MP scenario (3 repeats + full analysis) | 2.8 GB | TODO(M4) |
| 3 photos | 11.5 s, 1.8 GB | TODO(M4) |
| video 12 s 720p (72 frames screened, 8 selected, 7-view 3D) | 26.0 s, 1.9 GB, 84 progress events, largest gap 1.4 s | TODO(M4) |
| video 60 s 1080p (240 screened: decode 4.0 s, landmarks 3.1 s, metrics 1.9 s, same-person check 4.4 s; 8 selected) | 39.3 s, 2.1 GB, 116 progress events, largest gap 2.0 s | TODO(M4) |

Generating the 60 s 1080p clip takes ~90 s (61 half-resolution renders + libx264), which is why CI runs short mode.

---

## 3. Optimisations (before → after, same harness, back-to-back, same load)

"Before" = `benchmark.py --legacy` (library-default thread pools, ONNX 2 threads with spinning, full-resolution
segmenter crops, uncached segmenter hashes, pure-Python YAML, duplicate simulated-image check; RPC without warm-up).
Load average 31–36 (validation batch jobs) for the first block, 14–18 for the RPC/video block — the absolute numbers are
inflated, the ratios show what changed.

| Measurement | before | after | change |
|---|---|---|---|
| full analysis, 1024 px (warm) | 43.0 s | 9.6 s | ×4.5 |
| … of which 3D reconstruction (one 1434² dense inverse) | 36.1 s | 1.7 s | ×21 |
| full analysis, 12 MP | 51.0 s | 22.9 s | ×2.2 |
| 3 photos | 78.4 s | 22.3 s | ×3.5 |
| segment, 12 MP | 3.97 s | 1.43 s | ×2.8 |
| peak RSS, 12 MP scenario | 2525 MB | 2175 MB | −350 MB |
| each simulation (8 kinds) | 4.7–8.9 s | 1.6–4.2 s | ×2–3.5 |
| first analysis after engine start (process-cold) | 30.9 s | 4.3 s (+ 6.8 s warm-up in the background at launch) | ×7 as seen by the user |
| warm analysis over JSON-RPC | 15.3 s | 4.3 s | ×3.6 |
| worst `ping` latency while analysing | 10.2 s | 43 ms | UI stays responsive |
| largest gap between progress notifications (single photo) | 19.3 s | 1.2 s | |
| video 12 s 720p | 55.3 s | 33.7 s | ×1.6 |

On a quieter machine (load ≈ 3) the same thread change alone took a single-photo analysis from 8.2 s to 3.0–3.4 s
(reconstruction 4.6 s → 0.34 s).

What changed, why, and the evidence that results are unchanged:

1. **Thread oversubscription (largest effect).** Every pool (OpenBLAS, ONNX Runtime, XNNPACK, OpenCV) sized itself to
   all cores. OpenBLAS threads spin at barriers, so whenever anything else was runnable a small dense inverse took
   seconds (0.09 s → 4.3 s with 4 threads; under load 2 threads still spiked to 8 s while 1 thread stayed at
   0.3–0.55 s). `aesthetica/perf.py` now sets **BLAS = 1 thread** (env before numpy loads in the CLI; `threadpoolctl`
   at the first `analyze` for in-process users), **ONNX intra-op = clamp(min(P-cores, ⌈available/2⌉), 1, 4) with
   spinning off** (one inference per input), OpenCV left at its default (no measurable effect). On Apple Silicon
   P-cores come from `hw.perflevel0.physicalcpu` (pools never span the slower E-cores); M4 (4P+6E) → ONNX 4,
   M4 Pro → 4, 3-vCPU CI runner → 2. Overrides: `AESTHETICA_BLAS_THREADS`, `AESTHETICA_ONNX_THREADS`,
   `AESTHETICA_CV_THREADS`; `AESTHETICA_THREADS=off` restores library defaults. Numerics: BLAS thread count does not
   change results beyond floating-point reduction order; the full suite passes.
2. **Engine warm-up** (`server.py`). `serve` queues, as the single worker's first job, a silent analysis of the bundled
   synthetic face (no files written): imports, MediaPipe/segmenter/SigLIP loading and registry parsing happen while
   the app is idle (the app starts the engine at launch to `ping` it). It cannot race a user job (same single worker),
   is cancelled by `shutdown`/EOF, and is reported in `ping` → `warmup {status, seconds}`. `AESTHETICA_WARMUP=0`
   disables it. A user analysis sent during the warm-up simply queues behind it (never slower than doing the loading
   inline; the app's analyze timeout is inactivity-based, 600 s).
3. **YAML parsing with libyaml** (`CSafeLoader` at all 8 `safe_load` sites). `measurements.yaml` (1.2 MB) took 1.55 s
   to parse with the pure-Python loader and was parsed twice on a cold start (measure registry + provenance);
   0.32 s now. All 13 YAML files parse to identical objects (test).
4. **Segmenter input cap** (`segment/core.py` `SEG_INPUT_MAX_SIDE = 1024`, `segment/models.run(max_side=…)`). MediaPipe
   returns float32 confidence maps at the *input* size; a 12 MP context crop produced 6 × 48 MB maps for a model that
   works at 256 px. Crops > 1024 px are area-downscaled before inference (from the strided view, no full-size copy).
   Crops ≤ 1024 px are bit-identical (test); 12 MP: mask IoU ≥ 0.99 (hair, face skin, background), identical quality
   issues and region labels. Segmenter model SHA-256 is cached per (path, size, mtime) instead of hashed twice per input.
5. **Simulations** (`simulate/context.py`, `fingerprint.py`). Each `simulate` call ran the full simulated-image check
   (badge template search + hash-registry verification) twice — explicitly and again inside `load_image`; now once
   (same refusal and error code `simulation_as_source`). The registry check re-converted the query image to grey for
   each of ~34 candidate boxes per registered simulation; the grey image is now computed once (identical signatures,
   test). The check's cost still grows with the number of simulations in an analysis (≈1 s per call with ~10).
6. **Progress granularity.** The video same-person check embedded ~16 frames (5–8 s) without a progress message; it
   now reports per sample (`video/__init__.py`). Largest gaps are ≈1–2 s for photos and video at 1024 px; at 12 MP
   the quality stage (≈4 s) is the longest silent step.
7. **Not changed (checked):** TTA crops are already 448–576 px with area pre-shrink, so K passes never touch the full
   12 MP image; videos are screened at 640 px and only selected windows are decoded at full resolution; the landmarker
   and segmenters are created once per process; the identity check reuses the methodology embedding.

---

## 4. Apple Silicon acceleration

**SigLIP-B/16 with the Core ML execution provider.** `perf.verify_coreml` (also `python -m aesthetica.perf calibrate`)
embeds 8 face crops built from the bundled synthetic face (aligned crop, mirrored, rotated/shifted, exposure variants)
with the CPU provider (reference, exactly what the ridge model was fitted on) and with Core ML in each configuration
`MLProgram` × {`ALL`, `CPUAndNeuralEngine`, `CPUAndGPU`} (static shapes batch 2×3×224×224, compiled-model cache keyed
by the model SHA-256 under `~/Library/Caches/Aesthetica/coreml/`). A configuration **passes** only if cosine(CPU,
Core ML) ≥ 0.999 for every crop, the downstream appearance score (both sexes) differs by < 0.005 and is identical when
rounded to 2 decimals, and it is ≥ 1.1× faster warm. It reports compile time, cached-reload time and how many graph
nodes Core ML took (from onnxruntime's partition log).

**Policy (`AESTHETICA_ONNX_ACCEL`, default `auto`).** CPU unless a calibration record written **on this machine**
(`calibrate --write`; same onnxruntime version, model SHA-256, macOS major version and CPU) says a configuration passed
and was faster; then that configuration is used with CPU fallback for unsupported nodes, and any failure to build the
session falls back to CPU. `cpu` forces CPU; `coreml` forces Core ML (testing). The record lives in the Caches folder,
so clearing caches returns to CPU. Rationale: CI runs on a VM without the M4's Neural Engine generation, and fp16
execution on ANE/GPU can move embeddings; enabling it from a CI verdict alone would be unsafe.

| Core ML check | CI runner (M1-class VM) | user's M4 |
|---|---|---|
| CPU ms/face | TODO(CI) | TODO(M4) |
| MLProgram/ALL: ms/face, compile s, cos min, score diff, pass | TODO(CI) | TODO(M4) |
| MLProgram/CPUAndNeuralEngine | TODO(CI) | TODO(M4) |
| MLProgram/CPUAndGPU | TODO(CI) | TODO(M4) |
| nodes on Core ML / partitions | TODO(CI) | TODO(M4) |
| verdict | TODO(CI) | TODO(M4) |

Status: implemented, unit-tested on Linux (policy gating, calibration record, static-batch chunking reproduces the
dynamic-batch embeddings exactly); **enabled nowhere until a machine's own calibration passes**. Recommended: run
`python -m aesthetica.perf calibrate --write` from `scripts/install_engine.sh` after the model download (coordinator /
install owner), so the user's M4 decides for itself; ~1–2 min once.

**MediaPipe.** The Python Tasks API exposes `BaseOptions.Delegate.GPU`; on Linux it fails (no EGL). The CI benchmark
probes it on macOS in a subprocess (creation, warm latency, landmark difference vs CPU on the synthetic face):
TODO(CI). Even if it works, it stays off: landmark accuracy, TTA-SD calibration and every validated correction were
measured on the CPU/XNNPACK path, so a GPU delegate would require re-validation (D-009). XNNPACK's thread count is
not configurable from Python.

**Thread plan on M-series:** see §3 item 1; the CI `--sweep` table confirms or corrects it on Apple Silicon:
TODO(CI). Note that numpy/scipy wheels for macOS ≥ 14 may use Accelerate instead of OpenBLAS (shown in the BLAS line of
the benchmark header); `VECLIB_MAXIMUM_THREADS` is set together with the OpenBLAS variables.

---

## 5. Resource safety

* **Concurrency:** one heavy job at a time (`server.py` single worker; warm-up is its first job); `ping`/`cancel` are
  answered on the reader thread (cancel reply 0.04 s on a running 12 MP job). Internal pools are capped (§3.1), so a
  job uses ≈1.1–1.3 cores on average here.
* **Memory:** engine with all models loaded ≈1.1 GB RSS. Peak per scenario: one 1024 px photo 1.6–1.7 GB, one 12 MP
  photo 2.2–2.8 GB (was 2.5 GB in the same short-mode scenario), 48 MP photo 2.8 GB (fresh process), 3 photos 1.8 GB, 12 s 720p video 1.9 GB.
  Multi-photo analyses keep each decoded photo for artefacts/3D: +≈85 MB per additional 12 MP photo (1 → 3 → 5 photos:
  1.4 → 2.1 → 2.2 GB in fresh processes). Images > 50 MP are decoded at reduced scale and > 300 MP refused
  (`io/image.py`); videos are screened at 640 px (≤ 240 frames) and only ±2-frame windows around ≤ 8 chosen frames are
  decoded at ≤ 1920 px, so clip length does not drive memory. Recommendation for the app: cap a single analysis at
  ~12 photos (≈3 GB worst case at 12 MP).
* **Largest remaining costs** (candidates for their owners): quality at 12 MP (4.2 s; edge-blur profile, texture
  energy and noise residuals on the "fine" view — quality team), the simulated-image badge/registry check on every
  photo load (0.2 s, more with many simulations — simulation team), PDF export (1–1.6 s), SigLIP on CPU (0.3 s/face here).

---

## 6. Running on the user's M4

```
cd <checkout>
~/Library/Application\ Support/Aesthetica/engine/venv/bin/python engine/tools/benchmark.py --mode full --sweep --coreml-calibrate --mp-gpu
```
`--coreml-calibrate` writes the calibration record into `~/Library/Caches/Aesthetica/onnx_accel.json`, after which the
installed engine uses Core ML automatically if (and only if) it passed. Fill the TODO(M4) cells from the printed table.
