# aesthetica.measure — contract for downstream modules

Registry-driven facial measurements (Team 3). Methodology data: `registry/measurements.yaml`,
`registry/landmark_map.yaml`; research and provenance: `research/anatomy/`.

## Entry points

| call | purpose |
|---|---|
| `compute_all(img, face, pose, normalized, quality_report, options=None, measure_ids=None)` | every registry measurement for one face -> `list[MeasurementResult]` |
| `compute_from_landmarks(measure_id, landmarks, frame)` | one formula on raw landmark arrays |
| `merge_profile_measurements(measurements, profile_measurements, context)` | true-profile values preferred for profile ids |
| `recompute(analysis_dir, landmark_overrides)` | JSON-RPC `recompute`: manual landmark overrides -> `result_manual.json` |
| `annotate_attenuation(results)` / `attenuation_info(id)` | validation-v2 gain flags (see below) |
| `measurement_geometry(spec, frame, input_id)` | drawing geometry (also filled into `MeasurementResult.geometry`) |

## Fields on every MeasurementResult / result JSON measurement

* `geometry` — what to draw for the measurement on the primary input, in original-image px:
  `{type: distance|angle|ratio|polyline|symmetry, input_id, frame: "image_px", points, point_ids, segments, labels,
  angle_vertex, reference, note}` (<= 20 points). `point_ids` are landmark ids (`landmark_map.yaml`), `mp:<index>`
  (raw MediaPipe point) or helper ids (`midline_top/bottom`, `axis_a/b`). Derived from the same constructions the formula
  uses (aligned frame mapped back to the image). `null` for non-landmark measurements.
* `manual_override` + `original` — set by `recompute` on every measurement whose value was recomputed from manually
  placed landmarks (`original` = value/sd/ci95/status/reliability/geometry from `result.json`).
* `attenuated` (bool) + `attenuation` (dict or null) — **landmark gain, engine validation v2 section 3.**
  MediaPipe pulls individual face shapes toward its mean shape, so for some measurements real differences between people
  appear only partially (gain = detected change / true change; 34 London faces x known warps).

### Attenuation — what consumers must do

`attenuation = {policy, gain, gain_ci95, gain_class, limiting_component, population_center, population_center_n,
interpretation, interpretation_ci95, deviation_factor, note, source}`

| policy | measurements (registry ids) | engine behaviour | consumers (aesthetics strengths/weaker points & region text, recommend observation mapping, report reference rows) |
|---|---|---|---|
| `not_graded` (gain < 0.45) | bigonial_bizygomatic_ratio, bitemporal_bizygomatic_ratio, chin_height_proportion, forehead_width_ratio, jaw_contour_angle_frontal_deg, lower_face_proportion, nasal_height_proportion, nasal_index, nose_to_face_width_ratio, nose_to_mouth_width_ratio, nose_width_to_intercanthal_ratio | value unchanged; `role` -> `descriptive`; `interpretation_ci95: null`; note in `reasons` | **do not** compare with norms, ideals, percentiles or tiers; do not create strengths/weaker points or observations from these values; show as descriptive with `attenuation.note` |
| `widen` (0.45-0.85, stable) | chin_contour_angle_deg, chin_philtrum_ratio, chin_width_ratio, eye_aspect_ratio, eye_width_to_intercanthal_ratio, facial_index, fwhr, interbrow_distance_ratio, intercanthal_index, lip_fullness_ratio, lower_third_lip_chin_ratio, thirds_mid_to_lower_ratio | value **not** rescaled; `attenuation.interpretation_ci95` = ci95 widened away from the population centre c by 1/gain_lo: `[min(a, c+(a-c)/g_lo), max(b, c+(b-c)/g_lo)]`; `deviation_factor = [1, 1/g_lo]` | use `interpretation_ci95` (not `ci95`) when grading against a reference; scale any deviation-from-reference uncertainty by `deviation_factor`; mention `attenuation.note` |
| `as_is`, `no_correction` | faithful / unstable measures | no flag (gain recorded in the registry) | — |

Why not rescale values: gain CIs are tight per warp but the gain depends on which component changes (range over warps,
synthetic identities differ, e.g. chin_width_ratio 0.47 London vs 0.28 synthetic), so a silent correction could
over-correct; widening keeps the measured value and makes the interpretation honest.

Note for fusion / pipeline: fusion rebuilds `MeasurementResult`s for fused values, which drops `attenuated`,
`attenuation` and `geometry`. Call `aesthetica.measure.annotate_attenuation(fused)` after fusion (idempotent; works on
objects and dicts), or copy the fields from the per-input result. `merge_profile_measurements` and `recompute` already do.
Consumers that only have an id can call `attenuation_info(id)`.

Registry: per-measurement `gain` {value, ci95 (bootstrap of the median over faces, computed from the validation team's raw
rows), iqr, n, limiting_warp, range_over_warps, synthetic_gain_median, class, policy, population_center, source};
`conventions.gain_policy`. Tool: `research/anatomy/tools/apply_validation_v2.py`. Validation composite ratios without a
registry id (`ratio:*` in the v2 report: jaw_width_face_width, nose_length_face_height, nose_width_mouth_width, ...) are not
in the registry.

## Landmark uncertainty

Samples are inflated per region (VAL-v1, by the core unless `FaceObservation.meta['landmark_sd_inflation']` says not)
and then by the validation-v2 residual factors (brows x1.15, face-oval x1.05, non-core face-oval x1.24;
`conventions.landmark_sd_inflation.residual_v2`). The residual is skipped when the core reports
`landmark_sd_inflation.residual_v2_applied: true` (or a VAL-v2 source), so it is never applied twice. Manually placed
landmarks (`meta['manual_landmark_indices']`) are never inflated.

## recompute (manual landmark overrides)

`recompute(analysis_dir, landmark_overrides)` with `landmark_overrides = {input_id: {index: [x, y]}}` (original-image px;
index 0..477 as int or string). Each call is relative to the original `result.json` (never modified): send the complete
set. Invalid requests raise `OverrideError` (InputError, code `invalid_landmark_override`, `details.problems` lists every
problem; missing analysis: code `not_found`). Writes `result_manual.json` and `overrides.json`; returns the updated
result with `manual_overrides` {overrides, changed_measurements, manual_sd_model, per_input diagnostics incl. baseline
reproduction of the original values}. Manual point SD = max(0.5 px, 0.005 x inter-ocular distance) per axis — an assumed
precision, not measured. Appearance-model features are recomputed only if the original photo is at
`analysis_dir/inputs/<source_name>`; otherwise the previous appearance assessment is reused and said so in `limitations`.
