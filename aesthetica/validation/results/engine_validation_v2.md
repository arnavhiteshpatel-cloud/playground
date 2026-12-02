# Engine validation v2 (Team 16, independent)

Analysis 2026-12-02 06:06. Engine = current `engine/aesthetica` (full `pipeline.analyze` with `reconstruct=False`, TTA 8; component-level calls for pose/distance/landmark SD). Scripts: `validation/scripts/v2_*.py`; raw outputs in `validation/out/v2/` (real-face images, warps and degraded copies stay there).

**Independence caveat.** The core team set several calibration constants from statistics in the v1 report, which were computed on the v1 held-out split (landmark-SD inflation per region, pose-SD inflation by yaw band, iris factor 1.06 from London neutral fronts, the 35 deg exclusion band). Re-testing those claims on the same items is circular, so v2 adds a FRESH held-out set (`heldout_v2`: 200 new random views of id04-id08, generated after the engine changes; `validation/experiments/fresh_v2.yaml`). Calibration verdicts below use `heldout_v2`; v1 items are shown for comparison. Because of a heavily loaded shared machine (one pipeline worker was OOM-killed), the pipeline-level runs cover the subsets stated in each section (job order was shuffled, so partial sets are unbiased samples).

## 0. Verdict updates

### ENABLE
- Calibrated landmark SD: fresh 2-SD coverage 0.976 (raw TTA 0.590). Regions still under 95 % on fresh data (extra factor needed): brows x1.15, face_oval x1.05, face_oval_noncore x1.24. Bulk is conservative (median |err|/SD 0.36 vs 0.67 for a calibrated Gaussian).
- Numeric distance only with trusted EXIF: fresh median error 1.0 %, |err| p90 4.9 %, interval coverage 1.00; without EXIF numeric distance withheld in 100 % of items.
- Stale-EXIF detection: 100 % of crop-with-stale-EXIF items flagged, distance bounds cover 1.00 (v1: 0/5).
- Eye-open gate: iris scale used on closed-eye renders: heldout {'noexif': 0, 'exif': 0}, heldout_v2 {'noexif': 0, 'exif': 0} (v1: 21).
- Oblique-band exclusion: fresh true |yaw| 35-53 deg: 51/53 excluded; 0-30 deg: 0/124 excluded.
- Profile routing (London): 0/134 profile images yield frontal-landmark measurements; profile module used on 134; no score given on any 3/4 or profile image (0 scores).
- Measurement ci95 (heldout_v2/exif): coverage 0.969 over 706 values (median |err| 1.94).
- Measurement ci95 (heldout_v2/noexif): coverage 0.962 over 878 values (median |err| 2.37).
- Score withholding for non-frontal views (all London 3/4 and profile photos withheld) and smile consistency: smiling vs neutral front median |diff| 0.30 (p90 0.70), inside the neutral interval 100 %, same most-likely tier 67 % (n=27).
- Retake guidance: top measured adjustment targeted the introduced error in camera_low 100 %, pitch_down20 100 %, side_light 100 %, too_close 100 %, yaw30 100 %; median error before -> after: camera_low 2.29->1.10, pitch_down20 2.07->0.99, side_light 1.88->0.50, too_close 2.20->0.86, yaw30 1.93->1.02.
- Fusion (moderate): fused median |err| 1.30 vs median single 1.66 / best single 0.54; fused ci95 coverage 0.94.

### LIMIT
- Pose SD still under-covers on fresh data (EXIF): pitch at 0-15 deg (cov 0.90, bias -1.5); roll at 30-35 deg (cov 0.85, bias +0.9); pitch at 35-53 deg (cov 0.89, bias -0.1); roll at 35-53 deg (cov 0.74, bias -0.0); pitch at >53 deg (cov 0.75, bias +1.2); roll at >53 deg (cov 0.50, bias -4.7).
- Distance bounds without EXIF: fresh coverage 0.92, median hi/lo 8.6 (qualitative only).
- Measurements with ci95 coverage < 0.85 (n >= 15): chin_contour_angle_deg [heldout/noexif] 0.79, facial_index [heldout/noexif] 0.75, gonion_vertical_position [heldout_v2/noexif] 0.75, gonion_vertical_position [heldout/noexif] 0.64, hemiface_width_asymmetry [heldout_v2/exif] 0.77, jaw_contour_angle_frontal_deg [heldout/noexif] 0.82, jaw_region_asymmetry [heldout/noexif] 0.46, lip_height_ratio [heldout/noexif] 0.74, nose_region_asymmetry [heldout/noexif] 0.79.
- Attenuated but stable (gain 0.45-0.85; flag 'attenuated', widen interpretation or divide deviations by the gain): ratio:chin_height_lowerface, ratio:face_width_height, ratio:intercanthal_biocular, ratio:midface_lowerface, ratio:mouth_width_face_width, reg:chin_contour_angle_deg, reg:chin_philtrum_ratio, reg:chin_width_ratio, reg:eye_aspect_ratio, reg:eye_width_to_intercanthal_ratio, reg:facial_index, reg:fwhr, reg:interbrow_distance_ratio, reg:intercanthal_index, reg:lip_fullness_ratio, reg:lower_third_lip_chin_ratio, reg:thirds_mid_to_lower_ratio.
- Score under degraded copies of the same photo: never withheld, interval width ratio 1.00-1.05 (i.e. intervals do not widen), score shifts up to 1.5 points (all inside the original interval); most-likely tier unchanged in blur_s2 62 %, blur_s5 56 %, dark_noisy 36 %, jpeg_q15 67 %, jpeg_q8 38 %, res_x0.25 100 %, res_x0.4 89 %, side_light 78 %, wb_3500 73 %. The system does not become less certain on worse evidence; it relies on an already wide interval.
- Profile module on oblique (true |yaw| > 53 deg, not true profile) renders: 15 values, ci95 coverage 0.40 (EXIF, n=10), median |err| 14.19 %: restrict the profile module to near-true profiles or widen its intervals with the estimated yaw offset.
- Guidance ordering: in 12/25 loops the literal top item was a generic setup request (['view_frontal', 'view_profile']) ranked above the adjustment that fixes the dominant error; show measured adjustments for the current photo first.
- Reliability labels vs accuracy: in 5 loops (['too_close']) the number of high/moderate-reliability measurements fell after following the guidance although the median error fell (e.g. moving from 0.28 m to 1.5 m with 52 mm): reliability labels are not tracking accuracy there.
- Fusion (mixed_quality): fused median |err| 1.58 vs median single 1.94 / best single 0.88; fused ci95 coverage 0.85.

### DISABLE
- Interpreting small differences in strongly attenuated measures (gain < 0.45: real differences mostly invisible to the landmarks): ratio:jaw_width_face_width, ratio:nose_length_face_height, ratio:nose_width_mouth_width, reg:bigonial_bizygomatic_ratio, reg:bitemporal_bizygomatic_ratio, reg:chin_height_proportion, reg:forehead_width_ratio, reg:jaw_contour_angle_frontal_deg, reg:lower_face_proportion, reg:nasal_height_proportion, reg:nasal_index, reg:nose_to_face_width_ratio, reg:nose_to_mouth_width_ratio, reg:nose_width_to_intercanthal_ratio - flag 'attenuated', do not grade.
- Absolute mm measurements (D-013 stays): see section 2.

## 1. v1 acceptance checks on the current engine

### 1.1 Pose, distance, landmark SD - FRESH heldout_v2 (198 localized items)

| true |yaw| band | variant | n | yaw MAE / bias / cov95 | pitch MAE / bias / cov95 | roll MAE / bias / cov95 |
|---|---|---|---|---|---|
| 0-15 | noexif | 59 | 1.37 / +0.00 / 0.98 | 2.50 / -1.76 / 0.83 | 0.50 / +0.13 / 1.00 |
| 15-30 | noexif | 65 | 2.83 / -0.12 / 0.92 | 2.77 / -2.93 / 0.92 | 1.00 / -0.08 / 0.94 |
| 30-35 | noexif | 13 | 4.09 / -3.30 / 1.00 | 2.66 / -2.14 / 1.00 | 2.42 / +0.77 / 0.85 |
| 35-53 | noexif | 53 | 7.83 / +0.56 / 0.94 | 3.02 / -0.25 / 0.87 | 4.86 / +0.02 / 0.75 |
| >53 | noexif | 8 | 10.69 / +10.05 / 0.88 | 3.62 / +1.45 / 0.75 | 9.71 / -4.42 / 0.50 |
| 0-15 | exif | 59 | 1.11 / -0.05 / 1.00 | 2.07 / -1.51 / 0.90 | 0.48 / +0.13 / 0.98 |
| 15-30 | exif | 65 | 1.81 / +0.03 / 0.94 | 2.39 / -2.45 / 0.97 | 0.96 / -0.10 / 0.94 |
| 30-35 | exif | 13 | 2.30 / -1.00 / 1.00 | 2.13 / -1.51 / 1.00 | 2.36 / +0.89 / 0.85 |
| 35-53 | exif | 53 | 5.57 / +0.50 / 0.96 | 2.49 / -0.06 / 0.89 | 4.48 / -0.00 / 0.74 |
| >53 | exif | 8 | 9.40 / +8.81 / 1.00 | 3.02 / +1.19 / 0.75 | 9.09 / -4.66 / 0.50 |

Frontal-measurement exclusion and view class by TRUE |yaw| band (EXIF variant):

| band | n | frontal excluded | yaw flagged lower bound | view classes |
|---|---|---|---|---|
| 0-15 | 59 | 0 | 0 | {'near_frontal': 30, 'frontal': 18, 'oblique': 11} |
| 15-30 | 65 | 0 | 0 | {'near_frontal': 10, 'oblique': 55} |
| 30-35 | 13 | 2 | 2 | {'oblique': 13} |
| 35-53 | 53 | 51 | 51 | {'oblique': 53} |
| >53 | 8 | 8 | 8 | {'oblique': 7, 'profile': 1} |

Distance (camera to pronasale):

| variant | n | numeric reported | median err % | |err| p90 % | bounds coverage | bounds hi/lo (median) | flagged untrusted EXIF | f35 interval coverage |
|---|---|---|---|---|---|---|---|---|
| noexif | 198 | 0 % | n/a | n/a | 0.92 | 8.56 | 0 % | 1.00 |
| exif | 198 | 100 % | 1.0 | 4.9 | 1.00 | 1.30 | 0 % | 1.00 |

Iris scale used on these closed-eye renders: noexif 0, exif 0 items (v1: 21 false passes). `validated_envelope.inside` fraction: noexif 0.00, exif 0.69.

Landmark SD (calibrated `landmark_sd`; per axis, clearly visible landmarks):

| region | n | coverage +-2 SD (calibrated) | median |err|/SD | extra factor for 95 % | coverage +-2 SD (raw TTA) |
|---|---|---|---|---|---|
| ALL_CORE | 118636 | 0.976 | 0.36 | 0.79 | 0.590 |
| brows | 6568 | 0.932 | 0.55 | 1.15 | 0.578 |
| eyes_noncore | 8992 | 0.972 | 0.43 | 0.85 | 0.560 |
| face_oval | 4304 | 0.948 | 0.59 | 1.05 | 0.381 |
| face_oval_noncore | 3806 | 0.922 | 0.54 | 1.24 | 0.418 |
| iris_noncore | 3722 | 0.957 | 0.53 | 0.98 | 0.530 |
| lips | 9756 | 0.973 | 0.43 | 0.84 | 0.676 |
| lips_noncore | 1614 | 0.968 | 0.43 | 0.83 | 0.657 |
| nose | 7010 | 0.965 | 0.44 | 0.89 | 0.647 |
| nose_noncore | 540 | 0.972 | 0.37 | 0.75 | 0.724 |
| other_mesh | 90998 | 0.982 | 0.33 | 0.74 | 0.587 |
| other_mesh_noncore | 5740 | 0.987 | 0.34 | 0.69 | 0.587 |

A Gaussian with correct SD has median |err|/SD = 0.67; values ~0.35-0.55 mean the calibrated SD is about 1.3-1.9x wider than the typical error while still covering the heavy tail.

### 1.2 Pose, distance, landmark SD - v1 heldout (used for calibration: optimistic) (862 localized items)

| true |yaw| band | variant | n | yaw MAE / bias / cov95 | pitch MAE / bias / cov95 | roll MAE / bias / cov95 |
|---|---|---|---|---|---|
| 0-15 | noexif | 736 | 0.62 / -0.51 / 1.00 | 1.84 / -1.39 / 0.96 | 0.27 / +0.20 / 1.00 |
| 15-30 | noexif | 96 | 3.44 / -3.10 / 0.94 | 3.89 / -3.71 / 0.94 | 1.10 / +0.64 / 0.99 |
| 30-35 | noexif | 10 | 5.23 / +0.06 / 0.90 | 1.61 / -1.01 / 1.00 | 2.01 / -0.88 / 1.00 |
| 35-53 | noexif | 10 | 7.92 / -0.03 / 1.00 | 1.32 / +0.28 / 1.00 | 4.06 / -0.95 / 0.90 |
| >53 | noexif | 10 | 13.58 / +0.46 / 1.00 | 1.18 / -0.48 / 1.00 | 5.74 / -0.67 / 1.00 |
| 0-15 | exif | 736 | 0.73 / -0.71 / 1.00 | 1.67 / -0.84 / 0.95 | 0.26 / +0.19 / 1.00 |
| 15-30 | exif | 96 | 1.88 / -1.42 / 0.97 | 3.41 / -2.97 / 0.91 | 1.17 / +0.77 / 0.95 |
| 30-35 | exif | 10 | 2.42 / -0.06 / 1.00 | 1.44 / -0.76 / 1.00 | 2.02 / -0.90 / 1.00 |
| 35-53 | exif | 10 | 4.72 / -0.09 / 1.00 | 1.26 / -0.07 / 1.00 | 3.82 / -0.88 / 0.90 |
| >53 | exif | 10 | 10.41 / +0.41 / 1.00 | 1.26 / -1.11 / 1.00 | 5.25 / -0.63 / 1.00 |

Frontal-measurement exclusion and view class by TRUE |yaw| band (EXIF variant):

| band | n | frontal excluded | yaw flagged lower bound | view classes |
|---|---|---|---|---|
| 0-15 | 736 | 7 | 0 | {'frontal': 624, 'near_frontal': 88, 'oblique': 17, 'profile': 7} |
| 15-30 | 96 | 4 | 0 | {'oblique': 86, 'profile': 4, 'near_frontal': 6} |
| 30-35 | 10 | 4 | 4 | {'oblique': 10} |
| 35-53 | 10 | 10 | 10 | {'oblique': 10} |
| >53 | 10 | 10 | 10 | {'oblique': 10} |

Distance (camera to pronasale):

| variant | n | numeric reported | median err % | |err| p90 % | bounds coverage | bounds hi/lo (median) | flagged untrusted EXIF | f35 interval coverage |
|---|---|---|---|---|---|---|---|---|
| noexif | 862 | 0 % | n/a | n/a | 0.99 | 8.46 | 0 % | 1.00 |
| exif | 862 | 100 % | 3.6 | 6.7 | 1.00 | 1.30 | 0 % | 1.00 |
| stale | 5 | 0 % | n/a | n/a | 1.00 | 2.42 | 100 % | 1.00 |

Iris scale used on these closed-eye renders: noexif 0, exif 0 items (v1: 21 false passes). `validated_envelope.inside` fraction: noexif 0.00, exif 0.96.

Landmark SD (calibrated `landmark_sd`; per axis, clearly visible landmarks):

| region | n | coverage +-2 SD (calibrated) | median |err|/SD | extra factor for 95 % | coverage +-2 SD (raw TTA) |
|---|---|---|---|---|---|
| ALL_CORE | 603232 | 0.976 | 0.41 | 0.80 | 0.543 |
| brows | 33038 | 0.977 | 0.48 | 0.80 | 0.655 |
| eyes_noncore | 48626 | 0.977 | 0.39 | 0.80 | 0.593 |
| face_oval | 21376 | 0.981 | 0.49 | 0.76 | 0.435 |
| face_oval_noncore | 12282 | 0.970 | 0.38 | 0.80 | 0.558 |
| iris_noncore | 17114 | 0.975 | 0.37 | 0.80 | 0.644 |
| lips | 47162 | 0.978 | 0.50 | 0.80 | 0.633 |
| lips_noncore | 8844 | 0.978 | 0.51 | 0.80 | 0.623 |
| nose | 34692 | 0.980 | 0.49 | 0.80 | 0.605 |
| nose_noncore | 2598 | 0.985 | 0.42 | 0.72 | 0.658 |
| other_mesh | 466964 | 0.975 | 0.39 | 0.80 | 0.526 |
| other_mesh_noncore | 23930 | 0.992 | 0.31 | 0.58 | 0.629 |

A Gaussian with correct SD has median |err|/SD = 0.67; values ~0.35-0.55 mean the calibrated SD is about 1.3-1.9x wider than the typical error while still covering the heavy tail.

### 1.3 Measurement intervals (pipeline `measurements[].ci95` vs GT; frontal ratio/angle registry measures, eye-landmark measures excluded)

Pipeline jobs analysed: 178.

| group | n values | median |err| | p90 |err| | ci95 coverage |
|---|---|---|---|---|
| heldout/noexif | 1295 | 1.94 | 9.26 | 0.919 |
| heldout/noexif/yaw0-15 | 1241 | 1.90 | 9.33 | 0.917 |
| heldout/noexif/yaw15-30 | 16 | 1.81 | 6.80 | 1.000 |
| heldout/noexif/yaw30-35 | 38 | 2.99 | 8.58 | 0.947 |
| heldout_v2/exif | 706 | 1.94 | 8.17 | 0.969 |
| heldout_v2/exif/profile_module | 10 | 14.19 | 39.31 | 0.400 |
| heldout_v2/exif/profile_module/yaw>53 | 10 | 14.19 | 39.31 | 0.400 |
| heldout_v2/exif/yaw0-15 | 397 | 1.77 | 7.12 | 0.962 |
| heldout_v2/exif/yaw15-30 | 291 | 2.37 | 8.79 | 0.979 |
| heldout_v2/exif/yaw30-35 | 16 | 1.41 | 3.43 | 0.938 |
| heldout_v2/exif/yaw35-53 | 2 | 5.74 | 7.80 | 1.000 |
| heldout_v2/noexif | 878 | 2.37 | 9.91 | 0.962 |
| heldout_v2/noexif/profile_module | 5 | 13.41 | 30.77 | 0.400 |
| heldout_v2/noexif/profile_module/yaw>53 | 5 | 13.41 | 30.77 | 0.400 |
| heldout_v2/noexif/yaw0-15 | 437 | 2.31 | 9.56 | 0.945 |
| heldout_v2/noexif/yaw15-30 | 430 | 2.51 | 10.25 | 0.979 |
| heldout_v2/noexif/yaw30-35 | 6 | 3.45 | 4.01 | 1.000 |
| heldout_v2/noexif/yaw35-53 | 5 | 1.52 | 4.46 | 1.000 |

Errors: % of GT for ratios, native units for angles/asymmetry indices. Per measurement (coverage; reported value error vs the raw-2D and normalised candidates the engine computed, medians):

| measurement | group | n | ci95 coverage | reported err | raw2d cand. err | normalized cand. err |
|---|---|---|---|---|---|---|
| bigonial_bizygomatic_ratio | heldout_v2/exif | 16 | 1.00 | 2.05 | 2.11 | 1.54 |
| bigonial_bizygomatic_ratio | heldout_v2/noexif | 21 | 1.00 | 1.95 | 1.96 | 2.19 |
| bigonial_bizygomatic_ratio | heldout/noexif | 39 | 0.97 | 2.19 | 2.19 | 2.35 |
| bitemporal_bizygomatic_ratio | heldout_v2/exif | 10 | 1.00 | 0.51 | 0.51 | 1.36 |
| bitemporal_bizygomatic_ratio | heldout_v2/noexif | 17 | 1.00 | 1.26 | 1.26 | 2.12 |
| bitemporal_bizygomatic_ratio | heldout/noexif | 36 | 1.00 | 0.50 | 0.50 | 2.83 |
| brow_slope_deg | heldout_v2/exif | 11 | 1.00 | 3.31 | 3.31 | 0.88 |
| brow_slope_deg | heldout_v2/noexif | 11 | 1.00 | 3.14 | 3.14 | 1.57 |
| brow_slope_deg | heldout/noexif | 23 | 1.00 | 0.18 | 0.18 | 1.56 |
| brows_region_asymmetry | heldout_v2/exif | 11 | 1.00 | 0.49 | 1.11 | 0.49 |
| brows_region_asymmetry | heldout_v2/noexif | 11 | 0.91 | 0.86 | 0.86 | 0.50 |
| brows_region_asymmetry | heldout/noexif | 24 | 1.00 | 0.35 | 0.35 | 0.45 |
| canthal_tilt_deg | heldout_v2/exif | 16 | 1.00 | 1.44 | 2.33 | 1.44 |
| canthal_tilt_deg | heldout_v2/noexif | 16 | 1.00 | 2.06 | 2.01 | 1.09 |
| canthal_tilt_deg | heldout/noexif | 26 | 0.92 | 0.36 | 0.34 | 0.34 |
| cheeks_region_asymmetry | heldout_v2/noexif | 2 | 1.00 | 1.78 | 1.78 | 0.36 |
| chin_contour_angle_deg | heldout_v2/exif | 16 | 1.00 | 1.41 | 2.20 | 1.41 |
| chin_contour_angle_deg | heldout_v2/noexif | 21 | 0.90 | 2.38 | 4.04 | 1.51 |
| chin_contour_angle_deg | heldout/noexif | 39 | 0.79 | 3.45 | 3.61 | 1.39 |
| chin_deviation | heldout_v2/exif | 30 | 1.00 | 3.31 | 3.52 | 2.53 |
| chin_deviation | heldout_v2/noexif | 37 | 1.00 | 3.50 | 3.68 | 1.78 |
| chin_deviation | heldout/noexif | 42 | 0.98 | 1.84 | 1.84 | 1.88 |
| chin_height_proportion | heldout_v2/exif | 28 | 1.00 | 1.56 | 2.34 | 1.56 |
| chin_height_proportion | heldout_v2/noexif | 35 | 1.00 | 2.19 | 2.19 | 1.88 |
| chin_height_proportion | heldout/noexif | 41 | 0.90 | 2.89 | 2.96 | 1.46 |
| chin_philtrum_ratio | heldout_v2/exif | 24 | 1.00 | 5.32 | 6.80 | 5.32 |
| chin_philtrum_ratio | heldout_v2/noexif | 32 | 0.97 | 8.62 | 8.15 | 5.51 |
| chin_philtrum_ratio | heldout/noexif | 41 | 0.88 | 9.84 | 9.90 | 3.96 |
| chin_width_ratio | heldout_v2/exif | 16 | 1.00 | 1.32 | 1.31 | 3.15 |
| chin_width_ratio | heldout_v2/noexif | 21 | 0.95 | 2.02 | 1.37 | 4.72 |
| chin_width_ratio | heldout/noexif | 39 | 0.95 | 3.10 | 3.37 | 4.13 |
| commissure_tilt_deg | heldout_v2/exif | 24 | 0.96 | 1.08 | 2.89 | 1.08 |
| commissure_tilt_deg | heldout_v2/noexif | 29 | 1.00 | 2.25 | 4.19 | 1.16 |
| commissure_tilt_deg | heldout/noexif | 32 | 0.91 | 2.21 | 2.91 | 0.49 |
| cupids_bow_depth_ratio | heldout_v2/exif | 4 | 0.75 | 16.56 | 9.51 | 16.56 |
| cupids_bow_depth_ratio | heldout_v2/noexif | 5 | 0.80 | 17.81 | 17.81 | 4.96 |
| cupids_bow_depth_ratio | heldout/noexif | 7 | 0.71 | 24.58 | 24.58 | 5.10 |
| eye_height_difference | heldout_v2/exif | 16 | 1.00 | 0.72 | 1.14 | 0.72 |
| eye_height_difference | heldout_v2/noexif | 16 | 1.00 | 0.78 | 0.78 | 0.45 |
| eye_height_difference | heldout/noexif | 24 | 1.00 | 0.23 | 0.23 | 0.25 |
| eye_to_face_width_ratio | heldout_v2/exif | 14 | 1.00 | 1.87 | 1.87 | 6.34 |
| eye_to_face_width_ratio | heldout_v2/noexif | 14 | 1.00 | 2.26 | 2.26 | 9.54 |
| eye_to_face_width_ratio | heldout/noexif | 24 | 1.00 | 1.32 | 1.32 | 7.01 |
| eye_width_to_intercanthal_ratio | heldout_v2/exif | 15 | 0.87 | 9.15 | 9.15 | 8.82 |
| eye_width_to_intercanthal_ratio | heldout_v2/noexif | 14 | 0.86 | 9.67 | 9.67 | 8.56 |
| eye_width_to_intercanthal_ratio | heldout/noexif | 24 | 0.92 | 5.53 | 5.53 | 3.94 |
| face_width_level | heldout_v2/exif | 16 | 1.00 | 0.05 | 0.10 | 0.04 |
| face_width_level | heldout_v2/noexif | 19 | 1.00 | 0.09 | 0.09 | 0.05 |
| face_width_level | heldout/noexif | 34 | 1.00 | 0.04 | 0.04 | 0.03 |
| facial_asymmetry_index | heldout_v2/exif | 1 | 0.00 | 1.15 | n/a | 1.15 |
| facial_asymmetry_index | heldout_v2/noexif | 3 | 1.00 | 0.90 | 0.61 | 1.52 |
| facial_asymmetry_index | heldout/noexif | 2 | 1.00 | 1.32 | 1.32 | 1.44 |
| facial_index | heldout_v2/exif | 16 | 1.00 | 3.77 | 3.81 | 4.23 |
| facial_index | heldout_v2/noexif | 21 | 0.95 | 4.72 | 4.72 | 7.64 |
| facial_index | heldout/noexif | 32 | 0.75 | 4.24 | 4.24 | 5.40 |
| forehead_width_ratio | heldout_v2/exif | 21 | 1.00 | 2.00 | 2.00 | 2.39 |
| forehead_width_ratio | heldout_v2/noexif | 26 | 1.00 | 1.92 | 1.92 | 4.69 |
| forehead_width_ratio | heldout/noexif | 38 | 1.00 | 1.20 | 1.20 | 5.63 |
| gonion_vertical_position | heldout_v2/exif | 15 | 0.87 | 0.02 | 0.04 | 0.02 |
| gonion_vertical_position | heldout_v2/noexif | 16 | 0.75 | 0.06 | 0.06 | 0.02 |
| gonion_vertical_position | heldout/noexif | 33 | 0.64 | 0.05 | 0.05 | 0.05 |
| hemiface_width_asymmetry | heldout_v2/exif | 22 | 0.77 | 2.81 | 2.25 | 2.68 |
| hemiface_width_asymmetry | heldout_v2/noexif | 28 | 0.96 | 2.94 | 2.94 | 2.60 |
| hemiface_width_asymmetry | heldout/noexif | 39 | 0.92 | 2.89 | 2.89 | 2.59 |
| interbrow_distance_ratio | heldout_v2/exif | 13 | 1.00 | 2.62 | 2.84 | 2.62 |
| interbrow_distance_ratio | heldout_v2/noexif | 13 | 0.92 | 3.40 | 3.40 | 2.12 |
| interbrow_distance_ratio | heldout/noexif | 24 | 0.96 | 4.20 | 4.20 | 1.79 |
| intercanthal_index | heldout_v2/exif | 18 | 0.89 | 5.06 | 5.06 | 5.19 |
| intercanthal_index | heldout_v2/noexif | 19 | 0.89 | 5.93 | 5.93 | 5.25 |
| intercanthal_index | heldout/noexif | 24 | 0.88 | 3.59 | 3.59 | 2.48 |
| jaw_contour_angle_frontal_deg | heldout_v2/exif | 12 | 0.67 | 3.25 | 3.25 | 4.82 |
| jaw_contour_angle_frontal_deg | heldout_v2/noexif | 14 | 0.57 | 3.32 | 3.32 | 8.07 |
| jaw_contour_angle_frontal_deg | heldout/noexif | 33 | 0.82 | 2.82 | 2.82 | 6.23 |
| jaw_region_asymmetry | heldout_v2/exif | 8 | 0.75 | 1.48 | 1.48 | 1.87 |
| jaw_region_asymmetry | heldout_v2/noexif | 11 | 0.45 | 1.67 | 1.67 | 1.43 |
| jaw_region_asymmetry | heldout/noexif | 35 | 0.46 | 2.09 | 2.09 | 2.10 |
| lip_fullness_ratio | heldout_v2/exif | 16 | 1.00 | 2.11 | 2.11 | 2.90 |
| lip_fullness_ratio | heldout_v2/noexif | 18 | 1.00 | 2.75 | 2.75 | 2.14 |
| lip_fullness_ratio | heldout/noexif | 29 | 1.00 | 2.81 | 3.60 | 2.29 |
| lip_height_ratio | heldout_v2/exif | 15 | 1.00 | 8.46 | 8.78 | 5.99 |
| lip_height_ratio | heldout_v2/noexif | 17 | 0.94 | 19.18 | 19.18 | 4.17 |
| lip_height_ratio | heldout/noexif | 23 | 0.74 | 12.25 | 12.25 | 5.24 |
| lower_face_proportion | heldout_v2/exif | 22 | 1.00 | 3.10 | 3.10 | 1.42 |
| lower_face_proportion | heldout_v2/noexif | 29 | 1.00 | 3.34 | 3.34 | 0.79 |
| lower_face_proportion | heldout/noexif | 35 | 1.00 | 2.22 | 2.22 | 1.34 |
| lower_third_lip_chin_ratio | heldout_v2/exif | 23 | 1.00 | 3.87 | 4.86 | 3.87 |
| lower_third_lip_chin_ratio | heldout_v2/noexif | 31 | 1.00 | 6.01 | 5.11 | 4.58 |
| lower_third_lip_chin_ratio | heldout/noexif | 41 | 1.00 | 4.36 | 4.36 | 2.56 |
| mouth_corner_height_difference | heldout_v2/exif | 23 | 1.00 | 0.46 | 0.46 | 0.49 |
| mouth_corner_height_difference | heldout_v2/noexif | 29 | 1.00 | 0.49 | 0.49 | 0.67 |
| mouth_corner_height_difference | heldout/noexif | 32 | 1.00 | 0.23 | 0.23 | 0.27 |
| mouth_region_asymmetry | heldout_v2/exif | 15 | 1.00 | 0.69 | 0.69 | 0.82 |
| mouth_region_asymmetry | heldout_v2/noexif | 18 | 1.00 | 0.55 | 0.55 | 0.81 |
| mouth_region_asymmetry | heldout/noexif | 29 | 1.00 | 0.29 | 0.29 | 0.28 |
| nasal_deviation_deg | heldout_v2/exif | 27 | 1.00 | 1.38 | 1.41 | 1.98 |
| nasal_deviation_deg | heldout_v2/noexif | 38 | 0.97 | 1.42 | 1.43 | 1.95 |
| nasal_deviation_deg | heldout/noexif | 43 | 0.98 | 1.43 | 1.43 | 1.64 |
| nasal_height_proportion | heldout_v2/exif | 26 | 1.00 | 5.22 | 5.22 | 2.28 |
| nasal_height_proportion | heldout_v2/noexif | 34 | 1.00 | 5.70 | 5.70 | 1.31 |
| nasal_height_proportion | heldout/noexif | 35 | 1.00 | 3.54 | 3.54 | 2.04 |
| nasal_index | heldout_v2/exif | 14 | 1.00 | 4.33 | 4.33 | 3.02 |
| nasal_index | heldout_v2/noexif | 19 | 1.00 | 5.86 | 5.86 | 2.57 |
| nasal_index | heldout/noexif | 34 | 1.00 | 4.94 | 4.94 | 4.89 |
| nasal_tip_deviation | heldout_v2/exif | 27 | 0.96 | 0.80 | 0.91 | 0.80 |
| nasal_tip_deviation | heldout_v2/noexif | 38 | 1.00 | 1.04 | 1.05 | 0.53 |
| nasal_tip_deviation | heldout/noexif | 43 | 0.93 | 1.01 | 1.01 | 0.80 |
| nose_region_asymmetry | heldout_v2/exif | 17 | 0.94 | 0.46 | 0.34 | 0.46 |
| nose_region_asymmetry | heldout_v2/noexif | 23 | 1.00 | 0.36 | 0.36 | 0.30 |
| nose_region_asymmetry | heldout/noexif | 39 | 0.79 | 0.63 | 0.63 | 0.60 |
| nose_to_face_width_ratio | heldout_v2/exif | 19 | 1.00 | 4.28 | 4.88 | 3.01 |
| nose_to_face_width_ratio | heldout_v2/noexif | 25 | 1.00 | 4.55 | 4.55 | 5.87 |
| nose_to_face_width_ratio | heldout/noexif | 40 | 0.93 | 6.77 | 6.77 | 7.48 |
| nose_to_mouth_width_ratio | heldout_v2/exif | 14 | 1.00 | 1.54 | 1.38 | 2.10 |
| nose_to_mouth_width_ratio | heldout_v2/noexif | 20 | 1.00 | 2.70 | 2.70 | 3.07 |
| nose_to_mouth_width_ratio | heldout/noexif | 29 | 1.00 | 1.07 | 1.07 | 1.53 |
| nose_width_to_intercanthal_ratio | heldout_v2/exif | 11 | 1.00 | 2.31 | 2.31 | 5.04 |
| nose_width_to_intercanthal_ratio | heldout_v2/noexif | 13 | 1.00 | 2.39 | 2.39 | 5.93 |
| nose_width_to_intercanthal_ratio | heldout/noexif | 24 | 1.00 | 1.02 | 1.02 | 1.84 |
| philtrum_to_upper_vermilion_ratio | heldout_v2/exif | 15 | 1.00 | 8.17 | 10.08 | 6.43 |
| philtrum_to_upper_vermilion_ratio | heldout_v2/noexif | 17 | 1.00 | 13.22 | 13.22 | 4.95 |
| philtrum_to_upper_vermilion_ratio | heldout/noexif | 23 | 0.96 | 18.12 | 18.12 | 5.59 |
| thirds_mid_to_lower_ratio | heldout_v2/exif | 29 | 1.00 | 4.37 | 5.65 | 4.37 |
| thirds_mid_to_lower_ratio | heldout_v2/noexif | 37 | 0.95 | 6.05 | 7.37 | 4.02 |
| thirds_mid_to_lower_ratio | heldout/noexif | 41 | 0.98 | 5.15 | 5.15 | 2.09 |

Oblique band (items by TRUE |yaw|): frontal-landmark measurements reported / items:

| split/band | items | items with any frontal-landmark measurement | frontal-landmark values | profile-module values | score given |
|---|---|---|---|---|---|
| heldout/yaw0-15 | 41 | 40 | 1241 | 0 | 0 |
| heldout/yaw15-30 | 1 | 1 | 16 | 0 | 0 |
| heldout/yaw30-35 | 3 | 2 | 38 | 0 | 0 |
| heldout/yaw35-53 | 1 | 0 | 0 | 0 | 0 |
| heldout/yaw>53 | 2 | 0 | 0 | 0 | 0 |
| heldout_v2/yaw0-15 | 36 | 29 | 834 | 0 | 0 |
| heldout_v2/yaw15-30 | 48 | 44 | 721 | 0 | 0 |
| heldout_v2/yaw30-35 | 7 | 4 | 22 | 0 | 0 |
| heldout_v2/yaw35-53 | 34 | 3 | 7 | 0 | 0 |
| heldout_v2/yaw>53 | 5 | 0 | 0 | 15 | 0 |

### 1.4 Profile routing (London real faces)

| folder | n | face detected | frontal-landmark measurements reported | profile-module measurements | profile module used | score given | view classes / status |
|---|---|---|---|---|---|---|---|
| neutral_front | 52 | 52 | 52 | 0 | 0 | 52 | {'view_frontal': 48, 'status_complete': 52, 'view_near_frontal': 4} |
| neutral_left_3quarter | 32 | 32 | 14 | 0 | 0 | 0 | {'view_oblique': 32, 'status_qualitative_only': 32} |
| neutral_left_profile | 34 | 18 | 0 | 34 | 34 | 0 | {'view_None': 16, 'status_qualitative_only': 34, 'view_profile': 18} |
| neutral_right_3quarter | 33 | 33 | 11 | 0 | 0 | 0 | {'view_oblique': 33, 'status_qualitative_only': 33} |
| neutral_right_profile | 34 | 24 | 0 | 34 | 34 | 0 | {'view_profile': 24, 'status_qualitative_only': 34, 'view_None': 10} |
| smiling_front | 34 | 34 | 34 | 0 | 0 | 28 | {'view_frontal': 32, 'status_complete': 28, 'status_qualitative_only': 6, 'view_near_frontal': 2} |
| smiling_left_3quarter | 34 | 34 | 20 | 0 | 0 | 0 | {'view_oblique': 34, 'status_qualitative_only': 34} |
| smiling_left_profile | 33 | 9 | 0 | 33 | 33 | 0 | {'view_None': 24, 'status_qualitative_only': 33, 'view_profile': 9} |
| smiling_right_3quarter | 33 | 33 | 14 | 0 | 0 | 0 | {'view_oblique': 33, 'status_qualitative_only': 33} |
| smiling_right_profile | 33 | 17 | 0 | 33 | 33 | 0 | {'view_None': 16, 'status_qualitative_only': 33, 'view_profile': 17} |

Profile-module re-test, same person left vs right profile (median |difference| vs SD across all profile values):

| measurement | pairs | median |L-R| | SD across values |
|---|---|---|---|
| cervicomental_angle | 29 | 2.57 | 14.86 |
| chin_height_proportion | 30 | 0.02 | 0.07 |
| e_line_lower_lip_ratio | 30 | 0.53 | 5.05 |
| e_line_upper_lip_ratio | 30 | 0.44 | 4.13 |
| facial_convexity_angle_deg | 30 | 0.92 | 5.58 |
| forehead_inclination_deg | 30 | 0.93 | 6.53 |
| lower_face_proportion | 30 | 0.01 | 0.03 |
| lower_face_throat_angle_deg | 29 | 1.22 | 7.82 |
| lower_third_lip_chin_ratio | 30 | 0.04 | 0.10 |
| lower_vertical_height_depth_ratio | 29 | 0.05 | 0.19 |
| mentolabial_angle_deg | 30 | 1.63 | 11.15 |
| nasal_dorsum_convexity_ratio | 33 | 0.55 | 1.77 |
| nasal_height_proportion | 30 | 0.01 | 0.03 |
| nasal_tip_projection_sn_ratio | 33 | 0.01 | 0.04 |
| nasofacial_angle_deg | 30 | 0.64 | 3.18 |
| nasofrontal_angle_deg | 32 | 2.38 | 9.53 |
| nasolabial_angle_deg | 34 | 0.91 | 9.94 |
| nasomental_angle_deg | 30 | 0.39 | 4.41 |
| s_line_lower_lip_ratio | 30 | 0.74 | 5.75 |
| s_line_upper_lip_ratio | 30 | 0.84 | 5.06 |
| thirds_mid_to_lower_ratio | 30 | 0.06 | 0.19 |
| total_facial_convexity_angle_deg | 30 | 0.79 | 5.58 |

## 2. Absolute (mm) scale after the /1.06 correction (D-013)

Iris-scaled inter-pupillary distance (mm_per_px = 11.7 / (MediaPipe iris diameter / 1.06)), London fronts:

| set | n | median IPD mm | SD mm | male median (n) | female median (n) | L/R iris diameter ratio SD % |
|---|---|---|---|---|---|---|
| neutral_front | 102 | 62.3 | 2.2 | 62.7 (53) | 61.9 (49) | 0.7 |
| smiling_front | 102 | 63.1 | 2.2 | 63.7 (53) | 62.5 (49) | 0.7 |

Manual annotations (neutral front, template iris + pupils, HVID 11.7): median 61.6 mm, SD 3.5 mm. Engine vs manual scale on the same images: median ratio 1.011, log-SD 4.1 %.

Same-person re-test (neutral vs smiling front, same session/camera): n=102, SD of log ratio 1.4 % -> per-image scale noise 1.0 % (1 SD); median ratio 1.010; the iris-independent pixel IPD changes by SD 2.8 % between the two photos (pose/expression/distance changes).

Engine output: mm measurements reported on London fronts: neutral_front 0 %, smiling_front 0 %.

Manual-annotation IPD by sex: male 61.8 mm, female 61.3 mm; engine: male 62.7, female 61.9 mm.

**Verdict D-013: KEEP mm DISABLED (no scored or interpretive mm values).** (a) Population level: the /1.06 correction removes the bias (engine/manual scale ratio 1.011; implied IPD median 62.3 mm vs ~63 mm adult mean). (b) Individual level: an individual's mm value carries the person's own HVID deviation (SD 0.42/11.7 = 3.6 %, Rufer 2005) plus the per-image disagreement between MediaPipe and manual iris scale (4.1 % log-SD), i.e. ~5.5 % (1 SD), ~+-11 % at 95 %. Between-person SDs of facial widths are of the same size or smaller (Farkas 2005 North American White, via Staka 2017: bizygomatic SD 3.1 % M / 4.1 % F, bigonial 6.0 % / 6.5 %), so an mm value cannot place an individual within the population. (c) MediaPipe's iris size is partly predicted from the face itself: the engine-implied IPD spread (SD 2.2 mm) is smaller than the manual-annotation spread (SD 3.5 mm) and left/right iris diameters differ by only 0.7 % (SD), i.e. the iris scale pulls faces toward an average size. The per-image re-test is very repeatable (above), so repeatability is not the problem - validity is. If shown at all, label mm values 'approximate, +-11 %' and never compare them with norms; relative measurements are unaffected.

## 3. Landmark 'gain' (detected change / true change)

Real faces: 34 London neutral fronts x 7 smooth 2D warps with exactly known forward maps (true change = the measurement on the engine's original landmarks moved by the warp; detected = engine re-detection on the warped photo). Synthetic: 8 deformed identities vs the base scan in 6 views (deformation-true GT), engine pipeline values.

| measurement | limiting warp (least faithful component) | gain median (IQR) | gain range over warps | class | synthetic gain median |
|---|---|---|---|---|---|
| ratio:chin_height_lowerface | chin_height | 0.57 (0.17) | 0.57..0.57 | attenuated_stable | n/a |
| ratio:face_width_height | chin_height | 0.63 (0.33) | 0.63..0.65 | attenuated_stable | n/a |
| ratio:intercanthal_biocular | intercanthal | 0.68 (0.21) | 0.68..0.68 | attenuated_stable | n/a |
| ratio:midface_lowerface | midface_length | 0.52 (0.15) | 0.52..0.60 | attenuated_stable | n/a |
| ratio:mouth_width_face_width | face_width | 0.72 (0.19) | 0.72..0.81 | attenuated_stable | n/a |
| reg:chin_contour_angle_deg | chin_height | 0.47 (0.23) | n/a | attenuated_stable | 0.48 |
| reg:chin_philtrum_ratio | chin_height | 0.58 (0.19) | 0.58..0.58 | attenuated_stable | n/a |
| reg:chin_width_ratio | jaw_width | 0.47 (0.21) | 0.47..0.47 | attenuated_stable | 0.28 |
| reg:eye_aspect_ratio | midface_length | 0.83 (0.22) | 0.83..0.94 | attenuated_stable | n/a |
| reg:eye_width_to_intercanthal_ratio | intercanthal | 0.69 (0.20) | 0.69..0.69 | attenuated_stable | n/a |
| reg:facial_index | chin_height | 0.61 (0.18) | 0.61..0.72 | attenuated_stable | 0.82 |
| reg:fwhr | face_width | 0.84 (0.10) | 0.84..0.92 | attenuated_stable | n/a |
| reg:interbrow_distance_ratio | intercanthal | 0.65 (0.24) | 0.65..0.65 | attenuated_stable | n/a |
| reg:intercanthal_index | intercanthal | 0.68 (0.21) | 0.68..0.68 | attenuated_stable | n/a |
| reg:lip_fullness_ratio | mouth_width | 0.84 (0.27) | 0.84..1.00 | attenuated_stable | 0.88 |
| reg:lower_third_lip_chin_ratio | chin_height | 0.59 (0.15) | 0.59..0.59 | attenuated_stable | n/a |
| reg:thirds_mid_to_lower_ratio | midface_length | 0.52 (0.16) | 0.52..0.60 | attenuated_stable | 0.52 |
| ratio:biocular_face_width | intercanthal | 0.88 (0.12) | 0.88..0.88 | faithful | n/a |
| reg:brow_thickness_ratio | intercanthal | 0.85 (0.27) | 0.85..0.92 | faithful | n/a |
| reg:eme_angle_deg | midface_length | 0.93 (0.10) | 0.93..1.01 | faithful | n/a |
| reg:eye_separation_ratio | intercanthal | 0.97 (0.15) | 0.97..0.97 | faithful | n/a |
| reg:midface_ratio | intercanthal | 0.94 (0.10) | 0.94..1.06 | faithful | n/a |
| reg:smile_width_ratio | mouth_width | 0.86 (0.09) | 0.86..1.10 | faithful | n/a |
| ratio:jaw_width_face_width | jaw_width | 0.39 (0.10) | 0.39..0.40 | strongly_attenuated | n/a |
| ratio:nose_length_face_height | midface_length | 0.26 (0.15) | 0.26..0.60 | strongly_attenuated | n/a |
| ratio:nose_width_mouth_width | nose_width | 0.25 (0.11) | 0.25..0.78 | strongly_attenuated | n/a |
| reg:bigonial_bizygomatic_ratio | jaw_width | 0.43 (0.12) | 0.43..0.43 | strongly_attenuated | 0.44 |
| reg:bitemporal_bizygomatic_ratio | face_width | 0.19 (0.18) | 0.19..0.19 | strongly_attenuated | 0.18 |
| reg:chin_height_proportion | chin_height | 0.27 (0.06) | 0.27..0.27 | strongly_attenuated | n/a |
| reg:forehead_width_ratio | face_width | 0.16 (0.21) | 0.16..0.16 | strongly_attenuated | 0.13 |
| reg:jaw_contour_angle_frontal_deg | jaw_width | 0.42 (0.15) | 0.42..0.42 | strongly_attenuated | 0.37 |
| reg:lower_face_proportion | midface_length | 0.41 (0.17) | 0.41..0.58 | strongly_attenuated | 0.58 |
| reg:nasal_height_proportion | midface_length | 0.41 (0.17) | 0.41..0.58 | strongly_attenuated | 0.73 |
| reg:nasal_index | nose_width | 0.29 (0.09) | 0.29..0.62 | strongly_attenuated | 0.67 |
| reg:nose_to_face_width_ratio | nose_width | 0.28 (0.14) | 0.28..0.28 | strongly_attenuated | n/a |
| reg:nose_to_mouth_width_ratio | nose_width | 0.22 (0.13) | 0.22..0.77 | strongly_attenuated | 0.78 |
| reg:nose_width_to_intercanthal_ratio | nose_width | 0.20 (0.14) | 0.20..0.65 | strongly_attenuated | n/a |
| reg:brow_to_lid_distance_ratio | face_width | 1.00 (0.35) | 1.00..1.09 | unstable | n/a |
| reg:inferior_scleral_show_ratio | midface_length | -0.75 (4.88) | -0.75..0.94 | unstable | n/a |

Synthetic identities (all measures with >= 1.5 % true change; slope = least-squares gain through the origin):

| measurement | n (identity x view) | gain median | IQR | slope | identities |
|---|---|---|---|---|---|
| bigonial_bizygomatic_ratio | 29 | 0.44 | 0.35..0.51 | 0.41 | id01,id04,id06,id07,id08 |
| bitemporal_bizygomatic_ratio | 5 | 0.18 | -0.01..0.21 | 0.06 | id04 |
| chin_contour_angle_deg | 17 | 0.48 | 0.22..2.22 | 0.55 | id01,id04,id05 |
| chin_width_ratio | 17 | 0.28 | -0.08..0.39 | 0.31 | id01,id04,id07 |
| facial_index | 35 | 0.82 | 0.75..0.92 | 0.78 | id02,id04,id05,id06,id07,id08 |
| forehead_width_ratio | 18 | 0.13 | -0.04..0.17 | 0.05 | id04,id06,id08 |
| jaw_contour_angle_frontal_deg | 33 | 0.37 | 0.26..0.71 | 0.30 | id01,id04,id05,id06,id07,id08 |
| lip_fullness_ratio | 22 | 0.88 | 0.58..1.03 | 0.97 | id01,id05,id06,id07 |
| lower_face_proportion | 17 | 0.58 | 0.44..0.80 | 0.64 | id02,id04,id07 |
| nasal_height_proportion | 23 | 0.73 | 0.46..0.86 | 0.67 | id02,id04,id07,id08 |
| nasal_index | 30 | 0.67 | 0.48..0.88 | 0.67 | id02,id04,id05,id06,id08 |
| nose_to_mouth_width_ratio | 20 | 0.78 | 0.47..0.97 | 0.81 | id01,id06,id07,id08 |
| thirds_mid_to_lower_ratio | 29 | 0.52 | 0.19..0.74 | 0.54 | id02,id04,id05,id07,id08 |

Handling rule (recommended): faithful (gain 0.85-1.15, IQR <= 0.35) -> use as is; attenuated_stable (0.45-0.85) -> the measurement under-reports deviations from the population mean by ~1/gain: either divide deviations from the MediaPipe-measured population mean by the gain (only for interpretation, with the gain IQR added to the interval) or flag 'attenuated' and widen interpretation bands; strongly_attenuated (< 0.45) -> flag 'attenuated', do not interpret small differences (real differences are mostly invisible to the landmarks); unstable -> do not correct.

## 4. Overall score / tier consistency (London real faces)

Subjects analysed: 53. Score withheld fraction by folder: neutral_front 0 %, neutral_left_3quarter 100 %, neutral_left_profile 100 %, neutral_right_3quarter 100 %, neutral_right_profile 100 %, smiling_front 18 %, smiling_left_3quarter 100 %, smiling_left_profile 100 %, smiling_right_3quarter 100 %, smiling_right_profile 100 %.

Median interval width by folder: neutral_front 2.80, smiling_front 2.90.

| vs neutral front | n | median |diff| | p90 |diff| | median diff | inside neutral interval | same most-likely tier |
|---|---|---|---|---|---|---|
| smiling_front | 27 | 0.30 | 0.70 | 0.10 | 1.00 | 0.67 |

Degraded copies of the same neutral-front photo:

| degradation | n | score withheld | median |diff| | max |diff| | median diff | interval width ratio | inside original interval | same most-likely tier | confidence labels |
|---|---|---|---|---|---|---|---|---|---|
| blur_s2 | 8 | 0 % | 0.25 | 0.60 | -0.05 | 1.05 | 1.00 | 0.62 | {'low': 8} |
| blur_s5 | 9 | 0 % | 0.50 | 0.90 | 0.40 | 1.04 | 1.00 | 0.56 | {'low': 9} |
| dark_noisy | 11 | 0 % | 0.40 | 1.00 | 0.30 | 1.04 | 1.00 | 0.36 | {'low': 11} |
| jpeg_q15 | 9 | 0 % | 0.20 | 0.70 | 0.20 | 1.03 | 1.00 | 0.67 | {'low': 9} |
| jpeg_q8 | 8 | 0 % | 0.55 | 1.50 | 0.55 | 1.02 | 1.00 | 0.38 | {'low': 8} |
| res_x0.25 | 9 | 0 % | 0.10 | 0.40 | 0.00 | 1.00 | 1.00 | 1.00 | {'low': 9} |
| res_x0.4 | 9 | 0 % | 0.10 | 0.40 | 0.00 | 1.00 | 1.00 | 0.89 | {'low': 9} |
| side_light | 9 | 0 % | 0.10 | 0.20 | 0.10 | 1.00 | 1.00 | 0.78 | {'low': 9} |
| wb_3500 | 11 | 0 % | 0.10 | 0.50 | 0.10 | 1.00 | 1.00 | 0.73 | {'low': 11} |

## 5. Retake-guidance loop (held-out renders)

| distortion | n | guidance targeted the introduced error | chosen factors | literal top item factors | median err before -> after | measures improved (median fraction) | high/moderate-reliability measures before -> after |
|---|---|---|---|---|---|---|---|
| camera_low | 5 | 1.00 | {'pitch': 5} | {'pitch': 4, 'view_profile': 1} | 2.29 -> 1.10 | 0.65 | 1.00 -> 14.00 |
| pitch_down20 | 5 | 1.00 | {'pitch': 5} | {'pitch': 4, 'view_profile': 1} | 2.07 -> 0.99 | 0.71 | 1.00 -> 14.00 |
| side_light | 5 | 1.00 | {'light_harsh': 5} | {'view_profile': 5} | 1.88 -> 0.50 | 0.76 | 3.00 -> 15.00 |
| too_close | 5 | 1.00 | {'distance': 5} | {'distance': 5} | 2.20 -> 0.86 | 0.75 | 3.00 -> 0.00 |
| yaw30 | 5 | 1.00 | {'yaw': 5} | {'view_frontal': 5} | 1.93 -> 1.02 | 0.60 | 0.00 -> 14.00 |

Protocol: top `measured_adjustment` item (eyes_closed skipped: the scan's eyes are closed by construction); mapping distance -> 1.5 m with a 52 mm (2x) lens, yaw/pitch/roll -> 0, harsh light -> soft frontal light; errors = median over frontal ratio/angle measures present before and after.

## 6. Multi-photo fusion vs single photos (held-out)

| set | (identity, measure) pairs | fused median err | best single | median single | fused p90 | median-single p90 | fused <= median single | fused ci95 cov. | single ci95 cov. | fused/single interval width |
|---|---|---|---|---|---|---|---|---|---|---|
| mixed_quality | 112 | 1.58 | 0.88 | 1.94 | 7.49 | 6.84 | 0.57 | 0.85 | 0.91 | 0.73 |
| moderate | 110 | 1.30 | 0.54 | 1.66 | 4.59 | 4.64 | 0.75 | 0.94 | 0.96 | 0.60 |

Sets: mixed_quality = frontal 0.8 m + yaw 25 + 26 mm at 0.28 m + pitch 15; moderate = yaw +-15 + pitch -5 + 1.2 m dolly. GT = the identity's frontal-orthographic MediaPipe-semantic landmarks.

