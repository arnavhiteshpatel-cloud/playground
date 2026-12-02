# Adversarial audit v1 (Team 17)

> **Status update:** the second pass (`adversarial_audit_v2.md`) re-verified every item that was open here. B-01 (photos/video), B-02, B-03, B-04, B-05 and B-07 are fixed, B-08 is accepted by decision D-021, and A-11 was re-verified. New findings V2-01 to V2-15 are listed there. This file is kept as the record of the first pass.

Date: 2026-12-02. Auditor: Team 17 (adversarial audit; did not build any of the audited code).
Scope: engine (`engine/aesthetica`, CLI, JSON-RPC server, Python APIs) exercised end to end in this Linux container;
Swift app (`app/Sources`) by code review only (no macOS here). Real-face images and every output of this audit are
kept in the git-ignored `validation/out/adversarial_audit/` (inputs, runs, logs, the audit scripts in `scripts/`).
Only synthetic GAN faces (`data/dev_faces/`) were used to *generate* adversarial inputs.

## 0. Summary

| severity | found | fixed in the engine (with regression test) | open |
|---|---|---|---|
| critical | 2 | 1 mitigated (A-11, network egress; macOS re-check + OS sandbox still open) | 1 (B-01 identity mixing) |
| major | 10 | 6 (A-01, A-04, A-06, A-07, A-12, A-13) | 4 (B-02 score robustness / intervals, B-03 re-encoded simulations, B-04 profile false positives, B-05 app delete does not cancel) |
| minor | 15 | 6 (A-02, A-03, A-05, A-08, A-09, A-10) | 9 |

Most serious open issues:
1. **B-01 (critical)** — photos (or video frames) of *different people* are fused into one analysis without any
   warning. Two different synthetic people analysed together produced `status: complete`, "≈ 4.0 (80% range
   3.0–5.7)"; the fusion "identity check" (RMS of leave-one-out measurement z-scores) never fires because landmark
   measurement uncertainty is wider than between-person differences ("42 of 45 measurements agree within their
   uncertainty"). The SigLIP embedding the engine already computes separates identities well (London: AUC 0.997
   neutral-vs-smiling frontal pairs) and is the obvious basis for a fix.
2. **A-11 (critical, mitigated)** — MediaPipe Tasks phones home: every Face Landmarker / segmenter creation sends
   usage logs to `https://play.googleapis.com/log` (DNS query + TCP 443 observed with strace). This contradicts the
   "no network calls at runtime / no telemetry" contract. The engine entry point now routes all proxy-aware egress to
   a closed loopback port (verified: no packet leaves on Linux); the macOS build must be re-checked and the engine
   should run without network permission at the OS level.
3. **B-02 (major)** — the score moves with photo processing far more than its stated uncertainty allows, and the
   80 % interval does not widen: a ×0.06-brightness photo scored 5.5 vs 4.1 for the original with an *identical*
   interval width; darkening raises scores systematically (34 faces, ×0.1: +0.46 mean, up to +1.77), noise σ15 has
   SD 0.53, tiny faces score +0.7–1.1 higher. The per-input "measurement" SD is a global constant (0.305).
4. **B-03 (major)** — simulated images are refused only by PNG metadata / folder name; the same simulation saved as
   JPEG (screenshot, share sheet) is analysed as a real photo ("complete", 4.3).

## 1. Method

* 71 generated adversarial still inputs (`scripts/make_inputs.py`), 9 videos (ffmpeg), 8 multi-input sets, plus a
  34-face × 15-transform score-sensitivity sweep (`scripts/fast_sens.py`, appearance model only, female reference).
  Each still/video went through `pipeline.analyze` (same code path as `python -m aesthetica analyze` and the RPC
  `analyze`; `scripts/run_batch.py`), results in `validation/out/adversarial_audit/results_*.json` and `runs/`.
* JSON-RPC: `scripts/rpc_probe.py` drives `python -m aesthetica serve` with malformed/hostile lines.
* Privacy: `scripts/privacy_run.py` (photo with Make/Model/Software/Artist/BodySerial/GPS in a folder named after a
  person) → analyze → JSON/HTML/PDF exports with default and strict privacy → simulate → re-analyse simulations; run
  under `strace -f` with `HOME`/`TMPDIR` redirected to empty folders, inside `unshare -rn` (no network) and with a
  Python socket guard (`scripts/netguard/sitecustomize.py`). Native egress was found with strace and identified with
  a fake HTTP proxy listener (`scripts/fakeproxy.py`).
* Swift app: code review of `AestheticaCore` and `AestheticaApp`.
* Baseline engine suite before changes: 458 passed, 2 skipped.

## 2. Findings

Status: **fixed** = fixed in the engine in this audit with a regression test in `engine/tests/test_adversarial.py`;
**mitigated** = engine-side mitigation in place, residual risk open; **open** = not fixed (methodology/design
judgement, Swift code, or larger redesign) with a recommended fix.

| id | sev | area | repro | observed | expected | status / fix |
|---|---|---|---|---|---|---|
| B-01 | critical | fusion honesty | `analyze([tpdne_1.jpg, tpdne_2.jpg], sex=female)` (two different synthetic people); also `[tpdne_1, tpdne_5]`, 3 people, a video that cuts from one person to another (`two_people_video.mp4`), and `[face_video.mp4, tpdne_5.jpg]` | `status: complete`, "≈ 4.0 (80% range 3.0–5.7)", no warning; `fusion.identity_check` flags nothing (rms_z ≈ 0.97–1.08 for different people, threshold 2.5), summary "42 of 45 measurements … agree"; video frames of both people chosen as "additional frontal frame for averaging". Other mixed sets were withheld only because the per-input predictions happened to disagree (interval 3.3–3.7 > 3.2 limit) — the reason shown is "uncertainty too large", not "different people". | Inputs that are probably not the same person are detected, the user is told, and they are not fused or scored together. | **open**. Recommended: identity-consistency check on the SigLIP embedding that is already computed per input (in memory only, D-017): cosine similarity, London cached embeddings: same person neutral-vs-smiling front 0.962 mean (p5 0.929), different people 0.796 mean (p99.9 0.957), AUC 0.9965; front-vs-¾ AUC 0.945 (pose-dependent, compare like views). Engine dev faces: different GAN identities max 0.889, same image darkened/blurred/mirrored min 0.876. Flag pairs below a calibrated threshold (≈0.85 for frontal pairs; calibrate on London cross-condition pairs + own photos), exclude the odd input(s) from fusion, withhold the score with an explicit "these photos may show different people" reason; for videos, run the same check across selected frames (and on track breaks). |
| A-11 | critical | privacy / network | `strace -f -e trace=connect,sendto python -m aesthetica selftest` with `AESTHETICA_ALLOW_NETWORK=1` (= old behaviour) and no proxy env; or point `HTTPS_PROXY` at a listener | Native MediaPipe Tasks (`mediapipe 1.2.3`, `libmediapipe.so`, string `https://play.googleapis.com/log`) does a DNS query for play.googleapis.com and connects to Google on 443 each time a landmarker/segmenter is created; through a proxy it sends `CONNECT play.googleapis.com:443`. The package metadata points to a MediaPipe privacy notice; no documented opt-out found; setting host_environment/host_system/ca_bundle fields to 0/None does not stop it. The app is not sandboxed and passes no proxy settings, so on the Mac this goes out directly. | No network traffic at runtime (ARCHITECTURE §1 "no network calls at runtime", §6 "No telemetry"). | **mitigated**: new `aesthetica/offline.py`; `cli.main()` (every `python -m aesthetica …`, i.e. what the app launches) sets all proxy variables to `http://127.0.0.1:9` and removes NO_PROXY before any model loads (opt-out `AESTHETICA_ALLOW_NETWORK=1` for development). Verified with strace: only connects to 127.0.0.1:9 (refused), no DNS, analysis unaffected. Tests: canary proxy listener sees the telemetry CONNECT with the switch off and nothing with it on. **Open**: re-check on macOS (nettop / Little Snitch); run the engine with no network permission at the OS level (App Sandbox without `com.apple.security.network.client`, or launch via a deny-network `sandbox-exec` profile); library users that import `aesthetica` without the CLI are not covered. |
| B-02 | major | score honesty / intervals | Single photos: `very_dark.jpg` (pixels ×0.06), `tiny_face_canvas.jpg` (IOD 28 px), `tiny96.jpg`, `jpeg_q3.jpg`, `stretched_wide.jpg`, `heavy_blur.jpg`; sweep: `scripts/fast_sens.py` | Clean 4.1 [3.0, 5.5]. Very dark 5.5 [4.2, 6.9] with the same SD (1.087) and no condition note although quality flags `exposure.underexposed` major; tiny faces 4.8–5.2; small/upscaled 4.4–5.1; JPEG q3 3.4; 1.37× stretched 3.5; screenshot 4.7. Sweep over 34 synthetic faces (Δz vs original; z = score − 5): darken ×0.25 +0.29 mean (24 % > 0.5), ×0.1 +0.46 mean (max +1.77, 47 % > 0.5); noise σ15 SD 0.53 (max 1.84); blur σ5 SD 0.49; grey SD 0.38; JPEG q30 +0.27 mean; downscale to 160 px SD 0.34 (max 1.22). Spread of z *between* these faces: SD 0.90. In appearance mode the "measurement" SD is the global constant `jitter.appearance_pred_rmse_vs_original` (0.305) for every input; exposure/noise have no condition term. | Worse evidence → wider interval or withheld score; the score should not be systematically raised by under-exposure. | **open** (methodology). Recommended: (1) per-input measurement SD from embedding TTA (crop jitter, ±exposure, mild blur/noise) instead of a constant; (2) withhold on major exposure / blur / noise / resolution issues (IOD < ~60 px) until calibrated; (3) add condition terms calibrated by degradation sweeps on London/3DSK; (4) the monotone darkening effect means the model is not luminance-invariant — check score vs skin tone / global luminance across subgroups before relying on it (fairness). Note: while this audit ran, the methodology team added `aesthetics/quality_term.py` and `withholding.max_input_degradation_sd` (withhold when the predicted degradation shift ≥ 0.5 points), but `registry/aesthetic_model_params.json` has no `quality_model` yet, so the constant is still used; validate that work against this sweep (`validation/out/adversarial_audit/fast_sens.json`). |
| A-01 | major | JSON-RPC robustness | send one line `{"jsonrpc":"2.0","id":1,"method":"ping","params":{"a":[[[[…100 000 levels…]]]]}}` | `RecursionError` escaped `json.loads` → `serve_forever` crashed → engine process exited; every queued job lost. | Parse error −32700, server keeps serving. | **fixed**: `server.handle_line` catches RecursionError/ValueError/MemoryError as −32700 and any other per-line failure as −32603; tests `test_A01_*`. |
| A-04 | major | path traversal | analysis folder whose `result.json` has `"inputs": []`; `simulate(analysis_dir=…, input_id="../../ESCAPED", kind="hair_colour", source_path=<photo>)` (also absolute ids) | Simulation PNG + JSON sidecar written to `<analysis_dir>/../ESCAPED__hair_colour__….png` (or any absolute path). | Writes only inside `<analysis_dir>/simulations/`. | **fixed**: `simulate.context` validates `input_id` (`[A-Za-z0-9][A-Za-z0-9_-]{0,63}`); `dispatch._write_outputs` refuses any path whose parent is not the simulations folder; test `test_A04_*` (6 hostile ids). |
| A-06 | major | withholding | `eyes_blacked.jpg` (black bar over the eyes), `sunglasses_drawn.jpg` | `status: complete`, 4.0 / 4.1, plus anatomical "strengths/weaker points" from hallucinated eye landmarks, although quality reported `occlusion.sunglasses` critical and `region_reliability.eyes = unusable`. | Score withheld when the eyes are not visible (model fitted on unoccluded faces). | **fixed**: `aesthetics.assess.eligibility` withholds when a required region (`withholding.required_usable_regions`, default `[eyes]`) is `unusable`. Re-run: both now `qualitative_only` ("eyes region not usable in this photo (occlusion.sunglasses, …)"); clean control still 4.1; glasses wearer (`tpdne_8`, eyes `low`) still scored; 201 cached London/3DSK reference results all have eyes `high`. Test `test_A06_*`. |
| A-07 | major | withholding | `two_people.jpg`, `two_people_90pct.jpg` (two faces side by side) | Limitation "2 faces of similar size; subject ambiguous", but `status: complete`, score 4.1 for "the largest face". | No score when the subject is ambiguous. | **fixed**: eligibility withholds when another face has `relative_area ≥ withholding.ambiguous_subject_rel_area` (default 0.70, the pipeline's own ambiguity threshold). Re-run: both withheld. Test `test_A07_*`. |
| A-12 | major | robustness / DoS | 8000×8000 RGBA PNG (64 MP, under the 300 MP limit): `load_image(...)` | Killed by the OOM killer (> 5 GB: float32 alpha compositing on the full image); the same-size RGB PNG peaks at 0.7 GB. | Bounded memory. | **fixed**: alpha composited in uint8 (`Image.alpha_composite`), and images > `MAX_ANALYSIS_PIXELS` are reduced by an integer factor before colour/alpha conversion. Peak RSS: 64 MP RGBA 1.45 GB, 256 MP RGBA 2.2 GB. Tests `test_A12_*`. |
| A-13 | major | deletion | start an analysis, delete its library folder while it runs (`LibraryStore.delete` / "Delete all data" do not cancel the job) | The engine re-created the folder (`mkdir(parents=True)`) and wrote `result.json`, `inputs/*_geometry.npz` (landmarks), overlays and the 3D mesh into it — deleted data reappears on disk, orphaned from the index. | Nothing written after deletion. | **fixed (engine side)**: if the output folder existed at start and is gone before reconstruction / artefacts / result writing, `analyze` raises `CancelledError` and writes nothing. Test `test_A13_*`. App side see B-05. |
| B-03 | major | simulation refusal | `simulate(...)` → open the PNG and save as JPEG (or screenshot it) → `analyze` | PNG copy anywhere: refused (`simulated_image`) ✔. JPEG re-encode: analysed as a real photo, `complete`, 4.3 — the visible SIMULATION badge is ignored. | Simulations refused however they were re-encoded. | **open**. Recommended: detect the badge (it is drawn in a fixed style: dark rounded plate + orange bar + "SIMULATION" text; template/OCR check of the four corners), and keep perceptual hashes of every simulation written by the library and refuse near-duplicates. |
| B-04 | major | fabricated measurements | `upside_down.jpg` (frontal face rotated 180°) | Frontal detector finds no face → profile module runs → "lateral view analysed by the profile module; results used": 7 "measured" profile values (nasolabial angle 117°, E-line upper lip −29.5 %, …) with the "nose tip" at the image border (y = 18 px); status `qualitative_only` with these measurements reported. | No measurements from an image that is not a lateral view. | **open** (profile methodology). Recommended: require positive lateral evidence and an upright head before using profile results (reject when key landmarks touch the image border / `contour_end = crop_or_image_border` at pg/prn, when the head outline is inverted, or when segmentation finds face skin on both sides); never label such values "measured". |
| B-05 | major | app deletion (Swift) | `AppModel.delete(_:)` / `deleteAllData()` while `currentJob` targets that entry | Deletion does not cancel the running engine job; `runAnalysis` later calls `storeResultIfMissing` / `lib.update` for the deleted id. | Delete cancels the job first; nothing is written afterwards. | **open** (app): cancel `currentJob` (and send RPC `cancel`) before deleting; make `storeResultIfMissing`/`update` no-ops for ids no longer in the index. The engine-side guard (A-13) covers the engine's own writes. |
| A-02 | minor | JSON-RPC | `{"jsonrpc":"2.0","id":{"a":1},"method":"analyze",…}`; `"id":[1]`; `"id":true` | Object id → −32603 "TypeError: unhashable type: 'dict'"; list/bool ids accepted and echoed. | −32600 (JSON-RPC 2.0: id is string/number/null). | **fixed**; `test_A02_*`. |
| A-03 | minor | JSON-RPC | one invalid UTF-8 byte on stdin with `PYTHONIOENCODING=utf-8` (what `EngineLocator` sets) | `UnicodeDecodeError` in the read loop → engine exits. | Line handled. | **fixed**: `serve()` reads stdin with `errors="replace"`; `test_A03_*` (subprocess). |
| A-05 | minor | path traversal | `result.json` with `"analysis_id": "/../../x"`, `export(analysis_dir, "pdf")` | Default export path escaped `exports/` into the analysis folder. | Stay in `exports/`. | **fixed**: file-name part restricted to `[A-Za-z0-9-]`; `test_A05_*`. |
| A-08 | minor | JSON-RPC | `export` with `format:"exe"`, unknown kwarg, unknown privacy key | −32603 internal error. | −32602 invalid params. | **fixed**: params bound against the target signature; report `ExportError`/`PrivacyError` → −32602; `test_A08_*` (existing `test_server` expectation widened to −32602). |
| A-09 | minor | text honesty | any photo without trusted EXIF (all dev faces) → recommendation `photo.step_back_and_zoom` | Rationale "…camera-to-face distance: 'near' in 1 of 1 photo (estimated 0.42 m)" — geometry withholds the number without EXIF (D-009: `est = null`, 95 % range 0.15–1.21 m); the 0.42 was the geometric mean of the bounds. | No numeric distance without trusted EXIF (guidance already complies). | **fixed**: `recommend.observe` marks `distance_numeric`; `recommend.text` prints "no lens data in the file, so only a range can be given: about 0.1–1.2 m"; `test_A09_*`. |
| A-10 | minor | option validation | `analyze(..., {"tta": "abc"})`, `{"max_faces": 0}`, `{"tta": 10000}`, `{"max_video_frames": 1e9}` | `tta="abc"`: every input reported "no face detected", then `ValueError` after the whole run; `max_faces=0`: misleading `ModelError model_init_failed`; huge values accepted (hours of work). | Immediate −32602. | **fixed**: `pipeline.OptionError` (code `invalid_option`, ranges tta 1–32, max_faces 1–10, max_video_frames 1–64; type checks for output_dir/frameworks/user_prefs), mapped to −32602 by the server; `test_A10_*`. App values (tta 1/4/8) unaffected. |
| B-06 | minor | honesty | `cartoon_smiley.png` | Detected as a face; reason shown: "lateral/profile view - frontal measurements not computed (augmented passes disagree…)". No score (correct). | "No real face found" style reason. | **open**: when `face.implausible_landmarks` is critical, report "not a photographic face" instead of the profile reason. |
| B-07 | minor | feature gap | RPC `recompute` | −32004 (`aesthetica.measure.recompute` missing); the app's landmark-correction UI saves overrides but can never apply them (handled gracefully). "Absurd overrides" could not be tested. | ARCHITECTURE §5 method available, overrides range-checked (inside image, finite). | **open**. |
| B-08 | minor | language | any scored result | Community labels shown alongside neutral tiers by default (Swift `label(forTier:)`, "Community label: …"): "LTN / LTB" (B = "Becky"), "MTN / MTB", "HTN / HTB", "Chadlite / Stacylite". `registry/terminology.yaml` still marks Chad/Stacy/Becky `offensive: false` although its own notes call them misogynistic / linked to the 2018 Toronto attack (review_wave1 F-23 not fixed). | D-012 "offensive labels never" applied to these terms, or community labels opt-in. | **open** (decision for coordinator; D-012). |
| B-09 | minor | D-013 | any analysis with reconstruction | Mesh files and `reconstruction` are in "mm" scaled by the unvalidated HVID prior; the app's mesh viewer prints "median vertex SD x.x mm". (All mm *measurements* are correctly `not_measurable`.) | No absolute mm until iris scale is re-validated. | **open**: label units "approx. (unvalidated scale)" or IPD units. |
| B-10 | minor | privacy (Swift) | engine `export` unavailable → `PrivacyFilter.filteredResultJSON` | Removes `inputs[].exif`, but not EXIF strings copied into quality evidence / camera flags, nor absolute paths in `limitations` and `inputs[].error.details.path`. | Same rules as `report/privacy.py`. | **open** (fallback path only; engine export is the normal path and passed all checks). |
| B-11 | minor | privacy default | app analysis | Originals are copied into the library by default (review_wave1 F-14b recommended "don't keep originals" by default). | Decision recorded. | **open** (decision). |
| B-12 | minor | display | Swift `ScoreSummaryView` | Headline "≈ 4.0 (80% range 3.0–5.5)" and the line "Model estimate 4.2 · 80% range …" shown together. | One precision. | **open**. |
| B-13 | minor | resources | `huge_81mp.png` (decoded to 50 MP) through the full pipeline | Analysis process reached 4.5 GB RSS and was OOM-killed in this (shared, loaded) container. `MAX_ANALYSIS_PIXELS` = 50 MP means 48 MP iPhone photos are processed at full size although detection pre-shrinks to 1920 px. | Bounded memory on 16 GB Macs. | **open**: lower the analysis cap to ~12–24 MP after checking which stages need full resolution. |
| B-14 | minor | logs | any stage failure | `limitations` and stderr tracebacks include exception text that can contain absolute paths (`inputs[].error.details.path` holds the full path in result.json); the app keeps a 200-line stderr tail in memory and shows it on crashes. Exports scrub paths (verified). | Local only; fine for the library, but avoid paths in user-visible text. | **open** (low risk). |

Not counted as findings (judgement, for the methodology owners): "weaker points" from the explanatory model are
phrased as attributed contributions ("Shape on the less feminine side … Estimated contribution −0.43 points") while
the score comes from the holistic model (the text says so); `photo.step_back_and_zoom` fired for 44/61 single-photo
runs because GAN images carry no EXIF (it is labelled "General tip").

## 3. Verified behaviour (no finding)

* **Inputs**: zero-byte, text-as-.jpg, PDF-as-.jpg, truncated JPEG, header-only JPEG, randomly corrupted JPEG →
  typed `InputError`s (`no_image_data`, `unsupported_format`, `corrupted`), never a crash or a score; 1 px and
  40 px images → `too_small`; 900 MP PNG bomb → `too_large` in 0 s; 20000×20 → `too_small`; PNG named .jpg, CMYK,
  16-bit grey/RGB PNG & TIFF, palette, bilevel, grey, HEIC, WebP, animated GIF (first frame, documented), half-
  and fully transparent PNG, EXIF orientation 8 and an invalid orientation value (99) all decode; rotated-pixel and
  EXIF-rotated photos give the same score (4.1–4.2) as the original.
* **Non-faces**: noise, solid colours, black/white, text page, fully transparent PNG, heavy noise, 70 % occlusion →
  `insufficient`, no score, no recommendations, no guidance. Pencil sketch, cartoonised face, colour negative,
  half-face crops, mask over the lower face → `qualitative_only` (quality `insufficient`).
* **Sex presentation** is never inferred: `unspecified` withholds with an explicit reason; adiposity has no weight
  in any shipped model (science review F1 resolved).
* **Determinism**: the same file analysed twice gives identical numbers (only timings differ).
* **Mirror consistency**: original vs mirrored — signed asymmetry measures flip sign with the same magnitude
  (nasal deviation −1.82° / +1.75°), all others median |Δ| = 0.06 SD; appearance score Δ mean +0.04, SD 0.14 (34 faces).
  JPEG q85 recompression: Δ SD 0.12.
* **Privacy**: GPS, artist, serial number never copied (only `has_gps`); strict export (photos/EXIF/landmarks/names
  off) contains no images (PDF: 0 image XObjects), no make/model/software, no file names, no file hash, no paths;
  default export embeds photos re-encoded without EXIF; PDF metadata carries no user data; app export defaults are
  photos off / EXIF off. No embeddings in result.json or the npz. Nothing written outside the output folder except
  matplotlib's font cache in `~/.cache/matplotlib`; no temp files left in `TMPDIR`. URL inputs, HLS playlists and
  ffconcat files disguised as videos do not cause any fetch (ffmpeg refuses "non standard extension"/"unsafe file
  name").
* **Claims**: warp detection reports `"warp": "not_implemented"` (no warp claims); all 23 mm measurements are
  `not_measurable`; percentiles are per named panel and capped ("top ~2 %"); numeric distance only with trusted
  EXIF in guidance; recommendations contain no automatic procedure/drug advice (procedure cards fire only on
  explicit user request; one beard rule mentions "minoxidil … discuss with a doctor").
* **Videos**: truncated, corrupted, zero-byte and fake .mov → typed errors; no-face video → `insufficient`;
  30-minute video analysed in 26 s (screening, not full decode).
* **JSON-RPC**: parse errors, invalid requests, unknown methods, wrong param types, batches, notifications, NaN
  literals, cancel of unknown ids all answered correctly; ping is answered while a job runs.
* **Swift**: score shown only via `OverallScore.display` (withheld when `withheld_reason` is set or score is null);
  "Estimated position relative to <panel>" framing and tier probabilities always shown (D-011); attestation sheet
  once per session before Analyze / Photo Lab / labs (D-014); deletion restricted to the library folder; no
  URLSession/telemetry code (DOI links only open in the browser on click).

## 4. Follow-up of earlier reviews

| review finding | status now |
|---|---|
| wave1 F-01 tier display incompatible with accuracy | addressed (most-likely tier + probability + plausible range; probabilities always shown) |
| wave1 F-02 percentiles beyond panel resolution | addressed (named panels, capped at ~2 %) |
| wave1 F-03 looksmax band edges | addressed (own integer-rounding bins, D-012) |
| wave1 F-23 Chad/Stacy/Becky flagged `offensive: false` | **not fixed** (B-08) |
| wave1 F-09 / D-013 iris scale, mm values | measurements addressed; mesh units still mm (B-09) |
| wave1 F-14 privacy defaults | exports default to no photos/EXIF in the app; originals still kept by default (B-11) |
| wave1 F-17 score opt-in | not adopted, overridden by D-011 (explicit user requirement) — recorded, not a finding |
| science F1 adiposity scored | fixed (no adiposity term in any shipped model; D-015) |
| PROJECT_STATE TODO "load_image should refuse simulations" | done for PNG/metadata; re-encoded copies still accepted (B-03) |
| PROJECT_STATE TODO "warp detector redesign-or-disable" | disabled, honestly reported as `not_implemented` |

## 5. Fix log (engine)

| id | files |
|---|---|
| A-01, A-02, A-03, A-08, A-10 (RPC mapping) | `engine/aesthetica/server.py` |
| A-04 | `engine/aesthetica/simulate/context.py`, `engine/aesthetica/simulate/dispatch.py` |
| A-05 | `engine/aesthetica/report/__init__.py` |
| A-06, A-07 | `engine/aesthetica/aesthetics/assess.py` (`eligibility`; config keys `withholding.required_usable_regions`, `withholding.ambiguous_subject_rel_area` with code defaults — the registry YAML was not edited) |
| A-09 | `engine/aesthetica/recommend/observe.py`, `engine/aesthetica/recommend/text.py` |
| A-10, A-13 | `engine/aesthetica/pipeline.py` (`OptionError`, `_validate_options`, `_check_output_dir`) |
| A-11 | new `engine/aesthetica/offline.py`; `engine/aesthetica/cli.py` |
| A-12 | `engine/aesthetica/io/image.py` |
| tests | new `engine/tests/test_adversarial.py` (35 tests); `engine/tests/test_server.py` accepts −32602 for `export {}` |

Full engine suite after the fixes: see §6.

## 6. Test results

`cd engine && ../.venv/bin/python -m pytest -q`: before the audit 458 passed / 2 skipped; at the end of the audit
(tree including other teams' concurrent additions) **618 passed, 4 skipped, 0 failed**. `tests/test_adversarial.py`:
35 tests (A-11 tests start `python -m aesthetica selftest` twice, ~25 s). An intermediate run failed only
`test_report_knowledge.py::test_committed_knowledge_is_up_to_date` because other teams had changed registries
before `knowledge/` was rebuilt; it passed in the final run.

## 7. Limitations of this audit

* No macOS: A-11 must be re-verified on the Mac (the mitigation relies on MediaPipe honouring proxy variables there
  too); the Swift findings come from reading code, not running it.
* Adversarial faces are synthetic (GAN / text-to-image); score-sensitivity numbers are for those faces and the
  female reference. Identity-separability numbers come from cached London/3DSK embeddings (studio photos), which
  overstate separability for everyday photos.
* Other teams were changing engine code during the audit (e.g. `measurements[].geometry`, `assess.py`); the final
  suite run in §6 is on the tree as it was at the end of the audit.
