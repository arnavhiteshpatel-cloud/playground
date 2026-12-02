# The measurement registry (`registry/measurements.yaml`)

The measurement registry is the methodology data behind every facial measurement. It is kept **outside the code**
so that definitions, limits and evidence can be read, reviewed and changed without touching Python. This guide
explains how to read it. A generated summary of all 108 entries is at the end.

* **File:** `registry/measurements.yaml` (registry id `measurements`, version 0.1.0, owner: Team 3 Anatomy &
  Measurement). Landmark definitions live in `registry/landmark_map.yaml` (78 anatomical landmarks: 17 good,
  45 approximate, 5 poor, 11 not available).
* **Read by:** the measure module (`engine/aesthetica/measure/`) for computing values; the methodology
  (`aesthetics/`) for descriptive reference positions; guidance (sensitivities); the recommendation observation
  mapping; the report (definitions, construction lines, norms); `scripts/build_knowledge.py` (one Encyclopedia
  article per measurement); the app (through the JSON copy the installer writes to `engine/registry/json/`).
* **Validated on load.** `aesthetica.measure.registry.validate_registry()` checks every entry when the engine
  loads the file. If any check fails, the engine refuses to start measuring and lists the problems (up to 50). The
  checks are listed in section 5.

---

## 1. The `conventions` block (top of the file)

| Key | Meaning |
|---|---|
| `sides` | `_r` / `_l` = the **subject's** right/left (image left/right in an unmirrored frontal photo). |
| `frame` | The aligned face frame: x = subject right→left (the mean direction of 37 bilateral landmark pairs), y = down, z = depth (smaller = closer to the camera). |
| `absolute_scale` | How mm values would be scaled: metric normalisation if available, else the iris prior 11.7 ± 0.45 mm. **Overridden by `absolute_scale_policy`.** |
| `evidence_classes` | 1 directly measurable · 2 statistically supported association · 3 subjective/variable preference · 4 community convention · 5 speculative/unsupported/contradicted. |
| `roles` | `scored` = may feed a calibrated score (only with class-2 evidence); `descriptive` = reported, not scored; `community` = community metric, reported with its claimed ideal for transparency, never scored. |
| `reliability_thresholds_default` | How an SD becomes a precision class: ratios and indices CV ≤ 0.02 high, ≤ 0.05 moderate; mm CV ≤ 0.03 / 0.07; degrees absolute SD ≤ 1.5° / 4.0°; other CV ≤ 0.03 / 0.08. |
| `normalization_contract` | The meaning of the per-measurement `normalization_policy` modes (section 3), what "trusted EXIF" and "trusted distance" mean, and how the core's validated envelope is read. Source: `validation/results/engine_validation_v1.md`. |
| `landmark_sd_inflation` | Per-region factors that widen the TTA landmark spread (brows 2.385, eyes 3.217, iris 2.831, lips 2.465, nose 2.566, face oval 3.553, other 3.845), and the rule that prevents inflating twice. |
| `absolute_scale_policy` | `status: disabled_pending_revalidation`. All mm measurements are `not_measurable` unless the scale comes from a source flagged as validated. The measure module's own iris estimate (MediaPipe iris ÷ 1.062) is shown only as a withheld per-input value. Decision D-013. |
| `profile_source_policy` | For ids whose `preferred_source.method` is `profile_silhouette`, a value from a true profile photo is reported and the frontal estimate is kept at weight 0. For ids with `preferred_source.method: frontal`, the profile value is used only if no frontal value exists. Implemented in `aesthetica.measure.merge_profile_measurements`. |
| `blendshape_thresholds` | Status of the MediaPipe blendshape thresholds used for expression gating: `provisional_to_be_validated`. |
| `gain_policy` | What each per-measurement `gain.policy` does (validation v2 §3, landmark "gain"; decision D-018): `not_graded`, `widen`, `as_is`, `no_correction` (section 3), and which consumers must respect it (aesthetics, recommend, report). |

## 2. The fields of one measurement

Fields marked **(req.)** must be present; the loader rejects the file otherwise.

| Field | Meaning | How to read it |
|---|---|---|
| `id` (req.) | Stable identifier, used everywhere (results, Encyclopedia `measurement/<id>`, recommendations, simulations) | Never rename it without updating every user |
| `name`, `definition`, `formula` (req.) | Human-readable name, anatomical definition, formula in landmark notation | The formula uses landmark ids from `landmark_map.yaml`, e.g. `100 * \|y(me) - y(n)\| / \|x(zy_l) - x(zy_r)\|` |
| `region` (req.) | One canonical region id: `overall, upper_face, forehead, hairline, temples, brows, eyes, periorbital, midface, cheekbones, nose, philtrum, lips, mouth, chin, jaw, lower_face, profile, skin, hair, facial_hair, ears, neck, smile` | Groups measurements in the report |
| `anatomical_landmarks`, `mediapipe_construction` (req.) | The landmarks used and how each is built from MediaPipe indices, with fidelity tags `[good]`, `[approximate]`, `[poor]` | "approximate" means the MediaPipe point is in the right region but can be offset by a few mm, or the definition differs (for example soft tissue vs bone) |
| `compute` (req.), `compute_params` | The function in `engine/aesthetica/measure/defs.py` and its arguments | See section 4 for the special functions |
| `compute_frame` | `head3d` for frontal-plane quantities computed after pose normalisation in 3D (for example symmetry) | Optional |
| `view` (req.) | `frontal`, `oblique`, `profile` or `any` | Which photos can provide it |
| `dims` (req.) | `2d` or `3d` | 3D values from a single frontal photo use MediaPipe's *inferred* depth and are at best `estimated` |
| `absolute_scale_required` (req.) | `true` for mm values | All of these are currently `not_measurable` (D-013) |
| `unit` (req.) | ratio, index (×100), deg, mm, % of a reference length, fraction … | |
| `required_image_quality` (req.) | `min_iod_px` (required), `max_abs_yaw_deg_raw`, `max_abs_pitch_deg_raw`, `eyes_open`, `mouth_closed`, `neutral_expression`; profile entries add `profile_min_n_me_px`, `max_abs_yaw_offset_from_lateral_deg` and more | Raw pose limits: above the limit, reliability is lowered to low; above twice the limit, the input is excluded. All entries are `status: provisional_to_be_validated` |
| `expected_measurement_error` (req.) | Development error figures: TTA SD on synthetic faces and renders, render bias, between-face SD, plus `validation_v1` (held-out raw/normalised errors, real-face landmark errors, same-person smile and ¾ drift) and `profile_v1` for profile entries | `status` says what kind of evidence it is, e.g. `empirical_dev_only (not a validation result)` |
| `sensitivity` (req.) | For each of `lighting, yaw, pitch, roll, perspective_distance, lens_distortion, expression, occlusion, resolution`: `level` (low/medium/high), `reason`, and often `observed` drift numbers from `research/anatomy/measurement_sensitivity.md` | Used to weight quality issues and to rank retake guidance |
| `reliability_thresholds` | Per-measurement override of the default precision thresholds | Optional (32 entries) |
| `normalization_policy` | `mode` (enable / limit / disable), `conditions`, `selfie_distance_caveat`, `fallback_when_raw_unusable`, `evidence` (the held-out numbers behind the verdict), `notes` | Section 3. The loader rejects enable/limit without `requires_trusted_exif` |
| `preferred_source` | `method: profile_silhouette` (profile photo preferred) or `frontal` | Optional (28 entries) |
| `profile_reliability_cap`, `profile_caveats` | Caps reliability of profile values (for example when the London left/right reliability ratio was < 0.5) | Optional |
| `aesthetic_association_evidence` (req.) | `class` (1–5), `note`, `source_ids`, and where reviewed `science_team`, `graded_by`, `confidence`, `science_coverage`, `role_recommendation`, `provenance` | The evidence class for the *link to attractiveness*, not for the measurement itself |
| `role` (req.) | `scored`, `descriptive`, `community` | Section 3 |
| `interpretation_confidence` (req.) | high / moderate / low | How confidently a value can be interpreted |
| `reference_norms` | List of `{population, sex, mean, sd, unit, source_id, n, method, via, derived, note}` | Published, population- and sex-specific norms (40 entries have some). **Never universal; never "ideal".** Each norm needs `population`, `sex` and `source_id` |
| `community_claimed_ideal` | `{claim, evidence_class (4 or 5), source, note}` | What a community claims is "ideal", recorded for transparency only (31 entries). Never used for scoring |
| `community_metric_ids`, `community_sources` (req.) | Links to `registry/community_measurements.yaml` | |
| `academic_sources` (req.), `validation_datasets_available` (req.) | Source ids (resolved by the knowledge base) and datasets that could validate it | |
| `population_limitations`, `redundancy_group`, `notes` (req.) | Caveats; family of measurements that say similar things (57 groups); free notes | `redundancy_group` prevents a proxy being scored next to its family |
| `tags`, `depends_on_regions` | Tags for the quality module (e.g. `frontal_horizontal_ratio`, `vertical_ratio`, `contour`, `skin_texture`); regions whose reliability gates this measurement | |
| `gain` | Landmark gain measured by validation v2 (detected change ÷ true change under a known warp): `value`, `ci95`, `iqr`, `n`, `class`, `policy`, `population_center` (needed for `widen`), `source` | Optional (30 entries). `policy` drives the attenuation flags (section 3) |

## 3. Reading reliability, status and policies

**Status of a value in a result** (`measurements[].status`):

| Status | Meaning |
|---|---|
| `corrected` | The normalised (pose- and perspective-corrected) value was used, because the registry mode is enable/limit and the photo was inside the validated envelope (trusted EXIF, abs yaw ≤ 35°, not lateral, plus any distance condition) |
| `measured` | The raw roll-aligned 2D value from the photo's landmarks, within the measurement's raw pose limits |
| `estimated` | Depends on an assumption: depth inferred from one frontal photo, a scale prior, an unvalidated fallback, or the multi-view reconstruction |
| `not_measurable` | No trustworthy value. `reasons` explains why (pose, occlusion, region unusable, view, scale disabled, no profile photo, …). Never imputed |

**Reliability** (`high` / `moderate` / `low` / `unavailable`) is the worst of precision, view, expression, quality
issues, region reliability, landmark fidelity/visibility and resolution
([PHOTOGRAPHIC_ROBUSTNESS.md §5](PHOTOGRAPHIC_ROBUSTNESS.md#5-feature-level-reliability)). `per_input` shows every
input's value, method (`raw2d`, `normalized`, `3d`, `profile_silhouette`), weight and exclusion reason.

**`normalization_policy.mode`** (validation-driven, decision D-009):

* `enable`: the normalised value is primary when all `conditions` hold (always including trusted EXIF and being
  inside the core envelope). 14 entries.
* `limit`: as `enable`, with extra conditions such as `max_distance_m: 0.7` for outline widths. 9 entries.
* `disable`: the raw 2D value is primary. The normalised value appears only as a secondary `per_input` entry, or
  as a labelled fallback (`estimated`, reliability low) when `fallback_when_raw_unusable` is true and the raw value
  is unusable. 85 entries.
* `selfie_distance_caveat`: below `below_m` (0.4 m), reliability is capped at `reliability_cap` and `extra_sd` is
  added, because validation showed the tail of the error does not improve at selfie distance.

**`gain.policy`** (landmark gain, decision D-018; applied by `aesthetica.measure.annotate_attenuation`). MediaPipe
pulls faces toward its average shape, so for some measurements it reports only part of the true difference
between people. The value is never rescaled:

* `not_graded` (gain < 0.45, "strongly attenuated"): the result carries `attenuated: true` and
  `attenuation.policy: not_graded`; the measurement is reported as descriptive and never compared with norms,
  ideals or percentiles, and never used for region positions, strengths, weaker points, score components or
  recommendations. 11 entries.
* `widen` (0.45 ≤ gain < 0.85, stable): `attenuated: true`; `attenuation.interpretation_ci95` widens the interval
  away from `population_center` by 1/(lower 95 % bound of the gain). Anything that grades the value against norms
  must use that interval. 12 entries.
* `as_is` (0.85–1.15, faithful): no change; the gain is recorded for transparency. 5 entries.
* `no_correction` (unstable across warps): no change and not flagged. 2 entries.
* No `gain` field (78 entries): not measured by validation v2.

**Policies to keep:**

* **Role `scored` requires evidence class 2** (enforced by the loader). Only `shape_typicality_distance` has this
  role, and it is always `not_measurable` in the measure module ("no population reference mean shape
  configured"). The typicality used by the overall estimate is computed separately in
  `engine/aesthetica/aesthetics/shape.py` from the fitted reference shapes in
  `registry/aesthetic_model_params.json`. Everything else is `descriptive` (97) or `community` (10).
* **Community ideals are never targets.** `community_claimed_ideal.evidence_class` must be 4 or 5 (enforced).
  Scoring by community ideals was tested and rejected: held-out r = 0.19, female −0.03 (METHODOLOGY §5.1).
* **Descriptive-only families** (D-015): adiposity proxies (fWHR, facial index, bigonial/bizygomatic and similar),
  symmetry and canthal tilt are never scored, never named as weaknesses and never trigger recommendations.
  Feature-proportion ratios are also descriptive, because they are proxies of the sex-typicality family.
* **Reference positions are descriptions.** In a result, `regions[].observations` place a measurement among the
  reference faces of the selected sex (5/25/75/95 % bands, from `registry/aesthetic_model_params.json → norms`).
  They are evidence class 1 and are never compared with ideals. With sex presentation "unspecified", no positions
  are given.
* **Absolute scale** stays disabled until re-validated (D-013).

## 4. Special `compute` functions

| `compute` | Entries | Behaviour |
|---|---|---|
| `profile_silhouette_only` | 15 | Not computed from the face mesh. The value comes only from the profile module on a true profile photo |
| `from_quality_metric` | 5 | Copies a quality-module metric: `skin_texture_index`, `skin_tone_evenness`, `periorbital_darkness`, `hair_forehead_coverage`, `facial_hair_coverage` |
| `not_available` | 4 | Always `not_measurable` with a stated reason: `shape_dimorphism_index` (no validated sex-shape model; sex is never inferred), `ear_protrusion` (no ear landmarks), `smile_gingival_display` and `smile_buccal_corridor_ratio` (need teeth/gum segmentation) |
| `shape_distance_from_reference` | 1 | `shape_typicality_distance`; needs a population mean shape (none configured) |

## 5. What the loader checks (`measure/registry.py`)

Required fields present; unique ids; `region` and `depends_on_regions` are canonical region ids; `view` ∈
{frontal, oblique, profile, any}; `dims` ∈ {2d, 3d}; `role` ∈ {scored, descriptive, community};
`interpretation_confidence` ∈ {high, moderate, low}; `absolute_scale_required` is a boolean; the `compute` function
exists in `measure/defs.py`; all nine sensitivity keys exist, each with a level and a reason;
`aesthetic_association_evidence.class` ∈ {1–5, to_be_reviewed}; `scored` ⇒ class 2; community ideals are class 4
or 5; every anatomical landmark exists in `landmark_map.yaml`; every reference norm has population, sex and
source id; normalisation mode is valid and enable/limit require trusted EXIF; a `gain` block has a known policy,
a numeric value and a source, and `widen` also needs a positive `ci95` and `population_center.value`;
`min_iod_px` is present.

To check after editing:

```bash
.venv/bin/python -c "import sys; sys.path.insert(0,'engine'); \
from aesthetica.measure.registry import validate_registry; import yaml; \
print(validate_registry(yaml.safe_load(open('registry/measurements.yaml'))) or 'OK')"
.venv/bin/python -m pytest engine/tests/test_measure_registry.py engine/tests/test_measure_formulas.py -q
```

Adding or changing a measurement end to end: [MAINTENANCE.md](MAINTENANCE.md#7-adding-a-measurement-end-to-end).

## 6. Summary counts (2026-12-02)

* 108 measurements: 75 frontal, 25 profile, 8 any-view; 98 2D, 10 3D; 22 need absolute (mm) scale.
* Roles: 97 descriptive, 10 community, 1 scored.
* Evidence class of the attractiveness association: class 1: 57, class 2: 18, class 3: 17, class 4: 8, class 5: 8.
  (The independent science review's proposed grades in `research/reviews/proposed_measurement_evidence_grades.yaml`
  have been applied; no entry is still `to_be_reviewed`.)
* Normalisation: 14 enable, 9 limit, 85 disable.
* Landmark gain policy: 11 not_graded, 12 widen, 5 as_is, 2 no_correction, 78 not measured.
* By region: nose 15, eyes 14, lips 11, overall 8, chin 8, brows 6, jaw 6, profile 6, cheekbones 4, mouth 4,
  philtrum 4, forehead 3, neck 3, smile 3, lower_face 2, periorbital 2, midface 2, skin 2, and one each for
  hairline, temples, hair, facial_hair, ears.
* 40 entries carry published reference norms; 31 carry a community "ideal" claim (class 4/5).

## 7. All measurements

Generated from `registry/measurements.yaml` on 2026-12-02. "view: profile (profile photo)" means the preferred
source is the profile module. "mm scale: yes" means the value is currently always `not_measurable` (D-013). "gain"
is the landmark-gain policy (section 3; empty = not measured). To regenerate:

```bash
.venv/bin/python - <<'PY'
import yaml
d = yaml.safe_load(open("registry/measurements.yaml"))
rows = sorted((m["region"], m["id"], m["view"], m["dims"], m["role"],
               (m.get("aesthetic_association_evidence") or {}).get("class"),
               (m.get("normalization_policy") or {}).get("mode"),
               "yes" if m.get("absolute_scale_required") else "", str(m.get("unit")),
               (m.get("preferred_source") or {}).get("method") or "",
               (m.get("gain") or {}).get("policy") or "") for m in d["measurements"])
print("| # | id | region | view | dims | role | evidence class | normalization | gain | mm scale | unit |")
print("|---|---|---|---|---|---|---|---|---|---|---|")
for i, (reg, mid, view, dims, role, ev, pol, mm, unit, ps, gain) in enumerate(rows, 1):
    v = view + (" (profile photo)" if ps == "profile_silhouette" else "")
    print(f"| {i} | `{mid}` | {reg} | {v} | {dims} | {role} | {ev} | {pol} | {gain} | {mm} | {unit.replace('|', '/')} |")
PY
```

| # | id | region | view | dims | role | evidence class | normalization | gain | mm scale | unit |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 | `brow_apex_position` | brows | frontal | 2d | descriptive | 3 | disable |  |  | fraction of eye width |
| 2 | `brow_height_difference` | brows | frontal | 2d | descriptive | 1 | disable |  |  | % of ex-ex |
| 3 | `brow_slope_deg` | brows | frontal | 2d | descriptive | 3 | disable |  |  | deg |
| 4 | `brow_thickness_ratio` | brows | frontal | 2d | descriptive | 3 | disable | as_is |  | ratio (of ex-ex) |
| 5 | `brows_region_asymmetry` | brows | frontal | 2d | descriptive | 1 | enable |  |  | % of ex-ex |
| 6 | `interbrow_distance_ratio` | brows | frontal | 2d | descriptive | 1 | limit | widen |  | ratio |
| 7 | `cheeks_region_asymmetry` | cheekbones | frontal | 2d | descriptive | 1 | enable |  |  | % of ex-ex |
| 8 | `face_width_level` | cheekbones | frontal | 2d | descriptive | 1 | limit |  |  | fraction |
| 9 | `face_width_mm` | cheekbones | frontal | 2d | descriptive | 1 | disable |  | yes | mm |
| 10 | `hemiface_width_asymmetry` | cheekbones | frontal | 2d | descriptive | 1 | limit |  |  | % (normalised difference) |
| 11 | `chin_contour_angle_deg` | chin | frontal | 2d | descriptive | 1 | enable | widen |  | deg |
| 12 | `chin_deviation` | chin | frontal | 2d | descriptive | 1 | disable |  |  | % of ex-ex |
| 13 | `chin_height_mm` | chin | frontal | 2d | descriptive | 1 | disable |  | yes | mm |
| 14 | `chin_height_proportion` | chin | frontal | 2d | descriptive | 1 | enable | not_graded |  | ratio |
| 15 | `chin_projection_sn_vertical_ratio` | chin | profile (profile photo) | 2d | descriptive | 2 | disable |  |  | % of n-me |
| 16 | `chin_projection_zero_meridian_ratio` | chin | profile (profile photo) | 2d | descriptive | 2 | disable |  |  | % of n-me |
| 17 | `chin_width_ratio` | chin | frontal | 2d | descriptive | 1 | disable | widen |  | ratio |
| 18 | `mentolabial_angle_deg` | chin | profile (profile photo) | 3d | descriptive | 1 | disable |  |  | deg |
| 19 | `ear_protrusion` | ears | any | 2d | descriptive | 1 | disable |  |  | deg |
| 20 | `biocular_width_mm` | eyes | frontal | 2d | descriptive | 1 | disable |  | yes | mm |
| 21 | `canthal_tilt_deg` | eyes | frontal | 2d | community | 3 | enable |  |  | deg |
| 22 | `eye_aspect_ratio` | eyes | frontal | 2d | descriptive | 3 | disable | widen |  | ratio |
| 23 | `eye_height_difference` | eyes | frontal | 2d | descriptive | 1 | enable |  |  | % of ex-ex |
| 24 | `eye_separation_ratio` | eyes | frontal | 2d | community | 2 | disable | as_is |  | ratio |
| 25 | `eye_to_face_width_ratio` | eyes | frontal | 2d | descriptive | 5 | disable |  |  | ratio |
| 26 | `eye_width_to_intercanthal_ratio` | eyes | frontal | 2d | descriptive | 5 | disable | widen |  | ratio |
| 27 | `eyes_region_asymmetry` | eyes | frontal | 2d | descriptive | 1 | enable |  |  | % of ex-ex |
| 28 | `inferior_scleral_show_ratio` | eyes | frontal | 2d | descriptive | 1 | disable | no_correction |  | ratio (of HVID) |
| 29 | `intercanthal_index` | eyes | frontal | 2d | descriptive | 3 | disable | widen |  | index (x100) |
| 30 | `intercanthal_width_mm` | eyes | frontal | 2d | descriptive | 1 | disable |  | yes | mm |
| 31 | `interpupillary_distance_mm` | eyes | frontal | 2d | descriptive | 1 | disable |  | yes | mm |
| 32 | `palpebral_fissure_height_mm` | eyes | frontal | 2d | descriptive | 1 | disable |  | yes | mm |
| 33 | `palpebral_fissure_length_mm` | eyes | frontal | 2d | descriptive | 1 | disable |  | yes | mm |
| 34 | `facial_hair_coverage` | facial_hair | any | 2d | descriptive | 3 | disable |  |  | fraction |
| 35 | `forehead_inclination_deg` | forehead | profile (profile photo) | 2d | descriptive | 1 | disable |  |  | deg |
| 36 | `forehead_width_ratio` | forehead | frontal | 2d | descriptive | 1 | disable | not_graded |  | ratio |
| 37 | `upper_third_proportion` | forehead | frontal | 2d | descriptive | 5 | disable |  |  | ratio |
| 38 | `hair_forehead_coverage` | hair | any | 2d | descriptive | 3 | disable |  |  | fraction |
| 39 | `forehead_height_mm` | hairline | frontal | 2d | descriptive | 1 | disable |  | yes | mm |
| 40 | `bigonial_bizygomatic_ratio` | jaw | frontal | 2d | descriptive | 1 | disable | not_graded |  | ratio |
| 41 | `bigonial_width_mm` | jaw | frontal | 2d | descriptive | 1 | disable |  | yes | mm |
| 42 | `gonial_angle_softtissue_deg` | jaw | profile | 3d | community | 4 | disable |  |  | deg |
| 43 | `gonion_vertical_position` | jaw | frontal | 2d | community | 4 | limit |  |  | fraction of lower face height |
| 44 | `jaw_contour_angle_frontal_deg` | jaw | frontal | 2d | community | 4 | disable | not_graded |  | deg |
| 45 | `jaw_region_asymmetry` | jaw | frontal | 2d | descriptive | 1 | disable |  |  | % of ex-ex |
| 46 | `cupids_bow_depth_ratio` | lips | frontal | 2d | descriptive | 1 | limit |  |  | ratio |
| 47 | `e_line_lower_lip_ratio` | lips | profile (profile photo) | 2d | descriptive | 3 | disable |  |  | % of prn-pg |
| 48 | `e_line_upper_lip_ratio` | lips | profile (profile photo) | 2d | descriptive | 3 | disable |  |  | % of prn-pg |
| 49 | `lip_fullness_ratio` | lips | frontal | 2d | descriptive | 2 | disable | widen |  | ratio |
| 50 | `lip_height_ratio` | lips | frontal | 2d | descriptive | 3 | limit |  |  | ratio |
| 51 | `lower_vermilion_height_mm` | lips | frontal | 2d | descriptive | 1 | disable |  | yes | mm |
| 52 | `s_line_lower_lip_mm` | lips | profile (profile photo) | 2d | descriptive | 3 | disable |  | yes | mm |
| 53 | `s_line_lower_lip_ratio` | lips | profile (profile photo) | 2d | descriptive | 3 | disable |  |  | % of s-pg |
| 54 | `s_line_upper_lip_mm` | lips | profile (profile photo) | 2d | descriptive | 3 | disable |  | yes | mm |
| 55 | `s_line_upper_lip_ratio` | lips | profile (profile photo) | 2d | descriptive | 3 | disable |  |  | % of s-pg |
| 56 | `upper_vermilion_height_mm` | lips | frontal | 2d | descriptive | 1 | disable |  | yes | mm |
| 57 | `lower_face_height_mm` | lower_face | frontal | 2d | descriptive | 1 | disable |  | yes | mm |
| 58 | `lower_third_lip_chin_ratio` | lower_face | frontal | 2d | descriptive | 5 | enable | widen |  | ratio |
| 59 | `eme_angle_deg` | midface | frontal | 2d | community | 4 | disable | as_is |  | deg |
| 60 | `midface_ratio` | midface | frontal | 2d | community | 4 | disable | as_is |  | ratio |
| 61 | `commissure_tilt_deg` | mouth | frontal | 2d | descriptive | 1 | enable |  |  | deg |
| 62 | `mouth_corner_height_difference` | mouth | frontal | 2d | descriptive | 1 | disable |  |  | % of ex-ex |
| 63 | `mouth_region_asymmetry` | mouth | frontal | 2d | descriptive | 1 | disable |  |  | % of ex-ex |
| 64 | `mouth_width_mm` | mouth | frontal | 2d | descriptive | 1 | disable |  | yes | mm |
| 65 | `cervicomental_angle` | neck | profile (profile photo) | 2d | descriptive | 2 | disable |  |  | deg |
| 66 | `lower_face_throat_angle_deg` | neck | profile (profile photo) | 2d | descriptive | 1 | disable |  |  | deg |
| 67 | `lower_vertical_height_depth_ratio` | neck | profile (profile photo) | 2d | descriptive | 1 | disable |  |  | ratio |
| 68 | `nasal_deviation_deg` | nose | frontal | 2d | descriptive | 1 | disable |  |  | deg |
| 69 | `nasal_dorsum_convexity_ratio` | nose | profile (profile photo) | 2d | descriptive | 1 | disable |  |  | % of n-prn |
| 70 | `nasal_height_mm` | nose | frontal | 2d | descriptive | 1 | disable |  | yes | mm |
| 71 | `nasal_height_proportion` | nose | frontal | 2d | descriptive | 1 | disable | not_graded |  | ratio |
| 72 | `nasal_index` | nose | frontal | 2d | descriptive | 1 | disable | not_graded |  | index (x100) |
| 73 | `nasal_tip_deviation` | nose | frontal | 2d | descriptive | 1 | enable |  |  | % of ex-ex |
| 74 | `nasal_tip_projection_ratio` | nose | profile | 3d | descriptive | 2 | disable |  |  | ratio |
| 75 | `nasal_tip_projection_sn_ratio` | nose | profile (profile photo) | 2d | descriptive | 2 | disable |  |  | ratio |
| 76 | `nasal_width_mm` | nose | frontal | 2d | descriptive | 1 | disable |  | yes | mm |
| 77 | `nasofrontal_angle_deg` | nose | profile (profile photo) | 3d | descriptive | 1 | disable |  |  | deg |
| 78 | `nasolabial_angle_deg` | nose | profile (profile photo) | 3d | descriptive | 2 | disable |  |  | deg |
| 79 | `nose_region_asymmetry` | nose | frontal | 2d | descriptive | 1 | enable |  |  | % of ex-ex |
| 80 | `nose_to_face_width_ratio` | nose | frontal | 2d | descriptive | 5 | limit | not_graded |  | ratio |
| 81 | `nose_to_mouth_width_ratio` | nose | frontal | 2d | descriptive | 1 | disable | not_graded |  | ratio |
| 82 | `nose_width_to_intercanthal_ratio` | nose | frontal | 2d | descriptive | 5 | disable | not_graded |  | ratio |
| 83 | `face_height_mm` | overall | frontal | 2d | descriptive | 1 | disable |  | yes | mm |
| 84 | `facial_asymmetry_index` | overall | frontal | 2d | descriptive | 2 | enable |  |  | % of ex-ex |
| 85 | `facial_index` | overall | frontal | 2d | descriptive | 1 | limit | widen |  | index (x100) |
| 86 | `fwhr` | overall | frontal | 2d | descriptive | 2 | disable | widen |  | ratio |
| 87 | `lower_face_proportion` | overall | frontal | 2d | descriptive | 1 | disable | not_graded |  | ratio |
| 88 | `shape_dimorphism_index` | overall | frontal | 2d | descriptive | 2 | disable |  |  | z-score |
| 89 | `shape_typicality_distance` | overall | frontal | 2d | scored | 2 | disable |  |  | Procrustes distance x100 |
| 90 | `thirds_mid_to_lower_ratio` | overall | frontal | 2d | descriptive | 5 | enable | widen |  | ratio |
| 91 | `brow_to_lid_distance_ratio` | periorbital | frontal | 2d | descriptive | 2 | disable | no_correction |  | ratio (of ex-ex) |
| 92 | `periorbital_darkness` | periorbital | any | 2d | descriptive | 2 | disable |  |  | delta L* |
| 93 | `chin_philtrum_ratio` | philtrum | frontal | 2d | community | 4 | enable | widen |  | ratio |
| 94 | `philtrum_length_mm` | philtrum | frontal | 2d | descriptive | 1 | disable |  | yes | mm |
| 95 | `philtrum_to_upper_vermilion_ratio` | philtrum | frontal | 2d | descriptive | 1 | limit |  |  | ratio |
| 96 | `philtrum_width_mm` | philtrum | frontal | 2d | descriptive | 1 | disable |  | yes | mm |
| 97 | `e_line_lower_lip_mm` | profile | profile (profile photo) | 3d | descriptive | 3 | disable |  | yes | mm |
| 98 | `e_line_upper_lip_mm` | profile | profile (profile photo) | 3d | descriptive | 3 | disable |  | yes | mm |
| 99 | `facial_convexity_angle_deg` | profile | profile (profile photo) | 3d | descriptive | 2 | disable |  |  | deg |
| 100 | `nasofacial_angle_deg` | profile | profile (profile photo) | 3d | community | 4 | disable |  |  | deg |
| 101 | `nasomental_angle_deg` | profile | profile (profile photo) | 3d | community | 4 | disable |  |  | deg |
| 102 | `total_facial_convexity_angle_deg` | profile | profile (profile photo) | 2d | descriptive | 1 | disable |  |  | deg |
| 103 | `skin_texture_index` | skin | any | 2d | descriptive | 2 | disable |  |  | index |
| 104 | `skin_tone_evenness` | skin | any | 2d | descriptive | 2 | disable |  |  | index |
| 105 | `smile_buccal_corridor_ratio` | smile | any | 2d | descriptive | 5 | disable |  |  | ratio |
| 106 | `smile_gingival_display` | smile | any | 2d | descriptive | 2 | disable |  |  | mm |
| 107 | `smile_width_ratio` | smile | frontal | 2d | descriptive | 1 | disable | as_is |  | ratio |
| 108 | `bitemporal_bizygomatic_ratio` | temples | frontal | 2d | descriptive | 1 | disable | not_graded |  | ratio |
