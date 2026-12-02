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
* **Selected method (§6).** With image features: a SigLIP-B/16 image-embedding ridge on an exposure-normalised face
  crop (held-out r = 0.66 [0.58, 0.73] with the panel mean; female 0.74, male 0.57; MAE 0.59 points; cross-panel
  transfer r = 0.59 / 0.60; 80 % interval coverage 0.80), with interpretable families (typicality, female sex-typicality, female skin evenness) reported as
  explanatory components. Without image features: a 3-term (female) / 1-term (male) landmark model (r = 0.41 female;
  0.25 male → male scores withheld). Community-ideal ratio scoring (r = 0.19) and literature-weighted priors
  (0.26–0.33) were rejected; adiposity, symmetry and canthal tilt are descriptive only (D-015).
* **Honest size of the signal.** Against individual raters the selected model reaches r ≈ 0.30–0.46, i.e. 57–75 % of
  what a perfect panel-mean predictor achieves; the most likely tier is right for 50 % (female) / 39 % (male) of
  held-out faces, and the displayed plausible range contains the panel's tier for ~95 %.
* **Input quality and exposure (validation v2, adversarial audit v1).** Darkening a photo raised the plain model's
  score (median +0.38 at 0.15× exposure); exposure normalisation of the crop removes this (+0.02) with no accuracy
  loss. A calibrated input-quality term (blur, JPEG, resolution, noise, under/over-exposure, uneven light, colour
  casts) widens the interval as measured degradation grows, and the numeric score is withheld with specific retake
  guidance when the photo alone could move it by more than ~±0.45 points (§5.8).
* **Uncertainty** is reported as separate components — model (held-out residual), photo domain (measured cross-panel
  level shift: studio reference vs other photos), measurement floor, input quality (calibrated on degraded copies),
  photo conditions (expression, pose, …), missing components — plus, never mixed in, the spread of individual raters' opinions.
* **Fairness.** No detectable residual bias of the selected model by panel, sex, age band, ethnicity label, skin
  colour or skin-luminance tertile (exposure normalisation reduced a darker-third over-estimate from +0.15 to +0.06);
  inconclusive for groups with ≤ 13 faces. The geometry-only model over-estimates faces aged 35+.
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
(qualitative observations, photo feedback, guidance and the measurements themselves are still returned; positions relative to a reference panel are not, since no panel is selected), because the
estimand is defined only within a same-sex reference and a mixed reference would require either inferring sex or
comparing ratings across differently-rated face sexes. The app may let the user view either reference (two calls).

---

## 2. Data and feature extraction (Task 1)

* Images: London neutral-front (102), smiling-front (102), neutral 3/4 left/right (204) and 3DSK neutral-front
  (100) — 508 images used (plus 93 smiling 3/4 views extracted but unused, §5.0); profiles were not processed (the
  score is defined only for frontal-equivalent photos).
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
| (e) `e_hybrid_elig_siglip` | Stacking of (d) SigLIP pooled loose and (c′) with skin, weights fitted on inner-fold (3-fold) out-of-fold predictions | ridges + 3 stacking weights |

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

## 5. Results

### 5.0 Extraction
All 609 processed images were analysable (no detection failure; `data/derived/features/failures.jsonl` empty):
London neutral-front 102, smiling-front 102, neutral 3/4-left 102, neutral 3/4-right 102, 3DSK 100 (+ 93 London
smiling 3/4 views extracted before the run was stopped to free CPU; unused). Reference neutral photos were classified
neutral by the quality module in 93–94 % (the rest mild brow-raise / frown / lips-pursed / smile), which is why those
mild states remain scoreable (§7.1). The quality module flags `camera.close_distance` on most reference photos (its
iris-based distance is biased low, engine README); this adds a small condition term even on studio photos.

### 5.1 Candidate comparison (held-out; target = within-panel z; MAE in score10 points)
Repeated subject-grouped 10-fold CV (5 repeats; hybrids 2), N = 200 faces. 80 % coverage uses the out-of-fold
residual SD of the other folds (model term only). Transfer = trained on one panel, tested on the other.

| Candidate | pooled r [95 % CI] | ρ | MAE | calib. slope | 80 % cov. | female r [CI] | male r [CI] | London→3DSK r | 3DSK→London r |
|---|---|---|---|---|---|---|---|---|---|
| `a_community_ideals` | 0.19 [0.07, 0.31] | 0.16 | 0.79 | 0.73 | 0.80 | -0.03 [-0.18, 0.14] | 0.31 [0.13, 0.46] | 0.32 | 0.19 |
| `b_prior_geometry_only` | 0.26 [0.13, 0.38] | 0.21 | 0.78 | 0.85 | 0.80 | 0.29 [0.09, 0.46] | 0.23 [0.07, 0.38] | 0.06 | 0.34 |
| `b_prior_with_skin` | 0.30 [0.17, 0.42] | 0.25 | 0.78 | 0.88 | 0.80 | 0.40 [0.21, 0.54] | 0.18 [0.02, 0.33] | 0.10 | 0.36 |
| `b_prior_3d_alignment` | 0.33 [0.19, 0.45] | 0.24 | 0.77 | 0.89 | 0.80 | 0.40 [0.20, 0.55] | 0.23 [0.05, 0.40] | 0.25 | 0.37 |
| `c_interp_linear` | 0.29 [0.16, 0.41] | 0.24 | 0.78 | 0.84 | 0.81 | 0.43 [0.27, 0.57] | 0.05 [-0.11, 0.22] | 0.17 | 0.31 |
| `c_interp_quadratic` | 0.36 [0.24, 0.47] | 0.29 | 0.76 | 0.93 | 0.79 | 0.43 [0.25, 0.57] | 0.28 [0.10, 0.43] | 0.22 | 0.28 |
| `c_interp_no_skin` | 0.26 [0.12, 0.40] | 0.24 | 0.77 | 0.78 | 0.79 | 0.35 [0.15, 0.51] | 0.15 [-0.03, 0.32] | 0.18 | 0.33 |
| `c_facespace_pcs` | 0.22 [0.08, 0.35] | 0.18 | 0.78 | 0.72 | 0.77 | 0.34 [0.16, 0.51] | -0.09 [-0.27, 0.11] | 0.07 | 0.02 |
| `c_elig_geometry` | 0.28 [0.13, 0.41] | 0.25 | 0.77 | 0.95 | 0.81 | 0.36 [0.16, 0.53] | 0.18 [0.01, 0.34] | 0.17 | 0.30 |
| `c_elig_geometry_3d` | 0.34 [0.19, 0.46] | 0.25 | 0.76 | 0.93 | 0.82 | 0.41 [0.20, 0.56] | 0.25 [0.06, 0.42] | 0.26 | 0.32 |
| `c_elig_with_skin` | 0.33 [0.20, 0.44] | 0.20 | 0.77 | 0.90 | 0.81 | 0.49 [0.35, 0.61] | -0.13 [-0.31, 0.06] | 0.26 | 0.31 |
| `d_dinov2_loose_within_sex` | 0.50 [0.38, 0.60] | 0.49 | 0.68 | 1.00 | 0.80 | 0.60 [0.47, 0.71] | 0.37 [0.18, 0.54] | 0.29 | 0.17 |
| `d_dinov2_loose_pooled` | 0.56 [0.46, 0.64] | 0.55 | 0.65 | 0.98 | 0.81 | 0.63 [0.51, 0.73] | 0.47 [0.32, 0.61] | 0.50 | 0.34 |
| `d_dinov2_tight_pooled` | 0.50 [0.38, 0.60] | 0.47 | 0.69 | 0.97 | 0.81 | 0.63 [0.50, 0.73] | 0.34 [0.16, 0.51] | 0.41 | 0.26 |
| `d_siglip_loose_pooled` | 0.65 [0.56, 0.72] | 0.64 | 0.60 | 0.98 | 0.80 | 0.74 [0.65, 0.81] | 0.55 [0.40, 0.67] | 0.55 | 0.63 |
| `d_siglip_tight_pooled` | 0.63 [0.54, 0.71] | 0.61 | 0.61 | 1.08 | 0.82 | 0.75 [0.66, 0.82] | 0.51 [0.36, 0.64] | 0.57 | 0.57 |
| `d_siglipn_loose_pooled` | 0.66 [0.58, 0.73] | 0.65 | 0.59 | 1.12 | 0.80 | 0.74 [0.66, 0.81] | 0.57 [0.44, 0.69] | 0.59 | 0.60 |
| `e_hybrid_elig_siglip` | 0.64 [0.56, 0.71] | 0.63 | 0.60 | 0.95 | 0.79 | 0.74 [0.65, 0.81] | 0.54 [0.39, 0.67] | 0.57 | 0.62 |

Reading the table:
* **Geometry is weak.** The best landmark-only models reach r ≈ 0.33–0.36 pooled (female ≈ 0.4, male ≈ 0.25), and
  transfer across panels is 0.06–0.37. The D-015-eligible geometry model (`c_elig_geometry_3d`, 3 terms for women, 1
  for men) is as good as the 19-term models: the excluded families (adiposity, symmetry, feature proportions) add no
  reliable held-out accuracy. The community-ideal score (a) is the worst (pooled 0.19; female −0.03).
* **Literature-weighted priors (b)** work about as well as fitted geometry (0.26–0.33) — the direction of the
  literature is right, but D-015 forbids using its effect sizes as weights.
* **3D alignment** (MediaPipe x,y,z Procrustes) beats 2D image alignment in every geometry pair (CV and transfer),
  presumably by removing residual head rotation.
* **Image embeddings** are far stronger: SigLIP-B/16 loose crop r = 0.65 [0.56, 0.72] (female 0.74, male 0.55),
  calibration slope 0.98, and — decisive — it transfers across panels (0.55 / 0.63) where DINOv2 does not (0.50 /
  0.34). The loose crop (with hair) beats the tight crop for DINOv2 and equals it for SigLIP.
* **The hybrid** (SigLIP + eligible interpretable components incl. skin) is indistinguishable from SigLIP alone
  (0.64 vs 0.65).

Per panel (SigLIP, pooled CV): London r = 0.63 [0.50, 0.73], 3DSK 0.68 [0.56, 0.78]. **Cross-panel level shift:**
a single-panel model scores the *other* panel's photos lower in both directions (SigLIP mean bias −0.57 London→3DSK
and −0.96 3DSK→London; geometry −0.08 / −0.35; slopes 0.98 / 0.73). Real face differences would have opposite signs,
so this is a photo-domain effect; ranking transfers, level does not. Because every user photo is outside the studio
domain, the RMS of these biases enters the interval as `photo_domain` (0.79 appearance, 0.25 geometry).

**Against individual raters** (`results/individual_agreement.json`): SigLIP out-of-fold predictions correlate with
single raters at mean r = 0.44 / 0.42 (London / 3DSK female) and 0.27 / 0.31 (male), i.e. 72–78 % (female) and
53–58 % (male) of the ceiling set by a perfect panel-mean predictor (0.61 / 0.54 / 0.52 / 0.53); geometry reaches
25–50 % of that ceiling.

### 5.2 Literature priors checked on our data (`univariate.py`)
Pearson r with the panel z, features centred within panel, leave-one-out reference shapes; bootstrap CI; Holm
correction over 33 features within sex. Negative r for typicality / sex-typicality = closer to the average /
more feminine is rated higher.

| Feature (centred within panel) | female r [95 % CI] (Holm p) | male r [95 % CI] (Holm p) |
|---|---|---|
| typ | -0.33 [-0.50, -0.13] (0.024) | -0.24 [-0.39, -0.06] (0.488) |
| dimorph | -0.42 [-0.59, -0.20] (0.001) | -0.02 [-0.21, 0.16] (1.000) |
| adi:whr | -0.28 [-0.46, -0.06] (0.112) | -0.17 [-0.34, 0.01] (1.000) |
| adi:cjwr | 0.37 [0.17, 0.55] (0.005) | -0.13 [-0.31, 0.07] (1.000) |
| adi:lfw | -0.37 [-0.56, -0.12] (0.005) | 0.05 [-0.13, 0.24] (1.000) |
| m:fwhr | -0.26 [-0.48, -0.00] (0.441) | -0.28 [-0.45, -0.06] (0.438) |
| m:facial_asymmetry_index | 0.01 [-0.21, 0.25] (1.000) | -0.20 [-0.41, 0.04] (1.000) |
| skin:L_mid_sd | -0.38 [-0.52, -0.21] (0.004) | -0.01 [-0.20, 0.18] (1.000) |
| skin:a_mid_sd | -0.45 [-0.58, -0.32] (0.000) | -0.20 [-0.35, 0.02] (1.000) |
| skin:a_coarse_sd | -0.32 [-0.47, -0.16] (0.036) | -0.03 [-0.23, 0.16] (1.000) |
| skin:L_fine_sd | -0.31 [-0.47, -0.16] (0.039) | -0.06 [-0.22, 0.12] (1.000) |
| m:canthal_tilt_deg | 0.34 [0.16, 0.50] (0.016) | -0.05 [-0.25, 0.16] (1.000) |
| m:eye_to_face_width_ratio | 0.25 [0.02, 0.43] (0.476) | 0.33 [0.13, 0.52] (0.104) |
| m:lip_fullness_ratio | 0.10 [-0.09, 0.31] (1.000) | 0.07 [-0.14, 0.27] (1.000) |
| m:facial_index | -0.04 [-0.27, 0.18] (1.000) | 0.31 [0.10, 0.48] (0.181) |
| age | -0.31 [-0.46, -0.12] (0.044) | -0.26 [-0.41, -0.07] (0.287) |

The literature's direction replicates for typicality (both sexes), female femininity, female skin evenness, and
the female adiposity proxies; male sex-typicality and symmetry are null (as Team 2 and review_science expect).
Only female typicality, sex-typicality and skin terms survive Holm correction; male typicality is "weak" (CI excludes
0, Holm does not) — these labels are stored as `family_support` and gate strengths/weaker points. Effect sizes are
modest (|r| ≈ 0.25–0.45) and consistent with review_science F3 (measured traits give smaller effects than rated ones).

### 5.3 Interactions (`interactions.py`)
Eight pre-specified products (typicality × sex-typicality, × lower-face width, × skin, × asymmetry; sex-typicality ×
lower-face width, × skin; lower-face width × skin; lip fullness × lower-face proportion as a lower-lip × chin proxy)
were added one at a time to the full interpretable ridge; paired repeated CV, Bonferroni-adjusted (16 tests)
bootstrap CI of the MSE gain. One passed: sex-typicality × lower-face width for male faces (3 % MSE gain, adjusted CI
0.0008–0.059; more male-typical shape went with lower ratings only when the lower face was fuller, r = −0.34 vs
0.08). It involves an adiposity proxy, so D-015 excludes it. **No interaction is in the shipped model**, and
`assessment.interactions` is empty by design; literature interactions are not asserted for individual users.

### 5.4 Cross-panel validity check (panel linking, review F-02)
See the transfer columns of §5.1: the selected appearance model ranks the other panel's faces at r = 0.55 [0.40,
0.69] (London→3DSK) and 0.63 [0.50, 0.73] (3DSK→London), supporting that the two within-panel scales measure a
shared construct; their levels do not transfer (above), which is why percentiles are reported per panel and a
photo-domain term is added. This is a validity check, not a linking study.

### 5.5 Same-person stability (London; models trained on neutral-front photos of other people)
| Model | photo | r(same person, vs neutral-front prediction) | mean shift | RMS shift | r with panel z |
|---|---|---|---|---|---|
| `c_elig_geometry_3d` | sf | 0.78 | -0.44 | 0.58 | 0.30 (neutral front: 0.31) |
| `c_elig_geometry_3d` | nl3 | 0.72 | -0.76 | 0.81 | 0.27 (neutral front: 0.31) |
| `c_elig_geometry_3d` | nr3 | 0.75 | -0.80 | 0.85 | 0.20 (neutral front: 0.31) |
| `d_siglip_loose_pooled` | sf | 0.88 | +0.10 | 0.39 | 0.59 (neutral front: 0.60) |
| `d_siglip_loose_pooled` | nl3 | 0.75 | +0.19 | 0.59 | 0.57 (neutral front: 0.60) |
| `d_siglip_loose_pooled` | nr3 | 0.72 | +0.15 | 0.62 | 0.55 (neutral front: 0.60) |
| `e_hybrid_elig_siglip` | sf | 0.89 | +0.07 | 0.37 | 0.60 (neutral front: 0.60) |
| `e_hybrid_elig_siglip` | nl3 | 0.65 | -0.22 | 0.73 | 0.51 (neutral front: 0.60) |
| `e_hybrid_elig_siglip` | nr3 | 0.59 | -0.40 | 0.88 | 0.47 (neutral front: 0.60) |

Smiling photos move the SigLIP estimate little (r = 0.88 with the neutral-photo estimate, mean +0.10, RMS 0.39) and
the geometry estimate more (RMS 0.58, mean −0.44); these RMS values are the `smiling` condition terms. At ~36–45°
yaw the geometry estimate collapses toward a constant shift (−0.8) and the hybrid degrades (RMS 0.73–0.88) while
SigLIP alone stays closer (RMS 0.59–0.62) — the reason for the frontal-equivalent gate (≤ 20°) and one reason for
choosing SigLIP alone over the hybrid.

### 5.6 Measurement / photo-processing uncertainty (`photo_jitter.py`)
60 reference photos × 6 perturbed copies (gamma, gain, white balance, 0.45–1× downscale, ±4° rotation, ±4 % shift,
blur 0–1.5 px, JPEG 55–95; landmarks re-detected). SigLIP prediction: within-photo SD 0.13 (p90 0.18), **mean shift
−0.20** versus the original (blurred copies −0.24, unblurred −0.15) — degraded copies are scored lower; RMS deviation
0.30 is used as the appearance-mode measurement SD. Geometry components moved by 2–8 % of their between-face SD.

### 5.7 Tier behaviour on held-out faces (`tier_eval.py`)
SigLIP, studio photos (model + measurement terms only): the most likely tier equals the panel's actual tier for 49 %
of female and 41 % of male faces (always answering "Average" would give 36 % / 33 %); the actual tier lies in the
displayed plausible range for 95 % / 93 %; 80 % intervals cover 85 % / 83 %; displays are "boundary" for 52 % of
female faces and "most likely + range" otherwise. With the shipped photo-domain term (for phone photos) intervals widen
to 2.8 (F) / 3.0 (M) points, coverage on studio photos becomes 96 % (conservative by construction) and almost every
display is "most likely + range" spanning ~4 tiers. Geometry mode: most-likely-tier accuracy 36 % / 35 %, no better
than always answering "Average".

### 5.8 Input quality, exposure and same-person coverage (validation v2 and adversarial audit v1 follow-up)
Findings that triggered this: on degraded copies of the same photo the score shifted (up to 1.5 points) while the
interval did not widen and the score was never withheld; darkening a photo raised the score.

**Exposure normalisation** (`appearance.exposure_normalise`, `expnorm_v1`): the aligned crop is rescaled in *linear*
light by one gain so that the median luminance of the cheek + forehead skin equals 0.40 (the reference median;
London 0.31, 3DSK 0.50). Sweep on 40 reference photos (`exposure_test.py`, whole image scaled in linear light,
landmarks fixed): plain model median shift +0.38 (RMS 0.43, max 0.83) at 0.15× exposure and +0.18 at 0.3×
(slope −0.07 points per stop: darker → higher); normalised +0.02 (RMS 0.14) and 0.00 (RMS 0.02), slope +0.02.
Strong over-exposure (2.5×, clipping) still shifts both (RMS 0.39 plain, 0.32 normalised): clipped detail cannot be
recovered, so it is handled by the quality term. Re-trained on normalised crops the model is at least as accurate
(r = 0.66 [0.58, 0.73] vs 0.65), the cross-panel level shift shrinks (−0.46 / −0.66 vs −0.57 / −0.96), smiling-vs-
neutral agreement improves (r = 0.91, RMS 0.28 vs 0.88, 0.39) and the darker-skin-third residual drops (§8) — so it
was adopted. Because the normalisation also equalises skin lightness, skin tone cannot act as a cue.

**Input-quality term** (`aesthetics/quality_term.py`; fit `quality_fit.py` on `degrade_calib.py` data): 40 reference
photos × 20 own degraded copies (blur σ 1.5/3/5, JPEG 40/15/8, downscale 0.5/0.3/0.2, dark+noise mild/strong,
darkening 0.3×, brightening 1.6×/2.5×, side light 0.4/0.7, warm/cool white balance, phone-like combo; 796 usable
rows), each run through the full per-input pipeline. Model: E[shift²] = c²(s0² + Σ b_k f_k), with f_k = excess of the
quality module's measured metric beyond the range of the original studio photos (blur: excess edge width; JPEG:
quality estimated from pixels; resolution: inter-ocular px; noise; under-exposure: frame 99th-percentile luminance —
not skin lightness, which overlapped darker-skinned faces; over-exposure: skin 95th-percentile luminance; uneven
light; signed colour casts), b ≥ 0 by NNLS, c set so 80 % of leave-faces-out shifts are covered (c = 1.01). Appearance
mode: s0 = 0.09; non-zero b for blur, JPEG, resolution, over-exposure, uneven light and casts; out-of-fold coverage
0.80 overall, 0.68–0.95 per condition (worst: warm/cool casts 0.68, JPEG q8 0.75). Geometry mode: shifts ≤ 0.2,
coverage 0.80. The term enters the interval as `input_quality`; it counts toward "retake photos would help".

**Withholding on degradation**: if the degradation part of the term reaches 0.35 (80 % photo-induced shift ±0.45
points, about half a tier band) the numeric score is withheld and the reason names the dominant metrics with
specific retake instructions (e.g. "the photo is heavily compressed: use the original camera file …"). On the
calibration copies this withholds JPEG q8 in 90 %, cool casts 12 %, JPEG q15 10 %, strong dark+noise 3 %.

**Same-person coverage** (`coverage_check.py`, engine `assess` on London; photo-specific = measurement + input
quality + photo conditions of both photos; full = the other photo's estimate inside this photo's displayed interval):

| Comparison | n | median / p90 \|shift\| | photo-specific 80 % coverage | full-interval coverage | same most-likely tier |
|---|---|---|---|---|---|
| neutral vs smiling front (London) | 97 | 0.17 / 0.49 | 0.91 | 0.99 | 0.77 |
| neutral front vs 3/4 views | 100+100 | — | 3/4 views are withheld (100 %) | — | — |
| original vs degraded copies (20 conditions, scored ones) | 760 | 0.05–0.38 (median by condition) | 0.69–1.00 | 1.00 | — |

The photo-specific coverage on degraded copies is in-sample for the quality coefficients (the out-of-fold values
above are the honest ones). **Expression** is now explicit: `overall.expression` and the basis text state the
expression state, that the reference photos were neutral, and that smiling adds a measured ±0.28 (appearance) /
±0.58 (geometry) SD term.

## 6. Selection and rejected alternatives

Pre-declared rule (§4.2): simplest model whose pooled held-out r lies within the CI of the best and whose
cross-panel transfer does not collapse; post-hoc tie-breaker (documented as such): same-person stability.

**Selected:**
* **Appearance mode — SigLIP-B/16 ridge on the exposure-normalised crop** (`d_siglipn_loose_pooled`): r = 0.66
  [0.58, 0.73] (female 0.74, male 0.57), transfer 0.59 / 0.60, held-out MAE 0.59 points, no detectable group bias
  (§8); residual SD 0.67 (F) / 0.81 (M). It replaced the plain-crop SigLIP model (same accuracy, exposure-dependent,
  §5.8). Interpretable families are computed as explanatory components only.
* **Geometry mode — D-015-eligible 3D-aligned ridge** (`c_elig_geometry_3d`) for when no image features are
  available: female r = 0.41 [0.20, 0.56] (passes the validity gate at its boundary), male r = 0.25 [0.06, 0.42]
  (fails → male geometry-only scores are withheld); residual SD 0.90 / 0.96.

**Rejected:**
| Alternative | Why |
|---|---|
| (a) Additive community-ideal ratios | Worst accuracy (r 0.19; female −0.03); ideals are conventions (class 4) with inconsistent definitions; the "crude average of ratios" the brief warns against. |
| (b) Literature-weighted priors | Correct direction, weak (0.26–0.33); D-015: literature effect sizes are upper bounds from rated/manipulated traits and may not be used as weights. |
| (c) Full interpretable ridge (19 terms incl. adiposity, symmetry, feature ratios), face-space PCs | No better than the 3-term eligible model, weaker transfer; adiposity/symmetry scoring forbidden (D-015); proxies double-count sex-typicality (review_science F10); face-space PCs transfer at ≈ 0. |
| (d) DINOv2-small | r 0.56 and poor transfer (0.50 / 0.34) vs SigLIP 0.65 and 0.55 / 0.63. |
| (e) SigLIP + interpretable hybrid | Same accuracy as SigLIP alone, less stable across head pose; extra parts without held-out benefit. |
| Plain-crop SigLIP | Scores rose when photos were darker (§5.8); larger cross-panel level shift; darker-skin-third residual +0.15. |
| Within-sex embedding models | Pooled-sex embedding ridge with a sex indicator is better (DINOv2 0.50 → 0.56) because it shares appearance information across 200 faces. |
| Interaction terms | None survived the multiplicity-adjusted rule except one excluded by D-015. |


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
| `skin_evenness` | F only (explanatory, appearance mode only; no support for male faces, r ≈ 0) | `aesthetic_features.skin` | band-pass SD of L*, a*, b* on cheek / forehead / chin patches after illumination removal (`aesthetics/skin.py`); mean skin colour (tone) is stripped before it reaches the model |
| `holistic_appearance` | F, M (appearance mode; carries the whole score there) | `aesthetic_features.embedding` | SigLIP-B/16 vision embedding (pooled output, 768-d) of the aligned loose crop, flip-averaged → ridge (one model for both sexes with a sex indicator; target within-sex z) |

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
* **appearance** (when `inputs_summary[i].aesthetic_features.embedding` from the matching image model *and*
  pre-processing `expnorm_v1` is present): `ẑ = appearance ridge(SigLIP embedding of the exposure-normalised crop)`. The interpretable families are computed alongside from a separately
  fitted within-sex explanatory ridge (3D-aligned typicality; female sex-typicality + square; female skin
  evenness) and reported as *explanatory* components (weight 0 in the score). A stacked hybrid that let them
  enter the score gave no held-out gain and was less stable across head pose (§5.1, §5.5), so they explain rather
  than compute the score.
* **geometry** (no image features available): the within-sex D-015-eligible geometry ridge with 3D (MediaPipe
  x,y,z) Procrustes alignment — female: typicality, sex-typicality, its square; male: typicality only. Here the
  components *are* the score.
Each mode carries its own held-out residual SD and its own validity gate per sex (§7.5). Multiple eligible photos:
mean of the per-photo estimates; their spread is added to the measurement term.

### 7.4 Uncertainty (all in score10 points = z units)
| Component | How it is obtained | Reported as |
|---|---|---|
| model | RMS of out-of-fold residuals of the selected model, per sex and mode (§5) | `uncertainty.components_sd.model` |
| photo domain | every user photo is outside the studio reference domain: RMS of the cross-panel level shift of single-panel models (appearance 0.57, geometry 0.25; §5.1, §5.8) — not reducible by retaking photos | `components_sd.photo_domain` |
| input quality | calibrated quality term (§5.8): c·√(Σ b_k f_k) from the photo's measured degradation metrics | `components_sd.input_quality` |
| measurement | appearance mode: the clean-photo floor of the quality term, c·s0 = 0.09 (§5.8; the earlier jitter value 0.30 is the fallback when no quality metrics are present); geometry mode: Monte Carlo (48 draws) over landmark SDs (TTA SD floored at 1 % of the inter-ocular distance because TTA scatter under-states real landmark error), propagated through the components; plus between-photo spread when several photos are used | `components_sd.measurement` |
| photo conditions | smiling: measured RMS same-person shift neutral→smiling (appearance 0.28, geometry 0.58, §5.5, §5.8); judgement terms (not validated): other non-neutral expression 0.15, near-frontal 10–20° 0.15, close camera distance 0.10, suspected editing 0.30, occlusion 0.15, low resolution 0.15 (`registry … uncertainty.inflation`) | `components_sd.photo_conditions` |
| missing components | a missing component contributes the reference mean (z = 0, never unfavourable) and its prior variance coef² | `components_sd.missing_components` |
| *rater subjectivity* | individual-rater band (§3), **not** added | `overall.individual_rater_range` |

Total SD = √(sum of the first six variances) — e.g. appearance mode on a good frontal photo ≈ 0.88 (F) / 0.99 (M)
(80 % interval 2.3 / 2.5 points), geometry mode ≈ 0.95 (F). The 80 % interval is ±1.2816 SD. `uncertainty.dominant` and
`retake_photos_would_help` (true only if measurement + conditions + missing > 50 % of the variance) drive the
message: "retake photos" is shown only when the photo/measurement terms dominate; otherwise the text says the
estimate cannot be narrower than ±(1.28 × model SD) even with perfect photos (D-011, review F-01).

### 7.5 Withholding rules (numeric score = null, `withheld_reason` set, qualitative output kept)
1. `sex_presentation` = unspecified (§1.3).
2. No eligible frontal-equivalent photo (§7.1).
3. **Validity gate:** the model mode in use must have a held-out (cross-validated) correlation whose 95 % CI lower
   bound is ≥ 0.20 for the selected sex; otherwise a number would be close to noise.
4. **Degraded input:** the degradation part of the input-quality term ≥ 0.35 (§5.8); the reason lists the dominant
   measured problems and how to retake the photo.
5. **Extreme uncertainty:** 80 % interval wider than 3.2 points (it would cover most of the displayable 3–7 range); in practice this withholds e.g. male appearance-mode estimates from smiling photos taken at close range.
6. Methodology parameters missing.
In every withheld case except `unspecified` (where no reference panel is selected, so no reference-relative components or region positions are produced) the output still contains components (with contributions where computable), photography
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
* **Strengths are always reported** as the person's *relatively strongest* evidence-supported components (holistic
  appearance, typicality, female sex-typicality, female skin evenness), ranked by estimated contribution (score points
  vs a reference-average face), up to 3, each framed by its position: "above / near / below the reference median"
  (titles "Relatively strongest: …" when not above the median; if every component is below the median only the
  least unfavourable one is listed). Never invented praise; evidence class, confidence, rank and basis ids attached.
  A component appears in at most one list. Families without support in our data for that sex are excluded;
  sex-typicality is never listed for male faces; adiposity, symmetry and canthal tilt never appear (D-015).
* **Weaker points**: remaining components with contribution ≤ −0.12 (`anatomy`; skin evenness → `grooming`),
  `expression` (smiling photo), `photography` (quality issues of severity ≥ moderate: camera distance, lighting,
  pose, occlusion, filters, resolution, blur, exposure, noise, compression). **Skin evenness is attributed to the
  person only under photo conditions comparable with the studio references** (skin region reliability "high" and
  no moderate+ lighting / exposure / noise / compression / sharpness / resolution / editing issue); otherwise it is
  reported as a `photography` item ("not comparable with the studio reference photos") and never as a strength.
  Confidence is moderate only if the family is supported and |contribution| ≥ 0.24. Wording never gives weight
  advice and never calls distinctive features defects.
* `interactions`: only interactions retained by the held-out test of §5.3.
* `sensitivity`: per-component contributions, dominant component, uncertainty SDs and variance shares, condition
  terms, missing-data policy.
* `regions` (popped into the top-level result by the pipeline): descriptive, evidence-class-1 positions of each
  unit-free registry measurement among the reference faces of the selected sex (5/25/75/95 % bands), never
  compared with "ideals".

### 7.9 Proposed contract addition (needs the core pipeline team)
The appearance mode needs the image. `aesthetics.input_features(img, face, masks)` returns
`{"embedding": [768 floats] | null, "skin": {...} | null, "appearance_model": "siglip_b16_vision", "preproc": "expnorm_v1", "exposure_gain", "errors"}`
(never raises; skin tone is stripped before returning; ≈1–2.5 s per photo on this container's loaded CPU).
Proposed wiring: in `pipeline._analyze_input` after segmentation,
`rec["aesthetic_features"] = ctx.run("aesthetics", iid, "aesthetics", "input_features", img, face, rec["masks"])`,
and in `_input_json`: `entry["aesthetic_features"] = rec.get("aesthetic_features")`. Model file:
`models/aesthetics/siglip_b16_vision.onnx` (Xenova/siglip-base-patch16-224 `onnx/vision_model.onnx`, an ONNX
export of google/siglip-base-patch16-224, Apache-2.0; SHA-256
`f89d41bac7f4d4b87e010a467d93f98689d708916ed22f5a07f96fdfa26f475f`, 372 MB fp32) + `onnxruntime` (macOS arm64
wheels exist). `assess` ignores an embedding whose `appearance_model` or `preproc` differs from the fitted one
(the coordinator wired this hook on 2026-12-02; the paragraph below describes the pre-wiring behaviour). Until the hook is
wired, every analysis runs in geometry mode, which is withheld for male faces (§7.5).

## 8. Fairness audit (`audit.py` → `results/audit.json`, full table in `results/tables.md`)

Group labels are used **only** here, never as inputs (no ethnicity, no skin tone, no inferred sex or age). Residual =
out-of-fold prediction − panel z (positive = over-estimate); bootstrap 95 % CIs; Kruskal–Wallis across groups.

| Grouping | SigLIP exposure-normalised (selected) mean residual [95 % CI] | Geometry-3D (selected) mean residual [95 % CI] |
|---|---|---|
| Panel: London (100) / 3DSK (100) | +0.01 [−0.14, 0.14] / +0.00 [−0.15, 0.14]; p = 0.95 | −0.06 [−0.24, 0.12] / +0.04 [−0.15, 0.21]; p = 0.43 |
| Sex: female (98) / male (102) | +0.01 [−0.12, 0.14] / −0.00 [−0.16, 0.16]; p = 0.77 | −0.01 / −0.01; p = 0.99 |
| Age 18–24 (98) / 25–34 (85) / 35+ (17) | −0.05 [−0.20, 0.10] / +0.07 [−0.08, 0.23] / −0.01 [−0.39, 0.34]; p = 0.46 | **−0.17 [−0.34, −0.01] / +0.09 [−0.11, 0.29] / +0.46 [+0.04, +0.88]; p = 0.008** |
| London white (68) / non-white (32) / 3DSK (100, no labels) | −0.02 [−0.20, 0.16] / +0.06 [−0.17, 0.31] / +0.00; p = 0.97 | −0.15 [−0.37, 0.07] / +0.14 [−0.16, 0.43] / +0.04; p = 0.33 |
| London labels: black 13, east-Asian 9, west-Asian 9 | +0.07 [−0.26, 0.37], −0.11 [−0.55, 0.40], +0.28 [−0.18, 0.69]; p = 0.52 | −0.11, +0.38, +0.41 (all CIs include 0); p = 0.22 |
| Skin-luminance tertile within panel (audit-only L*): darker (68) / middle (66) / lighter (66) | +0.06 [−0.09, 0.22] / −0.09 [−0.30, 0.12] / +0.03 [−0.13, 0.20]; p = 0.37 (plain-crop model: darker third +0.15 [−0.01, 0.30], p = 0.07) | +0.07 / −0.08 / −0.01; p = 0.61 |
| Residual vs audit-only mean skin L*, a*, b* (within sex) | Spearman |ρ| ≤ 0.12, all p ≥ 0.24 | |ρ| ≤ 0.11, all p ≥ 0.30 |

Conclusions: (1) the selected appearance model shows no detectable residual bias by panel, sex, age band, ethnicity
label, skin colour or skin-luminance tertile; exposure normalisation reduced the plain model's tendency to
over-estimate the darker-skin third (from +0.15 to +0.06), consistent with the darkening effect found in the
adversarial audit; the input-quality term uses frame-level, not skin-level, exposure so darker skin is not treated as
a degraded photo; (2) with 9–13 faces per non-white group the audit is **inconclusive** for those groups — CIs
span about ±0.45 points — so absence of evidence is not evidence of fairness (review F-02); (3) the geometry-only
model over-estimates older faces (+0.46 for 35+) and under-estimates the youngest, because landmark shape carries no
age information while raters penalise age; this is stated in the geometry-mode limitations; (4) the reference
population itself is young and mostly white, so "no residual bias within the reference" does not make the estimate
culturally neutral.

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
6. **Image model opacity.** The holistic component also responds to hair, grooming, expression, facial fullness and
   photographic style; it cannot be decomposed into named features and is reported as one component. Photo quality
   still moves it (blur, compression, casts, clipping; §5.8); this is now measured, added to the interval and, when
   large, withholds the number — but it is not corrected.
7. **Geometry mode and age.** The geometry-only model over-estimates faces aged 35+ (§8); it has no age signal.
8. **Measurement noise floors.** TTA landmark SDs under-state real landmark error; the Monte Carlo uses a 1 % IOD
   floor that is a judgement, not a validated value.
9. **Not a health, worth or dating-outcome measure.** Attractiveness ratings are not health indicators (Team 2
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
.venv/bin/python research/methodology/photo_jitter.py run --model siglip_b16_vision
.venv/bin/python research/methodology/photo_jitter.py analyse siglip_b16_vision          # -> results/jitter.json
.venv/bin/python research/methodology/audit.py                             # -> results/audit.json
.venv/bin/python research/methodology/individual_agreement.py              # -> results/individual_agreement.json
.venv/bin/python research/methodology/exposure_test.py embed --sets london_nf,3dsk,london_sf,london_nl3,london_nr3
.venv/bin/python research/methodology/exposure_test.py sweep               # -> results/exposure_test.json
.venv/bin/python research/methodology/degrade_calib.py run                 # own degraded copies (data/derived/degraded)
.venv/bin/python research/methodology/degrade_renorm.py                    # normalised-model scores of the copies
.venv/bin/python research/methodology/quality_fit.py                       # -> results/quality_calibration.json
.venv/bin/python research/methodology/fit_final.py                         # -> registry/aesthetic_model_params.json
.venv/bin/python research/methodology/coverage_check.py                    # -> results/coverage_check.json
.venv/bin/python research/methodology/tier_eval.py                         # -> results/tier_eval.json
.venv/bin/python research/methodology/report_tables.py                     # -> results/tables.md
.venv/bin/python -m pytest engine/tests/test_aesthetics.py
```
Dev models (git-ignored): `data/derived/models/{siglip_b16_vision.onnx, dinov2_small.onnx}` (the runtime
module also finds them there).

## 11. Open items
1. A linking study (one panel rates a mixed subset of London and 3DSK faces), and older / more diverse rated
   reference faces before any claim beyond young adults.
2. Wire `input_features` into the pipeline (§7.9) and ship the SigLIP ONNX file (validate an fp16 / int8 export
   against the fp32 coefficients before using a smaller file); otherwise only geometry mode runs, and male faces are
   withheld in geometry mode (§5).
3. Validate the condition terms (camera distance, lighting, filters) on rated phone photos; until then they are
   documented heuristics.
4. Re-fit when the measurement team changes landmark definitions or gating (the component statistics depend on
   them); the params file records its provenance.
