# Maintaining and extending Aesthetica

This guide is for whoever looks after the project, whether that is you in a year's time or an AI assistant. It
explains how the system fits together, where each kind of truth lives, how to test it, how to change the
methodology data safely, and which invariants must never be broken. Commands are run from the project root (the
`aesthetica/` folder) unless stated otherwise. `.venv/bin/python` is the development virtual environment; with an
installed engine, use `~/Library/Application Support/Aesthetica/engine/venv/bin/python` (create a dev venv with
`python3.12 -m venv .venv && .venv/bin/pip install -e "engine[dev]"`).

---

## 1. Where truth lives

| Question | Authoritative file | Notes |
|---|---|---|
| What the engine and app exchange | `docs/ARCHITECTURE.md` §3–§9 | Coordinator-owned; contract additions are listed in §9 |
| Why something was decided | `docs/DECISIONS.md` (D-001 …) | Append-only decision log |
| How the score works, and every number behind it | `docs/METHODOLOGY.md`, `registry/aesthetic_model.yaml`, `registry/aesthetic_model_params.json` | Params are written only by `research/methodology/fit_final.py` |
| What each measurement is | `registry/measurements.yaml`, `registry/landmark_map.yaml` | [MEASUREMENT_REGISTRY.md](MEASUREMENT_REGISTRY.md) |
| Which corrections are switched on | `validation/results/engine_validation_v1.md`, `engine/aesthetica/geometry/calibration.py`, registry `normalization_policy` | D-009; [PHOTOGRAPHIC_ROBUSTNESS.md](PHOTOGRAPHIC_ROBUSTNESS.md) |
| Quality thresholds | `engine/aesthetica/quality/thresholds.yaml` | Every value is tagged `[calibrated]`, `[literature]`, `[spec]` or `[heuristic]` |
| Recommendations | `registry/recommendations.yaml`, `registry/observation_vocabulary.yaml`, `registry/observation_mapping.yaml`, `engine/aesthetica/recommend/policy.yaml` | |
| Models, files, hashes, licences | `registry/models.yaml` | [MODELS.md](MODELS.md) |
| Datasets, licences, consent | `registry/datasets.yaml`, `research/datasets_models/GOVERNANCE.md` | |
| What is built or tested, and where | `app/BUILD_STATUS.md`, `docs/TESTING_LOG.md`, `docs/PROJECT_STATE.md` | |
| Research evidence | `research/*/` | [RESEARCH_DATABASE.md](RESEARCH_DATABASE.md) |

Module READMEs hold the detailed, measured behaviour of each part: `engine/README.md` (io, detect, geometry,
pipeline, CLI, server), `engine/aesthetica/{quality,fusion,video,reconstruct,report}/README.md`,
`research/profile/README.md`, `app/README.md`, `knowledge/README.md`, `validation/harness/README.md`.

---

## 2. Architecture

```
 Aesthetica.app (SwiftUI, macOS 14+)                              Python engine (package `aesthetica`)
 ┌────────────────────────────────────┐  stdin/stdout, JSON-RPC 2.0  ┌──────────────────────────────────────┐
 │ AestheticaApp  (UI, AVFoundation,   │  one JSON object per line   │ server.py  ── one worker thread       │
 │   Vision, SceneKit, Charts)         │ ──────────────────────────► │ pipeline.analyze():                   │
 │ AestheticaCore (Foundation only):   │   analyze / photo_lab /     │  per input: io → detect → geometry →  │
 │   EngineClient, models, storage,    │   quick_check / simulate /  │   segment → quality → measure         │
 │   capture logic, Markdown, KB       │   export / recompute / ping │   (+ profile, aesthetics features)    │
 │                                     │ ◄────────────────────────── │  then: reconstruct → fusion →         │
 │ Library: ~/Library/Application      │   progress notifications,   │   profile merge → aesthetics →        │
 │   Support/Aesthetica/library/<id>/  │   results, errors           │   guidance → recommend → artefacts    │
 └────────────────────────────────────┘                             └──────────────────────────────────────┘
```

* **Two processes.** The app starts `python -m aesthetica serve` lazily, with a minimal offline environment
  (`EngineLocator.swift`). On macOS it wraps the engine in `/usr/bin/sandbox-exec -p '(version 1)(allow
  default)(deny network*)'` and probes inside the same sandbox that an outbound connection is refused before
  Settings claims isolation (`EngineSandbox`, `EngineNetworkStatusRow`). Independently, `python -m aesthetica`
  points every proxy variable at `http://127.0.0.1:9` before any model loads (`engine/aesthetica/offline.py`),
  because MediaPipe's native library sends usage logs otherwise (adversarial audit A-11, D-019). The engine
  redirects file descriptor 1 to stderr at start-up, so stray prints from native libraries cannot corrupt the
  protocol stream. Heavy methods run one at a time, queued in order;
  `ping`/`cancel` are answered immediately.
* **Graceful degradation.** Each stage call is wrapped (`pipeline._Ctx.run`). A missing module is recorded once as
  "<stage>: module unavailable", an exception as "<stage> failed for <input> (Type: msg)", and the analysis
  continues. Other teams' functions are resolved by name at call time (`aesthetica.<module>.<fn>`).
* **Why Python plus Swift** (D-002): the engine had to be validated computationally on Linux, where MediaPipe,
  OpenCV and NumPy behave as on macOS arm64. The UI is native SwiftUI, compiled on GitHub macOS runners.

### 2.1 Engine modules

| Module | Responsibility |
|---|---|
| `io/` | Decode images (format by magic bytes; HEIC through pillow-heif), EXIF orientation, ICC → sRGB, normalised EXIF dict (no GPS/serials/MakerNotes), typed input errors; video decoding (OpenCV, `ffmpeg` CLI fallback) |
| `detect/` | MediaPipe Face Landmarker wrapper, tiled small-face search, TTA, symmetry permutation, self-occlusion visibility, lateral-view check, overlays, bundled self-test face |
| `geometry/` | Focal prior and EXIF trust, PnP pose with focal search, pose SD bands, iris gate, distance policy, perspective strength, normalisation and envelope; constants with provenance in `calibration.py` |
| `segment/` | MediaPipe multiclass + hair segmentation, mesh-defined region polygons, lazy `MaskSet` |
| `quality/` | Detectors, region reliability, expression, eye state, overall label; `thresholds.yaml`; `calibration/` (dev-only sweeps) |
| `measure/` | Registry loader and validator, landmark constructions, formula functions (`defs.py`), frame choice, gating, uncertainty, construction geometry for the app, attenuation flags (`attenuation.py`), manual-landmark `recompute` (`recompute.py`), profile merge |
| `profile/` | Silhouette-based lateral analysis with a plausibility gate (`not_a_profile` without positive evidence of an upright lateral head) |
| `video/` | Screening, tracking, per-frame metrics, informative frame selection, within-video identity tracking (`video_identity`) |
| `fusion/` | Correlation-aware measurement-level fusion and consistency report; same-subject check across inputs (`identity.py`, D-020; thresholds in `identity_calibration.json`) |
| `reconstruct/` | Mesh export and multi-view bundle adjustment |
| `aesthetics/` | Appearance embedding on an exposure-normalised crop (`appearance.py`, `expnorm_v1`), input-quality term (`quality_term.py`), shape components (`shape.py`), skin statistics (`skin.py`), tiers (`tiers.py`), `assess()` |
| `guidance/` | Retake and capture guidance ranking |
| `recommend/` | Observations → rules → policy gates → ranking; `policy.yaml`; `audit.py` |
| `report/` | Privacy filter, PDF (ReportLab), HTML, JSON exports, source resolution |
| `simulate/` | Labelled simulations, capabilities, labelling and refusal of simulated inputs (metadata, visible-badge detection and perceptual-hash registry, `fingerprint.py`) |
| `pipeline.py`, `server.py`, `cli.py`, `errors.py`, `paths.py`, `types.py`, `jsonutil.py` | Orchestration, JSON-RPC, CLI, typed errors, path resolution, dataclasses, strict JSON |
| `offline.py`, `perf.py` | Runtime network kill switch (A-11); thread plan and optional Core ML acceleration ([PERFORMANCE.md](PERFORMANCE.md)) |

### 2.2 App targets

* `AestheticaCore` (Foundation only; builds and is tested on Linux and macOS): result models with tolerant
  decoding; JSON-RPC client (`EngineClient` actor, `ProcessTransport`, timeouts, cancellation, crash recovery);
  storage (`AppPaths`, `AppSettings`, `LibraryStore`); analysis logic (filters, comparison, privacy filter, registry
  reader, mesh loading, simulation capabilities); capture-guidance logic; Markdown and knowledge-base readers;
  MediaPipe topology.
* `AestheticaApp` (macOS only): SwiftUI views, `AppModel`, camera controller, SceneKit viewer.

---

## 3. Data contracts

### 3.1 JSON-RPC methods (`engine/aesthetica/server.py`)

| Method | Params | Result |
|---|---|---|
| `ping` | — | `{version, methodology_version, schema_version, models_ok, registry_ok}` |
| `analyze` | `{inputs: [paths], options}` | The result (§3.2). Streams `{"method":"progress","params":{request_id, stage, fraction, message}}` |
| `cancel` | `{request_id}` | `{cancelled}`; the cancelled request answers with error −32800 |
| `quick_check` | `{path}` | Fast single-frame check (no TTA) |
| `photo_lab` | `{paths}` | `{inputs: [...], limitations}`; no scoring, nothing written |
| `simulate` | `{analysis_dir, input_id, kind, params}` (`kind: "capabilities"` for the list) | `{path, relative_path, label, notes, …}` |
| `export` | `{analysis_dir, format: pdf/html/json, privacy, [output_path, page_size, photos]}` | Absolute path of the export |
| `recompute` | `{analysis_dir, landmark_overrides: {input_id: {"<index>": [x, y]}}}` | The updated result; also writes `result_manual.json` and `overrides.json` (`result.json` is never changed). Each call is relative to the original analysis, so send the complete set of overrides. Invalid or implausible overrides → −32001 with `data.code: invalid_landmark_override` listing every problem (`measure/recompute.py`) |
| `shutdown` | — | `{ok: true}` |

Analyze `options`: `output_dir`, `sex_presentation` (male/female/unspecified; never inferred), `frameworks`
(currently ignored by `aesthetics.assess`), `user_prefs` (budget, maintenance and any observation-vocabulary key or
alias, e.g. `goal`, `makeup_interest`, `facial_hair_openness`, `interest_in_procedures`, `appearance_distress`,
`weight_goal_opt_in`, `cultural_grooming_constraints`, `show_all_styling_options`; the app sends the answers of its
Preferences questionnaire, `app/Sources/AestheticaCore/Analysis/UserPreferences.swift`), `tta` (default 8; the app
sends 8 for Standard and 4 for Faster),
`max_video_frames` (8), `max_faces` (5), `shape_model`, `write_artifacts`, `skip_scoring`, `reconstruct` (true),
`profile_always`. Unknown keys are ignored. The app also sends `performance_mode` and `library_id`.

Error codes: −32700 parse, −32600 invalid request, −32601 unknown method, −32602 invalid params, −32603 internal,
−32800 cancelled, −32001 input error (`data.code`: `not_found`, `unreadable`, `no_image_data`,
`unsupported_format`, `corrupted`, `too_small`, `too_large`, `video_decode_failed`, `simulated_image`), −32002 model
error, −32004 not implemented (only when a module lacks the method). The app maps −32601/−32004 to "feature
unavailable".

### 3.2 Result JSON (`result.json`, schema 1.0)

Top-level keys: `schema_version, engine_version, methodology_version, created_at, analysis_id, options, status,
inputs, measurements, regions, assessment, guidance, recommendations, reconstruction, fusion, videos,
same_subject_check, separate_analyses, artifacts, limitations, provenance, diagnostics`. Shapes are in ARCHITECTURE §4 and §9; field-level behaviour is in the module
READMEs. Rules that consumers rely on:

* no numeric `assessment.overall.score` or `interval` when `withheld_reason` is set (the pipeline strips them);
* missing values are `not_measurable`, never imputed;
* every interpretation, observation and recommendation carries an evidence class (1–5);
* `options.sex_presentation` is the user's choice only;
* the appearance embedding is never written (`aesthetic_features` is passed in memory only); `same_subject_check`
  holds only rounded pairwise similarities among the analysis's own inputs and the decision;
* `separate_analyses` is non-empty only when the inputs appear to show different people with no majority; then
  there are no combined measurements and no score;
* measurements flagged by `measure.annotate_attenuation` carry `attenuated: true` and `attenuation.policy`
  (`not_graded` or `widen`); `not_graded` ids never appear in region positions, strengths, weaker points,
  components or recommendations.

### 3.3 Analysis folder (written by the engine and the app)

`library/<id>/`: `inputs/` (app-copied originals + engine `<input>_geometry.npz`), `result.json` (engine, atomic
write), `artifacts/<input>_{landmarks,normalized}.png`, `reconstruction/face_mesh.{json,obj}` (format
`aesthetica.face_mesh/1`), `overrides.json` (`{input_id: {"<index>": [x, y]}}`), `result_manual.json` (engine
`recompute`; older engines: app-written `result_recomputed.json` or `recompute_response.json`),
`exports/aesthetica_report_<id8>.<ext>` (mode 0600), `simulations/` (+ `registry.json` of perceptual hashes),
`thumbnail.jpg`. Root: `index.json` (cache), `settings.json`, `captures/`, `simulation_index.json`. The app marks
`library/` and `captures/` as excluded from backups (setting, default on) and removes GPS from photo copies
(`LibraryImport.copyStrippingLocation`). The app decodes everything tolerantly: unknown keys are
ignored, unknown enum values are kept, and invalid array elements are skipped. An integration test asserts that
nothing the real engine emits is dropped.

### 3.4 Environment variables

| Variable | Used by | Meaning |
|---|---|---|
| `AESTHETICA_HOME` | app, installer | Data root (default `~/Library/Application Support/Aesthetica`) |
| `AESTHETICA_SOURCE_ROOT` | installer | Where `engine/`, `registry/`, `research/` are read from |
| `AESTHETICA_ROOT` | engine | Root for `registry/`, `models/`, `research/` (the app sets it to the engine dir) |
| `AESTHETICA_MODELS`, `AESTHETICA_REGISTRY` | engine | Override the model and registry folders |
| `AESTHETICA_AESTHETICS_MODEL_DIR` | engine | Extra folder searched for the SigLIP ONNX |
| `AESTHETICA_LAMA`, `AESTHETICA_DISABLE_LAMA`, `AESTHETICA_ENABLE_SD` | engine (simulate) | Optional models |
| `AESTHETICA_LOG_LEVEL` | engine CLI | Log level (default WARNING) |
| `AESTHETICA_ENGINE_PYTHON` | app, tests | Interpreter to launch |
| `AESTHETICA_DEV_ROOT` | app | Use the repository's `.venv` and sources |
| `AESTHETICA_TEST_IMAGE`, `AESTHETICA_REGISTRY_DIR` | Swift tests | Opt-in integration tests |
| `AESTHETICA_VALIDATION_TEAM=1` | validation harness | Unlocks the held-out split (validation team only) |
| `AESTHETICA_ALLOW_NETWORK=1` | engine CLI | Development only: skip the proxy kill switch (`offline.py`). The app removes it |
| `AESTHETICA_APP_SUPPORT`, `AESTHETICA_SIM_REGISTRY_DIRS` | engine (simulate) | Where the simulation hash index and extra registries are looked up |
| `AESTHETICA_CACHE_DIR`, `AESTHETICA_THREADS`, `AESTHETICA_ONNX_ACCEL`, … | engine (`perf.py`) | Thread plan and Core ML calibration record; see [PERFORMANCE.md](PERFORMANCE.md) |

---

## 4. Running the tests

| What | Command | Notes |
|---|---|---|
| Engine unit tests | `cd engine && ../.venv/bin/python -m pytest -q` | 686 tests collected (2026-12-02); the adversarial audit v2 recorded 681 passed, 3 skipped. Model-dependent tests skip when models are absent. Needs the `dev` extras (pytest, jsonschema, pypdf, matplotlib) |
| One area | `.venv/bin/python -m pytest engine/tests/test_measure_registry.py -q` | Test files: `test_{io,detect,geometry,pipeline,server,segment,quality,measure_*,profile,fusion,fusion_pipeline,video,reconstruct,aesthetics,guidance,recommend,report,report_knowledge,simulate,perf,adversarial}.py`; `measure_*` includes `measure_attenuation` and `measure_recompute`. `test_adversarial.py` (51 tests) holds the regression tests of both adversarial audits |
| Engine self-test | `.venv/bin/python -m aesthetica selftest` (from `engine/` or with `PYTHONPATH=engine`) | Libraries, HEIC, model hashes, symmetry tables, detection, pose and pipeline on the bundled face. Prints `OK` or `FAILED` |
| End-to-end CLI | `PYTHONPATH=engine .venv/bin/python -m aesthetica analyze data/dev_faces/tpdne_1.jpg --out /tmp/a1 --sex female` | Prints a one-line JSON summary; writes `result.json` and artefacts |
| Swift core tests | `cd app && swift test` | 93 tests on Linux (90 passed, 3 env-gated skips; `app/BUILD_STATUS.md`) |
| Swift ↔ engine integration | `cd app && AESTHETICA_ENGINE_PYTHON=<venv>/bin/python AESTHETICA_DEV_ROOT=<repo> swift test --filter EngineIntegrationTests` | Real subprocess, real result decoding; optional `AESTHETICA_TEST_IMAGE` |
| Full registry in Swift | `AESTHETICA_REGISTRY_DIR=<installed registry> swift test --filter FullRegistryTests` | Needs the installer's `registry/json/` export |
| Type-check AppModel on Linux | `app/Tools/linux_typecheck_appmodel.sh` | Linux aid only |
| Knowledge base up to date | `.venv/bin/python scripts/build_knowledge.py --check` | Exit 1 if stale |
| CI (macOS) | `.github/workflows/macos.yml` (in the public repo: `.github/workflows/aesthetica-macos.yml`, generated with `working-directory: aesthetica`) | Job "app": release build, core tests, `build_app.sh`, bundle checks (plist lint, camera usage string, minimum system version, `codesign --verify --deep --strict`, bundled installer, engine sources and `knowledge/index.json`), artefact `Aesthetica-app`. Job "engine": `install_engine.sh --dev`, pytest, self-test, then the engine **under the app's deny-network sandbox** (probe, self-test, a real analysis, a recompute), a performance benchmark that never fails the build (artefact `engine-benchmark`), and the Swift↔engine integration tests. Job "app-intel": release build and core tests on `macos-15-intel`, a compile check that still runs when the hosted Apple Silicon queue is saturated (arm64 jobs are then cancelled with "not acquired by Runner"; re-run them with `gh api -X POST repos/<owner>/<repo>/actions/runs/<id>/rerun-failed-jobs`) |

When you change the in-project workflow, update the generated root-level copy in the playground repository too
(the project lives in a subfolder there, so the root copy adds `working-directory: aesthetica` and path filters).

---

## 5. Updating the registries

General rule: **change data, not code, where you can, and re-run what depends on it.** After any registry change:
run the relevant tests, run `scripts/install_engine.sh` (it copies the registries and writes the JSON copies the
app reads), and rebuild the knowledge base if articles derive from the file.

| File | Controls | After changing it, re-run |
|---|---|---|
| `registry/measurements.yaml` | Measurement definitions, gating, sensitivities, evidence, norms, normalisation policy | The loader's validation (see [MEASUREMENT_REGISTRY.md §5](MEASUREMENT_REGISTRY.md#5-what-the-loader-checks-measureregistrypy)), `test_measure_*`, `build_knowledge.py`, the summary table in MEASUREMENT_REGISTRY.md. **Enabling normalisation** for an id needs a held-out validation result (D-009). **Changing a definition** invalidates `registry/aesthetic_model_params.json → norms` for that id → re-run `research/methodology/fit_final.py` (§6). Recommendation keys built on it need `python -m aesthetica.recommend.audit` |
| `registry/landmark_map.yaml` | Anatomical landmark → MediaPipe constructions and fidelity | As above for every measurement that uses the landmark; check overlays (`research/anatomy/tools/anatomy_overlay.py`) |
| `registry/aesthetic_model.yaml` | Score policy: meaning text, withholding rules, uncertainty inflation, tier bands and labels, component eligibility, fairness | `test_aesthetics.py`. Changing withholding or tier display needs no re-fit. Changing which components are scored needs a re-fit and the held-out evaluation (§6). Tier bands are **Aesthetica's own convention** (D-012); never source band edges from forum posts |
| `registry/aesthetic_model_params.json` | Fitted numbers | **Never edit by hand.** Only `fit_final.py` writes it |
| `registry/recommendations.yaml` | Rules (triggers, text, evidence, cost, steps) | `test_recommend.py`; `python -m aesthetica.recommend.audit run --quick` then `report` (writes `research/reviews/recommendation_audit_v1.md`; check 0 policy violations and no generic firing); `build_knowledge.py` (related articles) |
| `registry/observation_vocabulary.yaml`, `registry/observation_mapping.yaml` | Observation keys, how each is computed, cut-points, fairness gates | Same as recommendations. Cut-points are never norms or ideals; fairness-gated keys stay `unknown` until a person-relative method exists |
| `engine/aesthetica/recommend/policy.yaml` | Opt-ins, user-input-only rules, well-being override, cultural suppression, ranking weights, tiers | Same as recommendations |
| `registry/terminology.yaml`, `registry/tier_frameworks.yaml`, `registry/community_measurements.yaml` | Community vocabulary (display policy), documented community frameworks, community metrics | `build_knowledge.py`. `do_not_use` terms must never be displayed. These files document communities; they do not drive scoring |
| `registry/models.yaml` | Model files and hashes | §8 |
| `registry/datasets.yaml` | Dataset provenance, licence and consent | Documentation (also read by `report/sources.py` and the knowledge builder). Any new calibration dataset must pass the no-minors and consent rules (D-007) |
| `engine/aesthetica/quality/thresholds.yaml` | Quality detector thresholds and region weights | `test_quality.py`; `python -m aesthetica.quality.calibration.sweeps` (synthetic sweeps); `python -m aesthetica.quality.calibration.real_eval run` (false positives on London/3DSK; needs `data/`); keep the provenance tag on each value |
| `engine/aesthetica/geometry/calibration.py` | Iris ÷ 1.06, face-size prior, pose SD bands, landmark SD inflation, gates | `test_geometry.py` + a validation re-run (§10). These constants come from validation; change them only with new validation evidence |

---

## 6. Re-fitting the aesthetic model

When: after changing landmark definitions or gating that the components depend on, after replacing the appearance
model file, after adding reference data, or after adding measurements whose descriptive reference positions you
want. The params file records its provenance (`provenance`, `fitted`).

Prerequisites (all local, git-ignored, never published):

1. `data/face_research_lab_london/` and `data/3dsk_face_set/`: download them from the URLs in
   `registry/datasets.yaml` (figshare doi:10.6084/m9.figshare.5047666.v5 and OSF a3947), keeping the file layout
   described there (`london_faces_info.csv`, `london_faces_ratings.csv`, the image folders; `3dsk_*_att.csv`,
   `age_data.csv`). Verify the hashes as recorded in `registry/datasets.yaml → download_verification`.
2. Model files: the SigLIP ONNX (and DINOv2 if you re-run the comparison) in `data/derived/models/` or
   `models/aesthetics/`.
3. `pip install pandas` in the dev venv (the research scripts use pandas; the engine does not).

Then run the sequence from METHODOLOGY §10:

```bash
.venv/bin/python research/methodology/extract_features.py --workers 3
.venv/bin/python research/methodology/embed.py
.venv/bin/python research/methodology/rater_model.py
.venv/bin/python research/methodology/univariate.py
.venv/bin/python research/methodology/evaluate.py
.venv/bin/python research/methodology/interactions.py
.venv/bin/python research/methodology/stability.py
.venv/bin/python research/methodology/photo_jitter.py run --model siglip_b16_vision
.venv/bin/python research/methodology/photo_jitter.py analyse siglip_b16_vision
.venv/bin/python research/methodology/audit.py
.venv/bin/python research/methodology/individual_agreement.py
.venv/bin/python research/methodology/exposure_test.py embed --sets london_nf,3dsk,london_sf,london_nl3,london_nr3
.venv/bin/python research/methodology/exposure_test.py sweep
.venv/bin/python research/methodology/degrade_calib.py run    # degraded copies of reference photos
.venv/bin/python research/methodology/degrade_renorm.py
.venv/bin/python research/methodology/quality_fit.py        # input-quality term -> results/quality_calibration.json
.venv/bin/python research/methodology/fit_final.py          # writes registry/aesthetic_model_params.json
.venv/bin/python research/methodology/coverage_check.py
.venv/bin/python research/methodology/tier_eval.py
.venv/bin/python research/methodology/report_tables.py
.venv/bin/python -m pytest engine/tests/test_aesthetics.py
```

If the appearance pre-processing or the SigLIP file changes, also re-calibrate the same-subject thresholds
(`python -m aesthetica.fusion._dev_identity_calib`, see `engine/aesthetica/fusion/README.md`) so that
`fusion/identity_calibration.json` matches the embedding pipeline in use.

Before accepting the new fit: apply the **pre-declared selection rule** (the simplest model whose pooled held-out r
lies within the CI of the best, with cross-panel transfer that does not collapse); keep the **validity gate**
(the lower 95 % bound of the held-out r must be ≥ 0.20 per sex and mode); check 80 % interval coverage and the
fairness audit; never use literature effect sizes as weights (D-015); keep adiposity, symmetry and canthal tilt
descriptive. Update METHODOLOGY.md with the new numbers, and the user-facing numbers in USER_MANUAL.md §7 and
MODELS.md.

---

## 7. Adding a measurement end to end

1. **Landmarks.** If it needs a landmark that is not yet defined, add it to `registry/landmark_map.yaml` with a
   construction (`index`, `midpoint`, `mean`, `extreme`, `widest_pair`, `contour_at`, or `not_available`) and an
   honest `fidelity`. Check it visually with `research/anatomy/tools/anatomy_overlay.py` on synthetic faces or
   renders only.
2. **Formula.** Use an existing function in `engine/aesthetica/measure/defs.py` (`ratio`, `distance_mm`,
   `angle_at`, `bilateral_tilt_deg`, `vertical_gap_ratio`, `procrustes_asymmetry`, …) through `compute_params`. Add
   a new function only if none fits; it must work on single landmark sets and on sample stacks (K, 478, 3).
3. **Registry entry.** Add every required field (MEASUREMENT_REGISTRY.md §2). Defaults to use until evidence
   exists: `role: descriptive`; `normalization_policy.mode: disable` (with `fallback_when_raw_unusable: false`);
   `required_image_quality.status: provisional_to_be_validated`; an evidence class that only reflects sources you
   actually read (class 2 needs at least one study with rated attractiveness that tested this or a near-identical
   variable); `community_claimed_ideal` only as class 4 or 5.
4. **Sensitivities and expected error.** Measure them on development renders
   (`research/anatomy/tools/empirical_sensitivity.py`, `update_empirical.py`). Write the observed drift into
   `sensitivity.*.observed` and `expected_measurement_error`, with `status` stating it is development evidence.
5. **Validate and test.** Run the loader validation, add a formula test (`engine/tests/test_measure_formulas.py`) and
   a registry test if needed, then run `pytest engine/tests/test_measure_*.py` and the CLI on a dev face.
6. **Downstream.** Rebuild the knowledge base (a measurement article is generated automatically). The app draws its
   overlay from `compute_params` + `landmark_map.yaml` (labelled approximate) after the installer re-exports the
   registry JSON. If you want reference positions in `regions`, re-run `fit_final.py` (§6) so that `norms` include
   the new id. If a recommendation should use it, add an observation key in `observation_mapping.yaml` with extreme
   cut-points and run the recommendation audit.
7. **Validation before enabling corrections.** To use the normalised value (`enable`/`limit`), the validation team
   must run it on the held-out split and the London faces, and it must pass the decision rule (VALIDATION_PLAN §6).
8. **Docs.** Regenerate the table in MEASUREMENT_REGISTRY.md.

---

## 8. Adding or replacing a model

1. **Licence first.** Shipped models must have permissive code *and* weights licences (D-008). Record the licence of
   both, read from the primary source. Anything non-commercial or registration-gated stays documentation-only.
   Re-hosts need a note (GOVERNANCE §6). The personal-use scope (D-010) is not a licence.
2. **Download and hash it yourself:** `shasum -a 256 <file>`; note the byte size.
3. **Registry entry** in `registry/models.yaml`: `id`, `purpose`, `source_url` (+ `source_url_alt`), `license_code`,
   `license_weights`, `version`, `file_name: models/<subdir>/<file>`, `file_size`, `sha256`, `hardware`,
   `known_limitations`, `demographic_evaluation`, `recommended`. Without `file_name` + `sha256` the installer will
   not fetch it. Use `required: false` (or `optional: true`) for files the engine can live without; a missing
   required file makes the installer exit 3.
4. **Code.** Resolve the path through `aesthetica.paths.models_dir()` / `model_path()`, never a hard-coded path. For
   a model whose outputs feed fitted parameters, also pin the hash in code (as `aesthetics/appearance.py` does) and
   refuse other files.
5. **Install and verify:** `scripts/install_engine.sh --models-from <dir> --selftest`. Check
   `engine/models/models_status.json` and the self-test line for the model.
6. **Provenance.** Add the model to `pipeline.provenance()` so that results record its hash (today: the face
   landmarker, SigLIP and both segmenters).
7. **Re-validate.** A new landmark or segmentation model changes everything downstream: re-run the validation
   (§10), the quality calibration sweeps and the methodology fit (§6). **Replacing the SigLIP file invalidates
   `aesthetic_model_params.json`**: re-fit and re-evaluate before shipping.
8. Update [MODELS.md](MODELS.md) and, if it ships, the README licence section.

---

## 9. Rebuilding the knowledge base

```bash
.venv/bin/python scripts/build_knowledge.py          # writes knowledge/index.json, search_index.json, sources.json
.venv/bin/python scripts/build_knowledge.py --check  # exit 1 if knowledge/ is stale
```

Inputs: `research/improvement/encyclopedia/*.md`, `research/encyclopedia_extra/*.md`, `registry/measurements.yaml`
(+ `landmark_map.yaml`, `community_measurements.yaml`), `research/science/evidence.yaml`,
`registry/terminology.yaml`, `research/*/sources.json`, and the user documents listed in `DOC_ARTICLES` in the
builder: `docs/USER_MANUAL.md`, `docs/EXECUTIVE_SUMMARY.md`, the "0. Summary" section of `docs/METHODOLOGY.md`,
`docs/PRIVACY.md` and `docs/PHOTOGRAPHIC_ROBUSTNESS.md` (ids `docs/<slug>`; the title is the document's first `#`
heading; relative links are reduced to their text). The build fails if any cited id does not resolve, any related
measurement id is unknown, or the METHODOLOGY summary section cannot be found. Output is byte-deterministic.
Research articles need YAML front matter (`title`, `category`, `evidence_classes`, `sources`, optional
`related_measurements`, `last_reviewed`); user documents do not.

**Because the user documents are inputs, every edit to one of those five files makes `knowledge/` stale**: rebuild
and commit `knowledge/*.json` with the document (`test_committed_knowledge_is_up_to_date` fails otherwise). Avoid
bracketed single words such as `[heuristic]` in them: the builder treats `[word]` as a citation id and fails if it
does not resolve. `build_app.sh` bundles `knowledge/*.json` into the app, and the installer copies them to
`engine/knowledge/`.

---

## 10. Re-running validation

Validation is the independent team's job; keep its rules if you take it over:

* Never tune engine parameters on the held-out split. The read API refuses it unless
  `AESTHETICA_VALIDATION_TEAM=1`. Once calibrated against a held-out result, that split is no longer independent:
  generate fresh held-out conditions (as v2 and v3 did with `experiments/fresh_v2.yaml` and `fresh_v3.yaml`). The
  v3 views are now spent too: the next round needs a `fresh_v4`.
* Define experiments in YAML **before** running the engine on them; report numbers as computed, including failures.

Prerequisites: the dev venv plus `validation/REQUIREMENTS.txt` (trimesh, pygltflib, matplotlib); Node ≥ 22 with
Playwright and headless Chromium for rendering (three.js r170 is vendored in `validation/harness/web/`); the head
scan in `validation/harness/assets/`; the London set in `data/` for the real-face checks.

```bash
export PYTHONPATH=.            # the scripts import both `validation.harness` and `aesthetica`
python -m validation.harness.render --selftest                                   # geometric check of the renderer
python -m validation.harness.dataset generate --split dev                        # ~3-4 min
AESTHETICA_VALIDATION_TEAM=1 python -m validation.harness.dataset generate --split heldout
python validation/scripts/baseline_mediapipe.py                                  # raw MediaPipe baseline
python validation/scripts/engine_run_heldout.py                                  # engine on held-out (system under test)
python validation/scripts/london_eval.py                                         # real faces (London set)
python validation/scripts/engine_analyze.py && python validation/scripts/engine_report.py
                                                                                 # -> validation/results/engine_validation_v1.{json,md}
python validation/scripts/v2_component_run.py                                    # v2 component re-run
# v3 (final round, 2026-12-02): jobs -> batch runs -> task scripts -> JSON -> Markdown
python validation/scripts/v3_make_jobs.py london heldout                         # validation/out/v3/jobs_*.jsonl
python -m validation.scripts.v2_pipeline_batch validation/out/v3/jobs_<name>.jsonl <OUT>.jsonl --shard i --nshards n
python validation/scripts/v3_same_subject.py; python validation/scripts/v3_guidance.py
python validation/scripts/v3_recompute_flags.py
python validation/scripts/v3_analyze.py && python validation/scripts/v3_report.py # -> validation/results/engine_validation_v3.{json,md}
```

Check each script's docstring for its exact inputs and output names before re-running (`v3_analyze.py` reads
`validation/out/v3/res_<prefix>_*.jsonl`).

(Run from the project root with the dev venv active; `aesthetica` must be importable, e.g. `pip install -e "engine[dev]"`.) Raw outputs go to git-ignored `validation/out/`. Real-face
images and overlays must never go into `validation/results/`, because the repository is public.

What to re-run after which change:

| Change | Re-run |
|---|---|
| Detection, TTA, landmark model | Baseline comparison, held-out run, London landmark accuracy, landmark SD calibration |
| Geometry constants, pose, distance, normalisation | Held-out run (pose, focal/distance, normalisation tables), London consistency, iris table |
| Measurement definitions, `normalization_policy` | Registry-measurement table of the held-out run, London same-person consistency |
| Quality thresholds | Quality sweeps and the real-photo false-positive run; detector metrics in VALIDATION_PLAN §3 |
| Guidance | The guidance loop (VALIDATION_PLAN §5.6; `v3_guidance.py`) and the recommendation audit |
| Same-subject thresholds, appearance pre-processing | `fusion/_dev_identity_calib.py` (re-writes `identity_calibration.json`, then `test_identity_calibration_matches_embedding_pipeline_in_use` must pass) and an independent FAR/FRR check on pairs not used for calibration (`v3_same_subject.py`) |
| Anything an adversarial audit fixed | `pytest engine/tests/test_adversarial.py` |
| Fusion, video, reconstruction | The multi-view dev evaluations (`python -m aesthetica.fusion._dev_eval`, `python -m aesthetica.video._dev_bench`, `python -m aesthetica.reconstruct._dev_eval eval`) and VALIDATION_PLAN §5.7 |
| Methodology | §6 |

---

## 11. Release and packaging checklist

1. `cd engine && ../.venv/bin/python -m pytest -q`; no new failures.
2. `python -m aesthetica selftest` → `OK` (check that the SigLIP line says "sha256 match", not "not installed").
3. `scripts/build_knowledge.py --check` → up to date.
4. Registry loads cleanly; MEASUREMENT_REGISTRY.md and MODELS.md tables regenerated if the registries changed.
5. Bump `engine/pyproject.toml` `version` and `engine/aesthetica/__init__.py` (`__version__`; the app's bundle
   version is taken from `pyproject.toml` by `build_app.sh`). Bump `METHODOLOGY_VERSION` / the methodology id if
   the methodology changed, and `SCHEMA_VERSION` if the result contract changed (then update ARCHITECTURE §4 and
   the app's decoders).
6. `cd app && swift build -c release && swift test`.
7. Non-editable install test: a fresh `AESTHETICA_HOME`, `scripts/install_engine.sh --selftest`, then analyse a
   photo and a video and export a PDF through the app or the CLI with `AESTHETICA_ROOT` set to the install dir.
   CI uses an editable `--dev` install, so this step is manual.
8. `scripts/build_app.sh`; `codesign --verify --deep --strict dist/Aesthetica.app`; launch it, run an analysis,
   open every report tab, export PDF/HTML/JSON with privacy off and on, try Capture (camera permission, pitch
   direction), Photo Lab and Style Lab.
9. Push and confirm the macOS CI run is green; download the `Aesthetica-app` artefact if you want the CI build.
10. Add a dated entry to `docs/TESTING_LOG.md`, and to `docs/DECISIONS.md` if a decision changed. Update
    [AUDIT.md](AUDIT.md) when an open finding is fixed or a new one is found.

---

## 12. Known limitations and open items

The consolidated, evidence-linked list is [AUDIT.md](AUDIT.md) (§4.3 LIMIT verdicts, §5.3 open adversarial
findings, §6.2 documentation drift). In short:

Engine and methodology:

* **Absolute (mm) measurements are withheld** until the iris scale is re-validated (D-013); mesh files and
  `reconstruction` still use "mm" from the unvalidated iris prior (B-09).
* **Geometric warp (liquify) detection is not implemented** (V2-15). Portrait-mode, mirror, HDR, makeup and posture
  detection are missing too.
* **MediaPipe "shape compression"**: it captures only part of real between-person shape differences. Implemented
  (D-018, `measure/attenuation.py`): 11 measurements `not_graded`, 12 `widen`; the region-position leak found by
  v3 is fixed.
* **Same-subject check**: profiles are never checked (V2-09, mitigated by a warning); front-vs-¾ pairs often stay
  "unconfirmed"; the exclusion message quotes the highest similarity, which can read as contradictory
  (`fusion/identity.py`); the re-calibration after V2-10 has not been independently re-validated.
* **Simulation refusal**: real photos with a dark corner caption can be refused (V2-11); a crop that removes the
  badge defeats detection of subtle edits (V2-12); the hash registry is trusted from up to 3 parent folders
  (V2-13); the check costs 0.4–2 s per input (V2-14).
* **Validation LIMITs (v3):** coverage 0.855–0.866 under a shared close-range bias; pose SD coverage below 0.90 from
  30° (roll 0.72 at 35–53°); frontal exclusion at 35–53° catches 37/43; a hard side shadow can be reported first
  as an occluding "object"; strong blue casts are always withheld but warm casts never; reliability labels can fall
  after following guidance although the error falls.
* Quality thresholds are mostly synthetic-calibrated; several are heuristic. Expression thresholds were set on
  a young, narrow 3DSK sample.
* The reference panels are small, young and mostly white; the fairness audit is inconclusive for small groups; the
  two panels are not linked (METHODOLOGY §9, §11). The overall estimate has no external validation on rated phone
  photos.
* The `frameworks` option is accepted but ignored; only `aesthetica_tiers_v1` is produced.
* Distance and focal length are not identifiable without trustworthy EXIF; aspect-preserving crops without EXIF
  dimensions cannot be detected.
* The profile module runs only for lateral inputs (D-016); the 60–75° band is not refused.
* A cartoon gets a "lateral/profile" reason instead of "not a photographic face" (B-06; no score is given). Very
  large photos (> ~50 MP) can exhaust memory (B-13). Limitations stored locally can contain absolute paths (B-14).

App:

* The interactive UI has never been exercised on a real Mac (`app/BUILD_STATUS.md`); the Vision pitch sign is
  unverified.
* Two precisions of the score are shown together (B-12). The fallback JSON export filter is weaker than the
  engine's (B-10).
* The standard Capture sequence aims ¾ views at 30°; the engine's personalised capture plan
  (`guidance/plan.py`) asks for 45°. Both are deliberate in their own code comments, but they differ.

Privacy and governance gaps: the app itself is not App-Sandboxed (the engine is); no encryption at rest; serials and
maker notes stay in photo copies and videos are copied unchanged; no "don't keep originals" option (B-11)
([PRIVACY.md §9](PRIVACY.md#9-policy-versus-implementation-honest-gaps)).

Documentation drift in other teams' files (2026-12-02; details in [AUDIT.md §6.2](AUDIT.md#62-remaining-drift-found-in-the-final-consistency-pass-files-owned-by-other-teams)):
METHODOLOGY §7.5 says descriptive positions are returned in every withheld case (not for "unspecified") and §7.1
lists fewer scoreable expressions than `registry/aesthetic_model.yaml`; METHODOLOGY §5.1 quotes a photo-domain SD of 0.79, while §7 and the shipped
parameters use 0.57; `app/README.md` still requests the geometry drop the engine already does and describes the
Encyclopedia's Markdown fallback as the main path; `docs/PROJECT_STATE.md` integration TODOs are partly stale;
ARCHITECTURE §4 refers to `docs/schemas/analysis_result.md`, which does not exist; `fusion/README.md` "Known
weaknesses" still quotes the pre-V2-10 rates.

---

## 13. The decision log

`docs/DECISIONS.md` records each binding decision as `D-NNN — date — decision — rationale — alternatives
rejected`. Before you change anything a decision covers (architecture, models, correction gating, the reference
data, score display, tiers, attestation, adiposity, the selected model), read it. If you change the decision, add a
**new** entry that supersedes the old one instead of editing history. Current decisions: D-001 project location ·
D-002 Swift app + Python engine · D-003 MediaPipe primary · D-004 head-scan ground truth · D-005 TTA + Monte Carlo
uncertainty · D-006 public repo, data git-ignored · D-007 London + 3DSK only, no minors · D-008 permissive model
licences · D-009 validation-driven correction gating · D-010 personal non-commercial scope · D-011 score framing
with tier probabilities · D-012 own tier convention, no offensive labels · D-013 no mm until re-validated · D-014
per-session adult/consent attestation, no age estimation · D-015 adiposity/symmetry/canthal tilt descriptive, no
literature weights · D-016 profile analysis only when usable · D-017 SigLIP ridge selected, embeddings never stored ·
D-018 validation v2 outcomes adopted (mm off, landmark-SD calibration, attenuation policy) · D-019 two-layer runtime
network isolation · D-020 same-subject check within one analysis (not recognition) · D-021 community tier terms
kept as hideable secondary labels.

---

## 14. Guidance for future developers and AI assistants

**Invariants. Do not break these without a new, justified decision entry:**

1. **No network at runtime.** Only the installer downloads, and every model file is SHA-256-verified against the
   registry. Do not add analytics, crash upload, cloud APIs or "check for updates". Keep both isolation layers
   (D-019): the engine's proxy kill switch and the app's deny-network sandbox with its start-up probe. Any new
   native library must be checked for its own telemetry (strace / a firewall tool), as MediaPipe was.
2. **Never infer sex presentation**, ethnicity, age, health or weight from the image. Sex presentation is the
   user's choice and only selects reference data. "Unspecified" withholds the score.
3. **No identity capability.** No face recognition, re-identification or stored identity embeddings; no model that
   ships a recognition head. The same-subject check (D-020) compares in-memory embeddings among one analysis's own
   inputs only; never store them, never compare them with anything else.
4. **Never persist the appearance embedding**; never use skin tone as an input.
5. **Withheld means withheld.** No numeric score or interval when `withheld_reason` is set; the app has no code
   path that prints one. Keep the withholding rules (sex unspecified, no eligible frontal photo, eyes hidden or a
   second similar-sized face, input degradation ≥ 0.35 SD, validity gate lower bound ≥ 0.20, 80 % interval ≤ 3.2
   points, different people without a majority, ambiguous video subject, params present).
6. **Adiposity, symmetry and canthal tilt are descriptive only**: never scored, never a weakness, never a
   recommendation trigger. No literature effect sizes as weights (D-015).
7. **Missing is "not measurable"**, never imputed and never treated as unfavourable.
8. **Corrections only where validated** (D-009); raw values otherwise; label `corrected` / `measured` /
   `estimated` honestly. No pixel-level or generative corrections for measurement.
9. **Uncertainty is always shown**, with tier probabilities whenever a tier is shown (D-011). Rater disagreement
   stays a separate band. Displayed positions are capped to the panel's resolution (3.0–7.0; 2–98 %).
10. **Evidence classes on everything.** Community ideals are class 4/5, shown only for transparency, never targets.
    Offensive community labels are never displayed (`do_not_use`).
11. **Simulations are always labelled**, never modify originals or results, and are refused as analysis input.
12. **Consent attestation before every session's first analysis**, and no automatic age gate (D-014).
13. **Datasets stay local** (git-ignored `data/`); no real-face images in committed files (public repo, D-006).
14. **Personal, non-commercial scope** (D-010). Distribution needs a fresh licence and consent audit.

**Working habits that kept the project honest:** every number in docs and code comments names its source file;
"dev" and "held-out" results are never mixed up; graceful degradation instead of crashes; tests next to each
module; README per module with measured performance and an honest "known weaknesses" list. Keep doing that.

**When an AI assistant works on this project:** read this file, DECISIONS.md, ARCHITECTURE.md and the README of the
module you touch first. Run the tests before and after. Never fabricate sources, numbers or validation results.
Never "fix" a failing hash, test or validation verdict by editing the expected value. Prefer adding data to
registries over hard-coding. Record new decisions in DECISIONS.md and new results in TESTING_LOG.md.
