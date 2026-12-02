# Photographic robustness: how Aesthetica handles imperfect photos

This is the consolidated specification **as implemented** in engine 0.1.0. It brings together the photography
team's design (`research/photography/ROBUSTNESS_SPEC_DRAFT.md`, "the spec"), the code
(`engine/aesthetica/{io,detect,geometry,quality,segment,measure,fusion,video,reconstruct,guidance}`), and the
independent validation that decided what is switched on (decision D-009). Every number names its source. Numbers
marked **dev** were measured by the engine teams on development data. Numbers marked **held-out** were measured by
the independent validation team on data the engine teams did not tune on.

There were three validation rounds, each on fresh held-out data: **VAL-v1** (`validation/results/engine_validation_v1.md`)
decided the first ENABLE/LIMIT/DISABLE verdicts; **v2** (`engine_validation_v2.md`, adopted as D-018) re-checked the
fixes and measured the landmark "gain"; **v3** (`engine_validation_v3.md`, 2026-12-02, final) gave the final
verdicts. Where a later round re-measured something, its number is given next to the earlier one. Section 10
summarises v2 and v3; [AUDIT.md](AUDIT.md) puts them next to the adversarial audits and reviews.

---

## 1. Principles

1. **Measure the photo first, then the face.** Every input gets a camera model, a head pose, a quality report and
   per-region reliability before any measurement is made.
2. **A correction must earn its place.** A geometric correction changes a reported value only in conditions where
   held-out validation showed that it reduces error (VALIDATION_PLAN §6 decision rule). Elsewhere the raw value is
   reported. Corrected values are labelled `corrected`, raw ones `measured`.
3. **Uncertainty over thresholds.** Where possible, a problem widens the interval or lowers the reliability label
   rather than silently switching a measurement off. Hard exclusions are reserved for conditions where a value
   would be meaningless (for example a frontal measurement on a turned head).
4. **Never invent.** A missing or unusable measurement is `not_measurable` with reasons. Nothing is filled in from
   a prior or treated as unfavourable.
5. **Suspicions stay suspicions.** Detectors declare their class: `measured`, `reliable_detection` or `suspected`
   (indicator only, shown as "Possible: …"). Suspected findings never change numbers by themselves.
6. **Coordinates only, never pixels.** Corrections act on landmark coordinates. No generative "undistortion",
   relighting or beauty-filter "undo" is ever used for measurement (spec b.2, C14/C15). Simulated images are refused
   as analysis input (`InputError` code `simulated_image`), also as JPEG, resized or screenshot copies (visible-badge
   detection and a perceptual-hash registry, `simulate/fingerprint.py`; research/simulation/BENCHMARK.md §13: 151/151
   such copies refused, 0 of 1,359 real photos). A crop that removes the badge can still pass for subtle edits.

## 2. Where each piece lives

| Stage | Module | Output in `result.json` |
|---|---|---|
| Decode, EXIF, orientation, colour | `io/` | `inputs[].exif`, size |
| Face detection, landmarks with test-time augmentation (TTA), self-occlusion visibility, lateral-view check | `detect/` | `inputs[].landmarks`, `landmark_sd`, `visibility`, `detection` |
| Camera intrinsics, pose, distance, perspective strength, iris gate, normalisation | `geometry/` (constants in `geometry/calibration.py`) | `inputs[].pose`, `inputs[].camera` |
| Segmentation (hair, skin, clothes, regions) | `segment/` | used internally |
| Quality detectors, region reliability, expression, eye state | `quality/` (thresholds in `quality/thresholds.yaml`) | `inputs[].quality`, `region_reliability`, `expression` |
| Measurement frame choice, gating, uncertainty, attenuation flags | `measure/` + `registry/measurements.yaml` | `measurements[]` (`attenuated`, `attenuation`) |
| Lateral (profile) silhouette analysis and plausibility gate | `profile/` | profile measurements, `inputs[].profile` |
| Same-subject check across inputs | `fusion/identity.py` | `same_subject_check`, `separate_analyses`, `inputs[].identity_check` |
| Multi-input fusion | `fusion/` | `measurements[].per_input`, `fusion` |
| Video screening, frame selection, within-video identity | `video/` | `videos[]` (incl. `identity`), `inputs[].video.selection` |
| Input-quality term and score withholding | `aesthetics/quality_term.py`, `aesthetics/assess.py` | `assessment.overall.uncertainty.components_sd.input_quality`, `withheld_reason` |
| Multi-view 3D | `reconstruct/` | `reconstruction` |
| Retake guidance | `guidance/` | `guidance[]` |

---

## 3. Detection: what the engine notices about a photo

### 3.1 Camera geometry (`geometry/`, engine README "Validation v1 fixes")

| Quantity | Method | Status / accuracy |
|---|---|---|
| **Focal length** | EXIF 35 mm equivalent (log-normal, SD 3 %) when **trusted**. Otherwise a *subjective* mixture of phone cameras (front 25 mm, main 26 mm, tele 70 mm, ultra-wide 14 mm, dedicated 70 mm; weights not fitted), narrowed by lens-model strings. | Without EXIF the focal length is **not identifiable** beyond ~0.5 m (dev renders). Held-out median absolute log error without EXIF 0.53 (VAL-v1 §4). |
| **Trusted EXIF** | EXIF focal is *untrusted* when: the image size differs from the EXIF pixel dimensions, the aspect ratio differs, there are no EXIF dimensions and the aspect is not camera-native (4:3, 3:2, 16:9, 1:1), the size looks like a screen, editing/beauty software or an XMP edit history is present, or digital zoom was used. An untrusted focal is treated as a lower bound and raises `camera.exif_focal_untrusted`. | Fix for VAL-v1 failure "crop with stale EXIF". dev: 29 cropped items flagged by aspect ratio. **Not detectable:** a crop that keeps the aspect ratio when the EXIF has no pixel dimensions and no software tag. |
| **Head pose** | Weighted Levenberg–Marquardt PnP on 239 rigid landmarks against the MediaPipe canonical face, with a search over focal lengths. SD from Monte Carlo over TTA samples and focal quantiles, with a floor of (2°, 2°, 1°), inflated by view band: < 20° ×1; 20–35° yaw/pitch/roll ×1.10/1.40/1.23; 35–45° ×2.57/1.00/2.45; ≥ 45° ×3.33/1.00/2.45. From 35° on, yaw is reported as a lower bound. | held-out VAL-v1 with EXIF: yaw MAE 0.66° (abs yaw ≤ 15°), 1.89° (25–35°); at 45–55° MAE 7.57°, under-estimated by up to ~10°, hence the inflation and lower-bound flag. **held-out v3** with EXIF: yaw MAE 0.80° (0–15°), 1.72° (15–30°), 2.32° (30–35°), 4.58° (35–53°); 95 % coverage ≥ 0.93 except yaw at 30–35° (0.86), pitch at 35–53° (0.86) and roll at 35–53° (0.72): **LIMIT**. |
| **View class** | Off-axis angle: frontal ≤ 10°, near-frontal ≤ 20°, oblique ≤ 60°, profile > 60° | Definitional thresholds, not validated |
| **Lateral (profile) check** | "Profile" if fewer than 75 % of TTA passes re-detect the face, or the passes deviate > 0.06 IOD at abs yaw < 40°, or the mirror symmetry is < 0.20 at abs yaw < 25° (< 0.12 at 20–25°), or the estimated abs view yaw is ≥ 53°. Also a plausibility check: the mesh must cover ≥ 50 % of the visible face skin. | Fix for VAL-v1 "profile false positives" (189/408 London profiles returned a face, 82 classed frontal). dev: 19/19 London profile detections → profile; 0/105 front/¾ and 0/952 renders mis-classed. held-out v2: 0/103 London profiles gave frontal-landmark measurements; v3: 0/9, profile module used 9/9 (**ENABLE**). |
| **Camera distance** | Iris diameter (MediaPipe ÷ 1.06, HVID 11.7 ± 0.5 mm) or face-size prior (0.948 × canonical), with the focal length. **Numeric only with trusted EXIF.** Otherwise only 95 % bounds and a class (close < 0.5 m / conversational 0.5–1.2 m / far > 1.2 m), assigned only at posterior probability ≥ 0.9, else "undetermined". | held-out VAL-v1 (before the fix): with EXIF median +9.3 %, without EXIF −38.5 %. dev after the fix (923 trusted-EXIF items): median +2.8 %, abs error p90 5.0 %, 95 % coverage 1.000. **held-out v3**: with EXIF median error 0.7 %, p90 5.9 %, coverage 1.00; without EXIF no number is given and the bounds cover the truth in 95 % (**ENABLE**). |
| **Perspective strength** | `nose_magnification_pct` = predicted enlargement of nasal width relative to face width vs an orthographic view | Model values for the harness head: 20 % at 0.3 m, 6.6 % at 1 m, 3.4 % at 2 m. |
| **Eye-open gate (iris)** | Both eyes: eyeBlink < 0.4, aperture > 0.18 (yaw-corrected), iris ≥ 12 px, inside the image and the fissure, sclera–iris contrast ≥ 8 L*. Also blocked by detected glasses/sunglasses and by moderate+ harsh, side, back or under-exposed light. | VAL-v1: the old gate let 21 held-out closed-eye renders through. dev after the fix: 0/972 closed-eye renders pass; 116/116 open-eye faces pass. held-out v2 and v3: 0 closed-eye renders used for the iris scale. The iris scale itself is too uncertain for an individual (v2: ~5.5 % SD), so **absolute mm measurements stay disabled** (D-013, D-018). |

### 3.2 Image-quality detectors (`quality/`; details and all numbers in `engine/aesthetica/quality/README.md`)

Most calibration below is on **synthetic** images (renders of one head scan, generator faces). Real-photo false
positive rates were measured on the London and 3DSK studio sets, partly in-sample. None of it is a validation on
real phone photos.

| Detector → issue types | Method | Class | Measured performance |
|---|---|---|---|
| resolution → `resolution.low`, `integrity.landmark_precision` | Iris/canthal pixel distances; a calibrated landmark-precision table | measured | Extra landmark scatter vs full resolution: 0.40–0.65 % IPD at IPD ≥ 55 px; 1.39 % at 30 px; 2.95 % at 16 px. All 480 degraded images detected. |
| sharpness → `integrity.blur`, `integrity.motion_blur` | Directional re-blur edge width at a normalised scale | measured | Spearman 1.00 with applied blur (15 sources × 9 levels). Motion flagged 70 % at 5 px, 92 % at 8 px, 0/160 controls. |
| noise → `integrity.noise` | Weak-texture-patch PCA noise estimate | measured | Median relative error −0.4 to −4.5 %. |
| compression → `integrity.compression`, `recompression`, `screenshot`, `upscaling` | JPEG quantisation tables, 8×8 blockiness, periodicity | measured / suspected | Blockiness detected 100 % for q ≤ 95 on smooth renders. Upscaling true-positive rate 0.52 (2× upscales not detected), 0/45 false positives. |
| exposure → `exposure.over/under`, `light.backlit` | Skin clipping, luminance quantiles, sclera-based backlight probe | measured | Over-exposure flagged 0.60/0.87/1.00 at +0.5/+1/+2 stops. Backlit renders 5/6; London neutral backlight false positives 0 after recalibration. |
| lighting → `light.harsh_side`, `light.harsh`, `light.overhead`, `light.from_below`, `light.colour_cast`, `light.specular` | Lambertian fit of light direction on mesh normals; asymmetry in stops; sclera chromaticity | measured / suspected | Direction error median 12.4°, p90 19.1° (97 harness views). Elevation compressed (slope 0.64). Side light flagged for every abs azimuth ≥ 30° and none ≤ 15°. Colour cast: strong tints only. |
| expression → `expression.smile`, `broad_smile`, `open_mouth`, `lips_pursed`, `eyes_closed`, `squint`, `brow_raise`, `frown`, `asymmetric`, `gaze_off`, `eye_state_uncertain` | Blendshapes plus landmark geometry; thresholds at the 99th percentile of the 3DSK neutral photos | reliable_detection / suspected | Held-out London: neutral photos 88 % neutral; smile sensitivity 72.5 %, specificity 95.1 %. |
| eye state | Landmark model + iris-vs-sclera appearance | reliable_detection / suspected | Closed eyes reported open: 0/74 plain, 7/74 behind tinted lenses. Real open eyes reported closed: 0/608 front views. |
| occlusion → `occlusion.hair`, `facial_hair`, `glasses`, `object`, `cropped`, `self`, `ears` | Two hair models must agree, segmentation 'other' class, mesh self-occlusion, image borders | reliable_detection / suspected / measured | Glasses 6/6 detected, 0/28 false positives (in-sample, 34 faces). Synthetic occluders flagged in 161/162 non-eye cases; coverage error median 0.04. held-out v3: a hard side shadow was reported as an occluding `object` (3/3 side-light loops, **LIMIT**). |
| plausibility → `face.implausible_landmarks` | Mesh coverage of the visible face skin ≥ 0.5 | measured | See 3.1. |
| integrity → `integrity.edited`, `integrity.retouch` | Editing/beauty app in metadata; skin-smoothing indicator | reliable_detection (metadata) / suspected | Smoothing: real unfiltered studio photos 0/152 London, 2/100 3DSK flagged. Shown as an **info note only**, because its sensitivity is moderate. |
| **geometric warp (liquify, face slimming)** | — | **not implemented** | Both prototypes failed (0/36 warped photos flagged, or 28/34 natural photos falsely flagged). No warp issue is ever emitted, and nothing may claim warp detection. |
| view → `pose.yaw/pitch/roll`, `camera.close_distance`, `view.profile_not_visible` | From the camera model | measured | `camera.close_distance` from 0.6 m (spec I01: retake below 0.7 m). |

**Spec items not implemented:** I26 warp detection (see above), I28 portrait-mode blur, I29 mirrored-image
detection, I30 posture, I32 makeup, I33 HDR tone mapping. (I02/I03, unknown intrinsics and off-centre faces, are
handled by the geometry module's focal prior and the "principal point uncertain" flag, not as quality issues.)

**False positives on real studio photos** (`quality/README.md` §3b; London 102+102 front photos, 3DSK 100, subsets
of ¾ and profile views). On neutral front photos: expression states 1–5 % each; ears "not visible" 27–35 % (a
heuristic, mostly true); hair over the hairline band 6–18 % (mostly real fringes). The 3DSK set's high-key colour
grading triggers `exposure.over` (68 %) and `light.colour_cast` (36 %), which are true properties of those images.

### 3.3 From issues to region reliability

Each issue assigns a penalty *p* between 0 and 1 to the facial regions it affects. A region's score is
Π(1 − *p*). Labels: **high** ≥ 0.80, **moderate** ≥ 0.60, **low** ≥ 0.30, else **unusable**. An issue's severity
(info … critical) follows from its largest penalty weighted by region importance: core regions 1.0, temples 0.4,
ears/neck 0.3, and so on. A cropped neck is therefore not reported as severely as closed eyes. The photo's overall
label (good / usable_with_limitations / limited / insufficient) comes from the core regions only; there is no
global quality score. Most penalty weights are documented as heuristic choices (tag `heuristic` in
`quality/thresholds.yaml`).

---

## 4. Normalisation and correction: what is switched on

The engine's normalisation (`geometry.normalize_face`, method `persp_backproject_v1/model`) removes perspective
and head rotation from the landmark coordinates. It casts rays through the 2D landmarks, takes depth from the fitted
face model, rotates into the head frame and projects orthographically. VAL-v1 tested it on 865 held-out synthetic
items and the London real faces. **Decision D-009 and the registry's `normalization_policy` carry the verdicts:**

| Verdict | What | Evidence (held-out, VAL-v1) |
|---|---|---|
| **ENABLE** | Small-face tiled detection | Detection 99.7 % vs 90.4 % single-pass; rear-camera-far and mirror-selfie scenarios 100 % (MediaPipe alone: 0–9 %) |
| **ENABLE** | TTA landmarks, K = 8 | Core NME 1.49 % vs 1.56 % |
| **ENABLE** | Pose for abs yaw ≤ 35° (with EXIF) | Yaw MAE 0.66–1.89°, coverage 1.00 |
| **ENABLE** | Normalisation **with trusted EXIF** of interior ratios (proportions that do not use the face outline) | For example arm's-length selfie 5.14 → 1.89 %, webcam 7.39 → 3.04 %, frontal reference 1.94 → 1.15 % median error |
| **ENABLE** | Normalisation with trusted EXIF for 23 registry measurements, inside the validated envelope | Registry `normalization_policy.mode: enable` (14) or `limit` (9), listed below |
| **LIMIT** | Pose at abs yaw 45–55° | Yaw MAE 7.57°, coverage 0.15 → SD inflated, yaw flagged as a lower bound, frontal measurements switched off from 35° |
| **LIMIT** | Distance | Numeric only with trusted EXIF (section 3.1) |
| **LIMIT** | Normalisation of outline (face-oval) widths | Only below 0.7 m with trusted EXIF (dolly < 0.4 m: 8.71 → 4.80 %; 26 mm at 0.4–0.7 m: 5.50 → 2.32 %) |
| **LIMIT** | Interior ratios below 0.4 m | The median improves but the tail does not (p90 5.77 → 6.47 %, 24–30 % of pairs worse by > 1 pp). Applied with a wider interval and reliability capped at moderate ("selfie distance caveat") |
| **DISABLE** | Normalisation **without** EXIF for width measures | The focal prior over-corrects: frontal reference 3.47 → 6.81 %, ≥ 1.3 m 0.57 → 7.54 % |
| **DISABLE** | Normalisation for measurements it made worse | `bitemporal_bizygomatic_ratio`, `brow_slope_deg`, `eye_to_face_width_ratio`, `eye_width_to_intercanthal_ratio`, `forehead_width_ratio`, `intercanthal_index`, `jaw_contour_angle_frontal_deg`, `lower_face_proportion`, `mouth_corner_height_difference`, `mouth_region_asymmetry`, `nasal_height_proportion`, `nasal_index`, `smile_width_ratio`; eye-landmark measures that cannot be validated on the closed-eye scan: `brow_height_difference`, `brow_thickness_ratio`, `eye_aspect_ratio`, `inferior_scleral_show_ratio` |
| **DISABLE** | Iris-based metric scale (all mm values) | VAL-v1: gate false positives and the +6.2 % iris bias (D-013). v2 re-validation: the ÷ 1.06 correction removes the population bias (engine/manual ratio 1.011), but one person's scale error is ~5.5 % (1 SD), as large as typical differences between people, so mm stays disabled (D-018; unchanged in v3) |
| **DISABLE** | EXIF focal on cropped or edited images | "Stale EXIF" rules (section 3.1) |

Measurements that pass the rule with trusted EXIF (VAL-v1 §1): `brows_region_asymmetry`, `canthal_tilt_deg`,
`cheeks_region_asymmetry`, `chin_contour_angle_deg`, `chin_height_proportion`, `chin_philtrum_ratio`,
`commissure_tilt_deg`, `cupids_bow_depth_ratio`, `eye_height_difference`, `eyes_region_asymmetry`,
`face_width_level`, `facial_asymmetry_index`, `facial_index`, `gonion_vertical_position`,
`hemiface_width_asymmetry`, `interbrow_distance_ratio`, `lip_height_ratio`, `lower_third_lip_chin_ratio`,
`nasal_tip_deviation`, `nose_region_asymmetry`, `nose_to_face_width_ratio`, `philtrum_to_upper_vermilion_ratio`,
`thirds_mid_to_lower_ratio`.

**The validated envelope** (`NormalizedFace.meta.validated_envelope`). "Inside" requires trusted EXIF, abs yaw ≤ 35°
and not lateral. Interior ratios also need distance ≥ 0.4 m to be free of the selfie caveat. Outline/width
measures need distance < 0.7 m. `NormalizedFace.validated` itself stays `False`, because the method is validated
only inside this envelope.

**How the measure module picks a value** (`measure/compute.py`, registry `normalization_policy`):

1. Mode `enable`/`limit` and inside the envelope → the normalised value is reported (`status: corrected`).
2. Otherwise → the raw roll-aligned 2D value (`status: measured`), provided the head pose is within the
   measurement's raw limits (`required_image_quality.max_abs_yaw_deg_raw` / `max_abs_pitch_deg_raw`, typically
   10°/8°). Between 1× and 2× the limit, reliability drops to low ("uncorrected projection bias"); beyond 2× the
   input is excluded.
3. A normalised value outside the envelope is kept only as a weight-0 secondary entry in `per_input`, or as a
   labelled fallback (`estimated`, reliability low) when the registry allows it and the raw value is unusable.
4. Profile and 3D quantities from a single frontal photo use MediaPipe's inferred depth → `estimated`, reliability
   ≤ low. Values from a true profile photo (profile module) take precedence.

**Iris and face-size corrections (D-009):** the MediaPipe iris diameter is divided by 1.06 (VAL-v1 §7d: the
MediaPipe/manual ratio is 1.062 on 204 real eyes). The face-size prior is 0.948 × the canonical model (the
canonical eye-fissure spacing of 63 mm corresponds to an inter-pupillary distance of about 66.5 mm).

### 4.1 Landmark "gain": attenuated measurements (D-018)

MediaPipe pulls every face toward its own average shape, so it reports only part of a real difference between
people (v2 §3: "gain" = detected change ÷ true change, measured with known warps of 34 real London faces and on
synthetic identities). This is not a photo problem and cannot be fixed by retaking. The registry records each
measurement's gain class in a `gain` field (`conventions.gain_policy`), and `measure.annotate_attenuation` applies
it:

| Policy | Gain class | Measurements | Effect |
|---|---|---|---|
| `not_graded` | strongly attenuated (gain < 0.45) | 11: `bigonial_bizygomatic_ratio`, `bitemporal_bizygomatic_ratio`, `chin_height_proportion`, `forehead_width_ratio`, `jaw_contour_angle_frontal_deg`, `lower_face_proportion`, `nasal_height_proportion`, `nasal_index`, `nose_to_face_width_ratio`, `nose_to_mouth_width_ratio`, `nose_width_to_intercanthal_ratio` | `attenuated: true`; reported as descriptive; never compared with norms, ideals or percentiles; never used for region positions, strengths, weaker points, score components or recommendations. The value itself is unchanged |
| `widen` | attenuated but stable (0.45–0.85) | 12: `chin_contour_angle_deg`, `chin_philtrum_ratio`, `chin_width_ratio`, `eye_aspect_ratio`, `eye_width_to_intercanthal_ratio`, `facial_index`, `fwhr`, `interbrow_distance_ratio`, `intercanthal_index`, `lip_fullness_ratio`, `lower_third_lip_chin_ratio`, `thirds_mid_to_lower_ratio` | `attenuated: true`; value not rescaled; `attenuation.interpretation_ci95` widens the interval away from the population centre by 1/(lower bound of the gain); grading uses that interval |
| `as_is` | faithful (0.85–1.15) | 5 | No change; gain recorded for transparency |
| `no_correction` | unstable | 2 | No change, not flagged |

Validation v3 §3 found the flags complete and never used for strengths, weaker points, components or
recommendations, but `not_graded` measurements still appeared as percentile positions in region observations. That
leak was fixed afterwards (`describe_regions` skips `not_graded` ids; regression test, `docs/TESTING_LOG.md`).

---

## 5. Feature-level reliability

Each measurement's reliability label (high / moderate / low / unavailable) is the **worst** of:

* **precision**: its SD against registry thresholds (defaults: ratios and indices CV ≤ 0.02 high, ≤ 0.05 moderate;
  mm CV ≤ 0.03 / 0.07; angles ≤ 1.5° / 4.0°; per-measurement overrides in `reliability_thresholds`);
* **view and pose**: raw limits (section 4); frontal measurements excluded from 35° (`frontal_measurements_allowed
  = false`); the band 35–53° is used for neither frontal nor profile measurements;
* **expression**: `required_image_quality.neutral_expression`, `mouth_closed`, `eyes_open`;
* **quality issues**, weighted by the registry's sensitivity of that measurement to the issue's dimension
  (`sensitivity.{lighting, yaw, pitch, roll, perspective_distance, lens_distortion, expression, occlusion,
  resolution}.level` low/medium/high);
* **region reliability** of the regions it depends on (`depends_on_regions`); an "unusable" region makes it
  `not_measurable`;
* **landmark visibility and fidelity** (`registry/landmark_map.yaml`: good / approximate / poor / not available);
* **resolution** (`required_image_quality.min_iod_px`).

Each downgrade adds a plain-language reason to `measurements[].reasons`. Fusion never upgrades reliability, and
lowers it one level when the inputs disagree (I² > 50 % and Q-test p < 0.05).

## 6. Uncertainty propagation

### 6.1 Landmarks → measurements

* **TTA samples.** K passes (default 8) on jittered crops (scale ±10 %, rotation ±8°, translation ±6 %, gamma,
  gain, horizontal flip with the verified symmetry permutation). Passes deviating > 8 % IOD from the consensus are
  dropped.
* **Inflation.** TTA spread under-states the real error (VAL-v1 §6: ±2 SD covered only 54 %, Spearman 0.27). The
  core inflates the spread and samples by region: iris 2.83, eyes 3.22, brows 2.39, lips 2.47, nose 2.57, face
  oval 3.75, other 3.84, × 4.50/3.61 for real faces vs renders. dev coverage after inflation: 0.973. The measure
  module does not inflate a second time.
* **Measurement SD** = SD of the formula evaluated on every landmark sample, combined in quadrature with documented
  systematic terms: the empirical pose drift of that measurement at the estimated yaw/pitch (from
  `research/anatomy/measurement_sensitivity.md`), the iris-scale prior for mm values (withheld anyway), and the
  selfie-distance extra SD (section 4). The 95 % interval is `ci95`.
* **Calibration result:** held-out v2 2-SD coverage 0.976 (raw TTA 0.590), held-out v3 0.975 (raw 0.589); by
  region 0.92–0.98 in v3 (**ENABLE**).
* **Fewer passes.** The app offers 8 passes (Standard, validated; default) and 4 (Faster). The engine also accepts
  K = 1 from the command line; it gives no sample spread, so only the systematic terms remain. Validation and
  calibration used K = 8.

### 6.2 Assessment level (`docs/METHODOLOGY.md` §7.4)

The overall estimate keeps separate variance components (SDs in score points): **model** (held-out residual:
appearance 0.67 female / 0.81 male), **photo domain** (phone vs studio photos: 0.57 appearance mode, 0.25 geometry
mode; cannot be reduced by retaking), **input quality** (a term calibrated on degraded copies of reference photos
from the photo's measured blur, compression, resolution, noise, exposure, uneven light and colour casts;
METHODOLOGY §5.8), **measurement** (appearance: the clean-photo floor 0.09; geometry: Monte Carlo with a TTA floor
of 1 % IOD), **photo conditions** (smiling measured: 0.28 appearance / 0.58 geometry; other terms are judgement
values: other expression 0.15, near-frontal 10–20° 0.15, close camera 0.10, suspected editing 0.30, occlusion 0.15,
low resolution 0.15) and **missing components**. Rater disagreement is reported separately and never added.
"Retake photos" is suggested only when the input-dependent terms exceed 50 % of the variance. On a good frontal
photo the total is about 0.88 (female) / 0.99 (male) SD (METHODOLOGY §7.4).

Two photo effects are handled before the score model sees the photo or instead of a number:

* **Exposure normalisation** (`expnorm_v1`): the face crop is rescaled in linear light so that the median skin
  luminance is 0.40. Darkening a photo used to *raise* the score (median +0.38 at 0.15× exposure); after
  normalisation the shift is +0.02 (METHODOLOGY §5.8). Adversarial audit v2: a very dark photo scored 4.7 vs 4.8
  for the clean one (before: 5.5 vs 4.1).
* **Quality-driven withholding:** when the degradation part of the input-quality term reaches 0.35 SD (an 80 %
  photo-induced shift of ±0.45 points), the score is withheld and the reason names the dominant metric with retake
  advice. Held-out v3 (15 London subjects, degradations unlike the calibration set): scored degraded copies always
  stayed inside the original interval, widths grew by 1.00–1.08×; a strong blue cast (3200 K white balance in
  daylight) was withheld in 100 %, a strong warm cast (9000 K) in 0 % (**LIMIT**: asymmetric; the cool-cast
  threshold needs checking on real indoor photos).

### 6.3 Recommendation level (`registry/observation_mapping.yaml`)

Observation levels are probabilities, not thresholds. For proportion-based keys, the perspective bias at the
estimated camera distance is propagated as an interval: the drift curve of that measurement over the 95 %
distance interval, from DEV renders. The level must hold at the least favourable end with P ≥ 0.975. Head angles
must be within 8°. This replaced an earlier hard "distance ≥ 1.2 m" gate.

## 7. Multiple photos and video

### 7.1 Fusion (`fusion/`; README for all numbers)

* Per-input analysis first; fusion at the measurement level only; the overall estimate runs once on fused
  measurements and averages per-photo predictions.
* View complementarity: frontal measurements from frontal and near-frontal inputs. Profile and 3D measurements
  prefer a profile view, then the multi-view reconstruction, then oblique, then near-frontal.
* Correlation-aware robust inverse-variance weighting. The correlation between inputs is ρ = k_pose · k_expr ·
  [ρ_sys + (1 − ρ_sys) · exp(−Δt / 0.5 s)] for video frames, and k_pose · k_expr · ρ_sys for photos, with
  ρ_sys = 0.5. Identical files: ρ = 1. **Duplicates never shrink the interval** (dev: fused SD / single SD = 1.000
  for the same photo submitted twice).
* Outliers: with ≥ 3 inputs, leave-one-out abs z > 3 is excluded (at most a third of the inputs), with a
  capture-condition explanation. With 2 inputs: flagged, not excluded; the between-input variance τ² widens the
  interval.
* Development results (renders of one head; 176 identity × measurement pairs): fused vs frontal photo alone,
  geometric-mean error ratio 0.996; fused vs median input 0.77; never worse than the worst input. 95 % coverage
  0.886 (target 0.90–0.98). Measured inter-frame error correlation: 0.63 / 0.74 / 0.50 / 0.19 for yaw differences
  of 0–2 / 2–5 / 5–10 / 10–20° (kernel prediction 0.59 / 0.58 / 0.50 / 0.33).
* **held-out v3** (15 mixed photo pools): fused 95 % coverage 0.944, fused median error 1.50 vs 1.78 for the median
  single photo (best single photo 1.13) (**ENABLE**). When every photo shares the same close-range bias (26 mm,
  0.28–0.34 m, no EXIF), fused coverage is 0.855 and single-photo coverage 0.866 (**LIMIT**): fusion cannot remove a
  bias all inputs share. **Fusion protects against bad inputs; it is not a precision multiplier.**
* **Same-subject check** (D-020, `fusion/identity.py`): before fusion, the in-memory appearance embeddings of the
  analysis's own inputs are compared (centred cosine; thresholds per view-pair class, calibrated on the London set
  for the exposure-normalised embedding the pipeline uses). Pairs are "same", "different" or "unconfirmed". A
  majority group is kept and the others are excluded with a reason; without a majority each input is analysed
  separately (`separate_analyses`) and no score is given; votes count per source (a video is one). Profiles are
  not compared and carry a warning. held-out v3 (before the post-audit re-calibration): frontal pairs reliable
  (3DSK: 1 false "same" in 2,450 pairs), but front-vs-¾ pairs of one person are confirmed in only ~45 % and up to
  22.5 % of different-person front-vs-¾ pairs stay "unconfirmed" (**LIMIT**); 1/15 single-identity sets lost a
  genuine photo. The older measurement-based identity flag (RMS z > 2.5 and > 30 % of abs z > 2) remains as a weak
  extra signal.

### 7.2 Video (`video/`)

Screening at ≤ 6 fps and ≤ 240 frames at 640 px; tracking in video mode; per-frame sharpness, motion, exposure,
expression and *temporary occlusion*. A hand is found by an appearance test against frames at a similar yaw,
because MediaPipe keeps plausible landmarks under a hand. Greedy selection of ≤ 8 frames over pose bins: frontal
≤ 10°, oblique 15–30°, three-quarter 35–55°, profile-ish ≥ 65°. Near-duplicates are penalised through the same
correlation kernel. Only the chosen frames are decoded at full resolution (±2 frames, sharpest kept). dev (rendered
head-turn clips): none of the hand-occluded or shaken frames was chosen; occlusion flagged on 6/6 occluded frames
with 1/131 false positives; screening yaw MAE ~3°. Within-video identity (`video_identity`, up to 24 sampled frames
compared at like-for-like poses): frames of anyone other than the main subject are rejected; if no person has at
least 60 % of the face frames, the score is withheld (adversarial audit V2-05). dev: a cut to another person at
5.0 s was detected at 5.2 s; 0 false splits on 4 single-person clips (`docs/TESTING_LOG.md`). No real-video
validation exists.

### 7.3 Multi-view 3D (`reconstruct/`)

Bundle adjustment of the 478-point shape with a statistical prior (canonical face, σ 8 mm, smoothness σ 1.5 mm).
dev: 2–5 views within ±40° reduce the median 3D landmark error by 16–23 % vs one frontal photo (e.g. 1.91 → 1.52 mm
with 3 views); views beyond ±50° do not help; focal recovery is poor. Only facial convexity, nasofacial and
nasomental angles are offered to fusion: they need views spanning ≥ 30° and ≥ 80 % triangulated landmarks; status
`estimated`, reliability ≤ moderate. Single photo: depth entirely from the prior (`single_view_prior_v1`).

### 7.4 Profile photos (`profile/`; `research/profile/README.md`)

Silhouette-based (segmentation, GrabCut, edge refinement), because MediaPipe fails on true profiles. The module
refuses anything without positive evidence of an upright lateral head (`not_a_profile`): frontal and ¾ views,
upside-down photos, implausible head pitch (adversarial audit B-04: 165/165 negatives refused, in-sample). Views
of about 60–75° are not reliably refused. It produces soft-tissue landmarks with SDs and 23 registry measurements whose
`preferred_source` is `profile_silhouette`. Profile values take precedence over frontal estimates, which are kept
at weight 0. Absolute mm values need a scale and are not reported.

## 8. Retake guidance (`guidance/`)

* **Ranking by expected value**, not by severity alone. For each detected factor (yaw, pitch, roll, distance,
  light, glasses, hair, expression, …) and each measurement, the benefit is the information recovered if the
  factor were fixed. For pose and distance this comes from the anatomy team's empirical drift curves relative to
  the between-face SD; for other issues, from the region penalty × the registry sensitivity. A measurement lost to
  the factor counts 1. EV = P(issue real) × usage of the input × Σ role weight × benefit. P0 blockers (no face,
  unreadable, too small, ambiguous subject) always come first. Ties are broken by the spec's priority classes
  (P0–P4, spec e.2).
* **Targets** (spec part a/f; marked TBC there): yaw and pitch "pass" ≤ 3°, roll ≤ 5°; distance warn < 1.2 m,
  retake < 0.7 m, target 1.5 m; inter-pupillary distance hard limit 53 px, minimum 90 px, preferred 180 px; ¾ view
  45° ± 5°; profile 90° ± 5°.
* **Quantities only when supported:** pose amounts when abs angle ≥ 2 SD and SD ≤ 4° (pitch adds a 3° reference
  uncertainty); distances only with a narrow (EXIF-based) interval; rounded to 5° / 10 cm. Otherwise direction only.
* **Kinds:** `measured_adjustment` ("Based on your photo": measured value ± uncertainty → action) and
  `target_setup` (the standard to aim for, for example "Add side (profile) photos", "Optional: a slow head-turn
  video"). The top 3 actionable items are marked `show_in_retake` (spec e.1 rule 2). The last item carries a
  machine-readable `capture_plan`.
* **Engine limitations are never blamed on the photo** (for example the missing hairline model).
* **Validation of the guidance loop** (VALIDATION_PLAN §5.6: apply the instruction to a re-rendered view and check
  that the error falls). v2 (5 distortions × 5 held-out renders): the top measured adjustment targeted the
  introduced error in 100 % of loops and the median error fell, but in 12 of 25 loops the literal first item was a
  generic "add a frontal/profile view" request. Since then measured corrections outrank generic setup advice.
  **v3** (new magnitudes, 3 identities, 15 loops): targeted the introduced error 15/15, the error fell for every
  distortion (camera low 1.33 → 1.11, pitch down 20° 1.70 → 0.97, side light 1.17 → 0.50, too close 1.83 → 0.82,
  yaw 30° 1.40 → 0.87), and no loop started with a generic request (**ENABLE**). **LIMIT:** the hard side shadow was
  reported first as an occluding "object" (3/15), and after moving from 0.30 m to 1.5 m the number of
  high/moderate-reliability measurements fell (4 → 0) although the error fell.

## 9. The live capture assistant (app side)

`app/Sources/AestheticaCore/Capture/CaptureGuidance.swift` uses Apple Vision at ~15 fps. Its provisional criteria
(`CaptureCriteria`, engineering defaults pending the photography protocol): pitch tolerance 8°, roll 4°, minimum
distance 0.9 m (pinhole estimate from pupil spacing with an assumed 63 mm and a user-set field of view, default
70°), face width ≤ 60 % of the frame, ≥ 180 px advisory, luma 0.22–0.85, left/right brightness ratio ≤ 1.6,
stillness 0.7 s, auto-capture dwell 1.0 s. Targets of the standard sequence: frontal 0° ± 5°, ¾ ± 30° ± 4° (below
the 35° frontal-exclusion band), profile ± 85° ± 5° (timer capture); head-turn video 15 s. A personalised capture
plan from the engine (`guidance/plan.py`) replaces these with its own gates (¾ 45°, profile 90°, distance and
resolution limits). These are looser than the spec's auto-capture gates (spec f.2: yaw ≤ 2°, distance 1.2–2.5 m).
The engine's analysis of each photo is what counts; the assistant only helps you get close.

## 10. Validation status and known failures

* **VAL-v1** (held-out synthetic set of 865 items, identities id04–id08, plus 102 London real faces): verdicts as
  in section 4. Its listed failures and their current handling:
  1. Iris gate passed closed eyes → gate rewritten (0/972 dev); scale still disabled pending re-validation.
  2. Profile false positives → lateral check and plausibility gate.
  3. Yaw under-estimated beyond 40° with over-confident SD → SD inflation, lower-bound flag, frontal exclusion
     from 35°.
  4. Distance bias → face-size prior 0.948, iris ÷ 1.06, numeric distance only with trusted EXIF.
  5. Stale-EXIF crops not detected → stale-EXIF rules (aspect-preserving crops without EXIF dimensions remain
     undetectable).
  6. TTA SD ~3.6× too small → per-region inflation.
  7. Normalisation without EXIF over-corrects widths → disabled.
  8. Partial side crop (60 % of the face width) not detected → still open.
* **v2** re-ran the v1 checks on the current engine with a **fresh** held-out set (`heldout_v2`), because the
  engine had been calibrated on v1 statistics. **v3** did the same with `heldout_v3` and London subjects outside
  every calibration, and gave the final verdicts.

### Validation v2 (report of 2026-12-02; outcomes adopted as D-018)

From `validation/results/engine_validation_v2.md` §0–§6 (fresh held-out renders unless stated):

* **ENABLE confirmed.** Calibrated landmark SD: 2-SD coverage 0.976 (raw TTA 0.590); brows and face-oval regions
  still need a little more (×1.05–1.24). Numeric distance only with trusted EXIF: median error 1.0 %, p90 4.9 %,
  coverage 1.00. Stale-EXIF crops: 100 % flagged (v1: 0/5). Eye-open gate: 0 closed-eye renders used for iris scale
  (v1: 21). Oblique-band exclusion: 51/53 views at a true 35–53° excluded, 0/124 at 0–30°. London profile routing:
  0/103 profile images gave frontal-landmark measurements. Measurement `ci95` coverage 0.969 (with EXIF) and 0.962
  (without). Retake guidance: see §8.
* **Fusion.** "Moderate" sets: fused median error 1.30 vs 1.66 for the median single photo (best single 0.54),
  coverage 0.94. "Mixed-quality" sets: 1.58 vs 1.94 (best single 0.88), coverage 0.85, which is under target.
* **LIMIT.** Pose SD still under-covers in some bands: pitch at 0–15° (0.90), roll at 35–53° (0.74), and > 53°.
  Distance bounds without EXIF: coverage 0.92, qualitative only. Reliability labels did not track accuracy after
  moving from 0.28 m to 1.5 m.
* **Landmark "gain"** (detected change ÷ true change, measured with known warps of 34 real London faces and
  synthetic identities). Faithful (0.85–1.15): e.g. `eye_separation_ratio`, `midface_ratio`, `eme_angle_deg`,
  `smile_width_ratio`. Attenuated but stable (0.45–0.85): e.g. `facial_index`, `fwhr`, `chin_philtrum_ratio`,
  `thirds_mid_to_lower_ratio`, `lip_fullness_ratio`. **Strongly attenuated (< 0.45)**, so real differences are
  mostly invisible to the landmarks: `bigonial_bizygomatic_ratio`, `bitemporal_bizygomatic_ratio`,
  `chin_height_proportion`, `forehead_width_ratio`, `jaw_contour_angle_frontal_deg`, `lower_face_proportion`,
  `nasal_height_proportion`, `nasal_index`, `nose_to_face_width_ratio`, `nose_to_mouth_width_ratio`,
  `nose_width_to_intercanthal_ratio`, and the jaw/face, nose-length/face and nose/mouth harness ratios.
  Recommendation: flag these as "attenuated" and do not interpret small differences. **Implemented** (section
  4.1).
* **Absolute mm: keep disabled (D-013 stays).** At population level the ÷ 1.06 correction removes the bias
  (engine/manual scale ratio 1.011). For an individual, the scale uncertainty is ~5.5 % (1 SD), which is as large
  as typical between-person differences.
* **Score consistency (London, 53 subjects).** Neutral front: never withheld. Smiling front: withheld 21 %; versus
  neutral, median abs difference 0.30 and the same most-likely tier in 56 %. Degraded copies: the estimate stayed
  inside the original interval in every case; median shifts 0.1–0.8 (1.5 for JPEG quality 8). Median 80 %
  interval width 2.8 (neutral) / 2.9 (smiling) points.
* **Ground-truth limits** (VALIDATION_PLAN §9): one male head scan with closed eyes, no hair, no expression, smooth
  deformations; MediaPipe-semantic ground truth; no real camera pipelines (HDR, beautification, lens distortion).
  Eye, iris, expression, hair, skin-tone and age effects can only be checked on the real London photos, and there
  without metric ground truth.
### Validation v3 (final; report of 2026-12-02 08:37)

Fresh held-out views (`heldout_v3`, 200 renders) and 15 London subjects outside every calibration. **11 ENABLE, 10
LIMIT, 2 DISABLE**:

* **ENABLE:** fusion of mixed photo pools; score under degraded copies; score neutral vs smiling (median difference
  0.20, always inside the interval, same tier 71 %); score withheld on ¾ views (100 %); `not_graded` measures kept
  out of grading; manual-landmark `recompute` (only dependent measurements change, `result.json` untouched,
  reverting reproduces the original); numeric distance only with trusted EXIF; calibrated landmark SD; profile
  routing; retake guidance; stale-EXIF detection (5/5).
* **LIMIT:** fusion and single photos under a shared close-range bias (0.855 / 0.866); strong blue colour cast
  always withheld, warm never; `not_graded` measures in region observations (fixed afterwards, section 4.1);
  same-subject check across poses and one genuine photo excluded in 1/15 sets; pose SD coverage < 0.90 in three
  bands from 30°; frontal exclusion at 35–53° 37/43 (and 1/136 wrongly excluded below 30°); guidance ranking (side
  shadow as "object"); reliability labels after following guidance.
* **DISABLE:** absolute mm measurements (D-013); interpreting strongly attenuated measures.
* **Realistic confidence (validators' statement):** geometry and its uncertainty are validated on synthetic renders
  with exact ground truth, and the refusal behaviour is correct; real-face landmark accuracy (v1: ~1–2 % of IPD for
  eye and mouth points, 2.8–3.8 % for subnasale and menton) and real-face consistency are only partly validated,
  with no metric ground truth on real faces; the ground truth is MediaPipe's own frontal placement, not anatomy.

**Known open items:** warp/liquify detection (not implemented; adversarial audit V2-15: a 1.37× stretch is not
flagged), mirrored-image detection, portrait-mode blur, HDR, makeup, posture; a partial side crop is not detected;
thresholds tagged heuristic in `quality/thresholds.yaml`; colour-cast withholding asymmetry; pose coverage beyond
30°. Everything is listed with its evidence in [AUDIT.md](AUDIT.md).

## 11. Sources

`research/photography/ROBUSTNESS_SPEC_DRAFT.md` (spec parts a–h), `research/photography/formulas.md` (derivations),
`research/photography/sources.json` (82 sources), `validation/VALIDATION_PLAN.md`,
`validation/results/engine_validation_v{1,2,3}.{md,json}`, `validation/results/baseline_mediapipe.md`,
`research/reviews/adversarial_audit_v{1,2}.md`, `research/simulation/BENCHMARK.md` §13, `docs/METHODOLOGY.md` §5.8,
`engine/README.md`, `engine/aesthetica/{quality,fusion,video,reconstruct}/README.md`, `research/profile/README.md`,
`research/anatomy/measurement_sensitivity.md`, `registry/measurements.yaml` (`normalization_policy`,
`sensitivity`, `required_image_quality`, `gain`), `registry/observation_mapping.yaml`, `docs/DECISIONS.md` (D-005,
D-009, D-013, D-018, D-020).
