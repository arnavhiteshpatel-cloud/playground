# Aesthetica — Architecture & Data Contracts (v0.1, coordinator-owned)

Changes to this file are made by the coordinator. Teams propose changes in their reports.

## 1. Top-level decision (D-002)
- **Native macOS UI**: SwiftUI app (`app/`, Swift Package Manager, macOS 14+, Apple Silicon). Uses AVFoundation + Apple Vision for live capture guidance (Neural Engine accelerated), SceneKit for the 3D viewer, PDFKit/Quick Look for viewing exports.
- **Analysis engine**: Python package `aesthetica` (`engine/aesthetica/`), run as a **local child process** of the app, speaking JSON-RPC 2.0 over stdin/stdout (newline-delimited JSON). No network sockets, no network calls at runtime.
- Rationale: the engine is the product's core and must be developed and *validated computationally*. The dev container is Linux without Xcode, so a Python engine can be built and tested here end-to-end (MediaPipe, OpenCV, NumPy/SciPy run identically on macOS arm64). The Swift UI is verified on GitHub-hosted macOS runners. Alternatives rejected: all-Swift engine (cannot be executed/validated in this environment; MediaPipe has no supported macOS Swift SDK), Electron/web UI (not native), LLM-based analysis (explicitly disallowed as a foundation).
- Engine is installed once into `~/Library/Application Support/Aesthetica/engine/` (venv + model files with SHA-256 verification) by `scripts/install_engine.sh`; afterwards everything runs offline.

## 2. Engine package layout (`engine/aesthetica/`)
| Module | Responsibility | Owner |
|---|---|---|
| `io/` | decode images (JPEG/PNG/HEIC/WebP/TIFF), EXIF (focal length, 35mm-eq, make/model/lens, orientation, software), apply orientation; video decoding & frame sampling | Core engine |
| `detect/` | face detection & MediaPipe Face Landmarker wrapper; multi-face handling; test-time-augmentation (TTA) landmark uncertainty; left/right symmetry permutation of the 478-point topology | Core engine |
| `geometry/` | camera model (intrinsics from EXIF or prior), PnP pose with focal search, yaw/pitch/roll + uncertainty, iris-based distance estimate, perspective-strength estimate, frontalization (perspective + pose normalised landmarks), Monte Carlo landmark samples | Core engine |
| `quality/` | image-integrity, lighting, exposure, colour, blur, compression, resolution, filter/manipulation indicators, expression state (blendshapes), occlusion (segmentation + self-occlusion), per-region reliability | Quality team |
| `segment/` | MediaPipe multiclass selfie segmentation (hair/face-skin/body-skin/clothes/background/other), hair segmentation, mesh-defined facial region masks | Quality team |
| `measure/` | registry-driven measurement computation (`registry/measurements.yaml`), uncertainty propagation over landmark samples, validity gating by view/expression/occlusion | Measurement team |
| `aesthetics/` | methodology: feature evaluation, regional/global models, interactions, calibrated score + interval, framework/tier mapping, strengths/weaker points, explanation traces | Methodology team |
| `fusion/` | multi-photo / multi-frame evidence fusion | Fusion team |
| `video/` | frame sampling, tracking, per-frame quality, pose coverage, informative frame selection, de-duplication | Fusion team |
| `guidance/` | personalised retake/capture guidance | Guidance team |
| `recommend/` | maps measurements → observation vocabulary → `registry/recommendations.yaml` rules; prioritisation by user preferences | Recommendations team |
| `report/` | result assembly, annotated images, PDF/HTML export, JSON export | Report team |
| `reconstruct/` | 3D mesh export (MediaPipe topology), observed vs prior-inferred vertex flags, multiview refinement | 3D team |
| `simulate/` | hair colour, glasses try-on, facial hair, brows, educational geometry warps — always labelled simulations, never fed back to analysis | Simulation team |
| `server.py` / `cli.py` | JSON-RPC server, CLI (`python -m aesthetica analyze ...`, `serve`, `selftest`) | Core engine |

Registries (methodology data, separate from code) live in `registry/`: `measurements.yaml`, `terminology.yaml`, `tier_frameworks.yaml`, `community_measurements.yaml`, `recommendations.yaml`, `observation_vocabulary.yaml`, `models.yaml`, `datasets.yaml`, `evidence` (in `research/science/evidence.yaml`).

## 3. Core in-memory types (Python dataclasses in `aesthetica/types.py`)
All coordinates are in **original image pixels** (after EXIF orientation) unless stated otherwise. x right, y down.

```python
@dataclass
class ImageInput:
    input_id: str            # stable id, e.g. "img0", "vid0_f0123"
    kind: str                # "image" | "video_frame"
    source_path: str
    frame_index: int | None
    timestamp_s: float | None
    rgb: np.ndarray          # HxWx3 uint8, orientation applied
    exif: dict               # normalised: focal_mm, focal_35mm, make, model, lens_model, software, orientation, datetime, digital_zoom, raw (subset)

@dataclass
class FaceObservation:
    input_id: str
    face_index: int
    n_faces_in_image: int
    bbox: tuple[float,float,float,float]   # x0,y0,x1,y1 px
    landmarks: np.ndarray        # (478,3): x,y px; z in px-scale relative depth (MediaPipe convention: smaller = closer)
    landmark_sd: np.ndarray      # (478,2) px, from TTA scatter (None-filled if TTA disabled)
    landmark_samples: np.ndarray # (K,478,3) Monte Carlo/TTA samples in px (K>=1)
    visibility: np.ndarray       # (478,) 0..1 estimated visibility (self-occlusion by pose + segmentation occlusion)
    blendshapes: dict[str,float] # 52 ARKit-style coefficients
    mp_transform: np.ndarray     # 4x4 MediaPipe facial transformation matrix (as reported)

@dataclass
class CameraPose:
    f_px: float; f_px_sd: float; f35: float | None; f35_source: str   # "exif" | "prior" | "fit"
    cx: float; cy: float
    yaw: float; pitch: float; roll: float      # degrees; yaw + = subject turned to *their* left (camera sees right side of face)...
    pose_sd: tuple[float,float,float]
    distance_m: dict            # {"est":..,"lo":..,"hi":..,"method":"iris+exif|fit|prior"}  (None values allowed)
    perspective_strength: dict  # {"depth_to_distance": .., "lo":..,"hi":.., "nose_magnification_pct": ..}
    view_class: str             # "frontal" (<=10°) | "near_frontal" (<=20°) | "oblique" (<=60°) | "profile" (>60°)  (thresholds to be validated)
    reprojection_rmse_px: float

@dataclass
class NormalizedFace:
    landmarks_frontal: np.ndarray   # (478,3) metric-ish 3D, frontal orientation, perspective removed (orthographic), units = mm if scale known else IPD-normalised
    samples: np.ndarray             # (K,478,3)
    scale_known: bool
    method: str                     # e.g. "persp_backproject_v1"
    validated: bool                 # set True only after validation shows it improves accuracy

@dataclass
class QualityIssue:
    id: str; type: str              # e.g. "pose.yaw", "camera.close_distance", "light.harsh_side", "expression.smile", "occlusion.glasses", "integrity.blur"
    severity: str                   # "info"|"minor"|"moderate"|"major"|"critical"
    detection: str                  # "measured" | "reliable_detection" | "suspected" (indicator only)
    evidence: dict                  # metric values that triggered it
    affected_regions: list[str]
    affected_measurements: list[str]  # measurement ids or tags
    correction: dict                # {"performed":bool,"method":str|None,"validated":bool,"residual_note":str}
    impact: str                     # human-readable expected impact on analysis
```

Canonical facial region ids (shared vocabulary): `overall, upper_face, forehead, hairline, temples, brows, eyes, periorbital, midface, cheekbones, nose, philtrum, lips, mouth, chin, jaw, lower_face, profile, skin, hair, facial_hair, ears, neck, smile`.

## 4. Analysis result JSON (contract between engine and app) — this section; Swift mirror: app/Sources/AestheticaCore/Models/AnalysisResult.swift
Top-level keys (all present; empty lists allowed):
```
schema_version: "1.0"
engine_version, methodology_version, created_at (ISO8601), analysis_id (uuid)
options: {sex_presentation: "male"|"female"|"unspecified" (user-selected, NEVER inferred), frameworks: [...], user_prefs: {budget, maintenance}}
status: "complete" | "partial" | "qualitative_only" | "insufficient" | "failed"
inputs: [ {input_id, kind, source_name, width, height, exif, face_detected, n_faces, bbox,
           landmarks: [[x,y,z]...], landmark_sd: [[sx,sy]...], visibility: [...],
           pose: {yaw,pitch,roll,sd:[..], view_class}, camera: {f35, f35_source, distance_m:{..}, perspective_strength:{..}},
           expression: {state, blendshapes_top: {...}}, quality: {issues:[QualityIssue...], metrics:{...}, overall_label},
           region_reliability: {region_id: {score: 0..1, label: "high"|"moderate"|"low"|"unusable", reasons:[...]}},
           used_for: [...], selected: bool, selection_reason }]
measurements: [ {id, name, region, value, unit, sd, ci95:[lo,hi], status: "measured"|"corrected"|"estimated"|"not_measurable",
                 reliability: "high"|"moderate"|"low"|"unavailable", reasons:[...],
                 per_input: [{input_id, value, sd, method: "raw2d"|"normalized"|"3d", weight, excluded_reason}],
                 role: "scored"|"descriptive"|"community", reference: {description, range, source_ids}, percentile_claim: null,
                 interpretation: {text, evidence_class, framework}, manual_override: bool } ]
regions: [ {id, name, reliability, observations:[{text, basis_measurements:[ids], evidence_class, certainty}], summary} ]
assessment: { status, overall: {score, interval:[lo,hi], scale_id, confidence_label, basis, withheld_reason},
              components: [{id, name, score, weight, interval, contributing_measurements:[...]}],
              frameworks: [{framework_id, name, score, interval, tier, tier_probabilities:{tier: p}, notes}],
              strengths: [{title, explanation, basis:[ids], confidence}], weaker_points: [{title, explanation, category: "anatomy"|"grooming"|"expression"|"styling"|"photography", basis:[ids], confidence}],
              interactions: [{title, explanation, regions:[...], basis:[...]}],
              explanation_trace: [ ... ], sensitivity: {...}, limitations: [...] }
guidance: [ {priority:int, title, instruction, rationale, issue_ids:[...], kind: "measured_adjustment"|"target_setup", expected_benefit, affected_measurements:[...]} ]
recommendations: [ {rule_id, title, domain, category, priority_tier: "high"|"optional"|"low_confidence", observation_basis:[...], proposed_change, rationale, evidence, limitations, cost, effort, maintenance, reversibility, risks, confidence, steps:[...]} ]
reconstruction: {available: bool, mesh_path, observed_vertex_mask, method, caveats}
artifacts: {annotated: [{input_id, path, kind}], normalized: [{input_id, path}]}
limitations: [str]
provenance: {models: [{id, version, sha256}], registry_versions: {...}}
```
Rules: never emit a numeric score when `assessment.overall.withheld_reason` is set; missing measurements are `not_measurable` (never imputed as unfavourable); every interpretation carries an evidence class (1–5 taxonomy below).

**Evidence classes (used everywhere):** 1 directly measurable characteristic · 2 statistically supported attractiveness association · 3 subjective/variable preference · 4 community-specific convention · 5 speculative/unsupported/contradicted.

## 5. JSON-RPC methods (engine `serve` mode)
- `ping` → `{version, models_ok, registry_ok}`
- `analyze {inputs:[paths], options}` → streams notifications `progress {stage, fraction, message}`; returns analysis result (and writes it + artifacts into `options.output_dir`).
- `cancel {request_id}`
- `recompute {analysis_dir, landmark_overrides: {input_id: {index: [x,y]}}}` → updated measurements/assessment; original preserved; overridden measurements flagged.
- `simulate {analysis_dir, input_id, kind, params}` → output image path (labelled simulation).
- `export {analysis_dir, format: "pdf"|"json"|"html", privacy: {include_photos, include_exif}}` → path.
- `photo_lab {paths}` → per-photo presentation/quality comparison.
- `quick_check {path}` → fast single-frame quality check (for capture assistant fallback).

## 6. Storage (app-owned)
`~/Library/Application Support/Aesthetica/` → `engine/` (venv, models), `library/<analysis_id>/` (`result.json`, `inputs/`, `artifacts/`, `overrides.json`), `index.json`, `settings.json`. User-controlled deletion of any analysis or everything. No telemetry. Logs contain no image data or landmarks.

## 7. Validation principle
`validation/` is owned by the independent validation team. Engine teams must not tune against held-out validation sets. Corrections ship enabled only when a validation experiment shows they reduce error (`NormalizedFace.validated`).

## 8. Module entry points (stable signatures; implementations may evolve)
```python
# io
aesthetica.io.load_image(path) -> ImageInput                      # raises aesthetica.errors.InputError (typed: unsupported_format, corrupted, too_small, ...)
aesthetica.io.load_video_frames(path, max_frames, strategy) -> list[ImageInput] + video meta
# detect
aesthetica.detect.detect_faces(img: ImageInput, tta: int = 8) -> list[FaceObservation]   # sorted by face size desc
# geometry
aesthetica.geometry.estimate_camera_pose(img, face) -> CameraPose
aesthetica.geometry.normalize_face(img, face, pose) -> NormalizedFace
# segment / quality
aesthetica.segment.segment(img, face) -> dict[str, np.ndarray]    # masks HxW float 0..1: hair, face_skin, body_skin, clothes, background, other + mesh regions
aesthetica.quality.assess(img, face|None, pose|None, masks|None) -> QualityReport
    # QualityReport: issues: list[QualityIssue], metrics: dict, region_reliability: {region: {score, label, reasons}}, expression: {state, scores}, overall_label
# measure
aesthetica.measure.compute_all(img, face, pose, normalized, quality_report) -> list[MeasurementResult]
aesthetica.measure.compute_from_landmarks(measure_id, landmarks (478,3) or (K,478,3), frame="frontal"|"image") -> value(s)   # formula only (used by validation for GT)
# fusion / video
aesthetica.fusion.fuse(per_input_results) -> list[MeasurementResult]
aesthetica.video.select_frames(frames, faces, poses, qualities) -> selection
# methodology & outputs
aesthetica.aesthetics.assess(measurements, inputs_summary, options) -> dict   # §4 'assessment'
aesthetica.guidance.generate(inputs_summary, measurements, assessment) -> list[dict]
aesthetica.recommend.generate(measurements, regions, assessment, options) -> list[dict]
aesthetica.report.export_pdf(result: dict, analysis_dir, privacy) -> path
# orchestration
aesthetica.pipeline.analyze(paths, options, progress_cb, cancel_token) -> dict   # the §4 JSON
```
Missing downstream modules must not break the pipeline: the orchestrator catches `NotImplementedError`/exceptions per stage, records a limitation, and continues (graceful degradation).

## 9. Contract additions accepted (2026-12-02)
- `QualityReport` (engine/aesthetica/quality): `issues: list[QualityIssue]`, `metrics: dict` (detector values may be the string `"not_assessable"`), `region_reliability: {region: {score, label, reasons}}`, `expression: {state, scores}`, `overall_label` (category derived from core regions; there is no global quality score).
- `QualityIssue.region_penalties: {region: 0..1}` — region score = Π(1 − penalty) → high/moderate/low/unusable.
- `MaskSet` (engine/aesthetica/segment): lazily computed masks; keys include hair, face_skin, body_skin, clothes, background, other + mesh-defined regions (see segment/regions.py).
- Issue-type vocabulary is defined in quality/README.md and mapped to the photography spec's I01–I33 catalogue.
- `FaceObservation.meta`, `CameraPose.meta`, `NormalizedFace.meta` optional dicts (core team) — NormalizedFace.meta carries the validated operating envelope.
- Result JSON additions (multi-view team): top-level `fusion` (consistency report: per-measurement agreement, excluded inputs with stated causes, most-informative input per measurement, shape-consistency check) and `videos` (per-video metadata + frame selection with reasons for chosen/rejected frames); `inputs[].video.selection`; `reconstruction` gains vertex flags (observed_3d / observed_2d / inferred), per-vertex uncertainty, method, n_views, caveats, `mesh_json`/`mesh_obj` paths.
