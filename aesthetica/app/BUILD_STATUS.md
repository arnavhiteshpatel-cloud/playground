# Build status (2026-12-02)

Environment used: Linux x86_64 (Ubuntu 24.04) container, **no Xcode / macOS SDK**. Swift **6.1.3**
(swift.org Ubuntu 24.04 tarball, GPG signature verified, installed under `/opt/swift`), package compiled in
Swift 5 language mode (tools-version 5.9). Nothing here has been built on macOS yet; the coordinator's
GitHub `macos-15` run (`.github/workflows/macos.yml`) is the first real compile of the UI target.

## First macOS CI compile (GitHub `macos-latest`: Xcode 26.6, Swift 6.3.3, macOS 26 SDK)

Release build of the whole package type-checked with exactly **one** error:
`CameraController.swift` — `VNFaceObservation.faceCaptureQuality` is `Float?` in this SDK (was `NSNumber?`).
Fixed by the coordinator (bridging via `NSNumber`); `yaw/pitch/roll` now use the same bridging pre-emptively.
Since then (not yet re-run on CI — pushing was not permitted from this session):
* D-014 attestation sheet (once per session, before Analyze and Photo Lab; enforced inside `startAnalysis`).
* D-011 framing: overall score labelled "estimated position relative to <panel>" (`overall.reference_panel`,
  capped `display.text`, `percentile`), tier probabilities always shown (overall and per framework).
* macOS-only test hazards fixed: symlinked temp dirs (`/var` → `/private/var`) in Encyclopedia path handling,
  microsecond ISO-8601 timestamps, subprocess tests inherit the environment and prefer a real `python3`.
* `#if DEBUG` preview providers marked `@MainActor` (compiled only by `swift test`).
* Workflow: selftest and Swift↔engine integration run whenever the engine install succeeded, even if other
  teams' pytest fails.

## Adversarial-audit pass (CI run 46826187454 failed only on a missing `import AestheticaCore`, fixed by the coordinator)

* **A-11 network isolation**: on macOS the engine is launched as `/usr/bin/sandbox-exec -p '(version 1)(allow
  default)(deny network*)' <python> -m aesthetica serve` (`EngineSandbox`, `EngineLaunchConfiguration.sandboxed`);
  every proxy variable points at `http://127.0.0.1:9` and `NO_PROXY`/`no_proxy` are empty (second layer, also
  where sandbox-exec is missing). After launch the app runs a probe *inside the same sandbox* (outbound connect to
  192.0.2.1 and 127.0.0.1 must fail with EPERM); Settings (Engine + Privacy) says "network access denied" only
  when that probe confirmed it, a warning otherwise. CI: new step runs probe + `selftest` + a real `analyze`
  (bundled synthetic face) + `recompute` under the exact profile; the Swift integration test asserts the
  launch is sandboxed and the probe answers `.denied` on macOS.
* **Delete while running**: deleting an analysis (or all data) cancels the running job, waits until the engine
  acknowledged the cancel (its `-32800` answer) or the recycled process exited
  (`EngineClient.waitUntilCancellationsSettled`), and waits for a running recompute, before removing files.
  Found on the way: `stop()`/hard-cancel released the transport immediately, so its deinit SIGTERMed the
  engine without the graceful stdin-EOF period; stopped transports are now kept until they exit.
* **Community tier terms**: the neutral label is always primary; community terms are a separate, secondary
  label marked "community term" (Settings toggle "Show community tier terms", default on). Offensive /
  do-not-use / internal-only terms from `registry/terminology.yaml` (exported JSON + an embedded copy) are never
  shown, also not inside labels (`CommunityTermPolicy`).
* **Engine geometry / recompute / attenuation**: `measurements[].geometry` (exact points in image px,
  segments, angle vertex, reference line) is drawn as is on its own input; registry approximation only as a
  dashed fallback. Manual correction end to end: engine-format `overrides.json`, `recompute` → full result +
  `result_manual.json` (read back on open), `manual_overrides.changed_measurements` and per-measurement
  `original` (value + ghost geometry), OverrideError (-32001 `invalid_landmark_override`) shown, profile inputs
  not correctable, drags clamped to the image, live preview of exact geometry while edits are pending.
  `attenuated` badges ("attenuated (MediaPipe under-represents individual differences for this feature)")
  in report rows, appendix table + detail, Explorer list/inspector. `inputFiles` ignores `*_geometry.npz`.
* **Export check**: the app re-filters engine JSON exports (and its own fallback) to drop geometry,
  `original.geometry` and `manual_overrides.overrides` when landmarks are excluded (the engine now scrubs all
  coordinates itself; this stays as a second check).
* **Video location**: videos imported into the library are copied by a passthrough `AVAssetExportSession`
  (no re-encoding) with `AVMetadataItemFilter.forSharing()` + an explicit location filter, verified afterwards;
  on failure a plain copy + visible warning (`VideoLocationStripper`, Core, `#if canImport(AVFoundation)`;
  round-trip test with a generated H.264 movie carrying an ISO 6709 location; the AVFoundation branch compiles and runs on macOS CI only).
* Linux: **137 Core tests, 0 failures** (4 env-gated skips); real-engine integration (incl. recompute on the
  bundled face, rejected out-of-image override, re-filtered export) passed; AppModel type-checks; all UI files
  parse; `linux_typecheck_appmodel.sh` now also fails on any app file without `import AestheticaCore`.
  UI files needing the macOS compile: MeasurementExplorerView, ReportView, ReportSections,
  TechnicalAppendixView, Components, SettingsView, RootView, LibraryView.

## Fix pass after the docs-team cross-check (CI run 46821830239 was green before this change)

* Privacy: `ExportPrivacy` now carries all four engine keys (`include_photos`, `include_landmarks`,
  `include_exif`, `include_source_names`), always sent explicitly; four export switches + Settings defaults
  (all off). Core test checks the exact request keys; the real-engine integration test (Linux) verifies a
  privacy-restricted JSON export contains no landmark coordinates (and the engine includes them when allowed).
* "Unspecified" copy corrected (score and reference positions are withheld); report offers female/male
  re-runs of the same photos.
* Preferences: `PreferenceCatalog` (33 user-input keys, exact vocabulary values; registry-snapshot test) →
  `options.user_prefs`; Settings section + per-analysis sheet. `frameworks` setting/option removed; `budget/
  maintenance = any` no longer sent (not in the engine vocabulary).
* Performance: default 8 TTA passes ("Standard (validated)"), "Faster" = 4; legacy settings migrate.
* Capture fallback targets ¾ = ±30° (±4°), profile = ±85° (≥ 80°); head-turn video 15 s.
* Library import strips GPS losslessly (ImageIO; plain copy + warning as fallback) — app-side code, not
  compilable here; library/captures excluded from Time Machine by default (`URLResourceValues.isExcludedFromBackup`).
* Linux: **112 tests, 0 failures** (3 env-gated skips); AppModel type-checks; all 19 UI files parse.
  New/changed UI files needing the macOS compile: PreferencesView (new), SettingsView, AnalyzeView, RootView
  (export sheet), ReportView (reference choice), CaptureView, ImageLoader (`LibraryImport`).

## Update for the engine of 2026-12-02 (app CI run 46808255588 was green before this change)

New Core code (all compiled and tested on Linux, **105 tests, 0 failures**, 3 env-gated skips): result sections
(`ResultSections.swift`: profile, video, fusion, capture plan, uncertainty/percentiles), extended models,
mesh vertex flags, `SimulationCapabilities`, `KnowledgeBase` (index + BM25 search + citations), plan-driven
`CaptureStep`/`CaptureCriteria.apply`. Tested against **real engine outputs** saved as fixtures
(`real_two_female.json`, `real_one_unspecified.json`, `real_profile.json` — 90° harness render,
`real_video.json` — rendered head-turn MP4, `real_face_mesh.json`, `real_simulate_capabilities.json`) and the
repository's `knowledge/`. Real-engine integration test (Linux) also passed for `simulate {kind: capabilities}`
and `export`. UI files changed (syntax-checked only; need the macOS CI compile): ReportView, ReportSections,
TechnicalAppendixView, MeasurementExplorerView, MeshViewerView, CaptureView, CameraController, LabViews,
EncyclopediaView, AppModel (type-checked on Linux). Scripts: `build_app.sh` bundles `knowledge/` and a
`simulate_capabilities.json` snapshot (Markdown moved to `Resources/KnowledgeMarkdown` to avoid a
case-insensitive clash with `Resources/knowledge`); `install_engine.sh` installs both.

## Compiled and tested on Linux ✅

| What | Result |
|---|---|
| `AestheticaCore` (all 17 source files) | `swift build`: **0 errors, 0 warnings** |
| `AestheticaCoreTests` | **93 tests: 90 passed, 3 skipped** (env-gated, see below), 0 failures; full suite re-run 10× with no flakes |
| Subprocess tests (`ProcessEngineTests`, Python test double) | real `Process`+`Pipe` transport: ping, analyze + progress, concurrent multiplexing, stray stdout, unknown method, crash → recovery with new PID, cooperative cancel, hard-cancel restart of an unresponsive engine, inactivity timeout, missing executable, ProcessRunner |
| **Real engine** (`EngineIntegrationTests`, opt-in) | **passed** against the current `engine/aesthetica/server.py` (`python -m aesthetica serve`) with real face photos: ping, analyze (status `partial`, 94 measurements, 478 landmarks, 13 progress stages), contract rules (withheld score never displayed, not-measurable has no value), **no element dropped by tolerant decoding** (decoded counts == raw counts), `-32601` → "feature unavailable" |
| Full methodology registry (`FullRegistryTests`, opt-in) | real `registry/*.yaml` exported to JSON by the installer: 94 measurements load; 74 of 84 landmark-based ones yield overlay geometry on real landmarks |
| `AppModel.swift` (app logic hub) | **type-checked** against the real Core module and real `Observation`/`@Observable` macro with AppKit/UTType stand-ins, `-strict-concurrency=complete`: **0 diagnostics** (`Tools/linux_typecheck_appmodel.sh`) |
| App ↔ Core API surface | `AppFacingAPITests` calls every Core API the views use, with the same labels/optional chains → compile-verified |
| `scripts/install_engine.sh` | full run in a scratch `AESTHETICA_HOME`: Python discovery, venv, `pip install engine/` (2 m 18 s), registries + JSON export, knowledge base, models from the **real** `registry/models.yaml` (4 runtime MediaPipe files verified by SHA-256; 32 doc/research-only entries skipped); idempotent re-run in 6 s; edge cases verified (alternate-URL fallback, `sha256:`-prefixed upper-case hashes, mismatch rejected & deleted, unhashed required entry refused → exit 3) |
| `scripts/build_app.sh` | assembly-only mode (`SKIP_BUILD=1 BINARY=<dummy>`) on Linux: bundle layout, Info.plist (`app.aesthetica.Aesthetica`, `LSMinimumSystemVersion 14.0`, `NSCameraUsageDescription`), engine/registry/knowledge/installer resources, zip |
| `.github/workflows/macos.yml` | YAML parsed/validated; not executed |

Opt-in test variables: `AESTHETICA_ENGINE_PYTHON` (+ `AESTHETICA_DEV_ROOT`, `AESTHETICA_TEST_IMAGE`) for
`EngineIntegrationTests`; `AESTHETICA_REGISTRY_DIR` for `FullRegistryTests`. CI sets the former.

## Syntax-checked only (`swiftc -parse`) — NOT compiled ⚠️

All 18 Swift files of `Sources/AestheticaApp` parse cleanly; none has been type-checked against the macOS SDK
(except `AppModel.swift`, above):

```
AestheticaApp.swift            Support/ImageLoader.swift            Preview/PreviewData.swift (DEBUG only)
Views/RootView.swift           Views/Components/Components.swift    Views/Analyze/AnalyzeView.swift
Views/Library/LibraryView.swift
Views/Report/ReportView.swift  Views/Report/ReportSections.swift    Views/Report/TechnicalAppendixView.swift
Views/Explorer/MeasurementExplorerView.swift                        Views/Explorer/MeshViewerView.swift
Views/Capture/CameraController.swift                                Views/Capture/CaptureView.swift
Views/Labs/LabViews.swift      Views/Encyclopedia/EncyclopediaView.swift   Views/Settings/SettingsView.swift
```

Not run anywhere: codesign / ditto / plutil / sips / iconutil paths of `build_app.sh`, the uv-provisioning
path of `install_engine.sh`, and the app itself (UI behaviour, camera, Vision, SceneKit).

## APIs to double-check on the first macOS compile/run

* **Toolchain assumption**: Xcode 16+ (macOS 15 SDK), where SwiftUI `View`/`PreviewProvider` are
  `@MainActor`; view helper methods call `@MainActor` model APIs. On Xcode 15 these would need `@MainActor`
  annotations.
* **Name collisions** (already mitigated): Core types renamed to avoid Foundation `Measurement`,
  `MeasurementFormatter`, the `Observation` module (breaks `@Observable` expansion), and the macOS 15 Vision
  Swift API's `NormalizedRect` (`FaceMeasurement`, `ValueFormatter`, `RegionObservation`, `CaptureRect`, …).
  A collision with another SDK symbol would surface as "ambiguous type" — qualify with `AestheticaCore.`.
* `Table` + `TableColumn(_:value:content:)` with `KeyPathComparator` sorting (all columns sortable by design),
  `.inspector(isPresented:)`, `.inspectorColumnWidth`, `MagnifyGesture`, `ContentUnavailableView`,
  zero-argument `.onChange(of:)` (all macOS 14).
* Charts: `RuleMark(xStart:xEnd:y:)`, `RuleMark(x:)`, `if let` inside `Chart {}` / `ForEach` (ChartContentBuilder
  optionals), `.annotation(position:)`.
* `Canvas` drawing (`GraphicsContext.draw(Image(decorative:scale:), in:)`, `draw(Text, at:anchor:)`) and
  `DragGesture(minimumDistance: 0)` combined with `.simultaneousGesture(MagnifyGesture())` for pan vs. landmark drag.
* SceneKit: `SCNGeometrySource(data:semantic:.color…)` with Float RGBA, `SCNGeometryElement(indices: [UInt32])`,
  `SceneView(scene:pointOfView:options:)`; the default "Flip vertical" assumes y-down mesh coordinates.
* AVFoundation on macOS: `DiscoverySession` device types `.external`/`.continuityCamera` (macOS 14),
  `AVCapturePhotoOutput` + `AVCaptureMovieFileOutput` + `AVCaptureVideoDataOutput` on one session,
  preview-layer mirroring via `connection.isVideoMirrored`.
* **Vision conventions (runtime)**: yaw direction is derived from landmark geometry (sign-independent), roll
  from pupils; **pitch uses `VNFaceObservation.pitch` with an unverified sign** — Capture has an
  "Invert up/down guidance" toggle and a "Show sensor values" overlay to verify on a real Mac.
  Vision `leftPupil`/`rightPupil` are disambiguated by image x, not by name.
* Drag & drop: `onDrop(of: [.fileURL])` + `NSItemProvider.loadItem` → `URL(dataRepresentation:)`.
* `NSSavePanel.runModal()` / `NSOpenPanel.runModal()` called from `@MainActor` async contexts.
* `AttributedString(markdown:options: .inlineOnlyPreservingWhitespace)` for Encyclopedia inline text.
* `MainActor.assumeIsolated` in `applicationWillTerminate` and drop handling.

## Known gaps / next steps

* `sandbox-exec` is deprecated by Apple (still shipped); if it ever disappears the app falls back to the proxy
  block and shows a warning. An App Sandbox build without `com.apple.security.network.client` would be the
  long-term replacement (needs signing + a sandbox-compatible engine location).
* No app icon asset exists yet (`app/Resources/AppIcon.icns|png` is picked up automatically when added).
* Capture thresholds (`CaptureCriteria`) are provisional engineering defaults pending the photography
  team's capture protocol.
