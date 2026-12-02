# Aesthetica — macOS app (SwiftUI)

Native macOS 14+ (Apple Silicon) front end for the local Python analysis engine
(`engine/aesthetica`). Everything runs on the Mac: the app launches the engine as a child process
and talks JSON-RPC 2.0 over stdin/stdout. No network, no telemetry, no accounts. The only network
use is the user-initiated engine installer (`scripts/install_engine.sh`).

See `docs/ARCHITECTURE.md` (§4 result contract, §5 RPC methods, §6 storage) for the contracts this
app implements, and `BUILD_STATUS.md` for exactly what has been compiled/tested where.

## Package layout

```
app/
  Package.swift                 tools 5.9 (Swift 5 language mode on every toolchain), macOS 14
  Sources/AestheticaCore/       Foundation-only library — builds & is unit-tested on Linux and macOS
    Models/                     result contract (§4): JSONValue, tolerant decoding, open enums, AnalysisResult…
    Engine/                     JSON-RPC framing, Process+Pipe transport, EngineClient actor, typed API, locator
    Storage/                    AppPaths, AppSettings (settings.json), LibraryStore (index.json, library/<id>/)
    Analysis/                   report logic (filters/sorting/comparison), mesh loading, privacy filter,
                                methodology-registry reader (definitions + approximate overlay geometry)
    Capture/                    capture-guidance decision logic (fed by Apple Vision in the app)
    Encyclopedia/               front matter + block Markdown parser, article index & search
    Topology/                   MediaPipe 478-point topology (generated from the mediapipe package)
  Sources/AestheticaApp/        SwiftUI/AppKit/AVFoundation/Vision/SceneKit/Charts executable (macOS only;
                                the target is declared only when Package.swift is evaluated on macOS)
  Tests/AestheticaCoreTests/    XCTest: decoding, client (fake + real subprocess), storage, logic, registry
  Tools/linux_typecheck_appmodel.sh   Linux aid: type-checks AppModel.swift against Core
```

### Why two targets
The dev container is Linux without the macOS SDK. Everything that can be platform-neutral (contract,
engine client, storage, guidance logic, parsing, filtering) lives in `AestheticaCore` and is tested on
Linux with a real Swift toolchain. The app target only contains UI and Apple-framework glue.

## Engine communication (`AestheticaCore/Engine`)

* **Launch**: `EngineLocator` resolves the interpreter (Settings override → `AESTHETICA_ENGINE_PYTHON` →
  `~/Library/Application Support/Aesthetica/engine/venv/bin/python3` → `AESTHETICA_DEV_ROOT/.venv`) and runs
  `python -m aesthetica serve` with a minimal, offline environment (`PYTHONUNBUFFERED`, `AESTHETICA_ROOT`,
  `AESTHETICA_MODELS`, `AESTHETICA_REGISTRY`, `HF_HUB_OFFLINE`…; unrelated environment variables are not forwarded).
* **Framing**: one JSON object per line. `LineBuffer` handles partial reads/CRLF; non-JSON stdout lines are
  counted and ignored (never logged). Python's bare `NaN`/`Infinity` are sanitised to `null` before decoding.
* **Transport**: `ProcessTransport` uses blocking POSIX `read` on dedicated threads (portable, no run loop),
  ignores `SIGPIPE`, and reports process exit only after stdout reached EOF so a final response cannot be
  lost behind a crash report. Events reach the `EngineClient` actor through one ordered `AsyncStream`.
* **Requests** are multiplexed by id; `progress` notifications are routed by `params.request_id` (or to the
  only streaming request). `analyze` uses an *inactivity* timeout reset by every progress message.
* **Cancellation**: cancelling the Swift `Task` releases the caller immediately, sends `cancel {request_id}`;
  if the engine has not answered the cancelled request within the grace period (default 10 s) the process is
  recycled so the next request is not stuck behind abandoned work.
* **Crash recovery**: pending requests fail with `EngineError.terminated` (includes the last stderr lines); the
  next call restarts the engine. More than 3 crashes in 120 s pauses auto-restart until the user restarts it.
* **Errors**: JSON-RPC `-32601` and engine `-32004` → `featureUnavailable` (UI shows "not available yet");
  `-32800` → cancelled; `-32001` input errors map `data.code` to friendly text; `-32002` model errors point to
  the installer.

## Result contract handling (`AestheticaCore/Models`)

All models decode tolerantly: missing keys → `nil`/empty, unknown keys ignored, numbers-as-strings accepted,
unknown enum values preserved (`OpenEnum` structs), invalid array elements skipped (`LossyArray`). Rules
enforced in the model layer:

* `OverallScore.display` returns `.withheld(reason)` whenever `withheld_reason` is set **or** no score exists —
  the UI has no code path that prints a withheld score.
* `FaceMeasurement.isMeasurable` is false for `not_measurable` or missing values → shown as "Not measurable",
  never imputed.
* Every interpretation/observation/recommendation shows its evidence class badge (E1–E5).
* `sex_presentation` is only ever what the user selected (default "unspecified"); unknown strings decode to
  `.unspecified`.

The real-engine integration test additionally asserts that tolerant decoding drops **nothing** the engine
emits (decoded counts == raw JSON counts per section).

## Storage (`AestheticaCore/Storage`, ARCHITECTURE §6)

```
~/Library/Application Support/Aesthetica/
  engine/      venv/, models/, registry/ (+ registry/json/), research/, knowledge/, install_manifest.json
  library/<id>/  inputs/ (copies of your photos), result.json (written by the engine), artifacts/,
                 overrides.json, result_recomputed.json | recompute_response.json, exports/, thumbnail.jpg
  index.json   cache of library entries (rebuilt from folders if missing/corrupt)
  settings.json
  captures/    guided-capture sessions before analysis
```
`<id>` is an app-generated UUID (the engine's `analysis_id` is stored in the index). The library location can
be moved in Settings (`dataLocation`); `AESTHETICA_HOME` overrides the root (tests/CI). Deletion is per item
(⌘⌫) or "Delete All Data" (Settings → Privacy). The original `result.json` is never modified by landmark
corrections.

## UI (Sources/AestheticaApp)

* `NavigationSplitView` sidebar: Analyze · Capture · Library · Photo Lab · Style Lab · Encyclopedia · Settings,
  plus a `Settings` scene (⌘,). `AppModel` (`@Observable`, `@MainActor`) owns state; views read it from the
  environment.
* **Attestation (D-014)**: before the first analysis (or Photo Lab comparison) of a session the user confirms
  "the person in these photos is an adult (18+) who has consented to this analysis"; no age estimation is used.
* **Analyze**: drop zone (`onDrop` of file URLs) + `fileImporter`, user-chosen reference norms (Unspecified /
  Female / Male, never inferred), budget/maintenance preferences, performance mode (TTA passes), live progress
  with stage names, fraction, elapsed time and Cancel (⌘.).
* **Report** (Library → item): Overview (score framed as "estimated position relative to <rater panel>" (D-011)
  with interval, capped display/percentile and confidence — or "Score withheld" + reason; tier probabilities always shown,
  frameworks with tier-probability charts, reliability, key findings, strengths, most valuable improvements,
  limitations) · Regions (+ interactions) · Findings (category badges) · Photo (per-issue evidence, affected
  regions/measurements, correction, remaining uncertainty, impact, instruction; prioritised retake guidance) ·
  Advice (recommendations grouped by priority tier, cost/effort/maintenance/reversibility/risks, budget &
  maintenance filters) · Explorer · 3D · Appendix (sortable/filterable `Table`, uncertainty chart, provenance).
* **Measurement Explorer**: `Canvas` with zoom (pinch, ⌘+/⌘−/⌘0) and pan, face-mesh contours, landmark
  uncertainty circles (≈95 % radius from TTA SD), measurement geometry coloured by reliability, per-measurement
  detail inspector, original vs normalized vs side-by-side view, and **manual landmark correction**: drag points
  → overrides saved to `overrides.json` → RPC `recompute` → corrected result shown with changed measurements
  flagged; originals kept; Reset removes corrections. Geometry comes from the result's optional
  `geometry` field, or — when absent — is derived approximately from the methodology registry
  (`registry/measurements.yaml` `compute_params` + `landmark_map.yaml` constructions) and labelled approximate.
* **3D**: SceneKit `SceneView` of the reconstruction mesh (OBJ / ASCII PLY / JSON; MediaPipe triangulation as
  fallback), observed vs prior-inferred vertices colour-coded, permanent caveat banner.
* **Capture**: AVFoundation preview + Apple Vision (face rectangles rev. 3 for yaw/pitch/roll, landmarks,
  capture quality) at ~15 fps → `CaptureGuide` (Core) decides adjustments: turn left/right, chin up/down,
  level head, move left/right, camera up/down, move back/closer (pinhole distance from pupil spacing),
  too dark/bright, uneven light, hold still, low quality. Guided sequence: frontal, ¾ left/right, profiles
  (timer capture), optional head-turn video; auto-capture only when enabled; engine `quick_check` on each
  still when available; hand-off to Analyze.
* **Library**: thumbnails, status, search, context menu, side-by-side comparison with a prominent caveat that
  differences may be photographic (plus detected capture-condition differences and per-measurement
  "beyond combined uncertainty" flags). No notifications, streaks or leaderboards.
* **Export** (⌘E): PDF/HTML/JSON via RPC `export` with privacy toggles (photos & landmarks, EXIF); JSON falls
  back to an app-side export with the same privacy rules if the engine lacks `export`.
* **Photo Lab / Style Lab**: RPC `photo_lab` / `simulate`; "not available" is shown gracefully; every
  simulated image is watermarked and labelled "Simulation — not a prediction" and never re-analysed.
* **Encyclopedia**: Markdown from `Resources/Knowledge` (bundle) or the installed knowledge folder; block-level
  parser + inline `AttributedString`; evidence badges from front matter; search.
* Accessibility: semantic fonts, SF Symbols, labels/hints on badges, charts, canvas and controls; light/dark
  via system colours. Keyboard: ⌘N new analysis, ⌘O open, ⌘E export, ⌘⌫ delete, ⌘. cancel, ⇧⌘L library,
  ⇧⌘K capture, Space capture (in Capture).

## Building

macOS 14+ with Xcode 16 or newer (the code relies on Xcode 16's `@MainActor` `View` annotations):

```bash
cd app && swift build -c release && swift test     # build + core tests
scripts/build_app.sh                               # → dist/Aesthetica.app (+ .zip), ad-hoc signed
scripts/install_engine.sh                          # engine venv + models (or: app Settings → Install / Repair Engine…)
open dist/Aesthetica.app                           # first launch: right-click → Open
```

Development without bundling: `AESTHETICA_DEV_ROOT=$PWD swift run --package-path app Aesthetica` uses the
repository's `.venv` and `engine/` (`PYTHONPATH=engine`). Camera capture needs the bundled app
(Info.plist declares `NSCameraUsageDescription`); `swift run` shows an explanation instead of crashing.

Linux (Core only): install Swift (e.g. 6.1.3 under `/opt/swift`), then
`cd app && swift build && swift test`. Real-engine integration test:
`AESTHETICA_ENGINE_PYTHON=<venv>/bin/python AESTHETICA_DEV_ROOT=<repo> [AESTHETICA_TEST_IMAGE=face.jpg] swift test --filter EngineIntegrationTests`.

CI: `.github/workflows/macos.yml` (macos-15, latest stable Xcode): release build, core tests, `.app`
assembly + bundle verification; separate job installs the engine, runs pytest, `python -m aesthetica selftest`
and the Swift↔engine integration test.

## Engine output used by the app (2026-12-02) and remaining requests

Used now: `assessment.overall` (display text, 80 % range, capped panel percentiles, reference panels → D-011
headline, individual-rater range, uncertainty breakdown + "would retakes help", photo-condition notes);
`frameworks[]` (tier labels neutral + community, most likely + plausible range, tier probabilities);
components (scored vs explanatory, evidence class); strengths (titles verbatim, rank, relative strength) and
weaker points; `inputs[].profile` (status/note; silhouette + profile landmarks drawn in the Explorer) and
`inputs[].video`; top-level `fusion` (per-input used/excluded counts, vary/outliers, identity warnings, summary)
and `videos` (selected frames with timecodes, reasons, annotated-frame thumbnails); `reconstruction` mesh JSON with
`vertex_flags` (triangulated / seen-2D / inferred) and y-up frame; guidance kinds, measured text, targets and the
`capture_plan` (drives Guided Capture views, tolerances and gates); recommendation sections (suggested / more /
safety / learn_more), general tips, cost objects, related articles; `simulate {kind: "capabilities"}` (Style Lab
ranges/choices/availability; bundled snapshot as fallback); `export` with a `photos` map; prebuilt
`knowledge/` (index + BM25 search index + resolved citations).

Still requested: `measurements[].geometry` (overlay lines are registry-derived approximations today),
`inputs[].source_path`/frame images for video inputs (annotated frames are used instead), and `recompute`
(answers `-32004`; manual landmark corrections are saved and shown as pending).

## Regenerating the topology file

`Sources/AestheticaCore/Topology/FaceMeshTopology.swift` is generated from
`mediapipe.tasks.python.vision.face_landmarker.FaceLandmarksConnections` (contours + tessellation triangles);
see the header of that file. Regenerate if the landmark model changes.
