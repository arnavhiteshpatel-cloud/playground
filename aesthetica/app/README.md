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
* **No network (A-11)**: on macOS the engine runs under `/usr/bin/sandbox-exec -p '(version 1)(allow default)(deny
  network*)'` (it needs only its stdio pipes and local files; children inherit the profile), and every proxy
  variable points at the closed port `http://127.0.0.1:9` with an empty `NO_PROXY` (MediaPipe's native usage
  logger honours proxies). A probe run inside the same sandbox must see outbound connects fail with EPERM before
  Settings states "network access denied"; otherwise a warning is shown (`EngineSandbox`).
* **Framing**: one JSON object per line. `LineBuffer` handles partial reads/CRLF; non-JSON stdout lines are
  counted and ignored (never logged). Python's bare `NaN`/`Infinity` are sanitised to `null` before decoding.
* **Transport**: `ProcessTransport` uses blocking POSIX `read` on dedicated threads (portable, no run loop),
  ignores `SIGPIPE`, and reports process exit only after stdout reached EOF so a final response cannot be
  lost behind a crash report. Events reach the `EngineClient` actor through one ordered `AsyncStream`.
* **Requests** are multiplexed by id; `progress` notifications are routed by `params.request_id` (or to the
  only streaming request). `analyze` uses an *inactivity* timeout reset by every progress message.
* **Cancellation**: cancelling the Swift `Task` releases the caller immediately, sends `cancel {request_id}`;
  if the engine has not answered the cancelled request within the grace period (default 10 s) the process is
  recycled so the next request is not stuck behind abandoned work. Deleting a running analysis cancels it and
  waits (`waitUntilCancellationsSettled`) for the engine's acknowledgement or the recycled process's exit before
  any file is removed.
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
* **Analyze**: drop zone (`onDrop` of file URLs) + `fileImporter`, user-chosen reference panel (Female / Male /
  Unspecified, never inferred — with Unspecified the engine withholds the score and reference positions; the
  report then offers "View with female / male reference" re-runs on the same photos, both allowed),
  budget/maintenance, a per-analysis **Preferences** sheet, performance mode (8 TTA passes = validated default,
  "Faster" = 4), live progress with stage names, fraction, elapsed time and Cancel (⌘.).
* **Preferences** (Settings defaults + per analysis): every user-input key the recommendation engine reads
  (`registry/observation_mapping.yaml` `method: user_pref`, values from `observation_vocabulary.yaml`, rules in
  `engine/aesthetica/recommend/policy.yaml`): goal, photo purpose, age band, makeup interest, facial-hair openness
  and growth, hair length/texture/colour, jawline emphasis, glasses, habits and self-reported concerns, opt-in
  educational procedure topics, harm-reduction practice checklist, appearance distress (well-being override),
  cultural/religious grooming constraints, "show all styling options". Sent in `options.user_prefs` under the
  engine's alias names; unanswered keys are omitted (as is `budget/maintenance = any`). `PreferenceCatalog` is
  unit-tested against a snapshot of the registry vocabulary.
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
  → overrides saved to `overrides.json` (engine layout) → RPC `recompute` → the engine's full corrected result
  (`result_manual.json`, kept next to the untouched `result.json`) with `manual_overrides.changed_measurements`
  and each changed measurement's `original` values (shown in the detail view; original geometry drawn as a
  dashed ghost). Pending edits preview the exact geometry live; OverrideError (-32001) messages are shown;
  profile inputs cannot be corrected; Reset removes overrides and every corrected result. Lines are the engine's
  exact `measurements[].geometry` (image-px points, segments, angle vertex, reference axis/midline) drawn on the
  input they belong to; only measurements without engine geometry fall back to a dashed approximation derived
  from the methodology registry. Attenuated measurements carry the badge "attenuated (MediaPipe
  under-represents individual differences for this feature)" (Explorer, report rows, appendix, detail).
* **Tier labels**: neutral label first; a community term (e.g. "LTN / LTB") only as a secondary label marked
  "community term", switchable in Settings ("Show community tier terms", default on); offensive / do-not-use /
  internal-only terms of `registry/terminology.yaml` are never displayed (`CommunityTermPolicy`).
* **3D**: SceneKit `SceneView` of the reconstruction mesh (OBJ / ASCII PLY / JSON; MediaPipe triangulation as
  fallback), observed vs prior-inferred vertices colour-coded, permanent caveat banner.
* **Capture**: AVFoundation preview + Apple Vision (face rectangles rev. 3 for yaw/pitch/roll, landmarks,
  capture quality) at ~15 fps → `CaptureGuide` (Core) decides adjustments: turn left/right, chin up/down,
  level head, move left/right, camera up/down, move back/closer (pinhole distance from pupil spacing),
  too dark/bright, uneven light, hold still, low quality. Guided sequence: frontal, ¾ left/right, profiles
  (timer capture), optional head-turn video (15 s; protocol 12–18 s); the engine's `capture_plan` drives
  views/tolerances/gates when present, otherwise ¾ views at ~30° (frontal measurements are excluded from 35°) and
  profiles at ≥ 80°; auto-capture only when enabled; engine `quick_check` on each
  still when available; hand-off to Analyze.
* **Library**: thumbnails, status, search, context menu, side-by-side comparison with a prominent caveat that
  differences may be photographic (plus detected capture-condition differences and per-measurement
  "beyond combined uncertainty" flags). No notifications, streaks or leaderboards.
* **Export** (⌘E): PDF/HTML/JSON via RPC `export`. The four switches map 1:1 to the engine's privacy keys
  (`include_photos`, `include_landmarks`, `include_exif`, `include_source_names`) and are always sent explicitly
  (defaults all off); photos are passed as an `{input_id: path}` map only when included. JSON falls back to an
  app-side export with the same rules if the engine lacks `export`.
* **Library privacy**: photos are copied into the library with GPS metadata removed losslessly
  (`CGImageDestinationCopyImageSource` + `kCGImageMetadataShouldExcludeGPS`; camera/focal EXIF kept for the
  engine). Videos are copied with an `AVAssetExportSession` passthrough export (no re-encoding) whose metadata
  goes through `AVMetadataItemFilter.forSharing()` plus an explicit location filter, verified afterwards
  (`VideoLocationStripper`; this also drops other identifying video metadata such as the camera make, which
  video analysis does not use). If either cannot be done losslessly the original is copied and a warning is
  shown. The library and captures folders are excluded from Time Machine by default (Settings toggle).
* **Photo Lab / Style Lab**: RPC `photo_lab` / `simulate`; "not available" is shown gracefully; every
  simulated image is watermarked and labelled "Simulation — not a prediction" and never re-analysed.
* **Encyclopedia**: the prebuilt knowledge base `knowledge/index.json` (+ `search_index.json` for BM25 search,
  `sources.json` for citations) from `Resources/knowledge` in the bundle, the installed
  `~/Library/Application Support/Aesthetica/engine/knowledge`, or `<AESTHETICA_DEV_ROOT>/knowledge`. Only if no
  `index.json` is found does it fall back to raw Markdown (`Resources/KnowledgeMarkdown`), with a block-level
  parser + inline `AttributedString`, evidence badges from front matter and search.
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

Also used since the audit pass: `measurements[].geometry`, `attenuated`/`attenuation`, `recompute`
(`result_manual.json`, `manual_overrides`, `original`), terminology `app_usage`/`offensive`.

Still requested: `inputs[].source_path`/frame images for video inputs (annotated frames are used instead).
(The app's own re-filtering of JSON exports — geometry, `original.geometry`, manual overrides — stays as a
second check; the engine itself scrubs all coordinates when `include_landmarks` is false.)

## Regenerating the topology file

`Sources/AestheticaCore/Topology/FaceMeshTopology.swift` is generated from
`mediapipe.tasks.python.vision.face_landmarker.FaceLandmarksConnections` (contours + tessellation triangles);
see the header of that file. Regenerate if the landmark model changes.
