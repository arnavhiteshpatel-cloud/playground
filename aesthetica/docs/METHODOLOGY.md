# Aesthetica — Aesthetic Methodology (v0.1.0)

Owner: Team 9 (Aesthetic Methodology). Date: 2026-12-02. Status: first validated edition.
Code: `engine/aesthetica/aesthetics/` · Policy: `registry/aesthetic_model.yaml` · Fitted parameters:
`registry/aesthetic_model_params.json` · Experiments: `research/methodology/` (scripts + `results/*.json`) ·
Tests: `engine/tests/test_aesthetics.py`. Binding decisions: D-011, D-012, D-013 (`docs/DECISIONS.md`); review
`research/reviews/review_wave1.md` F-01–F-03.

Every number in this document was computed in this project from the files named; nothing is quoted from memory.
Literature effect sizes come from `research/science/REPORT.md` (Team 2). Rater-level data and dataset images stay
in git-ignored `data/`; only aggregate statistics and fitted parameters are committed.

---

## 0. Summary

* **What the number means.** The overall score is an estimate of the *position of this face's average rating by a
  named rater panel among that panel's reference faces of the user-selected sex presentation*, shown on the
  convention `score10 = 5 + z` (5 = median reference face, 1 point = 1 SD of panel-average ratings). It is not a
  property of the person, not a prediction of any individual's opinion, and not a population percentile.
* **Reference.** Two panels, kept separate and linked only by within-panel standardisation: the Face Research Lab
  London Set (100 adults 18–54, 2,324 adult online raters) and the 3DSK set (100 adults 18–33, 200 raters per face
  sex). Within sex: 98 female and 102 male reference faces. Young, mostly white, mostly UK/European raters.
* **Predictability ceiling.** A single new rater agrees with the panel average at r = 0.52–0.61 (leave-one-rater-
  out, four panels). The panel averages themselves are reliable (split-half 0.99+), so a model *could* in principle
  match the panel average far better than it can match any one person.
* **Selected method** (see §6): see §5–§6 for the candidate table and the selection rule.
* **Uncertainty** is reported as separate components — model (held-out residual), measurement (Monte Carlo over
  landmark noise + embedding jitter), photo conditions, missing components — plus, never mixed in, the spread of
  individual raters' opinions.
* **Tiers.** Aesthetica's own convention (D-012): integer-rounding bins of the 5 + z scale with neutral labels and
  community labels alongside; displayed range capped at ±2 SD (top/bottom ~2 %) because ~100 faces per sex cannot
  resolve more; tier probabilities always shown, with the most likely tier and the plausible range (D-011).

---

## 1. Estimand and reference population

### 1.1 Estimand
For a face photographed frontally with a neutral expression, the target is

  `z = (panel mean rating of the face − mean of the panel's face means) / SD of the panel's face means`,

computed within one rating panel (dataset × face sex). The display value is `score10 = 5 + z`. The estimate is
what the model predicts this z would be if the panel had rated the user's photo, i.e. the expected panel
position (a conditional mean). Because it is a conditional mean, point estimates cluster closer to 5 than true
positions do (regression to the mean); this is calibration, not deflation. The interval and the tier
probabilities carry the remaining uncertainty.

### 1.2 Reference panels (named in the UI)
| Panel | Faces (strict mode) | Raters | Rating context |
|---|---|---|---|
| London (Face Research Lab London Set, CC BY 4.0) | 98 rated faces after excluding ids 031/135 (no recorded age): 48 F, 52 M; ages 18–54 (17 faces ≥ 35); dataset ethnicity labels: 69 % white | 2,324 online raters aged 18–88 (189 raters aged 17 excluded, review F-02), 1,552 F / 955 M before exclusion | every rater rated all 102 faces (mixed sex), 1–7 |
| 3DSK (OSF a3947, CC BY 4.0, local use only) | 100 faces: 50 F, 50 M; ages 18–33; Central European source | 200 raters per face sex (100 F / 100 M), aged 18–41 | 50 same-sex faces per rater, 1–7 |

The two panels share no raters and no faces, so their raw scales are not linked (review F-02). Linking used
here is the weakest defensible one: each panel is standardised to z within (panel, face sex) and the two
panels are treated as two samples of the same kind of population (young adults, frontal studio photos). This
assumption is untestable with these data; it is made visible by (i) reporting the user's percentile separately
for each panel, and (ii) the cross-panel validity check (train on one panel, test on the other; §5.4). No
linking study (one panel re-rating faces of both sets) exists; it is the first item in §11.

### 1.3 Sex presentation
The reference is chosen from the user-selected `sex_presentation` and never inferred. `female` and `male` select
the female or male reference faces and sex-specific model parameters. **`unspecified` withholds the numeric score**
(with qualitative observations, photo feedback and descriptive measurement positions still returned), because the
estimand is defined only within a same-sex reference and a mixed reference would require either inferring sex or
comparing ratings across differently-rated face sexes. The app may let the user view either reference (two calls).

---

## 2. Data and feature extraction (Task 1)

* Images: London neutral-front (102), smiling-front (102), four 3/4 views (408) and 3DSK neutral-front (100) —
  712 images; profiles (204) were not processed (no frontal-equivalent information; the score is defined only for
  frontal-equivalent photos).
* Extraction (`research/methodology/extract_features.py`): the engine's own per-input stages, exactly as
  `pipeline._analyze_input` runs them (load → detect with TTA 8 → camera pose + normalisation → segmentation →
  quality → registry measurements), plus skin statistics (`aesthetics/skin.py`). Cached per image in
  `data/derived/features/` (landmarks, TTA samples, pose, quality metrics, region reliability, measurements, skin).
* Embeddings (`embed.py`): DINOv2-small and SigLIP-B/16 (both Apache-2.0, ONNX, onnxruntime CPU) of a
  landmark-aligned 224 px crop ("loose": head incl. hair, eye distance 0.22 × crop; "tight": face interior, 0.36 ×
  crop), averaged over the original and the mirrored crop.
* Failures: see §5.0.

---

## 3. Rater modelling and the predictability ceiling (Task 2)

`research/methodology/rater_model.py` → `results/rater_model.json`. Two-way random-effects ANOVA on the complete
rater × face matrix of each panel (bootstrap over raters and faces for CIs).

| Panel | raters × faces | face share | rater (leniency) share | interaction + noise | ICC(3,1) [95 % CI] | ICC(2,k) | split-half of panel mean |
|---|---|---|---|---|---|---|---|
| London female | 2,324 × 48 | 0.24 [0.16, 0.32] | 0.31 | 0.45 | 0.35 [0.25, 0.44] | 0.999 | 0.999 |
| London male | 2,324 × 52 | 0.16 [0.10, 0.19] | 0.37 | 0.47 | 0.25 [0.18, 0.30] | 0.998 | 0.999 |
| 3DSK female | 200 × 50 | 0.21 [0.14, 0.27] | 0.27 | 0.52 | 0.29 [0.20, 0.36] | 0.982 | 0.988 |
| 3DSK male | 200 × 50 | 0.18 [0.12, 0.23] | 0.33 | 0.49 | 0.27 [0.20, 0.34] | 0.978 | 0.988 |

**Ceiling for individuals.** Leave-one-rater-out correlation between a rater's ratings and the mean of all other
raters (across faces): mean r = 0.61 (London F), 0.52 (London M), 0.54 (3DSK F), 0.53 (3DSK M); interquartile
range ≈ 0.43–0.71. This is what a *perfect* predictor of the panel mean would achieve against a new individual,
and matches the theoretical c / √(c + (1−c)/N) with c = ICC(3,1) (0.59 / 0.50 / 0.53 / 0.51). It is estimated
here directly from the reference rating matrices, not quoted: it is specific to these homogeneous young-adult,
within-sex face sets and would be higher for face sets that vary more in age or ethnicity (review_science F4).
The ratings are single-occasion, so stable private taste and momentary inconsistency cannot be separated; the
individual band below includes both. Predicting single ratings from the panel mean leaves a mean absolute error of
1.06–1.14 rating points on the 1–7 scale (0.77–0.83 when the rater's leniency is known).

**Ceiling for the panel mean.** Split-half reliability of the panel means is 0.988–0.999, so the maximum
attainable correlation of any model with the panel mean is ≈ 0.99. Model accuracy is reported against this.

**Rater sex.** Male and female rater sub-panels' face means correlate r = 0.96–0.985 in all four panels.

**Distribution.** Panel-mean z values are compatible with normality (Shapiro–Wilk p = 0.83, 0.34, 0.74, 0.67
per panel; pooled within sex p = 0.90 female, 0.42 male; skew 0.23 / 0.17), which justifies `5 + Φ⁻¹(p) ≈ 5 + z`
as a display mapping.

**Individual-rater band (subjectivity, reported separately).** Each rater's own ranking of the faces was converted
to a mid-rank percentile and to the same scale (`5 + Φ⁻¹(p)`), and regressed on the consensus z. Individual
raters' placements are shrunk toward 5 (slope ≈ 0.45–0.55) and widely spread (residual SD ≈ 0.70–0.72 points).
The assessment reports the 10th–90th percentile of individual placements for the estimated position
(`overall.individual_rater_range`, coefficients per sex in the params file); e.g. for a face at the panel median,
individual raters typically place it between ≈ 4.1 and ≈ 5.9. This band does not shrink with better photos.

---
## 4. Candidate methodologies and evaluation protocol (Task 3)

### 4.1 Candidates (`research/methodology/evaluate.py`)
| Id | Description | Fitted parameters |
|---|---|---|
| (a) `a_community_ideals` | Additive community-ideal ratio score: for 9 community metrics with claimed ideal ranges (canthal tilt, ESR, fWHR, midface ratio, chin/philtrum, bigonial/bizygomatic, mouth/nose, lip ratio, eye aspect; ranges from `registry/measurements.yaml community_claimed_ideal`, converted to the registry definitions) 0 inside the range, −distance/SD outside, plus −max(0, z asymmetry); equal-weight mean | 2 (linear calibration per sex) |
| (b) `b_prior_*` | Literature-prior composite: z-scored typicality (−0.37), female sex-typicality (−0.24 on the male-axis; 0 for men), adiposity composite (−0.35), skin evenness composite (−0.40), asymmetry (−0.10). Weights = zero-order effect sizes from Team 2 (Rhodes 2006; Kleisner 2023; de Jager 2018; Matts 2007); variants without skin and with 3D (MediaPipe x,y,z) alignment. Evaluated as the requested literature-prior baseline only: D-015 forbids literature effect sizes as product weights (they are upper bounds from rated/manipulated traits, review_science F3) and makes adiposity and symmetry descriptive | 2 (linear calibration per sex) |
| (c) `c_interp_*` | Within-sex ridge over ALL interpretable components (typicality, sex-typicality, 4 adiposity proxies, 4 skin terms, asymmetry, 7 feature-proportion ratios; linear; + squared terms; without skin; + 12 face-space PCs); `c_facespace_pcs`: ridge on 12 Procrustes shape PCs only. Run before D-015; kept as evidence of how much the now-excluded families add | ridge, α by leave-one-out GCV inside each training fold |
| (c′) `c_elig_*` | D-015-eligible interpretable model: female — typicality, sex-typicality + its square (saturation); male — typicality only; optional skin-evenness family (4 terms, both sexes); 2D or 3D alignment | ridge per sex, α by LOO GCV |
| (d) `d_*` | Image-embedding ceiling models: ridge on DINOv2-small or SigLIP-B/16 embeddings (loose/tight crop), within sex or pooled across sexes with a sex indicator (target always within-sex z) | ridge, α by LOO GCV |
| (e) `e_hybrid_elig_dinov2` | Stacking of (d) DINOv2 pooled loose and (c′) with skin, weights fitted on inner-fold (3-fold) out-of-fold predictions | ridges + 3 stacking weights |

### 4.2 Protocol
* Unit = face; one neutral-front photo per face; 200 faces (98 F, 102 M). Subject-grouped, stratified
  (panel × sex) 10-fold CV repeated 5× (2× for the expensive hybrids); every fitted quantity — reference mean
  shapes, sex axis, PCA, z-scoring statistics, ridge α, stacking weights — is estimated inside the training
  folds only.
* Metrics on the averaged out-of-fold predictions: Pearson r (bootstrap 95 % CI over faces), Spearman ρ, MAE in
  score10 points, calibration slope (regression of target on prediction; 1 = calibrated), mean bias, and 80 %
  interval coverage with the interval SD taken from the out-of-fold residuals of the *other* folds.
* Within sex and pooled; per panel; cross-panel transfer (train London → test 3DSK and the reverse, within-sex
  models refit on the training panel only).
* Same-person stability on London's other photos (§5.5), photo-jitter measurement noise (§5.6), interactions
  (§5.3), residual audit by group (§8).
* Multiple comparisons: 16 candidates are compared descriptively; the selection rule was fixed in advance:
  choose the simplest model whose pooled held-out r is within the CI of the best model **and** whose cross-panel
  transfer does not collapse; interactions require a Bonferroni-adjusted CI.

<!-- RESULTS_PLACEHOLDER -->

---

## 7. Implementation specification (`aesthetics.assess`)

### 7.1 Inputs and eligibility
`assess(measurements, inputs_summary, options)` uses the inputs flagged `selected` (else all inputs with
landmarks). An input is **eligible for scoring** only if all hold (`registry/aesthetic_model.yaml → withholding`):
* face landmarks present; off-axis head angle ≤ 20° (view class frontal / near-frontal) and |pitch| ≤ 20°;
* expression state in {neutral, smile_closed, smile} (smiling adds a condition term, §7.4); other states
  (eyes closed, mouth open, frown, …) are not scored;
* quality label not `insufficient`; no `critical` integrity issue.
Ineligible inputs are listed with reasons in `limitations` and the trace.

### 7.2 Components
Computed per eligible input (`aesthetics/shape.py`, `assess.py`):

**Scored families** (eligibility from the literature and binding decisions; weights fitted on the rated reference
faces with held-out validation — never transcribed from the literature, D-015):

| Family (component id) | Sexes | Inputs | Computation |
|---|---|---|---|
| `typicality` | F, M | landmarks (78 stable mesh points incl. the jaw contour; 2D image x,y) | full Procrustes distance × 100 to the same-sex reference mean shape (GPA of the reference faces) |
| `sex_typicality` | F only | landmarks | projection of the Procrustes tangent coordinates on the reference male-minus-female mean axis (+ = more male-typical), linear + centred square (saturation). Male faces: descriptive only (masculinity effects are method/culture dependent; null in our data, r = −0.02) |
| `skin_evenness` | F, M (hybrid mode only) | `aesthetic_features.skin` | band-pass SD of L*, a*, b* on cheek / forehead / chin patches after illumination removal (`aesthetics/skin.py`); mean skin colour (tone) is stripped before it reaches the model |
| `holistic_appearance` | F, M (hybrid mode only) | `aesthetic_features.embedding` | DINOv2-small embedding of the aligned loose crop → ridge |

**Descriptive only** (reported in `regions` as positions among the reference faces, never scored, never a weakness
driver or recommendation trigger): facial adiposity proxies (fWHR, facial index, bigonial/bizygomatic, the
width-to-height / cheek-to-jaw / perimeter-to-area / lower-face-width proxies) — D-015, because the literature
"optimum" for female faces straddles the underweight threshold and rests on small samples of rated adiposity;
symmetry and canthal tilt (D-015; review_science F6, F8); feature-proportion ratios (lip fullness, eye size, nose
width, chin/jaw) because they are proxies of the sex-typicality family (review_science F10). The family redundancy
map is stored in the params file (`redundancy_map`): no proxy is ever scored next to its family. The holistic image
model cannot be prevented from responding to facial fullness, symmetry or feature proportions implicitly; it is
reported as one undifferentiated component and never used to name such features as weaknesses.

No absolute (mm) measurement is used anywhere (D-013). Each component is standardised with the reference
faces' within-sex mean and SD (params file).

### 7.3 Model modes
* **hybrid** (when `inputs_summary[i].aesthetic_features.embedding` is present): `z = w_app · appearance_ridge +
  w_int · interpretable_ridge + c` with stacking weights fitted on out-of-fold predictions;
* **geometry** (no image features available): the within-sex interpretable ridge without skin terms.
Each mode carries its own held-out residual SD and its own validity gate per sex (§7.5).
Multiple eligible photos: mean of the per-photo estimates; their spread is added to the measurement term.

### 7.4 Uncertainty (all in score10 points = z units)
| Component | How it is obtained | Reported as |
|---|---|---|
| model | RMS of out-of-fold residuals of the selected model, per sex and mode (§5) | `uncertainty.components_sd.model` |
| measurement | Monte Carlo (48 draws) over landmark SDs (TTA SD floored at 1 % of the inter-ocular distance because TTA scatter under-states real landmark error) and measurement SDs, propagated through the components; plus the appearance-model jitter SD (§5.6) × `w_app`; plus between-photo spread | `components_sd.measurement` |
| photo conditions | inflation terms for smiling (from the London same-person neutral→smiling shift, §5.5), near-frontal 10–20°, close camera distance, suspected editing, occlusion, low resolution (`registry … uncertainty.inflation`) | `components_sd.photo_conditions` |
| missing components | a missing component contributes the reference mean (z = 0, never unfavourable) and its prior variance coef² | `components_sd.missing_components` |
| *rater subjectivity* | individual-rater band (§3), **not** added | `overall.individual_rater_range` |

Total SD = √(sum of the first four variances). The 80 % interval is ±1.2816 SD. `uncertainty.dominant` and
`retake_photos_would_help` (true only if measurement + conditions + missing > 50 % of the variance) drive the
message: "retake photos" is shown only when the photo/measurement terms dominate; otherwise the text says the
estimate cannot be narrower than ±(1.28 × model SD) even with perfect photos (D-011, review F-01).

### 7.5 Withholding rules (numeric score = null, `withheld_reason` set, qualitative output kept)
1. `sex_presentation` = unspecified (§1.3).
2. No eligible frontal-equivalent photo (§7.1).
3. **Validity gate:** the model mode in use must have a held-out (cross-validated) correlation whose 95 % CI lower
   bound is ≥ 0.20 for the selected sex; otherwise a number would be close to noise.
4. **Extreme uncertainty:** 80 % interval wider than 3.2 points (it would cover most of the displayable range).
5. Methodology parameters missing.
In every withheld case the output still contains components (with contributions where computable), photography
points, descriptive measurement positions (`regions`) and limitations.

### 7.6 Score, percentiles, display precision
* `overall.score` = `5 + ẑ`, capped to the panel's measurable range [3.0, 7.0] (±2 SD, bottom/top ~2 %); values
  beyond are reported as "above/below the reference panel's measurable range", never as extrapolated
  percentiles. `overall.interval` is capped the same way, with `interval_beyond` flags.
* Precision: JSON values have one decimal; `display_text` rounds the point estimate to 0.5 because the total
  SD is ≥ 0.6 points in every mode (§5), so finer resolution would signal precision the method lacks.
* Percentiles: `overall.reference_percentiles.{london,3dsk}` = empirical mid-rank position of ẑ among that
  panel's reference faces of the same sex, capped to 2–98 %, worded "In the London panel (48 female reference
  faces), about 63 % of faces received a lower panel-average rating than this estimate."

### 7.7 Tiers (Aesthetica convention v1, D-012) and how uncertainty affects them
Bands are the integer-rounding bins of the 5 + z display scale; community tier order and names are mapped onto
them; band edges are *not* taken from any forum post.

| Tier id | Neutral label (default) | Community label (shown alongside) | score10 | Reference percentile (by construction) |
|---|---|---|---|---|
| lower_range | Lower part of the reference range | — (bottom-band terms never shown) | < 3.5 | < 6.7 % |
| below_average | Below average | LTN / LTB | 3.5–4.5 | 6.7–30.9 % |
| average | Average | MTN / MTB | 4.5–5.5 | 30.9–69.1 % |
| above_average | Above average | HTN / HTB | 5.5–6.5 | 69.1–93.3 % |
| very_attractive | Very attractive | Chadlite / Stacylite | 6.5–7.0 | 93.3–97.7 % |
| above_range | Above the reference panel's measurable range (top ~2 %) | — (higher community tiers are not resolvable and never assigned) | ≥ 7.0 | > 97.7 % |

Meaning of a tier: "the panel would most likely place this face's average rating in this band of its reference
faces". Tier probabilities = mass of the normal predictive distribution N(5 + ẑ, SD_total²) in each band; they
always sum to 1 and are always returned. Display rule (D-011): a single tier if P ≥ 0.6; an adjacent-pair
boundary label if two neighbours together ≥ 0.8; otherwise "Most likely <tier> (P %); plausible range <tier>
to <tier>" (the tiers touched by the 80 % interval). There is no blanket "indeterminate" label.

### 7.8 Strengths, weaker points, interactions, sensitivity, regions
* Strengths / weaker points come from the scored component contributions (score points vs a reference-average face)
  with |contribution| ≥ 0.12, only for families with support in our reference data for that sex (§5.2;
  `family_support` in the params file); sex-typicality is never listed for male faces; adiposity, symmetry and
  canthal tilt never appear (D-015). Categories: `anatomy`
  (shape families), `grooming` (skin evenness), `expression` (smiling photo), `photography` (quality issues of
  severity ≥ moderate: camera distance, lighting, pose, occlusion, filters, resolution, blur, exposure, noise,
  compression). Each item carries the evidence class, basis ids and a confidence label (moderate only if the
  family is supported and |contribution| ≥ 0.24). Wording never gives weight advice and never calls distinctive
  features defects.
* `interactions`: only interactions retained by the held-out test of §5.3.
* `sensitivity`: per-component contributions, dominant component, uncertainty SDs and variance shares, condition
  terms, missing-data policy.
* `regions` (popped into the top-level result by the pipeline): descriptive, evidence-class-1 positions of each
  unit-free registry measurement among the reference faces of the selected sex (5/25/75/95 % bands), never
  compared with "ideals".

### 7.9 Proposed contract addition (needs the core pipeline team)
The hybrid mode needs the image. `aesthetics.input_features(img, face, masks)` returns
`{"embedding": [768 floats] | null, "skin": {...} | null, "appearance_model", "errors"}` (never raises; skin tone is
stripped before returning). Proposed wiring: in `pipeline._analyze_input` after segmentation,
`rec["aesthetic_features"] = ctx.run("aesthetics", iid, "aesthetics", "input_features", img, face, rec["masks"])`,
and in `_input_json`: `entry["aesthetic_features"] = rec.get("aesthetic_features")`. Model file:
`models/aesthetics/dinov2_small.onnx` (Xenova/dinov2-small `onnx/model.onnx`, Apache-2.0, SHA-256
`83141175ec78b4ff9a2bb58a4c7c264ba0054d1c2e122e5a8114b79a8d4179ea`, 88.5 MB) + `onnxruntime` (macOS arm64
wheels exist). Until wired, every analysis runs in geometry mode.

---

## 9. Limitations (also emitted in `assessment.limitations`)
1. **Narrow reference.** ~100 faces per sex, studio photos, ages 18–54 with only 17 faces ≥ 35 and 3 ≥ 45, 69 %
   white in London and an apparently all-white Central European 3DSK set; raters are young online panels. The
   estimate says how *these* panels rated *these kinds* of photos. Users outside this range (older, other
   ethnicities, other cultural contexts) get an extrapolation; the residual audit (§8) cannot rule out bias for
   groups with ≤ 8 faces.
2. **Unlinked panels.** London and 3DSK are joined only by within-panel standardisation (§1.2).
3. **Limited predictability.** Even the best model leaves most panel-to-panel variation unexplained (§5); intervals
   are wide by necessity and tiers are rarely certain.
4. **Individuals disagree.** A single person's opinion correlates only ~0.5–0.6 with the panel average.
5. **Photo dependence.** Reference photos are standardised studio images; phone photos differ in distance, lens,
   lighting, processing and expression. Condition terms widen the interval but are partly heuristic (only the
   smiling term and the jitter term are measured here).
6. **Image model opacity.** The holistic component also responds to hair, grooming, expression and photographic
   style; it cannot be decomposed into named features and is reported as one component.
7. **Measurement noise floors.** TTA landmark SDs under-state real landmark error; the Monte Carlo uses a 1 % IOD
   floor that is a judgement, not a validated value.
8. **Not a health, worth or dating-outcome measure.** Attractiveness ratings are not health indicators (Team 2
   §15); none of the outputs should be read that way.

## 10. Reproduction
```
.venv/bin/python research/methodology/extract_features.py --workers 3      # Task 1 cache (data/derived/features)
.venv/bin/python research/methodology/embed.py                             # embeddings (data/derived)
.venv/bin/python research/methodology/rater_model.py                       # Task 2 -> results/rater_model.json
.venv/bin/python research/methodology/univariate.py                        # prior check -> results/univariate.json
.venv/bin/python research/methodology/evaluate.py                          # candidates -> results/candidates.json
.venv/bin/python research/methodology/interactions.py                      # -> results/interactions.json
.venv/bin/python research/methodology/stability.py                         # -> results/stability.json
.venv/bin/python research/methodology/photo_jitter.py && … photo_jitter.py analyse   # -> results/jitter.json
.venv/bin/python research/methodology/audit.py                             # -> results/audit.json
.venv/bin/python research/methodology/fit_final.py                         # -> registry/aesthetic_model_params.json
.venv/bin/python -m pytest engine/tests/test_aesthetics.py
```
Dev models (git-ignored): `data/derived/models/{dinov2_small.onnx, siglip_b16_vision.onnx}`.

## 11. Open items
1. A linking study (one panel rates a mixed subset of London and 3DSK faces), and older / more diverse rated
   reference faces before any claim beyond young adults.
2. Wire `input_features` into the pipeline (§7.9) and ship the DINOv2 ONNX file; otherwise only geometry mode
   runs, and male faces are withheld in geometry mode (§5).
3. Validate the condition terms (camera distance, lighting, filters) on rated phone photos; until then they are
   documented heuristics.
4. Re-fit when the measurement team changes landmark definitions or gating (the component statistics depend on
   them); the params file records its provenance.
