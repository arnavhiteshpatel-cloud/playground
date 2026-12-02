# Aesthetica - Independent Validation Plan (Team 16)

Status: v1, 2026-12-02. Owner: Team 16 (independent validation). Harness: `validation/harness/` (see its README).
Baseline results: `validation/results/baseline_mediapipe.{md,json}`, plots in `validation/results/plots/`.

## 0. Purpose and independence rules
The engine makes accuracy claims: landmark accuracy, pose/perspective/distance correction, robustness to lighting,
expression, occlusion and image degradation, calibrated uncertainty, useful retake guidance, and multi-photo fusion.
This plan tries to **disprove** those claims with data the engine teams did not tune on.

* Team 16 does not implement engine corrections; engine teams do not see or tune on held-out data.
* Every experiment is defined in YAML (`validation/experiments/`) *before* the engine is evaluated on it.
* A correction ships enabled (`NormalizedFace.validated = True`, `QualityIssue.correction.validated = True`) only if
  it passes the acceptance rules of section 6 **on the held-out split**.
* Results are reported as computed, including failures; numbers are never edited by hand.

## 1. Data splits
| | DEVELOPMENT (`dev`) - engine teams may use | HELD-OUT (`heldout`) - Team 16 only |
|---|---|---|
| synthetic identities | `base`, `id01` (jaw +8 %), `id02` (midface +6 %, forehead -5 %), `id03` (nose projection +18 %, chin +3 mm) | `id04`..`id08` (combinations of face width, jaw width, lower-face, midface, forehead, nose, chin changes; `experiments/identities.yaml`) |
| pose values | yaw -60..60 step 10, pitch/roll -30..30 step 10, camera height -25..15 | interleaved values (yaw +-5, 15, ..., 55; pitch/roll +-5, 15, 25; camera height +-10, +-20) |
| distance / focal | dolly 0.25..3 m (9 values), fixed 26 mm (10), fixed 77 mm (6), focal 13..135 mm | different distances (0.28, 0.35, ..., 2.5 m) and focals (16, 28, 40, 60, 77, 120 mm) |
| lighting | presets & directions listed in `lighting.yaml` (dev) | other directions, `low_key`, mixed cool-key/warm-ambient |
| degradations | listed conditions, seed base 1000 | different parameter values (e.g. JPEG q 90/50/20/10, IOD 150/70/38/28/20 px), other occluder placements, seed base 9000 |
| scenarios | 25 jittered samples per identity-set | 24 independently drawn samples |

v2 addition: `heldout_v2` (200 fresh random views of id04-id08, `experiments/fresh_v2.yaml`) because engine calibration
constants were later set from v1 held-out statistics; calibration claims are re-tested only on data generated after a
calibration is frozen.

Sizes (generated 2026-12-02): dev 980 items (472 unique renders), held-out 865 items (505 unique renders); ~0.9 GB
total on disk (renders + degraded images + GT + canonical GT renders). The read API refuses the held-out split unless
`AESTHETICA_VALIDATION_TEAM=1`. Caveat: held-out identities are deformations of the same scan and texture as dev, so
"held-out" means novel geometry and conditions, not a novel person (section 9).

## 2. Ground truth sources
1. **Synthetic harness (exact geometry).** Rendered head scan with exported intrinsics/extrinsics/head transform
   (verified: rasterised surface re-projects onto its pixel centre within 0.042 px; silhouette IoU >= 0.9988).
   GT landmarks = MediaPipe's own frontal near-orthographic placement back-projected onto the mesh (definition
   scatter: median 0.51 mm, p90 0.90 mm on the 367-landmark stable core of the base scan). GT measurements = the
   same formulas applied to the GT frontal-orthographic landmarks (head-frame x/y) or, for 3D measurements, to the
   head-frame 3D landmarks. GT pose, distance, focal length, perspective strength (depth/distance), visibility
   (ray cast; 3-level class), occluder masks and degradation parameters are known exactly.
   Two GT layers are stored for every deformed identity: **MediaPipe-semantic GT** (`uv`, the identity's own
   canonical MediaPipe placement; used for landmark robustness) and **deformation-true GT** (`uv_transported`, the
   base GT surface points carried by the known deformation; used for measurement discriminability). They differ by a
   median 0.16-0.49 mm on the stable core, but strongly for face-oval landmarks: for id01 (jaw +8 %) the bigonial
   width changes +7.8 % in the deformation-true GT but only +1.8 % in MediaPipe's canonical placement.
   *Can validate*: geometry corrections, pose/distance/focal estimation, landmark robustness and consistency, quality
   detectors for the simulated degradations, uncertainty calibration under these conditions, guidance loop, fusion.
   *Cannot validate*: anything about open eyes (eye opening, iris size, iris-based distance - the scan's eyes are
   closed), expressions/smile, hair/hairline, beard, skin tone, age, sex, real camera pipelines (HDR, beautification,
   lens distortion), anatomical truth of MediaPipe's landmark semantics.
2. **Real photos with internal consistency (no absolute GT).** Face Research Lab London Set (CC BY 4.0,
   `data/face_research_lab_london`): 102 adults x {neutral, smiling} x {front, left/right 3/4, left/right profile};
   neutral-front images carry 189-point WebMorph templates (manual landmarks). Use for: (a) landmark accuracy on
   real photos vs manual templates (after a documented template-to-MediaPipe point mapping, restricted to points with
   unambiguous correspondence); (b) cross-view consistency - the same person's corrected measurements from front vs
   3/4 views must agree within the reported intervals; (c) expression robustness - neutral vs smiling front for
   expression-invariant measurements, and correct gating of expression-sensitive ones. 3DSK set (CC BY 4.0,
   provenance caveat in `registry/datasets.yaml`) for additional real-photo checks. Licence status per T15 registry.
3. **Repeat-capture protocol (user/beta testers, optional).** 5 captures of the same person in one session under the
   capture assistant (and 5 deliberately poor captures) - repeatability (SD, ICC) of every scored measurement.

## 3. Metrics
**Landmarks.** NME = mean 2D error / scale x 100, scale = frontal-equivalent outer-canthal distance in px
(f |P33-P263| / depth; pose-independent, needs no open eyes). Reported on (i) the *stable core visible* set,
(ii) all clearly visible, (iii) face-oval visible (view-dependent semantics; reported separately), (iv) self-occluded
(hallucinated), (v) synthetic-occluder-covered, (vi) out-of-frame; plus per region. Detection rate, localisation rate
(median core error < 25 % of scale), multi-face false positives.

**Pose / camera.** Absolute error of yaw/pitch/roll vs `pose_rel_deg` (pitch evaluated relative to the frontal
render because absolute pitch zero is the scan's native orientation); focal length (f35) error vs effective f35
of the delivered image (including the crop-equivalence items where EXIF is wrong); distance error (%) vs
`distances.camera_to_nose_tip_m`; perspective-strength (depth/distance) rank correlation and relative error;
view-class confusion matrix.

**Measurements.** For each scored measurement and harness ratio: signed bias and absolute error (% of GT value) vs the
GT frontal-orthographic value of that identity; median, p90, max; by experiment and condition. Repeatability: SD over
jittered scenario samples and over the 4 (dev) / 5 (held-out) identities' frontal renders after subtracting GT.
**Discriminability**: the true between-identity differences are known (e.g. id01 jaw width +8 %); report the
measured difference, its error, and the effect size (true difference / measurement SD). A measurement whose
repeatability SD exceeds half of a typical between-person SD must not be scored.

**Uncertainty calibration.** For every reported interval (measurement `ci95`, landmark SD, pose SD, distance lo/hi,
assessment interval): empirical coverage = fraction of items whose GT lies inside; z-score distribution
(error / predicted SD); sharpness (median interval width); error-vs-confidence: Spearman correlation between
predicted SD and absolute error, risk-coverage curve (sort by predicted confidence, cumulative error) and AURC;
reliability-label check (`high`/`moderate`/`low`: p90 error per label must be monotone and `high` within its
declared tolerance). Calibration is computed per experiment family and pooled; under-coverage in any family with
n >= 20 is a failure even if pooled coverage passes.

**Quality detectors.** For each `QualityIssue` type with a simulated counterpart (pose, close distance, wide focal,
blur, motion blur, noise, JPEG, low resolution, exposure, white balance, harsh/side light, occlusion by hand/hair/
glasses, partial face/crop, mirror, small face): precision, recall and false-positive rate vs the known
condition parameter, threshold curves, and whether `affected_measurements` matches the measurements that actually
degraded (measured error increase > 2x the clean-condition error).

## 4. Experiments (YAML in `validation/experiments/`)
| family | file / name | what is varied | primary questions |
|---|---|---|---|
| pose | `pose.yaml`: yaw_sweep, pitch_sweep, roll_sweep, camera_height | head yaw +-60, pitch/roll +-30, camera orbit -25..+20 | landmark error, pose estimation, ratio drift raw vs corrected, gating thresholds for view classes |
| perspective | `distance_focal.yaml`: distance_dolly | 0.25-3 m at constant face size (dolly zoom) | isolates perspective distortion; correction must remove drift without needing face-size cues |
| perspective | distance_fixed_26mm / 77mm | distance at fixed focal (face size changes) | realistic phone behaviour; detection of small faces |
| focal | focal_sweep, crop_equivalence | f35 13-135 mm at 1 m; 26 mm crop == 52 mm render with wrong EXIF | focal-length handling, EXIF mismatch robustness (pixel-identical images must give identical results) |
| lighting | `lighting.yaml` | key azimuth/elevation, hardness presets, colour temperature (fixed 6504 K WB) | landmark & measurement robustness, lighting quality flags |
| resolution | `degradations.yaml`: resolution | outer-canthal distance 200 -> 16 px, upsampled-back variants | minimum usable resolution per measurement |
| compression | compression | JPEG q95..8, WebP, social-media / messenger / screenshot chains | robustness, compression flags |
| blur / noise / exposure / colour | blur, noise_exposure_colour | Gaussian, motion, defocus; noise; EV; gamma; contrast; WB; low light | robustness, blur/noise/exposure flags |
| occlusion | occlusion | hair cap with fringe, hand (jaw/mouth/cheek/chin), glasses, sunglasses, crops, backgrounds | occlusion detection, per-region reliability, `not_measurable` instead of wrong values |
| scenarios | `scenarios.yaml` | arm's-length selfie (26 mm @ 0.30-0.42 m, camera below), mirror selfie (flipped, 1.0-1.6 m), rear camera far (1.8-3 m), portrait tele (77 mm), laptop webcam | end-to-end accuracy & calibration in realistic captures |
| identity | identities.yaml | 9 geometries with known deformation | discriminability, no "regression to the base face" |

Each item carries exact GT; the manifest records all parameters, so any metric can be stratified by any parameter.

## 5. Specific tests by claim
**5.1 Landmark accuracy.** Engine `detect_faces` (incl. TTA) vs raw MediaPipe baseline on every family. Claims about
TTA SD must pass calibration (section 3). Contour landmarks are reported but not used for acceptance (definition).
**5.2 Pose/perspective correction (`normalize_face`).** Compare `landmarks_frontal` (Procrustes-aligned to the GT
frontal-orthographic landmarks; `evaluate.py`) and measurement values against raw 2D. Must work across yaw sweeps and
the dolly series. The crop-equivalence pair must produce identical output (|difference| < 0.5 % for all measurements)
when the effective focal is used; with the wrong EXIF claim the engine must either detect the inconsistency or widen
its interval enough to cover the truth.
**5.3 Distance / focal estimation.** On fixed-focal series with EXIF available and with EXIF stripped (prior only).
Iris-based distance cannot be validated synthetically (closed eyes) - it needs the real-photo protocol and must be
marked unvalidated until then.
**5.4 Lighting / expression / occlusion robustness.** Lighting and occlusion: synthetic families. Expression: real
London neutral vs smiling pairs only (no synthetic expression). Required behaviour under occlusion: affected
measurements become `not_measurable` or get wider intervals that still cover the truth; unaffected regions must not
degrade.
**5.5 Uncertainty calibration.** Section 3; every interval-producing component.
**5.6 Retake-guidance validation loop.** For each item where the engine issues `guidance` with a `measured_adjustment`
(e.g. "hold the phone further away", "turn your head 10 deg to your right", "lower the camera", "face the light"),
Team 16 maps the instruction to a parameter change of the generating view (distance, yaw, camera pitch, light
direction; mapping table versioned in the harness), re-renders, re-analyses and records: (a) did the targeted issue
disappear, (b) did the error of `affected_measurements` decrease, (c) iterations to convergence (target <= 2),
(d) harmful guidance rate (error increased or a new major issue appeared). Guidance that cannot be mapped to a
parameter is reported as untestable. Also tested: no guidance on already-good captures (false-alarm rate).
**5.7 Multi-photo / video fusion.** Sets of 3-8 items of the same identity drawn from different families (e.g. frontal
+ yaw 20 + selfie + one degraded). Metrics: fused error vs best single input and vs median of inputs; coverage of
the fused interval (must not over-shrink with correlated inputs - e.g. the same identity rendered twice at the same
pose must not halve the interval); robustness to one outlier input (a heavily occluded/blurred frame; a different
identity "intruder" photo must be detected as a different person or excluded). Video: sequences rendered along
yaw/pitch trajectories (e.g. -30..30 deg yaw at 30 fps-equivalent steps) with motion blur and compression; frame
selection must prefer frontal sharp frames; fused result must beat single-frame median.

## 6. Acceptance criteria
A correction, quality gate or fusion method is **enabled** only if, on the HELD-OUT split, for every experiment family
it is applied to:
1. **Median absolute error decreases** vs raw (relative reduction >= 10 % for families where raw median error exceeds
   the frontal repeatability floor; otherwise must not increase by more than 0.25 percentage points);
2. **Tail not worse**: p90 absolute error <= 1.05 x raw p90, and maximum error not more than 1.5 x raw maximum;
3. **Significance**: paired Wilcoxon signed-rank p < 0.05 over items (pairs = same item raw vs corrected);
4. **No stratum regression**: in no single condition with n >= 4 does the median error increase by > 20 % (e.g. a
   perspective correction that fixes 0.3 m selfies but damages 3 m portraits is rejected or must be gated);
5. **Calibration** of the intervals it outputs: pooled 95 %-interval coverage within [0.90, 0.98] and >= 0.85 in every
   family with n >= 20; Spearman(predicted SD, |error|) > 0.3;
6. **Graceful failure**: when the input is outside the validated domain (e.g. |yaw| > validated limit, face fraction of
   frame below the detector limit), the output is `not_measurable`/withheld rather than a confident wrong value.
`evaluate.py --baseline` implements 1-3 (median decrease, p90 <= 1.05 x raw, Wilcoxon p < 0.05) per experiment and
ratio; 4-6 are computed by Team 16 from the same per-item rows. Proposed targets (to be confirmed once the engine
exists, then frozen before the held-out run): yaw MAE <= 3 deg for |yaw| <= 30 deg; distance error <= 15 % with EXIF;
quality-flag recall >= 0.95 at the documented severity thresholds with FPR <= 0.05 on clean frontal renders;
crop-equivalence differences < 0.5 %; small-face detection >= 0.95 on `scenario_rear_far`.

## 7. Raw baseline (computed 2026-12-02; full tables in results/baseline_mediapipe.md)
Source of truth: `validation/results/baseline_mediapipe.{md,json}` (generated by `scripts/baseline_mediapipe.py`).
Headlines (medians over identities; drift = raw 2D ratio vs GT frontal-orthographic value of the same identity):
* Landmark NME (core visible, % outer-canthal distance): 0.97 at the frontal reference (50 mm @ 0.8 m), 1.55-2.39 at
  yaw +-30, 4.8-7.4 at yaw +-60 (dev); 2.4-2.6 at pitch +-30; 2.3 (dolly 0.25 m) -> 0.9 (3 m). Detection 100 % on all
  pose and dolly sweeps.
* Yaw 30 deg (dev, +-30): face width/height -11.8 / -13.6 % (vs -4.4 % at yaw 0, same distance); mid/lower-face
  +8.0 / +2.7 %; nose/mouth width -0.8 / +6.1 %; jaw/face width -2.2 / -3.5 %.
* Distance with constant face size (dolly): face width/height -11.3 % at 0.3 m vs -2.5 % at 1.5 m (exact-GT
  projection: -16.0 % vs -3.9 %); mid/lower-face +4.3 vs +1.9 %; jaw/face +2.2 vs +0.2 %.
* Pitch +30 (chin down): mid/lower-face +49 % (exact projection +31 %); pitch -30: -23 %.
* Detection fails when the face oval spans < ~0.10-0.12 of the longer image side (26 mm at >= 1.2 m, 13-18 mm at
  1 m, rear-camera-far and mirror-selfie scenarios: 0-9 % detected); an oracle face crop restores 100 % detection
  (median NME 1.45 %). Side crop keeping 60 % of the face width: 0 % detection.
* Discriminability: for the jaw/face-width ratio, raw MediaPipe on the frontal render reports 35-84 % of the true
  between-identity change (id01: +7.8 % true, +3.2 % raw; MediaPipe's canonical placement only +1.4 %).

## 8. Adversarial / out-of-domain inputs (to be added as a dedicated suite)
No face; two or more faces (composited renders, different sizes); face on a screen or print (moire, screenshot bars -
partly covered by `screenshot`); mirrored image (covered: `scenario_mirror_selfie`); EXIF orientation 90/180 deg and
missing/wrong EXIF focal (partly covered: `crop_equivalence`); extreme wide angle (13-18 mm, covered) and extreme crop
through the face (covered: `crop_*`); tiny face in a large frame (covered: rear-far - raw MediaPipe fails);
beautification/face-slimming warps (2D liquify of jaw/nose/eyes - geometry changed without a 3D cause; the engine must
not report the warped proportions with high confidence and should flag manipulation when detectable); heavy filters
(HDR tone mapping, skin smoothing, AI upscaling of a 16 px-IOD face); contour make-up / strong shading (texture-only
changes that must not change geometric measurements - render with modified albedo); coloured light and very low key
(covered partly); sunglasses, masks, hands (covered partly); statues/drawings/cartoons/AI-generated faces (should be
handled as non-photographic or flagged); children (out of scope - must be refused, never scored); re-submission of
the same photo with tiny perturbations (outputs must be stable: |change| << interval); a photo of a photo; extreme
JPEG chains (covered); very high resolution (48 MP) inputs (performance, no crash).

## 9. Known limitations of the ground truth
1. Landmark GT is defined by MediaPipe's frontal semantics (consistency/robustness, not anatomy). Raw MediaPipe at the
   canonical view matches it by construction, so absolute landmark accuracy claims need the real-photo templates.
2. Closed eyes, closed mouth, neutral expression, bald head, single adult male scan; identities share texture and
   underlying anatomy; deformations are smooth and modest (max 3-7 mm displacement).
3. Face-oval landmarks are occluding-contour points whose 3D location changes with view; GT keeps a fixed surface
   point - their errors mix detector error and definition. Inner-lip seam and jaw-contour landmarks are
   depth-ambiguous (flagged).
4. Absolute scale (0.05 m per model unit) is approximate (outer-canthal 88.0 mm, bizygomatic 136 mm); relative
   geometry (perspective = depth/distance) is exact for the stated scale.
5. Absolute pitch zero is the scan's native orientation (MediaPipe's own transform reports ~0.1 deg at the canonical
   view); yaw zero is within ~1 deg of the facial symmetry plane.
6. Renderer: rasterised PBR, shadow maps, no subsurface scattering, no GI, no lens distortion, vignetting, rolling
   shutter, depth of field, or sensor/ISP pipeline beyond the explicit 2D degradations. Head and bust rotate rigidly.
7. Visibility near grazing angles and in sub-3 mm crevices is ambiguous (`vis_class` 1); excluded from accuracy stats.
8. The MediaPipe-semantic GT inherits MediaPipe's partial insensitivity of face-oval landmarks to true shape change;
   measurement-accuracy claims about between-person differences must use the deformation-true layer.

## 10. API note for engine teams (DEVELOPMENT split only)
```python
from validation.harness.dataset import Dataset
ds = Dataset("dev")                       # manifest: validation/out/datasets/dev/manifest.jsonl
for rec in ds.records(experiment="distance_dolly"):
    rgb = rec.image()                     # RGB uint8 as delivered (PNG/JPEG/WebP on disk: rec.image_path)
    gt = rec.gt()                         # uv (478,2), vis_class, stable_core, scale_px, p_head_m, ...
    K = rec.K                             # effective intrinsics of this image (None for mirrored images)
    meta = rec.d                          # params, view spec, ops, pose_rel_deg, distances, exif_f35_claimed
```
Pass the image path to the engine exactly as a user photo would be passed (renders carry no EXIF; the claimed
`exif_f35_claimed` can be supplied through your test hook if you want to emulate EXIF). Then write predictions as
JSONL (`item_id`, `landmarks`, `pose`, `frontal_landmarks`, `ratios`, `ratio_ci95`; see `evaluate.py`) and run
`python -m validation.harness.evaluate --split dev --pred preds.jsonl --baseline`.
To render new views for debugging use `validation.harness.render.Renderer` (never with held-out identities).
Do not read `validation/out/datasets/heldout`, `validation/renders/heldout`, or the held-out identity GT files for
tuning. Team 16 will run the engine on the held-out split and publish results with the git revision tested.
