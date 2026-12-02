# Aesthetica analysis engine — Core Engine modules

Python package `aesthetica` (run by the macOS app as a child process, JSON-RPC over stdio). This README documents the
Core Engine parts: `io/`, `detect/`, `geometry/`, `pipeline.py`, `cli.py`, `server.py`, `errors.py` (+ `jsonutil.py`).
Contracts: `docs/ARCHITECTURE.md` (§3 types, §4 result JSON, §5 RPC, §8 entry points).

```
python -m aesthetica analyze <paths...> --out DIR [--sex male|female|unspecified] [--tta K] [--max-video-frames N]
python -m aesthetica serve        # JSON-RPC 2.0, newline-delimited, stdin/stdout; logs -> stderr
python -m aesthetica selftest     # libraries, model files + SHA-256 vs registry/models.yaml, bundled-face detection
python -m pytest engine/tests/test_{io,detect,geometry,pipeline,server}.py
```

## Conventions (all modules)
* Image coordinates: **continuous** pixels of the decoded image *after* EXIF orientation — pixel (c, r) spans
  [c, c+1) x [r, r+1); this equals MediaPipe normalised coords x (W, H). x right, y down.
* Landmark z: MediaPipe relative depth scaled to the same px units as x (z_norm x crop width / crop scale);
  smaller = closer to the camera.
* Camera frame: OpenCV (x right, y down, z forward). Principal point assumed at (W/2, H/2), square pixels, no distortion.
* Head frame (mm): X = subject's left (image right when frontal), Y = down, Z = into the head. `CameraPose.R` maps
  head -> camera; frontal upright face => R = I.
* Euler angles (deg, intrinsic Y-X-Z, identical to the validation harness): **yaw +** = subject turns to their own
  left (camera sees more of the right cheek, nose moves to image right); **pitch +** = chin down; **roll +** = head
  tilts towards the subject's right shoulder = counter-clockwise in the image. Angles are relative to the camera
  axes; `pose.meta.view_yaw/view_pitch` are relative to the ray to the face (differ for off-centre faces).
* `view_class` from the off-axis angle arccos(cos view_yaw · cos view_pitch): frontal ≤ 10°, near_frontal ≤ 20°,
  oblique ≤ 60°, profile > 60° (definitional; not validated).

## io/
* `load_image(path, input_id=None)` → `ImageInput`. Formats by magic bytes (not extension): JPEG, PNG, HEIC/HEIF
  (pillow-heif), WebP, TIFF, BMP, GIF (first frame). EXIF orientation applied (`ImageOps.exif_transpose`), embedded
  ICC profiles converted to sRGB (e.g. Display P3), alpha composited on neutral grey (128) with `had_alpha` /
  `alpha_fraction_transparent` recorded, 16-bit and float images scaled to 8 bit, grayscale expanded to 3 channels
  (`grayscale: true`). Images > 50 MP are decoded at reduced scale (JPEG DCT-domain `draft()`, else INTER_AREA;
  `decode_scale` recorded — the diagonal f35 formula stays valid under resize); > 300 MP refused.
* Typed errors (`aesthetica.errors.InputError.code`): `not_found`, `unreadable`, `no_image_data` (empty file),
  `unsupported_format` (text/PDF/unknown/video given to `load_image`), `corrupted` (truncated or undecodable data of
  a recognised format), `too_small` (min side < 64 px), `too_large`, `video_decode_failed`.
* Normalised EXIF dict (keys always present, `None` if absent): `focal_mm, focal_35mm, make, model, lens_make,
  lens_model, lens_spec, software, host_computer, editing_software, beauty_app, orientation, datetime,
  datetime_digitized, offset_time, digital_zoom, exposure_time_s, f_number, iso, exposure_bias_ev, exposure_program,
  exposure_mode, metering_mode, flash_fired, white_balance, scene_capture_type, custom_rendered, subject_distance_m,
  subject_distance_range, image_unique_id, exif_pixel_width/height, focal_plane_x/y_res, focal_plane_res_unit,
  color_space, has_gps, raw` plus file traits `file_format, file_size_bytes, file_sha256, original_width/height,
  decode_scale, mode_original, bit_depth, had_alpha, grayscale, n_frames, icc_profile, color_converted_to_srgb,
  jpeg_quality_estimate (IJG-equivalent from quantisation tables), jpeg_subsampling, progressive, xmp_present,
  xmp_creator_tool, xmp_has_edit_history`. `editing_software` / `beauty_app` flag editing / face-retouching apps
  (Photoshop, Lightroom, Snapseed, ... / Facetune, Meitu, FaceApp, ...) found in Software, HostComputer.
  **Privacy:** GPS, serial numbers, owner/artist and MakerNotes are never copied (`has_gps` only).
* `load_video_frames(path, max_frames=30, strategy="uniform"|"all", max_side=1920)` → `(frames, meta)`. Metadata
  via ffprobe (fps, duration, n_frames, codec, display-matrix rotation) with OpenCV fallback. OpenCV auto-rotation is
  disabled and rotation applied explicitly (tests compare against `ffmpeg` autorotate for ±90/180°). Uniform
  sampling uses bin centres; clips longer than 4x the request are *seeked* per target instead of decoded fully;
  short clips use `grab()` and only `retrieve()` selected frames; frames downscaled to `max_side`. If OpenCV cannot
  decode, frames are extracted with the `ffmpeg` CLI (`-ss` seek, raw RGB pipe).

## detect/
* `detect_faces(img, tta=8, max_faces=5, tta_all_faces=False)` → `list[FaceObservation]`, largest first.
  1. full-image MediaPipe FaceLandmarker pass (IMAGE mode, ≤ 5 faces, blendshapes + transform; image pre-shrunk to
     ≤ 1920 px with INTER_AREA);
  2. if nothing found: coarse-to-fine tiled search (tiles 0.5 / 0.3 / 0.18 of the short side, 40 % overlap, stop at
     the first level with a hit; worst case ≈ 0.5 s on 12 MP) — finds a 150 px face in a 4032×3024 image;
  3. refinement crop per face: square, 1.7 × landmark-bbox long side, resampled to 512 px (area pre-shrink for
     big faces, so no aliasing; upsampling for small faces); exact inverse mapping to original pixels;
  4. TTA on the primary face: K−1 extra crops with scale ±10 %, rotation ±8°, translation ±6 %, crop size
     448/512/576, gamma ×0.78–1.28, gain 0.88–1.12, horizontal flip on every second pass (landmark indices permuted by
     the symmetry permutation, blendshape Left/Right swapped). Passes deviating > 8 % IOD from the consensus are
     dropped. `landmarks` = mean of kept passes, `landmark_sd` (478,2) = SD (NaN if K = 1), `landmark_samples` (K,478,3).
     Seeded from image content → deterministic. Secondary faces get K = 1 unless `tta_all_faces`.
  5. `visibility` (478,) = self-occlusion only: facing ramp of mesh vertex normals (canonical triangulation; contour
     ramp for face-oval points) + painter's triangle-id buffer over the 898 triangles (occluders outside the vertex's
     2-ring only). On renders: frontal → no landmark < 0.5; yaw 40° → 59 % of the far-side lateral points < 0.5, near
     side 0 %. Segmentation occlusion (hair, hands, glasses) is not included.
  `FaceObservation.meta`: strategy, TTA pass parameters and deviations, blendshape SD, relative_area,
  `truncated`, `iod_px` (outer-canthal distance 33–263), full-pass landmarks.
* Symmetry permutation (`detect.topology.SYMMETRY_PERM`): from MediaPipe `canonical_face_model.obj` (fetched from the
  mediapipe GitHub raw URL; embedded in `detect/_canonical_mesh.py`, Apache-2.0): nearest neighbour of the x-mirrored
  vertex — the mesh is exactly symmetric (max residual 0.0 cm, 28 midline fixed points, min gap to second candidate
  0.117 cm, all 898 triangles map to triangles); iris 468↔473, 469↔476, 470↔475, 471↔474, 472↔477 (contours are
  ordered +x, up, −x, down for both eyes). Verified: involution (asserted at import) and empirically — mirror-detect-
  unmirror agrees with direct detection to 0.9–1.9 % IOD on 4 faces vs 60 % with the identity mapping.
  MediaPipe shows a systematic handedness bias: unflipped minus flip-consistent x ≈ +1.2–3.5 px at ~350 px IOD (6 faces);
  flip-TTA averages it out.
* `detect.overlay.draw_overlay` (mesh, feature contours, iris circles, bbox, pose label) and `draw_normalized`.

## geometry/
* **Intrinsics** (`intrinsics.focal_prior`): discrete distribution over f35 on a 321-point log grid (10–400 mm).
  f_px = f35 · √(W²+H²) / 43.2666 (diagonal definition). EXIF f35 → log-normal, SD 3 % (rounding; diagonal vs width
  definitions differ by up to ~4 % for 4:3). Resize detected via EXIF PixelX/YDimension with equal aspect (formula on
  current size stays valid). Crop (aspect differs from EXIF dims) → f from the original diagonal, `pp_uncertain`.
  Phone photo with non-native aspect and no EXIF dims → 50/50 mixture "uncropped" / "cropped from 4:3 keeping the short
  side". DigitalZoomRatio > 1 → 50/50 mixture {f35, f35·zoom} (not standardised). FocalLength + FocalPlaneXResolution
  → sensor size → f35. No usable EXIF → **subjective** device mixture (front 25 mm/0.12 w .35, main 26/0.08 w .25,
  tele 70/0.30 w .15, ultrawide 14/0.10 w .03, dedicated 70/0.50 w .22 — weights not fitted to data), narrowed by
  lens-model strings ("front", "telephoto", ...).
* **Pose** (`pose.estimate_camera_pose(img, face, shape="canonical")`): weighted Levenberg–Marquardt PnP (init
  SQPnP) on 239 rigid landmarks (no lips/eyelids/brows/face-oval/below subnasale; weights = visibility /
  (TTA variance + (1.5 % IOD)²)). Focal search: pose fitted on every 8th grid point carrying prior mass,
  profile log-likelihood l(f) = −(n_eff/2)·log SSE(f), n_eff = 8 (residuals are dominated by correlated
  person-vs-model shape error), posterior = prior × exp(l). Pose SD = Monte-Carlo over TTA samples × stratified focal
  quantiles, combined with a floor (2°, 2°, 1°) for systematic model error. `f35_source` = exif | fit (posterior
  log-SD < 0.7 × prior) | prior. Shape models: MediaPipe canonical (default) or person-specific (detected x,y,z aligned
  to the canonical by weighted Umeyama).
* **Distance** (`distance_m`, metres, camera centre → pronasale/landmark 4): **see "Validation v1 fixes" below**
  (numeric only with trusted EXIF; face-size prior 0.948 × canonical; iris ÷ 1.06 with a strengthened gate).
* **Perspective strength**: `depth_to_distance` = (Z_face-plane − Z_nose)/Z_nose with the face plane = mean depth of
  oval points 234/454; `nose_magnification_pct` = 100·(Z_face/Z_alar − 1), the predicted enlargement of nasal width
  (alar 129/358) relative to bizygomatic width vs an orthographic view (20 % at 0.3 m, 6.6 % at 1 m, 3.4 % at 2 m for
  the harness head; Ward 2018 reports ~30 % at 12 in for nasal/bizygomatic ratio). lo/hi from distance uncertainty.
* **Normalisation** (`normalize_face`, method `persp_backproject_v1/model`, `validated=False`): rays through the
  observed 2D landmarks, depth from the fitted model, rotate into the head frame, orthographic frontal projection;
  units mm if iris scale passed the gate else IPD-proxy units (distance between palpebral-fissure centres
  33/133 and 362/263); origin = midpoint of fissure centres. MC samples = (TTA sample, focal draw, pose refit).
  Alternatives: `depth_source="mp_affine"` (MediaPipe z mapped by per-face affine fit), `normalize_roll_2d`
  (`roll2d_v1`), `normalize_mp3d` (`mp3d_rotate_v1`, weak perspective). `meta.silhouette_ids` lists face-oval points.

## pipeline / CLI / server
* `pipeline.analyze(paths, options, progress_cb, cancel_token)`: per input io → detect → geometry → segment → quality →
  measure, then fusion → aesthetics → guidance → recommend → artefacts. Other teams' entry points are resolved at call
  time (`aesthetica.<module>.<fn>`); missing/NotImplemented → one "<stage>: module unavailable" limitation; exceptions
  → "<stage> failed for <input> (Type: msg)" limitation, traceback to stderr, analysis continues.
  Status: **insufficient** (no analysable face: no face / face < 25 px IOD / unreadable input — with per-input
  reasons, score always `null`), **qualitative_only** (assessment withheld a score), **complete**, **partial**
  (some stage unavailable/failed or some inputs unusable). A score is stripped whenever `withheld_reason` is set.
  Multiple faces: largest analysed; second face > 25 % area → limitation; > 70 % → "subject ambiguous".
  Video: each sampled frame becomes an input (`vid0_f00012`). Without a fusion module, the frontal-most / highest-
  resolution input is selected. Options: `output_dir, sex_presentation (never inferred), frameworks, user_prefs, tta
  (8), max_video_frames (8), max_faces (5), shape_model, write_artifacts, skip_scoring`.
  Output dir: `result.json` (strict JSON, NaN → null, atomic write), `artifacts/<id>_landmarks.png`,
  `artifacts/<id>_normalized.png`, `inputs/<id>_geometry.npz` (landmarks, SD, samples, visibility, R, t, f, normalised).
  Cancellation (`threading.Event` or callable) checked between stages → `CancelledError`, no result written.
  Also `quick_check(path)` (no TTA) and `photo_lab(paths)` (no scoring).
* `server.py`: JSON-RPC 2.0 newline-delimited; fd 1 is redirected to stderr at start-up, replies go to a private dup
  of stdout (native-library prints cannot corrupt the stream — tested in a subprocess). Methods: `ping`, `analyze`
  (progress notifications `{"method":"progress","params":{request_id,stage,fraction,message}}`), `cancel` (running or
  queued), `quick_check`, `photo_lab`, `shutdown`; `recompute`/`simulate`/`export` dispatch to
  `measure.recompute`/`simulate.simulate`/`report.export` when present. Errors: −32700/−32600/−32601/−32602/−32603,
  −32800 cancelled, −32001 input error (data.code), −32002 model error, −32004 not implemented. One heavy job at a time.
  `serve` warms the engine up in the background as the worker's first job (silent analysis of the bundled synthetic face; `ping` → `warmup`; `AESTHETICA_WARMUP=0` disables) and the CLI sizes BLAS/ONNX thread pools via `aesthetica/perf.py` before numpy loads (docs/PERFORMANCE.md).
* `selftest`: imports, model files + SHA-256 vs `registry/models.yaml` (all present models match), symmetry checks,
  detection/pose/pipeline on a bundled 320 px synthetic face (`detect/_selftest_image.py`, StyleGAN2, MIT-tagged).

## Measured performance (this dev container: 4 shared x86 cores, load average ≈ 3.7 during measurement)
Current end-to-end numbers, thread settings, Apple Silicon (Core ML) status and the benchmark tool: [docs/PERFORMANCE.md](../docs/PERFORMANCE.md) (`engine/tools/benchmark.py`, `aesthetica/perf.py`). The table below is the core team's original per-step measurement.

| step | time (median) |
|---|---|
| `load_image` 1024² JPEG | 24 ms |
| `detect_faces` 1024² image, K = 1 / 4 / 8 / 16 | 37 / 94 / 152 / 307 ms |
| `detect_faces` 12 MP image (face 2000 px), K = 1 / 4 / 8 / 16 | 113 / 254 / 264 / 503 ms |
| tiled fallback, no face in 12 MP | ≈ 0.5 s |
| `estimate_camera_pose` (focal search + MC) | 23 ms |
| `normalize_face` | 0.4 ms |
| full `analyze` of one 1024² photo incl. other teams' segment (≈0.9 s) + quality (≈1.4 s), K = 8 | 2.4–3.1 s |

**Default K = 8**: TTA vs harness GT (base identity, 26 renders, 26 mm, yaw 0–40°, 0.3–2 m), median landmark error
(stable-core landmarks, % of outer-canthal distance): K=1 1.68 %, K=4 1.57 %, K=8 1.53 %, K=16 1.50 % — diminishing
returns beyond 8 for 2× the cost. Typical TTA SD: median 0.70 px = 0.49 % IOD on 248 renders (face IOD 50–450 px);
1.05–1.35 px = 0.31–0.39 % IOD on 1024² GAN portraits (IOD ≈ 345 px). TTA SD (2D, 0.87 % IOD) is *smaller* than the
actual error vs GT (1.5 % IOD): it is a lower bound (does not capture model bias).

## Development evaluation on renders (engine/tools/core_geometry_eval.py)
Own camera grid rendered with the validation team's renderer, **dev identities only** (base, id01, id02, id03),
248 views: f35 24–135 mm, distance 0.3–2 m, yaw −30…40°, pitch ±15°, roll ±10°, one off-centre view. All detected.
* **Pose** (canonical shape): MAE yaw/pitch/roll 1.48/1.74/0.51° with the focal prior (no EXIF), 1.18/1.59/0.52° with
  the true focal. Yaw is under-estimated at large yaw (|yaw| 25–45°: MAE 3.7°, bias −2.9°; max error 8.0°); pitch
  bias −1.3° (canonical vs scan "level" definition). Reported SD (median 2.1/2.2/1.1°) covers 98/97/100 % of errors
  at 95 %. Person-specific shape: MAE 1.14/2.15/1.20° and focal *unidentifiable* (always pinned at the grid maximum),
  so canonical is the default.
* **Focal identifiability: weak at ≤ 0.5 m, absent beyond.** Median |log error| of the profile-likelihood minimum:
  0.13 (0.3 m), 0.18 (0.5 m), 0.32 (1 m), 0.68 (2 m; signed −0.68, i.e. biased short). The location of the minimum is
  fragile: changing only the landmark weights (visibility model) moved the 1–2 m bias from +0.24 to −0.30/−0.68.
  The posterior (n_eff = 8) is prior-dominated: median |log error| 0.04/0.05 at 0.3/0.5 m (renders used 24–50 mm,
  near the prior mode) but 0.56–0.59 at 1–2 m (50–135 mm); 95 % intervals ≈ 17–135 mm, coverage 100 %. Use EXIF.
* **Distance**: true focal as EXIF (eyes closed → model-size scale): median +7.3 %, MAE 7.5 %, 95 % coverage 100 %
  (the scan's face is ≈ 7 % smaller than the canonical model). Focal prior only: median −10.9 %, MAE 26 %,
  coverage 100 % (wide intervals).
* **Iris**: *not evaluable on the harness* (closed eyes). Forced estimate on closed lids: est/true 1.41 (CV 7.9 %) —
  meaningless as accuracy, but shows the f·HVID/d scaling is consistent across 0.3–2 m. Gate: 3/248 closed-eye renders
  passed with eyeBlink < 0.5 → threshold tightened to 0.4 + yaw-corrected aperture → 0/248 pass.
* **Ratio drift** (8 ratios of GT "stable-core" landmark pairs vs the GT orthographic frontal shape; mean |error|):
  raw 2D 4.79 % → `persp_backproject` 2.49 % (true focal) / **2.40 % (focal prior only)**. By yaw 0/20/30/40°:
  raw 3.3/3.8/6.7/11.0 % → 2.2/1.8/3.4/3.7 %. By distance 0.3/0.5/1/2 m: raw 7.2/5.8/4.0/3.5 % → 3.7/3.0/2.0/1.8 %.
  Roll-only 2D is identical to raw for ratios (ratios are rotation/scale invariant); MediaPipe-3D rotation 4.08 %;
  MediaPipe-z depth (`mp_affine`) 3.58 % (worse than model depth). No yaw/distance group got worse on average, but in
  17.5 % of (view, ratio) pairs the normalised value is > 1 point worse than raw — e.g. 85 mm at 2 m without EXIF:
  nose_w/cheek_w raw +0.7 % → −3.1 % (the focal prior assumes a closer, wider-angle camera and over-corrects). Silhouette (face-oval) ratios: 6.7 → 4.4 %, with
  a systematic over-expansion of oval widths (≈ −3 % on face_h/face_w even at 2 m / 135 mm, −5…−7 % at 0.3 m).
  The 2.4 % residual is dominated by person-vs-canonical depth mismatch at close range (δZ/D ≈ 3 % for 10 mm at 0.3 m).

## Validation v1 fixes (engine_validation_v1.md; core fix pass 2026-12-02)
All constants + provenance: `geometry/calibration.py`. DEV numbers below are core-team measurements on the validation
DEV split (952 non-mirrored detected items, ids base/id01-id03), the London **smiling** subset with subject ids <= 040
(70 front/3-4 + 70 profile images) and the 11 GAN dev faces; held-out numbers are the validation team's to re-measure.

1. **Iris scale**: MediaPipe diameter ÷ 1.06 (VAL-v1 §7d, 204 real eyes), HVID 11.7 ± 0.5 mm kept; relative SD =
   √(meas² + 4.3 %² + 2 % calibration² + gaze²) with per-eye measurement SD = max(TTA SD × 3.53, 4.4 %).
   Face-size prior for distance = 0.948 × canonical (canonical fissure spacing 63 mm ≙ IPD 66.5 mm; VAL-v1 ratio
   0.948, population IPD 63 mm), SD 6 %. `iris_scale.validated = False`.
2. **Eye-open gate** (`geometry/iris.py`): BOTH eyes must pass eyeBlink < 0.4, yaw-corrected aperture > 0.18, iris
   ≥ 12 px, eye polygon inside the image, iris centre inside the fissure, and sclera–iris contrast ≥ 8 L*
   (p75 sclera − median iris). DEV: closed-eye renders passing 41/972 (old gate) → **0/972** (incl. glasses,
   sunglasses, hard side/top light, low light, crops); open-eye faces passing **116/116** (London smiling front/3-4,
   GAN). The pipeline also disables the iris scale when the quality module reports `occlusion.glasses/sunglasses` or
   moderate+ `light.harsh_side / light.harsh / light.backlit / exposure.under*` (pose and normalisation recomputed).
3. **Distance policy**: `distance_m.est` is numeric **only with a trusted EXIF focal** (`numeric: true`,
   method `iris+exif` / `face_size+exif`). Otherwise `est = null`, 95 % bounds, `class` (close < 0.5 m /
   conversational 0.5–1.2 m / far > 1.2 m, assigned only at posterior probability ≥ 0.9, else "undetermined"),
   `interval_ratio_hi_lo`, method `*+focal_prior`. DEV with EXIF (923 trusted items): median **+2.8 %**, |err| p90
   5.0 %, 95 % coverage 1.000 (was +7 % on dev, +9.3 % held-out in VAL-v1). Without EXIF: no numeric value, bounds
   coverage 0.995 (median hi/lo 8.7); class at p ≥ 0.6 was right for only 216/357 → threshold 0.9 (16/16 right).
4. **Stale EXIF** (`geometry/intrinsics.py`): EXIF focal untrusted when the image is smaller/larger than EXIF
   PixelX/YDimension, the aspect ratio differs from them, no EXIF dims and a non-camera-native aspect (native:
   4:3, 3:2, 16:9, 1:1), screen-resolution dimensions, editing/beauty software or XMP edit history, or digital zoom.
   Then f35 is treated as a lower bound (crops only lengthen it): log-uniform [f35·r_min, f35·r_max] when the EXIF
   dims give r_max, else the device prior truncated below f35·r_min; `camera.flags` gets a QualityIssue-style
   `camera.exif_focal_untrusted` (also appended to `inputs[].quality.issues`, source `geometry.intrinsics`).
   DEV: 29 cropped items (crop_chin/forehead/tight) flagged by aspect ratio. Not detectable from metadata: a crop that
   keeps the aspect ratio when the EXIF has no pixel dimensions and no software tag (VAL-v1 crop_equivalence).
5. **Pose SD by view band** (estimated |view yaw|; factors = max(VAL-v1, DEV) z95/1.96): < 20°: ×1; 20–35°:
   yaw/pitch/roll ×1.10/1.40/1.23; 35–45°: ×2.57/1.00/2.45; ≥ 45°: ×3.33/1.00/2.45. ≥ 35°: `yaw_is_lower_bound`,
   `frontal_measurements_allowed = false` (pipeline calls `measure.compute_all` without normalised landmarks, so the
   measure module's view gate excludes frontal measures). DEV coverage (95 %) with EXIF: yaw/pitch/roll 0.995/0.958/
   0.997 overall; at true 45–55°: 1.00/1.00/0.88; at true 55–65°: 0.62/1.00/1.00 (n = 8, beyond the VAL-v1 bands).
6. **Lateral-view / mis-fit check** (`detect/lateral.py`, decision in `geometry/pose.py`): profile if (a) TTA
   re-detection < 75 % of passes, or (b) pass deviation > 0.06 IOD at |yaw| < 40°, or (c) |yaw| < 25° with image
   mirror symmetry (patch NCC about the mesh midline) < 0.20 (< 0.12 at 20–25°), or (d) estimated |view yaw| ≥ 53°.
   DEV: London smiling profiles 19/19 detections → `profile` (51 not detected at all); front/3-4 0/105 → profile;
   DEV renders (incl. hard side light, occlusions, yaw ±60) 0/952 → profile; GAN 0/11. `view_class = "profile"`,
   frontal measurements not computed, `pose.meta.lateral` lists the reasons. The profile module
   (`aesthetica.profile.analyze_profile(img, face, pose, {"tta": 3})`) is called for **every** input (profile team's
   integration note); its measurements/issues are used only when the core says lateral (or no frontal face was
   found); in the 35–53° oblique band neither frontal nor profile measurements are used (recorded with a reason).
7. **Landmark SD**: TTA SD and sample spread × per-region factor = VAL-v1 k95 (iris 2.83, eyes 3.22, brows 2.39,
   lips 2.47, nose 2.57, face_oval 3.75, other 3.84) × 4.50/3.61 (real faces vs renders). Raw values kept in
   `meta.landmark_sd_tta` / `landmark_samples_tta`; `meta.landmark_sd_inflation = {applied_to_samples: true,
   factors}` so the measure module does not inflate twice. Pose fitting and pose MC use the raw TTA values (pose SD is
   calibrated separately). DEV per-axis ±1.96 SD coverage: TTA 0.530 → inflated **0.973** (needed k95 on DEV 3.64).
8. **Normalisation envelope**: `NormalizedFace.meta.validated_envelope = {inside, reasons, exif_trusted,
   abs_yaw_deg, distance_m, interior_ratios_ok (d ≥ 0.4 m), lateral_contour_ok / width_measures_ok (d < 0.7 m), ...}`;
   `inside` requires trusted EXIF, |yaw| ≤ 35°, not lateral. `validated` stays False; `samples_inflated`,
   `scale_validated = false` exported.
9. **Simulated images** are refused by `io.load_image` (`InputError` code `simulated_image`, via
   `aesthetica.simulate.is_simulation`).

## Known issues / limitations
* Single synthetic head (closed eyes) + 3 dev deformations: pose/normalisation numbers are not population estimates.
* **Iris scale** (resolved in part by VAL-v1 §7d): MediaPipe's iris is 6.2 % larger than manual annotation (÷ 1.06
  applied) and the canonical fissure spacing (63 mm) corresponds to IPD ≈ 66.5 mm (face-size prior 0.948 applied).
  The iris metric scale is still unvalidated (`iris_scale.validated = False`; absolute-mm measures stay
  not_measurable per D-013) - no open-eye metric ground truth exists in this container.
* Focal length is not identifiable without EXIF; distance and perspective correction then carry wide intervals.
* Face-oval landmarks are silhouette points; their normalised positions are approximate (`silhouette_ids`).
* Visibility ignores segmentation occlusion (hair/hands/glasses).
* Lens distortion and principal-point offsets are not modelled (crops → `principal_point_uncertain`).
* Device focal prior weights are subjective.
* The eye-open gate thresholds come from DEV samples (116 open-eye faces, 972 closed-eye renders); spectacle and
  lighting blocking depends on the quality module's detections.
* Lateral-view thresholds come from 19 London dev profile detections (smiling, ids <= 040) and the DEV renders; they
  must be re-checked by the validation team on the remaining London profiles.
* The profile module is called for every input (≈ 2.5–3 s each, profile team's measurement) - analysis time grows.

## Files
`aesthetica/io/{__init__,image,exif,video}.py`, `aesthetica/detect/{__init__,landmarker,faces,topology,overlay,lateral,
_canonical_mesh,_selftest_image}.py`, `aesthetica/geometry/{__init__,intrinsics,shape,pose,iris,normalize,
calibration}.py`,
`aesthetica/{pipeline,cli,server,__main__,errors,jsonutil}.py`, `tests/test_{io,detect,geometry,pipeline,server}.py`,
`tools/core_geometry_eval.py`, `REQUIREMENTS_core.txt`. Dev images: `data/dev_faces/` (synthetic, see SOURCES.md).
