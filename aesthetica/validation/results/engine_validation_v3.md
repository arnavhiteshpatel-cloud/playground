# Engine validation v3 (Team 16, independent) - final round

Analysis 2026-12-02 08:37. Current engine, full `pipeline.analyze` (`reconstruct=False`, TTA 8). Fresh held-out views `heldout_v3` (200 renders of id04-id08 generated for this round: `experiments/fresh_v3.yaml`) because the fusion x1.2 factor, quality term and attenuation flags were tuned on DEV / v2 statistics. Real faces: 15 London subjects NOT among the 20 faces of the methodology team's quality-term calibration, degraded with parameters different from that calibration; same-subject check tested on pairs/identities outside its calibration (smiling 3/4 views; 3DSK people). Scripts `validation/scripts/v3_*.py`; raw outputs `validation/out/v3/`.

## 0. Final ENABLE / LIMIT / DISABLE table

| area | verdict | evidence (this round) |
|---|---|---|
| Fusion v3_fusion_pool | ENABLE | fused ci95 coverage 0.944 (target 0.90), fused median err 1.50 vs median single 1.78 |
| Fusion v3_shared_close | LIMIT | fused ci95 coverage 0.855 (target 0.90), fused median err 2.40 vs median single 2.57 |
| Single-photo intervals under a shared close-range bias (26 mm, 0.28-0.34 m, no EXIF) | LIMIT | coverage 0.866, median err 2.68 |
| Score under degraded copies (blur, JPEG, resolution, exposure, colour cast) | ENABLE | scored copies inside the original interval 1.00-1.00; interval width ratio 1.00-1.08; withheld 0%-0% by condition |
| Score neutral vs smiling front | ENABLE | median |diff| 0.20, inside interval 1.00, same tier 0.71 |
| Score with a strong blue colour cast (WB 3200 K under daylight) | LIMIT | withheld in 100% (quality term 'cast_cool'); warm cast (WB 9000 K) withheld 0% with median shift 0.10: asymmetric; acceptable as conservative, but verify the cool-cast threshold on real indoor photos |
| Score withheld on 3/4 views | ENABLE | withheld 100%-100% |
| not_graded measures excluded from strengths / weaker points / score components / recommendations | ENABLE | references found: none |
| not_graded measures in region observations | LIMIT | 167 results show region observations for not_graded measures as percentile positions vs reference faces (labelled 'descriptive', certainty up to 'high'); the policy says comparison with norms is suppressed - drop the percentile wording or mark it attenuated |
| recompute (manual overrides) | ENABLE | 3 analyses: only dependent measurements changed, result.json untouched, revert reproduces originals |
| Same-subject check | LIMIT | worst FRR 0.029, worst FAR 0.016; but different people left 'unconfirmed' (kept together) in up to 0.225 of front-vs-3/4 pairs, and same-person front-vs-3/4 pairs are confirmed in only ~45 % - the check rarely decides across poses; frontal-frontal decisions are reliable (3DSK same-sex pairs: 1 false 'same' in 2450) |
| Same-subject check inside fusion (synthetic same identity) | LIMIT | 1/15 mixed-quality held-out sets of ONE identity had an input excluded as 'a different person' (an oblique-oblique pair just below its 0.80 threshold); the exclusion message quoted the highest similarity (0.92), which reads as contradictory |
| Pose (EXIF) and pose SD | LIMIT | yaw MAE 0.80 deg (0-15), 1.72 (15-30); bands with cov95 < 0.90: ['yaw@30-35 0.86', 'pitch@35-53 0.86', 'roll@35-53 0.72'] |
| 35-53 deg frontal exclusion | LIMIT | 37/43 excluded at true 35-53 deg; 1/136 wrongly excluded below 30 deg |
| Numeric distance only with trusted EXIF | ENABLE | EXIF median 0.7 %, p90 5.9 %, coverage 1.00; no-EXIF bounds coverage 0.95 |
| Calibrated landmark SD | ENABLE | all-core 2-SD coverage 0.975 (raw TTA 0.589) |
| Profile routing | ENABLE | 0/9 profiles with frontal-landmark measurements; profile module used 9/9 |
| Retake guidance: ranking of the first item | LIMIT | literal first item was not the introduced error in 3/15 loops: [('side_light', 'object')] (e.g. a hard side shadow reported first as an occluding 'object') |
| Reliability labels after following guidance | LIMIT | high/moderate-reliability count fell in 3 loops (['too_close']) although the error fell (0.30 m -> 1.5 m with a 2x lens): labels do not track accuracy for that change |
| Retake guidance | ENABLE | targeted the introduced error 100%-100% by distortion; error fell in every distortion: True; literal top item a generic setup request in 0/15 loops |
| Stale-EXIF detection | ENABLE | flagged 5/5, bounds cover 5/5 |
| Absolute mm measurements (D-013) | DISABLE | unchanged since v2 (individual iris-scale error ~5.5 % SD; see engine_validation_v2.md section 2) |
| Interpretation of strongly attenuated measures | DISABLE (as not_graded) | gain < 0.45 (v2 section 3); flags present (section 3) |

**Realistic confidence (for the final audit).** What is validated: geometry and its uncertainty on synthetic renders with exact ground truth - landmark-SD coverage 0.975, single-photo measurement ci95 coverage 0.87-0.98 across fresh held-out view types, fused coverage v3_fusion_pool 0.94, v3_shared_close 0.85; camera distance only with trusted EXIF; correct refusal behaviour (profiles, 35-53 deg band, closed eyes, stale EXIF). What is only partly validated: real-face landmark accuracy (manual templates, v1: ~1-2 % of IPD for eye/mouth points, 2.8-3.8 % for subnasale/menton) and real-face consistency (London), with no metric ground truth on real faces. What is NOT validated and must be presented as such: (1) MediaPipe-semantic ground truth equals MediaPipe's own frontal placement, not anatomy; (2) landmark gain < 1 means many shape differences between people are under-reported (nose width ~0.2-0.3, jaw ~0.4 of the true change) - the engine now flags these; (3) the aesthetic score's accuracy rests on the methodology team's own held-out evaluation (r = 0.65 claimed) on the same two rater panels; this validation only checks its consistency: same-person neutral vs smiling median |diff| 0.20, inside the interval 1.00. Synthetic evidence comes from one scan family (closed eyes, neutral, one texture); real-face evidence from studio photos of young adults. Treat all outputs as estimates with the stated intervals; absolute mm values remain disabled.

## 1. Multi-photo fusion and single-photo intervals (held-out v3)

| set type | sets | (set, measure) pairs | fused ci95 coverage | fused median / p90 err | median single median / p90 | best single median | fused <= median single | fused / single interval width | same-subject status |
|---|---|---|---|---|---|---|---|---|---|
| v3_fusion_pool | 15 | 462 | 0.944 | 1.50 / 6.92 | 1.78 / 7.25 | 1.13 | 0.84 | 1.00 | {'consistent': 14, 'majority': 1} |
| v3_shared_close | 5 | 200 | 0.855 | 2.40 / 13.42 | 2.57 / 13.70 | 1.07 | 0.62 | 0.78 | {'consistent': 5} |

Single photos (same jobs run alone):

| experiment / EXIF | n values | ci95 coverage | median |err| | p90 |err| |
|---|---|---|---|---|
| v3_fusion_pool/exif | 818 | 0.960 | 1.82 | 7.68 |
| v3_random_views/exif | 318 | 0.984 | 1.79 | 7.49 |
| v3_shared_close/noexif | 781 | 0.866 | 2.68 | 13.40 |

Errors: % of GT for ratios, native units for angles/indices; frontal-landmark measures only (profile-module values excluded); GT = frontal-orthographic MediaPipe-semantic landmarks of the identity.

## 2. Aesthetic score: same-person consistency, degradation and brightness (London, 15 held-out subjects)

Conditions: ev = exposure change; blur_s4 = Gaussian sigma 4 px; jpeg_q20; res_x0.25 = downscaled to 25 %; cast_3200K = camera white balance set for 3200 K under daylight (strong BLUE cast); cast_9000K = WB 9000 K (WARM/yellow cast).

| condition | n | score withheld | interval width (median) |
|---|---|---|---|
| nf | 14 | 0 % | 2.30 |
| sf | 15 | 0 % | 2.40 |
| nl3 | 15 | 100 % | n/a |
| nr3 | 14 | 100 % | n/a |
| sl3 | 15 | 100 % | n/a |
| sr3 | 15 | 100 % | n/a |
| ev-1.5 | 15 | 0 % | 2.30 |
| ev-0.75 | 15 | 0 % | 2.30 |
| ev+0.75 | 15 | 0 % | 2.30 |
| ev+1.5 | 14 | 0 % | 2.40 |
| blur_s4 | 15 | 0 % | 2.60 |
| jpeg_q20 | 15 | 0 % | 2.60 |
| res_x0.25 | 14 | 0 % | 2.40 |
| cast_3200K | 15 | 100 % | n/a |
| cast_9000K | 15 | 0 % | 2.30 |

| vs neutral front | n with score | median |diff| | max |diff| | median diff | inside nf interval | nf inside own interval | width ratio | same most-likely tier |
|---|---|---|---|---|---|---|---|---|
| blur_s4 | 14 | 0.10 | 0.50 | 0.10 | 1.00 | 1.00 | 1.08 | 0.79 |
| cast_9000K | 14 | 0.10 | 0.20 | 0.00 | 1.00 | 1.00 | 1.00 | 1.00 |
| ev+0.75 | 14 | 0.10 | 0.30 | 0.10 | 1.00 | 1.00 | 1.00 | 0.79 |
| ev+1.5 | 13 | 0.30 | 0.70 | 0.30 | 1.00 | 1.00 | 1.04 | 0.69 |
| ev-0.75 | 14 | 0.05 | 0.10 | 0.00 | 1.00 | 1.00 | 1.00 | 1.00 |
| ev-1.5 | 14 | 0.05 | 0.20 | 0.00 | 1.00 | 1.00 | 1.00 | 1.00 |
| jpeg_q20 | 14 | 0.15 | 0.50 | 0.05 | 1.00 | 1.00 | 1.08 | 0.79 |
| res_x0.25 | 13 | 0.10 | 0.40 | -0.10 | 1.00 | 1.00 | 1.00 | 0.92 |
| sf | 14 | 0.20 | 0.90 | 0.10 | 1.00 | 1.00 | 1.04 | 0.71 |

Same-person spread across the scored views: median SD 0.14 points vs median reported half-width 1.19 (n=14). Brightness series median shift vs neutral front: ev-1.5 0.00, ev-0.75 0.00, ev+0.75 0.10, ev+1.5 0.30. Spearman(|shift|, interval-width ratio) over degraded copies: 0.16.

## 3. Attenuation flags

result.json of 3 London neutral fronts: not_graded flagged = 11 (bigonial_bizygomatic_ratio, bitemporal_bizygomatic_ratio, chin_height_proportion, forehead_width_ratio, jaw_contour_angle_frontal_deg, lower_face_proportion, nasal_height_proportion, nasal_index, nose_to_face_width_ratio, nose_to_mouth_width_ratio, nose_width_to_intercanthal_ratio); widen = 12 (chin_contour_angle_deg, chin_philtrum_ratio, chin_width_ratio, eye_aspect_ratio, eye_width_to_intercanthal_ratio, facial_index, fwhr, interbrow_distance_ratio, intercanthal_index, lip_fullness_ratio, lower_third_lip_chin_ratio, thirds_mid_to_lower_ratio). v2 strongly-attenuated registry measures missing a flag: []; v2 attenuated-stable missing: []; flagged but not in v2 lists: [].

not_graded measurement ids found in: strengths: []; weaker_points: []; components: []; regions: ['bigonial_bizygomatic_ratio', 'bitemporal_bizygomatic_ratio', 'chin_height_proportion', 'forehead_width_ratio', 'jaw_contour_angle_frontal_deg', 'lower_face_proportion', 'nasal_height_proportion', 'nasal_index', 'nose_to_face_width_ratio', 'nose_to_mouth_width_ratio', 'nose_width_to_intercanthal_ratio']; recommendations: [].

All London v3 results (221 with not_graded measures): references to not_graded ids by section: {'regions': 167} (strengths / weaker points / components / recommendations must be empty).

## 4. recompute (manual landmark override)

| subject | landmark | shift px | changed | engine-dependent | changed but not dependent | dependent not changed | other values identical | result.json untouched | revert max rel diff | score before/after/revert |
|---|---|---|---|---|---|---|---|---|---|---|
| 001 | 129 | 11.8 | 12 | 12 | [] | [] | True | True | 0.000000 | 5.4/5.4/5.4 |
| 006 | 129 | 11.3 | 12 | 12 | [] | [] | True | True | 0.000000 | 4.2/4.2/4.2 |
| 012 | 129 | 11.0 | 12 | 12 | [] | [] | True | True | 0.000000 | 5.7/5.7/5.7 |

## 5. Same-subject check (pairs outside its calibration)

| pair kind | n | same | unconfirmed | different | rate | rate (unconfirmed counted as failure) |
|---|---|---|---|---|---|---|
| 3dsk_diff_same_sex | 2450 | 1 | 12 | 2437 | FAR 0.000 | 0.005 |
| 3dsk_vs_london_diff | 300 | 0 | 0 | 300 | FAR 0.000 | 0.000 |
| london_diff_nf_sl3 | 306 | 0 | 66 | 240 | FAR 0.000 | 0.216 |
| london_diff_nf_sr3 | 306 | 1 | 68 | 237 | FAR 0.003 | 0.225 |
| london_diff_nl3_sl3 | 306 | 2 | 10 | 294 | FAR 0.007 | 0.039 |
| london_diff_sl3_sr3 | 306 | 5 | 15 | 286 | FAR 0.016 | 0.065 |
| london_same_nf_sl3 | 102 | 47 | 55 | 0 | FRR 0.000 | 0.539 |
| london_same_nf_sr3 | 102 | 45 | 56 | 1 | FRR 0.010 | 0.559 |
| london_same_nl3_sl3 | 102 | 89 | 10 | 3 | FRR 0.029 | 0.127 |
| london_same_sl3_sr3 | 102 | 96 | 4 | 2 | FRR 0.020 | 0.059 |

FRR = same person judged 'different' (would be excluded); FAR = different people judged 'same'. 'Unconfirmed' pairs are kept together and reported, so for different people the practical failure rate is 'not flagged different'.

## 6. Regression of v1/v2 headline checks (current engine)

Fresh held-out v3 component run: 199 localized views.

| true |yaw| band | variant | n | yaw MAE / bias / cov95 | pitch MAE / bias / cov95 | roll MAE / bias / cov95 |
|---|---|---|---|---|---|
| 0-15 | noexif | 81 | 1.00 / -0.25 / 0.99 | 2.42 / -1.55 / 0.88 | 0.42 / +0.14 / 1.00 |
| 15-30 | noexif | 55 | 2.76 / +0.66 / 0.93 | 2.98 / -2.50 / 0.87 | 1.14 / -0.04 / 0.93 |
| 30-35 | noexif | 14 | 4.09 / +0.49 / 0.79 | 3.60 / -3.58 / 0.93 | 1.80 / -0.40 / 0.93 |
| 35-53 | noexif | 43 | 7.21 / +1.70 / 0.91 | 2.94 / -0.77 / 0.84 | 4.05 / -0.07 / 0.72 |
| >53 | noexif | 6 | 12.03 / +10.53 / 1.00 | 2.68 / +0.24 / 0.83 | 5.39 / -0.99 / 0.67 |
| 0-15 | exif | 81 | 0.80 / -0.26 / 1.00 | 1.91 / -1.29 / 0.95 | 0.41 / +0.17 / 1.00 |
| 15-30 | exif | 55 | 1.72 / -0.00 / 0.96 | 2.54 / -2.61 / 0.95 | 1.08 / +0.03 / 0.95 |
| 30-35 | exif | 14 | 2.32 / +0.40 / 0.86 | 2.94 / -3.09 / 0.93 | 1.58 / +0.05 / 0.93 |
| 35-53 | exif | 43 | 4.58 / +1.35 / 0.93 | 2.47 / -0.86 / 0.86 | 3.70 / +0.08 / 0.72 |
| >53 | exif | 6 | 9.27 / +8.12 / 1.00 | 2.43 / -0.43 / 0.83 | 4.48 / -1.58 / 0.67 |

| band | n | frontal excluded |
|---|---|---|
| 0-15 | 81 | 0 |
| 15-30 | 55 | 1 |
| 30-35 | 14 | 0 |
| 35-53 | 43 | 37 |
| >53 | 6 | 6 |

Distance: EXIF numeric 100 %, median err 0.7 %, |err| p90 5.9 %, coverage 1.00; no EXIF numeric 0 %, bounds coverage 0.95. Iris scale used on closed eyes: {'noexif': 0, 'exif': 0}.

Landmark SD (calibrated) 2-SD coverage by region: ALL_CORE 0.975, brows 0.940, eyes_noncore 0.971, face_oval 0.942, face_oval_noncore 0.919, iris_noncore 0.970, lips 0.973, lips_noncore 0.968, nose 0.968, nose_noncore 0.982, other_mesh 0.979, other_mesh_noncore 0.986.

Profile routing (London v3 profiles): 9 images, frontal-landmark measurements in 0, profile module used 9, profile measurements reported 9, scores 0.

Held-out v3 single photos with frontal-landmark measurements by true |yaw| band: 0-15: 50/54, 15-30: 23/31, 30-35: 6/11, 35-53: 2/19, >53: 0/5.

Retake-guidance loop (new distortion magnitudes, 3 identities):

| distortion | n | targeted introduced error | literal top item | median err before -> after | measures improved | high/moderate measures before -> after |
|---|---|---|---|---|---|---|
| camera_low | 3 | 1.00 | {'pitch': 3} | 1.33 -> 1.11 | 0.60 | 0.00 -> 17.00 |
| pitch_down20 | 3 | 1.00 | {'pitch': 3} | 1.70 -> 0.97 | 0.73 | 0.00 -> 17.00 |
| side_light | 3 | 1.00 | {'object': 3} | 1.17 -> 0.50 | 0.61 | 1.00 -> 15.00 |
| too_close | 3 | 1.00 | {'distance': 3} | 1.83 -> 0.82 | 0.71 | 4.00 -> 0.00 |
| yaw30 | 3 | 1.00 | {'yaw': 3} | 1.40 -> 0.87 | 0.83 | 0.00 -> 17.00 |
Stale EXIF (26 mm claimed on a 2x centre crop, EXIF dimensions of the uncropped image): flagged 5/5, numeric distance withheld 5/5, bounds cover the truth 5/5.

