# Engine validation v1 (Team 16, independent) - held-out synthetic set + London real faces

Engine `aesthetica` 0.1.0 (source sha256[:16] `eed956d554dcace9`), run 2026-12-02 03:34; analysis 2026-12-02 03:40. Held-out split: 865 items (identities id04-id08), detected 862, localized 862. TTA K=8, canonical shape model, `normalize_face` = `persp_backproject_v1/model`. Scripts: `validation/scripts/engine_run_heldout.py`, `london_eval.py`, `engine_analyze.py`, `engine_report.py`. Raw data: `validation/out/engine_eval/`, `validation/out/london/` (git-ignored; London images and any overlays stay there).

Conditions: **noexif** = image as delivered (renders carry no EXIF -> engine's device-mixture focal prior); **exif** = the exact effective 35 mm-equivalent focal of the delivered image injected as `exif.focal_35mm`; **exif_claimed** = crop-equivalence items with the (wrong) pre-crop focal. Ratio errors are |measured/GT - 1| in %, GT = the identity's frontal-orthographic MediaPipe-semantic landmarks. 'interior' ratios = harness ratios that do not use lateral face-oval points (nose/mouth, mid/lower face, intercanthal/biocular, nose length/face height, chin/lower face); 'lateral contour' = face width/height, jaw/face, mouth/face, biocular/face width.

Decision rule (VALIDATION_PLAN section 6, paired over items x ratios): ENABLE if median |error| falls >= 10 % (or, when raw median <= 1 %, rises <= 0.25 pp), p90 <= 1.05 x raw p90 and Wilcoxon p < 0.05; NEUTRAL if the median changes <= 0.25 pp with the tail not worse; otherwise DISABLE.

## 1. Verdicts

### ENABLE
- **Small-face detection path (tiled search)**: engine detection 99.7 % on held-out vs 90.4 % for single-pass MediaPipe (rear-camera-far 100 %, mirror-selfie 100 %; baseline 0-9 %).
- **TTA landmarks** (K=8): median core NME 1.49 % vs 1.56 % single-pass (same items).
- **Pose (yaw/pitch/roll) for |yaw| <= 35 deg**: with EXIF yaw MAE 0.66 deg (|yaw| <= 15) and 1.89 deg (25-35), 95 % coverage 1.00 / 1.00.
- **`normalize_face` WITH a trustworthy focal length (EXIF) for interior ratio measurements** in these conditions: camera pitch +10..+20 (4.59 -> 2.75 %), camera pitch -20..-10 (4.71 -> 2.20 %), crop_equivalence (2.43 -> 1.71 %), dolly d 0.75-1.3 m (1.85 -> 1.34 %), dolly d >=1.3 m (1.35 -> 1.17 %), fixed_26mm d 0.4-0.7 m (2.63 -> 1.97 %), fixed_26mm d 0.75-1.3 m (2.24 -> 1.81 %), fixed_77mm d 0.75-1.3 m (1.83 -> 1.17 %), focal f35 120 @1m (1.57 -> 0.85 %), focal f35 40-77 @1m (1.78 -> 1.04 %), focal f35 <=28 @1m (2.39 -> 1.72 %), frontal reference (0,0,0) (1.94 -> 1.15 %), pitch +25 (6.59 -> 4.11 %), pitch +5-15 (3.42 -> 1.30 %), pitch -25 (10.85 -> 4.54 %), pitch -5-15 (3.44 -> 2.51 %), roll |25| (3.68 -> 2.73 %), roll |5-15| (2.26 -> 1.57 %), scenario_mirror_selfie (4.99 -> 2.72 %), scenario_portrait_tele (2.53 -> 1.98 %), scenario_selfie_armslength (5.14 -> 1.89 %), scenario_webcam (7.39 -> 3.04 %), yaw |25-35| (4.30 -> 3.41 %), yaw |45-55| (10.52 -> 7.07 %).
- Registry measurements (pose/distance/focal experiments pooled, EXIF) that pass the rule and do not depend on eye/iris landmarks: `brows_region_asymmetry`, `canthal_tilt_deg`, `cheeks_region_asymmetry`, `chin_contour_angle_deg`, `chin_height_proportion`, `chin_philtrum_ratio`, `commissure_tilt_deg`, `cupids_bow_depth_ratio`, `eye_height_difference`, `eyes_region_asymmetry`, `face_width_level`, `facial_asymmetry_index`, `facial_index`, `gonion_vertical_position`, `hemiface_width_asymmetry`, `interbrow_distance_ratio`, `lip_height_ratio`, `lower_third_lip_chin_ratio`, `nasal_tip_deviation`, `nose_region_asymmetry`, `nose_to_face_width_ratio`, `philtrum_to_upper_vermilion_ratio`, `thirds_mid_to_lower_ratio`.
### LIMIT
- **Pose at |yaw| 45-55 deg**: yaw under-estimated (median signed error by true yaw: -55: +10.5, -45: +4.7, -35: +2.8, 35: -2.4, 45: -4.9, 55: -10.1 deg), MAE 7.57 deg, coverage 0.15; roll MAE 4.53 deg, coverage 0.10. Report yaw > 40 deg only as 'oblique, >= estimate' or inflate pose SD (yaw x2.5 needed for 95 % coverage at 45-55 deg).
- **Distance**: with EXIF median error 9.3 % (|err| p90 12.6 %), coverage 0.96 - a systematic +bias (canonical face larger than the test heads; see iris section). Without EXIF median -38.5 % (|err| p90 45.4 %); intervals cover (0.99) only because they are very wide. Show distance only with EXIF; otherwise 'unknown'.
- **`normalize_face` for lateral-contour (face-oval width) measures**: only at close range with EXIF (dolly <0.4 m: 8.71 -> 4.80 %; 26 mm 0.4-0.7 m: 5.50 -> 2.32 %) and at |yaw| 45-55; keep raw 2D at >= 0.75 m and for |yaw| 5-35, roll >= 25 deg (section 5 table).
- **`normalize_face` at < 0.4 m (interior ratios, EXIF)** [dolly d <0.4 m]: median 3.96 -> 2.75 %, p90 5.77 -> 6.47 %, 30 % of pairs worse by > 1 pp (verdict DISABLE: tail worse): enable only with widened intervals and per-measurement gating at selfie distance.
- **`normalize_face` at < 0.4 m (interior ratios, EXIF)** [fixed_26mm d <0.4 m]: median 4.28 -> 2.67 %, p90 6.17 -> 5.80 %, 24 % of pairs worse by > 1 pp (verdict DISABLE: not significant (Wilcoxon p = 0.16, n = 25 pairs)): enable only with widened intervals and per-measurement gating at selfie distance.
- **Landmark SD (TTA)**: under-confident by a factor ~3.6 (2-SD coverage 0.54, Spearman(SD, |err|) 0.27); apply the per-region inflation factors of table 6 (real faces vs manual templates need k95 = 4.5).
### DISABLE
- **`normalize_face` WITHOUT EXIF (device focal prior) for lateral-contour measures**: e.g. dolly >= 1.3 m 0.57 -> 7.54 %, 77 mm >= 1.3 m 0.35 -> 5.67 %, frontal reference 3.47 -> 6.81 % (the prior assumes a closer, wider camera and over-corrects).
- Registry measurements (non-eye) for which normalisation fails the rule (EXIF) - keep raw 2D or gate: `bitemporal_bizygomatic_ratio`, `brow_slope_deg`, `eye_to_face_width_ratio`, `eye_width_to_intercanthal_ratio`, `forehead_width_ratio`, `intercanthal_index`, `jaw_contour_angle_frontal_deg`, `lower_face_proportion`, `mouth_corner_height_difference`, `mouth_region_asymmetry`, `nasal_height_proportion`, `nasal_index`, `smile_width_ratio`. Eye-landmark-dependent measures that also fail (not validatable on the closed-eye scan, listed for completeness): `brow_height_difference`, `brow_thickness_ratio`, `eye_aspect_ratio`, `inferior_scleral_show_ratio`.
- **Iris-based metric scale**: the eye-open gate passed on 21 held-out items although the scan's eyes are CLOSED (tinted glasses, hard side light, strong low light, right-side crop) and MediaPipe's iris diameter is 6.2 % larger than the manually annotated iris on real faces. Disable until the gate rejects these cases and the iris bias is corrected (section 8).
- **Profile images**: on London true profiles the engine returns a face for 189/408 images, 82 of them classified frontal/near-frontal (visual check: landmarks fitted to the ear or a collapsed mesh). Any detection on a profile-like image must be rejected or forced to 'profile/unusable'.
- **Crop with stale EXIF**: with the pre-crop focal claimed, distance error -46.7..-50.4 % and the 95 % interval covers the truth in 0/5 identities; nothing flags the inconsistency (same aspect ratio). Treat EXIF focal as unverified when the image is smaller than EXIF PixelX/YDimension or when the software tag indicates editing.

## 2. Detection and landmarks (held-out)

| experiment | engine detection rate |
|---|---|
| blur | 1.00 |
| camera_height | 1.00 |
| compression | 1.00 |
| crop_equivalence | 1.00 |
| distance_dolly | 1.00 |
| distance_fixed_26mm | 1.00 |
| distance_fixed_77mm | 1.00 |
| focal_sweep | 1.00 |
| light_azimuth | 1.00 |
| light_colour_temperature | 1.00 |
| light_elevation | 1.00 |
| light_hardness | 1.00 |
| noise_exposure_colour | 1.00 |
| occlusion | 0.97 |
| pitch_sweep | 1.00 |
| resolution | 1.00 |
| roll_sweep | 1.00 |
| scenario_mirror_selfie | 1.00 |
| scenario_portrait_tele | 1.00 |
| scenario_rear_far | 1.00 |
| scenario_selfie_armslength | 1.00 |
| scenario_webcam | 1.00 |
| yaw_sweep | 1.00 |

## 3. Pose (held-out; error = estimate - GT, deg)

| group | variant | n | yaw MAE / bias / p90 / cov95 | pitch MAE / bias / p90 / cov95 | roll MAE / bias / p90 / cov95 |
|---|---|---|---|---|---|
| all_localized | noexif | 862 | 1.22 / -0.54 / 3.27 / 0.96 | 2.05 / -1.46 / 4.39 / 0.93 | 0.49 / +0.20 / 0.98 / 0.97 |
| all_localized | exif | 862 | 1.03 / -0.73 / 1.68 / 0.98 | 1.86 / -0.96 / 3.66 / 0.93 | 0.49 / +0.20 / 1.00 / 0.96 |
| pose_sweeps | noexif | 155 | 2.40 / -0.51 / 7.80 / 0.85 | 2.00 / -1.36 / 4.14 / 0.92 | 1.00 / +0.21 / 3.61 / 0.86 |
| pose_sweeps | exif | 155 | 1.80 / -0.83 / 4.60 / 0.89 | 1.60 / -0.72 / 3.03 / 0.97 | 0.95 / +0.20 / 3.48 / 0.86 |
| yaw_abs_le15 | noexif | 25 | 0.73 / -0.47 / 1.50 / 1.00 | 1.92 / -1.56 / 3.65 / 1.00 | 0.23 / +0.22 / 0.36 / 1.00 |
| yaw_abs_le15 | exif | 25 | 0.66 / -0.50 / 1.13 / 1.00 | 1.54 / -0.84 / 2.87 / 1.00 | 0.22 / +0.20 / 0.44 / 1.00 |
| yaw_abs_25_35 | noexif | 20 | 4.31 / +0.69 / 6.04 / 0.80 | 2.47 / -2.06 / 4.57 / 0.85 | 1.14 / +0.06 / 3.00 / 0.85 |
| yaw_abs_25_35 | exif | 20 | 1.89 / +0.53 / 3.40 / 1.00 | 2.08 / -1.60 / 3.95 / 0.95 | 1.19 / +0.11 / 3.00 / 0.85 |
| yaw_abs_45_55 | noexif | 20 | 10.75 / -0.03 / 13.70 / 0.00 | 1.25 / -0.31 / 2.06 / 1.00 | 4.90 / -0.95 / 6.50 / 0.05 |
| yaw_abs_45_55 | exif | 20 | 7.57 / -0.09 / 10.55 / 0.15 | 1.26 / -0.77 / 1.95 / 1.00 | 4.53 / -0.88 / 5.92 / 0.10 |
| pitch_sweep | noexif | 35 | 0.55 / -0.54 / 0.84 / 1.00 | 2.60 / -1.36 / 5.26 / 0.83 | 0.45 / +0.32 / 0.99 / 1.00 |
| pitch_sweep | exif | 35 | 0.87 / -0.85 / 1.22 / 1.00 | 1.87 / -0.81 / 3.60 / 0.94 | 0.44 / +0.31 / 0.96 / 1.00 |
| roll_sweep | noexif | 35 | 0.60 / -0.50 / 1.01 / 1.00 | 1.21 / -1.36 / 1.89 / 1.00 | 0.18 / +0.17 / 0.28 / 1.00 |
| roll_sweep | exif | 35 | 0.74 / -0.83 / 1.09 / 1.00 | 1.12 / -0.31 / 1.93 / 1.00 | 0.17 / +0.17 / 0.26 / 1.00 |
| camera_height | noexif | 20 | 0.57 / -0.55 / 0.92 / 1.00 | 2.67 / -1.57 / 4.83 / 0.85 | 0.29 / +0.29 / 0.49 / 1.00 |
| camera_height | exif | 20 | 0.87 / -0.90 / 1.15 / 1.00 | 1.87 / -0.89 / 3.05 / 0.95 | 0.28 / +0.28 / 0.49 / 1.00 |
| distance_and_focal | noexif | 125 | 0.71 / -0.70 / 1.03 / 1.00 | 1.40 / -0.60 / 2.52 / 1.00 | 0.20 / +0.19 / 0.33 / 1.00 |
| distance_and_focal | exif | 125 | 0.84 / -0.86 / 1.21 / 1.00 | 1.36 / -0.63 / 2.31 / 1.00 | 0.20 / +0.19 / 0.33 / 1.00 |
| degradations | noexif | 367 | 1.25 / -0.59 / 3.86 / 0.97 | 2.30 / -1.64 / 5.00 / 0.92 | 0.49 / +0.24 / 1.22 / 0.99 |
| degradations | exif | 367 | 1.01 / -0.78 / 2.15 / 0.99 | 2.15 / -1.02 / 4.98 / 0.89 | 0.50 / +0.24 / 1.25 / 0.97 |
| lighting | noexif | 80 | 0.59 / -0.32 / 1.20 / 1.00 | 1.74 / -1.86 / 3.26 / 0.97 | 0.27 / +0.12 / 0.62 / 1.00 |
| lighting | exif | 80 | 0.75 / -0.61 / 1.29 / 1.00 | 1.40 / -0.87 / 2.43 / 1.00 | 0.27 / +0.11 / 0.61 / 1.00 |
| scenarios | noexif | 120 | 0.66 / -0.07 / 1.47 / 1.00 | 2.36 / -1.86 / 4.75 / 0.89 | 0.32 / +0.12 / 0.66 / 1.00 |
| scenarios | exif | 120 | 0.55 / -0.13 / 1.21 / 1.00 | 2.17 / -1.60 / 4.44 / 0.86 | 0.32 / +0.11 / 0.74 / 1.00 |
| mirrored | noexif | 25 | 0.55 / +0.42 / 1.10 / 1.00 | 2.90 / -3.02 / 4.72 / 0.88 | 0.25 / -0.02 / 0.48 / 1.00 |
| mirrored | exif | 25 | 0.54 / +0.34 / 1.09 / 1.00 | 2.81 / -2.95 / 4.55 / 0.76 | 0.24 / -0.00 / 0.48 / 1.00 |

Median signed yaw error by true yaw (EXIF): -55: +10.48, -45: +4.70, -35: +2.82, -25: +1.38, -15: -0.26, -5: -0.93, 0: -0.84, 5: -0.20, 15: -0.31, 25: -1.53, 35: -2.41, 45: -4.90, 55: -10.07.

## 4. Focal length and distance (held-out)

| group | variant | n | f35 median abs log err | f35 interval cov. | distance err median % | |err| p90 % | interval cov. |
|---|---|---|---|---|---|---|---|
| all | noexif | 862 | 0.528 | 1.00 | -38.5 | 45.4 | 0.99 |
| all | exif | 862 | 0.000 | 1.00 | +9.3 | 12.6 | 0.96 |
| dist_le_0.5m | noexif | 168 | 0.027 | 0.99 | +13.4 | 19.6 | 1.00 |
| dist_le_0.5m | exif | 168 | 0.000 | 1.00 | +11.4 | 14.2 | 0.86 |
| dist_0.5_1.2m | noexif | 611 | 0.567 | 1.00 | -40.5 | 44.2 | 1.00 |
| dist_0.5_1.2m | exif | 611 | 0.000 | 1.00 | +9.0 | 12.3 | 0.98 |
| dist_gt_1.2m | noexif | 83 | 0.055 | 0.98 | +10.0 | 63.3 | 0.94 |
| dist_gt_1.2m | exif | 83 | 0.000 | 1.00 | +7.8 | 10.5 | 1.00 |
| distance_dolly | noexif | 40 | 0.458 | 0.90 | -26.9 | 75.5 | 0.88 |
| distance_dolly | exif | 40 | 0.000 | 1.00 | +10.0 | 14.4 | 0.88 |
| distance_fixed_26mm | noexif | 35 | 0.043 | 1.00 | +15.3 | 18.1 | 1.00 |
| distance_fixed_26mm | exif | 35 | 0.000 | 1.00 | +9.9 | 13.9 | 0.91 |
| distance_fixed_77mm | noexif | 20 | 0.708 | 1.00 | -48.9 | 62.1 | 1.00 |
| distance_fixed_77mm | exif | 20 | 0.000 | 1.00 | +9.1 | 11.8 | 1.00 |
| focal_sweep | noexif | 30 | 0.519 | 1.00 | -28.1 | 85.8 | 1.00 |
| focal_sweep | exif | 30 | 0.000 | 1.00 | +9.3 | 12.0 | 1.00 |

Crop equivalence (26 mm render at 2x resolution centre-cropped = 52 mm view):

| identity | item | noexif dist err % | exif (true) dist err % | exif_claimed dist err % (covered) | ratio err median %: exif / claimed |
|---|---|---|---|---|---|
| id04 | tele_direct | -41.9 | +13.4 | - | 2.80 / - |
| id04 | wide_full | +15.2 | +13.3 | - | 2.49 / - |
| id04 | wide_hires | -41.9 | +13.4 | -46.7 (False) | 2.81 / 5.54 |
| id05 | tele_direct | -6.8 | +10.4 | - | 1.72 / - |
| id05 | wide_full | +18.1 | +10.5 | - | 1.80 / - |
| id05 | wide_hires | -4.2 | +10.4 | -48.3 (False) | 1.55 / 2.92 |
| id06 | tele_direct | -8.3 | +6.2 | - | 2.49 / - |
| id06 | wide_full | +13.6 | +6.7 | - | 2.46 / - |
| id06 | wide_hires | -8.4 | +6.2 | -50.4 (False) | 2.50 / 5.12 |
| id07 | tele_direct | -36.6 | +9.0 | - | 1.54 / - |
| id07 | wide_full | +13.9 | +9.3 | - | 1.81 / - |
| id07 | wide_hires | -37.7 | +8.8 | -49.1 (False) | 1.33 / 3.07 |
| id08 | tele_direct | -42.6 | +11.7 | - | 1.59 / - |
| id08 | wide_full | +13.8 | +11.8 | - | 1.37 / - |
| id08 | wide_hires | -42.6 | +11.7 | -47.5 (False) | 1.59 / 4.42 |

## 5. `normalize_face` vs raw 2D (held-out, ratio |error| %, paired over items x ratios)

Columns: raw = engine TTA landmarks in 2D; norm = `normalize_face`; MP-base = single-pass MediaPipe baseline; worse>1pp = fraction of (item, ratio) pairs made worse by more than 1 percentage point.

| condition | ratios | raw med / p90 | norm EXIF med / p90 | worse>1pp | verdict EXIF | norm noEXIF med / p90 | worse>1pp | verdict noEXIF | MP-base med |
|---|---|---|---|---|---|---|---|---|---|
| camera pitch +10..+20 | interior | 4.59 / 9.74 | 2.75 / 7.26 | 0.10 | ENABLE | 3.42 / 7.36 | 0.12 | ENABLE | 4.81 |
| camera pitch +10..+20 | lateral_contour | 2.74 / 12.16 | 3.67 / 7.43 | 0.40 | DISABLE | 7.37 / 13.37 | 0.72 | DISABLE | 2.39 |
| camera pitch -20..-10 | interior | 4.71 / 15.57 | 2.20 / 4.58 | 0.08 | ENABLE | 1.94 / 4.04 | 0.12 | ENABLE | 5.22 |
| camera pitch -20..-10 | lateral_contour | 3.87 / 5.67 | 2.34 / 4.04 | 0.12 | ENABLE | 4.75 / 7.99 | 0.53 | DISABLE | 3.96 |
| crop_equivalence | interior | 2.43 / 3.60 | 1.71 / 3.51 | 0.24 | ENABLE | 1.76 / 4.20 | 0.27 | DISABLE | 1.02 |
| crop_equivalence | lateral_contour | 4.72 / 7.88 | 2.56 / 4.52 | 0.15 | ENABLE | 4.12 / 8.80 | 0.47 | DISABLE | 5.81 |
| degradation:blur (frontal) | interior | 2.75 / 6.51 | 2.22 / 5.78 | 0.19 | ENABLE | 2.31 / 5.67 | 0.24 | ENABLE | 2.34 |
| degradation:blur (frontal) | lateral_contour | 3.92 / 6.34 | 2.15 / 3.64 | 0.23 | ENABLE | 6.38 / 8.38 | 0.69 | DISABLE | 4.76 |
| degradation:blur (selfie) | interior | 5.76 / 10.41 | 2.69 / 6.74 | 0.15 | ENABLE | 2.73 / 6.86 | 0.15 | ENABLE | 6.06 |
| degradation:blur (selfie) | lateral_contour | 7.25 / 10.03 | 3.96 / 5.55 | 0.27 | ENABLE | 3.69 / 5.21 | 0.25 | ENABLE | 7.26 |
| degradation:compression (frontal) | interior | 2.11 / 4.50 | 1.47 / 3.70 | 0.15 | ENABLE | 1.60 / 4.07 | 0.23 | ENABLE | 1.46 |
| degradation:compression (frontal) | lateral_contour | 3.60 / 6.98 | 2.26 / 3.50 | 0.17 | ENABLE | 6.70 / 8.38 | 0.72 | DISABLE | 4.16 |
| degradation:compression (selfie) | interior | 4.99 / 10.54 | 1.89 / 4.94 | 0.10 | ENABLE | 1.92 / 4.88 | 0.09 | ENABLE | 5.26 |
| degradation:compression (selfie) | lateral_contour | 6.74 / 10.03 | 3.49 / 6.07 | 0.30 | ENABLE | 3.28 / 5.82 | 0.27 | ENABLE | 7.26 |
| degradation:noise_exposure_colour (frontal) | interior | 2.17 / 4.99 | 1.29 / 4.40 | 0.14 | ENABLE | 1.33 / 4.39 | 0.21 | ENABLE | 1.30 |
| degradation:noise_exposure_colour (frontal) | lateral_contour | 3.80 / 6.44 | 1.98 / 3.81 | 0.22 | ENABLE | 6.56 / 8.42 | 0.70 | DISABLE | 3.61 |
| degradation:noise_exposure_colour (selfie) | interior | 5.30 / 11.31 | 1.87 / 5.19 | 0.09 | ENABLE | 1.88 / 5.26 | 0.08 | ENABLE | 4.82 |
| degradation:noise_exposure_colour (selfie) | lateral_contour | 6.91 / 10.20 | 3.31 / 5.80 | 0.28 | ENABLE | 3.04 / 5.53 | 0.28 | ENABLE | 7.19 |
| degradation:occlusion (frontal) | interior | 2.76 / 10.46 | 2.37 / 8.51 | 0.17 | ENABLE | 2.27 / 8.08 | 0.25 | ENABLE | 2.51 |
| degradation:occlusion (frontal) | lateral_contour | 3.45 / 6.72 | 2.48 / 7.12 | 0.30 | DISABLE | 6.06 / 10.45 | 0.56 | DISABLE | 3.22 |
| degradation:occlusion (yaw25) | interior | 3.93 / 12.91 | 3.67 / 10.56 | 0.25 | DISABLE | 3.36 / 9.33 | 0.20 | ENABLE | 3.91 |
| degradation:occlusion (yaw25) | lateral_contour | 2.94 / 10.36 | 3.20 / 8.23 | 0.39 | DISABLE | 5.55 / 10.70 | 0.54 | DISABLE | 2.77 |
| degradation:resolution (frontal) | interior | 2.58 / 6.20 | 1.83 / 6.02 | 0.18 | ENABLE | 1.99 / 5.58 | 0.27 | ENABLE | 2.14 |
| degradation:resolution (frontal) | lateral_contour | 4.00 / 6.55 | 2.12 / 3.23 | 0.22 | ENABLE | 6.34 / 7.88 | 0.72 | DISABLE | 4.39 |
| degradation:resolution (yaw25) | interior | 4.26 / 6.96 | 3.92 / 6.83 | 0.16 | DISABLE | 3.35 / 6.35 | 0.12 | ENABLE | 2.69 |
| degradation:resolution (yaw25) | lateral_contour | 1.14 / 10.28 | 3.19 / 5.09 | 0.60 | DISABLE | 6.49 / 8.58 | 0.78 | DISABLE | 1.71 |
| dolly d 0.4-0.7 m | interior | 2.64 / 4.06 | 2.13 / 3.77 | 0.22 | DISABLE | 2.00 / 3.94 | 0.22 | DISABLE | 2.20 |
| dolly d 0.4-0.7 m | lateral_contour | 5.39 / 9.07 | 2.35 / 4.80 | 0.05 | ENABLE | 3.80 / 5.69 | 0.25 | ENABLE | 6.60 |
| dolly d 0.75-1.3 m | interior | 1.85 / 2.86 | 1.34 / 2.28 | 0.08 | ENABLE | 0.98 / 3.12 | 0.22 | DISABLE | 1.56 |
| dolly d 0.75-1.3 m | lateral_contour | 2.36 / 4.90 | 2.17 / 3.43 | 0.30 | NEUTRAL | 6.93 / 8.89 | 0.93 | DISABLE | 2.74 |
| dolly d <0.4 m | interior | 3.96 / 5.77 | 2.75 / 6.47 | 0.30 | DISABLE | 2.96 / 4.99 | 0.26 | DISABLE | 3.67 |
| dolly d <0.4 m | lateral_contour | 8.71 / 13.99 | 4.80 / 6.77 | 0.00 | ENABLE | 1.42 / 3.22 | 0.00 | ENABLE | 9.42 |
| dolly d >=1.3 m | interior | 1.35 / 2.18 | 1.17 / 2.14 | 0.04 | ENABLE | 0.92 / 2.64 | 0.18 | DISABLE | 0.91 |
| dolly d >=1.3 m | lateral_contour | 0.57 / 1.38 | 1.83 / 2.98 | 0.47 | DISABLE | 7.54 / 10.35 | 1.00 | DISABLE | 1.35 |
| fixed_26mm d 0.4-0.7 m | interior | 2.63 / 4.39 | 1.97 / 3.76 | 0.24 | ENABLE | 1.93 / 3.73 | 0.23 | ENABLE | 1.98 |
| fixed_26mm d 0.4-0.7 m | lateral_contour | 5.50 / 10.15 | 2.32 / 4.90 | 0.07 | ENABLE | 2.18 / 4.33 | 0.03 | ENABLE | 6.29 |
| fixed_26mm d 0.75-1.3 m | interior | 2.24 / 3.37 | 1.81 / 3.00 | 0.04 | ENABLE | 1.84 / 3.04 | 0.04 | ENABLE | n/a |
| fixed_26mm d 0.75-1.3 m | lateral_contour | 2.03 / 3.17 | 1.98 / 2.97 | 0.35 | NEUTRAL | 1.84 / 2.75 | 0.30 | NEUTRAL | n/a |
| fixed_26mm d <0.4 m | interior | 4.28 / 6.17 | 2.67 / 5.80 | 0.24 | DISABLE | 2.64 / 5.65 | 0.24 | DISABLE | 3.46 |
| fixed_26mm d <0.4 m | lateral_contour | 9.32 / 14.34 | 4.90 / 7.03 | 0.00 | ENABLE | 4.60 / 6.36 | 0.00 | ENABLE | 10.65 |
| fixed_26mm d >=1.3 m | interior | 2.55 / 4.77 | 2.49 / 4.67 | 0.06 | NEUTRAL | 2.51 / 4.69 | 0.06 | NEUTRAL | n/a |
| fixed_26mm d >=1.3 m | lateral_contour | 1.23 / 2.90 | 1.82 / 2.93 | 0.40 | DISABLE | 1.81 / 2.89 | 0.28 | DISABLE | n/a |
| fixed_77mm d 0.4-0.7 m | interior | 1.78 / 3.08 | 1.67 / 3.25 | 0.28 | DISABLE | 1.68 / 3.94 | 0.32 | DISABLE | 2.21 |
| fixed_77mm d 0.4-0.7 m | lateral_contour | 5.02 / 8.67 | 2.45 / 4.29 | 0.10 | ENABLE | 4.56 / 6.38 | 0.35 | DISABLE | 4.35 |
| fixed_77mm d 0.75-1.3 m | interior | 1.83 / 2.57 | 1.17 / 2.18 | 0.06 | ENABLE | 1.03 / 3.01 | 0.20 | DISABLE | 0.99 |
| fixed_77mm d 0.75-1.3 m | lateral_contour | 2.51 / 4.99 | 2.04 / 3.35 | 0.33 | DISABLE | 6.45 / 9.51 | 0.90 | DISABLE | 2.66 |
| fixed_77mm d >=1.3 m | interior | 1.54 / 2.57 | 1.08 / 2.70 | 0.00 | DISABLE | 0.97 / 2.31 | 0.12 | ENABLE | 1.53 |
| fixed_77mm d >=1.3 m | lateral_contour | 0.35 / 0.97 | 1.98 / 2.99 | 0.60 | DISABLE | 5.67 / 7.24 | 1.00 | DISABLE | 2.01 |
| focal f35 120 @1m | interior | 1.57 / 2.57 | 0.85 / 2.04 | 0.04 | ENABLE | 0.95 / 2.69 | 0.16 | DISABLE | 1.03 |
| focal f35 120 @1m | lateral_contour | 2.53 / 4.84 | 1.96 / 3.28 | 0.25 | DISABLE | 5.77 / 7.23 | 0.75 | DISABLE | 2.27 |
| focal f35 40-77 @1m | interior | 1.78 / 2.94 | 1.04 / 2.55 | 0.08 | ENABLE | 1.04 / 2.74 | 0.19 | ENABLE | 0.92 |
| focal f35 40-77 @1m | lateral_contour | 2.53 / 4.21 | 2.09 / 3.37 | 0.27 | DISABLE | 5.69 / 8.91 | 0.85 | DISABLE | 3.43 |
| focal f35 <=28 @1m | interior | 2.39 / 3.57 | 1.72 / 3.08 | 0.06 | ENABLE | 1.82 / 3.25 | 0.06 | ENABLE | 2.28 |
| focal f35 <=28 @1m | lateral_contour | 2.56 / 3.90 | 2.43 / 3.35 | 0.30 | NEUTRAL | 1.55 / 3.24 | 0.20 | ENABLE | 3.41 |
| frontal reference (0,0,0) | interior | 1.94 / 2.88 | 1.15 / 2.69 | 0.12 | ENABLE | 1.30 / 3.43 | 0.28 | DISABLE | 1.37 |
| frontal reference (0,0,0) | lateral_contour | 3.47 / 5.86 | 2.21 / 3.86 | 0.15 | DISABLE | 6.81 / 8.65 | 0.75 | DISABLE | 4.24 |
| lighting (all) | interior | 2.42 / 5.07 | 1.74 / 4.40 | 0.19 | ENABLE | 1.58 / 4.45 | 0.23 | ENABLE | 1.94 |
| lighting (all) | lateral_contour | 3.36 / 7.18 | 2.26 / 4.21 | 0.30 | ENABLE | 6.68 / 8.83 | 0.73 | DISABLE | 3.57 |
| pitch +25 | interior | 6.59 / 36.68 | 4.11 / 8.28 | 0.04 | ENABLE | 3.17 / 5.26 | 0.08 | ENABLE | 7.00 |
| pitch +25 | lateral_contour | 4.82 / 7.88 | 3.29 / 5.28 | 0.20 | DISABLE | 3.28 / 7.19 | 0.35 | DISABLE | 4.30 |
| pitch +5-15 | interior | 3.42 / 10.06 | 1.30 / 3.19 | 0.08 | ENABLE | 1.42 / 3.57 | 0.12 | ENABLE | 3.68 |
| pitch +5-15 | lateral_contour | 3.92 / 6.40 | 2.08 / 3.35 | 0.12 | ENABLE | 5.80 / 7.56 | 0.62 | DISABLE | 3.85 |
| pitch -25 | interior | 10.85 / 19.51 | 4.54 / 13.73 | 0.04 | ENABLE | 5.19 / 13.28 | 0.04 | ENABLE | 7.15 |
| pitch -25 | lateral_contour | 6.65 / 11.89 | 4.15 / 10.24 | 0.25 | ENABLE | 5.70 / 12.82 | 0.45 | DISABLE | 5.10 |
| pitch -5-15 | interior | 3.44 / 7.68 | 2.51 / 5.53 | 0.12 | ENABLE | 2.50 / 5.64 | 0.14 | ENABLE | 2.36 |
| pitch -5-15 | lateral_contour | 2.43 / 4.57 | 3.57 / 6.76 | 0.47 | DISABLE | 7.74 / 12.29 | 0.97 | DISABLE | 2.24 |
| roll |25| | interior | 3.68 / 5.78 | 2.73 / 4.46 | 0.22 | ENABLE | 2.68 / 4.39 | 0.30 | ENABLE | 3.22 |
| roll |25| | lateral_contour | 0.97 / 3.91 | 3.34 / 7.90 | 0.57 | DISABLE | 7.22 / 13.42 | 1.00 | DISABLE | 2.18 |
| roll |5-15| | interior | 2.26 / 3.74 | 1.57 / 3.09 | 0.15 | ENABLE | 1.31 / 3.38 | 0.23 | ENABLE | 1.73 |
| roll |5-15| | lateral_contour | 2.76 / 5.73 | 2.60 / 4.54 | 0.35 | NEUTRAL | 6.94 / 9.70 | 0.82 | DISABLE | 3.01 |
| scenario_mirror_selfie | interior | 4.99 / 14.45 | 2.72 / 5.61 | 0.03 | ENABLE | 2.74 / 5.62 | 0.02 | ENABLE | 8.52 |
| scenario_mirror_selfie | lateral_contour | 2.51 / 4.43 | 2.34 / 3.89 | 0.25 | NEUTRAL | 2.30 / 3.81 | 0.22 | NEUTRAL | 3.29 |
| scenario_portrait_tele | interior | 2.53 / 6.04 | 1.98 / 4.32 | 0.12 | ENABLE | 1.36 / 3.97 | 0.22 | ENABLE | 1.77 |
| scenario_portrait_tele | lateral_contour | 1.69 / 3.96 | 2.00 / 4.25 | 0.36 | DISABLE | 6.28 / 9.05 | 0.90 | DISABLE | 2.23 |
| scenario_rear_far | interior | 3.58 / 8.04 | 3.26 / 7.00 | 0.10 | DISABLE | 3.28 / 7.00 | 0.10 | DISABLE | n/a |
| scenario_rear_far | lateral_contour | 1.64 / 4.61 | 2.23 / 4.14 | 0.28 | DISABLE | 2.24 / 4.16 | 0.28 | DISABLE | n/a |
| scenario_selfie_armslength | interior | 5.14 / 11.62 | 1.89 / 3.94 | 0.08 | ENABLE | 1.98 / 3.92 | 0.08 | ENABLE | 5.26 |
| scenario_selfie_armslength | lateral_contour | 8.37 / 11.40 | 3.52 / 5.50 | 0.17 | ENABLE | 3.41 / 5.25 | 0.17 | ENABLE | 8.15 |
| scenario_webcam | interior | 7.39 / 23.27 | 3.04 / 6.99 | 0.04 | ENABLE | 2.73 / 6.50 | 0.06 | ENABLE | 8.33 |
| scenario_webcam | lateral_contour | 4.34 / 6.18 | 3.16 / 5.06 | 0.24 | ENABLE | 3.67 / 5.82 | 0.26 | DISABLE | 4.00 |
| yaw |25-35| | interior | 4.30 / 8.17 | 3.41 / 6.05 | 0.16 | ENABLE | 2.48 / 5.19 | 0.13 | ENABLE | 3.13 |
| yaw |25-35| | lateral_contour | 3.23 / 15.15 | 4.28 / 7.88 | 0.38 | DISABLE | 6.36 / 9.75 | 0.62 | DISABLE | 4.09 |
| yaw |45-55| | interior | 10.52 / 14.57 | 7.07 / 11.21 | 0.21 | ENABLE | 5.13 / 10.85 | 0.14 | ENABLE | 10.11 |
| yaw |45-55| | lateral_contour | 11.67 / 23.27 | 6.27 / 13.43 | 0.01 | ENABLE | 5.90 / 13.60 | 0.05 | ENABLE | 12.53 |
| yaw |5-15| | interior | 1.99 / 3.77 | 1.73 / 3.51 | 0.19 | DISABLE | 1.57 / 3.82 | 0.29 | DISABLE | 2.57 |
| yaw |5-15| | lateral_contour | 2.67 / 5.27 | 2.81 / 5.10 | 0.31 | NEUTRAL | 6.97 / 9.94 | 0.84 | DISABLE | 3.62 |

Per ratio, pose + distance + focal + scenario + crop conditions pooled (degradations and lighting excluded):

| ratio | n | raw med / p90 | EXIF med / p90 | worse>1pp | better>1pp | verdict | noEXIF med / p90 | verdict |
|---|---|---|---|---|---|---|---|---|
| face_width_height | 405 | 4.29 / 10.55 | 3.43 / 7.29 | 0.22 | 0.53 | ENABLE | 6.01 / 11.10 | DISABLE |
| nose_width_mouth_width | 405 | 2.40 / 7.76 | 1.50 / 4.21 | 0.12 | 0.52 | ENABLE | 1.51 / 3.96 | ENABLE |
| midface_lowerface | 405 | 3.61 / 18.51 | 2.16 / 7.05 | 0.09 | 0.64 | ENABLE | 2.32 / 5.91 | ENABLE |
| jaw_width_face_width | 405 | 1.39 / 4.02 | 1.73 / 4.02 | 0.27 | 0.16 | DISABLE | 2.70 / 4.35 | DISABLE |
| mouth_width_face_width | 405 | 4.63 / 11.55 | 2.17 / 4.38 | 0.17 | 0.70 | ENABLE | 4.19 / 8.62 | DISABLE |
| intercanthal_biocular | 405 | 3.60 / 7.51 | 2.87 / 7.17 | 0.06 | 0.15 | ENABLE | 2.70 / 6.85 | ENABLE |
| nose_length_face_height | 405 | 2.18 / 9.82 | 2.48 / 5.59 | 0.29 | 0.43 | DISABLE | 2.59 / 5.31 | DISABLE |
| chin_height_lowerface | 405 | 2.81 / 5.66 | 1.45 / 3.34 | 0.04 | 0.59 | ENABLE | 1.29 / 3.24 | ENABLE |
| biocular_face_width | 405 | 2.89 / 7.74 | 3.23 / 6.37 | 0.36 | 0.30 | DISABLE | 6.15 / 8.47 | DISABLE |

### Registry measurements (frontal, non-mm; pose/distance/focal experiments; raw = `compute_from_landmarks(..., 'image')`, norm = `(..., 'frontal')` on `landmarks_frontal`; GT = same formula on GT frontal 3D landmarks)

| measurement | error unit | eye-dependent (not validatable) | n | raw med / p90 | EXIF med / p90 | worse>1 | verdict EXIF | noEXIF med | verdict noEXIF |
|---|---|---|---|---|---|---|---|---|---|
| bitemporal_bizygomatic_ratio | % of GT | False | 280 | 0.63 / 2.55 | 1.59 / 3.39 | 0.48 | DISABLE | 2.75 | DISABLE |
| brow_slope_deg | absolute (deg) | False | 280 | 0.31 / 7.56 | 0.79 / 1.49 | 0.19 | DISABLE | 1.37 | DISABLE |
| eye_to_face_width_ratio | % of GT | False | 280 | 1.39 / 8.93 | 4.60 / 12.77 | 0.85 | DISABLE | 7.33 | DISABLE |
| eye_width_to_intercanthal_ratio | % of GT | False | 280 | 4.96 / 11.20 | 4.09 / 12.90 | 0.12 | DISABLE | 3.88 | DISABLE |
| forehead_width_ratio | % of GT | False | 280 | 1.00 / 3.05 | 3.47 / 6.50 | 0.79 | DISABLE | 5.31 | DISABLE |
| intercanthal_index | % of GT | False | 280 | 3.20 / 7.56 | 2.59 / 8.60 | 0.09 | DISABLE | 2.43 | DISABLE |
| jaw_contour_angle_frontal_deg | absolute (deg) | False | 280 | 1.55 / 54.49 | 4.03 / 51.59 | 0.49 | DISABLE | 5.83 | DISABLE |
| lower_face_proportion | % of GT | False | 280 | 0.76 / 7.01 | 1.37 / 3.78 | 0.26 | DISABLE | 1.57 | DISABLE |
| mouth_corner_height_difference | absolute (% of ex-ex) | False | 280 | 0.26 / 0.60 | 0.29 / 0.69 | 0.03 | DISABLE | 0.30 | DISABLE |
| mouth_region_asymmetry | absolute (% of ex-ex) | False | 280 | 0.36 / 1.43 | 0.33 / 1.55 | 0.00 | DISABLE | 0.32 | DISABLE |
| nasal_height_proportion | % of GT | False | 280 | 1.17 / 10.86 | 2.12 / 5.70 | 0.38 | DISABLE | 2.41 | DISABLE |
| nasal_index | % of GT | False | 280 | 3.11 / 16.77 | 2.83 / 7.43 | 0.35 | DISABLE | 2.96 | NEUTRAL |
| smile_width_ratio | % of GT | False | 280 | 2.23 / 5.55 | 1.60 / 8.37 | 0.20 | DISABLE | 1.70 | DISABLE |
| brows_region_asymmetry | absolute (% of ex-ex) | False | 280 | 0.33 / 2.42 | 0.42 / 0.93 | 0.00 | ENABLE | 0.42 | ENABLE |
| canthal_tilt_deg | absolute (deg) | False | 280 | 0.39 / 4.04 | 0.38 / 3.03 | 0.05 | ENABLE | 0.55 | ENABLE |
| cheeks_region_asymmetry | absolute (% of ex-ex) | False | 280 | 0.32 / 2.19 | 0.29 / 0.74 | 0.00 | ENABLE | 0.30 | ENABLE |
| chin_contour_angle_deg | absolute (deg) | False | 280 | 3.40 / 15.58 | 0.95 / 2.51 | 0.02 | ENABLE | 1.85 | ENABLE |
| chin_height_proportion | % of GT | False | 280 | 2.34 / 4.58 | 1.32 / 2.82 | 0.05 | ENABLE | 1.15 | ENABLE |
| chin_philtrum_ratio | % of GT | False | 280 | 7.52 / 16.40 | 3.91 / 9.94 | 0.07 | ENABLE | 3.37 | ENABLE |
| commissure_tilt_deg | absolute (deg) | False | 280 | 1.99 / 8.26 | 0.72 / 1.75 | 0.01 | ENABLE | 0.73 | ENABLE |
| cupids_bow_depth_ratio | % of GT | False | 280 | 15.60 / 40.69 | 8.11 / 19.65 | 0.21 | ENABLE | 9.43 | ENABLE |
| eye_height_difference | absolute (% of ex-ex) | False | 280 | 0.35 / 1.55 | 0.31 / 0.73 | 0.00 | ENABLE | 0.29 | ENABLE |
| eyes_region_asymmetry | absolute (% of ex-ex) | False | 280 | 0.19 / 1.42 | 0.21 / 0.62 | 0.00 | ENABLE | 0.21 | ENABLE |
| face_width_level | absolute (fraction) | False | 280 | 0.02 / 0.17 | 0.03 / 0.09 | 0.00 | ENABLE | 0.04 | DISABLE |
| facial_asymmetry_index | absolute (% of ex-ex) | False | 280 | 0.75 / 2.59 | 0.74 / 2.58 | 0.03 | ENABLE | 0.74 | ENABLE |
| facial_index | % of GT | False | 280 | 3.99 / 16.04 | 3.27 / 6.64 | 0.23 | ENABLE | 7.05 | DISABLE |
| gonion_vertical_position | absolute (fraction of lower face height) | False | 280 | 0.04 / 0.12 | 0.02 / 0.05 | 0.00 | ENABLE | 0.03 | ENABLE |
| hemiface_width_asymmetry | absolute (% (normalised difference)) | False | 280 | 3.09 / 6.19 | 2.64 / 5.92 | 0.03 | ENABLE | 2.69 | ENABLE |
| interbrow_distance_ratio | % of GT | False | 280 | 3.01 / 6.75 | 1.66 / 4.07 | 0.08 | ENABLE | 1.63 | ENABLE |
| lip_height_ratio | % of GT | False | 280 | 9.39 / 23.51 | 4.33 / 9.33 | 0.08 | ENABLE | 5.51 | ENABLE |
| lower_third_lip_chin_ratio | % of GT | False | 280 | 3.86 / 10.35 | 2.59 / 7.89 | 0.04 | ENABLE | 2.18 | ENABLE |
| nasal_tip_deviation | absolute (% of ex-ex) | False | 280 | 1.07 / 2.10 | 0.86 / 1.95 | 0.02 | ENABLE | 0.86 | ENABLE |
| nose_region_asymmetry | absolute (% of ex-ex) | False | 280 | 0.63 / 1.17 | 0.56 / 1.16 | 0.00 | ENABLE | 0.56 | ENABLE |
| nose_to_face_width_ratio | % of GT | False | 280 | 4.54 / 9.99 | 2.44 / 4.82 | 0.19 | ENABLE | 6.64 | DISABLE |
| philtrum_to_upper_vermilion_ratio | % of GT | False | 280 | 11.08 / 30.61 | 5.80 / 11.64 | 0.13 | ENABLE | 5.40 | ENABLE |
| thirds_mid_to_lower_ratio | % of GT | False | 280 | 2.70 / 15.77 | 1.78 / 6.38 | 0.08 | ENABLE | 2.11 | ENABLE |
| bigonial_bizygomatic_ratio | % of GT | False | 280 | 1.24 / 5.45 | 1.29 / 4.62 | 0.24 | NEUTRAL | 2.32 | DISABLE |
| chin_deviation | absolute (% of ex-ex) | False | 280 | 1.88 / 5.85 | 1.93 / 3.08 | 0.00 | NEUTRAL | 2.01 | NEUTRAL |
| chin_width_ratio | % of GT | False | 280 | 2.36 / 5.50 | 2.27 / 4.80 | 0.35 | NEUTRAL | 4.82 | DISABLE |
| jaw_region_asymmetry | absolute (% of ex-ex) | False | 280 | 2.22 / 14.56 | 2.23 / 14.59 | 0.06 | NEUTRAL | 2.29 | NEUTRAL |
| lip_fullness_ratio | % of GT | False | 280 | 2.80 / 21.84 | 2.62 / 7.83 | 0.21 | NEUTRAL | 2.47 | ENABLE |
| nasal_deviation_deg | absolute (deg) | False | 280 | 1.67 / 2.61 | 1.58 / 2.71 | 0.07 | NEUTRAL | 1.61 | DISABLE |
| nose_to_mouth_width_ratio | % of GT | False | 280 | 1.27 / 7.49 | 1.19 / 3.48 | 0.10 | NEUTRAL | 1.16 | NEUTRAL |
| nose_width_to_intercanthal_ratio | % of GT | False | 280 | 1.59 / 4.71 | 1.70 / 4.38 | 0.37 | NEUTRAL | 2.38 | DISABLE |
| brow_height_difference | absolute (% of ex-ex) | True | 280 | 0.33 / 0.98 | 0.74 / 1.30 | 0.00 | DISABLE | 0.71 | DISABLE |
| brow_thickness_ratio | % of GT | True | 280 | 2.31 / 31.58 | 4.19 / 9.98 | 0.66 | DISABLE | 5.48 | DISABLE |
| eye_aspect_ratio | % of GT | True | 280 | 39.87 / 628.85 | 41.83 / 430.76 | 0.44 | DISABLE | 42.20 | DISABLE |
| inferior_scleral_show_ratio | % of GT | True | 280 | 8.68 / 22.85 | 10.76 / 55.87 | 0.55 | DISABLE | 8.57 | DISABLE |
| brow_apex_position | absolute (fraction of eye width) | True | 280 | 0.04 / 0.41 | 0.01 / 0.04 | 0.00 | ENABLE | 0.01 | ENABLE |
| brow_to_lid_distance_ratio | % of GT | True | 280 | 3.83 / 14.75 | 1.48 / 9.82 | 0.06 | ENABLE | 2.42 | ENABLE |
| eme_angle_deg | absolute (deg) | True | 280 | 1.88 / 12.16 | 0.80 / 2.75 | 0.00 | ENABLE | 0.59 | ENABLE |
| eye_separation_ratio | % of GT | True | 280 | 3.49 / 10.04 | 2.41 / 7.03 | 0.23 | ENABLE | 5.54 | DISABLE |
| fwhr | % of GT | True | 280 | 7.28 / 17.76 | 0.81 / 3.32 | 0.01 | ENABLE | 5.98 | ENABLE |
| midface_ratio | % of GT | True | 280 | 4.91 / 24.89 | 2.07 / 5.95 | 0.01 | ENABLE | 1.50 | ENABLE |

NEUTRAL (EXIF): `bigonial_bizygomatic_ratio`, `chin_deviation`, `chin_width_ratio`, `jaw_region_asymmetry`, `lip_fullness_ratio`, `nasal_deviation_deg`, `nose_to_mouth_width_ratio`, `nose_width_to_intercanthal_ratio`. Eye-dependent measures that pass on the closed-eye scan (need real-photo validation): `brow_apex_position`, `brow_to_lid_distance_ratio`, `eme_angle_deg`, `eye_separation_ratio`, `fwhr`, `midface_ratio`.

## 6. Landmark uncertainty (TTA `landmark_sd`) calibration (held-out, clearly visible landmarks, per axis)

| region | n axis values | median |err| % IOD | median SD % IOD | coverage +-2 SD | Spearman(SD,|err|) | median |err|/SD | inflation k95 |
|---|---|---|---|---|---|---|---|
| ALL_CORE | 603232 | 0.70 | 0.38 | 0.54 | 0.27 | 1.80 | 3.61 |
| brows | 33038 | 0.72 | 0.49 | 0.66 | 0.27 | 1.43 | 2.39 |
| eyes_noncore | 48626 | 0.65 | 0.39 | 0.59 | 0.31 | 1.56 | 3.22 |
| face_oval | 21376 | 1.62 | 0.73 | 0.44 | 0.34 | 2.29 | 3.55 |
| face_oval_noncore | 12282 | 1.30 | 0.76 | 0.56 | 0.30 | 1.76 | 3.75 |
| iris_noncore | 17114 | 0.71 | 0.53 | 0.64 | 0.45 | 1.29 | 2.83 |
| lips | 47162 | 0.48 | 0.31 | 0.63 | 0.24 | 1.54 | 2.47 |
| lips_noncore | 8844 | 0.45 | 0.27 | 0.62 | 0.16 | 1.57 | 2.47 |
| nose | 34692 | 0.72 | 0.42 | 0.61 | 0.32 | 1.57 | 2.57 |
| nose_noncore | 2598 | 0.50 | 0.37 | 0.66 | 0.30 | 1.34 | 2.30 |
| other_mesh | 466964 | 0.71 | 0.37 | 0.53 | 0.24 | 1.87 | 3.84 |
| other_mesh_noncore | 23930 | 0.66 | 0.43 | 0.63 | 0.34 | 1.49 | 2.78 |
| family: degradation | 262028 | 0.71 | 0.39 | 0.55 | 0.27 | 1.76 | 3.71 |
| family: distance_focal | 92968 | 0.61 | 0.31 | 0.51 | 0.27 | 1.95 | 3.65 |
| family: lighting | 59776 | 0.65 | 0.35 | 0.53 | 0.28 | 1.85 | 3.31 |
| family: pose | 104302 | 0.78 | 0.43 | 0.54 | 0.32 | 1.80 | 3.55 |
| family: scenario | 84158 | 0.73 | 0.41 | 0.56 | 0.17 | 1.73 | 3.57 |

per-axis |error| vs per-axis TTA SD (K=8, ddof=1), clearly visible landmarks; error normalised by frontal-equivalent outer-canthal px; inflation_k95 = Q95(|e|/sd)/1.96: multiply the SD by k so that +-1.96 k SD covers 95 % of axis errors. Real faces (London neutral front, engine TTA vs manual template points, 2652 axis values): median |err|/SD 2.11, 2-SD coverage 0.48, k95 4.50 (includes manual annotation error).

## 7. Real faces: Face Research Lab London Set (CC BY 4.0)

### 7a. Landmark accuracy vs manual 189-point templates (neutral front, 102 faces)

Mapping (template index -> MediaPipe index; identified on labelled zoom crops, SUBJECT's sides): pupil_r: 0 -> 468; pupil_l: 1 -> 473; exocanthion_r: 18 -> 33; endocanthion_r: 22 -> 133; endocanthion_l: 23 -> 362; exocanthion_l: 27 -> 263; cheilion_r: 87 -> 61; cheilion_l: 93 -> 291; labrale_superius: 90 -> 0; labrale_inferius: 106 -> 17; stomion: [96, 101] -> [13, 14]; subnasale: 55 -> 2; menton: 129 -> 152.

- pupil: template 0/1 = pupil centre (singleton points); MediaPipe 468/473 = iris centre
- canthi: template eye-contour loops 2-9/10-17 are IRIS contours; eyelid corners are 18 (subject-right outer), 22 (right inner), 23 (left inner), 27 (left outer); lids 19-21/28-30, 24-26/31-33
- mouth: 87/93 mouth corners; 90 upper-lip top midline; 106 lower-lip bottom midline; 96/101 = midline of the upper/lower inner lip lines (coincide for closed mouths)
- subnasale: 55 = common end point of the nostril/columella polylines (moderate ambiguity vs MediaPipe 2)
- menton: 129 = lowest point of the chin outline (moderate ambiguity: outline point vs MediaPipe 152)
- iris: horizontal iris diameter: template |4-8| (subject-right), |12-16| (left); MediaPipe |469-471|, |474-476|
- not_mapped: brows, nasal alae, jaw/cheek outline, ears and hairline have no 1:1 MediaPipe counterpart and are not used for accuracy

Errors in % of the manual inter-pupillary distance (median IPD 201 px; 1 % ~ 0.63 mm at IPD 63 mm). Bias = median signed (MediaPipe - manual); +x = image right, +y = down.

| point | MP single-pass median / p90 | MP bias x / y | engine TTA median / p90 | engine bias x / y |
|---|---|---|---|---|
| pupil_r | 1.52 / 2.35 | +0.49 / +1.32 | 1.33 / 1.99 | +0.01 / +1.22 |
| pupil_l | 1.73 / 2.58 | +0.91 / +1.22 | 1.31 / 1.94 | +0.38 / +1.15 |
| exocanthion_r | 1.76 / 3.19 | +0.41 / +0.70 | 1.52 / 3.03 | +0.09 / +0.58 |
| endocanthion_r | 1.77 / 3.40 | +1.46 / +0.53 | 1.56 / 2.88 | +1.10 / +0.44 |
| endocanthion_l | 1.33 / 2.56 | -0.72 / +0.57 | 1.24 / 2.76 | -0.97 / +0.24 |
| exocanthion_l | 1.49 / 2.97 | +0.37 / +0.25 | 1.43 / 3.15 | +0.10 / +0.22 |
| cheilion_r | 1.64 / 3.27 | +0.67 / +0.00 | 1.62 / 3.06 | +0.58 / -0.20 |
| cheilion_l | 1.41 / 2.90 | +0.07 / +0.49 | 1.31 / 2.40 | -0.16 / -0.00 |
| labrale_superius | 1.35 / 2.71 | +0.36 / +0.32 | 1.30 / 2.39 | -0.03 / +0.15 |
| labrale_inferius | 1.81 / 3.16 | -0.64 / -0.25 | 1.64 / 3.04 | -0.65 / -0.55 |
| stomion | 1.13 / 2.32 | -0.01 / +0.41 | 0.94 / 2.01 | -0.18 / +0.18 |
| subnasale | 2.83 / 4.82 | +0.22 / +2.45 | 2.77 / 4.54 | -0.14 / +2.32 |
| menton | 3.26 / 6.82 | -1.52 / -1.36 | 3.77 / 7.79 | -1.56 / -2.74 |

Detection: MediaPipe 1.00, engine 1.00.

### 7b/c. Same-person consistency across poses and expression (engine, no EXIF)

| folder | detection rate | engine yaw median | view classes |
|---|---|---|---|
| neutral_front | 1.00 | -0.1 | {'frontal': 90, 'near_frontal': 12} |
| neutral_left_3quarter | 1.00 | -30.8 | {'oblique': 102} |
| neutral_right_3quarter | 1.00 | 31.7 | {'oblique': 102} |
| neutral_left_profile | 0.43 | -43.6 | {'frontal': 6, 'profile': 14, 'oblique': 18, 'near_frontal': 6} |
| neutral_right_profile | 0.63 | 11.4 | {'near_frontal': 24, 'oblique': 16, 'profile': 13, 'frontal': 11} |
| smiling_front | 1.00 | -0.3 | {'frontal': 91, 'near_frontal': 11} |
| smiling_left_3quarter | 1.00 | -29.4 | {'oblique': 102} |
| smiling_right_3quarter | 1.00 | 30.6 | {'oblique': 102} |
| smiling_left_profile | 0.27 | -29.9 | {'near_frontal': 6, 'oblique': 12, 'frontal': 4, 'profile': 6} |
| smiling_right_profile | 0.52 | 12.7 | {'profile': 14, 'frontal': 14, 'near_frontal': 11, 'oblique': 14} |

Median |difference| between a subject's measurements in two photos (ratios: % of the front value; absolute-unit measures: their unit). Between-SD = SD across the 102 subjects (neutral front, normalised) in the same unit. Smile/SD = smile drift (normalised) / between-subject SD.

| measurement | unit | between-SD | smile drift raw / norm | smile/SD | left 3/4 vs front raw / norm | right 3/4 vs front raw / norm |
|---|---|---|---|---|---|---|
| ratio:face_width_height | % | 2.52 | 1.02 / 1.25 | 0.49 | 17.95 / 3.83 | 19.10 / 4.46 |
| ratio:nose_width_mouth_width | % | 5.05 | 5.82 / 5.75 | 1.14 | 8.56 / 4.78 | 8.34 / 4.39 |
| ratio:midface_lowerface | % | 5.82 | 3.24 / 3.46 | 0.60 | 2.51 / 1.76 | 2.51 / 2.01 |
| ratio:jaw_width_face_width | % | 2.57 | 0.53 / 0.63 | 0.25 | 1.20 / 1.82 | 1.21 / 1.78 |
| ratio:mouth_width_face_width | % | 5.28 | 13.87 / 12.67 | 2.40 | 5.01 / 3.35 | 4.82 / 2.90 |
| ratio:intercanthal_biocular | % | 4.62 | 1.77 / 1.67 | 0.36 | 3.41 / 6.92 | 3.88 / 7.16 |
| ratio:nose_length_face_height | % | 2.86 | 1.57 / 1.79 | 0.63 | 2.61 / 1.44 | 2.94 / 1.62 |
| ratio:chin_height_lowerface | % | 7.86 | 5.36 / 4.75 | 0.60 | 2.10 / 2.31 | 2.56 / 2.19 |
| ratio:biocular_face_width | % | 3.54 | 0.61 / 0.84 | 0.24 | 5.05 / 2.24 | 5.00 / 2.31 |
| reg:bigonial_bizygomatic_ratio | % | 2.75 | 0.55 / 0.65 | 0.24 | 1.38 / 1.75 | 1.61 / 1.44 |
| reg:bitemporal_bizygomatic_ratio | % | 1.81 | 0.45 / 0.63 | 0.35 | 1.07 / 2.45 | 1.07 / 2.65 |
| reg:brow_apex_position | fraction of eye width | 0.07 | 0.02 / 0.01 | 0.22 | 0.12 / 0.06 | 0.13 / 0.06 |
| reg:brow_height_difference | % of ex-ex | 0.89 | 0.20 / 0.27 | 0.30 | 3.14 / 0.76 | 3.01 / 0.78 |
| reg:brow_slope_deg | deg | 1.71 | 1.04 / 0.41 | 0.24 | 6.10 / 0.84 | 6.58 / 0.97 |
| reg:brow_thickness_ratio | % | 5.65 | 2.60 / 2.19 | 0.39 | 35.10 / 3.64 | 37.87 / 4.32 |
| reg:brow_to_lid_distance_ratio | % | 19.50 | 4.90 / 4.53 | 0.23 | 25.97 / 5.98 | 26.11 / 6.58 |
| reg:brows_region_asymmetry | % of ex-ex | 0.30 | 0.13 / 0.12 | 0.40 | 2.24 / 0.70 | 2.33 / 0.66 |
| reg:canthal_tilt_deg | deg | 1.55 | 0.59 / 0.37 | 0.24 | 1.15 / 0.66 | 0.98 / 0.70 |
| reg:cheeks_region_asymmetry | % of ex-ex | 0.10 | 0.08 / 0.05 | 0.57 | 2.39 / 1.11 | 2.38 / 1.16 |
| reg:chin_contour_angle_deg | deg | 3.13 | 2.60 / 1.28 | 0.41 | 13.16 / 1.78 | 14.31 / 2.09 |
| reg:chin_deviation | % of ex-ex | 0.76 | 0.30 / 0.24 | 0.32 | 3.95 / 2.39 | 3.94 / 2.27 |
| reg:chin_height_proportion | % | 5.63 | 4.18 / 3.78 | 0.67 | 1.91 / 1.78 | 1.72 / 1.67 |
| reg:chin_philtrum_ratio | % | 11.47 | 9.07 / 9.97 | 0.87 | 4.98 / 5.28 | 6.12 / 4.81 |
| reg:chin_width_ratio | % | 2.89 | 0.93 / 1.04 | 0.36 | 4.66 / 1.72 | 4.55 / 1.96 |
| reg:commissure_tilt_deg | deg | 2.59 | 8.34 / 8.07 | 3.12 | 3.71 / 1.25 | 3.68 / 1.54 |
| reg:cupids_bow_depth_ratio | % | 24.81 | 18.71 / 17.88 | 0.72 | 21.27 / 22.22 | 21.33 / 24.13 |
| reg:eme_angle_deg | deg | 2.47 | 0.78 / 1.02 | 0.41 | 12.88 / 2.27 | 13.50 / 2.44 |
| reg:eye_aspect_ratio | % | 9.55 | 8.66 / 8.54 | 0.89 | 34.93 / 6.83 | 35.45 / 5.85 |
| reg:eye_height_difference | % of ex-ex | 0.40 | 0.21 / 0.18 | 0.45 | 1.28 / 1.05 | 1.27 / 1.18 |
| reg:eye_separation_ratio | % | 3.96 | 0.55 / 0.73 | 0.18 | 6.75 / 2.13 | 7.09 / 2.29 |
| reg:eye_to_face_width_ratio | % | 4.42 | 1.57 / 1.80 | 0.41 | 6.85 / 3.83 | 6.79 / 3.71 |
| reg:eye_width_to_intercanthal_ratio | % | 7.09 | 2.68 / 2.55 | 0.36 | 5.28 / 10.46 | 6.54 / 10.77 |
| reg:eyes_region_asymmetry | % of ex-ex | 0.23 | 0.10 / 0.10 | 0.43 | 0.98 / 0.48 | 1.10 / 0.54 |
| reg:face_width_level | fraction | 0.15 | 0.02 / 0.02 | 0.11 | 0.03 / 0.03 | 0.02 / 0.03 |
| reg:facial_asymmetry_index | % of ex-ex | 0.14 | 0.09 / 0.09 | 0.61 | 2.19 / 1.40 | 2.23 / 1.38 |
| reg:facial_index | % | 3.24 | 1.14 / 1.37 | 0.42 | 22.49 / 4.90 | 24.48 / 5.35 |
| reg:forehead_width_ratio | % | 2.40 | 0.75 / 0.90 | 0.37 | 2.01 / 2.56 | 1.80 / 2.53 |
| reg:fwhr | % | 3.67 | 2.18 / 3.96 | 1.08 | 17.91 / 4.32 | 18.99 / 4.32 |
| reg:gonion_vertical_position | fraction of lower face height | 0.05 | 0.05 / 0.06 | 1.30 | 0.02 / 0.02 | 0.02 / 0.02 |
| reg:hemiface_width_asymmetry | % (normalised difference) | 0.53 | 0.29 / 0.21 | 0.40 | 4.82 / 5.73 | 4.61 / 6.05 |
| reg:inferior_scleral_show_ratio | % | 1034.49 | 165.53 / 174.78 | 0.17 | 108.43 / 86.40 | 112.29 / 83.84 |
| reg:interbrow_distance_ratio | % | 4.82 | 1.97 / 1.93 | 0.40 | 6.53 / 8.21 | 7.14 / 8.80 |
| reg:intercanthal_index | % | 4.62 | 1.77 / 1.67 | 0.36 | 3.41 / 6.92 | 3.88 / 7.16 |
| reg:jaw_contour_angle_frontal_deg | deg | 3.04 | 1.01 / 0.90 | 0.29 | 7.05 / 1.82 | 6.61 / 1.91 |
| reg:jaw_region_asymmetry | % of ex-ex | 0.27 | 0.13 / 0.16 | 0.57 | 4.73 / 3.50 | 4.61 / 3.39 |
| reg:lip_fullness_ratio | % | 20.99 | 11.43 / 11.33 | 0.54 | 33.85 / 6.14 | 34.34 / 6.41 |
| reg:lip_height_ratio | % | 8.61 | 5.92 / 4.13 | 0.48 | 5.21 / 5.31 | 4.44 / 5.53 |
| reg:lower_face_proportion | % | 2.22 | 1.45 / 1.36 | 0.61 | 1.13 / 1.01 | 1.02 / 1.01 |
| reg:lower_third_lip_chin_ratio | % | 8.86 | 6.13 / 5.65 | 0.64 | 4.92 / 4.58 | 5.12 / 4.67 |
| reg:midface_ratio | % | 6.22 | 2.72 / 3.72 | 0.60 | 23.95 / 4.27 | 24.29 / 4.55 |
| reg:mouth_corner_height_difference | % of ex-ex | 1.02 | 0.58 / 0.57 | 0.56 | 0.90 / 2.72 | 0.90 / 2.86 |
| reg:mouth_region_asymmetry | % of ex-ex | 0.22 | 0.17 / 0.18 | 0.81 | 0.91 / 1.44 | 1.03 / 1.55 |
| reg:nasal_deviation_deg | deg | 0.54 | 0.38 / 0.23 | 0.42 | 1.40 / 0.85 | 1.55 / 0.85 |
| reg:nasal_height_proportion | % | 3.18 | 2.09 / 1.95 | 0.61 | 1.54 / 1.43 | 1.43 / 1.41 |
| reg:nasal_index | % | 7.18 | 7.87 / 7.70 | 1.07 | 17.09 / 3.52 | 17.78 / 3.74 |
| reg:nasal_tip_deviation | % of ex-ex | 0.22 | 0.27 / 0.12 | 0.54 | 1.30 / 0.66 | 1.25 / 0.74 |
| reg:nose_region_asymmetry | % of ex-ex | 0.09 | 0.13 / 0.07 | 0.79 | 1.10 / 0.49 | 1.00 / 0.54 |
| reg:nose_to_face_width_ratio | % | 5.56 | 6.63 / 5.95 | 1.07 | 3.65 / 6.08 | 3.26 / 6.40 |
| reg:nose_to_mouth_width_ratio | % | 4.49 | 6.40 / 6.32 | 1.41 | 8.34 / 4.15 | 8.03 / 3.85 |
| reg:nose_width_to_intercanthal_ratio | % | 6.53 | 5.37 / 4.96 | 0.76 | 5.14 / 4.51 | 5.33 / 4.68 |
| reg:philtrum_to_upper_vermilion_ratio | % | 34.46 | 18.36 / 20.46 | 0.59 | 7.57 / 8.19 | 6.87 / 9.67 |
| reg:smile_width_ratio | % | 5.82 | 14.49 / 14.33 | 2.46 | 2.27 / 2.41 | 2.81 / 2.49 |
| reg:thirds_mid_to_lower_ratio | % | 5.82 | 3.23 / 3.47 | 0.60 | 2.64 / 1.79 | 2.25 / 2.02 |

3/4-vs-front consistency improved by normalisation on both sides for 43/63 measurements and worsened on both sides for 16: `ratio:jaw_width_face_width`, `ratio:intercanthal_biocular`, `reg:bitemporal_bizygomatic_ratio`, `reg:cupids_bow_depth_ratio`, `reg:eye_width_to_intercanthal_ratio`, `reg:face_width_level`, `reg:forehead_width_ratio`, `reg:gonion_vertical_position`, `reg:hemiface_width_asymmetry`, `reg:interbrow_distance_ratio`, `reg:intercanthal_index`, `reg:lip_height_ratio`, `reg:mouth_corner_height_difference`, `reg:mouth_region_asymmetry`, `reg:nose_to_face_width_ratio`, `reg:philtrum_to_upper_vermilion_ratio`. Expression-sensitive (smile drift >= 1 between-subject SD): `ratio:nose_width_mouth_width`, `ratio:mouth_width_face_width`, `reg:commissure_tilt_deg`, `reg:fwhr`, `reg:gonion_vertical_position`, `reg:nasal_index`, `reg:nose_to_face_width_ratio`, `reg:nose_to_mouth_width_ratio`, `reg:smile_width_ratio`. The London 3/4 views have no ground-truth yaw; held-out data show the engine under-estimates yaw at >= 45 deg, so the nominal 3/4 views may be more oblique than the engine's ~31 deg.

### 7d. Iris scale

| quantity (London neutral front, 102 faces) | n | median | mean | SD |
|---|---|---|---|---|
| MediaPipe iris diameter / manual iris diameter (same eye) | 204 | 1.062 | 1.058 | 0.047 |
| engine (TTA) iris diameter / manual iris diameter | 204 | 1.057 | 1.055 | 0.044 |
| manual: iris / manual IPD | 102 | 0.190 | 0.190 | 0.011 |
| manual: implied HVID mm (IPD = 63 mm) | 102 | 11.963 | 11.965 | 0.671 |
| manual: implied HVID mm (en-en, Farkas NA White sex-specific), all | 102 | 11.390 | 11.383 | 1.056 |
| manual: implied HVID mm (en-en), white subjects | 69 | 11.682 | 11.672 | 0.898 |
| MediaPipe: implied HVID mm (MP iris-centre distance = 63 mm) | 102 | 12.575 | 12.581 | 0.454 |
| MediaPipe: implied HVID mm (en-en), white subjects | 69 | 12.712 | 12.779 | 0.721 |
| MediaPipe: implied HVID mm (fissure-centre spacing = 63 mm, engine convention) | 102 | 13.248 | 13.232 | 0.463 |

Also: MediaPipe fissure-centre spacing / MediaPipe iris-centre distance = 0.948 (median); MediaPipe iris-centre distance / manual pupil distance = 1.004.

Norms: hvid_mm: 11.71 +- 0.42 (Rufer et al. 2005, Cornea 24:259, doi:10.1097/01.ico.0000148312.01805.53; M 11.77, F 11.64); 11.80 (Hashemi et al. 2015, J Curr Ophthalmol 27:21, doi:10.1016/j.joco.2015.09.001); ipd_mm: adult mean ~63 mm, most adults 50-75 mm (Dodgson 2004, Proc SPIE 5291:36, doi:10.1117/12.529999; abstract); en_en_mm: North American White M 32.9, F 31.6 (Farkas et al. 2005 J Craniofac Surg 16:615, via Staka et al. 2017 Tables 6-7; research/anatomy/norms/farkas2005_via_staka2017.csv).

**Conclusion.** Manually annotated irises on real faces imply HVID 11.96 mm (IPD route) / 11.68 mm (en-en route, white subjects), consistent with the 11.7-11.8 mm population HVID, whereas MediaPipe's iris is 6.2 % larger than the manual iris in the same eyes. The core team's ~13.2 mm decomposes into this iris-size bias (x1.062) and the assumption that the fissure-centre spacing equals 63 mm (MediaPipe's fissure-centre spacing is 0.948 x its iris-centre distance, which matches the manual pupil distance to 1.004; i.e. ~59.7 mm for a 63 mm IPD): 1.062 / 0.948 = 1.120. **A scale correction is needed**: divide MediaPipe horizontal iris diameters by ~1.06 (equivalently use an effective HVID of ~12.4 mm for MediaPipe irises), and do not equate the canonical model's 63 mm fissure-centre spacing with IPD. Caveats: single manual annotation per face (annotation error unknown), studio photos at unknown distance (slight convergence), population norms not matched to this sample's ethnicity mix except where stated.

## 8. Failures and open issues (factual)

1. Iris gate false positives on closed eyes: 21 held-out items: light_hardness__id04__presethard_side, light_hardness__id05__presethard_side, light_hardness__id06__presethard_side, light_hardness__id07__presethard_side, light_hardness__id08__presethard_side, noise_exposure_colour__id04__selfie-low_light_strong, noise_exposure_colour__id08__frontal-low_light_strong, noise_exposure_colour__id08__selfie-low_light_strong, occlusion__id04__frontal-glasses_tinted, occlusion__id04__yaw25-glasses_tinted, occlusion__id05__frontal-glasses_tinted, occlusion__id05__yaw25-glasses_tinted, occlusion__id06__frontal-crop_right_0.6, occlusion__id06__frontal-glasses_tinted, occlusion__id06__yaw25-glasses_tinted, occlusion__id07__frontal-crop_right_0.6, occlusion__id07__frontal-glasses_tinted, occlusion__id07__yaw25-glasses_tinted, occlusion__id08__frontal-glasses_tinted, occlusion__id08__yaw25-crop_right_0.6, occlusion__id08__yaw25-glasses_tinted.
2. Profile false positives (London): 189/408 profile images return a face; 82 are classified frontal/near_frontal.
3. Yaw under-estimation beyond 40 deg (up to ~10.5 deg at 55 deg) with over-confident pose SD.
4. Distance bias with EXIF +9.3 % (median); without EXIF -38.5 %.
5. Stale-EXIF crops are not detected (crop-equivalence).
6. TTA landmark SD is ~3.6x too small and only weakly related to the actual error.
7. Normalisation without EXIF over-corrects face-oval widths at mid/far range; normalisation worsens 3/4-vs-front consistency for inter-canthal measures on real faces (table 7b).
8. Partial side crop (60 % of face width) is still not detected (occlusion crop_right/left).

## 9. Caveats

- Synthetic GT is MediaPipe-semantic on one scan family (closed eyes, neutral, one texture); eye/iris/expression results come only from the London set (no metric GT there). Held-out identities are deformations of the dev scan.
- 'EXIF' runs inject the exact focal; real EXIF has rounding/definition error (~3 %) and stale-crop cases.
- Distances are compared with the camera-to-landmark-4 (pronasale) distance of the GT mesh.
- The decision rule is applied per condition group; small groups (n pairs 50-150) have limited power.
