# aesthetica.quality / aesthetica.segment — input quality, per-region reliability, segmentation

Owner: Quality & Uncertainty team (T7). Status: v0.1 (2026-12-02). All numbers below were computed in this
container by `python -m aesthetica.quality.calibration.sweeps` (outputs: `validation/out/quality_dev/calib/*.csv|png`,
`summary.json`; git-ignored) on **synthetic inputs only** (renders of the CC-BY Lee Perry-Smith head scan via the
validation harness; StyleGAN2 / text-to-image dev faces in `data/dev_faces/`), except the expression evaluation which
uses the documented 3DSK and London face sets (CC BY 4.0; see §5). **None of these numbers is a validation on real
phone photos.** Treat them as development calibration with the stated sample sizes.

## 1. Entry points (contract, docs/ARCHITECTURE.md §8)

```python
masks  = aesthetica.segment.segment(img, face)            # MaskSet: Mapping name -> HxW float32 in [0,1]
report = aesthetica.quality.assess(img, face|None, pose|None, masks|None)   # QualityReport
report.issues               # list[QualityIssue]  (types.py)
report.metrics              # {detector: {detection, values, notes}} + _timings_s, _segmentation
report.region_reliability   # {canonical region id: {score 0..1, label high|moderate|low|unusable, reasons[]}}
report.expression           # {state, states{name: detection}, scores, geometry}
report.overall_label        # categorical only: good | usable_with_limitations | limited | insufficient
report.region_penalties     # {issue_id: {region: penalty}}  (proposed contract addition, see §8)
report.to_dict()            # JSON-serialisable
```

`assess` never raises for bad images: a detector that throws is recorded as `metrics[name] = {"detection": "error"}`
and the others still run. `face=None` still produces image-level metrics (sharpness, noise, exposure, compression,
resolution) plus a `face.not_detected` issue. `masks` may be a `MaskSet`, a plain dict of full-size arrays, or `None`
(then only landmark-polygon regions are used; segmentation-dependent detectors degrade gracefully).

Every detector reports its own reliability class: `measured` (direct computation with known meaning),
`reliable_detection` (model output or agreement of two independent cues), `suspected` (indicator only, never
claimed as fact), or `not_assessable` (with the reason). Each QualityIssue carries `detection` with the same
vocabulary, `evidence` (the numbers that triggered it), `affected_regions`, `affected_measurements` (tags:
`frontal_horizontal_ratio, vertical_ratio, angle, profile, contour, skin_texture, skin_colour`), `correction`
and a human-readable `impact`.

## 2. Segmentation (`segment/`)

* **Pixel classes**: MediaPipe `selfie_multiclass_256x256` (background, hair, body_skin, face_skin, clothes, other)
  run three times and blended: whole image, 3.5x face-size context crop, 2.2x face-size tight crop (face ~115 model px),
  feathered over the outer 15 % of each crop except along image borders; crops are clipped, never padded (black
  padding was classified as "clothes"). Crop factors chosen by visual comparison of 1.4/2.0/2.6/3.4/full-image crops
  (`validation/out/quality_dev/seg_cropfactor.jpg`): 1.4x over-extends hair; >= 2.0x is stable.
* **Hair**: MediaPipe `hair_segmenter` on a 2.6x crop, kept separately as `hair_segmenter`. Observed in dev checks:
  it labels **beards** as hair (the multiclass model labels beards as face skin), misses some dyed (blue) hair and
  short dark beards on dark skin, fires on fur collars, and marked part of the bald harness scalp as hair. The
  multiclass model shows a faint "face_skin" ghost on uniform grey backgrounds (model artefact, all crop sizes).
  Downstream logic therefore uses region-restricted coverages and two-model agreement (see occlusion).
* **Mesh regions** (`segment/regions.py`): index polygons on the 478-point topology for forehead, brow_r/l, eye_r/l
  (fissure + lid margins), eye_open_r/l, under_eye_r/l, nose, cheek_r/l, temple_r/l, upper_lip (philtrum zone),
  lips, mouth_aperture, chin, jaw_zone (beard zone), plus unions (brows, eyes, under_eyes, cheeks, temples) and
  geometric extrapolations (hairline_band above the mesh top, jawline_band straddling the jaw contour, neck strip,
  face_oval). `_r/_l` = subject's right/left. Left polygons are generated from right ones with a mirror permutation
  and a test checks them against the core team's verified `SYMMETRY_PERM`. Visual verification overlays:
  `validation/out/quality_dev/overlays/*.png`, `regions_*.png`.
* **Storage**: masks live on an ROI grid (3.2x face size, <= 1024 px); `MaskSet[name]` materialises a full-image
  array on demand, `roi_mask()` / `resample(box, shape)` avoid full-resolution allocations. Mesh normals
  (`segment/mesh.py`) come from the MediaPipe tessellation (852 triangles, orientation made consistent by BFS).
* Timing (4-core container, 1024 px image): ~0.6-0.8 s per `segment` call.

## 3. Detectors, methods and measured accuracy

Accuracy figures: "sweep" = `calibration/sweeps.py` experiment of the same name; n = number of images/conditions.
Runtime (4-core container, 1024 px image): `assess` ~1.0 s (lighting fit 0.3 s, noise 0.2 s, sharpness 0.2 s) plus ~0.7 s for `segment`.

| Detector (module) | What it measures | Detection class | Measured performance (synthetic) |
|---|---|---|---|
| resolution (`resolution.py`) | IPD (iris centres), inter-/outer-canthal px, face size/area, px/mm; robust scale for turned heads (IPD vs 0.56 x nasion-menton, ratio from 36 frontal dev faces, SD 0.03) | measured | landmark-precision table: median extra RMS landmark displacement (% IPD) vs full-res: 0.40-0.65 % at IPD >= 55 px, 0.92 % at 40 px, 1.39 % at 30 px, 1.78 % at 22 px, 2.95 % at 16 px; +blur 3 canonical px adds ~1.5-2 %. MediaPipe detected the face in all 480 degraded images (down to IPD 16 px). |
| sharpness (`sharpness.py`) | directional re-blur edge-width SD (Zhuo & Sim 2011) at IPD 100 px, IPD-dependent resolution floor removed; motion anisotropy + direction; secondary VoL / Tenengrad / HF ratio | measured | blur sweep (15 sources x 9 levels): Spearman(applied blur, estimate) = 1.00 for every source; VoL and Tenengrad also -1.00; MAE vs sqrt(s0^2+s^2) <= 0.28 canonical px up to 4 px; with the final thresholds the blur issue is raised for 0/15 sharp sources, 13 % / 47 % / 80 % / 100 % at 0.25 / 0.5 / 0.75 / >= 1.0 canonical px of added blur. Motion sweep (8 sources x 4 lengths x 5 angles): direction error median 3.6-5.1 deg (p90 11-21 deg); motion flagged 70 % at 5 px, 92 % at 8 px, 0/160 matched-Gaussian controls flagged. |
| noise (`noise.py`) | weak-texture-patch PCA noise SD (Liu et al. 2013, simplified; clipped patches excluded), per-region residual SD (skin, background), chroma residual | measured | noise sweep (15 clean sources x 7 levels, 1-16/255): median relative error -0.4 % to -4.5 %, MAD <= 4.5 %, Spearman 1.0 for every source. |
| compression (`compression.py`) | JPEG quality from file quant tables (io), 8x8 blockiness ratio + grid phase from pixels, recompression, screenshot and upscaling indicators | measured (quality, blockiness); suspected (recompression, screenshot, upscaling) | jpeg sweep (9 lossless renders x 12 qualities): blockiness monotone in quality, uncompressed max 1.006, detection at ratio >= 1.15: 100 % for q <= 95 (smooth renders; textured photos will have lower ratios). Upscale rule (in-sample, 15 sources): TPR 0.52 (1.5x 0.82, 2x 0.00, 3x 0.93, 4x 0.33), FPR 0/45 (originals, blurred, JPEG-85). |
| exposure (`exposure.py`) | skin highlight/shadow clipping, skin L* and luminance quantiles, frame dynamic range, face-vs-background luminance (backlight, stops) | measured | exposure sweep (15 sources, -3..+2 stops): over-exposure flagged 0.07/0.60/0.87/0.87/1.00 at 0/+0.5/+1/+1.5/+2 stops; under 0.07/0.13/0.20/0.47/1.00 at 0/-1/-1.5/-2/-3 stops (dark skin is not called under-exposed unless the whole frame lacks highlights). Backlight: the skin-based face/background ratio is confounded by skin tone (London studio photos: r = -0.98 with skin L*), so the probe is the sclera when the eyes are open (London neutral-front: max 2.9 stops -> threshold 3.0), else skin with a 3.5-stop threshold and 'suspected'. Back-lit harness renders (key light behind the head, bright background): 5/6 flagged; front-lit with bright background: 0/2. |
| lighting (`lighting.py`) | dominant light direction (Lambertian clamped-cosine fit on mesh normals + SH1 fit), L/R and top/bottom asymmetry (stops), shading contrast, directional fraction, overhead / from-below light, specular fraction, colour cast (sclera, else skin hue) | measured (direction, asymmetry, contrast); reliable_detection/suspected (cast) | lighting sweep (97 harness views, azimuth -75..75, elevation -30..60, yaw 0/+-25): **angular error median 12.4 deg, mean 12.6, p90 19.1, max 25.4** (SH1 linear: median 12.9, p90 22.8). By true elevation (yaw 0): -30: 18.8, -15: 14.5, 0: 9.6, 15: 7.8, 30: 9.4, 45: 11.0, 60: 14.2 deg. Estimated vs true azimuth slope 0.88, elevation slope 0.64 (compressed). L/R asymmetry vs azimuth Spearman 0.98; side-light issue raised for every view with |azimuth| >= 30 deg and none with |azimuth| <= 15 deg (matches the spec's +-0.58-stop rule); overhead-light issue at true elevation 60: 11/11, 45: 5/11, <= 30: 0; from-below at -30: 9/11, >= -15: 0. Excluding the beard zone from the fit reduced the median error from 13.5 to 12.1 deg (12 views). Colour sweep: strong cool and magenta tints flagged, mild tints not. Recalibrated on real studio photos (London neutral-front, n=102): harsh-contrast threshold 3.0 stops (London max 2.90), sclera neutral point = London median (a* 4.9, b* 2.9), cast threshold 10 (London max distance 9.2). |
| expression (`expression.py`) | blendshape states + landmark geometry (eye aspect, lip gap, mouth-corner lift); 10 states with the regions/measurement tags each compromises | reliable_detection (blendshape + geometry agree) / suspected | thresholds set on 3DSK neutral (n=100; 93 % classified neutral, in-sample). **Held-out London set**: neutral photos 88 % neutral (smile false-positive 4.9 %); smiling photos: smile sensitivity 72.5 %, specificity 95.1 % (n=102+102). With the initial heuristic thresholds (before 3DSK calibration) London neutral was 76 % neutral. |
| eye state (`eyes.py`) | per-eye open / closed / uncertain from two sources: the landmark model (eyeBlink blendshape + mesh eye aspect, same network) and pixel appearance (iris-vs-sclera Michelson contrast inside the landmark eye opening); asymmetric fusion (model 'closed' wins; model 'open' + appearance 'closed' = uncertain). Exposed as `report.expression["eye_state"]` and `aesthetica.quality.eyes.eye_state_for(img, face)` for the core team's iris gating | reliable_detection when both sources agree, else suspected | eye-state sweep (harness closed eyes, 37 renders x 2 eyes, varied light; open eyes: 23 dev + 40 London + 20 3DSK faces x 2 eyes; each x {plain, tinted-lens overlay, low light + noise}): closed eyes reported **open** 0/74 plain, 1/74 low light, 7/74 tinted (25/74 'uncertain'); the model cues alone reported 27/74 tinted closed eyes as open. Open eyes reported closed 1/186, uncertain 2-4/186 per variant. In-sample thresholds; only one closed-eye identity. |
| occlusion (`occlusion.py`) | hair coverage of each upper-face region (both hair models), facial hair (beard/moustache), glasses/sunglasses ('other' class + bridge/rim edges), hands/objects (body_skin/clothes/other/background inside skin regions), image-border cropping per region, self-occlusion from mesh normals, ear visibility | reliable_detection / suspected; measured for cropping | glasses (34 dev faces, labels by eye): 6/6 detected (incl. 1/1 sunglasses classified as sunglasses), 0/28 false positives after threshold adjustment on the same images (in-sample; 5/6 and sunglasses-as-glasses before). Occluder sweep (3 harness + 3 dev sources; synthetic skin-coloured 'hand', dark 'phone' and striped 'fabric' occluders entering forehead / cheek / chin / eye regions at 30/60/90 % coverage): region-specific occlusion issue raised in 161/162 non-eye cases; estimated vs true coverage abs. error median 0.04 (p90 0.18). Over the eye only 39 % produce an eye-region object issue but 93 % produce an eye-related issue (mostly reported as glasses/sunglasses, since the accessory class is the same). Pasted hair texture is mostly not recognised as hair (median hair coverage 0.07) but is flagged as a foreign object (72 % flagged). At 0 % coverage, flags came only from real hair/stubble in the sources (2 dev faces with bangs, harness stubble). Self-occlusion (harness yaw sweep): 0 hidden at yaw 0, far cheek 0.07 / 0.29 / 0.57 / 0.93 hidden at 15 / 30 / 45 / 60 deg. |
| plausibility (`plausibility.py`) | fraction of the visible face-skin blob covered by the landmark mesh (segmentation) | measured (issue: reliable_detection) | London: front 0.74-0.99, 3/4 0.65-0.83 (n=50) vs 0.05-0.48 for detections on profile photos (n=25; visual check: landmarker locked onto the ear) -> threshold 0.5; on the full evaluation subset 38/38 profile-image detections and 0 front/3-4 views flagged. |
| view (`view.py`) | yaw/pitch/roll from CameraPose (or MediaPipe transform), view class, profile-not-visible, camera distance (when supplied) | measured / reliable_detection | relies on the geometry module's validation. |
| integrity (`integrity.py`) | beauty/editing app in metadata, skin-smoothing indicator (relative measures), skin chroma (over/under-saturation), grayscale. **Geometric warp (liquify) detection: NOT implemented** (see below) | suspected (reliable_detection for metadata facts) | Skin smoothing (relative measures: (A) skin band-pass texture vs eyebrow-hair texture at the same scale <= 0.12, or (B) skin vs non-skin noise/texture floor <= 0.6 when that floor is measurable; gated by sharpness). Retouch sweep (edge-preserving skin-only smoothing, strengths 0.35/0.7/1.0): harness 0/3, 3/3, 0/3 (strength 1.0 widens edges, the sharpness gate reports blur instead); dev faces 2/6, 3/6, 6/6; unfiltered harness 0/3, globally denoised 0/9 (dev: 1/6 unfiltered - generator-smooth skin, 1/18 denoised). **Real unfiltered studio photos: London 0/152 front views, 3DSK 2/100** (at threshold 0.15 it was 9/100). Because sensitivity is only moderate it is emitted as an **info note** (severity info, skin penalty 0.1), never as a warning. Warp: two bent-background-line prototypes were tested on the warp sweep (3 harness views x 4 synthetic straight-line backgrounds x liquify-like radial warps at the jaw, 3/6/10 % of the warp radius) and on natural dev-face backgrounds: edge-chain version 0/36 warped flagged; LSD-chain version 3/12 at the strongest warp, 0/12 unwarped, but 28/34 dev faces with natural backgrounds flagged. Both are disabled: no warp issue is emitted (prototypes kept in `calibration/warp_experimental.py`). |
| segmentation (`segment/`) | 6 pixel classes, hair, 20+ mesh regions | reliable_detection (model) / landmark polygons | visual checks only (overlays); no pixel-accurate ground truth available for real faces. |


## 3b. False-positive evaluation on real, unfiltered studio photos (London set + 3DSK)

`calibration/real_eval.py` ran `io.load_image -> detect.detect_faces(tta=0) -> segment -> assess` over the
documented CC BY 4.0 sets (results = metrics/issues only, stored in git-ignored `validation/out/quality_dev/real_eval/`;
no images, landmarks or overlays are kept). CPU budget in the shared container forced a subset: all front views
(London neutral 102, smiling 102; 3DSK 100) plus every 3rd identity of the four London 3/4 folders (136) and every 6th
of the four profile folders (68). These sets were used to **recalibrate** several thresholds (marked in the YAML), so
the rates below are in-sample for those detectors. Cell = % of images with >= 1 issue of that type (in brackets: with
severity moderate or worse).

| issue type | 3DSK front (neutral) (n=100, faces=100) | London front neutral (n=102, faces=102) | London front smiling (n=102, faces=102) | London 3/4 neutral (n=68, faces=68) | London 3/4 smiling (n=68, faces=68) | London profile (n=68, faces=38) |
|---|---|---|---|---|---|---|
| resolution.low_texture | 100% (0%) | 100% (0%) | 100% (0%) | 100% (0%) | 100% (0%) | 100% (74%) |
| occlusion.hair.temples | 86% (67%) | 78% (63%) | 75% (50%) | 93% (79%) | 93% (78%) | 0 |
| view.profile_not_visible | 100% (0%) | 100% (0%) | 100% (0%) | 0 | 0 | 61% (0%) |
| occlusion.ears | 35% (20%) | 27% (14%) | 35% (16%) | 100% (9%) | 96% (9%) | 0 |
| pose.yaw | 0 | 0 | 0 | 100% (100%) | 100% (100%) | 58% (58%) |
| occlusion.self | 10% (10%) | 1% (1%) | 0 | 100% (100%) | 100% (100%) | 0 |
| occlusion.hair.hairline_band | 6% (6%) | 18% (18%) | 15% (15%) | 37% (37%) | 38% (38%) | 0 |
| exposure.over | 68% (68%) | 0 | 0 | 0 | 0 | 0 |
| occlusion.cropped | 64% (9%) | 0 | 0 | 0 | 0 | 0 |
| expression.broad_smile | 0 | 0 | 46% (46%) | 0 | 24% (24%) | 0 |
| expression.smile | 1% (1%) | 5% (5%) | 26% (26%) | 0 | 32% (32%) | 0 |
| pose.roll | 0 | 0 | 2% (0%) | 6% (0%) | 19% (0%) | 58% (0%) |
| light.colour_cast | 36% (36%) | 0 | 1% (1%) | 1% (1%) | 0 | 0 |
| face.implausible_landmarks | 0 | 0 | 0 | 0 | 0 | 100% (100%) |
| expression.asymmetric | 1% (1%) | 2% (2%) | 1% (1%) | 15% (15%) | 31% (31%) | 0 |
| expression.gaze_off | 1% (0%) | 2% (0%) | 2% (0%) | 15% (0%) | 25% (0%) | 0 |
| occlusion.hair.forehead | 1% (1%) | 3% (3%) | 3% (3%) | 10% (10%) | 15% (15%) | 0 |
| expression.open_mouth | 2% (2%) | 0 | 11% (11%) | 0 | 7% (7%) | 0 |
| pose.pitch | 1% (1%) | 1% (1%) | 0 | 1% (1%) | 3% (3%) | 26% (26%) |
| expression.frown | 1% (1%) | 1% (1%) | 2% (2%) | 3% (3%) | 4% (4%) | 0 |
| colour.saturation | 8% (8%) | 0 | 0 | 0 | 0 | 0 |
| expression.brow_raise | 1% (1%) | 3% (3%) | 1% (1%) | 1% (1%) | 1% (1%) | 0 |
| occlusion.hair.brows | 0 | 2% (2%) | 1% (1%) | 0 | 3% (3%) | 0 |
| occlusion.hair.eyes | 0 | 0 | 0 | 1% (1%) | 6% (6%) | 0 |
| occlusion.facial_hair | 0 | 2% (2%) | 2% (2%) | 0 | 0 | 0 |
| occlusion.object.cheeks | 0 | 0 | 0 | 3% (3%) | 3% (3%) | 0 |
| expression.lips_pursed | 1% (1%) | 2% (2%) | 0 | 0 | 0 | 0 |
| integrity.recompression | 0 | 3% (0%) | 0 | 0 | 0 | 0 |
| light.backlit | 0 | 0 | 0 | 1% (1%) | 3% (3%) | 0 |
| integrity.retouch | 2% (0%) | 0 | 0 | 0 | 0 | 0 |
| light.overhead | 1% (1%) | 0 | 0 | 0 | 1% (1%) | 0 |
| light.harsh_side | 1% (1%) | 0 | 0 | 1% (1%) | 0 | 0 |
| light.from_below | 1% (1%) | 0 | 0 | 1% (1%) | 0 | 0 |
| expression.eye_state_uncertain | 0 | 0 | 0 | 0 | 3% (3%) | 0 |
| integrity.landmark_precision | 0 | 0 | 0 | 0 | 0 | 5% (0%) |
| integrity.upscaling | 0 | 0 | 1% (1%) | 0 | 0 | 0 |
| expression.squint | 0 | 0 | 0 | 0 | 1% (1%) | 0 |

Reading the table:
* Expected / true findings: `resolution.low_texture` (info: ~3 px/mm is below the 6 px/mm needed for pores),
  `view.profile_not_visible` (info), hair over the temples (real: the temple region lies at the hairline for most
  people), `pose.yaw` / self-occlusion on 3/4 views, smile states on smiling photos, `face.implausible_landmarks` on
  profile photos (the landmarker returned a face on 38/68 profile images; every one of these covered < 50 % of the
  visible face skin - in 3 visual spot checks it had locked onto the ear - so all mesh-based detectors are switched off
  and every region is unusable).
* 3DSK-specific findings are image properties, not detector errors: these commercial reference photos are high-key and
  colour-graded (median 10 % of facial skin clipped, frame p99 luminance = 1.0, skin chroma C* median 34 vs 15 in London,
  warm sclera a*/b* 9.5/9.2 vs 4.9/2.9), hence `exposure.over`, `light.colour_cast` and `colour.saturation`.
  `occlusion.cropped.neck` = the 3DSK framing cuts the neck.
* Recalibrated after the first pass (rates before -> after, London neutral front unless stated): backlight 43 % -> 0
  (skin-based ratio replaced by a sclera probe; r = -0.98 between skin L* and the old ratio), harsh light 10 % -> 0
  (threshold 3.0 stops = above the London maximum 2.90), colour cast 8 % -> 0 (sclera neutral point and threshold from
  London), side light on 3/4 views 24-46 % -> 0-1 % (fitted azimuth instead of 2-D halves when |yaw| > 15), hair over the
  far eye/brow on 3/4 views 64-91 % -> 1-6 % (far-side regions gated by self-occlusion), backlight on 3/4 views 6 % ->
  1-3 % (brighter eye's sclera), 'light from below' on 3DSK 34 % -> see table (elevation verdicts need >= 1.2 stops of
  shading and < 5 % clipped skin), skin smoothing on 3DSK 9 % -> 2 %.
* Remaining false-positive-like rates on neutral fronts: expression states 1-5 % each (smile 5 % London / 1 % 3DSK),
  ears 'not visible' 27-35 % (spot check of 5 flagged London crops: ears covered by hair or out of view - heuristic,
  'suspected', importance 0.3), hairline band hair 6-18 % (mostly real fringes).
* Eye state on real photos (all eyes open): front views 0 'closed' / 0 'uncertain' of 608 eyes (London neutral 204,
  London smiling 204, 3DSK 200); 3/4 views 0 'closed', 2 'uncertain' of 272 eyes.
* Smile detection on London smiling fronts: 72 % (smile 26 % + broad smile 46 %), open mouth 11 %.

## 4. Per-region reliability

Each issue assigns a penalty p in [0,1] to the canonical regions it affects (the detector decides which regions and
how much, from its measured values). `score_r = prod_i (1 - p_i,r)`; labels: high >= 0.80, moderate >= 0.60,
low >= 0.30, else unusable; `reasons` lists contributing issues (p >= 0.03), strongest first, with detection class
and impact text. Examples of the region logic: directional/harsh light penalises `skin` (0.2-0.7), `cheekbones`, `jaw`,
`profile` (shading-based contour cues) but eyes/lips by <= 0.05 (landmark geometry is largely lighting-invariant);
hair over the forehead penalises `forehead`/`hairline` but not `eyes`; a beard penalises `jaw`, `chin`, `profile`;
glasses penalise `eyes`/`periorbital` (lens magnification, frame occlusion); a smile penalises `lips`, `mouth`,
`cheekbones`, `lower_face` but not `smile`; low resolution/blur penalise geometry via the calibrated landmark-
precision table and skin texture via pixels-per-mm. Issue **severity** is derived from the importance-weighted maximum
penalty (core regions 1.0; temples 0.4, ears/neck 0.3, ... in `thresholds.yaml`), so a cropped neck is not
reported as severely as closed eyes. `overall_label` is derived from the core regions' labels only.

## 5. Threshold provenance (`quality/thresholds.yaml`)

Every value in the YAML is annotated `[calibrated]` (set from a sweep in this document, with the data named),
`[literature]` (source named), `[spec]` (from the photography team's research/photography/ROBUSTNESS_SPEC_DRAFT.md,
itself marked TBC there) or `[heuristic]` (engineering judgement, not yet validated). Expression thresholds were set
on the 3DSK neutral set (99th percentile of each blendshape score, never below the spec's TBC value) and then
evaluated once on the London set (held out from threshold setting). In a later pass (§3b) London and 3DSK were used to
recalibrate backlight, harsh-light, colour-cast, elevation-gating, smoothing, side-light and occlusion-gating rules, so
they are no longer held out for those detectors (expression thresholds were not changed).

## 6. Known weaknesses (honest list)

* **Mostly synthetic calibration.** Blur, noise, JPEG, upscaling, exposure, lighting, occluder and retouch
  numbers come from renders of ONE head scan (closed eyes, short hair/stubble, studio-like lighting) and from
  generator-made faces (noise-free, often stylised lighting, generator-smoothed skin). Real phone photos (sensor noise,
  HDR/local tone mapping, beauty modes, portrait-mode blur) will shift several thresholds; all `[heuristic]` values
  in the YAML are candidates for the validation team.
* **Light direction**: median error ~12 deg on the harness, but elevation is compressed (slope 0.64: high/low
  light is under-estimated), errors grow for light from below (median 19 deg at -30 deg) and with a turned head
  (14-15 deg at +-25 deg yaw); with two lights (key + fill) the 'dominant direction' is a blend (32-35 deg from the key
  light) and is flagged `direction_confidence: low`. Phone HDR / local tone mapping will compress shading further.
  Albedo variation (beard, makeup) is only partly handled (beard zone excluded, Huber loss).
* **Under-eye / overhead-light cue**: the under-eye-vs-cheek luminance ratio did not respond to overhead light on the
  closed-eye harness head; overhead lighting is therefore detected from the estimated elevation only.
* **Colour cast** without a reference is weak: the sclera method could not be validated (harness eyes closed;
  `[heuristic]` neutral point), and the skin-hue fallback only catches strong casts (strong cool and magenta tints
  detected; mild warm/cool and the green tint were not). Skin hue varies between people, so mild casts are
  indistinguishable from skin tone without a grey reference.
* **Hair / beard segmentation**: the hair segmenter misses some dyed hair and short dark beards on dark skin, fires on
  fur and partly on the bald harness scalp; the multiclass model labels beards as face skin. Hair-over-region
  decisions are 'reliable_detection' only when both models agree, else 'suspected'.
* **Glasses**: 5/6 glasses images detected and 0/28 false positives on the dev faces with the first thresholds; the
  thresholds were then adjusted on the same 34 images (in-sample) - no held-out estimate yet. Thin rimless glasses
  are expected to be missed (the segmentation 'other' class is the main cue).
* **Upscaling**: integer 2x upscales are not detected (their interpolation period coincides with Bayer/JPEG-grid
  harmonics that natural photos also contain); 1.5x and 3x are mostly detected; rule set in-sample.
* **Smoothing / retouch indicator**: see the real-image false-positive rates in §3b; always 'suspected'. **Warp/liquify detection is not implemented** (both prototypes failed; no issue is emitted, nothing in the report may claim warp detection).
  Generator-made faces are themselves unusually smooth (noise SD ~0.1-0.4 vs. added sensor noise), so dev faces are
  not valid negatives for smoothing.
* **Self-occlusion** uses MediaPipe's relative z (model-predicted, not measured); the jawline at strong yaw is a model
  guess. Ears are only checked heuristically (box lateral to the face oval).
* **Expression**: blendshape thresholds are set on a young, narrow-demographic neutral set (3DSK); smile sensitivity
  on London 'smiling' photos is 73% (many subtle closed-mouth smiles are not flagged). Gaze (`eyeLook*`) is flagged
  often on stylised dev faces.
* The per-region penalty weights (how much an issue reduces each region) are `[heuristic]` expert choices,
  except where they are driven by calibrated quantities (landmark-precision table, coverage fractions).


## 7. Files

* `engine/aesthetica/segment/`: `__init__.py`, `core.py` (segment, MaskSet), `models.py` (MediaPipe segmenters),
  `regions.py` (index polygons, derived regions, region->canonical mapping), `mesh.py` (oriented triangles, normals,
  normal rasterisation), `overlay.py` (debug overlays).
* `engine/aesthetica/quality/`: `__init__.py`, `assess.py` (orchestrator, overall label), `report.py` (QualityReport,
  DetectorResult, region combination, severity), `common.py` (Context/View: canonical and native grids, colour
  conversions, skin weights), `resolution.py`, `sharpness.py`, `noise.py`, `compression.py`, `exposure.py`,
  `lighting.py`, `expression.py`, `eyes.py` (two-source eye state), `occlusion.py`, `view.py`, `integrity.py`,
  `thresholds.yaml`, this README.
* `engine/aesthetica/quality/calibration/` (dev only): `sweeps.py` (all experiments), `sources.py`, `harness.py` +
  `harness_render.cjs` (read-only use of validation/harness), `devdetect.py`, `overlays.py`, `real_eval.py`
  (real-photo false-positive run; stores metrics only, no images), `warp_experimental.py` (disabled prototypes).
* Tests: `engine/tests/test_quality.py`, `engine/tests/test_segment.py` (22 tests; model-dependent tests skip when
  models are absent).
* `engine/REQUIREMENTS_quality.txt` (no new runtime dependency), `data/dev_faces/quality_sfhq_t2i/` + SOURCES.md entry.
* Outputs (git-ignored): `validation/out/quality_dev/` (calib/, overlays/, renders/, example_report.json).


## 8. Proposed contract additions (for the coordinator)

1. `QualityIssue.region_weights: dict[str, float]` - the per-region penalty each issue applies (currently returned
   separately as `QualityReport.region_penalties[issue_id]`). Downstream (measure, guidance) can then weight
   evidence per measurement instead of re-deriving it.
2. `QualityReport` (defined in `quality/report.py`) as a contract type with fields `issues, metrics,
   region_reliability, expression, overall_label, region_penalties, face_detected, version`, and `to_dict()`.
3. `QualityIssue.detection` may need `"not_assessable"` at the detector level (used in `metrics[...]["detection"]`,
   never on issues) - or document that metrics use a superset of `DETECTION_KINDS`.
4. Segmentation contract: `segment()` returns a `MaskSet` (read-only Mapping; full-size arrays on access, plus
   `roi`, `roi_mask()`, `resample()`) - propose documenting that masks may be lazily materialised, and the extra
   keys `hair_segmenter`, `eye_open_r/l`, `mouth_aperture`, `under_eye_r/l`, `jaw_zone`, `jawline_band`,
   `hairline_band`, `neck`, `face_oval` (region-to-canonical mapping in `segment/regions.py: REGION_TO_CANONICAL`).
5. Issue-type vocabulary used here (for guidance/recommend): `integrity.{blur,motion_blur,noise,compression,
   recompression,screenshot,upscaling,landmark_precision,retouch,edited}` (no `integrity.warp`: not implemented), `resolution.low`,
   `exposure.{over,under}`, `light.{harsh,harsh_side,overhead,from_below,under_eye_shadow,specular,colour_cast,
   backlit}`, `expression.{smile,broad_smile,open_mouth,lips_pursed,eyes_closed,squint,brow_raise,frown,asymmetric,
   gaze_off,eye_state_uncertain}`, `occlusion.{hair,facial_hair,glasses,object,cropped,self,ears}`, `pose.{yaw,pitch,roll}`,
   `camera.close_distance`, `view.profile_not_visible`, `colour.{saturation,grayscale}`, `framing.{tight,
   multiple_faces}`, `face.{not_detected,implausible_landmarks}`. Mapping to the photography spec's catalogue (ROBUSTNESS_SPEC_DRAFT Part a):
   I01 camera.close_distance, I05-I07 pose.*, I08-I13 expression.*, I14-I16 occlusion.*, I17 resolution.low /
   integrity.landmark_precision, I18 integrity.blur/motion_blur, I19 integrity.compression, I20 integrity.upscaling,
   I21 integrity.noise, I22 exposure.*, I23 light.harsh*, I24 light.colour_cast, I25 integrity.retouch, I26
   (I26 warp: not implemented), I27 resolution.low_texture, I31 framing.multiple_faces / occlusion.cropped. Not implemented:
   I02/I03 (intrinsics/off-centre: geometry team), I28 portrait mode, I29 mirrored image, I30 posture, I32 makeup,
   I33 HDR.
6. `ImageInput.exif` keys produced by io and consumed here: `file_format, jpeg_quality_estimate, jpeg_subsampling,
   decode_scale, orientation, make, model, software, editing_software, beauty_app` - propose listing them in §3.

